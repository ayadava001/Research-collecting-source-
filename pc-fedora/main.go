package main

import (
	"bufio"
	"encoding/binary"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"sort"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

// Linux input event & uinput constants (64-bit Fedora 45 / Linux kernel)
const (
	evSyn = 0x00
	evKey = 0x01
	evRel = 0x02

	synReport = 0x00

	relX     = 0x00
	relY     = 0x01
	relHWheel = 0x06
	relWheel = 0x08

	btnLeft   = 0x110
	btnRight  = 0x111
	btnMiddle = 0x112

	busVirtual = 0x06

	uiSetEvBit   = 0x40045564
	uiSetKeyBit  = 0x40045565
	uiSetRelBit  = 0x40045566
	uiDevCreate  = 0x5501
	uiDevDestroy = 0x5502
	uiDevSetup   = 0x405c5503
)

type inputID struct {
	bustype uint16
	vendor  uint16
	product uint16
	version uint16
}

type uinputSetup struct {
	id           inputID
	name         [80]byte
	ffEffectsMax uint32
}

type inputEvent struct {
	sec   int64
	usec  int64
	typ   uint16
	code  uint16
	value int32
}

type keyMapEntry struct {
	code  uint16
	shift bool
}

// Complete US keycode table (Linux input-event-codes.h)
var namedKeys = map[string]uint16{
	"esc": 1, "escape": 1,
	"1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
	"-": 12, "minus": 12, "=": 13, "equal": 13,
	"backspace": 14, "bksp": 14, "bs": 14,
	"tab": 15,
	"q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
	"[": 26, "]": 27, "enter": 28, "return": 28,
	"ctrl": 29, "control": 29, "lctrl": 29,
	"a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
	";": 39, "'": 40, "`": 41,
	"shift": 42, "lshift": 42,
	"\\": 43,
	"z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
	",": 51, ".": 52, "/": 53,
	"rshift": 54,
	"alt":    56, "lalt": 56, "option": 56,
	"space": 57, "capslock": 58,
	"f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
	"f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
	"rctrl": 97, "ralt": 100,
	"home": 102, "up": 103, "pageup": 104, "pgup": 104,
	"left": 105, "right": 106, "end": 107, "down": 108, "pagedown": 109, "pgdn": 109,
	"insert": 110, "delete": 111, "del": 111,
	"mute": 113, "volumedown": 114, "voldown": 114, "volumeup": 115, "volup": 115,
	"super": 125, "win": 125, "meta": 125, "cmd": 125,
	"printscreen": 99, "prtsc": 99,
	"next": 163, "playpause": 164, "prev": 165,
}

var shiftedChars = map[rune]string{
	'!': "1", '@': "2", '#': "3", '$': "4", '%': "5", '^': "6", '&': "7", '*': "8", '(': "9", ')': "0",
	'_': "-", '+': "=", '{': "[", '}': "]", '|': "\\", ':': ";", '"': "'", '~': "`",
	'<': ",", '>': ".", '?': "/",
}

func charToKey(r rune) (keyMapEntry, bool) {
	if r >= 'a' && r <= 'z' {
		return keyMapEntry{code: namedKeys[string(r)]}, true
	}
	if r >= 'A' && r <= 'Z' {
		return keyMapEntry{code: namedKeys[strings.ToLower(string(r))], shift: true}, true
	}
	if r >= '0' && r <= '9' {
		return keyMapEntry{code: namedKeys[string(r)]}, true
	}
	if base, ok := shiftedChars[r]; ok {
		return keyMapEntry{code: namedKeys[base], shift: true}, true
	}
	switch r {
	case ' ':
		return keyMapEntry{code: 57}, true
	case '\n', '\r':
		return keyMapEntry{code: 28}, true
	case '\t':
		return keyMapEntry{code: 15}, true
	default:
		if c, ok := namedKeys[string(r)]; ok {
			return keyMapEntry{code: c}, true
		}
	}
	return keyMapEntry{}, false
}

type UInputDevice struct {
	mu     sync.Mutex
	file   *os.File
	dryRun bool
}

func ioctl(fd, req, arg uintptr) error {
	_, _, errno := syscall.Syscall(syscall.SYS_IOCTL, fd, req, arg)
	if errno != 0 {
		return errno
	}
	return nil
}

func newUInputDevice(dryRun bool) (*UInputDevice, error) {
	if dryRun {
		return &UInputDevice{dryRun: true}, nil
	}
	f, err := os.OpenFile("/dev/uinput", os.O_WRONLY|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, fmt.Errorf("cannot open /dev/uinput (%w). Run ./setup-fedora45.sh or use --dry-run", err)
	}
	fd := f.Fd()
	if err := ioctl(fd, uiSetEvBit, evKey); err != nil {
		f.Close()
		return nil, err
	}
	if err := ioctl(fd, uiSetEvBit, evRel); err != nil {
		f.Close()
		return nil, err
	}
	if err := ioctl(fd, uiSetEvBit, evSyn); err != nil {
		f.Close()
		return nil, err
	}
	// Register keyboard keys + mouse buttons
	for code := uintptr(1); code <= 248; code++ {
		_ = ioctl(fd, uiSetKeyBit, code)
	}
	for _, btn := range []uintptr{btnLeft, btnRight, btnMiddle} {
		_ = ioctl(fd, uiSetKeyBit, btn)
	}
	for _, rel := range []uintptr{relX, relY, relWheel, relHWheel} {
		_ = ioctl(fd, uiSetRelBit, rel)
	}
	var setup uinputSetup
	setup.id = inputID{bustype: busVirtual, vendor: 0x1d6b, product: 0x0a1d, version: 1}
	copy(setup.name[:], "AirDeck Virtual HID")
	if err := ioctl(fd, uiDevSetup, uintptr(unsafe.Pointer(&setup))); err != nil {
		f.Close()
		return nil, err
	}
	if err := ioctl(fd, uiDevCreate, 0); err != nil {
		f.Close()
		return nil, err
	}
	time.Sleep(120 * time.Millisecond)
	return &UInputDevice{file: f}, nil
}

func (d *UInputDevice) emit(typ, code uint16, value int32) {
	if d.dryRun || d.file == nil {
		return
	}
	var ev inputEvent
	ev.typ = typ
	ev.code = code
	ev.value = value
	buf := (*[24]byte)(unsafe.Pointer(&ev))[:]
	_, _ = d.file.Write(buf)
}

func (d *UInputDevice) sync() {
	d.emit(evSyn, synReport, 0)
}

func (d *UInputDevice) TapKey(code uint16, shift bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if shift {
		d.emit(evKey, namedKeys["lshift"], 1)
		d.sync()
	}
	d.emit(evKey, code, 1)
	d.sync()
	d.emit(evKey, code, 0)
	d.sync()
	if shift {
		d.emit(evKey, namedKeys["lshift"], 0)
		d.sync()
	}
}

func (d *UInputDevice) KeyState(code uint16, down bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	val := int32(0)
	if down {
		val = 1
	}
	d.emit(evKey, code, val)
	d.sync()
}

func (d *UInputDevice) Hotkey(codes []uint16) {
	d.mu.Lock()
	defer d.mu.Unlock()
	for _, c := range codes {
		d.emit(evKey, c, 1)
		d.sync()
		time.Sleep(4 * time.Millisecond)
	}
	for i := len(codes) - 1; i >= 0; i-- {
		d.emit(evKey, codes[i], 0)
		d.sync()
		time.Sleep(3 * time.Millisecond)
	}
}

func (d *UInputDevice) TypeText(s string) {
	for _, r := range s {
		if entry, ok := charToKey(r); ok {
			d.TapKey(entry.code, entry.shift)
			time.Sleep(3 * time.Millisecond)
		}
	}
}

func (d *UInputDevice) MoveMouse(dx, dy int32) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if dx != 0 {
		d.emit(evRel, relX, dx)
	}
	if dy != 0 {
		d.emit(evRel, relY, dy)
	}
	d.sync()
}

