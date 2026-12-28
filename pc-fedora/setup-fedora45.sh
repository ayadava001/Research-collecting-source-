#!/usr/bin/env bash
set -euo pipefail

echo "==> AirDeck setup for Fedora 45 (Wayland + PipeWire)"

# 1. Load uinput kernel module & grant immediate access (no logout needed!)
if [ ! -e /dev/uinput ]; then
  sudo modprobe uinput || true
fi
echo 'KERNEL=="uinput", MODE="0660", GROUP="input", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/99-airdeck-uinput.rules >/dev/null
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput || true
sudo usermod -aG input "$USER" || true
if command -v setfacl >/dev/null 2>&1; then
  sudo setfacl -m "u:${USER}:rw" /dev/uinput || true
fi
echo "[OK] /dev/uinput permission configured."

# Verify read/write right now
if [ -w /dev/uinput ]; then
  echo "[OK] /dev/uinput is writable by $USER right now!"
else
  echo "[NOTE] /dev/uinput is not writable in this shell yet — run with:"
  echo "       sudo ~/.local/share/airdeck/airdeck-fedora"
fi

# 2. Open local offline ports on firewalld (Fedora default)
if command -v firewall-cmd >/dev/null 2>&1 && systemctl is-active --quiet firewalld; then
  sudo firewall-cmd --permanent --add-port=9765/tcp >/dev/null || true
  sudo firewall-cmd --permanent --add-port=9766/udp >/dev/null || true
  sudo firewall-cmd --reload >/dev/null || true
  echo "[OK] firewalld ports 9765/tcp and 9766/udp opened."
fi

# 3. Create PipeWire virtual microphone (AirDeck_Mic)
if command -v pactl >/dev/null 2>&1; then
  pactl list short sinks | grep -q AirDeck_Mic_Sink || \
    pactl load-module module-null-sink sink_name=AirDeck_Mic_Sink \
      sink_properties=device.description=AirDeck_Mic_Sink >/dev/null
  pactl list short sources | grep -q AirDeck_Mic || \
    pactl load-module module-remap-source master=AirDeck_Mic_Sink.monitor \
      source_name=AirDeck_Mic source_properties=device.description=AirDeck_Mic >/dev/null
  echo "[OK] PipeWire virtual mic 'AirDeck_Mic' is ready."
else
  echo "[NOTE] Install pipewire-utils for virtual mic support."
fi

# 4. Install binary + desktop shortcut
INSTALL_DIR="$HOME/.local/share/airdeck"
mkdir -p "$INSTALL_DIR" "$HOME/.local/share/applications"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cp "$SCRIPT_DIR/airdeck-fedora" "$INSTALL_DIR/airdeck-fedora"
chmod +x "$INSTALL_DIR/airdeck-fedora"

cat > "$HOME/.local/share/applications/airdeck.desktop" <<EOF
[Desktop Entry]
Name=AirDeck PC Receiver
Comment=Offline phone-to-PC keyboard, mouse, mic & shortcuts (Redmi 14C 5G)
Exec=$INSTALL_DIR/airdeck-fedora
Terminal=true
Type=Application
Categories=Utility;
EOF

echo "[OK] Done! Run: $INSTALL_DIR/airdeck-fedora"
