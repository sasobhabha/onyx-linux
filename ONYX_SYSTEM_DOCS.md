# Amazon Fire HD 8 (2020, `onyx`) — Omarchy System Documentation

**Last Updated:** 2026-12-22  
**Device:** Amazon Fire HD 8 (2020, `onyx`, MediaTek MT8168 / MT6357 PMIC / MT6370 Charger)  
**OS:** Omarchy Linux (`aarch64`, OpenRC init, kernel `4.14.87`, `Xorg fbdev` + `labwc` + `waybar` + `onyx-home-dock`)

---

## Table of Contents

1. [Summary of Changes](#1-summary-of-changes)
2. [Live Battery Calibration (`onyx-battery-gauge`)](#2-live-battery-calibration-onyx-battery-gauge)
3. [Customizable Taskbar & Chrome Web Default](#3-customizable-taskbar--chrome-web-default)
4. [Omarchy Settings App (`omarchy-settings`)](#4-omarchy-settings-app-omarchy-settings)
5. [Account & Sudo Configuration](#5-account--sudo-configuration)
6. [File Inventory](#6-file-inventory)
7. [Quick Commands & Troubleshooting](#7-quick-commands--troubleshooting)

---

## 1. Summary of Changes

| Area | What Changed |
|---|---|
| **Live Battery Calibration** | Rewrote `/usr/local/bin/onyx-battery-gauge` to load the exact factory 5-temperature, 100-point OCV and internal-resistance tables from the kernel Device Tree (`/sys/firmware/devicetree/base/battery/`), added median ADC filtering, IR-drop compensation, accurate charge-termination detection, monotonic anti-bounce tracking, persistent state, live JSON telemetry (`/run/onyx-battery-gauge.json`), and on-demand recalibration (`/usr/local/bin/onyx-battery-recal`). |
| **Customizable Taskbar** | Upgraded `/usr/local/bin/onyx-home-dock` to read buttons from `~/.config/onyx-dock.json` and hot-reload live. Replaced Firefox with **Google Chrome** (`google-chrome-stable`) for the **Web** button. Added a touch-friendly **Taskbar** tab in `omarchy-settings`. |
| **Touch Menu & Keybind** | Updated `/usr/local/bin/omarchy-touch-menu` to launch whichever browser is configured for **Web** in `~/.config/onyx-dock.json` (plus a **Customize Taskbar** shortcut), and updated `W-S-b` in `~/.config/labwc/rc.xml` to launch `google-chrome-stable`. |
| **Sudo Password** | Updated the `tablet` account/sudo password via `chpasswd` (lockscreen PIN `/etc/onyx-lock.sha256` was left unchanged) and added passwordless sudo for `/usr/local/bin/onyx-battery-recal` in `/etc/sudoers.d/onyx-tablet`. |
| **Bluetooth 5.0** | Replaced the broken `/dev/vhci` stub with `/usr/local/bin/onyx-bt-daemon` (Google Bumble running directly on `/dev/stpbt`, programming the factory MAC from `/proc/idme/bt_mac_addr`, supporting Classic + BLE scanning, pairing, A2DP SBC audio via PipeWire/`libsbc`, and BLE HID input via `/dev/uhid`), added `/usr/local/bin/onyx-btctl`, added a **Bluetooth** tab in `omarchy-settings`, and wired the Waybar `custom/bluetooth` icon to live state. |
| **Battery Life Tuning** | Added `/etc/init.d/onyx-powersave` (`schedutil` CPU governor instead of `performance` locked at 2.0 GHz, Wi-Fi `power_save on`, VM writeback tuning), lowered default boot backlight from `255` (100%) to `140` (54%) with persistence in `onyx-brightness`, and updated `onyx-screen-toggle` to blank `fb0` and pause `fbkick` while the screen is off. |

---

## 2. Live Battery Calibration (`onyx-battery-gauge`)

### 2.1 Hardware Context & Root Cause

On MediaTek MT6357 GM3.0 without Android's proprietary userspace `fuelgauged`, the kernel disables its internal daemon (`FG_daemon_disable = 1`) and relies on userspace writing `0..100` to `/sys/devices/platform/battery/UI_SOC` to drive `/sys/class/power_supply/battery/capacity` system-wide (Waybar, lockscreen, Settings).

The previous `onyx-battery-gauge` had four calibration bugs:
1. **Wrong cell chemistry / OCV curve:** It hardcoded a 4.35 V curve (`100% = 4.35 V`), whereas this tablet's detected `ATL` cell (`battery0`, `Q_MAX = 4525–4561 mAh`) is charged by the MT6370 to **`CV = 4.270 V`** and rests at **`4.2438 V` at 100% SOC (25°C)**. Because it could never reach 4.35 V, the gauge stayed stuck at ~97% even after `CHG_STATUS = done` (`IBAT = 0 mA`), and was off by 3–12% across the discharge curve.
2. **Ignored temperature and per-SOC resistance:** Used a flat `0.08 Ω` constant instead of the factory temperature- and SOC-dependent impedance (`89 mΩ` at 100% / 25°C up to `160 mΩ` near cutoff, and `227 mΩ` at 0°C).
3. **No spike filtering or directional guard:** A single instant ADC read fed a fast EMA (`0.75 / 0.25`), causing percentages to sag under CPU/Wi-Fi load, rebound upward while unplugged, and jump sharply on charger plug-in/unplug.
4. **No charge-termination detection when `current_now == 0`:** When MT6370 terminates charging (`CHG_STATUS = done`), power-path supplies `VSYS` from USB (`ibus ≈ 500–600 mA`) while `IBAT = 0 mA`, and kernel `battery/status` remains `Charging`.

### 2.2 How the New Calibration Daemon Works

1. **Dynamic Device Tree Profile Loading:**
   - Reads `/sys/devices/platform/battery/cell_vendor_name` (`ATL`) and `/sys/class/power_supply/battery/charge_full` to select the exact matching profile (`battery0`..`battery3`) in `/sys/firmware/devicetree/base/battery/`.
   - Loads all 5 factory temperature tables (`50°C, 25°C, 10°C, 0°C, -10°C`), each with 100 `(dod_mah, ocv_V, r_ohm)` entries, plus `Q_MAX_T0..T4` and `Power_Off_Voltage` (`3.40 V` cutoff).
   - Linearly interpolates both OCV→SOC and `R_int(SOC, T)` using live battery temperature from `/sys/class/power_supply/battery/temp`.
   - Includes an embedded `ATL` 25°C factory fallback table if Device Tree files are ever unavailable.

2. **Multi-Sample Denoising & Iterative IR Compensation:**
   - Every 5 seconds, takes 5 ADC samples (9 during forced recalibration) spaced 60 ms apart from `voltage_now` (with fallback to PMIC IIO `in_voltage1_ISENSE_input`) and `current_now`, taking the median.
   - Uses hardware `current_now` when non-zero; when `current_now == 0` (e.g. `FG_daemon_disable = 1` or power-path idle), estimates active charge current from `/sys/devices/platform/charger/ibus` & `vbus` minus system load, or modest discharge draw from LCD backlight brightness.
   - Runs 4 fixed-point iterations solving `v_ocv = v_now - i_eff * R_int(soc, temp_c)` against the temperature-interpolated factory table.

3. **Charge-Done Detection & Anti-Bounce Filtering:**
   - Detects charge completion (`100%`) when `status == Full`, or while plugged in with `v_now >= v_full_ocv - 0.020 V` and low/zero battery current (`i_hw < 0.12 A` or `ibus < 0.85 A`).
   - Fuses coulomb counting (`i_hw * dt / Q_max`) with OCV observation when hardware current is present, or smooths OCV when absent.
   - Prevents upward jumps while discharging and downward jumps while actively charging (with a 60 s sustained-drift resync escape hatch if error exceeds 12%), while allowing faster drops below `3.55 V` so low-battery warnings remain timely.
   - Writes `/sys/devices/platform/battery/UI_SOC` only on integer changes or a 60 s heartbeat (reducing kernel `dmesg` spam).

4. **State & Live Telemetry Files:**
   - **Live telemetry (world-readable JSON):** `/run/onyx-battery-gauge.json`
   - **Persistent state across restarts:** `/var/lib/onyx-battery-gauge/state.json`
   - **PID file (managed by OpenRC):** `/run/onyx-battery.pid`

### 2.3 Battery CLI Commands

```bash
# View live calibration telemetry (profile, SOC, OCV, R_int, temp, USB input)
/usr/local/bin/onyx-battery-gauge --status

# Trigger an immediate live OCV recalibration (sends SIGUSR1 to daemon)
sudo /usr/local/bin/onyx-battery-recal

# Restart or check the OpenRC service
sudo rc-service onyx-battery status
sudo rc-service onyx-battery restart
```

---

## 3. Customizable Taskbar & Chrome Web Default

### 3.1 Configuration File (`~/.config/onyx-dock.json`)

`/usr/local/bin/onyx-home-dock` reads its buttons from `/home/tablet/.config/onyx-dock.json`. If the file is missing or invalid, it automatically recreates the default configuration (with **Google Chrome** for **Web**).

Current default layout:

```json
{
  "items": [
    { "icon": "󰉋", "label": "Files", "cmd": ["folio"] },
    { "icon": "", "label": "Term", "cmd": ["foot"] },
    { "icon": "󰊯", "label": "Web", "cmd": ["google-chrome-stable"] },
    { "icon": "󰒓", "label": "Settings", "cmd": ["/usr/local/bin/omarchy-settings"] },
    { "icon": "󰀻", "label": "Apps", "cmd": ["sh", "-c", "pkill fuzzel || fuzzel"] },
    { "icon": "󰌌", "label": "Keys", "cmd": ["/usr/local/bin/toggle-kb"] }
  ]
}
```

### 3.2 Live Reload Behavior

- `onyx-home-dock` polls `~/.config/onyx-dock.json` once per second and also handles `SIGUSR1` and `SIGHUP` for immediate in-place rebuilds—no desktop restart required.
- When more than 7 buttons are pinned, the dock automatically switches to a slightly more compact button width so everything stays on screen cleanly.
- Chrome launches via `/usr/bin/google-chrome-stable`, which automatically loads Wayland/software-rendering flags from `/home/tablet/.config/chrome-flags.conf`:
  - `--ozone-platform=wayland`
  - `--enable-features=WaylandWindowDecorations`
  - `--disable-gpu`
  - `--disable-gpu-compositing`
  - `--disable-dev-shm-usage`

### 3.3 Customizing the Taskbar

**Option A — Touch UI (recommended):**
1. Open **Settings** on the dock (or run `omarchy-settings taskbar`, or tap the top-left Omarchy menu → **Customize Taskbar**).
2. Open the **Taskbar** tab:
   - **Web Browser Button:** One-tap switch between **Google Chrome** (`󰊯`), **Firefox** (`󰈹`), and **OmaWeb** (`󰖟`).
   - **Taskbar Buttons (Live):** Use `◀` / `▶` to reorder, `✎` to edit icon/label/command, or `✕` to remove a button.
   - **Add Preset App:** One-tap pin Chrome, Firefox, OmaWeb, Files, Term, Settings, Apps, Keys, Calc, Camera, or Activity.
   - **Add Custom Button:** Enter any Nerd Font glyph, label, and shell command.
   - **Reset to Defaults:** Restores the default 6 buttons with Chrome for Web.

**Option B — Manual JSON edit:**
Edit `/home/tablet/.config/onyx-dock.json` with any editor; the dock picks up changes within 1 second (or instantly with `pkill -USR1 -f '[p]ython3 /usr/local/bin/onyx-home-dock'`).

### 3.4 Touch Menu & Labwc Shortcut Alignment

- `/usr/local/bin/omarchy-touch-menu`: The **Web Browser** entry dynamically reads the `Web` item's command from `~/.config/onyx-dock.json` (defaulting to `google-chrome-stable`) and includes a **Customize Taskbar** entry.
- `/home/tablet/.config/labwc/rc.xml` (lines 84–86): `W-S-b` (`Super+Shift+B`) now launches `google-chrome-stable`.

---

## 4. Omarchy Settings App (`omarchy-settings`)

Tabs available in `/usr/local/bin/omarchy-settings` (can also be opened directly by CLI argument):

| Tab | CLI Argument | Key Features |
|---|---|---|
| **Wi-Fi** | `wifi` / `network` | Connection status, SSID/password connect |
| **Display** | `display` | Backlight brightness slider, screen orientation |
| **Sound** | `sound` / `audio` | PipeWire volume/mute, Speakers/Headphones switch |
| **Taskbar** *(new)* | `taskbar` / `dock` | Quick Web browser switch, live reorder/edit/add/remove dock buttons |
| **Theme** | `theme` | Omarchy wallpaper/theme switcher |
| **System** *(enhanced)* | `system` / `battery` | Auto-refreshing device status + **Live Battery Calibration** telemetry & **Recalibrate Battery Now** button + Lock/Reboot/Power Off |

---

## 5. Account & Sudo Configuration

- **`tablet` password:** Updated via `chpasswd` for interactive `sudo` / login use.
- **Lockscreen PIN:** Stored separately as a SHA-256 hash in `/etc/onyx-lock.sha256` (read by `/usr/local/bin/onyx-lockscreen`); intentionally left unchanged.
- **Passwordless sudo rules (`/etc/sudoers.d/onyx-tablet`):**
  - `/usr/local/bin/onyx-screen-toggle`
  - `/usr/local/bin/onyx-brightness`
  - `/usr/local/bin/wifi-connect`
  - `/usr/local/bin/onyx-audio-init`
  - `/sbin/reboot`, `/sbin/poweroff`
  - `/usr/local/bin/onyx-battery-recal` *(added so Settings can trigger battery recalibration without prompting for a password)*

---

## 6. File Inventory

| Path | Role |
|---|---|
| `/usr/local/bin/onyx-battery-gauge` | Live-calibrated multi-temp OCV battery gauge daemon (`--status`, `--recalibrate`) |
| `/usr/local/bin/onyx-battery-recal` | Root-owned wrapper invoked via `sudo` to trigger live recalibration (`SIGUSR1`) |
| `/etc/init.d/onyx-battery` | OpenRC service script managing `onyx-battery-gauge` |
| `/run/onyx-battery-gauge.json` | Live battery telemetry snapshot (updated every 5 s) |
| `/var/lib/onyx-battery-gauge/state.json` | Persisted calibrated SOC across daemon restarts |
| `/etc/sudoers.d/onyx-tablet` | Passwordless sudo allowlist for tablet hardware controls |
| `/home/tablet/.config/onyx-dock.json` | User taskbar button configuration (Chrome set for **Web**) |
| `/usr/local/bin/onyx-home-dock` | Floating bottom taskbar daemon with live config reload |
| `/usr/local/bin/omarchy-settings` | Touch Settings UI (includes **Taskbar** and **Live Battery Calibration**) |
| `/usr/local/bin/omarchy-touch-menu` | Top-left Waybar Omarchy menu (dynamic Web browser + Customize Taskbar) |
| `/home/tablet/.config/labwc/rc.xml` | Labwc window manager config (`W-S-b` updated to `google-chrome-stable`) |
| `/home/tablet/.config/chrome-flags.conf` | Wayland + software rendering flags for Chrome on `onyx` |
| `/usr/local/bin/fbkick` | Adaptive touch-aware dirty-detecting MTK fbdev commit daemon (source: `omarchy-ram/fbkick.c`) |
| `/etc/init.d/onyx-powersave` | Boot-time CPU `schedutil` rate-limit (`policy0`), Wi-Fi `power_save`, VM writeback, and runtime PM |
| `/etc/onyx-power.conf` | Configurable battery idle auto-sleep timeout (`IDLE_SLEEP_SECS`, `IDLE_DIM_LEAD_SECS`) |
| `/usr/local/bin/onyx-screen-toggle` | Screen-off deep standby profile (lockscreen + freeze all UI + BMA255 off + CPUs 1–3 offline + `powersave` 850 MHz) |
| `/usr/local/bin/onyx-powerd` | Hardware keys, headphone jack, smart cover, and battery idle auto-dim/auto-sleep daemon |
| `/usr/local/bin/onyx-lockscreen` | Launches `/usr/local/bin/onyx-lock-ui` inside the Wayland session with `/etc/onyx-lock.sha256` |
| `/usr/local/bin/onyx-autorotate` | 1.0 s BMA255 accelerometer rotation daemon (paused while screen is off) |

---

## 7. Quick Commands & Troubleshooting

```bash
# Check running daemons
pgrep -af 'onyx-battery-gauge|onyx-bt-daemon|onyx-home-dock|waybar|labwc'

# Bluetooth CLI
onyx-btctl status
onyx-btctl scan 10
onyx-btctl devices
onyx-btctl connect <MAC>

# Check power-saving state (schedutil governor, Wi-Fi power_save, backlight)
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
iw dev wlan0 get power_save
/usr/local/bin/onyx-brightness get

# Inspect live battery calibration vs kernel sysfs
/usr/local/bin/onyx-battery-gauge --status
cat /sys/class/power_supply/battery/capacity /sys/class/power_supply/battery/voltage_now

# Force immediate battery recalibration
sudo /usr/local/bin/onyx-battery-recal

# Open Taskbar customizer or Battery panel directly
/usr/local/bin/omarchy-settings taskbar &
/usr/local/bin/omarchy-settings battery &

# Force-reload the taskbar dock after editing ~/.config/onyx-dock.json
pkill -USR1 -f '[p]ython3 /usr/local/bin/onyx-home-dock'

# Restart the taskbar dock manually inside the active Wayland session if ever closed
setsid env HOME=/home/tablet USER=tablet DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/1000 \
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus WAYLAND_DISPLAY=wayland-0 \
  GTK_THEME=adw-gtk3-dark MOZ_ENABLE_WAYLAND=1 \
  /usr/local/bin/onyx-home-dock >>/tmp/onyx-dock.log 2>&1 </dev/null &

# Inspect logs
tail -n 30 /tmp/onyx-dock.log
tail -n 30 /tmp/waybar.log
dmesg | grep -iE 'Vbat=|mt6370_dump_register|store_UI_SOC' | tail -n 20
```

---

## 8. Deep Battery Optimization (v2 — Active + Standby Tuning)

- **Adaptive Touch-Aware `fbkick`** (`/usr/local/bin/fbkick`): Replaced the unconditional 60 Hz `FBIOPAN_DISPLAY` busy-loop with a dirty-detecting stride-128 framebuffer hash + `poll()` on `/dev/input/event3` (`goodix-ts`). Commits at 60 Hz during motion/touch, drops to 0 `FBIOPAN_DISPLAY` calls when static (12 Hz -> 4 Hz), and sleeps at 0% CPU on `SIGUSR2` (cleanly avoiding `disp_sw_mutex_lock` deadlocks). Reduced display IRQs (`rdma0`/`ovl0`/`mutex`/`mtk_cmdq`) from **1,147/3s to 1/3s (-99.9%)** and active idle CPU from **~10.8% (`fbkick`) to 0.0% (98.7% system idle)**.
- **Fixed `onyx-powersave`** (`/etc/init.d/onyx-powersave`): Fixed `schedutil` sysfs path to `/sys/devices/system/cpu/cpufreq/policy0/schedutil/{up,down}_rate_limit_us` (`5000` us), added asynchronous Wi-Fi `power_save on` retry after `wmtboot`, tuned VM writeback (`dirty_writeback_centisecs=1500`, `dirty_expire_centisecs=3000`, `laptop_mode=5`), and enabled I2C/MMC runtime PM (`auto`).
- **True Android/LineageOS Hardware S3 Deep Sleep** (`/usr/local/bin/onyx-screen-toggle` + `/usr/local/bin/onyx-lockscreen` + `/etc/init.d/onyx-powersave`): Follows the Android/LineageOS wakelock model — `/etc/init.d/onyx-powersave` caps active CPU frequency at `1533000` kHz (`0.85 V` vs `1.025 V` at `2.0 GHz`, ~45% lower active app power), grabs `/sys/power/wake_lock` (`onyx_screen`), and arms `/sys/power/autosleep = mem` **once at boot**. On screen-off (Power button, smart cover, or idle timeout), turns off backlight, cleanly pauses `fbkick` (`SIGUSR2` + 100 ms), writes **`4` (`FB_BLANK_POWERDOWN`)** to `/sys/class/graphics/fb0/blank` (powering down DSI/MIPI/MMSYS/Goodix touch and releasing `pri_disp_wakelock`), disables BMA255 (`accactive=0`), pauses `wpa_supplicant` + brings `wlan0` down (eliminating MT6631 `WLAN timeout` wakelocks), pauses `tailscaled`/`onyx-battery-gauge`/`onyx-autorotate`, keeps CPUs 0–3 online so `PM_SUSPEND_PREPARE` never deadlocks, runs `sync`, and releases `onyx_screen` via `/sys/power/wake_unlock`. Once unplugged, the SoC enters **true hardware S3 deep sleep** (`suspend_stats: success >= 1`, `Disabling non-boot CPUs`, `suspend infra power off`, `battery_resume iavg=0`) and wakes cleanly on Power button (`pmic-eint`) or smart cover (`hall_sensors`). On wake, `onyx-powerd` immediately re-acquires `onyx_screen`, `onyx-screen-toggle` powers up DSI (`fb0/blank=0`), resumes `wlan0`/`wpa_supplicant` + background daemons, launches the zero-`su` Python `/usr/local/bin/onyx-lockscreen` while backlight is still `0`, wakes `fbkick` (`SIGUSR1`), and restores backlight straight to the PIN lockscreen.
- **Battery Idle Auto-Sleep** (`/usr/local/bin/onyx-powerd` + `/etc/onyx-power.conf`): Monitors touch/key/cover input; when discharging with no input for `IDLE_SLEEP_SECS` (default `180` s), dims backlight 15 s prior and automatically locks + enters the deep screen-off standby profile.
- **Disabled Unused ALS Poller**: Stopped `arch-ipad-auto-brightness` (no ambient light sensor on `onyx`) and slowed `onyx-autorotate` polling from `0.5s` to `1.0s`.

---

## 9. Mainline Linux 7.4 + Panfrost Mali-G52 GPU + U-Boot (Default Boot)

Upgraded the tablet to boot **mainline Linux `7.4.0-onyx-omarchy`** by default via chainloaded **U-Boot** (`u-boot-onyx-3g.img` on `/dev/mmcblk0p14` `boot` and `/dev/mmcblk0p15` `recovery`, with the original 4.14.87 boot image backed up at `/boot/boot-4.14.87-backup.img`):

- **Boot chain & Init**: Stock LK → 3 GiB `dvt` U-Boot (`tramp.S` + `wrap-lineage.py`, `framebuffer@f7850000`, `0xb3000000` RAM) → `/boot/extlinux/extlinux.conf` on `userdata` (`/dev/mmcblk0p19`) → `/boot/Image-7.4` + `/boot/dtbs/mediatek/mt8168-amazon-onyx-3g.dtb` booting **stock `systemd` PID 1** (`init=/usr/lib/systemd/systemd`, `0 failed units`, with an OpenRC fallback entry). Stock `greetd` (`arch-ipad-login-session` patched for Panfrost + `mediatek-drm`), `omarchy-powerd`, `systemd-timesyncd` (NTP + RTC sync), `iio-sensor-proxy`, `NetworkManager`, `bluetooth.service`, and `sshd.socket` run natively; hardware-specific units live under `mainline-7.4/systemd/`.
- **Display & GPU**: `mediatek-drm` (`DSI-1` `800×1280`, exact 221-command `amazon,onyx-jd9365d-kd-hsd` panel init + porch timings in `panel-jadard-jd9365da-h3.ko` + `mtk_dsi.c`) + **`panfrost 1.7.0` (`Mali-G52 r1 MC1`, `/dev/dri/renderD128`)** with Arch ARM `extra/mesa 26.3.3` (pinned via `IgnorePkg = mesa` in `/etc/pacman.conf` so `orchard/mesa` does not overwrite Panfrost). Runs **100% stock Omarchy-A `0.6.3-2`** (`labwc` on `WLR_BACKENDS=drm,libinput` + `WLR_RENDERER=gles2`, stock Quickshell `qs` top bar/dock/app drawer/wallpaper, stock Quickshell lockscreen with `/etc/pam.d/omarchy-lock-password`, stock `labwc-rc.xml`, and stock `/usr/bin/omarchy-settings` — zero custom UI applets or shims).
- **Cameras**: Dual `GC2375H` (`1600×1200` front & back) via `i2c-mux-pinctrl` + `phy-mtk-mipi-csi-0-5` + `mtk-seninf` + `mtk-camsv` + `libcamera` / `pipewire-libcamera` / `qt6-multimedia-gstreamer` (`QT_MEDIA_BACKEND=gstreamer`, `/etc/udev/rules.d/60-onyx-camera.rules` granting `video` access to `/dev/udmabuf` and `/dev/video*`; live `1600×1200` frame capture verified).
- **Hardware Acceleration in Chrome**: Enabled Panfrost GPU in `~/.config/chrome-flags.conf` and `~/.config/chromium-flags.conf` (`--ignore-gpu-blocklist --enable-gpu-rasterization --enable-zero-copy --use-gl=angle --use-angle=gles-egl`).
- **Full Peripheral Stack on 7.4**:
  - **Wi-Fi**: All 7 MT6631 connectivity modules (`onyx_conn_plat`, `btif_drv`, `connadp`, `wmt_drv`, `wmt_chrdev_wifi`, `wlan_drv_gen4m`, `bt_drv`) compiled against Linux 7.4 with `frost-1256`'s RX fix (`patches-7.4/0067`). Managed natively by **NetworkManager** (competing `wifi-autoconnect` disabled on 7.4; `ap0`/`wlan1` marked unmanaged; Polkit rule `/etc/polkit-1/rules.d/50-onyx-network-bluetooth.rules` grants `tablet`/`wheel` full NetworkManager + BlueZ control under OpenRC so Quickshell shows live Wi-Fi status and toggles cleanly).
  - **Bluetooth**: Native **BlueZ 5.88** (`hci0`) via `hci_vhci` + `/usr/local/bin/onyx-bt-bridge` (`/dev/stpbt` ↔ `/dev/vhci`) managed by dual-kernel `/etc/init.d/onyx-bluetooth` (`omarchy-session` starts after `onyx-bluetooth` so Quickshell binds `org.bluez` immediately on boot; `bluetoothctl show`: `Controller 00:00:46:76:63:01 Powered: yes`, scanning verified).
  - **Audio**: Native `mt8365-mt6357` ALSA card (`amazon-onyx`) + UCM2 (`MediaTek/amazon-onyx/` + `conf.d/amazon-onyx/` symlinks for both `amazon-onyx.conf` with `FixedBootSequence` and `HiFi.conf`) + `mt6357-accdet` 3.5 mm jack detection + PipeWire/WirePlumber (`Built-in Audio Speakers` + `Built-in Audio Built-in microphone`, with `udevadm trigger --subsystem-match=sound` and AFE DL1/VUL1 routing initialized in `onyx-omarchy-session`, and legacy 4.14 `10-onyx-alsa.conf` moved aside).
  - **Battery & Charging**: Native `mt6357-battery` + `mt6370-charger` + `tcpci_mt6370` USB-C PD (`5.0 V / 1.5 A`).
  - **Touch, Buttons, Sensors & Backlight**: `Goodix Capacitive TouchScreen`, `mtk-pmic-keys`, `mt6779-keypad`, `gpio-keys` (hall sensor), native IIO `bma255` (`onyx-autorotate` on `DSI-1`), and `mt6370-backlight` (`0..1365`, `onyx-brightness`).
  - **Sleep & Swap**: Native Linux 7.4 `echo mem > /sys/power/state` S3 deep sleep in `onyx-screen-toggle` + `1.5 GiB` LZ4 `zram0` swap.
- **Credits**: Mainline Linux 7.4 patchset, U-Boot chainloader, and UCM2 adapted from `frost-1256/onyx-linux` (`mainline-7.4`) and `hanaretamae/android_kernel_amazon_mt8168`.