func (d *UInputDevice) Scroll(dx, dy int32) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if dy != 0 {
		d.emit(evRel, relWheel, dy)
	}
	if dx != 0 {
		d.emit(evRel, relHWheel, dx)
	}
	d.sync()
}

func (d *UInputDevice) Click(button, action string) {
	var code uint16 = btnLeft
	switch strings.ToLower(button) {
	case "right":
		code = btnRight
	case "middle":
		code = btnMiddle
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	switch action {
	case "down":
		d.emit(evKey, code, 1)
		d.sync()
	case "up":
		d.emit(evKey, code, 0)
		d.sync()
	case "double":
		for i := 0; i < 2; i++ {
			d.emit(evKey, code, 1)
			d.sync()
			d.emit(evKey, code, 0)
			d.sync()
			time.Sleep(45 * time.Millisecond)
		}
	default:
		d.emit(evKey, code, 1)
		d.sync()
		d.emit(evKey, code, 0)
		d.sync()
	}
}

func (d *UInputDevice) Close() {
	if d.file != nil {
		_ = ioctl(d.file.Fd(), uiDevDestroy, 0)
		_ = d.file.Close()
		d.file = nil
	}
}

// PipeWire virtual microphone sink writer
type PipeWireMic struct {
	mu     sync.Mutex
	cmd    *exec.Cmd
	stdin  io.WriteCloser
	target string
	dryRun bool
}

func newPipeWireMic(target string, dryRun bool) *PipeWireMic {
	return &PipeWireMic{target: target, dryRun: dryRun}
}

func (m *PipeWireMic) startIfNeeded() {
	if m.dryRun || m.stdin != nil {
		return
	}
	path, err := exec.LookPath("pw-cat")
	if err != nil {
		return
	}
	args := []string{"--playback", "--raw", "--format", "s16", "--rate", "16000", "--channels", "1"}
	if m.target != "" {
		args = append(args, "--target", m.target)
	}
	args = append(args, "-")
	cmd := exec.Command(path, args...)
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return
	}
	if err := cmd.Start(); err != nil {
		_ = stdin.Close()
		return
	}
	m.cmd = cmd
	m.stdin = stdin
	log.Printf("[MIC] PipeWire stream active (target=%q)", m.target)
}

