# Results and traceability

Rule: every number in the poster or write-up appears here, with the run that produced it.

## Hold-out definitions
Built by `src/casmi_eval.py` (`make_holdout`, seed 0) from the competition `train.parquet`.
Every spectrum of a held-out structure is removed from the reference data the pipeline searches ("class 2").

| Hold-out | Structures | Spectra | Source libraries | Extra filters |
|---|---|---|---|---|
| **Easy** | 150 | 361 | enveda-np-examples 150 | none |
| **Strict** | 150 | 331 | riken 115, enveda-np-examples 35 | structure absent from the external spectral libraries the pipeline uses (GNPS rebuild, 147,414 structures; MassBank harmonized, 18,316); C/H/N/O/S/P/halogens only; monoisotopic mass 157–1,159 Da |

Median spectra per molecule: 2 (real test: 3). Caveat: some public models in the pipeline were trained on the full
training data, so absolute scores are somewhat optimistic; the hold-outs are used to compare changes (A vs B).

## R1. Baseline: public 0.495 pipeline on the hold-outs
| ID | Hold-out | MRR@25 | Top-1 | Top-5 | Top-25 | Produced by | Date |
|---|---|---|---|---|---|---|---|
| R1a | Easy | 0.827 | 113 | 137 | 140 | `notebooks/holdout_run` (easy), cell "HOLD-OUT SCORES"; `results/holdout_scores_easy.csv` | 2026-11-22 |
| R1b | **Strict** | **0.489** | 56 | 95 | 108 | `notebooks/holdout_run` (strict), same cell; `results/holdout_scores_strict.csv` | 2026-11-22 |
| **R1c** | **Strict, mass-consistent (126; \|ppm\| ≤ 10)** | **0.574** | 55 | 94 | 107 | same run, rescored; `results/holdout_scores_strict_clean.csv` | 2026-11-22 |
| ref | Public leaderboard (~125 hidden molecules) | 0.495 | – | – | – | Kaggle submission 58517542 (notebook author's account) | 2026-11-18 |

Finding: the easy hold-out is inflated (its molecules are in the external libraries); the strict hold-out reproduces
the public leaderboard (0.489 vs 0.495) and is the benchmark used from here on.

## R2. Layer-by-layer ablation (strict hold-out)
| Layer (cumulative) | MRR, all 150 | MRR, clean 126 | Top-5 (clean) | Top-25 (clean) |
|---|---|---|---|---|
| 0.465 base pipeline | 0.490 | 0.575 | 98 | 107 |
| + V2 neural consensus | 0.492 | 0.578 | 99 | 107 |
| + ranks 2–25 at neural weight 0.75 | 0.489 | 0.574 | 97 | 107 |
| + fragment check + merge | 0.499 | **0.586** | 99 | 107 |
| + mass rule | 0.496 | 0.582 | 99 | 107 |
| + neighbour network | 0.494 | 0.580 | 100 | 107 |
| + library overlay, FR 3-25, P5 tail (final) | 0.489 | 0.574 | 94 | 107 |

Sources: `results/holdout_scores_strict.csv`, `results/holdout_scores_strict_clean.csv`. One molecule moving between rank 1
and 2 changes MRR by ~0.003–0.004, so most differences are noise; the last stage lowers top-5 on both sets (101→95, 100→94),
a consistent but small signal worth re-testing on a second hold-out.

## R3. Error analysis
**Hold-out artifact found and fixed.** All 22 "wrong formula" misses on the 150-molecule set had a measured precursor mass
inconsistent with the labelled structure (median error 107 ppm; found molecules: 0.8 ppm). The real test removes such
spectra, so the hold-out builder now keeps only spectra with |precursor_error_ppm| ≤ 10 (`make_holdout(max_ppm_error=10)`).

**On the 126 mass-consistent molecules (19 misses):**
| Cause of miss | Molecules |
|---|---|
| Right formula proposed, true structure **not in the 710,701-structure candidate pool** | 18 |
| Right formula, in pool, ranked below 25 | 1 |
| Wrong formula | 0 |

Simple baseline for comparison: ranking pool structures in a ±10 ppm window by popularity + natural-product flags puts the
true structure at rank 1 for 23 / 126 (pipeline: 55), top-5 63 (pipeline: 94), top-25 94 (pipeline: 107).

**Conclusion.** On test-like data, the pipeline's ceiling is set by candidate-database coverage (18 of 126 = 14% unreachable,
MRR ceiling 0.85), and within reach the ranking gap is 107 retrieved vs 55 at rank 1. Planned next experiment: measure how
many unreachable structures a public natural-product database (COCONUT 2.0) would add, and at what cost in extra candidates.
