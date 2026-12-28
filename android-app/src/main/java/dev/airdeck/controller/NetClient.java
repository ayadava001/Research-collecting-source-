package dev.airdeck.controller;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedWriter;
import java.io.OutputStreamWriter;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Zero-dependency offline TCP/UDP client talking directly to the Fedora 45 Go daemon.
 * TCP :9765 carries JSON-line keyboard, mouse, and shortcut events.
 * UDP :9766 carries raw 16 kHz mono 16-bit PCM microphone audio.
 */
public class NetClient {
    public interface StatusListener {
        void onStatus(boolean connected, String message);
    }

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final StatusListener listener;
    private volatile String host = "192.168.43.100";
    private volatile int tcpPort = 9765;
    private volatile int udpPort = 9766;
    private volatile Socket socket;
    private volatile BufferedWriter writer;
    private volatile DatagramSocket udpSocket;
    private volatile InetAddress udpAddr;
    private volatile boolean connected = false;

    public NetClient(StatusListener listener) {
        this.listener = listener;
    }

    public boolean isConnected() {
        return connected;
    }

    public String getHost() {
        return host;
    }

    public void connect(String ip, int ctrlPort, int audioPort) {
        this.host = ip.trim();
        this.tcpPort = ctrlPort;
        this.udpPort = audioPort;
        io.execute(() -> {
            closeInternal();
            try {
                Socket s = new Socket();
                s.setTcpNoDelay(true);
                s.connect(new InetSocketAddress(host, tcpPort), 2500);
                socket = s;
                writer = new BufferedWriter(new OutputStreamWriter(s.getOutputStream(), StandardCharsets.UTF_8));
                udpSocket = new DatagramSocket();
                udpAddr = InetAddress.getByName(host);
                connected = true;
                String statusMsg = "PC CONNECTED";
                try {
                    s.setSoTimeout(800);
                    java.io.BufferedReader br = new java.io.BufferedReader(
                            new java.io.InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                    String line = br.readLine();
                    if (line != null && line.contains("\"hid\":false")) {
                        statusMsg = "PC DRY-RUN (NO UINPUT)";
                    }
                    s.setSoTimeout(0);
                } catch (Exception ignored) {
                    try { s.setSoTimeout(0); } catch (Exception ignored2) {}
                }
                if (listener != null) listener.onStatus(true, statusMsg);
            } catch (Exception e) {
                connected = false;
                if (listener != null) listener.onStatus(false, "OFFLINE");
            }
        });
    }

    public void disconnect() {
        io.execute(() -> {
            closeInternal();
            if (listener != null) listener.onStatus(false, "Offline");
        });
    }

    private void closeInternal() {
        connected = false;
        try { if (writer != null) writer.close(); } catch (Exception ignored) {}
        try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        try { if (udpSocket != null) udpSocket.close(); } catch (Exception ignored) {}
        writer = null;
        socket = null;
        udpSocket = null;
    }

    private void sendJson(JSONObject obj) {
        if (!connected) return;
        final String line = obj.toString() + "\n";
        io.execute(() -> {
            try {
                BufferedWriter w = writer;
                if (w != null) {
                    w.write(line);
                    w.flush();
                }
            } catch (Exception e) {
                closeInternal();
                if (listener != null) listener.onStatus(false, "Offline");
            }
        });
    }

    public void sendKey(String key, String action) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "key");
            o.put("key", key);
            o.put("action", action);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendShortcut(String combo, String label) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "shortcut");
            o.put("label", label);
            JSONArray arr = new JSONArray();
            for (String p : combo.split("\\+")) {
                String t = p.trim();
                if (!t.isEmpty()) arr.put(t);
            }
            o.put("keys", arr);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendText(String text) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "text");
            o.put("text", text);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendMouseMove(float dx, float dy) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "mouse_move");
            o.put("dx", dx);
            o.put("dy", dy);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendMouseClick(String button, String action) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "mouse_click");
            o.put("button", button);
            o.put("action", action);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendMouseScroll(float dx, float dy) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "mouse_scroll");
            o.put("dx", dx);
            o.put("dy", dy);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendMicState(boolean active) {
        try {
            JSONObject o = new JSONObject();
            o.put("type", "mic_state");
            o.put("active", active);
            sendJson(o);
        } catch (Exception ignored) {}
    }

    public void sendAudioPCM(byte[] buf, int length) {
        DatagramSocket ds = udpSocket;
        InetAddress addr = udpAddr;
        if (!connected || ds == null || addr == null || length <= 0) return;
        try {
            ds.send(new DatagramPacket(buf, length, addr, udpPort));
        } catch (Exception ignored) {}
    }
}
