# Continuum · Coding agents under changing requirements

[Chinese overview](../README.md) · [Offline viewer](https://github.com/Tsf888/Continuum/releases/download/v1.0.0/Continuum.html)

A stock-processing change requires stable sorting. An agent passes a public test and submits a solution using Python object identity to break ties. It fails four of sixteen hidden cases. Run `python3 lab.py demo` to see the actions and final file diff.

This project examines how a coding agent resumes from a checkpoint after the user changes a constraint. A uses a short summary, B structured facts and C an explicit heuristic for potentially stale facts. Three small synthetic Python modules each support four kinds of changes.

## Controlled format comparison

With frozen Qwen3-14B, greedy decoding and identical history selection, the flat representation passed 21/36 changed conditions versus 15/36 for dialogue. Unchanged requirements passed 20/36 under both formats. Dialogue modified the policy file in 14 changed conditions, compared with 5 for flat, yet only 3 and 4 of these cases respectively passed hidden grading. Within C, three gains and three losses cancel out. Scenarios reuse the same underlying modules and are not independent repositories.

```bash
python3 lab.py demo
python3 lab.py verify
python3 -m unittest discover -v
python3 lab.py viewer --out runs/Continuum.html
```

These standard-library commands replay saved model decisions and treat generated code as text. The two archives contain 724 branches and 6,666 actions. The earlier 580 branches use different sampling and context protocols. Their summaries remain separate from the new 144. Some generated programs rely on unordered collection iteration. Historical exact failure counts may vary on a new run.

Optional Docker regrading and local GPU replication require an isolated test environment. See [reproduction](reproduction.md) and [data schema](../data/README.md).
