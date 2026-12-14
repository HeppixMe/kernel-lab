# kernel-lab: Kernelmodule sicher in einer QEMU-VM ausprobieren.
#
#   make build              Docker-Image bauen (einmalig, danach gecacht)
#   make web                Weboberfläche starten (Handy-Browser: Editor + Knopf)
#   make run                Ohne Oberfläche: Modul bauen, in der VM laden, Ausgabe zeigen
#   make run MODULE=foo     src/foo.c statt src/hello.c verwenden
#   make run TIMEOUT=300    VM-Timeout in Sekunden (Standard 120)
#   make web PORT=9000      anderer Port für die Weboberfläche (Standard 8080)

IMAGE   ?= kernel-lab
MODULE  ?= hello
TIMEOUT ?= 120
PORT    ?= 8080

# Gemeinsame Härtung: kein root, keine Capabilities, Root-Dateisystem read-only,
# Repo nur lesend, Ressourcen-Limits. (--privileged wird nie benutzt.)
HARDEN = --rm --init \
	--cap-drop ALL \
	--security-opt no-new-privileges \
	--read-only \
	--tmpfs /tmp:rw,exec,nosuid,nodev,size=768m \
	--pids-limit 512 \
	--memory 1536m \
	--user "$$(id -u):$$(id -g)" \
	-e HOME=/tmp \
	-e TIMEOUT="$(TIMEOUT)"

.PHONY: build run web

# Dockerfile über stdin: kein Build-Kontext nötig, Repo-Code landet nicht im Image.
build:
	docker build -t $(IMAGE) - < Dockerfile

# Ohne Oberfläche, zusätzlich ohne Netzwerk.
run: build
	docker run $(HARDEN) --network none \
		-e MODULE="$(MODULE)" \
		-v "$(CURDIR):/lab:ro" \
		$(IMAGE)

# Weboberfläche. src/ ist beschreibbar (dort speichert der Editor), der Rest read-only.
# Das Token liegt in .klab-token (beim ersten Mal zufällig erzeugt).
web: build
	@[ -s .klab-token ] || (umask 077; LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32 > .klab-token)
	@ip=$$(hostname -I 2>/dev/null | cut -d' ' -f1); \
	echo ""; \
	echo "kernel-lab Web: im Handy-Browser (gleiches WLAN) öffnen:"; \
	echo "  http://$${ip:-<IP-des-Pi>}:$(PORT)/#token=$$(cat .klab-token)"; \
	echo "(Strg+C beendet den Server)"; echo ""
	docker run $(HARDEN) -p $(PORT):8080 \
		-e KLAB_TOKEN="$$(cat .klab-token)" \
		-v "$(CURDIR):/lab:ro" \
		-v "$(CURDIR)/src:/lab/src:rw" \
		$(IMAGE) python3 /lab/web/server.py
