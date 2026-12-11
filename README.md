# Molecule identification from tandem mass spectra

CS6180 Foundations of Generative AI, final project (Northeastern University, Fall 2026).
Team: Shikha Sen, Steve George, Tridev Prabhu.

## Problem
A mass spectrometer weighs a molecule, breaks it into fragments and weighs the pieces (an MS/MS spectrum).
Given those spectra, we rank candidate molecular structures (SMILES) so the true structure comes first.
Task and data: the Enveda CASMI 2026 Kaggle competition (metric: MRR@25 on the InChIKey14).

## Method (summary)
- Candidate retrieval: known structures within a narrow mass window (PubChem / library).
- Ranking: a spectrum–structure dual encoder trained against same-formula look-alikes (hard negatives).
- Baseline and context: the public 0.495 Kaggle pipeline, evaluated on our own held-out validation set.
See the [final write-up](docs/FINAL_WRITEUP.md) for the evaluated pipeline, split protocol and limitations.

## Results
Every reported number is listed with the file and command that produced it in [`docs/RESULTS.md`](docs/RESULTS.md).

## Repository layout
```
src/            reusable code (evaluation, data splits, models)
notebooks/      Kaggle / exploration notebooks (outputs cleared)
results/        small result files (CSV/JSON tables), never raw data
docs/           method notes, results table, poster and write-up drafts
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

## Data
The competition data (`train.parquet`, `test.parquet`) comes from the Kaggle competition
"Enveda CASMI 2026 – Molecule ID From Mass Spectra" and is licensed CC BY-NC 4.0.
It is **not** stored in this repository: download it from Kaggle after accepting the competition rules.
Public reference libraries and models used are credited in `docs/RESULTS.md`.

## Credits
Parts of the evaluated pipeline come from public Kaggle notebooks (Apache 2.0); each is credited where used.
