# Spectra to Structure
## Which stages improve molecular ranking from tandem mass spectra?

Shikha Sen, Steve George, and Tridev Prabhu  
Khoury College of Computer Sciences, Northeastern University  
CS6180 Foundations of Generative AI · Fall 2026  
Advisor Prof. Jiaji Huang

### Problem

Tandem mass spectra capture the masses and intensities of molecular fragments. Similar molecules can yield similar spectra, leaving many plausible structures for any given observation. This project evaluates whether reranking can move the labelled structure toward the top of a list of up to 25 candidates in the Enveda CASMI 2026 benchmark, and which changes help or hurt once retrieval coverage is high.

### Pipeline architecture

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

A separate Kaggle run disabled the FR and P5 steps together on the public 0.495 pipeline and scored 0.491. Those two leaderboard runs changed a different set of steps than the local final-checkpoint comparison. They also scored against a different population. The results do not isolate either stage or establish why the leaderboard score decreased.

### Limitations and related work

The hold-outs exclude novel class 3 molecules. Some public models trained on the full competition training data, so excluding a structure from searchable spectra does not establish that the model never saw it. We use these splits for same-set comparisons across checkpoints. They do not estimate performance on molecules absent from model training. The aggregate exports do not identify which molecules changed rank. Paired predictions would let us check per-molecule rank changes and estimate uncertainty within each split.

SIRIUS 4 is a related spectrum-to-structure tool that combines fragmentation trees with learned molecular fingerprint prediction for database search. GNPS supplies community-curated tandem mass spectra for reference matching. Our experiments used the public CASMI pipeline as the baseline and focused on how individual checkpoints change candidate ordering under a fixed scoring protocol. The planned fingerprint/V2/V3 comparison on a training-disjoint set remains open. [SIRIUS 4](https://doi.org/10.1038/s41592-019-0344-8) · [GNPS](https://doi.org/10.1038/nbt.3597)

### Reproduction and traceability

Run `python src/summarize_holdouts.py` from the repository root to reproduce the table, checkpoint deltas, and rank-1 contribution from the committed aggregate results. Given aligned truth and checkpoint predictions, `src/score_exports.py` computes MRR@25 with consistent tautomer canonicalization and can emit first-match ranks for [paired analysis](RANK_ANALYSIS.md#score-checkpoint-exports). The export scorer was tested against controlled cases. The original prediction exports are required to verify agreement with the historical results at molecule level.

| Claim | Evidence |
|---|---|
| Seed 0 results, counts and selected checkpoints | [Seed 0 strict and clean CSV](../results/holdout_scores_strict_fixed.csv) |
| Seed 1 results, counts and selected checkpoints | [Seed 1 strict CSV](../results/holdout_scores_strict_seed1.csv) |
| Hold-out construction, canonicalization corrections and late-stage boundaries | [Results and traceability](RESULTS.md), hold-out definition, R2c and validation lessons |
| Public leaderboard toggle and COCONUT expansion | [Results and traceability](RESULTS.md), R5 and R4 · [COCONUT 2.0 release](https://doi.org/10.5281/zenodo.13897048) |

Competition spectra are available through [Enveda CASMI 2026 on Kaggle](https://www.kaggle.com/competitions/enveda-casmi26-molecule-id-mass-spectra) subject to competition access. To regenerate predictions and hold-out scores end to end, the original scoring and hold-out builder, notebook revisions, exact split membership, reference data and model assets must also be available. This repository snapshot supports verification from the aggregate CSVs.
