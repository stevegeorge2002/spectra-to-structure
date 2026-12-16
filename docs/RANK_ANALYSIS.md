# Per-molecule rank analysis

Use this analysis to see which hold-out molecules move up or down between two stages of the CASMI pipeline. The aggregate ablation tables in [RESULTS.md](RESULTS.md) report stage-level scores. This analysis uses the molecule-level ranks behind those scores.

## Score checkpoint exports

`src/score_exports.py` computes the first correct rank at each checkpoint and can write the paired CSV below. For raw SMILES, install the requirements and use:

```bash
python src/score_exports.py truth.csv before.csv after.csv --input-format smiles --paired paired_ranks.csv
```

Truth uses the header `molecule_id,truth_smiles`. Each checkpoint uses `molecule_id,candidate_smiles`, with up to 25 space-separated SMILES in rank order. The scorer derives the first InChIKey block after RDKit tautomer canonicalization on both sides. To score existing tautomer-canonical keys, omit `--input-format smiles` and use the headers `molecule_id,truth_key` and `molecule_id,candidate_keys`.

Include every truth ID exactly once in both prediction files. A row with an empty candidate field records a molecule with no candidates. The scorer rejects missing or extra IDs, malformed structures, and duplicate rows. Candidate positions are preserved, including repeated structures. The optional paired output uses a fresh path. The repository's historical exports are aggregate scores, so exercising this route on the original molecules requires the saved predictions and truth.

## Export one paired CSV per comparison and hold-out

Start from the hold-out truth list so every evaluated molecule has exactly one row, including molecules missed at both stages. Use the corrected scorer's matching rule (tautomer-canonical InChIKey14 on both sides) to locate the first match in each ranked prediction list. Use the same molecule IDs and split membership at both stages. For example, export seed 0 clean and seed 1 as separate files.

For each stage, export the first correct rank from 1 through 25. Leave the field blank when the correct structure is absent from the top 25. An empty field represents a confirmed miss. Resolve missing exports or failed joins before scoring.

```csv
molecule_id,before_rank,after_rank
example-a,2,1
example-b,1,5
example-c,,25
example-d,25,
example-e,,
```

Two comparisons tie directly to the existing ablations:

| Question | Before | After |
| --- | --- | --- |
| Which molecules benefited from fragment check + merge? | Custom ranks 2–25 at neural weight 0.75 | After fragment check + merge |
| Which molecules moved across the final three stages? | After the neighbour network, before the external-library overlay | Final output |

## Run the analysis

```bash
python src/rank_analysis.py paired_ranks.csv --details rank_changes.csv > rank_summary.json
python -m unittest discover -s tests -v
```

The JSON reports MRR@25 and top‑1, top‑5, and top‑25 hit counts for both stages, movement counts, and the mean change in reciprocal rank (after minus before). Every molecule contributes to the mean. Misses contribute zero. A molecule missed at both stages is counted as unchanged. Compare the molecule count and stage metrics with the corresponding ablation rows before interpreting the changes.

The 95% paired bootstrap interval resamples molecules and keeps each before/after pair together. The default is 10,000 resamples with seed 0. The interval is a measure of variation within the selected hold-out and is omitted for a single molecule. The optional details CSV includes the two ranks, movement, and change in reciprocal rank for each molecule.
