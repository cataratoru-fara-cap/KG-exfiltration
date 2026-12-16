# MemeAtlas en accès public

A public portal for [MemeAtlas](https://github.com/cataratoru-fara-cap/AeroSemanticParser), the
knowledge graph of Internet memes built from Know Your Meme. It is specified in that repo's
`projet-web/d1-idee.tex` and `projet-web/d2-preparation.tex`. MemeAtlas is rebuilt on a lab
machine that is reachable only over the VPN; this portal runs on a **separate** public machine.
It receives each version of the graph, checks it, puts it online, and serves researchers' SPARQL
queries **in their order of arrival**, two at a time.

The lab infrastructure is not reachable any more, so `mock_kg/` generates a stand-in graph. It
uses the same vocabulary (IMKG's `m4s:` / `kym:`, MemeAtlas's `mk:`, Wikidata) and the same
`manifest.json` format as the real builds. The portal cannot tell the two apart; a real build
directory can be sent the same way.

## Deliverables (Moodle, 10.01)

| | |
|---|---|
| Report (LNCS) | [`rapport/rapport.pdf`](rapport/rapport.pdf), from `rapport/rapport.tex` (`make -C rapport`). **Section 6 waits for the test session.** |
| Talk (10 min) | [`presentation/soutenance.html`](presentation/soutenance.html) (self-contained, offline) and `soutenance.pdf` (`make -C presentation`) |
| Test session / demo | [`docs/SCENARIO-SEANCE.md`](docs/SCENARIO-SEANCE.md), with `demo/seance.sh` to prepare the sample data |

## Running it

Requires Docker with Compose v2 and Python 3 with `httpx` (for the sender).

```sh
./genere-env.sh                 # writes .env with random secrets
docker compose up -d --build    # http://127.0.0.1:8080/atlas/

# make three versions, one of which will be rejected, and send them
python3 mock_kg/generate.py --numero 7.1.0 --frames 700
python3 mock_kg/generate.py --numero 7.2.0
python3 mock_kg/generate.py --numero 7.3.0 --corrupt sha
set -a; . ./.env; set +a
for n in 7.1.0 7.2.0 7.3.0; do
  python3 sender/envoyer.py mock_kg/out/$n --url http://127.0.0.1:8080/atlas --token "$PUBLISH_TOKEN"
done
```

Then open <http://127.0.0.1:8080/atlas/admin/versions>. Log in as `mainteneur` with
`ADMIN_PASSWORD` from `.env`, and put 7.2.0 online. The public pages are under
<http://127.0.0.1:8080/atlas/>.

`docker compose down` stops everything; add `-v` to also delete the database, the graphs and the
uploaded files.

## What runs

```
compute machine ──HTTPS out──►  nginx ─► app (FastAPI) ─► PostgreSQL   data and the queue
 (sender/envoyer.py)            rate        │          └► Fuseki 5.1.0 read-only for the public
                                limits      ├ worker ×2      the queue: 2 requests at a time
                                            └ verificateur   checks received versions
```

| Service | Role |
|---|---|
| `nginx` | The only published port. Limits pages to 10 req/s and submissions to 6/min per address, and streams uploads unbuffered. |
| `app` | Server-rendered pages (Jinja2 + htmx, with the YASQE editor from YASGUI), the upload API and the maintainer console. |
| `worker` ×2 | Each takes the oldest waiting request (`ORDER BY soumise_le, id … FOR UPDATE SKIP LOCKED`) and runs it on the version online. |
| `verificateur` | Checks the SHA-256, loads the version into its own named graph, counts the triples against the manifest, and fills the search index. |
| `postgres` | Versions, requests, saved queries, and the search index. The rules are enforced by the schema itself (`portail/app/schema.sql`). |
| `fuseki` | Jena Fuseki **5.1.0** (TDB2), the version upstream runs. Later Jena versions no longer parse the `<< >>` RDF-star the graph uses. One named graph per version. It is on an internal network with no route out. |

### Where each requirement lives

| | Requirement | Where |
|---|---|---|
| E1 | Receive a version | `PUT /api/versions/{numero}`. The bearer token is checked before the body is read. `routes/api.py` |
| E2 | Check it | `verificateur.py` |
| E3–E5 | Online, roll back, delete | `versions.py`. A partial unique index allows only one version online. |
| E6 | List and filter | `/admin/versions?statut=` |
| E7 | Search a meme | `/` and `/fiche`, `routes/public.py` |
| E8 | Submit SPARQL | `/console`, `POST /demandes`. Validated by Jena's parser (`/$/validate/query`); updates are refused. Results are capped at 10 000 rows and 30 s. |
| E9 | FIFO, two at a time | `file.prendre`. An advisory lock and a cap on running requests make the two-at-a-time limit hold in the database itself. |
| E10 | One request per visitor; queue of 50 | Partial unique indexes on the token hash and the IP hash. The queue size is checked under a lock. |
| E11 | Edit or cancel while waiting | `UPDATE … WHERE statut = 'en_attente'` |
| E12 | Saved queries | `/mes-requetes`, `routes/requetes.py` |
| E13 | Isolate the compute machine; recovery | `sender/`: the connection goes out from the compute machine. Failed sends are journaled and retried with `--relancer`. |

## Tests

`tests/run.sh` checks E1–E12 and the sender's retry of failed sends (part of E13) end to end
against the running stack. It starts the stack if needed and needs a `python3` with `httpx`
(or `PYTHON=/path/to/python`).

```sh
tests/run.sh --fresh    # --fresh runs `docker compose down -v` first: it deletes all portal data
```

- `tests/e2e_versions.py` (E3–E6) drives the maintainer console through nginx.
- `tests/e2e_public.py` (E7–E12) runs inside the `app` container and gives each simulated
  visitor its own `X-Real-IP`. Through nginx, every local client would share 127.0.0.1 and
  trip the one-request-per-address rule.

A full run takes about two minutes; the 30 s timeout test accounts for most of it.

## Sending versions (compute side)

`sender/envoyer.py` reads a build directory (`graph.nt` and `manifest.json`, as written by
upstream's `modules/kg/serialize.write_build`) and streams the graph to the portal. The version
number comes from `--numero` or `stamps.kg_version`. When a send fails, it is appended to
`envois_en_echec.jsonl` and the script exits non-zero; `envoyer.py --relancer` retries the
journal.

`compute/` is the compute machine as far as the portal is concerned: Airflow 3.2.2 (upstream's
version) with a mock `kym_kg` DAG (build → verify → publish) and `kym_kg_mirror`, which runs on
the Asset that `publish` emits and uploads the build with `envoyer.py`. To use the mirror in
upstream, copy `compute/dags/kym_kg_mirror.py` and add
`outlets=[Asset("memeatlas://kg/published")]` to upstream's `publish` task (see the DAG's
docstring).

## Demo, two-machine install and CI/CD

See **[docs/DEMO.md](docs/DEMO.md)**:
- `demo/demo.sh up` runs the whole chain on one laptop (~2 GB of RAM);
- `install/receiver.sh` and `install/sender.sh` install the two sides on two machines, joined by
  a Cloudflare quick tunnel;
- `.github/workflows/ci-cd.yml` tests, runs the whole chain, publishes the images to GHCR, and
  deploys through self-hosted runners.

`tests/chaine.sh` tests the whole chain: an Airflow build, the upload, verification, a corrupted
build rejected, and an outage with the journaled send delivered afterwards.

## Production notes

- **TLS:** nginx listens on plain HTTP. Terminate HTTPS in front of it (the tunnel does, in
  `install/receiver.sh`'s default mode) and set `COOKIE_SECURE=true`.
- **Network:** the app trusts `X-Real-IP` because it can only be reached through nginx. Keep it
  that way.
- **Memory:** Fuseki's heap is `FUSEKI_JVM_ARGS` (1 GB by default, enough for the mock). The real graph (9.7 M
  triples, a 1.7 GB `graph.nt`) needs about 8 GB of RAM and 40 GB of disk for two loaded
  versions. Only the online version and the most recently retired one stay loaded.
- **Upload size:** nginx accepts uploads up to 8 GB on `/atlas/api/` only.
