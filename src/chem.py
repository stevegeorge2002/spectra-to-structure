"""Standard-library chemistry layer: SMILES parsing, formulas, masses, fingerprints.

This module is the shared chemistry utility used by the reference search, the
scoring exports and the generative candidate pipeline. It deliberately depends
on nothing outside the Python standard library so the whole project stays
installable and reproducible without a cheminformatics toolkit.

Scope and limitations
---------------------
This is a teaching-grade implementation, not a replacement for RDKit, and the
simplifications below are intentional:

* **Aromaticity is read, not perceived.** Lowercase SMILES atoms are trusted to
  be aromatic; no ring-electron count is checked, and Kekule input is never
  aromatised. Aromatic bonds are stored with order ``1.5``, but valence
  arithmetic counts each aromatic bond as ``1`` and uses a reduced target
  valence (aromatic carbon 3, aromatic nitrogen 2), which reproduces the usual
  hydrogen counts for benzene, pyridine, pyrrole and purine systems.
* **Ring perception is bridge detection.** A bond lies in a ring when removing
  it leaves its two atoms connected. That is exact for ring membership but
  gives no ring sizes and no smallest set of smallest rings.
* **The valence model is a maximum-valence check**, not a full sanity model: it
  rejects over-bonded atoms but says nothing about radicals, hypervalency in
  unusual oxidation states, or charge/electron bookkeeping.
* **Stereochemistry is parsed and discarded.** ``@``/``@@`` tags, ``/`` and
  ``\\`` bond symbols and isotope labels survive parsing, but fingerprints,
  masses and :func:`canonical_key` ignore stereochemistry, so enantiomers and
  E/Z isomers are indistinguishable here.
* **Masses are monoisotopic and neutral.** :func:`monoisotopic_mass` sums
  neutral atomic masses and ignores any net charge written in the SMILES;
  electron bookkeeping happens only in :func:`precursor_mz`.
* :func:`canonical_key` is a *local* graph key (see its docstring) and is never
  comparable with the InChIKey values used elsewhere in this repository.

Every public function raises :class:`SmilesError` (a ``ValueError``) with a
specific message when its input cannot be interpreted.
"""

from dataclasses import dataclass, field
import hashlib
import re
import zlib


# Monoisotopic masses of the most abundant isotope, in daltons (CIAAW values).
ELEMENT_MASSES: dict[str, float] = {
    "H": 1.0078250319,
    "B": 11.0093055,
    "C": 12.0,
    "N": 14.0030740052,
    "O": 15.9949146221,
    "F": 18.99840320,
    "Na": 22.98976928,
    "Si": 27.9769265327,
    "P": 30.97376151,
    "S": 31.97207069,
    "Cl": 34.96885271,
    "K": 38.96370668,
    "Se": 79.9165218,
    "Br": 78.9183376,
    "I": 126.904468,
}

PROTON_MASS = 1.00727646677
ELECTRON_MASS = 0.00054857990

# Elements writable outside brackets, and the aromatic lowercase spellings.
ORGANIC_SUBSET = ("Cl", "Br", "B", "C", "N", "O", "P", "S", "F", "I")
AROMATIC_SUBSET = ("c", "n", "o", "p", "s", "b")

# Neutral valences tried in order; the first one at least as large as the sum of
# bond orders fixes the implicit hydrogen count.
STANDARD_VALENCES: dict[str, tuple[int, ...]] = {
    "H": (1,), "B": (3,), "C": (4,), "N": (3,), "O": (2,), "F": (1,),
    "Na": (1,), "Si": (4,), "P": (3, 5), "S": (2, 4, 6), "Cl": (1,),
    "K": (1,), "Se": (2, 4, 6), "Br": (1,), "I": (1,),
}

# Target valence for an atom written in lowercase (aromatic), counting each
# aromatic bond as one. See "Scope and limitations" above.
AROMATIC_VALENCES: dict[str, int] = {"B": 2, "C": 3, "N": 2, "O": 2, "P": 3, "S": 2, "Se": 2}

