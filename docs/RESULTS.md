# Results and traceability

Rule: every number in the poster or write-up appears here, with the run that produced it.
All scores use the corrected scorer (tautomer-canonical InChIKey14 on both truth and prediction, as the official
metric); see "Validation lessons" for the two bugs found and fixed.

## Hold-out definition (strict)
Built by `src/casmi_eval.py` (`make_holdout`, seed 0) from the competition `train.parquet`. 150 structures,
331 spectra (median 2 per molecule; real test: 3): RIKEN 115, enveda-np-examples 35. Every spectrum of a held-out
structure is removed from the reference data the pipeline searches ("class 2"). Structures present in the external
spectral libraries the pipeline uses (GNPS rebuild, 147,414 structures; MassBank harmonized, 18,316) are excluded;
only C/H/N/O/S/P/halogen formulas with monoisotopic mass 157–1,159 Da are kept.
**Clean subset (126):** molecules whose measured precursor mass agrees with the labelled structure (|error| ≤ 10 ppm),
matching the cleaning applied to the real test. Builder option `max_ppm_error=10` now applies this at build time.

Caveats: (1) some public models in the pipeline were trained on the full training data; (2) the hold-out has no
"class 3" (novel) molecules. Absolute scores are therefore optimistic relative to the leaderboard (0.495); the
hold-out is used to compare changes (A vs B), not to predict the leaderboard.

