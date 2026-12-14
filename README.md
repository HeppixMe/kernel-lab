# kernel-lab

Linux-Kernelmodule auf dem Raspberry Pi ausprobieren – **ohne Risiko für den Pi**.
Du schreibst C-Code im Handy-Browser, drückst **▶ Ausführen**, und siehst die Kernel-Meldungen.

Was dabei passiert:

1. Ein Docker-Container (Debian Bookworm) baut dein Modul gegen einen Debian-Kernel.
2. Das Modul wird in einer **QEMU-VM** mit genau diesem Kernel geladen (`insmod`), danach wieder entladen (`rmmod`).
3. Die VM schaltet sich selbst ab – auch bei Fehler, Kernel-Panic oder Endlosschleife (Timeout, Standard 120 s).

Der Kernel des Pi wird **nie** berührt. Der Container läuft ohne `--privileged`, ohne root, ohne Capabilities,
mit schreibgeschütztem Dateisystem und Ressourcen-Limits. Die VM hat keine Netzwerkkarte.

## Installation (einmalig)

Voraussetzung: Raspberry Pi mit **64-bit-OS** und Docker.

```bash
uname -m            # muss "aarch64" ausgeben
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER      # danach einmal ab- und wieder anmelden
sudo apt install -y git make
```

Projekt holen:

```bash
git clone https://github.com/HeppixMe/kernel-lab.git
cd kernel-lab
```

Das Docker-Image wird beim ersten Start automatisch gebaut (einige Minuten, braucht Internet; danach gecacht).

## Start mit Weboberfläche (Handy)

```bash
make web
```

Im Terminal erscheint eine Adresse wie `http://192.168.1.50:8080/#token=…`. Öffne sie im Browser
deines Handys (gleiches WLAN). Der Token wird gespeichert, danach reicht `http://<pi-ip>:8080/`.

- **Datei-Auswahl oben**: Modul wählen. **＋** legt ein neues Modul an, **⋯** öffnet das Menü
  (Speichern, Suchen/Ersetzen, Schriftgröße, Zeilenumbruch, Umbenennen, Löschen).
- **Editor / Ausgabe**: Reiter zum Umschalten. **▶ Ausführen** speichert, baut und startet die VM; die Ausgabe
  erscheint live. **■ Stopp** bricht ab.
- **Compiler-Fehler** werden im Editor rot unterlegt (Punkt am Rand, Wellenlinie, Text beim Antippen);
  ein Tipp auf die Fehlerzeile in der Ausgabe springt an die Stelle im Code.
- Grün hervorgehoben sind die Zeilen deines Moduls in der Ausgabe.

### Der Editor

Der Editor (CodeMirror 6, Optik wie VS Code „Dark+“) kann:

- Syntaxfarben für C, Zeilennummern, aktuelle Zeile hervorgehoben, Klammer-Paare, Code einklappen (Pfeil am Rand)
- **Autovervollständigung** mit Kernel-Funktionen und Snippets (`pr_info`, `kmalloc`, `mutex_lock`, `fops` …),
  `#include <linux/…>`-Vorschläge und Wörtern aus deinem Code; `modul` fügt ein komplettes Modul-Gerüst ein
- Klammern/Anführungszeichen automatisch schließen, automatisch einrücken (Tabs wie im Kernel-Stil)
- Suchen und Ersetzen (🔍), Rückgängig/Wiederholen (↶ ↷), Kommentar umschalten (`//`), Ein-/Ausrücken (⇥ ⇤)
- Mehrfachauswahl, Zeilen verschieben usw. mit Tastatur (Desktop): `Strg+Enter` = Ausführen, `Strg+S` = Speichern,
  `Strg+F` = Suchen, `Strg+/` = Kommentar, `Strg+Leertaste` = Vorschläge
- **Autosave**: 2 Sekunden nach der letzten Eingabe und beim Verlassen der Seite wird gespeichert
  (in der Statusleiste unten siehst du „✓ gespeichert“). Schriftgröße und Umbruch werden gemerkt.

