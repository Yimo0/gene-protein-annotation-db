#!/bin/sh
set -eu

fail() { printf '%s\n' "$*" >&2; exit 1; }

cd "$(dirname "$0")/.."
for tool in docker curl jq openssl timeout; do
    command -v "$tool" >/dev/null || fail "Missing command: $tool"
done
docker compose version
umask 077
project="gpdb-smoke-$(openssl rand -hex 8)"
work=$(mktemp -d "${TMPDIR:-/tmp}/gpdb-smoke.XXXXXXXX")
started=false
compose() {
    timeout 600 docker compose -p "$project" --env-file "$work/.env" -f deploy/docker-compose.yml "$@"
}
cleanup() {
    result=$?
    trap - 0 HUP INT TERM
    if [ "$started" = true ]; then
        if [ "$result" -ne 0 ]; then
            compose ps -a >&2 || :
            compose logs --no-color >&2 || :
        fi
        compose down -v --rmi local || result=1
    fi
    rm -rf "$work"
    exit "$result"
}
trap cleanup 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

JWT_SECRET_KEY=$(openssl rand -hex 32)
POSTGRES_PASSWORD=$(openssl rand -hex 32)
GPDB_USER_PASSWORD=$(openssl rand -hex 24)
WEB_PORT=${WEB_PORT:-$(sed -n 's/^WEB_PORT=//p' .env.example)}
export JWT_SECRET_KEY POSTGRES_PASSWORD GPDB_USER_PASSWORD WEB_PORT
if [ "${GITHUB_ACTIONS:-}" = true ]; then
    printf '::add-mask::%s\n' "$JWT_SECRET_KEY" "$POSTGRES_PASSWORD" "$GPDB_USER_PASSWORD"
fi
awk -F= '/^(JWT_SECRET_KEY|POSTGRES_PASSWORD|WEB_PORT)=/ { print $1 "=" ENVIRON[$1]; next } { print }' \
    .env.example > "$work/.env"

started=true
compose up -d --build --wait --wait-timeout 300
migrate_id=$(compose ps -a -q migrate)
state=$(docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' "$migrate_id")
[ "$state" = 'exited 0' ] || fail "migrate: $state"
for service in backend web; do
    container=$(compose ps -q "$service")
    health=$(docker inspect -f '{{.State.Health.Status}}' "$container")
    [ "$health" = healthy ] || fail "$service: $health"
done

base="http://localhost:$WEB_PORT"
http200() {
    route=$1
    output=$2
    shift 2
    code=$(curl -qsS --noproxy '*' --connect-timeout 5 --max-time 20 \
        -o "$output" -w '%{http_code}' "$@" "$base$route") || fail "curl failed for $route"
    [ "$code" = 200 ] || fail "$route returned HTTP $code"
}

http200 /api/v1/health "$work/health.json"
jq -e '.status == "ok" and .db == "ok"' "$work/health.json" >/dev/null || fail "Database health check failed"
http200 /api/v1/meta "$work/meta.json"
jq -e --slurpfile manifest data/snapshot/2026-12-08/MANIFEST.json '
    ($manifest[0].files | map({source, source_version}) | unique) as $expected |
    length == 4 and (map({source, source_version}) | sort_by(.source)) == ($expected | sort_by(.source))
    and all(.[]; .snapshot_id == $manifest[0].snapshot_id)
' "$work/meta.json" >/dev/null || fail "Source versions differ from the snapshot manifest"

http200 / "$work/index.html" -D "$work/index.headers"
grep -Eiq '^content-type:[[:space:]]*text/html([;[:space:]]|$)' "$work/index.headers" || fail "Expected text/html at /"
grep -Fq 'id="root"' "$work/index.html" || fail "Frontend root element is missing"
grep -Eq 'src="/assets/[^"]+\.js"' "$work/index.html" || fail "Built JavaScript bundle is missing from index.html"
http200 /proteins/P38398 "$work/deep.html"
cmp "$work/index.html" "$work/deep.html" || fail "SPA deep link differs from the home page"
http200 '/api/v1/genes?q=BRCA1' "$work/genes.json"
jq -e 'any(.items[]; .stable_id == "HGNC:1100" and .symbol == "BRCA1")' "$work/genes.json" \
    >/dev/null || fail "BRCA1 search did not return HGNC:1100"

compose exec -T -e GPDB_USER_PASSWORD backend flask --app wsgi create-user --username smoke_admin --role maintainer
jq -n '{username:"smoke_admin", password:env.GPDB_USER_PASSWORD}' > "$work/credentials.json"
http200 /api/v1/auth/login "$work/login.json" -H 'Content-Type: application/json' --data-binary "@$work/credentials.json"
jq -er '.token | strings | select(length > 0) | "Authorization: Bearer " + .' \
    "$work/login.json" > "$work/auth.header" || fail "Login did not return a token"
http200 /api/v1/auth/me "$work/me.json" -H "@$work/auth.header"
jq -e '.username == "smoke_admin" and .role == "maintainer"' "$work/me.json" >/dev/null || fail "Wrong account or role"
http200 /api/v1/imports "$work/imports.json" -H "@$work/auth.header"
jq -e --slurpfile meta "$work/meta.json" '
    .total == 4 and (.items | length) == 4 and all(.items[]; .status == "succeeded")
    and (.items | map({source, source_version, snapshot_id, batch_id}) | sort_by(.source)) == ($meta[0] | sort_by(.source))
' "$work/imports.json" >/dev/null || fail "Expected four succeeded batches matching /meta"

if ! compose run --rm -T migrate > "$work/reload.log"; then
    cat "$work/reload.log" >&2
    fail "Second migration or import failed"
fi
cat "$work/reload.log"
jq -r 'sort_by(.source)[] | [.source, .batch_id, "skipped"] | @tsv' "$work/meta.json" > "$work/expected.tsv"
awk -F '\t' '$2 ~ /^[0-9]+$/ { print $1 "\t" $2 "\t" $3 }' "$work/reload.log" | LC_ALL=C sort > "$work/actual.tsv"
diff -u "$work/expected.tsv" "$work/actual.tsv" || fail "Expected a skipped row for each original batch ID"
http200 /api/v1/imports "$work/after.json" -H "@$work/auth.header"
jq -es '.[0] == .[1]' "$work/imports.json" "$work/after.json" >/dev/null || fail "Batch history changed on the second import"
printf '%s\n' 'Compose smoke passed: healthy services, frontend, API, maintainer access and four skipped batches.'
