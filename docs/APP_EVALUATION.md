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

## Evaluate a measured exact-mass-isomer benchmark

The repository also includes seven positive-ESI, [M+H]+ MS/MS queries and four reference spectra from MassBank. The set covers catechol versus hydroquinone and salicylic acid versus 4-hydroxybenzoic acid: each pair has the same molecular formula and precursor mass, so both candidates pass the mass filter and fragment similarity must distinguish them. Query and reference accessions are distinct; several records are collision-energy series from the same contributing laboratory, so this is a small validation fixture, not an independent population-level test.

Run the deterministic baseline with:

```bash
python src/evaluate_reference_demo.py \
  --library examples/massbank_isomer_library.json \
  --cases examples/queries_massbank_isomers.json \
  --mass-tolerance-ppm 20 --fragment-tolerance-da 0.02 --limit 10
```

At those settings, the current baseline gets 6/7 queries at rank 1, all 7 within the top two candidates (MRR@10 = 0.9286). The hydroquinone query at 30 V ranks catechol first, exposing a useful collision-energy/isomer confusion case. These results describe only this curated set; they do not establish generalization or prove that an LLM improves ranking. A regression test preserves this benchmark result.

To compare a configured model against that baseline, set `SPECTRA_LLM_BASE_URL`, `SPECTRA_LLM_MODEL` and `SPECTRA_LLM_API_KEY` in the local environment, then run:

```bash
python src/evaluate_model.py \
  --library examples/massbank_isomer_library.json \
  --cases examples/queries_massbank_isomers.json \
  --mass-tolerance-ppm 20 --fragment-tolerance-da 0.02 --limit 10 \
  --confirm-external-processing
```

The explicit confirmation flag is required because this sends each query spectrum and its retrieved candidates to the configured endpoint (seven requests for this fixture). The JSON compares top-1, top-k and MRR for deterministic and model ranks over the same candidate sets. It records no API key or provider response text. The model's explanations are not scientific validation; review rankings and reasons, keep the baseline unchanged, and evaluate more independent spectra before drawing conclusions. No live-provider result is claimed here.

The records were retrieved from the MassBank API (release v2026.11.4) on 2026-12-16. Peak m/z and relative intensity (`rel`) values and precursor m/z are retained from the source records. All records below are marked **CC BY** by MassBank:

| Contributor and attribution | Reference records | Query records |
|---|---|---|
| BGC, Helmholtz Zentrum München | [RP012002](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BGC_Munich-RP012002), [RP017002](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BGC_Munich-RP017002) | [RP012001](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BGC_Munich-RP012001), [RP011901](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BGC_Munich-RP011901), [RP011902](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BGC_Munich-RP011902) |
| Björn Ehlig, Ole Lessmann, Kevin S. Jewell and Arne Wick | [CSL23111027462](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BAFG-CSL23111027462), [CSL2311094201](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BAFG-CSL2311094201) | [CSL23111027461](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BAFG-CSL23111027461), [CSL23111027463](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-BAFG-CSL23111027463) |
| M. Stravs, E. Schymanski, H. Singer and N. Thomaidis, Eawag / University of Athens | — | [EQ369601](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Eawag-EQ369601), [EQ369602](https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Eawag-EQ369602) |
