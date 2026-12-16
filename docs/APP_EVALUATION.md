# Evaluate the reference-library search

The browser demo uses five hand-written reference peak lists and a hand-written query. The compounds and SMILES illustrate same-mass candidates, and all demo intensities and fragment peaks are synthetic. These examples check the search workflow and ranking logic.

From the repository root, run:

```bash
python src/evaluate_reference_demo.py
```

The default run checks that benzyl alcohol and p-cresol place first among three same-mass references in their respective controlled queries. It also checks a unique-mass reference and a query outside all reference mass windows. The expected result is three rank-1 hits and no candidates for the out-of-window query. These outcomes are regression checks. The historical CASMI scores come from a separate pipeline and dataset.

## Evaluate measured spectra

Export the library as a JSON array of records using the schema in [reference_demo.json](../examples/reference_demo.json). A measured query file uses this format:

```json
[
  {
    "id": "held-out-spectrum-1",
    "expected_id": "reference-entry-id",
    "query": {
      "precursor_mz": 109.0648,
      "peaks": [[65.0387, 20], [77.0386, 80]]
    }
  }
]
```

Use stable ground-truth structure identifiers to map each query to the corresponding reference ID. The evaluator matches exact reference IDs. Keep one reference ID per structure for this evaluation so additional spectra from a structure do not compete with the designated answer. The search expects centroided spectra in a comparable ion mode and adduct, with positive intensities. Use independent query acquisitions, remove exact duplicates, and record the reference library version. Include a separate set of queries whose structures are absent from the library by setting their `expected_id` to `null`. Choose mass and fragment tolerances on a validation split before measuring test performance.

```bash
python src/evaluate_reference_demo.py \
  --library reference.json --cases held_out_queries.json \
  --mass-tolerance-ppm 20 --fragment-tolerance-da 0.02 --limit 10
```

The JSON includes the rank and returned candidate count for each query, top-1 and top-k hit counts, and MRR at the requested cutoff. A labeled query with no correct returned candidate contributes zero. Queries with `expected_id: null` are counted separately, including how many returned any candidate. A structure that has no representation in the reference library requires an open-set evaluation or a separate structure-generation method.

## Check the search against measured peak lists

A separate integration case uses three MassBank records. The paracetamol query (HCD at 60% nominal collision energy) is scored against a distinct paracetamol reference (CID at 35%) and a caffeine distractor. Caffeine is outside the precursor tolerance, so this checks real-spectrum input, mass filtering, and peak alignment. One query with one in-window candidate cannot assess discrimination or estimate generalization.

```bash
python src/evaluate_reference_demo.py \
  --library examples/reference_massbank.json --cases examples/queries_massbank.json
```

The expected result is one candidate, paracetamol at rank 1, with four matched peaks. All three records use positive ESI and the [M+H]+ adduct. The JSON retains the reported precursor values, fragment m/z values, and relative intensities. The spectrum records are by M. Stravs, E. Schymanski and H. Singer, Department of Environmental Chemistry, Eawag (© 2012 Eawag, Dübendorf, Switzerland), and are marked **CC BY** by MassBank.

| Role | MassBank record |
|---|---|
| Paracetamol reference | [MSBNK-Eawag-EA024301](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Eawag-EA024301) |
| Caffeine reference | [MSBNK-Eawag-EA030304](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Eawag-EA030304) |
| Paracetamol query | [MSBNK-Eawag-EA024311](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Eawag-EA024311) |
