#!/usr/bin/env python3
"""kernel-lab Web-Oberfläche: Editor + Ausführen-Knopf für Kernelmodule.

Läuft IM Container (siehe `make web`). Nur Python-Standardbibliothek.

  GET  /                 die Seite (web/index.html)
  GET  /api/files        Liste der Module in src/
  GET  /api/file?name=X  Quelltext von src/X.c
  POST /api/save         {name, code}  -> speichert src/<name>.c
  POST /api/rename       {name, new}   -> benennt src/<name>.c um
  POST /api/delete       {name}        -> löscht src/<name>.c
  GET  /vendor/editor.js der gebündelte Editor (CodeMirror, MIT-Lizenz)
  POST /api/run          {name, code}  -> speichert und startet run.sh
  POST /api/stop         bricht den laufenden Job ab
  GET  /api/job?since=N  Ausgabezeilen ab Zeile N + Status

Alle /api-Aufrufe brauchen den Header "X-Token" (Umgebungsvariable KLAB_TOKEN).
Es läuft immer nur ein Job gleichzeitig.
"""
import gzip
import hashlib
import hmac
import json
import os
import re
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

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
MAX_CODE = 200_000          # Bytes Quelltext
MAX_LINES = 20_000          # Ausgabezeilen pro Job
JOB_LIMIT = TIMEOUT + 240   # harte Obergrenze (Build + VM) in Sekunden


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


def write_source(name, code):
    """Speichert src/<name>.c atomar. Gibt eine Fehlermeldung oder None zurück."""
    if not isinstance(name, str) or not NAME_RE.match(name):
        return "Ungültiger Name (Buchstabe am Anfang, dann Buchstaben/Ziffern/_, max. 40 Zeichen)."
    if not isinstance(code, str):
        return "Kein Quelltext übergeben."
    data = code.replace("\r\n", "\n").encode("utf-8")
    if len(data) > MAX_CODE:
        return "Quelltext zu groß."
    tmp = SRC / f".{name}.c.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, SRC / f"{name}.c")
    return None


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


class Handler(BaseHTTPRequestHandler):
    server_version = "klab"
    protocol_version = "HTTP/1.1"

    # --- Hilfsfunktionen -------------------------------------------------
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

    def authed(self):
        given = self.headers.get("X-Token", "")
        return bool(TOKEN) and hmac.compare_digest(given.encode(), TOKEN.encode())

    def read_body(self):
        """Liest den Request-Body IMMER vollständig (sonst bleibt bei Keep-Alive
        Rest in der Verbindung hängen). Gibt Bytes zurück oder None bei Unsinn."""
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if n < 0 or n > MAX_CODE * 2 + 1000:
            return None
        return self.rfile.read(n) if n else b""

    # --- Routen ----------------------------------------------------------
    def do_GET(self):
        url = urlparse(self.path)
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

        if url.path == "/api/files":
            names = sorted(p.stem for p in SRC.glob("*.c") if NAME_RE.match(p.stem))
            return self.send(200, {"files": names})

        if url.path == "/api/file":
            name = (q.get("name") or [""])[0]
            if not NAME_RE.match(name) or not (SRC / f"{name}.c").is_file():
                return self.send(404, {"error": "Datei nicht gefunden"})
            return self.send(200, {"name": name,
                                   "code": (SRC / f"{name}.c").read_text("utf-8", "replace")})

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
            return self.send(200, {"id": id(job), "name": job.name, "running": rc is None,
                                   "lines": lines, "next": nxt, "exit": rc})

        return self.send(404, {"error": "nicht gefunden"})

    def do_POST(self):
        global current
        url = urlparse(self.path)
        raw = self.read_body()
        if raw is None:
            self.close_connection = True    # Body nicht gelesen -> Verbindung nicht wiederverwenden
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

        if url.path == "/api/save":
            err = write_source(data.get("name"), data.get("code"))
            return self.send(400 if err else 200, {"error": err} if err else {"ok": True})

        if url.path == "/api/delete":
            name = data.get("name")
            if not isinstance(name, str) or not NAME_RE.match(name) or not (SRC / f"{name}.c").is_file():
                return self.send(404, {"error": "Datei nicht gefunden"})
            (SRC / f"{name}.c").unlink()
            return self.send(200, {"ok": True})

        if url.path == "/api/rename":
            old, new = data.get("name"), data.get("new")
            if not all(isinstance(x, str) and NAME_RE.match(x) for x in (old, new)):
                return self.send(400, {"error": "Ungültiger Name."})
            if not (SRC / f"{old}.c").is_file():
                return self.send(404, {"error": "Datei nicht gefunden"})
            if (SRC / f"{new}.c").exists():
                return self.send(409, {"error": "Es gibt schon ein Modul mit diesem Namen."})
            os.rename(SRC / f"{old}.c", SRC / f"{new}.c")
            return self.send(200, {"ok": True})

        if url.path == "/api/run":
            with current_lock:
                if current is not None and current.exit is None:
                    return self.send(409, {"error": "Es läuft schon ein Job."})
                err = write_source(data.get("name"), data.get("code"))
                if err:
                    return self.send(400, {"error": err})
                job = Job(data["name"])
                job.start()
                current = job
            return self.send(200, {"ok": True})

        if url.path == "/api/stop":
            job = current
            if job is not None and job.exit is None:
                job.kill()
            return self.send(200, {"ok": True})

        return self.send(404, {"error": "nicht gefunden"})


def main():
    if not TOKEN or len(TOKEN) < 16:
        sys.exit("KLAB_TOKEN fehlt oder ist zu kurz (mind. 16 Zeichen). Start per 'make web'.")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True
    print(f"kernel-lab Web läuft auf Port {PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
