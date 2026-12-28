package dev.airdeck.controller;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.SparseArray;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Hardware-accelerated 120Hz native canvas implementing:
 *  - True 10-finger simultaneous multitouch (SparseArray per pointerId)
 *  - Hold-and-slide radial Mode Dial in top-right corner
 *  - Arrange/edit mode triggered from top-left Settings corner
 *  - Full multi-touch QWERTY + number Keyboard, precision Trackpad, and live Mic ring
 */
public class AirDeckView extends View {
    public enum Mode { SHORTCUTS, KEYBOARD, MOUSE, MIC }

    public interface HostCallback {
        void onOpenSettings();
        void onEditNode(Node node);
        void onToggleMic();
        boolean isMicRunning();
    }

    public static class Node {
        public String id;
        public String slot;
        public String shape; // "dual", "circle", "square", "bar"
        public float x, y, size; // normalized 0..1
        public int accent;
        public String[] label = new String[3];
        public String[] combo = new String[3];
        public String[] type = new String[3]; // "shortcut","layer","keyboard","mouse","mic"

        // Spring animation state
        float scale = 1f, scaleVel = 0f;
        float glow = 0f;
        int pressCount = 0;

        Node(String id, String slot, String shape, float x, float y, float size, int accent,
             String l1, String c1, String t1, String l2, String c2, String t2, String l3, String c3, String t3) {
            this.id = id; this.slot = slot; this.shape = shape;
            this.x = x; this.y = y; this.size = size; this.accent = accent;
            this.label[0] = l1; this.combo[0] = c1; this.type[0] = t1;
            this.label[1] = l2; this.combo[1] = c2; this.type[1] = t2;
            this.label[2] = l3; this.combo[2] = c3; this.type[2] = t3;
        }
    }

    private static class TouchTrack {
        int pointerId;
        float x, y, startX, startY;
        Node activeNode;
        List<Node> visited = new ArrayList<>();
        boolean draggingNode = false;
        long downTime;
    }

    private static class Ripple {
        float x, y, radius, alpha;
        int color;
        Ripple(float x, float y, int color) { this.x = x; this.y = y; this.color = color; this.radius = 12f; this.alpha = 0.75f; }
    }

    private static class KeyCap {
        RectF rect = new RectF();
        String id, label;
        boolean modifier;
        float press = 0f;
    }

    private static final int BG = Color.rgb(10, 13, 18);
    private static final int SURFACE = Color.rgb(20, 26, 36);
    private static final int SURFACE_LIT = Color.rgb(30, 39, 53);
    private static final int LINE = Color.argb(46, 210, 224, 240);
    private static final int TEXT = Color.rgb(236, 242, 249);
    private static final int MUTED = Color.rgb(138, 154, 176);
    private static final int CYAN = Color.rgb(34, 211, 238);
    private static final int EMERALD = Color.rgb(16, 185, 129);
    private static final int AMBER = Color.rgb(245, 158, 11);

    private static final String[][] KB_ROWS = {
            {"1","2","3","4","5","6","7","8","9","0","BKSP"},
            {"q","w","e","r","t","y","u","i","o","p"},
            {"a","s","d","f","g","h","j","k","l","ENTER"},
            {"SHIFT","z","x","c","v","b","n","m",".","ESC"},
            {"CTRL","ALT","WIN","SPACE","TAB","LEFT","UP","DOWN","RIGHT"}
    };

    private static final String[] DIAL_LABELS = {"SHORTCUTS", "KEYBOARD", "MOUSE", "MIC"};
    private static final Mode[] DIAL_MODES = {Mode.SHORTCUTS, Mode.KEYBOARD, Mode.MOUSE, Mode.MIC};

    private final NetClient net;
    private final HostCallback host;
    private final SharedPreferences prefs;
    private final Handler handler = new Handler(Looper.getMainLooper());

    private final List<Node> nodes = new ArrayList<>();
    private final Map<String, String> chordMap = new HashMap<>();
    private final SparseArray<TouchTrack> activeTouches = new SparseArray<>();
    private final List<Ripple> ripples = new ArrayList<>();
    private final List<KeyCap> keyCaps = new ArrayList<>();
    private final SparseArray<KeyCap> pointerKey = new SparseArray<>();
    private final Map<String, Boolean> mods = new HashMap<>();

    private Mode mode = Mode.SHORTCUTS;
    private Mode lastAltMode = Mode.KEYBOARD;
    private int layer = 0; // 0=L1, 1=L2, 2=L3
    private boolean arrangeMode = false;
    private boolean chordFiredThisBurst = false;
    private final List<String> maxBurstSlots = new ArrayList<>();
    private int maxSimultaneous = 0;
    private float micLevel = 0f;
    private float micSmooth = 0f;
    private String hudNotice = "";
    private long hudNoticeUntil = 0;
    private String typedBuffer = "";

    // Top-right Hold-and-Slide Mode Dial state
    private int dialPointerId = -1;
    private boolean dialOpen = false;
    private float dialProgress = 0f; // 0..1 smooth spring
    private int dialHoverIndex = -1;
    private final float[] dialCentersX = new float[4];
    private final float[] dialCentersY = new float[4];

    // Top-left Settings / Arrange trigger state
    private int settingsPointerId = -1;
    private boolean settingsLongFired = false;
    private final Runnable settingsHoldRunnable;

    // Trackpad state
    private float tpLastX, tpLastY;
    private long tpDownTime;
    private boolean tpMoved;
    private float tpScrollY;
    private final RectF btnLeft = new RectF(), btnMid = new RectF(), btnRight = new RectF();
    private float btnLeftGlow, btnMidGlow, btnRightGlow;
    private final RectF micCircleRect = new RectF();

    // Paints (reused every frame — zero allocation jitter)
    private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint monoPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path arcPath = new Path();
    private final RectF tmpRect = new RectF();

    private long lastFrameMs = 0;
    private boolean animating = false;
    private int viewW = 1, viewH = 1;

