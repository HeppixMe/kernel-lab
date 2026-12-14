#!/usr/bin/env python3
"""kernel-lab Web-Oberfläche: Editor + Ausführen-Knopf für Kernelmodule.

Läuft IM Container (siehe `make web`). Nur Python-Standardbibliothek.

Ein Modul ist ein Ordner src/<modul>/ mit .c- und .h-Dateien (flach, ohne
Unterordner). Alle .c-Dateien werden zu <modul>.ko zusammengebaut.

  GET  /                          die Seite (web/index.html)
  GET  /vendor/editor.js          der gebündelte Editor (CodeMirror, MIT-Lizenz)
  GET  /api/modules               [{name, files:[...]}]
  GET  /api/file?module=M&path=P  Quelltext von src/M/P
  POST /api/save                  {module, path, code}
  POST /api/new_module            {name}             legt src/<name>/main.c an
  POST /api/new_file              {module, path}     legt Datei mit Vorlage an
  POST /api/rename_file           {module, path, new}
  POST /api/delete_file           {module, path}
  POST /api/rename_module         {name, new}
  POST /api/delete_module         {name}
  POST /api/run                   {module, files:{pfad:code,...}} speichert, startet run.sh
  POST /api/stop                  bricht den laufenden Job ab
  GET  /api/job?since=N           Ausgabezeilen ab Zeile N + Status

Schutz ohne Passwort (immer aktiv): /api-Aufrufe brauchen den Header "X-Klab: 1"
(Webseiten anderer Herkunft können ihn nicht setzen), der Origin muss zum Host passen,
und der Host-Name muss eine IP, "localhost", "*.local" oder ein Name ohne Punkt sein
(gegen DNS-Rebinding). Optional zusätzlich ein Token: Umgebungsvariable KLAB_TOKEN,
dann brauchen /api-Aufrufe auch den Header "X-Token".
Es läuft immer nur ein Job gleichzeitig.
"""
import gzip
import hashlib
import hmac
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LAB = Path(os.environ.get("KLAB_DIR", "/lab"))
SRC = LAB / "src"
INDEX = LAB / "web" / "index.html"
STATIC = {"/vendor/editor.js": (LAB / "web" / "vendor" / "editor.js", "application/javascript; charset=utf-8")}
_static_cache = {}          # Pfad -> (mtime, etag, roh, gzip)
TOKEN = os.environ.get("KLAB_TOKEN", "")
PORT = int(os.environ.get("KLAB_PORT", "8080"))
TIMEOUT = int(os.environ.get("TIMEOUT", "120"))

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")                 # Modulname
FILE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,58}\.(c|h)$")    # Dateiname
MAX_CODE = 200_000          # Bytes Quelltext pro Datei
MAX_BODY = 2_000_000        # Bytes pro Anfrage
MAX_FILES = 40              # Dateien pro Modul
MAX_LINES = 20_000          # Ausgabezeilen pro Job
JOB_LIMIT = TIMEOUT + 240   # harte Obergrenze (Build + VM) in Sekunden
MAIN = "main.c"
EXTRA_HOSTS = {h.strip().lower() for h in os.environ.get("KLAB_ALLOWED_HOSTS", "").split(",") if h.strip()}
IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def host_ok(host_header):
    """Host-Header prüfen (Schutz vor DNS-Rebinding): IP-Adresse, localhost, *.local,
    ein Name ohne Punkt (z. B. "raspberrypi") oder ausdrücklich erlaubt."""
    h = (host_header or "").strip().lower()
    if h.startswith("["):                                   # IPv6: [::1]:8080
        return h.find("]") > 0
    h = h.rsplit(":", 1)[0] if ":" in h else h
    return bool(h) and (IPV4_RE.match(h) or h == "localhost" or h.endswith(".local")
                        or "." not in h or h in EXTRA_HOSTS)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ----------------------------------------------------------- Projektdateien ---
def template(path, module):
    if path == MAIN:
        return f'''#include <linux/init.h>
#include <linux/module.h>
#include <linux/kernel.h>

static int __init {module}_init(void)
{{
\tpr_info("{module}: geladen\\n");
\treturn 0;
}}

static void __exit {module}_exit(void)
{{
\tpr_info("{module}: entladen\\n");
}}

module_init({module}_init);
module_exit({module}_exit);

MODULE_LICENSE("GPL");
'''
    if path.endswith(".h"):
        guard = re.sub(r"[^A-Za-z0-9]", "_", path).upper()
        return f"#ifndef {guard}\n#define {guard}\n\n\n\n#endif /* {guard} */\n"
    return "#include <linux/kernel.h>\n\n"


