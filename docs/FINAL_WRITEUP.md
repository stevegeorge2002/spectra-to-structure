# Spectra to Structure
## Retrieval is solved, ranking is not: identifying molecules from tandem mass spectra

Shikha Sen, Steve George, and Tridev Prabhu  
Khoury College of Computer Sciences, Northeastern University  
CS6180 Foundations of Generative AI · Fall 2026  
Advisor Prof. Jiaji Huang

### Problem

Tandem mass spectra capture the masses and intensities of molecular fragments. Similar molecules can yield similar spectra, leaving many plausible structures for any given observation. This project evaluates whether reranking can move the labelled structure toward the top of a list of up to 25 candidates in the Enveda CASMI 2026 benchmark, and which changes help or hurt once retrieval coverage is high.

### Our model: a contrastive dual encoder for Class 2 ranking

The test set mixes three problems: Class 1 (a reference spectrum exists), Class 2 (the structure is in PubChem but has no public spectrum) and Class 3 (a novel structure). Class 1 is handled by library matching without a neural network: references within ±10 ppm and the same ion mode are shortlisted by cosine similarity (top 50) and reranked by weighted spectral entropy at 0.05 Da. Against 709,208 reference spectra it ranks the correct structure first for 2,466 of 2,567 structures (development MRR 0.972). For Class 3, a rule-based mutator of top candidates reaches about 0.07 MRR and is only a hedge.

Our main model targets Class 2. For each query, every PubChem structure inside the precursor mass window is scored by a CLIP-style dual encoder:

```mermaid
flowchart LR
  S["Spectrum: peaks as tokens"] --> T1["4-layer Transformer"] --> E1["256-d spectrum embedding"]
  M["Candidate molecule"] --> T2["GINE graph network, 4 rounds + 512-bit fingerprint"] --> E2["256-d structure embedding"]
  E1 --> C["Cosine similarity → rank top 25"]
  E2 --> C
```

Training uses hard negatives: for each spectrum, the true structure is contrasted with 6 same-formula isomers, 2 same-mass structures and the other structures in the batch (191). The InfoNCE loss has four terms: a hard term over the 8 mined negatives with a margin, a residual term that subtracts what same-formula twins share, a batch term, and an auxiliary fingerprint term. Three epochs over 2.54M training spectra (about 275K structures) took 56 minutes on one RTX 5090.

| Ranker (same 200 Class 2 molecules) | MRR@25 | Correct at rank 1 |
|---|---:|---:|
| Fingerprint baseline | 0.058 | 8 |
| Dual encoder V1 | 0.389 | – |
| Dual encoder V2 | 0.465 | – |
| Dual encoder V3 (same-formula negatives) | 0.561 | 85 |

The true structure falls inside the candidate window for 197 of 200 molecules for every version, so the gains come from ranking, consistent with the pipeline audit below. These are development numbers: the same-formula idea was motivated by V2 errors on these molecules, so 0.561 is optimistic; possible overlap with training could not yet be ruled out because the original evaluation key lists are missing; negatives were mined from 1.76M of PubChem's ~106M structures; and natural products are much harder (about 0.18). Six further ideas, including fingerprint-bit prediction, test-time centring and natural-product fine-tuning, did not help and are reported as negative results.

### Pipeline audit: architecture

```mermaid
flowchart TD
  A["Tandem mass spectra"] --> B["Retrieve candidates by precursor mass"]
  B --> C["Public base ranking and V2 neural consensus"]
  C --> D["Neural reweighting and fragment check"]
  D --> E["Mass rule and neighbour network"]
  E --> F["External-library overlay, FR 3–25 and P5 tail"]
  F --> G["Up to 25 ranked SMILES per molecule"]
  G --> H["Score saved checkpoints on matched hold-out IDs"]
  T["Hold-out truth structures"] --> H
```

### Method and evaluation

We evaluated successive checkpoints of a public CASMI ranking pipeline. It retrieves candidates using precursor mass. The comparisons start with the public base pipeline referred to as the “0.465 base” in the run logs. The local scores below are from our hold-outs. We add V2 neural consensus, adjust the neural weight on ranks 2–25 to 0.75, and then apply fragment checking and merging. Later checkpoints apply a mass rule and a neighbour network. The final output adds the external-library overlay, FR 3–25 and the P5 tail. The three final stages are observed as a bundle in the committed hold-out tables.

Both splits come from competition training data. The seed 0 strict split originally contained 150 structures and 331 spectra. We report its 126 mass-consistent molecules. Seed 1 contains 150 mass-consistent structures and 323 spectra. The mass consistency rule requires absolute precursor error at or below 10 ppm. For each held-out structure, all its spectra were removed from the searchable reference set. Structures present in the external GNPS and MassBank libraries used by the pipeline were excluded. The two splits represent class 2 molecules.

For each molecule, we compare tautomer-canonical InChIKey14 values derived from both prediction and truth. The first correct rank contributes its reciprocal to MRR@25. A miss in the first 25 ranks contributes zero. We also count matches within the first 1, 5 and 25 ranks. The original validation exposed two issues. The mass filter removed inconsistent precursor labels, and applying the same tautomer canonicalization to both sides corrected an artificial shortfall in measured retrieval.

### Results

| Checkpoint | Seed 0 clean (126) | Seed 1 (150) |
|---|---:|---:|
| Public base pipeline | 0.6967 | 0.7405 |
| V2 neural consensus | 0.6999 | 0.7466 |
| Neural weight 0.75 on ranks 2–25 | 0.6941 | 0.7397 |
| Fragment check + merge | 0.7070 | 0.7578 |
| After neighbour network | 0.7013 | 0.7580 |
| Final output | 0.6897 | 0.7486 |