func (m *PipeWireMic) WritePCM(pcm []byte) {
	if len(pcm) == 0 || m.dryRun {
		return
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	m.startIfNeeded()
	if m.stdin != nil {
		if _, err := m.stdin.Write(pcm); err != nil {
			_ = m.stdin.Close()
			m.stdin = nil
			if m.cmd != nil {
				_ = m.cmd.Process.Kill()
				m.cmd = nil
			}
		}
	}
}

func (m *PipeWireMic) Close() {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.stdin != nil {
		_ = m.stdin.Close()
		m.stdin = nil
	}
	if m.cmd != nil {
		_ = m.cmd.Process.Kill()
		_ = m.cmd.Wait()
		m.cmd = nil
	}
}

type Packet struct {
	Type   string   `json:"type"`
	Key    string   `json:"key,omitempty"`
	Keys   []string `json:"keys,omitempty"`
	Text   string   `json:"text,omitempty"`
	Action string   `json:"action,omitempty"`
	Label  string   `json:"label,omitempty"`
	Button string   `json:"button,omitempty"`
	Dx     float64  `json:"dx,omitempty"`
	Dy     float64  `json:"dy,omitempty"`
	Active bool     `json:"active,omitempty"`
	Seq    string   `json:"seq,omitempty"`
	T      int64    `json:"t,omitempty"`
}

func parseCombo(keys []string) []uint16 {
	var codes []uint16
	for _, k := range keys {
		name := strings.ToLower(strings.TrimSpace(k))
		if name == "" {
			continue
		}
		if code, ok := namedKeys[name]; ok {
			codes = append(codes, code)
		}
	}
	return codes
}

func localIPs() []string {
	seen := map[string]bool{}
	ifaces, _ := net.Interfaces()
	for _, iface := range ifaces {
		if iface.Flags&net.FlagUp == 0 || iface.Flags&net.FlagLoopback != 0 {
			continue
		}
		addrs, _ := iface.Addrs()
		for _, addr := range addrs {
			if ipNet, ok := addr.(*net.IPNet); ok {
				ip := ipNet.IP.To4()
				if ip != nil && !ip.IsLoopback() {
					seen[ip.String()] = true
				}
			}
		}
	}
	out := make([]string, 0, len(seen))
	for ip := range seen {
		out = append(out, ip)
	}
	sort.Strings(out)
	if len(out) == 0 {
		out = []string{"127.0.0.1"}
	}
	return out
}

func handleControlConn(conn net.Conn, hid *UInputDevice, mic *PipeWireMic) {
	defer conn.Close()
	remote := conn.RemoteAddr().String()
	log.Printf("[LINK] Phone connected: %s", remote)
	_ = json.NewEncoder(conn).Encode(map[string]any{
		"type": "welcome",
		"host": "fedora-45",
		"hid":  !hid.dryRun,
	})

	scanner := bufio.NewScanner(conn)
	scanner.Buffer(make([]byte, 0, 64*1024), 256*1024)
	for scanner.Scan() {
		var p Packet
		if err := json.Unmarshal(scanner.Bytes(), &p); err != nil {
			continue
		}
		switch p.Type {
		case "ping":
			_ = json.NewEncoder(conn).Encode(map[string]any{"type": "pong", "t": p.T})
		case "key":
			k := strings.ToLower(p.Key)
			if len([]rune(p.Key)) == 1 && (p.Action == "" || p.Action == "tap") {
				r := []rune(p.Key)[0]
				if entry, ok := charToKey(r); ok {
					hid.TapKey(entry.code, entry.shift)
					if hid.dryRun {
						log.Printf("[KEY] %q", p.Key)
					}
					continue
				}
			}
			if code, ok := namedKeys[k]; ok {
				switch p.Action {
				case "down":
					hid.KeyState(code, true)
				case "up":
					hid.KeyState(code, false)
				default:
					hid.TapKey(code, false)
				}
				if hid.dryRun {
					log.Printf("[KEY] %s (%s)", k, p.Action)
				}
			}
		case "shortcut":
			raw := p.Keys
			if len(raw) == 0 && p.Key != "" {
				raw = strings.Split(p.Key, "+")
			}
			codes := parseCombo(raw)
			if len(codes) > 0 {
				hid.Hotkey(codes)
			}
			log.Printf("[SHORTCUT] %s -> %v", p.Label, raw)
		case "text":
			hid.TypeText(p.Text)
			log.Printf("[TEXT] %q", p.Text)
		case "mouse_move":
			hid.MoveMouse(int32(p.Dx), int32(p.Dy))
		case "mouse_click":
			hid.Click(p.Button, p.Action)
			if hid.dryRun {
				log.Printf("[MOUSE] %s %s", p.Button, p.Action)
			}
		case "mouse_scroll":
			hid.Scroll(int32(p.Dx), int32(p.Dy))
		case "mic_state":
			log.Printf("[MIC] active=%v", p.Active)
			if !p.Active {
				mic.Close()
			}
		}
	}
	log.Printf("[LINK] Phone disconnected: %s", remote)
}

func runAudioUDP(port int, mic *PipeWireMic) {
	addr := &net.UDPAddr{IP: net.IPv4zero, Port: port}
	conn, err := net.ListenUDP("udp4", addr)
	if err != nil {
		log.Printf("[MIC] UDP port %d unavailable: %v", port, err)
		return
	}
	defer conn.Close()
	buf := make([]byte, 8192)
	var packets uint64
	for {
		n, _, err := conn.ReadFromUDP(buf)
		if err != nil || n < 2 {
			continue
		}
		pcm := buf[:n]
		// Ensure 16-bit alignment
		if len(pcm)%2 == 1 {
			pcm = pcm[:len(pcm)-1]
		}
		packets++
		if packets%100 == 1 && mic.dryRun {
			sample := int16(binary.LittleEndian.Uint16(pcm[:2]))
			log.Printf("[MIC] UDP audio packet #%d (%d bytes, s0=%d)", packets, n, sample)
		}
		mic.WritePCM(pcm)
	}
}

func main() {
	ctrlPort := flag.Int("port", 9765, "TCP control port (keyboard, mouse, shortcuts)")
	audioPort := flag.Int("audio-port", 9766, "UDP raw 16kHz mono PCM mic port")
	micTarget := flag.String("mic-target", "AirDeck_Mic_Sink", "PipeWire sink name for virtual mic")
	dryRun := flag.Bool("dry-run", false, "Log input instead of writing to /dev/uinput")
	flag.Parse()

	hid, err := newUInputDevice(*dryRun)
	if err != nil {
		log.Printf("[WARN] %v", err)
		log.Printf("[WARN] Falling back to --dry-run mode.")
		hid, _ = newUInputDevice(true)
	}
	defer hid.Close()

	mic := newPipeWireMic(*micTarget, hid.dryRun)
	defer mic.Close()

	go runAudioUDP(*audioPort, mic)

	ln, err := net.Listen("tcp4", fmt.Sprintf("0.0.0.0:%d", *ctrlPort))
	if err != nil {
		log.Fatalf("Failed to listen on TCP :%d: %v", *ctrlPort, err)
	}
	defer ln.Close()

	fmt.Println("===================================================")
	fmt.Println("  AirDeck Native PC Daemon (Fedora 45 / Wayland)")
	fmt.Println("===================================================")
	fmt.Printf("  Input backend : %s\n", map[bool]string{true: "DRY-RUN (no /dev/uinput)", false: "Linux /dev/uinput (Wayland + X11)"}[hid.dryRun])
	fmt.Printf("  Control TCP   : port %d\n", *ctrlPort)
	fmt.Printf("  Audio UDP     : port %d (16 kHz s16le mono -> %s)\n", *audioPort, *micTarget)
	fmt.Println("  Enter one of these IPs inside the AirDeck Android app:")
	for _, ip := range localIPs() {
		fmt.Printf("    -> %s\n", ip)
	}
	fmt.Println("===================================================")

	// Clean shutdown on Ctrl+C / SIGTERM
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	go func() {
		<-sigCh
		_ = ln.Close()
	}()

	for {
		conn, err := ln.Accept()
		if err != nil {
			break
		}
		go handleControlConn(conn, hid, mic)
	}
	fmt.Println("\n[STOPPED] AirDeck PC Daemon exited.")
}