    public AirDeckView(Context ctx, NetClient net, HostCallback host) {
        super(ctx);
        this.net = net;
        this.host = host;
        this.prefs = ctx.getSharedPreferences("airdeck_v2", Context.MODE_PRIVATE);
        this.settingsHoldRunnable = () -> {
            if (settingsPointerId != -1) {
                settingsLongFired = true;
                hapticTick();
                this.host.onOpenSettings();
            }
        };

        strokePaint.setStyle(Paint.Style.STROKE);
        textPaint.setTextAlign(Paint.Align.CENTER);
        textPaint.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));
        monoPaint.setTextAlign(Paint.Align.CENTER);
        monoPaint.setTypeface(Typeface.MONOSPACE);

        mods.put("shift", false);
        mods.put("ctrl", false);
        mods.put("alt", false);
        mods.put("win", false);

        initDefaultChords();
        loadLayout();
        setFocusable(true);
        setKeepScreenOn(true);
    }

    private void initDefaultChords() {
        chordMap.put("1+2", "super+shift+s");
        chordMap.put("2+3", "ctrl+a");
        chordMap.put("3+4", "ctrl+y");
        chordMap.put("2+3+4", "ctrl+shift+t");
        chordMap.put("4+5", "ctrl+w");
        chordMap.put("1+5", "super+d");
        chordMap.put("1+2+3", "ctrl+shift+esc");
        chordMap.put("1+2+3+4", "super+l");
        chordMap.put("1+2+3+4+5", "super+d");
    }

    public void resetLayout() {
        nodes.clear();
        nodes.add(new Node("f1", "1", "dual", 0.21f, 0.59f, 0.175f, EMERALD,
                "MIC", "MIC", "mic", "MIC", "MIC", "mic", "MUTE", "mute", "shortcut"));
        nodes.add(new Node("f2", "2", "circle", 0.365f, 0.35f, 0.135f, CYAN,
                "COPY", "ctrl+c", "shortcut", "RUN", "f5", "shortcut", "PREV", "prev", "shortcut"));
        nodes.add(new Node("f3", "3", "circle", 0.50f, 0.27f, 0.135f, CYAN,
                "PASTE", "ctrl+v", "shortcut", "SAVE", "ctrl+s", "shortcut", "PLAY", "playpause", "shortcut"));
        nodes.add(new Node("f4", "4", "circle", 0.635f, 0.36f, 0.135f, CYAN,
                "UNDO", "ctrl+z", "shortcut", "FIND", "ctrl+f", "shortcut", "NEXT", "next", "shortcut"));
        nodes.add(new Node("f5", "5", "circle", 0.785f, 0.47f, 0.132f, AMBER,
                "ENTER", "enter", "shortcut", "CMNT", "ctrl+/", "shortcut", "VOL+", "volup", "shortcut"));

        nodes.add(new Node("s1", "S1", "square", 0.415f, 0.63f, 0.112f, AMBER,
                "LAYER", "next", "layer", "LAYER", "next", "layer", "LAYER", "next", "layer"));
        nodes.add(new Node("s2", "S2", "square", 0.59f, 0.63f, 0.112f, CYAN,
                "MOUSE", "MOUSE", "mouse", "TERM", "ctrl+`", "shortcut", "FULL", "f11", "shortcut"));
        nodes.add(new Node("s3", "S3", "square", 0.785f, 0.74f, 0.106f, Color.rgb(148, 163, 184),
                "APPS", "alt+tab", "shortcut", "CMD", "ctrl+shift+p", "shortcut", "VOL-", "voldown", "shortcut"));

        nodes.add(new Node("kb", "KB", "bar", 0.485f, 0.875f, 0.34f, CYAN,
                "TYPING BAR", "KB", "keyboard", "TYPING BAR", "KB", "keyboard", "TYPING BAR", "KB", "keyboard"));
        saveLayout();
        showNotice("Layout reset");
        kickAnim();
    }

    public void saveLayout() {
        try {
            JSONArray arr = new JSONArray();
            for (Node n : nodes) {
                JSONObject o = new JSONObject();
                o.put("id", n.id);
                o.put("x", n.x);
                o.put("y", n.y);
                o.put("size", n.size);
                JSONArray ls = new JSONArray();
                JSONArray cs = new JSONArray();
                JSONArray ts = new JSONArray();
                for (int i = 0; i < 3; i++) {
                    ls.put(n.label[i]);
                    cs.put(n.combo[i]);
                    ts.put(n.type[i]);
                }
                o.put("label", ls);
                o.put("combo", cs);
                o.put("type", ts);
                arr.put(o);
            }
            prefs.edit().putString("nodes_v2", arr.toString()).putInt("layer", layer).apply();
        } catch (Exception ignored) {}
    }

    private void loadLayout() {
        resetLayoutQuiet();
        layer = prefs.getInt("layer", 0);
        String raw = prefs.getString("nodes_v2", null);
        if (raw == null) return;
        try {
            JSONArray arr = new JSONArray(raw);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.getJSONObject(i);
                String id = o.getString("id");
                for (Node n : nodes) {
                    if (n.id.equals(id)) {
                        n.x = (float) o.getDouble("x");
                        n.y = (float) o.getDouble("y");
                        n.size = (float) o.getDouble("size");
                        JSONArray ls = o.getJSONArray("label");
                        JSONArray cs = o.getJSONArray("combo");
                        JSONArray ts = o.getJSONArray("type");
                        for (int k = 0; k < 3; k++) {
                            n.label[k] = ls.getString(k);
                            n.combo[k] = cs.getString(k);
                            n.type[k] = ts.getString(k);
                        }
                    }
                }
            }
        } catch (Exception ignored) {}
    }

    private void resetLayoutQuiet() {
        nodes.clear();
        nodes.add(new Node("f1", "1", "dual", 0.21f, 0.59f, 0.175f, EMERALD,
                "MIC", "MIC", "mic", "MIC", "MIC", "mic", "MUTE", "mute", "shortcut"));
        nodes.add(new Node("f2", "2", "circle", 0.365f, 0.35f, 0.135f, CYAN,
                "COPY", "ctrl+c", "shortcut", "RUN", "f5", "shortcut", "PREV", "prev", "shortcut"));
        nodes.add(new Node("f3", "3", "circle", 0.50f, 0.27f, 0.135f, CYAN,
                "PASTE", "ctrl+v", "shortcut", "SAVE", "ctrl+s", "shortcut", "PLAY", "playpause", "shortcut"));
        nodes.add(new Node("f4", "4", "circle", 0.635f, 0.36f, 0.135f, CYAN,
                "UNDO", "ctrl+z", "shortcut", "FIND", "ctrl+f", "shortcut", "NEXT", "next", "shortcut"));
        nodes.add(new Node("f5", "5", "circle", 0.785f, 0.47f, 0.132f, AMBER,
                "ENTER", "enter", "shortcut", "CMNT", "ctrl+/", "shortcut", "VOL+", "volup", "shortcut"));
        nodes.add(new Node("s1", "S1", "square", 0.415f, 0.63f, 0.112f, AMBER,
                "LAYER", "next", "layer", "LAYER", "next", "layer", "LAYER", "next", "layer"));
        nodes.add(new Node("s2", "S2", "square", 0.59f, 0.63f, 0.112f, CYAN,
                "MOUSE", "MOUSE", "mouse", "TERM", "ctrl+`", "shortcut", "FULL", "f11", "shortcut"));
        nodes.add(new Node("s3", "S3", "square", 0.785f, 0.74f, 0.106f, Color.rgb(148, 163, 184),
                "APPS", "alt+tab", "shortcut", "CMD", "ctrl+shift+p", "shortcut", "VOL-", "voldown", "shortcut"));
        nodes.add(new Node("kb", "KB", "bar", 0.485f, 0.875f, 0.34f, CYAN,
                "TYPING BAR", "KB", "keyboard", "TYPING BAR", "KB", "keyboard", "TYPING BAR", "KB", "keyboard"));
    }

    public int getLayer() { return layer; }

    public void setLayer(int l) {
        layer = (l % 3 + 3) % 3;
        prefs.edit().putInt("layer", layer).apply();
        showNotice("L" + (layer + 1));
        kickAnim();
    }

    public void setArrangeMode(boolean on) {
        arrangeMode = on;
        showNotice(on ? "ARRANGE" : "LOCKED");
        kickAnim();
    }

    public boolean isArrangeMode() { return arrangeMode; }

    public void setMicLevel(float level) {
        this.micLevel = level;
        kickAnim();
    }

    public void showNotice(String msg) {
        hudNotice = msg;
        hudNoticeUntil = SystemClock.uptimeMillis() + 1100;
        kickAnim();
    }

    private void hapticTick() {
        performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK,
                HapticFeedbackConstants.FLAG_IGNORE_VIEW_SETTING);
    }

    private void kickAnim() {
        if (!animating) {
            animating = true;
            lastFrameMs = SystemClock.uptimeMillis();
            postInvalidateOnAnimation();
        }
    }

    @Override
    protected void onSizeChanged(int w, int h, int oldw, int oldh) {
        super.onSizeChanged(w, h, oldw, oldh);
        viewW = Math.max(1, w);
        viewH = Math.max(1, h);
        layoutKeyboard();
        layoutTrackpad();
    }

    private void layoutKeyboard() {
        keyCaps.clear();
        float padX = viewW * 0.03f;
        float topY = viewH * 0.21f;
        float bottomY = viewH * 0.96f;
        float rowGap = viewH * 0.018f;
        float keyGap = viewW * 0.008f;
        int rows = KB_ROWS.length;
        float rowH = (bottomY - topY - rowGap * (rows - 1)) / rows;

        for (int r = 0; r < rows; r++) {
            String[] row = KB_ROWS[r];
            float totalWeight = 0f;
            for (String k : row) totalWeight += keyWeight(k);
            float usableW = viewW - padX * 2f - keyGap * (row.length - 1);
            float x = padX;
            float y = topY + r * (rowH + rowGap);
            for (String k : row) {
                float kw = usableW * (keyWeight(k) / totalWeight);
                KeyCap cap = new KeyCap();
                cap.id = k.toLowerCase();
                cap.label = k.equals("BKSP") ? "⌫" : k.equals("LEFT") ? "←" : k.equals("RIGHT") ? "→" :
                        k.equals("UP") ? "↑" : k.equals("DOWN") ? "↓" : k.toUpperCase();
                cap.modifier = k.equals("SHIFT") || k.equals("CTRL") || k.equals("ALT") || k.equals("WIN");
                cap.rect.set(x, y, x + kw, y + rowH);
                keyCaps.add(cap);
                x += kw + keyGap;
            }
        }
    }

    private float keyWeight(String k) {
        if (k.equals("SPACE")) return 4.2f;
        if (k.equals("SHIFT") || k.equals("ENTER") || k.equals("BKSP")) return 1.55f;
        if (k.equals("CTRL") || k.equals("ALT") || k.equals("WIN") || k.equals("ESC") || k.equals("TAB")) return 1.15f;
        return 1f;
    }

    private void layoutTrackpad() {
        float pad = viewW * 0.03f;
        float btnH = viewH * 0.16f;
        float by = viewH - pad - btnH;
        float gap = viewW * 0.015f;
        float total = viewW - pad * 2f - gap * 2f;
        float lw = total * 0.42f;
        float mw = total * 0.16f;
        btnLeft.set(pad, by, pad + lw, by + btnH);
        btnMid.set(pad + lw + gap, by, pad + lw + gap + mw, by + btnH);
        btnRight.set(pad + lw + gap * 2f + mw, by, viewW - pad, by + btnH);
    }

    private float cornerRadius() { return Math.min(viewW, viewH) * 0.095f; }
    private float settingsCx() { return viewW * 0.048f; }
    private float settingsCy() { return viewH * 0.105f; }
    private float dialCx() { return viewW * 0.952f; }
    private float dialCy() { return viewH * 0.105f; }

    private void updateDialCenters() {
        float cx = dialCx();
        float cy = dialCy();
        float radius = Math.min(viewW, viewH) * 0.39f * dialProgress;
        // Fan cleanly inward from top-right corner (100° .. 176°)
        for (int i = 0; i < 4; i++) {
            double deg = 172.0 - i * 25.0;
            double rad = Math.toRadians(deg);
            dialCentersX[i] = cx + (float) Math.cos(rad) * radius;
            dialCentersY[i] = cy + (float) Math.sin(rad) * radius;
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        long now = SystemClock.uptimeMillis();
        float dt = Math.min(0.033f, Math.max(0.001f, (now - lastFrameMs) / 1000f));
        lastFrameMs = now;
        boolean keepGoing = false;

        canvas.drawColor(BG);

        // Step spring physics for nodes
        for (Node n : nodes) {
            float target = n.pressCount > 0 ? 0.89f : 1f;
            float force = (target - n.scale) * 260f;
            n.scaleVel = (n.scaleVel + force * dt) * (float) Math.pow(0.002f, dt);
            n.scale += n.scaleVel * dt;
            if (Math.abs(target - n.scale) > 0.002f || Math.abs(n.scaleVel) > 0.01f) keepGoing = true;

            float gTarget = n.pressCount > 0 ? 1f : 0f;
            n.glow += (gTarget - n.glow) * Math.min(1f, dt * 16f);
            if (Math.abs(gTarget - n.glow) > 0.01f) keepGoing = true;
        }

        // Step radial mode dial spring
        float dTarget = dialOpen ? 1f : 0f;
        dialProgress += (dTarget - dialProgress) * Math.min(1f, dt * 18f);
        if (Math.abs(dTarget - dialProgress) > 0.005f) keepGoing = true;
        updateDialCenters();

        // Smooth mic meter
        float mTarget = host.isMicRunning() ? Math.max(0.12f, micLevel) : 0f;
        micSmooth += (mTarget - micSmooth) * Math.min(1f, dt * 14f);
        if (host.isMicRunning() || micSmooth > 0.01f) keepGoing = true;

        // Draw active mode
        switch (mode) {
            case SHORTCUTS: drawShortcutsMode(canvas); break;
            case KEYBOARD: drawKeyboardMode(canvas); break;
            case MOUSE: drawMouseMode(canvas, dt); break;
            case MIC: drawMicMode(canvas); break;
        }

        // Ripples
        for (int i = ripples.size() - 1; i >= 0; i--) {
            Ripple r = ripples.get(i);
            r.radius += dt * 320f;
            r.alpha -= dt * 2.4f;
            if (r.alpha <= 0f) {
                ripples.remove(i);
            } else {
                strokePaint.setColor(Color.argb((int) (r.alpha * 255), Color.red(r.color), Color.green(r.color), Color.blue(r.color)));
                strokePaint.setStrokeWidth(3f);
                canvas.drawCircle(r.x, r.y, r.radius, strokePaint);
                keepGoing = true;
            }
        }

        // Subtle center feedback pill (only when briefly notifying)
        if (now < hudNoticeUntil && !hudNotice.isEmpty()) {
            keepGoing = true;
            float rem = (hudNoticeUntil - now) / 1100f;
            int a = (int) (Math.min(1f, rem * 3f) * 235);
            monoPaint.setTextSize(viewH * 0.036f);
            float tw = monoPaint.measureText(hudNotice) + viewH * 0.08f;
            float ph = viewH * 0.07f;
            tmpRect.set(viewW / 2f - tw / 2f, viewH * 0.055f, viewW / 2f + tw / 2f, viewH * 0.055f + ph);
            fillPaint.setColor(Color.argb(a, 14, 24, 34));
            canvas.drawRoundRect(tmpRect, ph / 2f, ph / 2f, fillPaint);
            strokePaint.setColor(Color.argb(a, 34, 211, 238));
            strokePaint.setStrokeWidth(2f);
            canvas.drawRoundRect(tmpRect, ph / 2f, ph / 2f, strokePaint);
            monoPaint.setColor(Color.argb(a, 224, 247, 250));
            canvas.drawText(hudNotice, viewW / 2f, tmpRect.centerY() + monoPaint.getTextSize() * 0.36f, monoPaint);
        }

        // Top-left Settings / Arrange Corner Button
        drawCornerSettings(canvas);

        // Top-right Hold-and-Slide Mode Dial Button + Radial Fan
        drawCornerModeDial(canvas);

        if (keepGoing || activeTouches.size() > 0) {
            postInvalidateOnAnimation();
        } else {
            animating = false;
        }
    }

    private void drawShortcutsMode(Canvas canvas) {
        // Subtle ergonomic arc line
        arcPath.reset();
        arcPath.moveTo(viewW * 0.21f, viewH * 0.59f);
        arcPath.quadTo(viewW * 0.50f, viewH * 0.14f, viewW * 0.785f, viewH * 0.47f);
        strokePaint.setColor(Color.argb(32, 160, 185, 210));
        strokePaint.setStrokeWidth(2f);
        canvas.drawPath(arcPath, strokePaint);

        // Live chord link lines connecting ALL simultaneously held finger rings
        List<Node> held = new ArrayList<>();
        for (Node n : nodes) {
            if (n.pressCount > 0 && (n.shape.equals("circle") || n.shape.equals("dual"))) {
                held.add(n);
            }
        }
        if (held.size() >= 2) {
            strokePaint.setColor(Color.argb(210, 34, 211, 238));
            strokePaint.setStrokeWidth(5f);
            for (int i = 0; i < held.size() - 1; i++) {
                Node a = held.get(i), b = held.get(i + 1);
                canvas.drawLine(a.x * viewW, a.y * viewH, b.x * viewW, b.y * viewH, strokePaint);
            }
            if (held.size() >= 3) {
                Node first = held.get(0), last = held.get(held.size() - 1);
                strokePaint.setColor(Color.argb(90, 34, 211, 238));
                canvas.drawLine(last.x * viewW, last.y * viewH, first.x * viewW, first.y * viewH, strokePaint);
            }
        }

        // Draw every node
        for (Node n : nodes) {
            float cx = n.x * viewW;
            float cy = n.y * viewH;
            int col = n.type[layer].equals("mic") && host.isMicRunning() ? EMERALD : n.accent;

            canvas.save();
            canvas.translate(cx, cy);
            canvas.scale(n.scale, n.scale);

            if (n.shape.equals("dual") || n.shape.equals("circle")) {
                float r = viewW * n.size * 0.5f;
                if (n.glow > 0.02f || (n.type[layer].equals("mic") && host.isMicRunning())) {
                    float boost = n.type[layer].equals("mic") && host.isMicRunning() ? micSmooth * 18f : 0f;
                    fillPaint.setColor(Color.argb((int) ((n.glow * 62) + (boost > 0 ? 45 : 0)), Color.red(col), Color.green(col), Color.blue(col)));
                    canvas.drawCircle(0, 0, r * 1.16f + boost, fillPaint);
                }
                fillPaint.setColor(n.glow > 0.2f ? SURFACE_LIT : SURFACE);
                canvas.drawCircle(0, 0, r, fillPaint);
                strokePaint.setColor(arrangeMode ? AMBER : Color.argb(n.glow > 0.1f ? 255 : 105, Color.red(col), Color.green(col), Color.blue(col)));
                strokePaint.setStrokeWidth(n.glow > 0.1f ? 4f : 2.5f);
                canvas.drawCircle(0, 0, r, strokePaint);

                if (n.shape.equals("dual")) {
                    strokePaint.setColor(Color.argb(175, Color.red(col), Color.green(col), Color.blue(col)));
                    strokePaint.setStrokeWidth(2.8f);
                    canvas.drawCircle(0, 0, r * 0.72f, strokePaint);
                }
                drawNodeLabels(canvas, n, col, r * 0.30f);
            } else if (n.shape.equals("square")) {
                float hw = viewW * n.size * 0.52f;
                float hh = hw * 0.84f;
                tmpRect.set(-hw, -hh, hw, hh);
                fillPaint.setColor(n.glow > 0.2f ? SURFACE_LIT : SURFACE);
                canvas.drawRoundRect(tmpRect, 22f, 22f, fillPaint);
                strokePaint.setColor(arrangeMode ? AMBER : Color.argb(n.glow > 0.1f ? 255 : 95, Color.red(col), Color.green(col), Color.blue(col)));
                strokePaint.setStrokeWidth(n.glow > 0.1f ? 4f : 2.2f);
                canvas.drawRoundRect(tmpRect, 22f, 22f, strokePaint);
                drawNodeLabels(canvas, n, col, hh * 0.36f);
            } else {
                // Bottom Typing Bar
                float hw = viewW * n.size * 0.5f;
                float hh = viewH * 0.056f;
                tmpRect.set(-hw, -hh, hw, hh);
                fillPaint.setColor(n.glow > 0.2f ? SURFACE_LIT : SURFACE);
                canvas.drawRoundRect(tmpRect, hh * 0.75f, hh * 0.75f, fillPaint);
                strokePaint.setColor(arrangeMode ? AMBER : Color.argb(130, Color.red(col), Color.green(col), Color.blue(col)));
                strokePaint.setStrokeWidth(2.2f);
                canvas.drawRoundRect(tmpRect, hh * 0.75f, hh * 0.75f, strokePaint);
                textPaint.setColor(TEXT);
                textPaint.setTextSize(hh * 0.62f);
                canvas.drawText(n.label[layer], 0, textPaint.getTextSize() * 0.34f, textPaint);
            }
            canvas.restore();
        }
    }

    private void drawNodeLabels(Canvas canvas, Node n, int col, float textSize) {
        textPaint.setColor(TEXT);
        textPaint.setTextSize(Math.max(16f, Math.min(34f, textSize)));
        canvas.drawText(n.label[layer], 0, textPaint.getTextSize() * 0.12f, textPaint);
        monoPaint.setColor(col);
        monoPaint.setTextSize(Math.max(12f, textPaint.getTextSize() * 0.56f));
        String sub = n.type[layer].equals("layer") ? ("L" + (layer + 1) + "/3") : n.combo[layer].toUpperCase();
        canvas.drawText(sub, 0, textPaint.getTextSize() * 0.78f, monoPaint);
    }

    private void drawKeyboardMode(Canvas canvas) {
        // Minimal live line showing typed characters
        monoPaint.setColor(Color.argb(215, 224, 240, 255));
        monoPaint.setTextSize(viewH * 0.044f);
        String preview = typedBuffer.isEmpty() ? " " : typedBuffer;
        canvas.drawText(preview, viewW / 2f, viewH * 0.135f, monoPaint);

        for (KeyCap cap : keyCaps) {
            boolean modOn = cap.modifier && Boolean.TRUE.equals(mods.get(cap.id));
            if (cap.press > 0.01f) cap.press = Math.max(0f, cap.press - 0.12f);

            fillPaint.setColor(cap.press > 0.2f ? CYAN : modOn ? Color.argb(65, 34, 211, 238) : SURFACE);
            canvas.drawRoundRect(cap.rect, 14f, 14f, fillPaint);

            strokePaint.setColor(modOn ? CYAN : LINE);
            strokePaint.setStrokeWidth(modOn ? 3f : 1.5f);
            canvas.drawRoundRect(cap.rect, 14f, 14f, strokePaint);

            monoPaint.setColor(cap.press > 0.2f ? BG : modOn ? CYAN : TEXT);
            monoPaint.setTextSize(Math.min(cap.rect.height() * 0.42f, viewW * 0.022f));
            canvas.drawText(cap.label, cap.rect.centerX(), cap.rect.centerY() + monoPaint.getTextSize() * 0.35f, monoPaint);
        }
    }

    private void drawMouseMode(Canvas canvas, float dt) {
        // Clean tactile trackpad surface
        strokePaint.setColor(Color.argb(38, 34, 211, 238));
        strokePaint.setStrokeWidth(2f);
        tmpRect.set(viewW * 0.03f, viewH * 0.19f, viewW * 0.97f, viewH * 0.77f);
        canvas.drawRoundRect(tmpRect, 28f, 28f, strokePaint);

        // Active finger dots on trackpad
        for (int i = 0; i < activeTouches.size(); i++) {
            TouchTrack t = activeTouches.valueAt(i);
            if (t.pointerId == dialPointerId || t.pointerId == settingsPointerId) continue;
            strokePaint.setColor(Color.argb(180, 34, 211, 238));
            strokePaint.setStrokeWidth(3f);
            canvas.drawCircle(t.x, t.y, 26f, strokePaint);
        }

        btnLeftGlow = Math.max(0f, btnLeftGlow - dt * 5f);
        btnMidGlow = Math.max(0f, btnMidGlow - dt * 5f);
        btnRightGlow = Math.max(0f, btnRightGlow - dt * 5f);
        drawMouseBtn(canvas, btnLeft, "L", btnLeftGlow);
        drawMouseBtn(canvas, btnMid, "M", btnMidGlow);
        drawMouseBtn(canvas, btnRight, "R", btnRightGlow);
    }

    private void drawMouseBtn(Canvas canvas, RectF r, String label, float glow) {
        fillPaint.setColor(glow > 0.1f ? SURFACE_LIT : SURFACE);
        canvas.drawRoundRect(r, 20f, 20f, fillPaint);
        strokePaint.setColor(glow > 0.1f ? CYAN : LINE);
        strokePaint.setStrokeWidth(glow > 0.1f ? 3.5f : 2f);
        canvas.drawRoundRect(r, 20f, 20f, strokePaint);
        monoPaint.setColor(glow > 0.1f ? CYAN : MUTED);
        monoPaint.setTextSize(r.height() * 0.36f);
        canvas.drawText(label, r.centerX(), r.centerY() + monoPaint.getTextSize() * 0.35f, monoPaint);
    }

    private void drawMicMode(Canvas canvas) {
        float cx = viewW * 0.5f;
        float cy = viewH * 0.52f;
        float baseR = Math.min(viewW, viewH) * 0.24f;
        micCircleRect.set(cx - baseR, cy - baseR, cx + baseR, cy + baseR);
        boolean live = host.isMicRunning();

        if (live) {
            fillPaint.setColor(Color.argb(46, 16, 185, 129));
            canvas.drawCircle(cx, cy, baseR * (1.12f + micSmooth * 0.65f), fillPaint);
            strokePaint.setColor(Color.argb(120, 16, 185, 129));
            strokePaint.setStrokeWidth(4f);
            canvas.drawCircle(cx, cy, baseR * (1.06f + micSmooth * 0.38f), strokePaint);
        }

        fillPaint.setColor(live ? Color.argb(55, 16, 185, 129) : SURFACE);
        canvas.drawCircle(cx, cy, baseR, fillPaint);
        strokePaint.setColor(live ? EMERALD : Color.argb(120, 16, 185, 129));
        strokePaint.setStrokeWidth(live ? 5f : 2.5f);
        canvas.drawCircle(cx, cy, baseR, strokePaint);

        textPaint.setColor(live ? EMERALD : TEXT);
        textPaint.setTextSize(baseR * 0.24f);
        canvas.drawText(live ? "LIVE" : "MIC", cx, cy + textPaint.getTextSize() * 0.35f, textPaint);
    }

    private void drawCornerSettings(Canvas canvas) {
        float cx = settingsCx(), cy = settingsCy(), r = cornerRadius() * 0.62f;
        fillPaint.setColor(arrangeMode ? Color.argb(65, 245, 158, 11) : SURFACE);
        canvas.drawCircle(cx, cy, r, fillPaint);
        strokePaint.setColor(arrangeMode ? AMBER : Color.argb(125, 200, 215, 232));
        strokePaint.setStrokeWidth(2.4f);
        canvas.drawCircle(cx, cy, r, strokePaint);
        // Clean minimal gear spokes (exact echo of the user's sketch)
        for (int i = 0; i < 4; i++) {
            double ang = i * Math.PI / 4.0 + (arrangeMode ? 0.39 : 0);
            float dx = (float) Math.cos(ang) * r * 0.56f;
            float dy = (float) Math.sin(ang) * r * 0.56f;
            canvas.drawLine(cx - dx, cy - dy, cx + dx, cy + dy, strokePaint);
        }
        fillPaint.setColor(arrangeMode ? AMBER : BG);
        canvas.drawCircle(cx, cy, r * 0.22f, fillPaint);
    }

    private void drawCornerModeDial(Canvas canvas) {
        float cx = dialCx(), cy = dialCy(), r = cornerRadius() * 0.62f;

        if (dialProgress > 0.03f) {
            // Subtle backdrop scrim while selecting mode
            fillPaint.setColor(Color.argb((int) (dialProgress * 150), 6, 9, 14));
            canvas.drawRect(0, 0, viewW, viewH, fillPaint);

            for (int i = 0; i < 4; i++) {
                float sx = dialCentersX[i];
                float sy = dialCentersY[i];
                boolean hot = i == dialHoverIndex;
                boolean cur = DIAL_MODES[i] == mode;
                float sr = Math.min(viewW, viewH) * (hot ? 0.095f : 0.076f) * dialProgress;

                fillPaint.setColor(hot ? CYAN : cur ? SURFACE_LIT : SURFACE);
                canvas.drawCircle(sx, sy, sr, fillPaint);
                strokePaint.setColor(hot ? CYAN : cur ? Color.argb(200, 34, 211, 238) : LINE);
                strokePaint.setStrokeWidth(hot ? 4f : 2.2f);
                canvas.drawCircle(sx, sy, sr, strokePaint);

                monoPaint.setColor(hot ? BG : TEXT);
                monoPaint.setTextSize(Math.max(12f, sr * 0.31f));
                canvas.drawText(DIAL_LABELS[i].substring(0, Math.min(DIAL_LABELS[i].length(), 5)), sx, sy + monoPaint.getTextSize() * 0.35f, monoPaint);
            }
        }

        // Top-right corner trigger ring
        fillPaint.setColor(dialOpen ? CYAN : SURFACE);
        canvas.drawCircle(cx, cy, r, fillPaint);
        strokePaint.setColor(dialOpen ? CYAN : Color.argb(175, 34, 211, 238));
        strokePaint.setStrokeWidth(2.6f);
        canvas.drawCircle(cx, cy, r, strokePaint);
        // 4-dot mode glyph inside ring
        fillPaint.setColor(dialOpen ? BG : CYAN);
        float d = r * 0.28f;
        canvas.drawCircle(cx - d, cy - d, r * 0.11f, fillPaint);
        canvas.drawCircle(cx + d, cy - d, r * 0.11f, fillPaint);
        canvas.drawCircle(cx - d, cy + d, r * 0.11f, fillPaint);
        canvas.drawCircle(cx + d, cy + d, r * 0.11f, fillPaint);
    }

    // ==================== 10-FINGER MULTI-TOUCH ENGINE ====================
    @Override
    public boolean onTouchEvent(MotionEvent ev) {
        int action = ev.getActionMasked();
        int idx = ev.getActionIndex();
        int pid = ev.getPointerId(idx);

        if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_POINTER_DOWN) {
            float x = ev.getX(idx), y = ev.getY(idx);

            // Check top-right Hold-and-Slide Mode Dial first
            if (dialPointerId == -1 && dist(x, y, dialCx(), dialCy()) <= cornerRadius() * 1.15f) {
                dialPointerId = pid;
                dialOpen = true;
                dialHoverIndex = -1;
                hapticTick();
                kickAnim();
                return true;
            }
            // Check top-left Settings / Arrange Corner
            if (settingsPointerId == -1 && dist(x, y, settingsCx(), settingsCy()) <= cornerRadius() * 1.15f) {
                settingsPointerId = pid;
                settingsLongFired = false;
                handler.postDelayed(settingsHoldRunnable, 340);
                return true;
            }

            handleModeDown(pid, x, y);
            kickAnim();
            return true;
        }

        if (action == MotionEvent.ACTION_MOVE) {
            for (int i = 0; i < ev.getPointerCount(); i++) {
                int id = ev.getPointerId(i);
                float x = ev.getX(i), y = ev.getY(i);
                if (id == dialPointerId) {
                    updateDialHover(x, y);
                } else if (id != settingsPointerId) {
                    handleModeMove(id, x, y, ev.getPointerCount());
                }
            }
            kickAnim();
            return true;
        }

        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_POINTER_UP || action == MotionEvent.ACTION_CANCEL) {
            if (pid == dialPointerId) {
                if (dialHoverIndex >= 0 && dialHoverIndex < DIAL_MODES.length) {
                    Mode next = DIAL_MODES[dialHoverIndex];
                    if (next != Mode.SHORTCUTS) lastAltMode = next;
                    mode = next;
                    hapticTick();
                } else {
                    // Quick tap toggles Shortcuts <-> last mode
                    mode = (mode == Mode.SHORTCUTS) ? lastAltMode : Mode.SHORTCUTS;
                    hapticTick();
                }
                dialOpen = false;
                dialPointerId = -1;
                dialHoverIndex = -1;
                kickAnim();
                return true;
            }
            if (pid == settingsPointerId) {
                handler.removeCallbacks(settingsHoldRunnable);
                if (!settingsLongFired) {
                    setArrangeMode(!arrangeMode);
                    hapticTick();
                }
                settingsPointerId = -1;
                return true;
            }

            handleModeUp(pid);
            kickAnim();
            return true;
        }
        return true;
    }

    private void updateDialHover(float x, float y) {
        int best = -1;
        float bestDist = Math.min(viewW, viewH) * 0.16f;
        for (int i = 0; i < 4; i++) {
            float d = dist(x, y, dialCentersX[i], dialCentersY[i]);
            if (d < bestDist) {
                bestDist = d;
                best = i;
            }
        }
        if (best != dialHoverIndex) {
            dialHoverIndex = best;
            if (best >= 0) hapticTick();
        }
    }

    private void handleModeDown(int pid, float x, float y) {
        TouchTrack t = new TouchTrack();
        t.pointerId = pid;
        t.x = t.startX = x;
        t.y = t.startY = y;
        t.downTime = SystemClock.uptimeMillis();
        activeTouches.put(pid, t);

        if (mode == Mode.SHORTCUTS) {
            Node hit = hitTestNode(x, y);
            if (hit != null) {
                t.activeNode = hit;
                t.visited.add(hit);
                hit.pressCount++;
                hapticTick();
                ripples.add(new Ripple(hit.x * viewW, hit.y * viewH, hit.accent));

                if (!arrangeMode && (hit.shape.equals("circle") || hit.shape.equals("dual"))) {
                    // Track simultaneous multi-finger chord count accurately!
                    List<String> heldSlots = getHeldFingerSlots();
                    if (heldSlots.size() > maxSimultaneous) {
                        maxSimultaneous = heldSlots.size();
                        maxBurstSlots.clear();
                        maxBurstSlots.addAll(heldSlots);
                    }
                    if (heldSlots.size() >= 2) {
                        String key = joinSlots(heldSlots);
                        String combo = chordMap.get(key);
                        if (combo != null && !chordFiredThisBurst) {
                            chordFiredThisBurst = true;
                            // Wait slightly for 3/4/5-finger landings to settle cleanly on release!
                        }
                    }
                }
            }
        } else if (mode == Mode.KEYBOARD) {
            for (KeyCap cap : keyCaps) {
                if (cap.rect.contains(x, y)) {
                    pointerKey.put(pid, cap);
                    cap.press = 1f;
                    hapticTick();
                    onKeyboardKeyDown(cap);
                    break;
                }
            }
        } else if (mode == Mode.MOUSE) {
            if (btnLeft.contains(x, y)) { btnLeftGlow = 1f; net.sendMouseClick("left", "click"); hapticTick(); }
            else if (btnMid.contains(x, y)) { btnMidGlow = 1f; net.sendMouseClick("middle", "click"); hapticTick(); }
            else if (btnRight.contains(x, y)) { btnRightGlow = 1f; net.sendMouseClick("right", "click"); hapticTick(); }
            else {
                tpLastX = x; tpLastY = y; tpScrollY = y; tpMoved = false; tpDownTime = t.downTime;
            }
        } else if (mode == Mode.MIC) {
            if (micCircleRect.contains(x, y)) {
                hapticTick();
                host.onToggleMic();
            }
        }
    }

    private void handleModeMove(int pid, float x, float y, int pointerCount) {
        TouchTrack t = activeTouches.get(pid);
        if (t == null) return;
        float dx = x - t.x;
        float dy = y - t.y;
        t.x = x;
        t.y = y;

        if (mode == Mode.SHORTCUTS) {
            if (arrangeMode && t.activeNode != null) {
                if (dist(x, y, t.startX, t.startY) > 10f) t.draggingNode = true;
                t.activeNode.x = clamp(x / viewW, 0.08f, 0.92f);
                t.activeNode.y = clamp(y / viewH, 0.14f, 0.91f);
            } else if (!arrangeMode) {
                // Allow finger-sliding across rings independently per pointerId
                Node hit = hitTestNode(x, y);
                if (hit != null && (hit.shape.equals("circle") || hit.shape.equals("dual")) && !t.visited.contains(hit)) {
                    if (t.activeNode != null) t.activeNode.pressCount = Math.max(0, t.activeNode.pressCount - 1);
                    t.visited.add(hit);
                    t.activeNode = hit;
                    hit.pressCount++;
                    hapticTick();
                    ripples.add(new Ripple(hit.x * viewW, hit.y * viewH, hit.accent));
                }
            }
        } else if (mode == Mode.MOUSE) {
            if (pointerCount >= 2) {
                if (Math.abs(y - tpScrollY) > 18f) {
                    net.sendMouseScroll(0, y < tpScrollY ? 1 : -1);
                    tpScrollY = y;
                    tpMoved = true;
                }
            } else if (Math.abs(dx) > 0.4f || Math.abs(dy) > 0.4f) {
                if (dist(x, y, t.startX, t.startY) > 8f) tpMoved = true;
                net.sendMouseMove(dx * 1.85f, dy * 1.85f);
            }
            tpLastX = x;
            tpLastY = y;
        }
    }

    private void handleModeUp(int pid) {
        TouchTrack t = activeTouches.get(pid);
        activeTouches.remove(pid);
        if (t == null) return;

        if (mode == Mode.SHORTCUTS) {
            if (t.activeNode != null) {
                t.activeNode.pressCount = Math.max(0, t.activeNode.pressCount - 1);
            }
            if (arrangeMode && t.activeNode != null) {
                if (t.draggingNode) {
                    saveLayout();
                } else if (SystemClock.uptimeMillis() - t.downTime < 350) {
                    host.onEditNode(t.activeNode);
                }
                return;
            }

            // Swipe-pattern release (1 finger sliding over 2+ rings)
            if (t.visited.size() >= 2 && maxSimultaneous <= 1) {
                List<String> slots = new ArrayList<>();
                for (Node n : t.visited) slots.add(n.slot);
                fireChordOrPattern(slots);
                return;
            }

            // When ALL fingers in a multi-finger chord have lifted, fire the exact chord once!
            if (activeTouches.size() == 0 && maxSimultaneous >= 2) {
                fireChordOrPattern(maxBurstSlots);
                maxSimultaneous = 0;
                maxBurstSlots.clear();
                chordFiredThisBurst = false;
                return;
            }

            // Clean single-finger tap
            if (activeTouches.size() == 0 && maxSimultaneous <= 1 && t.activeNode != null && t.visited.size() == 1) {
                fireSingleNode(t.activeNode);
                maxSimultaneous = 0;
                maxBurstSlots.clear();
                chordFiredThisBurst = false;
            }
        } else if (mode == Mode.KEYBOARD) {
            pointerKey.remove(pid);
        } else if (mode == Mode.MOUSE) {
            if (!tpMoved && SystemClock.uptimeMillis() - tpDownTime < 260 &&
                    !btnLeft.contains(t.x, t.y) && !btnMid.contains(t.x, t.y) && !btnRight.contains(t.x, t.y)) {
                net.sendMouseClick("left", "click");
            }
        }
    }

    private void fireSingleNode(Node n) {
        String t = n.type[layer];
        String c = n.combo[layer];
        if (t.equals("layer")) {
            setLayer(layer + 1);
        } else if (t.equals("keyboard")) {
            lastAltMode = Mode.KEYBOARD;
            mode = Mode.KEYBOARD;
        } else if (t.equals("mouse")) {
            lastAltMode = Mode.MOUSE;
            mode = Mode.MOUSE;
        } else if (t.equals("mic")) {
            host.onToggleMic();
        } else {
            net.sendShortcut(c, n.label[layer]);
            showNotice(n.label[layer]);
        }
    }

    private void fireChordOrPattern(List<String> slots) {
        List<String> sorted = new ArrayList<>(slots);
        Collections.sort(sorted);
        String key = joinSlots(sorted);
        String combo = chordMap.get(key);
        if (combo != null) {
            net.sendShortcut(combo, key);
            showNotice(key + " → " + combo.toUpperCase());
        } else {
            showNotice(key);
        }
    }

    private List<String> getHeldFingerSlots() {
        List<String> s = new ArrayList<>();
        for (Node n : nodes) {
            if (n.pressCount > 0 && (n.shape.equals("circle") || n.shape.equals("dual"))) {
                s.add(n.slot);
            }
        }
        Collections.sort(s);
        return s;
    }

    private String joinSlots(List<String> slots) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < slots.size(); i++) {
            if (i > 0) sb.append("+");
            sb.append(slots.get(i));
        }
        return sb.toString();
    }

    private void onKeyboardKeyDown(KeyCap cap) {
        String id = cap.id;
        if (cap.modifier) {
            mods.put(id, !Boolean.TRUE.equals(mods.get(id)));
            return;
        }

        // Check active modifiers
        List<String> combo = new ArrayList<>();
        if (Boolean.TRUE.equals(mods.get("ctrl"))) combo.add("ctrl");
        if (Boolean.TRUE.equals(mods.get("alt"))) combo.add("alt");
        if (Boolean.TRUE.equals(mods.get("win"))) combo.add("super");
        boolean shift = Boolean.TRUE.equals(mods.get("shift"));

        if (!combo.isEmpty()) {
            if (shift) combo.add("shift");
            combo.add(id);
            StringBuilder c = new StringBuilder();
            for (int i = 0; i < combo.size(); i++) { if (i > 0) c.append("+"); c.append(combo.get(i)); }
            net.sendShortcut(c.toString(), c.toString());
            mods.put("ctrl", false); mods.put("alt", false); mods.put("win", false); mods.put("shift", false);
            return;
        }

        if (id.equals("bksp")) {
            net.sendKey("backspace", "tap");
            if (!typedBuffer.isEmpty()) typedBuffer = typedBuffer.substring(0, typedBuffer.length() - 1);
        } else if (id.equals("space")) {
            net.sendKey("space", "tap");
            typedBuffer = trimTail(typedBuffer + " ");
        } else if (id.equals("enter")) {
            net.sendKey("enter", "tap");
            typedBuffer = "";
        } else if (id.length() == 1) {
            String ch = shift ? id.toUpperCase() : id;
            net.sendKey(ch, "tap");
            typedBuffer = trimTail(typedBuffer + ch);
            if (shift) mods.put("shift", false);
        } else {
            net.sendKey(id, "tap");
        }
    }

    private String trimTail(String s) {
        return s.length() > 38 ? s.substring(s.length() - 38) : s;
    }

    private Node hitTestNode(float x, float y) {
        Node best = null;
        float bestD = Float.MAX_VALUE;
        for (Node n : nodes) {
            float cx = n.x * viewW, cy = n.y * viewH;
            if (n.shape.equals("dual") || n.shape.equals("circle")) {
                float r = viewW * n.size * 0.5f * 1.24f; // generous multitouch catch radius
                float d = dist(x, y, cx, cy);
                if (d <= r && d < bestD) { best = n; bestD = d; }
            } else if (n.shape.equals("square")) {
                float hw = viewW * n.size * 0.56f;
                float hh = hw * 0.88f;
                if (Math.abs(x - cx) <= hw && Math.abs(y - cy) <= hh) {
                    float d = dist(x, y, cx, cy);
                    if (d < bestD) { best = n; bestD = d; }
                }
            } else {
                float hw = viewW * n.size * 0.54f;
                float hh = viewH * 0.08f;
                if (Math.abs(x - cx) <= hw && Math.abs(y - cy) <= hh) {
                    best = n;
                }
            }
        }
        return best;
    }

    private static float dist(float x1, float y1, float x2, float y2) {
        float dx = x1 - x2, dy = y1 - y2;
        return (float) Math.sqrt(dx * dx + dy * dy);
    }

    private static float clamp(float v, float lo, float hi) {
        return Math.max(lo, Math.min(hi, v));
    }
}
