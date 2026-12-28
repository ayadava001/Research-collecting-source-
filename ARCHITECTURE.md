# How Offline Phone-to-PC Control Works

Your PC doesn't have a microphone, and you want **zero-internet** control of your **keyboard, mouse, microphone, and custom rearrangeable shortcuts** from your **Redmi 14C 5G**. Here is the plain-English breakdown of the best way to make all four work together reliably.

---

## 1. Comparing Offline Connection Methods

| Method | Internet Needed? | Keyboard & Mouse | Custom Shortcuts | Live PC Microphone | Speed / Latency | Extra PC Setup |
| --- | :---: | :---: | :---: | :---: | :---: | --- |
| **Wi-Fi Hotspot / Local LAN** *(Recommended)* | **No** (mobile data OFF!) | Yes | Yes (unlimited) | **Yes (full 16–48 kHz)** | ~2–5 ms | Run `pc-bridge/server.py` |
| **USB Tethering** *(Best stability)* | **No** | Yes | Yes (unlimited) | **Yes (full 16–48 kHz)** | < 1 ms | Run `pc-bridge/server.py` |
| **Bluetooth (HID)** | **No** | Yes | Fixed keys only | No (web browsers can't send BT HFP mic) | ~10–25 ms | Native pairing (no bridge) |
| **Bluetooth (RFCOMM + Native App)** | **No** | Yes | Yes | Low quality (8 kHz voice only) | ~15–35 ms | Native Android app + PC bridge |

### Why Local WebSocket (via Hotspot or USB) is Best for Phase 1
- You do **NOT** need internet or a Wi-Fi router. Your Redmi 14C 5G creates a private mini-network (Hotspot or USB Tether) straight to the PC.
- **One connection carries everything**: keystrokes, trackpad movement, scroll, multi-key macros, pattern chords, **and** live uncompressed microphone audio.
- Because `pc-bridge/server.py` also hosts the HTML/CSS/JS files locally, your phone needs zero app-store installs to test and iterate right away.

---

## 2. How the Phone Acts as Your PC's Microphone (2 Ways)

Since your PC has no microphone hardware, you have two clean options:

### Option A: Live Virtual Microphone (Discord, Zoom, Meet, Games, OS)
1. Phone captures mic audio via Web Audio API (`16 kHz` or `48 kHz`, mono, 16-bit PCM).
   - *Important browser note:* Modern mobile browsers allow microphone access on `localhost` or `https://`. On plain `http://192.168.x.x` (local hotspot), Chrome Android lets you enable one quick flag (`chrome://flags/#unsafely-treat-insecure-origin-as-secure` → add your PC's local URL) **OR** `server.py` supports `--https` with a self-signed certificate!
2. Audio frames stream over the local WebSocket (`type: "audio_pcm"`) straight to `pc-bridge/server.py`.
3. The PC Bridge plays those audio frames into a **Virtual Audio Cable**:
   - **Windows:** Install free **VB-Cable** (`CABLE Input` as playback target in `server.py`, select `CABLE Output` as your Microphone in Windows/Discord/Zoom).
   - **Linux (PipeWire / PulseAudio):**
     ```bash
     pactl load-module module-null-sink sink_name=AirDeckMic sink_properties=device.description=AirDeck_Virtual_Mic
     pactl load-module module-remap-source master=AirDeckMic.monitor source_name=AirDeckSource source_properties=device.description=AirDeck_Mic
     ```
     Then pick `AirDeck_Mic` in any app!

### Option B: Voice-to-Text Typing (No Virtual Cable Needed!)
- Tap the **Mic** button → speak → your phone transcribes the speech and immediately sends the text as live keystrokes (`type: "text"`) into whatever app is focused on your PC! (Note: Android's built-in offline speech pack works without internet if downloaded under *Settings → Languages & input → Voice typing*).

---

## 3. Physical Ergonomics — Redmi 14C 5G (Landscape)

- **Body Dimensions:** `171.88 mm` (landscape width) × `77.80 mm` (landscape height) × `8.22 mm` (thickness)
- **Aspect Ratio:** `171.88 / 77.80 = 2.209 : 1`
- **Safe Thumb & Finger Zones:**
  - The outer `~4 mm` edges avoid accidental palm touches while gripping the phone.
  - The **5-finger arc** matches the natural curve of a hand hovering or resting across the landscape display:
    - **Ring 1 (Thumb — Dual Ring):** Larger (`~20–22 mm` outer zone) for rapid Push-to-Talk Mic, Layer shift, or Primary Radial Trigger.
    - **Rings 2–4 (Index, Middle, Ring):** Curved along an arc across the upper-center zone (`~15–17 mm` diameter each) for high-frequency actions and **swipe-pattern chords**.
    - **Ring 5 (Pinky):** Slightly lower right (`~14–16 mm` diameter) for secondary action / enter / modifier.
  - **3 Layer-2 Squares:** Directly underneath the arc for tactile thumb/finger taps without shifting grip.
  - **Typing Bar:** Centered along the lower edge (`~48–56 mm` wide × `8–10 mm` tall) so either thumb can pop open the full keyboard or trackpad effortlessly.

---

## 4. Custom Layout Storage & Repositioning Protocol

Every control stores normalized coordinates (`x`, `y` as percentages `0..100` of the landscape canvas) and size (`sizeMm`), so layouts stay accurate across **both** the desktop simulator and the real Redmi 14C 5G screen:

```json
{
  "id": "finger-1",
  "label": "MIC / PTT",
  "shape": "dual-ring",
  "x": 21.5,
  "y": 56.0,
  "size": 19,
  "layer": 1,
  "action": { "type": "mic_ptt", "combo": "PTT", "description": "Hold to speak to PC" }
}
```

Users can:
- Drag any key anywhere inside the phone screen bounds
- Resize keys with a slider
- Edit labels, icons, colors, and shortcut combos
- Export / Import `.json` layout profiles
- Reset to the original sketch layout at any time

---

## 5. WebSocket Message Format (`pc-bridge/server.py`)

| Message `type` | Payload | PC Action |
| --- | --- | --- |
| `shortcut` | `{ "keys": ["ctrl", "c"], "label": "Copy" }` | Presses & releases key combo |
| `key` | `{ "key": "a", "action": "tap" }` | Presses single key (`tap` / `down` / `up`) |
| `text` | `{ "text": "hello world" }` | Types string into active window |
| `mouse_move` | `{ "dx": 12, "dy": -4 }` | Moves PC cursor relatively |
| `mouse_click` | `{ "button": "left", "action": "click" }` | Left / Right / Middle click |
| `mouse_scroll` | `{ "dx": 0, "dy": -3 }` | Scroll wheel |
| `audio_pcm` | `{ "pcm_b64": "...", "sample_rate": 16000 }` | Pipes 16-bit mono PCM audio into virtual mic output |
| `ping` | `{ "t": 123456 }` | Replies with `pong` for live latency readout |
