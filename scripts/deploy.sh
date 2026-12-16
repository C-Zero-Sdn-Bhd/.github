#!/bin/bash
# deploy.sh: the ONE way every company app is deployed. GitHub Actions (shared-deploy.yml) and people (by hand, when
# Actions is down) run this same script, so a deploy is identical either way.
#
#   bash deploy.sh staging [<ref>]          test site. Default ref: origin/staging
#   bash deploy.sh production <tag>         live site. Only a version tag (v1.2.3) that is on main
#
# Run it from inside the app's repo folder. Local changes are never deployed: it builds a clean copy of the ref.
# Needs Docker running on this machine (Docker Desktop on a PC). Builds here, never on the server.
#
# Settings live in the repo, the same format in every repo: deploy/staging.env and deploy/production.env
#   SERVER=lb1-vps                       ssh alias used for hand deploys (GitHub uses the VPS_* secrets instead)
#   DEPLOY_PATH=/opt/<app>-<env>         folder on the server (keeps its own secret .env file, never in git)
#   COMPOSE_FILE=docker-compose.prod.yml compose file in the repo; every service we build has build: + image:
#                                        image tag = the environment (...:staging / ...:production), never shared
#   EXTRA_FILES="mosquitto/x.conf"       other repo files the server needs (optional)
#   RESTART_ON_CHANGE="mosquitto"        services to restart when an EXTRA_FILE changed (optional)
#   VITE_API_URL=...                     build settings (no secrets): passed to the build as args
#
# What it does: build -> keep the running version as "previous" -> send images + files -> start -> wait until every
# service is up (and healthy, if it has a health check) -> on failure put the previous version back -> log the deploy
# in <DEPLOY_PATH>/.deploys.log -> light Docker clean-up.
set -euo pipefail
ENVN=${1:-}; REF=${2:-}
case "$ENVN" in staging|production) ;; *) echo "usage: deploy.sh staging [ref] | deploy.sh production <tag>"; exit 2 ;; esac
say() { echo "==> $*"; }; die() { echo "DEPLOY FAILED: $*" >&2; exit 1; }
CI=${GITHUB_ACTIONS:-false}
PY=$(command -v python3 || command -v python) || die "python is needed"
cd "$(git rev-parse --show-toplevel)"
APP=$(basename "$(git remote get-url origin 2>/dev/null || pwd)" .git)
docker info >/dev/null 2>&1 || die "Docker is not running on this machine (start Docker Desktop)"

# ---- 1. the exact code ----
if [ "$CI" = true ]; then
  SHA=$(git rev-parse HEAD); REF=${REF:-$SHA}            # the workflow already checked out the right commit
else
  git fetch -q --tags origin
  if [ -z "$REF" ]; then [ "$ENVN" = staging ] && REF=origin/staging || die "production needs a version tag: deploy.sh production v1.2.3"; fi
  SHA=$(git rev-parse --verify -q "$REF^{commit}") || die "unknown ref '$REF' (did you push it?)"
  if [ "$ENVN" = production ]; then
    git rev-parse -q --verify "refs/tags/$REF" >/dev/null || die "production only deploys version tags (got '$REF')"
    git merge-base --is-ancestor "$SHA" origin/main || die "tag $REF is not on main: merge first, then tag"
  fi
fi
SRC=$(mktemp -d); KEYF=""; trap 'rm -rf "$SRC" ${KEYF:+"$KEYF"}' EXIT
git archive "$SHA" | tar -x -C "$SRC"; cd "$SRC"
[ -f "deploy/$ENVN.env" ] || die "deploy/$ENVN.env is missing at $REF: this app has no $ENVN deploy"
set -a; . "./deploy/$ENVN.env"; set +a
: "${DEPLOY_PATH:?set in deploy/$ENVN.env}" "${COMPOSE_FILE:?set in deploy/$ENVN.env}" "${SERVER:?set in deploy/$ENVN.env}"
EXTRA_FILES=${EXTRA_FILES:-}; RESTART_ON_CHANGE=${RESTART_ON_CHANGE:-}

