/* AirDeck — Redmi 14C 5G Offline Controller Prototype (Phase 1)
 * Matches the hand-drawn sketch:
 *   - Top-left gear ("setting to change shortcut")
 *   - 5 ergonomic arc circles ("finger patterning shortcuts")
 *   - 3 square pads ("shortcuts layer 2")
 *   - Bottom center bar ("typing bar for Alphabetic and no.")
 * Zero external dependencies so it works 100% offline.
 */

(function () {
  "use strict";

  const STORAGE_KEY = "airdeck_redmi14c_v1";

  const LAYER_NAMES = {
    1: "General",
    2: "Coding",
    3: "Media",
  };

  // Exact normalized coordinates matching the user's hand-drawn sketch
  const DEFAULT_LAYOUT = [
    // 5 Finger Patterning Arc Circles
    {
      id: "finger-1",
      slot: "1",
      shape: "dual-ring",
      x: 21.5,
      y: 59,
      size: 18.5,
      accent: "emerald",
      layers: {
        1: { label: "MIC", sub: "PTT / Hold", type: "mic_open", combo: "MIC" },
        2: { label: "MIC", sub: "Voice Cmd", type: "mic_open", combo: "MIC" },
        3: { label: "MUTE", sub: "Audio", type: "shortcut", combo: "mute" },
      },
    },
    {
      id: "finger-2",
      slot: "2",
      shape: "circle",
      x: 36.5,
      y: 35,
      size: 14.5,
      accent: "cyan",
      layers: {
        1: { label: "COPY", sub: "Ctrl+C", type: "shortcut", combo: "ctrl+c" },
        2: { label: "RUN", sub: "F5", type: "shortcut", combo: "f5" },
        3: { label: "PREV", sub: "Track", type: "shortcut", combo: "prev" },
      },
    },
    {
      id: "finger-3",
      slot: "3",
      shape: "circle",
      x: 50,
      y: 28,
      size: 14.5,
      accent: "cyan",
      layers: {
        1: { label: "PASTE", sub: "Ctrl+V", type: "shortcut", combo: "ctrl+v" },
        2: { label: "SAVE", sub: "Ctrl+S", type: "shortcut", combo: "ctrl+s" },
        3: { label: "PLAY", sub: "Pause", type: "shortcut", combo: "playpause" },
      },
    },
    {
      id: "finger-4",
      slot: "4",
      shape: "circle",
      x: 63.5,
      y: 37,
      size: 14.5,
      accent: "cyan",
      layers: {
        1: { label: "UNDO", sub: "Ctrl+Z", type: "shortcut", combo: "ctrl+z" },
        2: { label: "FIND", sub: "Ctrl+F", type: "shortcut", combo: "ctrl+f" },
        3: { label: "NEXT", sub: "Track", type: "shortcut", combo: "next" },
      },
    },
    {
      id: "finger-5",
      slot: "5",
      shape: "circle",
      x: 78,
      y: 47,
      size: 14,
      accent: "amber",
      layers: {
        1: { label: "ENTER", sub: "Confirm", type: "shortcut", combo: "enter" },
        2: { label: "CMNT", sub: "Ctrl+/", type: "shortcut", combo: "ctrl+/" },
        3: { label: "VOL+", sub: "Loud", type: "shortcut", combo: "volup" },
      },
    },
    // 3 Square Pads — "shortcuts layer 2"
    {
      id: "pad-1",
      slot: "S1",
      shape: "square",
      x: 41.5,
      y: 62,
      size: 11.8,
      accent: "amber",
      layers: {
        1: { label: "LAYER", sub: "L1 → L2", type: "layer", combo: "next" },
        2: { label: "LAYER", sub: "L2 → L3", type: "layer", combo: "next" },
        3: { label: "LAYER", sub: "L3 → L1", type: "layer", combo: "next" },
      },
    },
    {
      id: "pad-2",
      slot: "S2",
      shape: "square",
      x: 59,
      y: 62,
      size: 11.8,
      accent: "cyan",
      layers: {
        1: { label: "MOUSE", sub: "Trackpad", type: "mouse_open", combo: "MOUSE" },
        2: { label: "TERM", sub: "Ctrl+`", type: "shortcut", combo: "ctrl+`" },
        3: { label: "FULL", sub: "F11", type: "shortcut", combo: "f11" },
      },
    },
    {
      id: "pad-3",
      slot: "S3",
      shape: "square",
      x: 78,
      y: 73.5,
      size: 11.2,
      accent: "slate",
      layers: {
        1: { label: "APPS", sub: "Alt+Tab", type: "shortcut", combo: "alt+tab" },
        2: { label: "CMD", sub: "Ctrl+Shift+P", type: "shortcut", combo: "ctrl+shift+p" },
        3: { label: "VOL-", sub: "Quiet", type: "shortcut", combo: "voldown" },
      },
    },
    // Bottom center Typing Bar — "typing bar for Alphabetic and no."
    {
      id: "typing-bar",
      slot: "KB",
      shape: "bar",
      x: 48.5,
      y: 86.5,
      size: 32,
      accent: "cyan",
      layers: {
        1: { label: "TYPING BAR", sub: "A–Z · 0–9 · Symbols", type: "typing_open", combo: "KB" },
        2: { label: "TYPING BAR", sub: "Code & Symbols", type: "typing_open", combo: "KB" },
        3: { label: "SEARCH BAR", sub: "Type to PC", type: "typing_open", combo: "KB" },
      },
    },
  ];

  const DEFAULT_PATTERNS = [
    { seq: "2-3", label: "Select All", combo: "ctrl+a" },
    { seq: "3-4", label: "Redo", combo: "ctrl+y" },
    { seq: "2-3-4", label: "Reopen Tab", combo: "ctrl+shift+t" },
    { seq: "1-2", label: "Screenshot", combo: "win+shift+s" },
    { seq: "4-5", label: "Close Tab", combo: "ctrl+w" },
    { seq: "1-5", label: "Show Desktop", combo: "win+d" },
  ];

  const KEYBOARD_ROWS = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "BKSP"],
    ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
    ["a", "s", "d", "f", "g", "h", "j", "k", "l", "ENTER"],
    ["SHIFT", "z", "x", "c", "v", "b", "n", "m", ".", "ESC"],
    ["CTRL", "ALT", "WIN", "SPACE", "TAB", "LEFT", "UP", "DOWN", "RIGHT"],
  ];

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function loadState() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (saved && Array.isArray(saved.nodes)) {
        return saved;
      }
    } catch (_) {}
    return {
      nodes: clone(DEFAULT_LAYOUT),
      patterns: clone(DEFAULT_PATTERNS),
      theme: "blueprint",
      layer: 1,
      patternEnabled: true,
      wsUrl: inferDefaultWsUrl(),
    };
  }

  function inferDefaultWsUrl() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const host = location.hostname || "192.168.43.100";
    return `${proto}//${host}:8766`;
  }

  const state = loadState();
  let arrangeMode = false;
  let selectedId = state.nodes[0].id;
  let ws = null;
  let wsConnected = false;
  let micActive = false;
  let micStream = null;
  let audioCtx = null;
  let micRaf = 0;
  let simPhase = 0;
  let toastTimer = null;
  let mods = { shift: false, ctrl: false, alt: false, win: false };
  let pcCursor = { x: 50, y: 50 };
  let pcText = "";

  // DOM refs
  const $ = (id) => document.getElementById(id);
  const phoneScreen = $("phoneScreen");
  const keysCanvas = $("keysCanvas");
  const patternLine = $("patternLine");
  const screenToast = $("screenToast");
  const hudLayer = $("hudLayer");
  const hudMicChip = $("hudMicChip");
  const hudMicText = $("hudMicText");
  const connBadge = $("connBadge");
  const connLabel = $("connLabel");
  const eventLog = $("eventLog");
  const pcTyped = $("pcTyped");
  const pcCursorEl = $("pcCursor");
  const pcActiveBadge = $("pcActiveBadge");
  const metricLayer = $("metricLayer");
  const metricMic = $("metricMic");
  const metricLink = $("metricLink");
  const settingsDrawer = $("settingsDrawer");

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (_) {}
  }

  function toast(msg) {
    screenToast.textContent = msg;
    screenToast.classList.add("is-shown");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => screenToast.classList.remove("is-shown"), 1350);
  }

  function vibrate(ms = 14) {
    if (navigator.vibrate) navigator.vibrate(ms);
  }

  function logEvent(label, detail) {
    pcActiveBadge.textContent = label.slice(0, 14).toUpperCase();
    const li = document.createElement("li");
    const left = document.createElement("span");
    left.textContent = label;
    const right = document.createElement("span");
    right.textContent = detail;
    li.append(left, right);
    eventLog.prepend(li);
    while (eventLog.children.length > 18) eventLog.removeChild(eventLog.lastChild);
  }

  function appendPcText(str) {
    if (str === "\b") {
      pcText = pcText.slice(0, -1);
    } else {
      pcText = (pcText + str).slice(-140);
    }
    pcTyped.textContent = pcText || "Ready for input…";
  }

  function sendBridge(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  // Theme handling
  function applyTheme(theme) {
    state.theme = theme === "futuristic" ? "futuristic" : "blueprint";
    document.body.classList.toggle("theme-blueprint", state.theme === "blueprint");
    document.body.classList.toggle("theme-futuristic", state.theme === "futuristic");
    $("btnThemeBlueprint").classList.toggle("is-active", state.theme === "blueprint");
    $("btnThemeFuturistic").classList.toggle("is-active", state.theme === "futuristic");
    saveState();
  }

  function setLayer(layerNum) {
    state.layer = ((layerNum - 1 + 3) % 3) + 1;
    const text = `L${state.layer} · ${LAYER_NAMES[state.layer]}`;
    hudLayer.textContent = text;
    metricLayer.textContent = `L${state.layer}`;
    toast(`Layer ${state.layer}: ${LAYER_NAMES[state.layer]}`);
    logEvent(`Layer ${state.layer}`, LAYER_NAMES[state.layer]);
    renderKeys();
    syncEditorFields();
    saveState();
  }

  function triggerAction(action, sourceLabel) {
    vibrate(14);
    if (action.type === "shortcut") {
      const keys = action.combo.split("+").map((k) => k.trim()).filter(Boolean);
      sendBridge({ type: "shortcut", keys, label: action.label });
      toast(`${action.label} (${action.combo})`);
      logEvent(action.label, action.combo.toUpperCase());
    } else if (action.type === "text") {
      sendBridge({ type: "text", text: action.combo });
      appendPcText(action.combo);
      toast(`Typed: ${action.combo}`);
      logEvent("Text", action.combo);
    } else if (action.type === "layer") {
      setLayer(state.layer + 1);
    } else if (action.type === "mouse_open") {
      openSheet("mouseSheet");
      logEvent("Trackpad", "Opened");
    } else if (action.type === "mic_open") {
      openSheet("micSheet");
      logEvent("Microphone", "Panel");
    } else if (action.type === "typing_open") {
      openSheet("typingSheet");
      logEvent("Typing Bar", "Opened");
    } else if (action.type === "mouse_click") {
      const btn = action.combo === "right" ? "right" : action.combo === "middle" ? "middle" : "left";
      sendBridge({ type: "mouse_click", button: btn, action: "click" });
      toast(`${btn.toUpperCase()} CLICK`);
      logEvent("Mouse Click", btn);
    } else if (sourceLabel) {
      toast(sourceLabel);
    }
  }

  function renderKeys() {
    keysCanvas.innerHTML = "";
    const select = $("editKeySelect");
    select.innerHTML = "";

    for (const node of state.nodes) {
      const cfg = node.layers[state.layer] || node.layers[1];
      const opt = document.createElement("option");
      opt.value = node.id;
      opt.textContent = `[${node.slot}] ${cfg.label} (${node.shape})`;
      if (node.id === selectedId) opt.selected = true;
      select.appendChild(opt);

      const el = document.createElement("button");
      el.type = "button";
      el.className = `ctrl-node shape-${node.shape}`;
      el.dataset.id = node.id;
      el.dataset.slot = node.slot;
      el.dataset.accent = node.accent || "cyan";
      el.style.left = `${node.x}%`;
      el.style.top = `${node.y}%`;
      el.style.width = `${node.size}%`;

      if (node.id === selectedId && arrangeMode) el.classList.add("is-selected");
      if (cfg.type === "mic_open" && micActive) el.classList.add("is-mic-live");

      const idx = document.createElement("span");
      idx.className = "node-idx";
      idx.textContent = node.slot;
      const lbl = document.createElement("span");
      lbl.className = "node-label";
      lbl.textContent = cfg.label;
      const sub = document.createElement("span");
      sub.className = "node-sub";
      sub.textContent = cfg.sub || cfg.combo;
      el.append(idx, lbl, sub);

      el.addEventListener("pointerdown", (ev) => onNodePointerDown(ev, node, el));
      keysCanvas.appendChild(el);
    }
  }

  // Drag-to-rearrange OR Pattern-chord swipe OR normal tap
  let dragState = null;
  let patternState = null;

  function onNodePointerDown(ev, node, el) {
    ev.stopPropagation();
    selectedId = node.id;
    syncEditorFields();

    if (arrangeMode) {
      ev.preventDefault();
      const rect = phoneScreen.getBoundingClientRect();
      dragState = { node, el, rect, moved: false, startX: ev.clientX, startY: ev.clientY };
      keysCanvas.querySelectorAll(".ctrl-node").forEach((n) => n.classList.remove("is-selected"));
      el.classList.add("is-selected");
      window.addEventListener("pointermove", onArrangeMove);
      window.addEventListener("pointerup", onArrangeEnd, { once: true });
      return;
    }

    el.classList.add("is-pressed");

    // Start finger-patterning chord if touching one of the 5 arc circles
    if (state.patternEnabled && (node.shape === "circle" || node.shape === "dual-ring")) {
      patternState = {
        nodes: [node],
        ids: [node.id],
        pointerId: ev.pointerId,
      };
      el.classList.add("is-pat-active");
      updatePatternSvg();
      window.addEventListener("pointermove", onPatternMove);
      window.addEventListener("pointerup", onPatternEnd, { once: true });
    } else {
      window.addEventListener(
        "pointerup",
        () => {
          el.classList.remove("is-pressed");
          const cfg = node.layers[state.layer] || node.layers[1];
          triggerAction(cfg);
        },
        { once: true }
      );
    }
  }

  function onArrangeMove(ev) {
    if (!dragState) return;
    const { node, el, rect, startX, startY } = dragState;
    if (Math.hypot(ev.clientX - startX, ev.clientY - startY) > 4) dragState.moved = true;
    const xPct = Math.max(6, Math.min(94, ((ev.clientX - rect.left) / rect.width) * 100));
    const yPct = Math.max(12, Math.min(90, ((ev.clientY - rect.top) / rect.height) * 100));
    node.x = Math.round(xPct * 2) / 2;
    node.y = Math.round(yPct * 2) / 2;
    el.style.left = `${node.x}%`;
    el.style.top = `${node.y}%`;
    syncPositionSliders(node);
  }

  function onArrangeEnd() {
    window.removeEventListener("pointermove", onArrangeMove);
    if (dragState) {
      if (!dragState.moved) {
        openSettings("key");
      } else {
        toast(`Moved ${dragState.node.slot} → ${dragState.node.x}%, ${dragState.node.y}%`);
        logEvent("Key Moved", `${dragState.node.slot} (${dragState.node.x}%, ${dragState.node.y}%)`);
      }
      saveState();
      dragState = null;
    }
  }

  function onPatternMove(ev) {
    if (!patternState) return;
    const target = document.elementFromPoint(ev.clientX, ev.clientY);
    const btn = target && target.closest(".ctrl-node");
    if (!btn) return;
    const id = btn.dataset.id;
    const node = state.nodes.find((n) => n.id === id);
    if (!node || !(node.shape === "circle" || node.shape === "dual-ring")) return;
    if (!patternState.ids.includes(id)) {
      patternState.ids.push(id);
      patternState.nodes.push(node);
      btn.classList.add("is-pat-active");
      vibrate(8);
      updatePatternSvg();
    }
  }

  function updatePatternSvg() {
    if (!patternState || patternState.nodes.length < 2) {
      patternLine.setAttribute("points", "");
      return;
    }
    const pts = patternState.nodes
      .map((n) => `${(n.x / 100) * 1000},${(n.y / 100) * 452}`)
      .join(" ");
    patternLine.setAttribute("points", pts);
  }

  function onPatternEnd() {
    window.removeEventListener("pointermove", onPatternMove);
    keysCanvas.querySelectorAll(".ctrl-node").forEach((n) => {
      n.classList.remove("is-pressed", "is-pat-active");
    });
    patternLine.setAttribute("points", "");
    if (!patternState) return;
    const nodes = patternState.nodes;
    patternState = null;

    if (nodes.length === 1) {
      const cfg = nodes[0].layers[state.layer] || nodes[0].layers[1];
      triggerAction(cfg);
      return;
    }

    const seq = nodes.map((n) => n.slot).join("-");
    const rev = [...nodes].reverse().map((n) => n.slot).join("-");
    const match = state.patterns.find((p) => p.seq === seq || p.seq === rev);
    if (match) {
      sendBridge({ type: "shortcut", keys: match.combo.split("+"), label: match.label });
      toast(`PATTERN ${seq} → ${match.label} (${match.combo})`);
      logEvent(`Pattern ${seq}`, `${match.label} · ${match.combo}`);
    } else {
      toast(`Pattern ${seq} (unmapped — set in Settings)`);
      logEvent(`Pattern ${seq}`, "Unmapped");
    }
  }

  // Sheets (Typing / Mouse / Mic)
  function openSheet(id) {
    ["typingSheet", "mouseSheet", "micSheet"].forEach((sid) => {
      $(sid).hidden = sid !== id;
    });
    if (id === "micSheet") startMicMeter();
  }
  function closeAllSheets() {
    ["typingSheet", "mouseSheet", "micSheet"].forEach((sid) => {
      $(sid).hidden = true;
    });
  }

  // Build Alphabetic + Numbers Keyboard
  function buildKeyboard() {
    const grid = $("keyboardGrid");
    grid.innerHTML = "";
    for (const row of KEYBOARD_ROWS) {
      const rEl = document.createElement("div");
      rEl.className = "kb-row";
      for (const k of row) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "kb-key";
        btn.textContent = k === "BKSP" ? "⌫" : k === "SPACE" ? "SPACE" : k.toUpperCase();
        if (["BKSP", "ENTER", "SHIFT", "ESC"].includes(k)) btn.classList.add("is-wide");
        if (k === "SPACE") btn.classList.add("is-space");
        if (["SHIFT", "CTRL", "ALT", "WIN"].includes(k)) {
          btn.classList.add("is-mod");
          btn.dataset.mod = k.toLowerCase();
        }
        btn.addEventListener("click", () => onVirtualKey(k, btn));
        rEl.appendChild(btn);
      }
      grid.appendChild(rEl);
    }
  }

  function onVirtualKey(k, btn) {
    vibrate(8);
    const low = k.toLowerCase();
    if (["shift", "ctrl", "alt", "win"].includes(low)) {
      mods[low] = !mods[low];
      btn.classList.toggle("is-on", mods[low]);
      return;
    }

    const activeMods = Object.keys(mods).filter((m) => mods[m] && m !== "shift");
    if (activeMods.length > 0 && k.length === 1) {
      const combo = [...activeMods, low];
      sendBridge({ type: "shortcut", keys: combo, label: combo.join("+") });
      logEvent("Hotkey", combo.join("+").toUpperCase());
      mods.ctrl = mods.alt = mods.win = false;
      document.querySelectorAll(".kb-key.is-mod").forEach((el) => el.classList.remove("is-on"));
      return;
    }

    if (k === "BKSP") {
      sendBridge({ type: "key", key: "backspace", action: "tap" });
      appendPcText("\b");
    } else if (k === "SPACE") {
      sendBridge({ type: "key", key: "space", action: "tap" });
      appendPcText(" ");
    } else if (k === "ENTER") {
      sendBridge({ type: "key", key: "enter", action: "tap" });
      appendPcText(" ↵ ");
      logEvent("Key", "ENTER");
    } else if (["ESC", "TAB", "LEFT", "RIGHT", "UP", "DOWN"].includes(k)) {
      sendBridge({ type: "key", key: low, action: "tap" });
      logEvent("Key", k);
    } else {
      const ch = mods.shift ? k.toUpperCase() : k;
      sendBridge({ type: "key", key: ch, action: "tap" });
      appendPcText(ch);
      if (mods.shift) {
        mods.shift = false;
        const sh = document.querySelector('.kb-key[data-mod="shift"]');
        if (sh) sh.classList.remove("is-on");
      }
    }
  }

  // Trackpad & Scroll
  function initTrackpad() {
    const pad = $("trackpad");
    const cursor = $("trackpadCursor");
    const strip = $("scrollStrip");
    let last = null;
    let moved = false;

    pad.addEventListener("pointerdown", (ev) => {
      pad.setPointerCapture(ev.pointerId);
      pad.classList.add("is-active");
      last = { x: ev.clientX, y: ev.clientY };
      moved = false;
      updatePadDot(ev);
    });
    pad.addEventListener("pointermove", (ev) => {
      if (!last) return;
      const dx = (ev.clientX - last.x) * 1.9;
      const dy = (ev.clientY - last.y) * 1.9;
      if (Math.abs(dx) > 1 || Math.abs(dy) > 1) moved = true;
      last = { x: ev.clientX, y: ev.clientY };
      pcCursor.x = Math.max(4, Math.min(96, pcCursor.x + dx * 0.25));
      pcCursor.y = Math.max(6, Math.min(94, pcCursor.y + dy * 0.35));
      pcCursorEl.style.left = `${pcCursor.x}%`;
      pcCursorEl.style.top = `${pcCursor.y}%`;
      sendBridge({ type: "mouse_move", dx: Math.round(dx), dy: Math.round(dy) });
      updatePadDot(ev);
    });
    pad.addEventListener("pointerup", () => {
      pad.classList.remove("is-active");
      if (last && !moved) {
        sendBridge({ type: "mouse_click", button: "left", action: "click" });
        logEvent("Trackpad", "Tap Click");
      }
      last = null;
    });

    function updatePadDot(ev) {
      const r = pad.getBoundingClientRect();
      cursor.style.left = `${ev.clientX - r.left}px`;
      cursor.style.top = `${ev.clientY - r.top}px`;
    }

    let scrollY = null;
    strip.addEventListener("pointerdown", (ev) => {
      strip.setPointerCapture(ev.pointerId);
      scrollY = ev.clientY;
    });
    strip.addEventListener("pointermove", (ev) => {
      if (scrollY === null) return;
      const delta = scrollY - ev.clientY;
      if (Math.abs(delta) > 8) {
        const amt = delta > 0 ? 120 : -120;
        sendBridge({ type: "mouse_scroll", dy: amt });
        logEvent("Scroll", amt > 0 ? "Up" : "Down");
        scrollY = ev.clientY;
      }
    });
    strip.addEventListener("pointerup", () => { scrollY = null; });

    $("btnMouseLeft").addEventListener("click", () => {
      sendBridge({ type: "mouse_click", button: "left", action: "click" });
      logEvent("Mouse", "Left Click");
    });
    $("btnMouseMiddle").addEventListener("click", () => {
      sendBridge({ type: "mouse_click", button: "middle", action: "click" });
      logEvent("Mouse", "Middle Click");
    });
    $("btnMouseRight").addEventListener("click", () => {
      sendBridge({ type: "mouse_click", button: "right", action: "click" });
      logEvent("Mouse", "Right Click");
    });
  }

  // Live Microphone Streaming (with graceful simulated waveform in demo mode)
  let analyser = null;
  let audioData = null;

  async function toggleMic() {
    if (micActive) {
      stopMic();
      return;
    }
    micActive = true;
    updateMicUi();
    sendBridge({ type: "mic_state", active: true });
    logEvent("Microphone", "ON");

    try {
      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        audioCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
        const src = audioCtx.createMediaStreamSource(micStream);
        analyser = audioCtx.createAnalyser();
        analyser.fftSize = 128;
        audioData = new Uint8Array(analyser.frequencyBinCount);
        src.connect(analyser);

        // Stream 16-bit mono PCM chunks to PC bridge when connected
        const proc = audioCtx.createScriptProcessor(2048, 1, 1);
        src.connect(proc);
        proc.connect(audioCtx.destination);
        proc.onaudioprocess = (e) => {
          if (!micActive || !wsConnected) return;
          const f32 = e.inputBuffer.getChannelData(0);
          const i16 = new Int16Array(f32.length);
          for (let i = 0; i < f32.length; i++) {
            const s = Math.max(-1, Math.min(1, f32[i]));
            i16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
          }
          const bytes = new Uint8Array(i16.buffer);
          let bin = "";
          for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
          sendBridge({ type: "audio_pcm", sample_rate: audioCtx.sampleRate, pcm_b64: btoa(bin) });
        };
        $("micNote").textContent = wsConnected
          ? "Live microphone audio streaming to PC Bridge!"
          : "Live mic captured locally (connect PC Bridge to route to PC virtual mic).";
      } else {
        $("micNote").textContent = "Simulated waveform active (real mic requires HTTPS or localhost/Android flag).";
      }
    } catch (_) {
      $("micNote").textContent = "Simulated waveform active (mic permission blocked in preview).";
    }
    startMicMeter();
  }

  function stopMic() {
    micActive = false;
    if (micStream) {
      micStream.getTracks().forEach((t) => t.stop());
      micStream = null;
    }
    if (audioCtx) {
      audioCtx.close().catch(() => {});
      audioCtx = null;
    }
    analyser = null;
    sendBridge({ type: "mic_state", active: false });
    logEvent("Microphone", "MUTED");
    updateMicUi();
  }

  function updateMicUi() {
    $("btnMicToggle").setAttribute("aria-pressed", String(micActive));
    $("micBigLabel").textContent = micActive ? "Live · Tap to Mute" : "Tap to Speak";
    hudMicChip.classList.toggle("is-live", micActive);
    hudMicText.textContent = micActive ? "MIC LIVE" : "MIC OFF";
    metricMic.textContent = micActive ? "Live" : "Muted";
    renderKeys();
  }

  function startMicMeter() {
    const canvas = $("micCanvas");
    const ctx = canvas.getContext("2d");
    cancelAnimationFrame(micRaf);
    function draw() {
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      const bars = 36;
      const step = w / bars;
      simPhase += 0.14;
      for (let i = 0; i < bars; i++) {
        let mag = 0.06;
        if (micActive) {
          if (analyser && audioData) {
            analyser.getByteFrequencyData(audioData);
            mag = Math.max(0.08, audioData[i % audioData.length] / 255);
          } else {
            mag = 0.18 + Math.abs(Math.sin(simPhase + i * 0.42)) * 0.65 * Math.abs(Math.cos(simPhase * 0.4 + i * 0.15));
          }
        }
        const bh = Math.max(4, mag * (h - 14));
        ctx.fillStyle = micActive ? "#10b981" : "#334155";
        ctx.fillRect(i * step + 2, (h - bh) / 2, step - 4, bh);
      }
      if (!$("micSheet").hidden || micActive) {
        micRaf = requestAnimationFrame(draw);
      }
    }
    draw();
  }

  function runDictation() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      toast("Voice-to-Text unsupported here — use Live Mic");
      logEvent("Dictation", "Unsupported browser");
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    toast("Listening… speak now");
    rec.onresult = (ev) => {
      const txt = ev.results[0][0].transcript;
      sendBridge({ type: "text", text: txt + " " });
      appendPcText(txt + " ");
      toast(`Dictated: ${txt.slice(0, 26)}`);
      logEvent("Dictated", txt.slice(0, 22));
    };
    rec.onerror = () => toast("Dictation error (check mic permission)");
    rec.start();
  }

  // WebSocket Connection to Offline PC Bridge
  function connectWs() {
    const url = $("wsUrlInput").value.trim() || inferDefaultWsUrl();
    state.wsUrl = url;
    saveState();
    try {
      if (ws) ws.close();
      ws = new WebSocket(url);
      ws.onopen = () => {
        wsConnected = true;
        connBadge.classList.add("is-live");
        connLabel.textContent = "PC Connected";
        metricLink.textContent = "Offline WS";
        toast("Connected to PC Bridge!");
        logEvent("Connected", url);
      };
      ws.onclose = () => {
        wsConnected = false;
        connBadge.classList.remove("is-live");
        connLabel.textContent = "Demo Mode";
        metricLink.textContent = "Local Demo";
      };
      ws.onerror = () => {
        toast("Bridge unreachable — staying in Demo Mode");
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "welcome") {
            logEvent("PC Bridge", msg.dry_run ? "Dry-Run" : "Live Control");
          }
        } catch (_) {}
      };
    } catch (_) {
      toast("Invalid WebSocket URL");
    }
  }

  // Settings Drawer
  function openSettings(tab = "key") {
    settingsDrawer.hidden = false;
    switchDrawerTab(tab);
    syncEditorFields();
    renderPatternList();
  }

  function switchDrawerTab(name) {
    document.querySelectorAll(".dtab").forEach((b) => b.classList.toggle("is-active", b.dataset.tab === name));
    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("is-active", p.dataset.pane === name));
  }

  function syncEditorFields() {
    const node = state.nodes.find((n) => n.id === selectedId) || state.nodes[0];
    if (!node) return;
    selectedId = node.id;
    const cfg = node.layers[state.layer] || node.layers[1];
    $("editKeySelect").value = node.id;
    $("editLabel").value = cfg.label;
    $("editSub").value = cfg.sub || "";
    $("editActionType").value = cfg.type;
    $("editCombo").value = cfg.combo || "";
    $("editSize").value = node.size;
    $("editSizeVal").textContent = node.size;
    $("editAccent").value = node.accent || "cyan";
    syncPositionSliders(node);
  }

  function syncPositionSliders(node) {
    $("editPosX").value = node.x;
    $("editPosXVal").textContent = node.x;
    $("editPosY").value = node.y;
    $("editPosYVal").textContent = node.y;
  }

  function renderPatternList() {
    const list = $("patternList");
    list.innerHTML = "";
    state.patterns.forEach((p, idx) => {
      const row = document.createElement("div");
      row.className = "pat-item";
      const left = document.createElement("div");
      left.innerHTML = `<strong>${p.label}</strong> <code>[${p.seq}] → ${p.combo}</code>`;
      const del = document.createElement("button");
      del.type = "button";
      del.className = "mini-btn is-close";
      del.textContent = "Remove";
      del.addEventListener("click", () => {
        state.patterns.splice(idx, 1);
        saveState();
        renderPatternList();
      });
      row.append(left, del);
      list.appendChild(row);
    });
  }

  function setArrangeMode(on) {
    arrangeMode = on;
    phoneScreen.classList.toggle("is-arranging", on);
    $("btnToggleArrange").setAttribute("aria-pressed", String(on));
    renderKeys();
    toast(on ? "Arrange Mode: Drag any key!" : "Layout Locked & Saved");
  }

  // Wire all events
  function bindEvents() {
    $("btnThemeBlueprint").addEventListener("click", () => applyTheme("blueprint"));
    $("btnThemeFuturistic").addEventListener("click", () => applyTheme("futuristic"));
    $("btnToggleArrange").addEventListener("click", () => setArrangeMode(!arrangeMode));
    $("btnDoneArrange").addEventListener("click", () => setArrangeMode(false));
    $("btnTogglePattern").addEventListener("click", () => {
      state.patternEnabled = !state.patternEnabled;
      $("btnTogglePattern").setAttribute("aria-pressed", String(state.patternEnabled));
      toast(state.patternEnabled ? "Pattern Chords ON" : "Pattern Chords OFF");
      saveState();
    });
    $("btnSettings").addEventListener("click", () => openSettings("key"));
    $("btnCloseSettings").addEventListener("click", () => { settingsDrawer.hidden = true; });
    $("btnDrawerArrange").addEventListener("click", () => {
      settingsDrawer.hidden = true;
      setArrangeMode(true);
    });

    $("hudMicChip").addEventListener("click", () => openSheet("micSheet"));
    $("hudMouseChip").addEventListener("click", () => openSheet("mouseSheet"));
    $("btnCloseTyping").addEventListener("click", closeAllSheets);
    $("btnCloseMouse").addEventListener("click", closeAllSheets);
    $("btnCloseMic").addEventListener("click", closeAllSheets);
    $("btnOpenMouseFromType").addEventListener("click", () => openSheet("mouseSheet"));
    $("btnOpenTypeFromMouse").addEventListener("click", () => openSheet("typingSheet"));

    $("btnSendText").addEventListener("click", () => {
      const val = $("liveTextInput").value;
      if (!val) return;
      sendBridge({ type: "text", text: val });
      appendPcText(val);
      logEvent("Text Sent", val.slice(0, 20));
      $("liveTextInput").value = "";
    });
    $("liveTextInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") $("btnSendText").click();
    });

    $("btnVoiceType").addEventListener("click", runDictation);
    $("btnMicDictate").addEventListener("click", runDictation);
    $("btnMicToggle").addEventListener("click", toggleMic);
    $("btnClearLog").addEventListener("click", () => {
      eventLog.innerHTML = "";
      pcText = "";
      pcTyped.textContent = "Cleared. Ready for input…";
    });

    document.querySelectorAll(".dtab").forEach((b) =>
      b.addEventListener("click", () => switchDrawerTab(b.dataset.tab))
    );

    $("editKeySelect").addEventListener("change", (e) => {
      selectedId = e.target.value;
      syncEditorFields();
      renderKeys();
    });

    ["editSize", "editPosX", "editPosY"].forEach((id) => {
      $(id).addEventListener("input", () => {
        const node = state.nodes.find((n) => n.id === selectedId);
        if (!node) return;
        node.size = Number($("editSize").value);
        node.x = Number($("editPosX").value);
        node.y = Number($("editPosY").value);
        $("editSizeVal").textContent = node.size;
        $("editPosXVal").textContent = node.x;
        $("editPosYVal").textContent = node.y;
        renderKeys();
      });
    });

    $("btnSaveKey").addEventListener("click", () => {
      const node = state.nodes.find((n) => n.id === selectedId);
      if (!node) return;
      node.accent = $("editAccent").value;
      node.layers[state.layer] = {
        label: $("editLabel").value.trim() || "KEY",
        sub: $("editSub").value.trim(),
        type: $("editActionType").value,
        combo: $("editCombo").value.trim(),
      };
      saveState();
      renderKeys();
      toast(`Saved ${node.slot}: ${node.layers[state.layer].label}`);
    });

    $("btnAddPattern").addEventListener("click", () => {
      const seq = $("newPatSeq").value.trim();
      const label = $("newPatLabel").value.trim();
      const combo = $("newPatCombo").value.trim();
      if (!seq || !label || !combo) return;
      state.patterns.push({ seq, label, combo });
      $("newPatSeq").value = "";
      $("newPatLabel").value = "";
      $("newPatCombo").value = "";
      saveState();
      renderPatternList();
      toast(`Added pattern ${seq}`);
    });

    $("wsUrlInput").value = state.wsUrl;
    $("btnConnectWs").addEventListener("click", connectWs);
    $("btnDisconnectWs").addEventListener("click", () => {
      if (ws) ws.close();
      wsConnected = false;
      connBadge.classList.remove("is-live");
      connLabel.textContent = "Demo Mode";
      metricLink.textContent = "Local Demo";
      toast("Switched to Demo Mode");
    });

    document.querySelectorAll("[data-layer-pick]").forEach((btn) =>
      btn.addEventListener("click", () => setLayer(Number(btn.dataset.layerPick)))
    );

    $("btnExportJson").addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(state, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "airdeck-redmi14c-layout.json";
      a.click();
      URL.revokeObjectURL(a.href);
    });
    $("btnImportJson").addEventListener("click", () => $("importFileInput").click());
    $("importFileInput").addEventListener("change", (ev) => {
      const file = ev.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const parsed = JSON.parse(String(reader.result));
          if (Array.isArray(parsed.nodes)) {
            state.nodes = parsed.nodes;
            if (Array.isArray(parsed.patterns)) state.patterns = parsed.patterns;
            saveState();
            renderKeys();
            renderPatternList();
            toast("Imported layout!");
          }
        } catch (_) {
          toast("Invalid JSON file");
        }
      };
      reader.readAsText(file);
    });

    $("btnResetLayout").addEventListener("click", () => {
      state.nodes = clone(DEFAULT_LAYOUT);
      state.patterns = clone(DEFAULT_PATTERNS);
      state.layer = 1;
      saveState();
      renderKeys();
      renderPatternList();
      syncEditorFields();
      toast("Reset to original sketch!");
    });
  }

  // Init
  applyTheme(state.theme);
  $("btnTogglePattern").setAttribute("aria-pressed", String(state.patternEnabled));
  hudLayer.textContent = `L${state.layer} · ${LAYER_NAMES[state.layer]}`;
  metricLayer.textContent = `L${state.layer}`;
  buildKeyboard();
  initTrackpad();
  renderKeys();
  bindEvents();
  startMicMeter();
  logEvent("Prototype", "Sketch loaded");
})();
