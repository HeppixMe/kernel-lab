#!/bin/bash
# Rauchtest der Weboberfläche (für CI und von Hand).
#   tests/web_smoke.sh http://127.0.0.1:8080 "$(cat .klab-token)"
# Prüft: Token-Schutz, Modul per API ausführen, Meldung des Moduls in der Ausgabe.
set -euo pipefail
BASE=${1:?Basis-URL fehlt}; TOKEN=${2:?Token fehlt}
EXPECT="hello: Hallo aus dem Kernel!"
cd "$(dirname "$0")/.."

code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/files")
[ "$code" = 401 ] || { echo "FEHLER: /api/files ohne Token liefert $code statt 401"; exit 1; }
echo "ok: ohne Token -> 401"

size=$(curl -sf -H "Accept-Encoding: gzip" "$BASE/vendor/editor.js" | gunzip | wc -c)
[ "$size" -gt 100000 ] || { echo "FEHLER: Editor-Bündel fehlt oder zu klein ($size Bytes)"; exit 1; }
echo "ok: Editor-Bündel wird ausgeliefert ($size Bytes)"

body=$(python3 -c 'import json,sys; print(json.dumps({"name":"hello","code":open("src/hello.c").read()}))')
curl -sf -H "X-Token: $TOKEN" -d "$body" "$BASE/api/run" >/dev/null
echo "ok: Job gestartet"

for _ in $(seq 1 300); do
    job=$(curl -sf -H "X-Token: $TOKEN" "$BASE/api/job?since=0")
    running=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["running"])' <<<"$job")
    [ "$running" = False ] && break
    sleep 1
done
[ "$running" = False ] || { echo "FEHLER: Job nach 300 s nicht fertig"; exit 1; }

python3 -c 'import json,sys; j=json.load(sys.stdin); print("\n".join(j["lines"])); sys.exit(0 if j["exit"]==0 else 1)' <<<"$job" \
    > web_smoke.log || { tail -n 30 web_smoke.log; echo "FEHLER: Job endete mit Fehler"; exit 1; }
grep -qF "$EXPECT" web_smoke.log || { tail -n 30 web_smoke.log; echo "FEHLER: '$EXPECT' fehlt in der Ausgabe"; exit 1; }
echo "ok: Ausgabe enthält '$EXPECT'"
