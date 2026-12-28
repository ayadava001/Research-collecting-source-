#!/usr/bin/env python3
"""
AirDeck Offline PC Bridge
-------------------------
Serves the Redmi 14C 5G controller prototype over your local network
(Mobile Hotspot, USB Tethering, or Wi-Fi router — NO internet needed)
and executes keyboard, mouse, shortcut, and virtual microphone events.

Usage:
    python server.py
    python server.py --list-audio
    python server.py --audio-device "CABLE Input"
    python server.py --dry-run
"""

import argparse
import asyncio
import base64
import functools
import http.server
import json
import os
import signal
import socket
import ssl
import sys
import threading
from pathlib import Path
from typing import Optional

# Optional input automation backend
try:
    import pyautogui

    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0
    HAS_PYAUTOGUI = True
except Exception:
    pyautogui = None
    HAS_PYAUTOGUI = False

# Optional virtual microphone output backend
try:
    import numpy as np
    import sounddevice as sd

    HAS_AUDIO = True
except Exception:
    np = None
    sd = None
    HAS_AUDIO = False

try:
    import websockets
except ImportError:
    print(
        "[ERROR] Missing 'websockets' package.\n"
        "Install dependencies with:\n"
        "    pip install -r pc-bridge/requirements.txt"
    )
    sys.exit(1)

KEY_ALIASES = {
    "ctrl": "ctrl",
    "control": "ctrl",
    "shift": "shift",
    "alt": "alt",
    "option": "alt",
    "win": "win",
    "meta": "win",
    "super": "win",
    "cmd": "command",
    "command": "command",
    "enter": "enter",
    "return": "enter",
    "esc": "esc",
    "escape": "esc",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "bs": "backspace",
    "del": "delete",
    "delete": "delete",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
    "pgup": "pageup",
    "pageup": "pageup",
    "pgdn": "pagedown",
    "pagedown": "pagedown",
    "volup": "volumeup",
    "volumeup": "volumeup",
    "voldown": "volumedown",
    "volumedown": "volumedown",
    "mute": "volumemute",
    "playpause": "playpause",
    "next": "nexttrack",
    "prev": "prevtrack",
    "prtsc": "printscreen",
    "printscreen": "printscreen",
    "capslock": "capslock",
}


def normalize_key(key: str) -> str:
    k = str(key).strip().lower()
    return KEY_ALIASES.get(k, k)


def get_local_ips() -> list[str]:
    ips = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Doesn't send packets or require internet; just queries default route
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        if not ip.startswith("127."):
            ips.add(ip)
        s.close()
    except Exception:
        pass
    return sorted(ips) or ["127.0.0.1"]


