#!/bin/bash
# Rauchtest der Weboberfläche (für CI und von Hand).
#   tests/web_smoke.sh http://127.0.0.1:8080            (Server ohne Token)
#   tests/web_smoke.sh http://127.0.0.1:8080 "$TOKEN"   (Server mit Token, make web AUTH=1)
# Prüft: Schutz vor fremden Webseiten (ohne Passwort), Editor-Bündel, Einzeldatei-Modul (hello) und ein
# Mehrdatei-Modul (2 x .c + 1 x .h) per API in der VM.
set -euo pipefail
BASE=${1:?Basis-URL fehlt}; TOKEN=${2:-}
cd "$(dirname "$0")/.."
LOG=web_smoke.log

api() { curl -sf -H "X-Token: $TOKEN" -H "X-Klab: 1" -H 'Content-Type: application/json' "$@"; }
status() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
check() { [ "$2" = "$3" ] || { echo "FEHLER: $1: erwartet $3, bekommen $2"; exit 1; }; echo "ok: $1 -> $3"; }

# Startet ein Modul (JSON-Datei mit {module, files}), wartet aufs Ende, schreibt die Ausgabe nach $LOG.
run_and_wait() {
    api -d @"$1" "$BASE/api/run" >/dev/null
    local job running=True
    for _ in $(seq 1 300); do
        job=$(api "$BASE/api/job?since=0")
        running=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["running"])' <<<"$job")
        [ "$running" = False ] && break
        sleep 1
    done
    [ "$running" = False ] || { echo "FEHLER: Job nach 300 s nicht fertig"; exit 1; }
    python3 -c 'import json,sys; j=json.load(sys.stdin); print("\n".join(j["lines"])); sys.exit(0 if j["exit"]==0 else 1)' \
        <<<"$job" > "$LOG" || { tail -n 30 "$LOG"; echo "FEHLER: Job endete mit Fehler"; exit 1; }
}
expect() {
    grep -qF "$1" "$LOG" || { tail -n 30 "$LOG"; echo "FEHLER: '$1' fehlt in der Ausgabe"; exit 1; }
    echo "ok: Ausgabe enthält '$1'"
}

# Schutz vor fremden Webseiten / DNS-Rebinding (gilt auch ohne Token)
check "ohne X-Klab-Header"      "$(status -H "X-Token: $TOKEN" "$BASE/api/modules")" 403
check "fremder Origin (POST)"   "$(status -H "X-Token: $TOKEN" -H "X-Klab: 1" -H "Origin: http://boese.example.com" -d '{}' "$BASE/api/stop")" 403
check "fremder Host"            "$(status -H "X-Token: $TOKEN" -H "X-Klab: 1" -H "Host: boese.example.com" "$BASE/api/modules")" 403
check "korrekte Anfrage"        "$(status -H "X-Token: $TOKEN" -H "X-Klab: 1" "$BASE/api/modules")" 200
if [ -n "$TOKEN" ]; then
    check "mit Token-Modus, ohne Token" "$(status -H "X-Klab: 1" "$BASE/api/modules")" 401
fi

size=$(curl -sf -H "Accept-Encoding: gzip" "$BASE/vendor/editor.js" | gunzip | wc -c)
[ "$size" -gt 100000 ] || { echo "FEHLER: Editor-Bündel fehlt oder zu klein ($size Bytes)"; exit 1; }
echo "ok: Editor-Bündel wird ausgeliefert ($size Bytes)"

# 1) Einzeldatei-Modul hello
python3 -c 'import json; print(json.dumps({"module":"hello","files":{"main.c":open("src/hello/main.c").read()}}))' > smoke_hello.json
run_and_wait smoke_hello.json
expect "hello: Hallo aus dem Kernel!"

# 2) Mehrdatei-Modul: main.c + util.c + util.h
api -d '{"name":"smokemulti"}' "$BASE/api/new_module" >/dev/null
trap 'api -d "{\"name\":\"smokemulti\"}" "$BASE/api/delete_module" >/dev/null 2>&1 || true; rm -f smoke_hello.json smoke_multi.json' EXIT
python3 - > smoke_multi.json <<'PY'
import json
print(json.dumps({"module": "smokemulti", "files": {
    "util.h": "#ifndef UTIL_H\n#define UTIL_H\nint mul(int a, int b);\n#endif\n",
    "util.c": '#include "util.h"\nint mul(int a, int b) { return a * b; }\n',
    "main.c": '#include <linux/module.h>\n#include <linux/kernel.h>\n#include "util.h"\n'
              'static int __init m_init(void) { pr_info("smokemulti: 6 * 7 = %d\\n", mul(6, 7)); return 0; }\n'
              'static void __exit m_exit(void) { }\n'
              'module_init(m_init);\nmodule_exit(m_exit);\nMODULE_LICENSE("GPL");\n'}}))
PY
run_and_wait smoke_multi.json
expect "smokemulti: 6 * 7 = 42"
