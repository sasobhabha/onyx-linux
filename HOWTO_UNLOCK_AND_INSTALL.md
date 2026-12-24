# Amazon Fire HD 8 / HD 8 Plus (2020, `onyx`) — Bootloader Unlock & Omarchy A (Linux 7.4) Install Guide

Complete step-by-step guide to unlocking the **Amazon Fire HD 8 / HD 8 Plus (10th Gen, 2020, codename `onyx`, MediaTek MT8168)** using **R0rt1z2's bootloader unlock** and installing **stock Omarchy A `0.6.3-2`** on **mainline Linux `7.4.0-onyx-omarchy`** with **Mali-G52 Panfrost hardware GPU acceleration** and **`systemd` PID 1**.

> **CRITICAL SAFETY WARNING**
> **NEVER** manually flash, erase, or modify `preloader`, `lk`, `lk2`, `tee1`, or `tee2` (`tz`) partitions on `onyx`. Unlike older MediaTek Fire tablets, `onyx` has **no public BROM USBDL unbrick path** — corrupting critical bootloader partitions causes a permanent hard brick. Only flash `boot`, `recovery`, and `userdata`.

---

## 1. Prerequisites

- **Hardware**:
  - Amazon Fire HD 8 (2020, 2 GiB RAM) or Fire HD 8 Plus (2020, 3 GiB RAM, board rev `dvt` — model `K72LL3` / `K72LL4`).
  - Known-good USB-C data cable.
  - Linux, macOS, or Windows PC with `adb` and `fastboot` installed (`android-tools`).
