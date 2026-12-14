# Werkzeugkasten für kernel-lab: Compiler, Kernel-Header, Kernel-Image, QEMU.
# Enthält absichtlich KEINEN Code aus diesem Repo – der wird zur Laufzeit
# read-only eingehängt (siehe Makefile), daher braucht eine Codeänderung
# kein neues Image.
FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

# linux-image-*/linux-headers-* sind Debians Kernel (Meta-Pakete, passend zur
# Architektur). Dieser Kernel wird in der VM gebootet und dient zugleich als
# Build-Ziel für das Modul. Der Kernel des Pi/Hosts spielt keine Rolle.
# INITRD=No: kein überflüssiges initramfs beim Installieren erzeugen.
RUN INITRD=No apt-get update \
 && INITRD=No apt-get install -y --no-install-recommends \
        build-essential \
        busybox-static \
        cpio \
        gzip \
        kmod \
        python3 \
        qemu-system-arm \
        "linux-image-$(dpkg --print-architecture)" \
        "linux-headers-$(dpkg --print-architecture)" \
 && apt-get clean \
 && find /var/lib/apt/lists -type f -delete

# Schutz: run.sh läuft nur im Container.
ENV KLAB_IN_CONTAINER=1

# Kein root im Container (das Makefile setzt zusätzlich die eigene UID).
USER 1000:1000
WORKDIR /tmp
CMD ["bash", "/lab/run.sh"]
