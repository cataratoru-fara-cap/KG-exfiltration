# Shared by install/receiver.sh and install/sender.sh.
racine="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
info() { printf '\033[1m==> %s\033[0m\n' "$*"; }
fatal() { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }
besoin_docker() {
  command -v docker >/dev/null || fatal "Docker is not installed: https://docs.docker.com/engine/install/"
  docker compose version >/dev/null 2>&1 || fatal "Docker Compose v2 is missing (the 'docker compose' plugin)"
  docker info >/dev/null 2>&1 || fatal "cannot talk to the Docker daemon (is it running? is $USER in the docker group?)"
}
# set KEY VALUE in an env file (added if absent)
regler() {
  local cle=$1 val=$2 f=$3
  if grep -qE "^$cle=" "$f"; then sed -i "s|^$cle=.*|$cle=$val|" "$f"; else echo "$cle=$val" >> "$f"; fi
}
lire() { grep -E "^$1=" "$2" | tail -1 | cut -d= -f2-; }
# ghcr.io/<owner>/<repo>, lowercased, from the git remote
registre_ghcr() {
  local u; u=$(git -C "$racine" remote get-url origin 2>/dev/null || true)
  u=${u%.git}; u=${u#*github.com[:/]}
  [ -n "$u" ] || fatal "no GitHub remote: pass --registre ghcr.io/OWNER/REPO"
  echo "ghcr.io/$(echo "$u" | tr '[:upper:]' '[:lower:]')"
}