def module_dir(name):
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise ApiError(400, "Ungültiger Modulname (Buchstabe am Anfang, dann Buchstaben/Ziffern/_, max. 40 Zeichen).")
    d = SRC / name
    if not d.is_dir() or d.is_symlink():
        raise ApiError(404, "Modul nicht gefunden.")
    return d


def file_name(module, path):
    if not isinstance(path, str) or not FILE_RE.match(path):
        raise ApiError(400, "Ungültiger Dateiname (nur Buchstaben, Ziffern, _ - . und Endung .c oder .h).")
    if path == f"{module}.c":
        raise ApiError(400, f"Eine Datei darf nicht {module}.c heißen (so heißt das Modul selbst) – nimm z. B. main.c.")
    return path


def list_files(d):
    return sorted(p.name for p in d.iterdir()
                  if FILE_RE.match(p.name) and p.is_file() and not p.is_symlink())


def list_modules():
    mods = []
    for d in sorted(SRC.iterdir()):
        if d.is_dir() and not d.is_symlink() and NAME_RE.match(d.name) and d.name != "main":
            mods.append({"name": d.name, "files": list_files(d)})
    return mods


def write_file(d, path, code):
    if not isinstance(code, str):
        raise ApiError(400, "Kein Quelltext übergeben.")
    data = code.replace("\r\n", "\n").encode("utf-8")
    if len(data) > MAX_CODE:
        raise ApiError(400, "Quelltext zu groß.")
    if not (d / path).exists() and len(list_files(d)) >= MAX_FILES:
        raise ApiError(400, f"Zu viele Dateien (max. {MAX_FILES}).")
    tmp = d / f".{path}.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, d / path)


def migrate_flat_files():
    """Ältere Version: src/<name>.c -> src/<name>/main.c (nur wenn Ordner noch fehlt)."""
    for p in sorted(SRC.glob("*.c")):
        name = p.stem
        if p.is_file() and not p.is_symlink() and NAME_RE.match(name) and name != "main" and not (SRC / name).exists():
            (SRC / name).mkdir()
            os.replace(p, SRC / name / MAIN)
            print(f"migriert: {p.name} -> {name}/{MAIN}", flush=True)


# --------------------------------------------------------------------- Jobs ---
class Job:
    """Ein laufender oder beendeter run.sh-Aufruf."""

    def __init__(self, name):
        self.name = name
        self.lines = []
        self.exit = None            # None = läuft noch
        self.proc = None
        self.stopped = False
        self.lock = threading.Lock()

    def add(self, text):
        with self.lock:
            if len(self.lines) < MAX_LINES:
                self.lines.append(text)
            elif len(self.lines) == MAX_LINES:
                self.lines.append("[... Ausgabe abgeschnitten ...]")

    def start(self):
        env = dict(os.environ, MODULE=self.name, TIMEOUT=str(TIMEOUT))
        self.proc = subprocess.Popen(
            ["bash", str(LAB / "run.sh")],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, env=env, start_new_session=True,
        )
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._watchdog, daemon=True).start()

    def kill(self):
        """Erst SIGTERM an die ganze Prozessgruppe (run.sh räumt dann auf),
        nach 5 s SIGKILL, falls noch etwas lebt."""
        self.stopped = True
        self._signal(signal.SIGTERM)
        threading.Timer(5, self._signal, args=(signal.SIGKILL,)).start()

    def _signal(self, sig):
        try:
            os.killpg(self.proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    def _read(self):
        for raw in iter(self.proc.stdout.readline, b""):
            self.add(raw.decode("utf-8", "replace").rstrip("\r\n"))
        rc = self.proc.wait()
        if self.stopped:
            self.add("== Abgebrochen.")
        with self.lock:
            self.exit = rc

    def _watchdog(self):
        deadline = time.time() + JOB_LIMIT
        while time.time() < deadline:
            if self.exit is not None:
                return
            time.sleep(1)
        if self.exit is None:
            self.add(f"FEHLER: Gesamtlimit von {JOB_LIMIT}s überschritten - Abbruch.")
            self.kill()


current = None                  # letzter Job
current_lock = threading.Lock()


def load_static(url_path):
    """Statische Datei samt ETag und gzip-Variante (im Speicher gecacht)."""
    path, ctype = STATIC[url_path]
    mtime = path.stat().st_mtime_ns
    hit = _static_cache.get(url_path)
    if not hit or hit[0] != mtime:
        raw = path.read_bytes()
        hit = (mtime, '"%s"' % hashlib.sha256(raw).hexdigest()[:20], raw, gzip.compress(raw, 6))
        _static_cache[url_path] = hit
    return hit, ctype


# ------------------------------------------------------------------ Aktionen ---
def act_save(d):
    module = d["module"]
    md = module_dir(module)
    path = file_name(module, d.get("path"))
    write_file(md, path, d.get("code"))
    return {"ok": True}


def act_new_module(d):
    name = d.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name) or name == "main":
        raise ApiError(400, "Ungültiger Modulname (Buchstabe am Anfang, dann Buchstaben/Ziffern/_; „main“ ist reserviert).")
    if (SRC / name).exists():
        raise ApiError(409, "Es gibt schon ein Modul mit diesem Namen.")
    (SRC / name).mkdir()
    write_file(SRC / name, MAIN, template(MAIN, name))
    return {"ok": True}