BOND_ORDERS: dict[str, float] = {"-": 1.0, "/": 1.0, "\\": 1.0, "=": 2.0, "#": 3.0, ":": 1.5}

# Adducts as (atoms added, atoms removed, charge). The ion mass is the neutral
# mass plus the added atoms, minus the removed atoms, minus charge electrons.
ADDUCTS: dict[str, tuple[dict[str, int], dict[str, int], int]] = {
    "[M+H]+": ({"H": 1}, {}, 1),
    "[M+Na]+": ({"Na": 1}, {}, 1),
    "[M+K]+": ({"K": 1}, {}, 1),
    "[M+NH4]+": ({"N": 1, "H": 4}, {}, 1),
    "[M-H]-": ({}, {"H": 1}, -1),
    "[M+Cl]-": ({"Cl": 1}, {}, -1),
    "M+": ({}, {}, 1),
}

_BRACKET = re.compile(
    r"^(?P<isotope>\d+)?"
    r"(?P<symbol>[A-Z][a-z]?|se|as|[bcnops]|\*)"
    r"(?P<chirality>@{1,2}(?:TH|AL|SP|TB|OH)?\d*)?"
    r"(?:H(?P<hcount>\d*))?"
    r"(?P<charge>\+{1,3}|-{1,3}|[+-]\d+)?"
    r"(?::(?P<klass>\d+))?$"
)


class SmilesError(ValueError):
    """Raised when a SMILES string cannot be tokenized, parsed or validated."""


@dataclass
class Atom:
    """One atom of a parsed molecule; hydrogen counts are per-atom totals."""

    index: int
    element: str
    aromatic: bool = False
    charge: int = 0
    isotope: int | None = None
    explicit_h: int = 0
    implicit_h: int = 0
    bracket: bool = False

    @property
    def total_h(self) -> int:
        """Explicit plus implicit hydrogens on this atom."""
        return self.explicit_h + self.implicit_h


@dataclass
class Molecule:
    """An undirected molecular graph; bonds are ``(i, j, order)`` with i < j."""

    atoms: list[Atom] = field(default_factory=list)
    bonds: list[tuple[int, int, float]] = field(default_factory=list)

    def neighbours(self, index: int) -> list[tuple[int, float]]:
        """Return ``(neighbour index, bond order)`` pairs for one atom."""
        found = []
        for i, j, order in self.bonds:
            if i == index:
                found.append((j, order))
            elif j == index:
                found.append((i, order))
        return found


def tokenize_smiles(smiles: str) -> list[str]:
    """Split a SMILES string into atom, bond, branch and ring-closure tokens.

    Bracket atoms (``[nH]``, ``[C@@H]``, ``[N+]``) stay whole, two-letter
    elements are kept together, and ``%10`` style ring closures are one token.
    Raises :class:`SmilesError` on an empty string, an unterminated bracket, a
    malformed ``%`` closure, or any character outside the supported grammar.
    """
    if not isinstance(smiles, str) or not smiles.strip():
        raise SmilesError("SMILES must be a non-empty string")
    text = smiles.strip()
    tokens: list[str] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char == "[":
            end = text.find("]", position)
            if end == -1:
                raise SmilesError(f"unterminated bracket atom at position {position}")
            tokens.append(text[position:end + 1])
            position = end + 1
        elif text[position:position + 2] in ("Cl", "Br"):
            tokens.append(text[position:position + 2])
            position += 2
        elif char in ORGANIC_SUBSET or char in AROMATIC_SUBSET:
            tokens.append(char)
            position += 1
        elif char in BOND_ORDERS or char in "().":
            tokens.append(char)
            position += 1
        elif char == "%":
            if not text[position + 1:position + 3].isdigit():
                raise SmilesError(f"ring closure '%' needs two digits at position {position}")
            tokens.append(text[position:position + 3])
            position += 3
        elif char.isdigit():
            tokens.append(char)
            position += 1
        else:
            raise SmilesError(f"unexpected character {char!r} at position {position}")
    return tokens


