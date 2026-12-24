#!/usr/bin/env python3
"""Build a TWRP / LineageOS Recovery flashable Omarchy A ROM zip for amazon-onyx.

Usage:
  python3 omarchy-ram/build-omarchy-zip.py [BOOT_IMG] [ROOTFS_TAR_GZ] [OUT_ZIP]

Defaults:
  BOOT_IMG      = omarchy-ram/boot-omarchy-disk.img
  ROOTFS_TAR_GZ = omarchy-ram/omarchy-live-sanitized.tar.gz
  OUT_ZIP       = omarchy-ram/omarchy-a-amazon-onyx.zip
"""
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
BOOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "boot-omarchy-disk.img")
ROOTFS = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "omarchy-live-sanitized.tar.gz")
OUT_ZIP = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "omarchy-a-amazon-onyx.zip")

UPDATE_BINARY = r"""#!/sbin/sh
# TWRP / LineageOS Recovery flashable installer for Omarchy A (aarch64 + OpenRC)
# Target: Amazon Fire HD 8 / HD 8 Plus (2020, amazon-onyx, MT8168 + MT6631)
TMPDIR=/tmp
export TMPDIR
mkdir -p "$TMPDIR"

OUTFD=$2
ZIPFILE=$3
ui_print() {
	echo "ui_print $1"
	if [ -n "$OUTFD" ] && [ "$OUTFD" -gt 0 ] 2>/dev/null; then
		echo "ui_print $1" >&"$OUTFD"
		echo "ui_print" >&"$OUTFD"
	fi
}

ROOTDEV=/dev/block/platform/bootdevice/by-name/userdata
[ -e "$ROOTDEV" ] || ROOTDEV=/dev/mmcblk0p19
BOOTDEV=/dev/block/platform/bootdevice/by-name/boot
[ -e "$BOOTDEV" ] || BOOTDEV=/dev/mmcblk0p14

ui_print "=========================================="
ui_print " Omarchy A (aarch64 + OpenRC) Installer"
ui_print " Target: Amazon Fire HD 8 (2020, onyx)"
ui_print "=========================================="
ui_print "- Kernel: 4.14.87 (kernel-fix11) + OpenRC"
ui_print "- Desktop: Xorg fbdev + labwc + Omarchy A"
ui_print "- Wi-Fi, Audio, Auto-rotate, Battery gauge"

umount /sdcard 2>/dev/null || true
umount /data 2>/dev/null || true
umount /mnt/omarchy 2>/dev/null || true

rm -rf /tmp/omz
mkdir -p /tmp/omz

ui_print "Extracting boot.img..."
unzip -p "$ZIPFILE" boot.img > /tmp/omz/boot.img 2>/dev/null
[ -s /tmp/omz/boot.img ] || { ui_print "! boot.img missing from zip"; exit 1; }

ui_print "Formatting userdata ($ROOTDEV) as ext4..."
if command -v mke2fs >/dev/null 2>&1; then
	mke2fs -F -t ext4 -O ^metadata_csum,^huge_file -L omarchy_root "$ROOTDEV" >/dev/null 2>&1
elif command -v mkfs.ext4 >/dev/null 2>&1; then
	mkfs.ext4 -F -O ^metadata_csum,^huge_file -L omarchy_root "$ROOTDEV" >/dev/null 2>&1
else
	ui_print "! neither mke2fs nor mkfs.ext4 found"
	exit 1
fi || { ui_print "! formatting userdata failed"; exit 1; }

mkdir -p /mnt/omarchy
mount -t ext4 "$ROOTDEV" /mnt/omarchy || { ui_print "! mount userdata failed"; exit 1; }

ui_print "Streaming rootfs.tar.gz to eMMC (2-4 min)..."
unzip -p "$ZIPFILE" rootfs.tar.gz 2>/dev/null | tar xzf - -C /mnt/omarchy 2>/tmp/omz/tar.err
if [ $? -ne 0 ]; then
	ui_print "! rootfs extraction failed:"
	tail -n 5 /tmp/omz/tar.err | while IFS= read -r line; do ui_print "  $line"; done
	umount /mnt/omarchy 2>/dev/null || true
	exit 1
fi

ui_print "Creating runtime mount points and fstab..."
mkdir -p /mnt/omarchy/proc /mnt/omarchy/sys /mnt/omarchy/dev /mnt/omarchy/run \
	/mnt/omarchy/tmp /mnt/omarchy/var/tmp /mnt/omarchy/var/log
chmod 555 /mnt/omarchy/proc /mnt/omarchy/sys
chmod 755 /mnt/omarchy/dev /mnt/omarchy/run /mnt/omarchy/var/log
chmod 1777 /mnt/omarchy/tmp /mnt/omarchy/var/tmp
printf '/dev/mmcblk0p19 / ext4 defaults,noatime 0 1\n' > /mnt/omarchy/etc/fstab

sync
umount /mnt/omarchy

ui_print "Flashing boot.img to $BOOTDEV..."
dd if=/tmp/omz/boot.img of="$BOOTDEV" bs=4096 2>/dev/null || { ui_print "! dd boot.img failed"; exit 1; }
sync

ui_print "=========================================="
ui_print " Install complete! Reboot to System."
ui_print " USB-NCM: 172.16.42.1 | User: tablet"
ui_print "=========================================="
exit 0
"""


def zip_info(name, mode):
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = mode << 16
    return info


def main():
    for label, path in (("boot.img", BOOT), ("rootfs.tar.gz", ROOTFS)):
        if not os.path.isfile(path):
            sys.exit(f"Missing {label}: {path}")

    print(f"Building {OUT_ZIP}...")
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        zf.writestr(zip_info("META-INF/com/google/android/update-binary", 0o100755), UPDATE_BINARY)
        zf.writestr(zip_info("META-INF/com/google/android/updater-script", 0o100644), b"# shell-script zip\n")
        zf.write(BOOT, "boot.img")
        zf.write(ROOTFS, "rootfs.tar.gz")

    size = os.path.getsize(OUT_ZIP)
    h = hashlib.sha256()
    with open(OUT_ZIP, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)

    print(f"Wrote {OUT_ZIP} ({size / (1024 * 1024):.1f} MiB)")
    with zipfile.ZipFile(OUT_ZIP) as zf:
        for i in zf.infolist():
            print(f"  {i.filename:<45} {i.file_size:>12} bytes")
    print(f"SHA-256: {h.hexdigest()}")


if __name__ == "__main__":
    main()