def act_new_file(d):
    module = d["module"]
    md = module_dir(module)
    path = file_name(module, d.get("path"))
    if (md / path).exists():
        raise ApiError(409, "Die Datei gibt es schon.")
    write_file(md, path, d["code"] if isinstance(d.get("code"), str) else template(path, module))
    return {"ok": True}


def act_rename_file(d):
    module = d["module"]
    md = module_dir(module)
    old, new = file_name(module, d.get("path")), file_name(module, d.get("new"))
    if not (md / old).is_file():
        raise ApiError(404, "Datei nicht gefunden.")
    if (md / new).exists():
        raise ApiError(409, "Es gibt schon eine Datei mit diesem Namen.")
    os.rename(md / old, md / new)
    return {"ok": True}


def act_delete_file(d):
    module = d["module"]
    md = module_dir(module)
    path = file_name(module, d.get("path"))
    if not (md / path).is_file():
        raise ApiError(404, "Datei nicht gefunden.")
    (md / path).unlink()
    return {"ok": True}


def act_rename_module(d):
    module_dir(d.get("name"))
    new = d.get("new")
    if not isinstance(new, str) or not NAME_RE.match(new) or new == "main":
        raise ApiError(400, "Ungültiger neuer Modulname.")
    if (SRC / new).exists():
        raise ApiError(409, "Es gibt schon ein Modul mit diesem Namen.")
    if (SRC / d["name"] / f"{new}.c").exists():
        raise ApiError(409, f"Die Datei {new}.c im Modul müsste zuerst umbenannt werden.")
    os.rename(SRC / d["name"], SRC / new)
    return {"ok": True}


def act_delete_module(d):
    md = module_dir(d.get("name"))
    shutil.rmtree(md)
    return {"ok": True}


def act_run(d):
    global current
    module = d.get("module")
    md = module_dir(module)
    files = d.get("files") or {}
    if not isinstance(files, dict):
        raise ApiError(400, "files muss ein Objekt sein.")
    with current_lock:
        if current is not None and current.exit is None:
            raise ApiError(409, "Es läuft schon ein Job.")
        for path, code in files.items():
            write_file(md, file_name(module, path), code)
        if not any(p.endswith(".c") for p in list_files(md)):
            raise ApiError(400, "Das Modul hat keine .c-Datei.")
        job = Job(module)
        job.start()
        current = job
    return {"ok": True}


def act_stop(_d):
    job = current
    if job is not None and job.exit is None:
        job.kill()
    return {"ok": True}


ACTIONS = {
    "/api/save": act_save, "/api/new_module": act_new_module, "/api/new_file": act_new_file,
    "/api/rename_file": act_rename_file, "/api/delete_file": act_delete_file,
    "/api/rename_module": act_rename_module, "/api/delete_module": act_delete_module,
    "/api/run": act_run, "/api/stop": act_stop,
}


