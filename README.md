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

Im Terminal erscheint eine Adresse wie `http://192.168.1.50:8080/`. Öffne sie im Browser deines Handys
(gleiches WLAN) – **ohne Passwort**. Tipp: als Lesezeichen speichern oder „Zum Startbildschirm hinzufügen“.

- **Modul-Auswahl oben**: Modul wählen oder mit „＋ Neues Modul …“ anlegen. **>_** öffnet die Befehlspalette,
  **⋯** das Menü (Speichern, Suchen, Schriftgröße, Zeilenumbruch, Minimap, Modul umbenennen/löschen).
- **Tabs**: Jede geöffnete Datei hat einen Tab wie in VS Code (Punkt = ungespeichert, × = schließen).
  **☰** zeigt alle Dateien des Moduls (öffnen, umbenennen, löschen), **＋** legt eine neue Datei an.
  Jeder Tab merkt sich Rückgängig-Verlauf, Cursor und Scroll-Position.
- **Editor / Ausgabe**: Reiter zum Umschalten. **▶ Ausführen** speichert alle Dateien, baut und startet die VM;
  die Ausgabe erscheint live. **■ Stopp** bricht ab.
- **Compiler-Fehler** werden in der betroffenen Datei rot unterlegt (Punkt am Rand, Wellenlinie, Marke in der
  Minimap, roter Tab). Ein Tipp auf die Fehlerzeile in der Ausgabe öffnet die Datei und springt an die Stelle.
- Grün hervorgehoben sind die Zeilen deines Moduls in der Ausgabe.

### Die Befehlspalette (`>_`)

Wie in VS Code (`Strg+Umschalt+P` oder `F1`, auf dem Handy der Knopf **>_**):

- `>` und tippen: **Befehle** (Ausführen, Speichern, Neue Datei, Tab schließen, Modul wechseln, Minimap, Schriftgröße …).
  Es genügen einzelne Buchstaben: `>mini` findet „Minimap umschalten“.
- ohne `>` (`Strg+P`): **Dateien und Module** schnell öffnen.
- `:42` springt zu Zeile 42.

### Der Editor

Der Editor (CodeMirror 6, Optik wie VS Code „Dark+“) kann:

- Syntaxfarben für C, Zeilennummern, aktuelle Zeile hervorgehoben, Klammer-Paare, Code einklappen (Pfeil am Rand)
- **Minimap** rechts: verkleinerter Code in Syntaxfarben mit Fehlermarken; antippen oder ziehen scrollt
  (abschaltbar im Menü oder per Palette)
- **Autovervollständigung** mit Kernel-Funktionen und Snippets (`pr_info`, `kmalloc`, `mutex_lock`, `fops` …),
  `#include <linux/…>`-Vorschläge und Wörtern aus deinem Code; `modul` fügt ein komplettes Modul-Gerüst ein
- Klammern/Anführungszeichen automatisch schließen, automatisch einrücken (Tabs wie im Kernel-Stil)
- Suchen und Ersetzen (🔍), Rückgängig/Wiederholen (↶ ↷), Kommentar umschalten (`//`), Ein-/Ausrücken (⇥ ⇤)
- Mehrfachauswahl, Zeilen verschieben usw. mit Tastatur (Desktop): `Strg+Enter` = Ausführen, `Strg+S` = Speichern,
  `Strg+F` = Suchen, `Strg+/` = Kommentar, `Strg+Leertaste` = Vorschläge
- **Autosave**: 2 Sekunden nach der letzten Eingabe und beim Verlassen der Seite werden alle geänderten Dateien
  gespeichert (Statusleiste unten: „✓ gespeichert“). Schriftgröße, Umbruch, Minimap, geöffnete Tabs werden gemerkt.

Änderungen am Code brauchen **kein** neues Image – die Dateien aus `src/` und `web/` werden nur eingehängt.
Gespeicherte Module liegen als normale Dateien in `src/<modul>/` (also auch per `git` versionierbar).