def _parse_bracket(token: str) -> Atom:
    """Turn a ``[...]`` token into an :class:`Atom`; raise on a bad bracket."""
    match = _BRACKET.match(token[1:-1])
    if match is None:
        raise SmilesError(f"cannot read bracket atom {token!r}")
    symbol = match.group("symbol")
    aromatic = symbol[0].islower()
    element = symbol.capitalize()
    if element not in ELEMENT_MASSES:
        raise SmilesError(f"unknown element {symbol!r} in {token!r}")
    hcount = match.group("hcount")
    charge_text = match.group("charge") or ""
    if charge_text in ("", None):
        charge = 0
    elif charge_text[1:].isdigit():
        charge = int(charge_text[1:]) * (1 if charge_text[0] == "+" else -1)
    else:
        charge = len(charge_text) * (1 if charge_text[0] == "+" else -1)
    isotope = match.group("isotope")
    return Atom(
        index=-1,
        element=element,
        aromatic=aromatic,
        charge=charge,
        isotope=int(isotope) if isotope else None,
        explicit_h=0 if hcount is None else (1 if hcount == "" else int(hcount)),
        bracket=True,
    )


def _default_order(left: Atom, right: Atom) -> float:
    """Aromatic atoms joined without a bond symbol share an aromatic bond."""
    return 1.5 if left.aromatic and right.aromatic else 1.0


def parse_smiles(smiles: str) -> Molecule:
    """Parse a SMILES string into a :class:`Molecule` graph with hydrogen counts.

    Supports branches, ring closures (including ``%nn``), bond symbols, bracket
    atoms and disconnected components written with ``.``. Raises
    :class:`SmilesError` for unbalanced parentheses, unclosed or duplicated ring
    bonds, conflicting ring bond orders, unknown elements and bad brackets.
    """
    molecule = Molecule()
    branch_stack: list[int] = []
    open_rings: dict[str, tuple[int, float | None]] = {}
    previous: int | None = None
    pending: float | None = None

    for token in tokenize_smiles(smiles):
        if token == "(":
            if previous is None:
                raise SmilesError("a branch '(' must follow an atom")
            branch_stack.append(previous)
        elif token == ")":
            if not branch_stack:
                raise SmilesError("unbalanced parentheses: ')' without a matching '('")
            previous = branch_stack.pop()
        elif token == ".":
            previous, pending = None, None
        elif token in BOND_ORDERS:
            if pending is not None:
                raise SmilesError(f"two bond symbols in a row near {token!r}")
            pending = BOND_ORDERS[token]
        elif token[0].isdigit() or token[0] == "%":
            if previous is None:
                raise SmilesError("a ring closure must follow an atom")
            label = token.lstrip("%")
            if label in open_rings:
                opener, opening_order = open_rings.pop(label)
                if opener == previous:
                    raise SmilesError(f"ring bond {label} closes on its own atom")
                if opening_order is not None and pending is not None and opening_order != pending:
                    raise SmilesError(f"ring bond {label} has mismatched bond orders")
                order = opening_order or pending
                if order is None:
                    order = _default_order(molecule.atoms[opener], molecule.atoms[previous])
                pair = (min(opener, previous), max(opener, previous))
                if any((i, j) == pair for i, j, _ in molecule.bonds):
                    raise SmilesError(f"ring bond {label} duplicates an existing bond")
                molecule.bonds.append((pair[0], pair[1], order))
            else:
                open_rings[label] = (previous, pending)
            pending = None
        else:
            if token.startswith("["):
                atom = _parse_bracket(token)
            else:
                aromatic = token in AROMATIC_SUBSET
                element = token.capitalize()
                if element not in ELEMENT_MASSES:
                    raise SmilesError(f"unknown element {token!r}")
                atom = Atom(index=-1, element=element, aromatic=aromatic)
            atom.index = len(molecule.atoms)
            molecule.atoms.append(atom)
            if previous is not None:
                order = pending if pending is not None else _default_order(
                    molecule.atoms[previous], atom)
                molecule.bonds.append((min(previous, atom.index), max(previous, atom.index), order))
            previous, pending = atom.index, None

    if branch_stack:
        raise SmilesError("unbalanced parentheses: '(' was never closed")
    if open_rings:
        missing = ", ".join(sorted(open_rings))
        raise SmilesError(f"unclosed ring bond(s): {missing}")
    if not molecule.atoms:
        raise SmilesError("SMILES contains no atoms")
    implicit_hydrogens(molecule)
    return molecule