# ------------------------------------------------------------------- HTTP ---
class Handler(BaseHTTPRequestHandler):
    server_version = "klab"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def send(self, status, body, ctype="application/json; charset=utf-8", extra=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; img-src data:; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def guard(self, api):
        """Schutz ohne Passwort. Gibt eine Fehlermeldung zurück oder None."""
        host = self.headers.get("Host", "")
        if not host_ok(host):
            return "Host nicht erlaubt (Zugriff per IP-Adresse oder Rechnername im Heimnetz verwenden)."
        origin = self.headers.get("Origin")
        if origin is not None and origin.split("://", 1)[-1].lower() != host.lower():
            return "Fremde Herkunft (Origin) nicht erlaubt."
        if api and self.headers.get("X-Klab") != "1":
            return "Header X-Klab fehlt."
        return None

    def authed(self):
        if not TOKEN:                       # kein Token konfiguriert: offen (Schutz s. guard)
            return True
        given = self.headers.get("X-Token", "")
        return hmac.compare_digest(given.encode(), TOKEN.encode())

    def read_body(self):
        """Liest den Request-Body IMMER vollständig (sonst bleibt bei Keep-Alive
        Rest in der Verbindung hängen). Gibt Bytes zurück oder None bei Unsinn."""
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if n < 0 or n > MAX_BODY:
            return None
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        url = urlparse(self.path)
        err = self.guard(url.path.startswith("/api/"))
        if err:
            return self.send(403, {"error": err})
        if url.path in ("/", "/index.html"):
            return self.send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
        if url.path in STATIC:
            (mtime, etag, raw, gz), ctype = load_static(url.path)
            hdr = {"ETag": etag, "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                for k, v in hdr.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if "gzip" in self.headers.get("Accept-Encoding", ""):
                hdr["Content-Encoding"] = "gzip"
                return self.send(200, gz, ctype, hdr)
            return self.send(200, raw, ctype, hdr)
        if not url.path.startswith("/api/"):
            return self.send(404, {"error": "nicht gefunden"})
        if not self.authed():
            return self.send(401, {"error": "Token fehlt oder falsch"})
        q = parse_qs(url.query)
        try:
            if url.path == "/api/modules":
                return self.send(200, {"modules": list_modules()})

            if url.path == "/api/file":
                module = (q.get("module") or [""])[0]
                md = module_dir(module)
                path = file_name(module, (q.get("path") or [""])[0])
                f = md / path
                if not f.is_file() or f.is_symlink():
                    raise ApiError(404, "Datei nicht gefunden.")
                return self.send(200, {"module": module, "path": path, "code": f.read_text("utf-8", "replace")})

            if url.path == "/api/job":
                try:
                    since = max(0, int((q.get("since") or ["0"])[0]))
                except ValueError:
                    since = 0
                job = current
                if job is None:
                    return self.send(200, {"id": 0, "running": False, "lines": [], "next": 0, "exit": None})
                with job.lock:
                    lines = job.lines[since:]
                    nxt = len(job.lines)
                    rc = job.exit
                return self.send(200, {"id": id(job), "module": job.name, "running": rc is None,
                                       "lines": lines, "next": nxt, "exit": rc})
        except ApiError as e:
            return self.send(e.status, {"error": e.msg})
        return self.send(404, {"error": "nicht gefunden"})

    def do_POST(self):
        url = urlparse(self.path)
        raw = self.read_body()
        if raw is None:
            self.close_connection = True    # Body nicht gelesen -> Verbindung nicht wiederverwenden
        err = self.guard(True)
        if err:
            return self.send(403, {"error": err})
        if not self.authed():
            return self.send(401, {"error": "Token fehlt oder falsch"})
        if raw is None:
            return self.send(400, {"error": "Ungültige Anfrage"})
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self.send(400, {"error": "Ungültige Anfrage"})
        action = ACTIONS.get(url.path)
        if action is None:
            return self.send(404, {"error": "nicht gefunden"})
        try:
            return self.send(200, action(data))
        except ApiError as e:
            return self.send(e.status, {"error": e.msg})
        except KeyError:
            return self.send(400, {"error": "Angaben fehlen."})
        except OSError as e:
            return self.send(500, {"error": f"Dateifehler: {e.strerror or e}"})


def main():
    if TOKEN and len(TOKEN) < 16:
        sys.exit("KLAB_TOKEN ist zu kurz (mind. 16 Zeichen) - leer lassen für Betrieb ohne Passwort.")
    migrate_flat_files()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"kernel-lab Web läuft auf Port {PORT} ({'mit Token' if TOKEN else 'OHNE Passwort - nur im vertrauten Netz betreiben'})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
