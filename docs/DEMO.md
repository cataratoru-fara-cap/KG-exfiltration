# Running the whole chain live

The production chain has two machines:

```
 compute machine (lab, VPN only)                     public machine (meme4.science)
 ┌────────────────────────────────┐                  ┌──────────────────────────────────────┐
 │ Airflow 3.2.2                  │  HTTPS PUT,      │ nginx ─► app ─► PostgreSQL           │
 │  kym_kg  ─(Asset)─► kym_kg_    │  outgoing only   │            └──► Fuseki (read-only)   │
 │  build/publish      mirror ────┼─────────────────►│ worker ×2 · verificateur             │
 └────────────────────────────────┘                  └──────────────────────────────────────┘
          GitHub Actions: test → whole-chain test → images to GHCR → deploy (self-hosted runners)
```

`kym_kg` is a mock of upstream's monthly build: it generates a graph in the MemeAtlas
vocabulary instead of scraping. Everything after it is the real code path:
- `kym_kg_mirror` (the sender);
- the upload API;
- verification and loading into Fuseki;
- the queue.

There are two ways to run it:

| | Where | Memory | Network |
|---|---|---|---|
| **A. One laptop** | both sides on the laptop (`demo/demo.sh`) | ~2 GB of containers | a Docker network named `memeatlas-internet`; the portal answers there as `meme4.science` |
| **B. Two machines** | laptop = portal (receiver), home PC = Airflow (sender) | ~0.8 GB on the laptop | a Cloudflare quick tunnel: `https://<random>.trycloudflare.com` |

Both need Docker with Compose v2, `git`, `curl` and `python3`.

---

## A. One laptop

```sh
demo/demo.sh up        # builds and starts both sides, prints the URLs and logins
demo/demo.sh status    # containers and memory
demo/demo.sh down      # stop (data kept)        demo/demo.sh reset   # stop and delete all data
```

**The evening before:**
1. Run `demo/demo.sh up` once, so that all images are built and cached. The first build
   downloads about 2 GB.
2. Rehearse with `tests/chaine.sh`. It runs the whole chain, a rejected build and an outage
   (about 80 s), and should print `CHAIN OK`.
3. Run `demo/demo.sh reset` then `demo/demo.sh up`, so you start clean.
4. Open the three URLs it prints and log in once.

On its very first start, Airflow runs this month's scheduled `kym_kg` by itself, so version
**7.0.0** arrives at the portal within a minute or so. That's the monthly automation; say so.

### Suggested script (~10 min)

1. **The two machines.** Show Airflow (`http://127.0.0.1:8081`). In the portal's maintainer
   page (`/atlas/admin/versions`), 7.0.0 is already `vérifiée`. Put it online; the public pages
   now show "version 7.0.0 en ligne".
2. **A new monthly build.** In Airflow, click `kym_kg` → *Trigger* (leave `numero` empty, so it
   becomes 7.1.0).
   - Watch `construire → verifier → publish`.
   - Then `kym_kg_mirror` starts by itself: it is triggered by the Asset that `publish` emits.
   - Open its log: "envoi de la version 7.1.0 … statut « recue »".
   - Refresh the maintainer page: 7.1.0 goes from `reçue` to `vérifiée` within seconds.
3. **Putting it online.** Put 7.1.0 online; 7.0.0 becomes `retirée`. Try to delete the online
   version: it is refused (E5).
4. **The researcher.**
   - Search "doge" in the meme category, and open the Doge page with its Know Your Meme and
     Wikidata links.
   - In the console, run an example query: it shows its position in the queue, then the result.
   - Submit a second query while the first runs: refused, one live request per visitor (E10).
5. **A bad build.** Trigger `kym_kg` with `corrompre = sha`. The compute side publishes it, and
   the portal **rejects** it with "attendue … obtenue …" (E2). It can't be put online.
6. **An outage (E13).**
   - Run `demo/demo.sh panne`, then trigger `kym_kg` again. The build still succeeds, the
     mirror's send fails and is journaled, and Airflow shows the task retrying.
   - Run `demo/demo.sh retour`. Within 30 s the retry delivers the version.

If memory gets tight, close browser tabs first. Airflow is capped at 2 GB and Fuseki at
1.5 GB (`AIRFLOW_MEM`, `FUSEKI_MEM`).

---

## B. Two machines: laptop = portal, home PC = Airflow

**On the laptop (receiver):**

```sh
git clone https://github.com/cataratoru-fara-cap/KG-exfiltration.git && cd KG-exfiltration
install/receiver.sh          # builds and starts the portal behind a Cloudflare quick tunnel
```

It prints:
- the public `https://….trycloudflare.com/atlas/` address;
- the maintainer login;
- the exact command to run on the other machine.

**On the home PC (sender):**

```sh
git clone https://github.com/cataratoru-fara-cap/KG-exfiltration.git && cd KG-exfiltration
install/sender.sh --url https://….trycloudflare.com/atlas --token <PUBLISH_TOKEN>
```