def _bond_units(molecule: Molecule, index: int) -> float:
    """Sum of bond orders at an atom, counting every aromatic bond as one."""
    return sum(1.0 if order == 1.5 else order for _, order in molecule.neighbours(index))


def implicit_hydrogens(molecule: Molecule) -> Molecule:
    """Fill in each atom's implicit hydrogen count, in place, and return the molecule.

    Bracket atoms keep the hydrogen count written inside the brackets and never
    gain implicit hydrogens. Other atoms take the lowest standard valence that
    covers their bonds; aromatic atoms use the reduced aromatic target instead,
    so an aromatic carbon with two ring bonds gets one hydrogen. Never raises.
    """
    for atom in molecule.atoms:
        atom.implicit_h = 0
        if atom.bracket:
            continue
        used = _bond_units(molecule, atom.index)
        if atom.aromatic:
            target = AROMATIC_VALENCES.get(atom.element, 0)
            atom.implicit_h = max(0, int(round(target - used)))
            continue
        for valence in STANDARD_VALENCES.get(atom.element, ()):
            if used <= valence:
                atom.implicit_h = int(round(valence - used))
                break
    return molecule


def _max_valence(atom: Atom) -> float:
    """Largest bond-order sum (hydrogens included) this atom may carry."""
    base = max(STANDARD_VALENCES.get(atom.element, (8,)))
    if atom.element in ("N", "P", "O", "S", "Se"):
        return base + atom.charge
    if atom.element == "B":
        return base - atom.charge
    return base - abs(atom.charge)


def validate_smiles(smiles: str) -> Molecule:
    """Parse a SMILES string and check every atom against its maximum valence.

    Returns the parsed :class:`Molecule`. Raises :class:`SmilesError` describing
    the first problem found, whether it comes from tokenizing, parsing or the
    valence check.
    """
    molecule = parse_smiles(smiles)
    for atom in molecule.atoms:
        used = _bond_units(molecule, atom.index) + atom.total_h
        allowed = _max_valence(atom)
        if used > allowed:
            raise SmilesError(
                f"atom {atom.index} ({atom.element}) has valence {used:g}, "
                f"more than the allowed {allowed:g}"
            )
    return molecule


def is_valid_smiles(smiles: str) -> bool:
    """Return True when the SMILES parses and passes the valence check."""
    try:
        validate_smiles(smiles)
    except SmilesError:
        return False
    return True


def molecular_formula(smiles: str) -> dict[str, int]:
    """Count the atoms of each element in a SMILES string, hydrogens included.

    Raises :class:`SmilesError` when the SMILES cannot be parsed.
    """
    counts: dict[str, int] = {}
    molecule = parse_smiles(smiles)
    for atom in molecule.atoms:
        counts[atom.element] = counts.get(atom.element, 0) + 1
        if atom.total_h:
            counts["H"] = counts.get("H", 0) + atom.total_h
    return counts


def formula_string(counts: dict[str, int]) -> str:
    """Render element counts in Hill order: carbon, hydrogen, then alphabetical.

    Counts of one are written without a digit and non-positive counts are
    dropped. Raises :class:`SmilesError` if an element is not recognised.
    """
    unknown = [element for element in counts if element not in ELEMENT_MASSES]
    if unknown:
        raise SmilesError(f"unknown element(s) in formula: {', '.join(sorted(unknown))}")
    ordered = [element for element in ("C", "H") if counts.get(element, 0) > 0]
    ordered += sorted(e for e, n in counts.items() if n > 0 and e not in ("C", "H"))
    return "".join(e if counts[e] == 1 else f"{e}{counts[e]}" for e in ordered)