## R1. Baseline: public 0.495 pipeline
| ID | Set | MRR@25 | Top-1 | Top-5 | Top-25 | Produced by | Date |
|---|---|---|---|---|---|---|---|
| R1a | Strict, all 150 | 0.589 | 69 | – | 127 | strict hold-out run; `results/holdout_scores_strict_fixed.csv` | 2026-11-23 |
| **R1b** | **Strict, clean 126** | **0.690** | 68 | 111 | 125 | same | 2026-11-23 |
| ref | Public leaderboard (~125 hidden molecules) | 0.495 | – | – | – | Kaggle submission 58517542 (notebook author's account) | 2026-11-18 |

## R2. Layer-by-layer ablation (strict hold-out)
| Layer (cumulative) | MRR, all 150 | MRR, clean 126 | Top-1 (clean) | Top-5 (clean) | Top-25 (clean) |
|---|---|---|---|---|---|
| 0.465 base pipeline | 0.594 | 0.697 | 71 | 115 | 125 |
| + V2 neural consensus | 0.598 | 0.700 | 71 | 116 | 125 |
| + ranks 2–25 at neural weight 0.75 | 0.593 | 0.694 | 71 | 114 | 125 |
| + fragment check + merge | **0.604** | **0.707** | 71 | 117 | 125 |
| + mass rule | 0.601 | 0.703 | 70 | 117 | 125 |
| + neighbour network | 0.601 | 0.703 | 70 | 117 | 125 |
| + external-library overlay | 0.599 | 0.701 | 70 | 118 | 125 |
| + FR 3-25 + P5 tail (final) | 0.589 | 0.690 | 68 | 111 | 125 |

Source: `results/holdout_scores_strict_fixed.csv`. One molecule moving between rank 1 and 2 changes MRR by
~0.004 on 126 molecules. Observation to confirm on a second hold-out: the last stage (FR 3-25 + P5 tail) lowers
MRR by 0.011 and top-5 from 118 to 111; the best intermediate layer beats the final output by 0.017.

## R2b. Replication on a second hold-out (seed 1)
Same definition, built with `max_ppm_error=10` (all 150 mass-consistent): RIKEN 115, enveda-np-examples 35,
323 spectra, median 2 per molecule. Source: `results/holdout_scores_strict_seed1.csv`.

| Layer (cumulative) | MRR@25 | Top-1 | Top-5 | Top-25 |
|---|---|---|---|---|
| 0.465 base pipeline | 0.741 | 94 | 140 | 147 |
| + V2 neural consensus | 0.747 | 94 | 138 | 147 |
| + ranks 2–25 at neural weight 0.75 | 0.740 | 94 | 134 | 147 |
| + fragment check + merge | **0.758** | 94 | 140 | 147 |
| + mass rule / neighbour network | 0.758 | 94 | 140 | 147 |
| + external-library overlay | 0.758 | 94 | 141 | 147 |
| + FR 3-25 + P5 tail (final) | 0.749 | 92 | 139 | 147 |

**Replicated on both hold-outs:** the fragment check + merge helps (+0.013 / +0.018 over the 0.75 step), and the
final FR 3-25 + P5 tail stage lowers MRR (−0.011 on seed 0 clean, −0.009 on seed 1; top-1 −2 on each).

## R5. Leaderboard test: 0.495 pipeline without FR 3-25 and P5 tail
Notebook `casmi26_no_fr_p5` (the 0.495 notebook with only those two cells disabled), version 3, submitted
2026-11-23. **Public LB 0.491** vs 0.495 for the unchanged notebook (−0.004, about one molecule; public-board noise
is roughly ±0.004). The hold-out predicted a gain (+0.009 to +0.011); the board did not confirm it.

**Interpretation.** The hold-out contains only molecules whose structures are in public databases ("class 2"),
where retrieval is almost solved (125/126 in the top 25). The hidden test is timsTOF data and also contains novel
("class 3") molecules that are in no database. Late layers that insert newly generated candidates (P5) can help on
class 3 but cannot help, and only add noise, on class 2. Conclusion for the method: the hold-out is reliable for
pipeline correctness and error diagnosis, not for layer-level decisions; those must be tested on the board.

## R6. Strongest public pipeline on our account
`CASMI26 LB 0.509 | 47.7M Virtual Natural Products` (ishankarnick), run verbatim, version 1, submitted 2026-11-24:
**public LB 0.509**. It adds to the 0.500 public stack (APRIOR + UNIQ + FR after P5) a natural-product-likeness
model (NPX), a demotion of synthetic-library structures (E180X) and a "virtual natural-product tier": every
single-step derivative of the 710,701 pool structures (~47.7M), scored against the spectrum and merged into ranks
2–5. Its largest new piece is candidate generation for novel structures, consistent with R5: the remaining gap
on the real test is class-3 retrieval, which a class-2 hold-out cannot measure.

## R3. Where the errors are (clean 126)
- Retrieval is essentially solved for this kind of molecule: the true structure is in the top 25 for 125 of 126.
- Ranking is the gap: top-1 68 of 126 (54%), top-5 111 of 126 (88%).
- On all 150, 23 misses are 22 of the 24 mass-inconsistent molecules plus 1 clean one; the inconsistent ones are
  label/adduct errors in the source libraries and are excluded from the real test.

## R4. Candidate-database expansion with COCONUT 2.0 (negative result)
COCONUT 2.0 (Zenodo 10.5281/zenodo.13897048, CC BY 4.0, 695,133 molecules / 473,936 InChIKey14) adds a median of
5 candidates per ±10 ppm window to the pipeline's 710,701-structure pool (median 58). Injecting the 3–5 COCONUT
candidates most similar (Morgan-2 Tanimoto) to the pipeline's top-3 guesses at ranks 5–22 gave **no gain**
(0.690 → 0.687–0.690; best layer 0.707 → 0.704–0.707), because the pool already contains 125 of 126 answers.
The apparent "18 structures missing from the pool" came from the scorer bug below (tautomer forms).

## Validation lessons (for the write-up)
1. **Mass-inconsistent spectra.** The first strict hold-out contained 24 molecules whose recorded precursor mass
   disagreed with the labelled structure (median 107 ppm); the real test removes these. Fixed with
   `max_ppm_error=10`.
2. **Scorer key mismatch.** The first scorer compared a tautomer-canonical key for predictions with the stored
   (non-canonical) InChIKey of the truth, under-counting correct answers (clean MRR 0.574 instead of 0.690) and
   creating a false "missing from database" diagnosis. Fixed: both sides are keyed from SMILES with the same function.
Both were caught by checking surprising results against an independent signal, not by the headline score.