class AudioOutput:
    """Streams incoming 16-bit mono PCM chunks to a chosen virtual mic device."""

    def __init__(self, device_query: Optional[str] = None, sample_rate: int = 16000):
        self.device_query = device_query
        self.sample_rate = sample_rate
        self.stream = None
        self.enabled = False
        if HAS_AUDIO and device_query is not None:
            self._open_stream(device_query, sample_rate)

    def _resolve_device(self, query: str) -> Optional[int]:
        if query.isdigit():
            return int(query)
        q = query.lower()
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_output_channels", 0) > 0 and q in dev.get("name", "").lower():
                return idx
        return None

    def _open_stream(self, query: str, sample_rate: int) -> None:
        dev_id = self._resolve_device(query)
        if dev_id is None:
            print(f"[MIC] Could not find output device matching '{query}'. Running meter-only.")
            return
        try:
            self.stream = sd.OutputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="int16",
                device=dev_id,
            )
            self.stream.start()
            self.enabled = True
            name = sd.query_devices(dev_id)["name"]
            print(f"[MIC] Streaming live phone mic audio -> {name} ({sample_rate} Hz)")
        except Exception as exc:
            print(f"[MIC] Failed to open audio stream: {exc}")

    def write_pcm(self, pcm_bytes: bytes, sample_rate: int) -> float:
        if not pcm_bytes:
            return 0.0
        if HAS_AUDIO:
            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            if samples.size == 0:
                return 0.0
            rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) / 32768.0
            if self.enabled and self.stream is not None:
                if sample_rate != self.sample_rate and self.device_query:
                    self.close()
                    self.sample_rate = sample_rate
                    self._open_stream(self.device_query, sample_rate)
                if self.stream is not None:
                    self.stream.write(samples.reshape(-1, 1))
            return min(1.0, rms * 3.0)
        return 0.0

    def close(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.enabled = False


class AirDeckController:
    def __init__(self, dry_run: bool, audio: AudioOutput):
        self.dry_run = dry_run or not HAS_PYAUTOGUI
        self.audio = audio
        self.audio_packets = 0

    def handle_message(self, data: dict) -> Optional[dict]:
        mtype = data.get("type", "")

        if mtype == "ping":
            return {"type": "pong", "t": data.get("t", 0)}

        if mtype == "shortcut":
            raw_keys = data.get("keys") or []
            if isinstance(raw_keys, str):
                raw_keys = [k.strip() for k in raw_keys.split("+") if k.strip()]
            keys = [normalize_key(k) for k in raw_keys]
            label = data.get("label", "+".join(keys))
            print(f"[SHORTCUT] {label} -> {keys}")
            if not self.dry_run and keys:
                pyautogui.hotkey(*keys)
            return {"type": "ack", "action": "shortcut", "label": label}

        if mtype == "key":
            key = normalize_key(data.get("key", ""))
            action = data.get("action", "tap")
            if not key:
                return None
            if not self.dry_run:
                if action == "down":
                    pyautogui.keyDown(key)
                elif action == "up":
                    pyautogui.keyUp(key)
                else:
                    pyautogui.press(key)
            else:
                print(f"[KEY] {action}: {key}")
            return None

        if mtype == "text":
            text = str(data.get("text", ""))
            if not text:
                return None
            print(f"[TEXT] {text!r}")
            if not self.dry_run:
                pyautogui.write(text, interval=0.005)
            return {"type": "ack", "action": "text", "length": len(text)}

        if mtype == "mouse_move":
            dx = float(data.get("dx", 0))
            dy = float(data.get("dy", 0))
            if not self.dry_run:
                pyautogui.moveRel(dx, dy, _pause=False)
            return None

        if mtype == "mouse_click":
            button = data.get("button", "left")
            action = data.get("action", "click")
            if button not in ("left", "right", "middle"):
                button = "left"
            print(f"[MOUSE] {action} {button}")
            if not self.dry_run:
                if action == "down":
                    pyautogui.mouseDown(button=button)
                elif action == "up":
                    pyautogui.mouseUp(button=button)
                elif action == "double":
                    pyautogui.doubleClick(button=button)
                else:
                    pyautogui.click(button=button)
            return None

        if mtype == "mouse_scroll":
            dy = int(round(float(data.get("dy", 0))))
            dx = int(round(float(data.get("dx", 0))))
            if not self.dry_run:
                if dy:
                    pyautogui.scroll(dy)
                if dx and hasattr(pyautogui, "hscroll"):
                    pyautogui.hscroll(dx)
            return None

        if mtype == "audio_pcm":
            b64 = data.get("pcm_b64", "")
            sr = int(data.get("sample_rate", 16000))
            try:
                pcm_bytes = base64.b64decode(b64)
            except Exception:
                return None
            level = self.audio.write_pcm(pcm_bytes, sr)
            self.audio_packets += 1
            if self.audio_packets % 25 == 1:
                return {"type": "mic_level", "level": round(level, 3), "routed": self.audio.enabled}
            return None

        if mtype == "mic_state":
            active = bool(data.get("active", False))
            print(f"[MIC] {'ACTIVE' if active else 'MUTED'}")
            return {"type": "mic_status", "active": active, "routed": self.audio.enabled}

        return None


class QuietHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        # Keep console clean while typing/moving mouse
        return


def start_http_server(directory: Path, host: str, port: int, ssl_ctx: Optional[ssl.SSLContext]):
    handler = functools.partial(QuietHTTPHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer((host, port), handler)
    if ssl_ctx is not None:
        server.socket = ssl_ctx.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def list_audio_devices() -> None:
    if not HAS_AUDIO:
        print("Install 'sounddevice' and 'numpy' to list audio output devices.")
        return
    print("Available Audio Output Devices (pick your virtual mic cable input):")
    for idx, dev in enumerate(sd.query_devices()):
        if dev.get("max_output_channels", 0) > 0:
            print(f"  [{idx}] {dev['name']}  ({dev['max_output_channels']} ch)")


async def run_ws_server(
    host: str,
    ws_port: int,
    controller: AirDeckController,
    ssl_ctx: Optional[ssl.SSLContext],
) -> None:
    async def handler(websocket):
        peer = getattr(websocket, "remote_address", ("?", "?"))
        print(f"[CONNECTED] Phone joined from {peer[0]}:{peer[1]}")
        await websocket.send(
            json.dumps(
                {
                    "type": "welcome",
                    "dry_run": controller.dry_run,
                    "has_pyautogui": HAS_PYAUTOGUI,
                    "mic_routed": controller.audio.enabled,
                }
            )
        )
        try:
            async for raw in websocket:
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                reply = controller.handle_message(data)
                if reply is not None:
                    await websocket.send(json.dumps(reply))
        except Exception:
            pass
        finally:
            print(f"[DISCONNECTED] {peer[0]}:{peer[1]}")

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    async with websockets.serve(
        handler, host, ws_port, ssl=ssl_ctx, max_size=2 * 1024 * 1024
    ):
        await stop_event.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description="AirDeck Offline PC Bridge")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--http-port", type=int, default=8765, help="HTTP port serving prototype/")
    parser.add_argument("--ws-port", type=int, default=8766, help="WebSocket port for phone control")
    parser.add_argument("--dry-run", action="store_true", help="Log actions without moving mouse/keys")
    parser.add_argument("--audio-device", default=None, help="Virtual cable output name or index")
    parser.add_argument("--list-audio", action="store_true", help="List audio output devices and exit")
    parser.add_argument("--cert", default=None, help="Optional TLS cert.pem for HTTPS/WSS mic access")
    parser.add_argument("--key", default=None, help="Optional TLS key.pem for HTTPS/WSS mic access")
    args = parser.parse_args()

    if args.list_audio:
        list_audio_devices()
        return

    prototype_dir = Path(__file__).resolve().parent.parent / "prototype"
    if not prototype_dir.exists():
        print(f"[ERROR] Prototype directory not found: {prototype_dir}")
        sys.exit(1)

    ssl_ctx = None
    scheme = "http"
    if args.cert and args.key:
        ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ssl_ctx.load_cert_chain(args.cert, args.key)
        scheme = "https"

    audio = AudioOutput(device_query=args.audio_device)
    controller = AirDeckController(dry_run=args.dry_run, audio=audio)
    http_server = start_http_server(prototype_dir, args.host, args.http_port, ssl_ctx)

    ips = get_local_ips()
    print("=" * 60)
    print("  AirDeck Offline PC Bridge  (NO INTERNET REQUIRED)")
    print("=" * 60)
    print(f"  Input control : {'DRY-RUN (logging only)' if controller.dry_run else 'LIVE (PyAutoGUI)'}")
    print(f"  Virtual mic   : {'ACTIVE' if audio.enabled else 'METER ONLY (pass --audio-device)'}")
    print(f"  WebSocket port: {args.ws_port}")
    print("\n  Open on your Redmi 14C 5G (connected via Hotspot/USB/LAN):")
    for ip in ips:
        print(f"    -> {scheme}://{ip}:{args.http_port}")
    print("\n  Press Ctrl+C to stop.")
    print("=" * 60)

    try:
        asyncio.run(run_ws_server(args.host, args.ws_port, controller, ssl_ctx))
    except KeyboardInterrupt:
        pass
    finally:
        audio.close()
        http_server.shutdown()
        print("\n[STOPPED] AirDeck PC Bridge closed.")


if __name__ == "__main__":
    main()