**Sicherheit der Weboberfläche:** Standardmäßig gibt es **kein Passwort**: Jeder, der den Port im selben
Netzwerk erreicht, kann auf dem Pi Module bauen und in der VM ausführen lassen. Das ist für ein vertrautes
Heimnetz gedacht. Die Verbindung ist unverschlüsselt (HTTP); gib den Port **nicht** ins Internet frei
(Router-Portfreigabe!). Von unterwegs: VPN (z. B. WireGuard oder Tailscale).

Ohne Passwort bleibt eingebaut, was du nicht merkst: Der Server lehnt Anfragen von **fremden Webseiten** ab
(Pflicht-Header, Origin- und Host-Prüfung, gegen Cross-Site-Anfragen und DNS-Rebinding). Eine Seite, die du
im Handy-Browser öffnest, kann den Pi also nicht heimlich ansteuern. Der Zugriff funktioniert per IP-Adresse,
`localhost`, `<name>.local` oder Rechnername ohne Punkt; einen anderen Namen erlaubst du mit
`KLAB_ALLOWED_HOSTS=name.example.com` (Umgebungsvariable des Containers).

Strenger, wenn du willst:

```bash
make web AUTH=1           # zusätzlich Zugangs-Token (Link mit #token=… erscheint im Terminal, steht in .klab-token)
make web BIND=127.0.0.1   # nur auf dem Pi selbst erreichbar (z. B. per SSH-Tunnel)
make web PORT=9000        # anderer Port
```

## Start ohne Oberfläche

```bash
make run                     # Modul src/hello/
make run MODULE=meinmodul    # Modul src/meinmodul/
make run TIMEOUT=300         # längeres VM-Timeout (Sekunden)
```

`make build` baut nur das Image. Der Exit-Code ist ≠ 0, wenn Build, `insmod` oder die VM fehlschlägt.

## Eigenes Modul hinzufügen

Ein Modul ist ein **Ordner** `src/<name>/` mit `.c`- und `.h`-Dateien (flach, keine Unterordner). Alle `.c`-Dateien
werden zu **einem** Modul `<name>.ko` zusammengebaut; `.h`-Dateien bindest du mit `#include "datei.h"` ein.

- **Im Browser:** Modul-Auswahl → „＋ Neues Modul …“, Namen eingeben (Buchstaben, Ziffern, `_`). Es entsteht
  `src/<name>/main.c` mit einer Vorlage. Weitere Dateien mit **＋** in der Tab-Leiste (`util.c`, `util.h` …).
- **Als Dateien:** `mkdir src/meinmodul`, Dateien hineinlegen, dann `make run MODULE=meinmodul`.

Regeln: Dateinamen nur aus Buchstaben, Ziffern, `_`, `-`, `.` mit Endung `.c` oder `.h`. Keine Datei darf so
heißen wie das Modul (`meinmodul.c` im Ordner `meinmodul` geht nicht – nimm `main.c`); „main“ ist als
Modulname reserviert. Die Meldungen schreibst du mit `pr_info(...)`; sie erscheinen in der Ausgabe.

Altes Format (`src/name.c`)? Die Weboberfläche verschiebt solche Dateien beim Start automatisch nach
`src/name/main.c`.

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
und testet die Weboberfläche per API (`tests/web_smoke.sh`), darunter ein Modul aus mehreren Dateien.

## Dateien

| Datei | Zweck |
|---|---|
| `Dockerfile` | Werkzeugkasten: Compiler, Kernel + Header, QEMU, Python |
| `run.sh` | im Container: Modul bauen → initramfs → VM starten → Ergebnis prüfen |
| `web/server.py`, `web/index.html` | Weboberfläche (Server nur Python-Standardbibliothek) |
| `web/vendor/editor.js` | fertig gebündelter Editor (CodeMirror), Lizenzen in `web/vendor/THIRD-PARTY.txt` |
| `web/editor/` | Quelltext des Editor-Bündels (nur nötig, wenn du den Editor ändern willst) |
| `src/hello/main.c` | Hello-World-Modul |
| `Makefile` | `make build`, `make run`, `make web` |
| `tests/web_smoke.sh` | API-Rauchtest für CI |
