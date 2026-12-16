# The talk: soutenance.html (self-contained, opens offline) and soutenance.pdf.
# The screenshots come from ../docs/img (python3 ../docs/captures.py, app running).
all: soutenance.pdf

soutenance.html: build.py src/deck.html src/deck.css src/deck.js $(wildcard assets/*/*) $(wildcard ../docs/img/*.png)
	python3 build.py --html

soutenance.pdf: soutenance.html
	python3 build.py

.PHONY: all