Before starting Airflow, it checks that the portal is reachable and accepts the token. Then
open Airflow at `http://127.0.0.1:8081` on the home PC (or through remote desktop during the
demo) and trigger `kym_kg`.

Things to know:
- **The tunnel address changes** every time the `tunnel` container restarts.
  - Rerun `install/receiver.sh` on the laptop to see the new one.
  - Then run `install/sender.sh --url <new>/atlas` on the home PC. The token stays the same.
- **Use the https address for the maintainer page**, not `127.0.0.1`. In tunnel mode the session
  cookie is `Secure`, so forms submitted over plain http are refused.
- **Upload size:** Cloudflare caps a request at 100 MB. Mock versions are about 2 MB; the real
  1.7 GB graph would need a named tunnel or a direct HTTPS port.
- **Visitor addresses:** they come from `CF-Connecting-IP`, so the per-visitor rules and the rate
  limits apply to each visitor, not to the tunnel.
- **Fallbacks:**
  - Same network: use `install/receiver.sh --lan`, which listens on the laptop's LAN IP, port
    8080, and pass that URL to the sender.
  - Nothing works: option A runs on the laptop alone.

---

## CI/CD (GitHub Actions)

`.github/workflows/ci-cd.yml` has five jobs:

| Job | When | What |
|---|---|---|
| `test` | every push and PR | `tests/run.sh --fresh`: E1–E12 on the portal |
| `chaine` | every push and PR | the DAGs import cleanly, then `tests/chaine.sh`: the whole chain |
| `publish` | push to `main` | images `ghcr.io/cataratoru-fara-cap/kg-exfiltration/{portail,fuseki,nginx,calcul}`, tags `latest` and `sha-<commit>` |
| `deploy-recepteur` | after `publish`, if the variable `DEPLOY_RECEPTEUR` is `true` | runs `install/receiver.sh --pull --update` on the laptop through a self-hosted runner, then a smoke test |
| `deploy-emetteur` | after `publish`, if the variable `DEPLOY_EMETTEUR` is `true` | same for the sender, on the home PC |

### Setting up continuous deployment to the laptop

1. **Runner.** In GitHub, go to *Settings → Actions → Runners → New self-hosted runner* (Linux),
   follow the download steps on the laptop, and register it with the label it needs:
   ```sh
   ./config.sh --url https://github.com/cataratoru-fara-cap/KG-exfiltration --token <token> \
               --labels memeatlas-recepteur --unattended
   ./run.sh            # in a terminal, only while you need it (see the security note)
   ```
   The runner's user must be able to run `docker`, so it must be in the `docker` group.
2. **Install the portal once** with `install/receiver.sh`, from a normal clone. Note the
   absolute path of its `.env`.
3. **Repository variables:** *Settings → Secrets and variables → Actions → Variables*.
   - `DEPLOY_RECEPTEUR` = `true`
   - `PORTAIL_ENV_FILE` = the absolute path of that `.env`, for example
     `/home/you/KG-exfiltration/.env`
4. **Environment:** *Settings → Environments → New environment* `recepteur`. Optionally add
   yourself as a required reviewer, so that each deploy waits for your click.

The deploy reuses the same Docker volumes (the project name is fixed), so data survives a
deploy. A quick tunnel keeps its address, since only changed containers are recreated.

**Live CD demo:**
1. Change something visible, for example the footer in `portail/app/templates/base.html`.
2. Push to `main` and show the run in the Actions tab: tests, whole chain, publish, deploy.
3. Refresh the portal.

The full run takes about 10–15 minutes, so start it before you need it.

**Security note.** A self-hosted runner executes the workflow's code on your machine. In a
public repository, a pull request from a fork could change the workflow to target it. The deploy
jobs only run on pushes to `main`, but also:
- under *Settings → Actions → General*, set "Require approval for all external contributors";
- run `./run.sh` only during the demo instead of installing the runner as a service;
- remove the runner afterwards.

**Images on GHCR.** Packages published by Actions start private. The deploy jobs log in with
the workflow token, so that works. Installing by hand with `--pull` on another machine needs
either `docker login ghcr.io` or the packages made public (*Package settings → Change
visibility*). Without `--pull`, the install scripts build the images locally, which needs no
registry at all.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `sender.sh`: "refused the publish token" | Copy the token again from the receiver's output (`PUBLISH_TOKEN` in its `.env`). |
| `sender.sh`: "portal unreachable" | Check the tunnel address. Sends are journaled meanwhile and retried. |
| Maintainer forms answer "Formulaire expiré" | Open the page over https (tunnel mode), and reload it. |
| A version stays `reçue` | `docker compose logs verificateur` |
| `kym_kg` fails with "la version … existe déjà" | That number was already built: leave `numero` empty. |
| The mirror says "(déjà reçue)" | The portal already has that number. Delete it in the maintainer page first if you want to resend it. |
| Memory | `demo/demo.sh status`; lower `FUSEKI_JVM_ARGS` / `AIRFLOW_MEM`. |
