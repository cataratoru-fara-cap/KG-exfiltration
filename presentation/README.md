# La soutenance — MemeAtlas en accès public

A 10-minute talk with a live demo, built as **one picture**: the production chain,
chapter by chapter. Each chapter is a node of the map holding its slides; a camera
flies over the picture (van Wijk & Nuij's smooth zoom-and-pan, the path the upstream
Beamer theme used). The camera now runs in the browser on the GPU: no pre-rendered
pages, so no lag.

| File | What |
|---|---|
| `soutenance.html` | **the talk**: one self-contained file (fonts, icons, images inlined), opens offline in Chromium/Chrome or Firefox |
| `soutenance.pdf` | the same, one page per stop, without the moves (for Moodle) |
| `src/` | the slides (`deck.html`), their style and the camera (`deck.js`) |
| `build.py` | assembles `soutenance.html` and screenshots it into `soutenance.pdf` |

## Presenting

Open `soutenance.html`, press **F** for full screen.

| Key | |
|---|---|
| → Espace PageDown (a clicker) | next |
| ← PageUp | previous |
| O | the whole map |
| P | presenter window (second screen): notes, next stop, timer |
| N | notes on this screen (rehearsal) |
| B | black screen · ? help · click a thumbnail to go there |

The notes give a time per stop; together about 10 minutes, the demo included (2 min 30).
For the demo, Alt+Tab to the browser prepared by `demo/seance.sh`, then back.

## Building

```sh
make            # or: python3 build.py   (needs Pillow and chromium)
```

Edit `src/deck.html` (slides and notes); if the app's look changed, first refresh the
screenshots with `python3 docs/captures.py` (app running).

Credits: Fira Sans and Fira Mono (SIL OFL 1.1, `assets/fonts`), Font Awesome Free icons
(CC BY 4.0, `assets/icons`), Doge from the upstream talk.
