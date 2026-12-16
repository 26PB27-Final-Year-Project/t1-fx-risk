# T+1 FX settlement risk — IEEE manuscript

This directory contains the IEEE-format manuscript, its bibliography, and the
figure pipeline.

| File | Purpose |
| --- | --- |
| `main.tex` | IEEEtran manuscript (conference option, 8 pages in the checked build) |
| `IEEEtran.cls` | IEEEtran class from the supplied conference template |
| `references.bib` | Bibliography for `main.tex` |
| `main.pdf` | Reference build produced from the current sources |
| `figures/make_figures.py` | Regenerates Figures 1–4 from the study exports |
| `figures/measured_systems.json` | Measured latency/RSS values with provenance |
| `figures/source_values.json` | Audit dump of every value used by the figures |
| `figures/fig*.pdf` | Vector figures included by `main.tex` |

## Build

Any of the following works:

```sh
# TeX Live / MacTeX
latexmk -pdf main.tex

# Manual
pdflatex main.tex
bibtex main
pdflatex main.tex
pdflatex main.tex

# Tectonic (self-contained; downloads packages on demand)
tectonic -X compile main.tex
```

The reference build used Tectonic 0.15.0 and produced an 8-page PDF with no
overfull boxes.

## Regenerate the figures

```sh
uv run --no-project --with matplotlib --with numpy \
  python figures/make_figures.py
```

By default the script reads
`../../artifacts/paper-study/research_exports`. Point it elsewhere with:

```sh
T1FX_RESEARCH_EXPORTS=/path/to/research_exports \
  uv run --no-project --with matplotlib --with numpy \
  python figures/make_figures.py
```

The script writes `figures/fig1_architecture.*` through
`figures/fig4_models_systems.*` plus `figures/source_values.json`.

## Provenance

- Figures 2–4(a,b) are computed from
  `run-8634cca0a13bdc54c2df`, `run-6da0b94c7b331e4fb929`,
  `run-5da33d449884c5ddb7e9`, and `run-d132b6805323b0670cf7`.
- Figure 4(c) reads `figures/measured_systems.json`, copied from
  `docs/performance-evidence.md` with the host and dependency versions recorded.
- Figure 1 is a schematic, not an experimental result.

## Before submission

1. Replace the five author/guide e-mail placeholders (`{author e-mail address}` and `{guide e-mail address}`).
2. Check the target venue's page limit (the current build is 8 pages).
3. The class option is `conference`. For a journal using the IEEEtran journal
   layout, switch to `\documentclass[journal]{IEEEtran}` and move the
   affiliations into a `\thanks{}` note in the `\author{}` block; the
   `\IEEEauthorblockN/A` macros are intended for the conference layout.
4. Confirm that the claims about synthetic data and the reported confidence
   intervals match the version of the artifacts you submit.
