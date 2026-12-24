Omarchy A 0.6.3-2 + Mainline Linux 7.4.0-onyx-omarchy ROM
Target: Amazon Fire HD 8 Plus (2020, 10th Gen, amazon-onyx, MT8168, 3 GiB RAM, dvt, KD/HSD panel)

Contents:
  - boot.img         : Chainloaded U-Boot (3 GiB dvt) for /dev/mmcblk0p14 (boot)
  - rootfs.tar.gz    : Sanitized Arch Linux ARM + stock Omarchy A 0.6.3-2 rootfs
                       with Linux 7.4.0-onyx-omarchy, stock systemd PID 1,
                       greetd, omarchy-powerd, systemd-timesyncd, Panfrost Mali-G52 GPU,
                       ALSA UCM2 + PipeWire audio, BlueZ 5.88 BT, MT6631 Wi-Fi,
                       and dual GC2375H cameras (all personal Wi-Fi/SSH/Tailscale keys stripped)
  - overlay.tar.gz   : Latest systemd units, modules-load, extlinux.conf, PAM lock,
                       udev camera/accel rules, and stock Omarchy-A config overlay
  - META-INF/...     : TWRP-flashable update-binary installer

Option 1 — Flash in TWRP Recovery:
  1. Copy this .zip to an SD card or adb sideload it in TWRP.
  2. Install the .zip (formats userdata and flashes U-Boot to boot).
  3. Reboot -> U-Boot boots /boot/extlinux/extlinux.conf -> Omarchy A 0.6.3-2.

Option 2 — Manual / Fastboot + Linux Install:
  1. fastboot flash boot boot.img
  2. Format userdata (/dev/mmcblk0p19) as ext4 and extract rootfs.tar.gz to it.
  3. Reboot.

Notes:
  - First boot generates fresh SSH host keys automatically.
  - Connect to Wi-Fi via the stock Omarchy A Network panel (NetworkManager).
  - Mesa Panfrost is pinned in /etc/pacman.conf (IgnorePkg = mesa).
  - Credits: frost-1256/onyx-linux (mainline-7.4), hanaretamae/android_kernel_amazon_mt8168,
             OrchardLinux/omarchy-a, and sasobhabha/onyx-linux.
