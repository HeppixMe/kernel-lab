# kernel-lab: Kernelmodule sicher in einer QEMU-VM ausprobieren.
#
#   make build              Docker-Image bauen (einmalig, danach gecacht)
#   make web                Weboberfläche starten (Handy-Browser: Editor + Knopf)
#   make run                Ohne Oberfläche: Modul bauen, in der VM laden, Ausgabe zeigen
#   make run MODULE=foo     Modul src/foo/ statt src/hello/ verwenden
#   make run TIMEOUT=300    VM-Timeout in Sekunden (Standard 120)
#   make web PORT=9000      anderer Port für die Weboberfläche (Standard 8080)
#   make web AUTH=1         zusätzlich mit Zugangs-Token (steht dann in .klab-token)
#   make web BIND=127.0.0.1 nur vom Pi selbst erreichbar (statt im ganzen Netzwerk)

IMAGE   ?= kernel-lab
MODULE  ?= hello
TIMEOUT ?= 120
PORT    ?= 8080
AUTH    ?=
BIND    ?=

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
# Standard: ohne Passwort (Schutz vor fremden Webseiten ist im Server eingebaut).
# Mit AUTH=1 braucht man zusätzlich das Token aus .klab-token (beim ersten Mal zufällig erzeugt).
web: build
ifneq ($(AUTH),)
	@[ -s .klab-token ] || (umask 077; LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32 > .klab-token)
endif
	@ip=$$(hostname -I 2>/dev/null | cut -d' ' -f1); \
	echo ""; \
	echo "kernel-lab Web: im Browser öffnen (Handy im gleichen WLAN):"; \
	echo "  http://$${ip:-<IP-des-Pi>}:$(PORT)/$(if $(AUTH),#token=$$(cat .klab-token))"; \
	$(if $(AUTH),:,echo "  (ohne Passwort: jeder im selben Netzwerk kann Module ausführen - Absichern: make web AUTH=1)"); \
	echo "(Strg+C beendet den Server)"; echo ""
	docker run $(HARDEN) -p $(if $(BIND),$(BIND):)$(PORT):8080 \
		$(if $(AUTH),-e KLAB_TOKEN="$$(cat .klab-token)") \
		-v "$(CURDIR):/lab:ro" \
		-v "$(CURDIR)/src:/lab/src:rw" \
		$(IMAGE) python3 /lab/web/server.py
