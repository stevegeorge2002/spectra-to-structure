# Results and traceability

Rule: every number in the poster or write-up appears here, with the run that produced it.

| ID | What | Metric | Value | Data / split | Produced by (file or notebook + version) | Date |
|---|---|---|---|---|---|---|
| R1 | 0.495 public pipeline, all layers | MRR@25 | _pending_ | hold-out, 150 structures, seed 0, class 2 | `notebooks/holdout_run.ipynb`, cell "HOLD-OUT SCORES" | |
| R2 | 0.495 pipeline, per-layer ablation | MRR@25 | _pending_ | same | `results/holdout_scores.csv` | |

## Hold-out definition
Built by `src/casmi_eval.py` (`make_holdout`, seed 0): structures chosen first from the timsTOF natural-product
library (enveda-np-examples), then RIKEN; 1–16 spectra per molecule (median ≈ 2–3); every spectrum of a held-out
structure removed from the training/reference data ("class 2").
Caveat: some public models in the pipeline were trained on the full training data, so absolute scores are optimistic;
the hold-out is used to compare changes (A vs B).
