#!/usr/bin/env python3
"""Generate a mock MemeAtlas build: graph.nt + manifest.json.

The real graph (KG 7.2.0, ~9.7 M triples) lives on a machine we can no longer
reach. This writes a small, deterministic stand-in in the same vocabulary
(IMKG's m4s:/kym:/kymt:, MemeAtlas's mk:, Wikidata's wd:/wdt:, see upstream
airflow/dags/kg_config/MODEL.md) and with the same manifest keys as upstream's
modules/kg/serialize.py:write_build, so the portal cannot tell the difference.

    python mock_kg/generate.py --numero 7.2.0
    python mock_kg/generate.py --numero 7.3.0 --corrupt sha      # rejected (E2)
    python mock_kg/generate.py --numero 7.3.1 --corrupt triples  # rejected (E2)

Output: mock_kg/out/<numero>/{graph.nt, manifest.json}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
from datetime import datetime, timedelta, timezone

M4S = "https://meme4.science/"
KYM = "https://knowyourmeme.com/memes/"
KYMT = "https://knowyourmeme.com/types/"
MK = "https://meme4.science/atlas/"
WD = "http://www.wikidata.org/entity/"
WDT = "http://www.wikidata.org/prop/direct/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"
XSD = "http://www.w3.org/2001/XMLSchema#"

CATEGORIES = {  # parsed category -> kym: class (MODEL.md: 6 flat values)
    "meme": "Meme", "event": "Event", "subculture": "Subculture",
    "person": "Person", "site": "Site", "culture": "Culture",
}

# Wikidata items the mock links to (real QIDs; P31 = instance of).
WIKIDATA = {
    "Q144": ("dog", "Q55983715"),            # dog -> organisms known by a particular common name
    "Q38280": ("Shiba Inu", "Q39367"),       # dog breed
    "Q83279": ("SpongeBob SquarePants", "Q15773317"),  # television character
    "Q22686": ("Donald Trump", "Q5"),        # human
    "Q6279": ("Joe Biden", "Q5"),
    "Q317521": ("Elon Musk", "Q5"),
    "Q45772": ("Sean Bean", "Q5"),
    "Q127367": ("The Lord of the Rings: The Fellowship of the Ring", "Q11424"),  # film
    "Q5": ("human", None),
    "Q11424": ("film", None),
    "Q39367": ("dog breed", None),
    "Q15773317": ("television character", None),
    "Q55983715": ("organisms known by a particular common name", None),
    "Q146": ("cat", "Q55983715"),
    "Q1636": ("Pepe the Frog", "Q15773347"),  # fictional character
    "Q15773347": ("fictional character", None),
    "Q11660": ("artificial intelligence", None),
    "Q1218": ("Jerusalem", None),
}
SEX = {"Q22686": "Q6581097", "Q6279": "Q6581097", "Q317521": "Q6581097", "Q45772": "Q6581097"}
WIKIDATA.update({"Q6581097": ("male", None), "Q6581072": ("female", None)})

ORIGINS = ["Tumblr", "4chan", "Reddit", "Twitter", "YouTube", "Facebook", "TikTok",
           "Instagram", "Imgur", "Japan", "United States", "The Simpsons"]

# Hand-written frames: (slug, title, category, year, origin, tags, series_parent,
#                       fromTitle qid, fromImage qids, entry types)
FRAMES = [
    ("doge", "Doge", "meme", 2010, "Tumblr", ["shiba", "dog", "comic sans"], None,
     "Q38280", ["Q38280", "Q144"], ["image-macro", "animal"]),
    ("doge-2", "Doge 2", "meme", 2014, "4chan", ["shiba", "dog"], "doge",
     None, ["Q38280"], ["image-macro"]),
    ("ironic-doge-memes", "Ironic Doge Memes", "meme", 2017, "Reddit", ["shiba", "dog", "ironic"],
     "doge", None, ["Q38280"], ["image-macro"]),
    ("swole-doge-vs-cheems", "Swole Doge vs. Cheems", "meme", 2020, "Reddit",
     ["shiba", "dog", "cheems", "exploitable"], "doge", None, ["Q38280", "Q144"],
     ["exploitable", "image-macro"]),
    ("cheems", "Cheems", "meme", 2019, "Reddit", ["shiba", "dog", "cheems"], "doge",
     None, ["Q38280"], ["image-macro", "animal"]),
    ("kabosu", "Kabosu", "person", 2008, "Japan", ["shiba", "dog"], None,
     "Q38280", ["Q38280"], ["animal"]),
    ("one-does-not-simply-walk-into-mordor", "One Does Not Simply Walk into Mordor", "meme",
     2004, "The Lord of the Rings: The Fellowship of the Ring", ["boromir", "lotr", "sean bean"],
     None, "Q45772", ["Q45772"], ["image-macro", "snowclone"]),
    ("mocking-spongebob", "Mocking SpongeBob", "meme", 2017, "Twitter",
     ["spongebob", "sarcasm"], None, "Q83279", ["Q83279"], ["image-macro", "exploitable"]),
    ("surprised-patrick", "Surprised Patrick", "meme", 2016, "Tumblr", ["spongebob", "patrick"],
     None, None, ["Q83279"], ["reaction"]),
    ("donald-trump", "Donald Trump", "person", 2015, "United States", ["politics", "trump"],
     None, "Q22686", ["Q22686"], ["politician"]),
    ("dark-brandon", "Dark Brandon", "meme", 2022, "Twitter", ["politics", "biden"], None,
     "Q6279", ["Q6279"], ["image-macro"]),
    ("elon-musk", "Elon Musk", "person", 2018, "Twitter", ["musk", "tesla"], None,
     "Q317521", ["Q317521"], ["businessperson"]),
    ("pepe-the-frog", "Pepe the Frog", "meme", 2008, "4chan", ["frog", "pepe"], None,
     "Q1636", ["Q1636"], ["character"]),
    ("feels-good-man", "Feels Good Man", "meme", 2008, "4chan", ["frog", "pepe"],
     "pepe-the-frog", None, ["Q1636"], ["catchphrase"]),
    ("grumpy-cat", "Grumpy Cat", "meme", 2012, "Reddit", ["cat"], None, None, ["Q146"],
     ["animal", "image-macro"]),
    ("4chan", "4chan", "site", 2003, "United States", ["imageboard"], None, None, [], ["website"]),
    ("reddit", "Reddit", "site", 2005, "United States", ["forum"], None, None, [], ["website"]),
    ("brony", "Brony", "subculture", 2010, "4chan", ["my little pony"], None, None, [],
     ["fandom"]),
    ("2016-united-states-presidential-election", "2016 United States Presidential Election",
     "event", 2016, "United States", ["politics", "trump"], None, None, ["Q22686"], ["election"]),
    ("ai-art", "AI Art", "culture", 2022, "Twitter", ["ai", "art"], None, "Q11660", [],
     ["technology"]),
]

ADJ = ["Distracted", "Galaxy", "Expanding", "Woke", "Sad", "Smug", "Crying", "Dancing",
       "Confused", "Angry", "Wholesome", "Cursed", "Blessed", "Ancient", "Tiny", "Big"]
NOUN = ["Boyfriend", "Brain", "Cat", "Frog", "Wojak", "Chad", "Penguin", "Gamer",
        "Grandma", "Robot", "Pikachu", "Shrek", "Goose", "Raccoon", "Hamster", "Duck"]
TAGS = ["reaction", "exploitable", "anime", "gaming", "politics", "animal", "cat", "dog",
        "tiktok", "twitter", "wojak", "frog", "copypasta", "dance", "music", "movie"]
ETYPES = ["image-macro", "reaction", "exploitable", "catchphrase", "snowclone", "character",
          "copypasta", "viral-video", "hashtag", "animal"]


def iri(x: str) -> str:
    return f"<{x}>"


def lit(s: str, dtype: str | None = None, lang: str | None = None) -> str:
    esc = (s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
           .replace("\r", "\\r"))
    if dtype:
        return f'"{esc}"^^<{dtype}>'
    if lang:
        return f'"{esc}"@{lang}'
    return f'"{esc}"'


def slugify(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-").replace("--", "-")


class Graph:
    """N-Triples(-star) lines, deduplicated, in insertion order."""

    def __init__(self) -> None:
        self.lines: dict[str, None] = {}

    def add(self, s: str, p: str, o: str) -> None:
        self.lines[f"{s} {p} {o} ."] = None

    def quoted(self, s: str, p: str, o: str) -> str:
        return f"<< {s} {p} {o} >>"


def build(numero: str, frames: int, seed: int) -> Graph:
    rng = random.Random(f"{seed}-{numero}")
    g = Graph()
    a = iri(RDF + "type")
    label = iri(RDFS + "label")

    # Wikidata items with their labels and truthy P31 / P21 statements (7.1.0).
    for qid, (name, p31) in WIKIDATA.items():
        g.add(iri(WD + qid), label, lit(name, lang="en"))
        if p31:
            g.add(iri(WD + qid), iri(WDT + "P31"), iri(WD + p31))
    for qid, sex in SEX.items():
        g.add(iri(WD + qid), iri(WDT + "P21"), iri(WD + sex))

    # Entry-type and origin concept schemes.
    for t in ETYPES + ["politician", "businessperson", "website", "fandom", "election",
                       "technology"]:
        c = iri(KYMT + t)
        g.add(c, a, iri(RDFS + "Class"))
        g.add(c, a, iri(SKOS + "Concept"))
        g.add(c, iri(SKOS + "inScheme"), iri(MK + "EntryTypeScheme"))
        g.add(c, iri(SKOS + "prefLabel"), lit(t.replace("-", " ").title(), lang="en"))
    for o in ORIGINS + ["The Lord of the Rings: The Fellowship of the Ring"]:
        c = iri(MK + "origin/" + slugify(o))
        g.add(c, a, iri(SKOS + "Concept"))
        g.add(c, iri(SKOS + "inScheme"), iri(MK + "OriginScheme"))
        g.add(c, iri(SKOS + "prefLabel"), lit(o, lang="en"))

    rows = list(FRAMES)
    used = {r[0] for r in rows}
    while len(rows) < frames:
        title = f"{rng.choice(ADJ)} {rng.choice(NOUN)}"
        if rng.random() < .3:
            title += f" {rng.choice(['Meme', 'Guy', 'Challenge', 'Format', 'Edit'])}"
        slug = slugify(title)
        if slug in used:
            continue
        used.add(slug)
        cat = rng.choices(list(CATEGORIES), weights=[70, 8, 6, 8, 4, 4])[0]
        rows.append((slug, title, cat, rng.randint(2005, 2026), rng.choice(ORIGINS),
                     rng.sample(TAGS, rng.randint(1, 4)), None, None,
                     rng.sample([q for q, (_, p) in WIKIDATA.items() if p], rng.randint(0, 2)),
                     rng.sample(ETYPES, rng.randint(1, 2))))

    base_added = datetime(2010, 1, 1, tzinfo=timezone.utc)
    for i, (slug, title, cat, year, origin, tags, parent, from_title, from_image,
            etypes) in enumerate(rows):
        f = iri(KYM + slug)
        g.add(f, a, iri(M4S + "MediaFrame"))
        g.add(f, a, iri(KYM + CATEGORIES[cat]))
        for t in etypes:
            g.add(f, a, iri(KYMT + t))
        g.add(f, iri(M4S + "title"), lit(title))
        g.add(f, label, lit(title))
        g.add(f, iri(M4S + "status"), lit(rng.choice(["confirmed", "confirmed", "submission"])))
        g.add(f, iri(M4S + "year"), lit(str(year), XSD + "integer"))
        g.add(f, iri(M4S + "from"), lit(origin))
        g.add(f, iri(MK + "hasOrigin"), iri(MK + "origin/" + slugify(origin)))
        g.add(f, iri(M4S + "about"),
              lit(f"{title} is a {cat} that originated on {origin} in {year}."))
        added = base_added + timedelta(days=rng.randint(0, 5000))
        g.add(f, iri(M4S + "added"), lit(added.strftime("%Y-%m-%dT%H:%M:%SZ"), XSD + "dateTime"))
        g.add(f, iri(MK + "parserVersion"), lit("1.7.0"))
        for t in tags:
            g.add(f, iri(M4S + "tag"), lit(t))
        if parent:
            g.add(f, iri(SKOS + "broader"), iri(KYM + parent))
            g.add(iri(KYM + parent), iri(SKOS + "narrower"), f)
        if from_title:
            g.add(f, iri(MK + "fromTitle"), iri(WD + from_title))
            g.add(g.quoted(f, iri(MK + "fromTitle"), iri(WD + from_title)),
                  iri(MK + "linkMethod"), lit("title"))
        for q in from_image:
            g.add(f, iri(M4S + "fromImage"), iri(WD + q))
        for q in (from_image[:1] if rng.random() < .5 else []):
            g.add(f, iri(M4S + "fromAbout"), iri(WD + q))
        img = iri(f"https://i.kym-cdn.com/entries/icons/original/000/{i:06d}/{slug}.jpg")
        g.add(img, a, iri(MK + "Image"))
        g.add(f, iri(MK + "hasImage"), img)
        # A citation with an RDF-star annotation (MODEL.md, "Occurrences").
        if i % 3 == 0:
            url = iri(f"https://en.wikipedia.org/wiki/{slug.replace('-', '_').title()}")
            g.add(f, iri(MK + "citesExternal"), url)
            q = g.quoted(f, iri(MK + "citesExternal"), url)
            g.add(q, iri(MK + "citationText"), lit(f"The {title} article"))
            g.add(q, iri(MK + "citationIndex"), lit(str(1 + i % 7), XSD + "integer"))
        # One or two events per famous frame (6.0.0).
        if i < len(FRAMES):
            for k in range(1 + i % 2):
                ev = iri(f"{MK}event/{slug}-{k}")
                g.add(ev, a, iri(MK + "Event"))
                g.add(f, iri(MK + "hasEvent"), ev)
                start = f"{year + k}-01-01T00:00:00Z"
                g.add(ev, iri(MK + "eventStart"), lit(start, XSD + "dateTime"))
                g.add(ev, iri(MK + "datePrecision"), lit("year"))
                g.add(ev, iri(MK + "sourceSection"), lit("origin" if k == 0 else "spread"))
                g.add(ev, iri(MK + "eventLocation"), lit(origin))
                g.add(ev, iri(MK + "sourceText"),
                      lit(f"In {year + k}, {title} {'appeared' if k == 0 else 'spread'} "
                          f"on {origin}."))
            if i % 2:
                g.add(iri(f"{MK}event/{slug}-0"), iri(MK + "nextInStory"),
                      iri(f"{MK}event/{slug}-1"))
        # Cross-links between entries.
        if i > 0 and rng.random() < .4:
            other = rows[rng.randrange(0, i)][0]
            g.add(f, iri(MK + "citesMediaFrame"), iri(KYM + other))
    return g


def ecrire(numero: str, out_dir: str, frames: int = 800, seed: int = 42,
           corrupt: str | None = None) -> dict:
    """Write graph.nt + manifest.json into out_dir; return the manifest.
    `corrupt` ("sha" or "triples") makes the manifest lie, to exercise rejection."""
    g = build(numero, frames, seed)
    os.makedirs(out_dir, exist_ok=True)
    data = ("\n".join(g.lines) + "\n").encode("utf-8")
    with open(os.path.join(out_dir, "graph.nt"), "wb") as fh:
        fh.write(data)
    sha = hashlib.sha256(data).hexdigest()
    triples = len(g.lines)
    if corrupt == "sha":
        sha = hashlib.sha256(b"not the graph").hexdigest()
    elif corrupt == "triples":
        triples += 17

    now = datetime.now(timezone.utc)
    build_id = f"kg_{now.strftime('%Y%m%dT%H%M%SZ')}_mock"
    n_frames = sum(1 for ln in g.lines if f"<{M4S}MediaFrame>" in ln)
    manifest = {  # same keys as upstream serialize.write_build
        "build_id": build_id,
        "stamps": {"build_id": build_id, "kg_version": numero, "mock": True,
                   "generated_at": now.isoformat()},
        "counts": {"nodes": None, "edges": None, "nodes_by_kind": {"frame": n_frames},
                   "edges_by_type": {}, "triples": triples},
        "view_filters": {"exclude_kinds": [], "top_tags": 0},
        "files": {"graph.nt": {"path": "graph.nt", "triples": triples, "sha256": sha}},
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    manifest["_resume"] = (f"{out_dir}: {len(g.lines)} triples, {n_frames} frames"
                           + (f" (manifest corrupted: {corrupt})" if corrupt else ""))
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--numero", required=True, help="version number, e.g. 7.2.0")
    ap.add_argument("--frames", type=int, default=800)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--corrupt", choices=["sha", "triples"],
                    help="write a manifest that will NOT match (to exercise rejection)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "out"))
    args = ap.parse_args()
    m = ecrire(args.numero, os.path.join(args.out, args.numero), args.frames, args.seed,
               args.corrupt)
    print(m["_resume"])


if __name__ == "__main__":
    main()
