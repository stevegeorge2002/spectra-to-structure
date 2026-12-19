# Molecule identification from tandem mass spectra

CS6180 Foundations of Generative AI, final project (Northeastern University, Fall 2026).
Team: Shikha Sen, Steve George, Tridev Prabhu.

## Run the reference-search app

Start the local app with Python 3.10 or later and open [http://127.0.0.1:8000](http://127.0.0.1:8000).

```bash
python src/reference_app.py
```

Load the bundled example or search your own tandem mass spectrum against a reference library. The app uses a precursor-mass and fragment-similarity baseline. It can prepare an evidence-only prompt offline or, when an OpenAI-compatible endpoint is configured, request an optional model reranking after explicit consent. See the [app guide](docs/REFERENCE_APP.md) for input formats and the [evaluation notes](docs/APP_EVALUATION.md) for reproducible checks.

## Problem
A mass spectrometer weighs a molecule, breaks it into fragments and weighs the pieces (an MS/MS spectrum).
Given those spectra, we rank candidate molecular structures (SMILES) so the true structure comes first.
Task and data: the Enveda CASMI 2026 Kaggle competition (metric: MRR@25 on the InChIKey14).

## Method

Two parts. Our contrastive dual encoder (spectrum Transformer + molecule graph network, trained on same-formula hard negatives) ranks PubChem candidates for Class 2 molecules: MRR@25 0.561 vs 0.058 for a fingerprint baseline on 200 development molecules. Second, the evaluated public CASMI pipeline retrieves candidates by precursor mass and reranks them in successive stages. We assessed the contribution of V2 neural consensus, fragment checking, and later ranking changes on two matched-by-checkpoint hold-outs. The [final write-up](docs/FINAL_WRITEUP.md) shows the architecture, split protocol, and limitations.

## Results
Headline: on our clean hold-out the right structure is in the top 25 for 125/126 molecules but at rank 1 for only 68; best public leaderboard score 0.509.
The dual encoder's training and evaluation code, the Kaggle competition stack (private MRR@25 0.398 vs 0.364 baseline) and the team's final report are in Shikha Sen's companion repository: [https://github.com/shikha-geeka-chad/Final-Project-CS-6180](https://github.com/shikha-geeka-chad/Final-Project-CS-6180) (dual encoder: [`train/pod_early/experiments/class2_dual_encoder_pubchem_v2/`](https://github.com/shikha-geeka-chad/Final-Project-CS-6180/tree/main/train/pod_early/experiments/class2_dual_encoder_pubchem_v2); final report: `report/Final Report.pdf`; leaderboard archive: `analysis/leaderboard_scores.csv`). This repository holds the hold-out audit, validation tools and rank analysis.
Every reported number is listed with the file and command that produced it in [`docs/RESULTS.md`](docs/RESULTS.md).

## Repository layout
```
src/            app server, reference search, and capstone evaluation tools
web/            browser frontend
examples/       app fixtures with source and evaluation notes
notebooks/      placeholder for the original Kaggle notebooks
results/        committed aggregate hold-out CSVs
docs/           write-up, results traceability, and evaluation instructions
```

## Install
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Reproduce the headline comparisons

From the repository root, run this command with Python 3. It reads the committed aggregate CSVs and recomputes the stage deltas and rank-1 decomposition. No additional packages or data downloads are needed for this step.

```bash
python src/summarize_holdouts.py
```

An end-to-end rerun requires the original evaluation and pipeline notebooks, the split manifests, model checkpoints, and raw predictions. The repository currently contains aggregate results and [paired-rank analysis code](docs/RANK_ANALYSIS.md) for use with exported molecule-level ranks. See [Results and traceability](docs/RESULTS.md) for the source checkpoint names.

## Build and score a hold-out

With the competition `train.parquet` downloaded from Kaggle (RDKit required), build a structure-held-out
validation set and score any `submission.csv` against it with the official metric's keying:

```bash
python src/casmi_eval.py holdout --train train.parquet --out hcomp --n 150 --seed 0 --strict ext_meta.parquet spectra.parquet
python src/casmi_eval.py score --submission submission.csv --truth hcomp/pseudo_truth.csv
```

`--strict` excludes structures found in the given external libraries and applies the natural-product and 10 ppm
filters used for the reported hold-outs. The reported split membership came from the Kaggle runs on 2026-11-23/24;
a rebuild with a different pandas/NumPy version may draw different molecules.

## Score prediction exports

Given a truth CSV and two checkpoint exports from the same split, compute MRR@25 and top-1, top-5, and top-25 hit counts. Use `--input-format smiles` to canonicalize both sides with RDKit. The default accepts already tautomer-canonical InChIKey14 exports.

```bash
python src/score_exports.py truth.csv before.csv after.csv --input-format smiles --paired paired_ranks.csv
python src/rank_analysis.py paired_ranks.csv --details rank_changes.csv
python -m unittest discover -s tests -v
```

See [prediction export formats](docs/RANK_ANALYSIS.md#score-checkpoint-exports) for the input schemas. The historical prediction exports and split manifests are required to recompute the original scores at molecule level.

## Data
The competition data (`train.parquet`, `test.parquet`) comes from [Enveda CASMI 2026 on Kaggle](https://www.kaggle.com/competitions/enveda-casmi26-molecule-id-mass-spectra) and is licensed CC BY-NC 4.0.
It is **not** stored in this repository: download it from Kaggle after accepting the competition rules.
Public reference libraries and models used are credited in `docs/RESULTS.md`.

## Credits
Parts of the evaluated pipeline come from public Kaggle notebooks (Apache 2.0); each is credited where used.