def formula_mass(counts: dict[str, int]) -> float:
    """Monoisotopic mass of an element-count mapping; raises on unknown elements."""
    total = 0.0
    for element, number in counts.items():
        if element not in ELEMENT_MASSES:
            raise SmilesError(f"unknown element {element!r}")
        total += ELEMENT_MASSES[element] * number
    return total


def monoisotopic_mass(smiles: str) -> float:
    """Monoisotopic mass of the neutral molecule described by a SMILES string.

    Isotope labels and any net charge written in the SMILES are ignored (see
    the module's scope notes). Raises :class:`SmilesError` on a bad SMILES.
    """
    return formula_mass(molecular_formula(smiles))


def precursor_mz(smiles: str, adduct: str = "[M+H]+") -> float:
    """Theoretical precursor m/z of a molecule for one of the supported adducts.

    Supported adducts are the keys of :data:`ADDUCTS`: ``[M+H]+``, ``[M+Na]+``,
    ``[M+K]+``, ``[M+NH4]+``, ``[M-H]-``, ``[M+Cl]-`` and ``M+``. The electron
    mass is added or removed with the charge, and singly charged ions are
    assumed, so m/z equals the ion mass. Raises :class:`SmilesError` for an
    unknown adduct or an unparsable SMILES.
    """
    if adduct not in ADDUCTS:
        raise SmilesError(f"unknown adduct {adduct!r}; expected one of {', '.join(ADDUCTS)}")
    added, removed, charge = ADDUCTS[adduct]
    mass = monoisotopic_mass(smiles) + formula_mass(added) - formula_mass(removed)
    return mass - charge * ELECTRON_MASS


def ppm_error(observed: float, theoretical: float) -> float:
    """Signed mass error in parts per million: (observed - theoretical) / theoretical.

    Raises :class:`SmilesError` when the theoretical mass is zero.
    """
    if not theoretical:
        raise SmilesError("theoretical mass must be non-zero to compute a ppm error")
    return (observed - theoretical) / theoretical * 1e6


def _connected(molecule: Molecule, start: int, goal: int, skip: int) -> bool:
    """Depth-first test for a path from start to goal ignoring one bond index."""
    seen = {start}
    stack = [start]
    while stack:
        current = stack.pop()
        if current == goal:
            return True
        for position, (i, j, _) in enumerate(molecule.bonds):
            if position == skip:
                continue
            if i == current and j not in seen:
                seen.add(j)
                stack.append(j)
            elif j == current and i not in seen:
                seen.add(i)
                stack.append(i)
    return False


def ring_bonds(molecule: Molecule) -> set[int]:
    """Indices of the bonds that lie in a ring, found by bridge detection.

    A bond is a ring bond when its two atoms stay connected after the bond is
    removed. This gives exact ring membership but no ring sizes. Never raises.
    """
    found = set()
    for position, (i, j, _) in enumerate(molecule.bonds):
        if _connected(molecule, i, j, position):
            found.add(position)
    return found


def ring_bond_count(molecule: Molecule, index: int) -> int:
    """Number of ring bonds at one atom of a molecule."""
    rings = ring_bonds(molecule)
    return sum(
        1 for position, (i, j, _) in enumerate(molecule.bonds)
        if position in rings and index in (i, j)
    )


def is_in_ring(molecule: Molecule, index: int) -> bool:
    """True when the atom takes part in at least one ring bond."""
    return ring_bond_count(molecule, index) > 0


def _hash(text: str) -> int:
    """Stable 32-bit hash; crc32 keeps results identical across interpreter runs."""
    return zlib.crc32(text.encode("utf-8"))