- **Downloads**:
  1. **R0rt1z2's Temp Root & Bootloader Unlock package** from the official XDA threads:
     - `[Temp ROOT] Fire HD 8 / HD 8 Plus - 10th Gen (onyx)` (uses `CVE-2023-6241` — [`R0rt1z2/CVE-2023-6241-JM`](https://github.com/R0rt1z2/CVE-2023-6241-JM))
     - `[UNLOCK][ROOT][TWRP][UNBRICK] Amazon Fire HD 8 / HD 8 Plus (10th Gen, 2020) [onyx]` (uses `kaeru` / `amonet` — [`R0rt1z2/kaeru`](https://github.com/R0rt1z2/kaeru))
  2. **Omarchy A `0.6.3-2` + Mainline Linux 7.4 ROM**:
     - `omarchy-a-0.6.3-2-onyx-linux-7.4.zip` (hybrid TWRP-flashable + manual/fastboot `.zip`), or build from [`sasobhabha/onyx-linux`](https://github.com/sasobhabha/onyx-linux/tree/omarchy/mainline-7.4).

---

## 2. Enable ADB Debugging on Fire OS

1. On Fire OS, open **Settings → Device Options → About Fire Tablet**.
2. Tap **Serial Number** 7 times until **Developer Options** appears.
3. Go to **Settings → Device Options → Developer Options** and enable **USB Debugging**.
4. Connect the tablet to your computer via USB-C and authorize the RSA prompt on the tablet screen.
5. Verify ADB connectivity:
   ```sh
   adb devices
   adb shell getprop ro.product.device   # must print: onyx
   ```
6. *(Recommended)* Disable automatic Fire OS OTA updates before unlocking so Amazon does not patch `CVE-2023-6241` mid-process.

---

## 3. Unlock the Bootloader (R0rt1z2 `CVE-2023-6241` + `kaeru` / `amonet`)

R0rt1z2's unlock for `onyx` is **100% software-based** (no opening the tablet or testpoint shorting required). It chains a kernel temporary-root exploit (`CVE-2023-6241`) to install the `kaeru` / `amonet` bootloader payload and **TWRP** custom recovery.

### Step 3.1 — Acquire Temporary Root (`CVE-2023-6241`)

Follow the exact commands in R0rt1z2's `[Temp ROOT]` XDA thread for your Fire OS 7.x build:

1. Extract the temp-root archive and push the exploit binary to `/data/local/tmp/`:
   ```sh
   adb push mtk-su /data/local/tmp/   # or the CVE-2023-6241 binary from R0rt1z2's release
   adb shell chmod +x /data/local/tmp/<exploit-bin>
   ```
2. Run the exploit from an `adb shell` to verify a root prompt (`uid=0(root)`):
   ```sh
   adb shell
   /data/local/tmp/<exploit-bin>
   id   # confirm uid=0(root)
   ```

### Step 3.2 — Run R0rt1z2's Unlock Script

1. Extract R0rt1z2's `onyx` unlock archive (`amonet` / `kaeru` + TWRP) on your host computer.
2. With the tablet booted into Fire OS and connected via ADB:
   - **Linux / macOS**:
     ```sh
     chmod +x unlock.sh
     ./unlock.sh
     ```
   - **Windows**:
     ```bat
     unlock.bat
     ```
3. The script uses temporary root to:
   - Back up critical metadata,
   - Inject the `kaeru` / `amonet` LK payload (which bypasses Amazon's AVB/boot signature checks and unlocks fastboot),
   - Flash **TWRP** to `recovery` (`/dev/mmcblk0p15`).
4. When finished, the tablet reboots into **Hacked Fastboot** or **TWRP**.

### Step 3.3 — Post-Unlock Button Combos

After R0rt1z2's unlock is installed, the hardware keys are remapped on power-on / USB plug:

| Combo (hold while powering on / plugging USB) | Mode |
|---|---|
| **Volume Down** | **Hacked Fastboot** (`fastboot devices` works; unsigned `boot`/`recovery` flashing allowed) |
| **Volume Up** | **TWRP Recovery** |
| *(No buttons)* | Normal boot (`boot` partition `/dev/mmcblk0p14`) |

> **Tip (Hard Power Reset if Frozen):** If the screen ever freezes during kernel/bootloader work, hold **Power for 15–20 seconds** until it powers off, or (only as a last resort) pop the plastic back cover with a thin spudger and lift the 3-wire (red/white/black) battery connector straight up off the board, wait 5 seconds, and press it back down.

---

## 4. Back Up Your Stock `boot` Partition

Before flashing Omarchy A, back up your existing `boot` partition from TWRP (or `adb shell`):

```sh
adb shell dd if=/dev/block/by-name/boot of=/sdcard/boot-stock-backup.img bs=1M
adb pull /sdcard/boot-stock-backup.img .
```

---

## 5. Install Omarchy A `0.6.3-2` + Mainline Linux `7.4.0-onyx-omarchy`

### How the Linux 7.4 Boot Chain Works on `onyx`

Stock MediaTek LK on `onyx` rejects small/non-Lineage Linux `Image` files. Our ROM uses `frost-1256`'s U-Boot chainloader (`boot.img` = `u-boot-onyx-3g.img`, wrapped via `tramp.S` + `wrap-lineage.py`):

```
MediaTek LK (unlocked via R0rt1z2)
  └─> /dev/mmcblk0p14 (boot): Chainloaded U-Boot (3 GiB dvt)
        └─> /dev/mmcblk0p19 (userdata): /boot/extlinux/extlinux.conf
              └─> /boot/Image-7.4 + /boot/dtbs/mediatek/mt8168-amazon-onyx-3g.dtb
                    └─> /usr/lib/systemd/systemd (PID 1)
                          └─> greetd -> labwc (Panfrost Mali-G52 + mediatek-drm) -> Stock Omarchy A 0.6.3-2
```

### Option A — Flash the `.zip` ROM in TWRP (Recommended)

1. Boot into **TWRP** (hold **Volume Up** while powering on).
2. Copy `omarchy-a-0.6.3-2-onyx-linux-7.4.zip` to a microSD card or push it over ADB:
   ```sh
   adb push omarchy-a-0.6.3-2-onyx-linux-7.4.zip /tmp/
   ```
3. In TWRP: tap **Install** → select `omarchy-a-0.6.3-2-onyx-linux-7.4.zip` → **Swipe to Confirm Flash** (or run `adb sideload omarchy-a-0.6.3-2-onyx-linux-7.4.zip`).
   - `META-INF/com/google/android/update-binary` automatically flashes `boot.img` (U-Boot) to `/dev/block/by-name/boot`, formats `userdata` (`/dev/mmcblk0p19`) as `ext4`, extracts the sanitized Omarchy A `0.6.3-2` + Linux 7.4 rootfs, and applies the latest `systemd` + Panfrost + UCM2 + camera/accel overlay.
4. Tap **Reboot System**.

### Option B — Manual Fastboot + Rootfs Install

If you prefer flashing from a host PC:

1. Unzip `omarchy-a-0.6.3-2-onyx-linux-7.4.zip` on your computer.
2. Boot the tablet into **Hacked Fastboot** (hold **Volume Down** while plugging USB-C) and flash U-Boot:
   ```sh
   fastboot flash boot boot.img
   ```
3. Boot into **TWRP** (hold **Volume Up**), format `userdata` as `ext4`, mount it, and extract both tarballs:
   ```sh
   adb shell "umount /data 2>/dev/null || true; mke2fs -t ext4 -F -L omarchy /dev/block/by-name/userdata"
   adb shell "mkdir -p /mnt/omarchy && mount -t ext4 /dev/block/by-name/userdata /mnt/omarchy"
   adb push rootfs.tar.gz /tmp/
   adb push overlay.tar.gz /tmp/
   adb shell "tar -xzpf /tmp/rootfs.tar.gz -C /mnt/omarchy && tar -xzpf /tmp/overlay.tar.gz -C /mnt/omarchy"
   adb shell "mkdir -p /mnt/omarchy/proc /mnt/omarchy/sys /mnt/omarchy/dev /mnt/omarchy/run /mnt/omarchy/tmp && chmod 1777 /mnt/omarchy/tmp"
   adb shell "sync && umount /mnt/omarchy && reboot"
   ```

---

## 6. First Boot & Post-Install Notes

- **Boot time**: ~20–25 seconds from power-on to stock Omarchy A `0.6.3-2` (`greetd` + `labwc` + Quickshell lockscreen).
- **Wi-Fi**: Connect via the stock Omarchy A Network panel (powered by NetworkManager; `onyx-mt6631-wifi.service` initializes the MT6631 connectivity MCU in the background).
- **Clock / NTP**: `systemd-timesyncd` syncs the system clock and hardware RTC automatically once Wi-Fi connects.
- **USB SSH**: Plugging into a Mac/Linux host brings up a USB CDC-NCM gadget (`172.16.42.1/24` + IPv6 link-local `fe80::...` on `usb0`).
- **Hardware Status (Verified on 3 GiB `dvt` KD/HSD unit)**:
  - Display (`800×1280` `mediatek-drm`), Panfrost Mali-G52 GPU (`extra/mesa` pinned via `IgnorePkg = mesa`), Goodix touch, BMA255 auto-rotation (`iio-sensor-proxy`), MT6370 backlight, MT6357 battery & USB-C PD charging, PipeWire + ALSA UCM2 speakers/headphones/mic, MT6631 Wi-Fi, BlueZ 5.88 Bluetooth (`hci_vhci`), dual GC2375H cameras (`libcamera` + `pipewire-libcamera`), native S3 deep sleep, and stock `systemd` + `greetd` + `omarchy-powerd` + stock Quickshell lockscreen.
- **Returning to Fire OS / TWRP**: Hold **Volume Up** at power-on to enter TWRP, or hold **Volume Down** to enter Hacked Fastboot and run `fastboot flash boot boot-stock-backup.img`.

---

## 7. Credits

- **R0rt1z2** — `onyx` bootloader unlock (`CVE-2023-6241`, `kaeru`, `amonet`, TWRP)
- **frost-1256** — [`frost-1256/onyx-linux`](https://github.com/frost-1256/onyx-linux/tree/mainline-7.4) mainline Linux 7.4 patchset, U-Boot chainloader, and UCM2
- **hanaretamae** — [`hanaretamae/android_kernel_amazon_mt8168`](https://github.com/hanaretamae/android_kernel_amazon_mt8168) KD/HSD panel init and device trees
- **OrchardLinux** — [`OrchardLinux/orchard`](https://github.com/OrchardLinux/orchard) & [`OrchardLinux/omarchy-a`](https://github.com/OrchardLinux/omarchy-a)
- **sasobhabha** — [`sasobhabha/onyx-linux`](https://github.com/sasobhabha/onyx-linux/tree/omarchy) 3 GiB `dvt` KD/HSD Linux 7.4 integration, `systemd` units, and Omarchy A ROM
