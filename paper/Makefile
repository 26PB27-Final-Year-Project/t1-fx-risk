# Build the IEEE manuscript.
#
#   make          -> main.pdf (via latexmk)
#   make figures  -> regenerate Figures 1-4 from the study exports
#   make clean    -> remove LaTeX intermediates (keeps main.pdf)

LATEXMK ?= latexmk
PYTHON  ?= uv run --no-project --with matplotlib --with numpy python

.PHONY: all figures clean

all: main.pdf

main.pdf: main.tex references.bib $(wildcard figures/*.pdf)
	$(LATEXMK) -pdf -interaction=nonstopmode -halt-on-error main.tex

figures:
	$(PYTHON) figures/make_figures.py

clean:
	$(LATEXMK) -C main.tex || true
	rm -f main.log main.blg main.aux main.bbl main.out