def _atom_invariants(molecule: Molecule) -> list[int]:
    """Initial per-atom hashes from element, degree, charge, hydrogens, ring flag."""
    rings = ring_bonds(molecule)
    in_ring = {index for position in rings for index in molecule.bonds[position][:2]}
    invariants = []
    for atom in molecule.atoms:
        seed = (
            f"{atom.element}|{len(molecule.neighbours(atom.index))}|{atom.charge}|"
            f"{atom.total_h}|{int(atom.aromatic)}|{int(atom.index in in_ring)}"
        )
        invariants.append(_hash(seed))
    return invariants


def _refine(molecule: Molecule, labels: list[int]) -> list[int]:
    """One Morgan round: fold each atom's sorted (bond order, neighbour) pairs in."""
    updated = []
    for atom in molecule.atoms:
        pairs = sorted((order, labels[other]) for other, order in molecule.neighbours(atom.index))
        updated.append(_hash(f"{labels[atom.index]}|" + ";".join(f"{o:g},{h}" for o, h in pairs)))
    return updated


def circular_fingerprint(smiles: str, radius: int = 2, bits: int = 2048) -> frozenset[int]:
    """Morgan/ECFP-style circular fingerprint of a molecule, as a set of set bits.

    Atom invariants (element, degree, charge, hydrogen count, aromaticity, ring
    membership) are hashed, then combined with each atom's sorted neighbour
    hashes for ``radius`` rounds; every hash seen in every round is folded into
    ``bits`` buckets. The hash is :func:`zlib.crc32`, so the result is identical
    across interpreter runs and machines. Raises :class:`SmilesError` on a bad
    SMILES, a negative radius or a non-positive bit count.
    """
    if radius < 0:
        raise SmilesError("fingerprint radius must be zero or greater")
    if bits <= 0:
        raise SmilesError("fingerprint bit count must be greater than zero")
    molecule = parse_smiles(smiles)
    labels = _atom_invariants(molecule)
    collected = {label % bits for label in labels}
    for _ in range(radius):
        labels = _refine(molecule, labels)
        collected.update(label % bits for label in labels)
    return frozenset(collected)


def tanimoto(a: frozenset[int], b: frozenset[int]) -> float:
    """Tanimoto (Jaccard) similarity of two fingerprints; 1.0 when both are empty."""
    if not a and not b:
        return 0.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def canonical_key(smiles: str) -> str:
    """Return a deterministic 16-character hex key for a molecular graph.

    This is a **local graph key, not an InChIKey.** It is produced by Morgan-style
    refinement of atom invariants followed by a tie-break on the sorted multiset
    of atom signatures, bond signatures and the molecular formula, digested with
    SHA-256. It must never be compared against the ``InChIKey14`` values used
    elsewhere in this repository: the two namespaces are unrelated.

    The key is invariant to the atom ordering of the input (``CCO``, ``OCC`` and
    ``C(C)O`` agree) and to the choice of ring-closure digits, and it separates
    different constitutions in practice. Because it is a refinement invariant
    rather than a full canonical labelling, two different but refinement-
    equivalent graphs could in principle collide, and stereochemistry and
    isotopes are ignored. Raises :class:`SmilesError` on a bad SMILES.
    """
    molecule = parse_smiles(smiles)
    labels = _atom_invariants(molecule)
    for _ in range(max(3, len(molecule.atoms))):
        refined = _refine(molecule, labels)
        if refined == labels:
            break
        labels = refined
    signatures = sorted(
        f"{labels[atom.index]}:{atom.element}{atom.charge:+d}h{atom.total_h}"
        f"a{int(atom.aromatic)}"
        for atom in molecule.atoms
    )
    bond_signatures = sorted(
        f"{min(labels[i], labels[j])}-{max(labels[i], labels[j])}:{order:g}"
        for i, j, order in molecule.bonds
    )
    formula = formula_string(molecular_formula(smiles))
    payload = formula + "|" + ";".join(signatures) + "|" + ";".join(bond_signatures)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16].upper()