*Values are MRR@25 from the two committed aggregate exports. The table shows selected checkpoints.*

Fragment checking and merging improved MRR@25 by **0.0129** and **0.0181** over the preceding checkpoint. The final output then gave up **0.0116** and **0.0094** relative to the checkpoint after the neighbour network. It placed two fewer correct structures first in each split. Dividing that loss by each split size gives rank-1 contributions of −0.0159 and −0.0133. Ranks 2–25 partly offset those losses, contributing +0.0043 and +0.0039. Top-5 counts also fell, by seven and two, while top-25 counts stayed at 125 and 147. These are net counts. Individual gains and losses may cancel.

On seed 0 clean, the final pipeline returned the correct structure in the top 25 for 125 of 126 molecules and at rank 1 for 68. Expanding the candidate pool with comparable-mass COCONUT 2.0 structures yielded no improvement in the tested insertion scheme (final output MRR approximately 0.690 before expansion and 0.687–0.690 across expansions). On this hold-out, changes in ordering offered more room for improvement than this candidate expansion.

Our best public leaderboard score was **0.509** (MRR@25 on about 31% of the hidden test), from the strongest public pipeline at the time, which adds a tier of single-step virtual derivatives of known structures aimed at novel molecules. This is consistent with our hold-out findings: retrieval of known structures is nearly solved, so remaining leaderboard gains come from Class 3 coverage and ranking. A separate Kaggle run disabled the FR and P5 steps together on the public 0.495 pipeline and scored 0.491. Those two leaderboard runs changed a different set of steps than the local final-checkpoint comparison. They also scored against a different population. The results do not isolate either stage or establish why the leaderboard score decreased.

### Limitations and related work

The hold-outs exclude novel class 3 molecules. Some public models trained on the full competition training data, so excluding a structure from searchable spectra does not establish that the model never saw it. We use these splits for same-set comparisons across checkpoints. They do not estimate performance on molecules absent from model training. The aggregate exports do not identify which molecules changed rank. Paired predictions would let us check per-molecule rank changes and estimate uncertainty within each split.

SIRIUS 4 is a related spectrum-to-structure tool that combines fragmentation trees with learned molecular fingerprint prediction for database search. GNPS supplies community-curated tandem mass spectra for reference matching. Our experiments used the public CASMI pipeline as the baseline and focused on how individual checkpoints change candidate ordering under a fixed scoring protocol. Our dual encoder follows the contrastive spectrum–structure retrieval line (CLIP-style embedding of spectra and molecules) but adds same-formula hard negatives, the hardest case for mass-based retrieval. Generative de novo methods such as DiffMS target Class 3 but reach only about 2% exact top-1 on MassSpecGym, which is why we focused on ranking database candidates. The planned fingerprint/V2/V3 comparison on a training-disjoint set remains open. [SIRIUS 4](https://doi.org/10.1038/s41592-019-0344-8) · [GNPS](https://doi.org/10.1038/nbt.3597)

### Reproduction and traceability

Run `python src/summarize_holdouts.py` from the repository root to reproduce the table, checkpoint deltas, and rank-1 contribution from the committed aggregate results. The hold-outs are built and scored with `src/casmi_eval.py` (`holdout` and `score` subcommands; see the README). Given aligned truth and checkpoint predictions, `src/score_exports.py` computes MRR@25 with consistent tautomer canonicalization and can emit first-match ranks for [paired analysis](RANK_ANALYSIS.md#score-checkpoint-exports). The export scorer was tested against controlled cases. The original prediction exports are required to verify agreement with the historical results at molecule level.

| Claim | Evidence |
|---|---|
| Seed 0 results, counts and selected checkpoints | [Seed 0 strict and clean CSV](../results/holdout_scores_strict_fixed.csv) |
| Seed 1 results, counts and selected checkpoints | [Seed 1 strict CSV](../results/holdout_scores_strict_seed1.csv) |
| Hold-out construction, canonicalization corrections and late-stage boundaries | [Results and traceability](RESULTS.md), hold-out definition, R2c and validation lessons |
| Dual encoder (V1–V3) training and evaluation | [`class2_dual_encoder_pubchem_v2/`](https://github.com/shikha-geeka-chad/Final-Project-CS-6180/tree/main/train/pod_early/experiments/class2_dual_encoder_pubchem_v2) in Shikha Sen's companion repo |
| Kaggle private leaderboard (0.398 vs 0.364) | [`analysis/leaderboard_scores.csv`](https://github.com/shikha-geeka-chad/Final-Project-CS-6180/blob/main/analysis/leaderboard_scores.csv) in the companion repo |
| Hold-out builder and MRR@25 replica | [`src/casmi_eval.py`](../src/casmi_eval.py), tests in `tests/test_casmi_eval.py` |
| Public leaderboard toggle, 0.509 run and COCONUT expansion | [Results and traceability](RESULTS.md), R4, R5 and R6 · [COCONUT 2.0 release](https://doi.org/10.5281/zenodo.13897048) |

Competition spectra are available through [Enveda CASMI 2026 on Kaggle](https://www.kaggle.com/competitions/enveda-casmi26-molecule-id-mass-spectra) subject to competition access. To regenerate predictions and hold-out scores end to end, the original scoring and hold-out builder, notebook revisions, exact split membership, reference data and model assets must also be available. This repository snapshot supports verification from the aggregate CSVs.