# ---- 2. build ----
# env files named in the compose file live only on the server; empty stand-ins let compose read the file here.
for f in $(grep -oE '\.env[A-Za-z0-9._-]*' "$COMPOSE_FILE" | sort -u); do [ -e "$f" ] || : > "$f"; done
BUILT=$(docker compose -f "$COMPOSE_FILE" config --format json | "$PY" -c '
import json, sys
s = json.load(sys.stdin)["services"]
for name, svc in s.items():
    if "build" in svc:
        if not svc.get("image"): sys.exit(f"service {name} has build: but no image: name")
        print(svc["image"])' | tr -d '\r' | sort -u | tr '\n' ' ') || die "compose file problem (see above)"
BUILT=${BUILT% }
[ -n "$BUILT" ] || die "no service in $COMPOSE_FILE has a build: section"
WHO=${GITHUB_ACTOR:+$GITHUB_ACTOR@github}; WHO=${WHO:-$(git -C "$OLDPWD" config user.name 2>/dev/null | tr " " _)@hand}
say "$APP -> $ENVN ($REF, ${SHA:0:7}) on $SERVER:$DEPLOY_PATH"
say "building: $(echo $BUILT)"
docker compose -f "$COMPOSE_FILE" build

# ---- 3. connect ----
if [ "$CI" = true ]; then
  KEYF=$(mktemp); printf '%s\n' "${VPS_SSH_KEY:?}" > "$KEYF"; chmod 600 "$KEYF"
  SSH=(ssh -i "$KEYF" -p "${VPS_PORT:-22}" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o BatchMode=yes "${VPS_USER:?}@${VPS_HOST:?}")
else
  SSH=(ssh -o BatchMode=yes "$SERVER")
fi
"${SSH[@]}" true || die "cannot log in to the server"

# ---- 4. keep the running version, send the new one ----
"${SSH[@]}" "set -e; mkdir -p '$DEPLOY_PATH'; cd '$DEPLOY_PATH'
  for i in $BUILT; do docker image inspect \"\$i\" >/dev/null 2>&1 && docker tag \"\$i\" \"\$i-previous\" || true; done
  [ -f '$COMPOSE_FILE' ] && cp '$COMPOSE_FILE' '.$(basename "$COMPOSE_FILE").previous' || true
  for f in $EXTRA_FILES; do [ -f \"\$f\" ] && md5sum \"\$f\"; done > .extra.md5 2>/dev/null || true"
say "sending images"
docker save $BUILT | gzip -1 | "${SSH[@]}" 'gunzip -c | docker load' >/dev/null
tar -cf - "$COMPOSE_FILE" $EXTRA_FILES | "${SSH[@]}" "tar -xf - -C '$DEPLOY_PATH'"

# ---- 5. start, check, roll back on failure (runs on the server) ----
say "starting"
"${SSH[@]}" "bash -s" <<REMOTE
set -uo pipefail
cd '$DEPLOY_PATH'; C='$COMPOSE_FILE'
dc() { docker compose -f "\$C" "\$@"; }
changed=""; for f in $EXTRA_FILES; do grep -q "\$(md5sum "\$f" 2>/dev/null)" .extra.md5 2>/dev/null || changed=1; done; rm -f .extra.md5
check() {   # 0 = all up for 3 checks in a row; 1 = broken
  ok=0; last=""
  for i in \$(seq 1 36); do
    sleep 5; bad=""
    while IFS='|' read -r svc state health code; do
      case "\$state" in running) [ "\$health" = unhealthy ] && bad="\$bad \$svc(unhealthy)"; [ "\$health" = starting ] && bad="\$bad \$svc(starting)" ;;
        exited) [ "\$code" = 0 ] || bad="\$bad \$svc(stopped, code \$code)" ;;
        *) bad="\$bad \$svc(\$state)" ;; esac
    done < <(dc ps -a --format '{{.Service}}|{{.State}}|{{.Health}}|{{.ExitCode}}')
    if [ -z "\$bad" ]; then ok=\$((ok+1)); [ \$ok -ge 3 ] && return 0; else ok=0; last="\$bad"; fi
  done
  echo "not healthy after 3 minutes:\$last"; return 1
}
dc up -d || { echo "compose up failed"; }
[ -n "\$changed" ] && [ -n "$RESTART_ON_CHANGE" ] && dc restart $RESTART_ON_CHANGE
if check; then
  echo "\$(date '+%F %T') $ENVN $REF ${SHA:0:12} by $WHO OK" >> .deploys.log
  dc ps --format '   {{.Service}}: {{.State}} {{.Status}}'
  command -v docker-cleanup >/dev/null && docker-cleanup --light >/dev/null 2>&1 || true
  command -v security-watch >/dev/null && security-watch accept apps >/dev/null 2>&1 || true   # new app containers from a deploy are expected
  exit 0
fi
echo "--- last logs:"; dc logs --tail 30 2>&1 | tail -60
echo "--- putting the previous version back"
[ -f ".\$(basename "\$C").previous" ] && cp ".\$(basename "\$C").previous" "\$C"
for i in $BUILT; do docker image inspect "\$i-previous" >/dev/null 2>&1 && docker tag "\$i-previous" "\$i"; done
dc up -d; check && echo "previous version is running again" || echo "PREVIOUS VERSION ALSO NOT HEALTHY: check by hand now"
echo "\$(date '+%F %T') $ENVN $REF ${SHA:0:12} by $WHO FAILED (rolled back)" >> .deploys.log
exit 1
REMOTE
say "done: $APP $ENVN is running $REF (${SHA:0:7})"