Änderungen am Code brauchen **kein** neues Image – die Dateien aus `src/` und `web/` werden nur eingehängt.
Gespeicherte Module liegen als normale Dateien in `src/` (also auch per `git` versionierbar).

**Sicherheit der Weboberfläche:** Wer den Token kennt, kann auf dem Pi Code kompilieren und in der VM
ausführen lassen. Der Token steht in `.klab-token` (nicht in git). Die Verbindung ist unverschlüsselt (HTTP) –
nutze sie nur im vertrauten Heimnetz und gib den Port **nicht** ins Internet frei. Von unterwegs: VPN
(z. B. WireGuard oder Tailscale). Anderen Port: `make web PORT=9000`.

## Start ohne Oberfläche

```bash
make run                     # src/hello.c
make run MODULE=meinmodul    # src/meinmodul.c
make run TIMEOUT=300         # längeres VM-Timeout (Sekunden)
```

`make build` baut nur das Image. Der Exit-Code ist ≠ 0, wenn Build, `insmod` oder die VM fehlschlägt.

## Eigenes Modul hinzufügen

- **Im Browser:** **＋**, Namen eingeben (Buchstaben, Ziffern, `_`), Code schreiben, **▶ Ausführen**.
- **Als Datei:** `src/meinmodul.c` anlegen und `make run MODULE=meinmodul`. Das Modul heißt dann `meinmodul`.

Eine Datei = ein Modul (`src/<name>.c`). Die Meldungen schreibst du mit `pr_info(...)`; sie erscheinen in der Ausgabe.
Die Vorlage, die **＋** erzeugt, ist ein guter Startpunkt – oder schau in `src/hello.c`.

## Gut zu wissen

- Die VM läuft per Software-Emulation (ohne KVM) und ist deshalb langsamer als der Pi selbst. Wie lange ein Durchlauf dauert, hängt vom Pi-Modell ab; reicht das Timeout nicht, erhöhe es (`make run TIMEOUT=300`, bei `make web` ebenso).
- Der Kernel ist der aktuelle Debian-Bookworm-Kernel aus dem Image (nicht der des Pi). Mit `make build` wird er
  nicht automatisch aktualisiert; für ein Update: `docker build --no-cache -t kernel-lab - < Dockerfile`.
- Die Meldung „module verification failed … tainting kernel“ ist normal (das Modul ist nicht signiert).
- Keine Isolation ist absolut: Sie schützt vor Fehlern im eigenen Modul, nicht vor gezielten Angriffen auf QEMU.
  Führe daher nur Code aus, dem du vertraust.

## Editor selbst ändern (optional)

`web/vendor/editor.js` ist fertig gebaut im Repo, du brauchst Node.js nur, wenn du am Editor selbst arbeitest
(`web/editor/src/main.js`: Farben, Autovervollständigung, Funktionen):

```bash
cd web/editor
npm ci
npm run build      # schreibt ../vendor/editor.js
```

## Tests / CI

Der Workflow `.github/workflows/test.yml` läuft bei jedem Push auf einem arm64-Runner: Er baut das Image,
startet die VM per `make run`, prüft, dass die Meldung `hello: Hallo aus dem Kernel!` in der Ausgabe steht,
und testet die Weboberfläche per API (`tests/web_smoke.sh`).

## Dateien

| Datei | Zweck |
|---|---|
| `Dockerfile` | Werkzeugkasten: Compiler, Kernel + Header, QEMU, Python |
| `run.sh` | im Container: Modul bauen → initramfs → VM starten → Ergebnis prüfen |
| `web/server.py`, `web/index.html` | Weboberfläche (Server nur Python-Standardbibliothek) |
| `web/vendor/editor.js` | fertig gebündelter Editor (CodeMirror), Lizenzen in `web/vendor/THIRD-PARTY.txt` |
| `web/editor/` | Quelltext des Editor-Bündels (nur nötig, wenn du den Editor ändern willst) |
| `src/hello.c` | Hello-World-Modul |
| `Makefile` | `make build`, `make run`, `make web` |
| `tests/web_smoke.sh` | API-Rauchtest für CI |
