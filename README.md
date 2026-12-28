# AirDeck v2 — Native Offline Controller (Redmi 14C 5G → Fedora 45)

Real native apps — **no browser required**, **zero internet required**:

| App | File | What it does |
| --- | --- | --- |
| **Android App** (Redmi 14C 5G) | `android-app/AirDeck.apk` (33 KB, signed v2+v3) | Fullscreen 120Hz native app with **true 10-finger simultaneous multi-touch**, **Hold-and-Slide top-right Mode Dial**, **Arrange/Edit mode** (top-left gear), instant multi-touch **Keyboard**, **Trackpad**, and real `AudioRecord` **16 kHz PCM Mic**. |
| **Fedora 45 PC Daemon** | `pc-fedora/airdeck-fedora` (2.7 MB static Linux binary) | Native Go daemon using Linux **`/dev/uinput`** (works on **Wayland & X11**) + **PipeWire** virtual microphone (`AirDeck_Mic`). |

---

## Install & Run (Zero Internet)

### 1. On Your Fedora 45 PC
```bash
cd pc-fedora
./setup-fedora45.sh     # Sets up /dev/uinput rule, firewalld ports 9765/tcp & 9766/udp, PipeWire AirDeck_Mic, and app launcher
~/.local/share/airdeck/airdeck-fedora
```
It prints your PC's local IP (e.g. `192.168.43.100`).

### 2. On Your Redmi 14C 5G
1. Connect phone & PC offline via **Phone Hotspot** (mobile data OFF) or **USB Tethering**.
2. Install **`android-app/AirDeck.apk`**.
3. **Hold the top-left gear** (`340 ms`) → enter your Fedora 45 PC IP → **Connect**.

---

## Controls

- **Top-right corner (Mode Dial):** **Hold & slide** onto `SHORT` / `KEYBO` / `MOUSE` / `MIC`, then release. Quick tap toggles back and forth.
- **Top-left corner (Settings/Arrange):** **Tap** to drag/rearrange any key (tap a key while arranging to edit its label & shortcut). **Hold** to open PC IP / Reset settings.
- **5-Finger Multi-Touch Chords (`SHORTCUTS` mode):** Press 2, 3, 4, or **all 5 rings at once**:
  - `1+2` → Screenshot (`super+shift+s`)
  - `2+3` → Select All (`ctrl+a`)
  - `3+4` → Redo (`ctrl+y`)
  - `2+3+4` → Reopen Tab (`ctrl+shift+t`)
  - `4+5` → Close Tab (`ctrl+w`)
  - `1+5` or `1+2+3+4+5` → Show Desktop (`super+d`)
  - `1+2+3` → System Monitor (`ctrl+shift+esc`)
  - `1+2+3+4` → Lock Screen (`super+l`)

---

## Rebuild from Source
- **Android APK:** `./android-app/build-apk.sh` (uses `ANDROID_HOME`, `aapt2`, `javac`, `d8`, `zipalign`, `apksigner` — zero Maven downloads)
- **Fedora 45 binary:** `cd pc-fedora && CGO_ENABLED=0 go build -ldflags="-s -w" -o airdeck-fedora main.go`
- *(Legacy Phase 1 browser sketch kept in `prototype/` and `pc-bridge/` for reference only.)*
