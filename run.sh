#!/bin/bash
# Läuft IM Container (siehe Makefile): baut das Modul src/$MODULE/ (alle .c-Dateien
# darin, .h-Dateien dürfen eingebunden werden) gegen den Kernel im Image, packt
# Modul + busybox in ein initramfs und startet damit eine QEMU-VM. Das Modul wird
# NUR innerhalb der VM geladen, nie im Host-Kernel.
#
# Umgebungsvariablen:  MODULE (Standard hello), TIMEOUT in s (Standard 120)
set -u

if [ "${KLAB_IN_CONTAINER:-}" != 1 ]; then
    echo "Bitte nicht direkt starten, sondern per 'make run' (läuft im Container)." >&2
    exit 2
fi

MODULE=${MODULE:-hello}
TIMEOUT=${TIMEOUT:-120}
SRC=/lab/src/$MODULE

die() { echo "FEHLER: $*" >&2; exit 1; }

[[ $MODULE =~ ^[A-Za-z0-9_]+$ ]] || die "MODULE darf nur Buchstaben, Ziffern und _ enthalten."
[[ $TIMEOUT =~ ^[0-9]+$ ]]        || die "TIMEOUT muss eine Zahl (Sekunden) sein."
if [ ! -d "$SRC" ]; then
    [ -f "/lab/src/$MODULE.c" ] && die "Altes Format: verschiebe src/$MODULE.c nach src/$MODULE/main.c (mkdir src/$MODULE && mv src/$MODULE.c src/$MODULE/main.c)."
    die "Modul-Ordner $SRC nicht gefunden."
fi
# Dateien des Moduls: nur unverdächtige Namen (.c/.h), keine Unterordner
CFILES=(); HFILES=()
for f in "$SRC"/*; do
    b=${f##*/}
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    [[ $b =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*\.c$ ]] && CFILES+=("$b")
    [[ $b =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*\.h$ ]] && HFILES+=("$b")
done
[ ${#CFILES[@]} -gt 0 ] || die "In $SRC liegt keine .c-Datei."
[ ! -e "$SRC/$MODULE.c" ] || die "Die Datei $MODULE.c darf nicht so heißen wie das Modul - benenne sie um (z. B. main.c)."

WORK=$(mktemp -d /tmp/klab.XXXXXX) || die "Kein Arbeitsverzeichnis."
trap 'rm -rf -- "$WORK"' EXIT   # /tmp ist ein RAM-Dateisystem: immer aufräumen
trap 'exit 130' TERM INT        # Abbruch (Stopp-Knopf, Strg+C) -> EXIT-Trap läuft

# --- Kernel im Image finden: neueste Version mit Image UND Build-Verzeichnis
KVER=
for d in $(ls /lib/modules | sort -V); do
    [ -f "/boot/vmlinuz-$d" ] && [ -d "/lib/modules/$d/build" ] && KVER=$d
done
[ -n "$KVER" ] || die "Kein Kernel samt Headern im Image gefunden."
echo "== Kernel für Modul und VM: $KVER"

# --- 1. Modul bauen (in einer Kopie, /lab ist read-only)
echo "== Baue Modul $MODULE (${#CFILES[@]} .c, ${#HFILES[@]} .h)"
mkdir "$WORK/build"
for b in "${CFILES[@]}" "${HFILES[@]}"; do cp "$SRC/$b" "$WORK/build/$b"; done
{
    echo "obj-m := $MODULE.o"
    printf '%s-y :=' "$MODULE"
    for b in "${CFILES[@]}"; do printf ' %s.o' "${b%.c}"; done
    echo
} > "$WORK/build/Kbuild"
timeout 180 make -C "/lib/modules/$KVER/build" M="$WORK/build" modules || die "Modul-Build fehlgeschlagen."
[ -f "$WORK/build/$MODULE.ko" ] || die "$MODULE.ko wurde nicht erzeugt."

# --- 2. initramfs: busybox + Modul + init-Skript
STAGE=$WORK/stage
mkdir -p "$STAGE"/bin "$STAGE"/proc "$STAGE"/sys "$STAGE"/dev
cp /bin/busybox "$STAGE/bin/busybox"
cp "$WORK/build/$MODULE.ko" "$STAGE/mod.ko"
cat > "$STAGE/init" <<INIT
#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
exec 0</dev/console 1>/dev/console 2>&1
echo "KLAB: VM gestartet, Kernel \$(uname -r)"
echo "KLAB: insmod $MODULE"
insmod /mod.ko
rc=\$?
echo "KLAB: insmod beendet mit Code \$rc"
if [ \$rc -eq 0 ]; then
    echo "KLAB: rmmod $MODULE"
    rmmod $MODULE
    echo "KLAB: rmmod beendet mit Code \$?"
fi
echo "KLAB-ENDE insmod=\$rc"
poweroff -f
# Falls poweroff nicht klappt: Notfall-Abschaltung; sonst greift das Timeout.
echo o > /proc/sysrq-trigger
sleep 3600
INIT
chmod +x "$STAGE/init"
(cd "$STAGE" && find . | cpio -o -H newc -R 0:0 --quiet | gzip -1 > "$WORK/initramfs.gz")

# --- 3. VM starten (Timeout; kein Neustart bei Panic -> QEMU beendet sich)
case "$(uname -m)" in
    aarch64) QEMU=(qemu-system-aarch64 -M virt -cpu max); CON=ttyAMA0 ;;
    x86_64)  QEMU=(qemu-system-x86_64  -M q35  -cpu max); CON=ttyS0   ;;
    *) die "Nicht unterstützte Architektur: $(uname -m)" ;;
esac
echo "== Starte VM (Timeout ${TIMEOUT}s) ======================================"
timeout --foreground -k 5 "$TIMEOUT" "${QEMU[@]}" \
    -m 512 -smp 2 -nographic -monitor none -nic none -no-reboot \
    -kernel "/boot/vmlinuz-$KVER" -initrd "$WORK/initramfs.gz" \
    -append "console=$CON rdinit=/init loglevel=7 panic=1 oops=panic" \
    2>&1 | tee "$WORK/vm.log"
qemu_rc=${PIPESTATUS[0]}
echo
echo "== VM beendet (QEMU-Exitcode $qemu_rc) ================================="

# --- 4. Ergebnis auswerten
if [ "$qemu_rc" -eq 124 ] || [ "$qemu_rc" -eq 137 ]; then
    die "Timeout nach ${TIMEOUT}s - VM wurde abgebrochen."
fi
if ! grep -q '^KLAB-ENDE insmod=0' "$WORK/vm.log"; then
    if grep -q '^KLAB-ENDE' "$WORK/vm.log"; then
        die "insmod ist fehlgeschlagen (siehe Ausgabe oben)."
    fi
    die "VM endete ohne reguläres Ende (Kernel-Panic/Oops/Absturz?)."
fi
echo "== OK: Modul geladen und entladen."
