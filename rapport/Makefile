# Le rapport final, compilé sans installation TeX locale (Docker, l'image
# texlive/texlive), comme les devoirs du projet. Le dépôt entier est monté : le
# rapport inclut les captures de ../docs/img (python3 ../docs/captures.py pour les
# refaire, l'application lancée).
#
#   make         rapport.pdf
UID := $(shell id -u)
GID := $(shell id -g)
RACINE := $(shell cd .. && pwd)
RUN = docker run --rm -u $(UID):$(GID) -v "$(RACINE)":/w -w /w/rapport texlive/texlive:latest
TEX = $(RUN) latexmk -pdf -interaction=nonstopmode -halt-on-error

rapport.pdf: rapport.tex references.bib llncs.cls splncs04.bst $(wildcard ../docs/img/*.png)
	$(TEX) rapport.tex

clean:
	rm -f *.aux *.bbl *.blg *.log *.out *.fls *.fdb_latexmk *.synctex.gz

.PHONY: clean
