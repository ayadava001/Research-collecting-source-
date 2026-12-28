package dev.airdeck.controller;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;

/**
 * Captures 16 kHz mono 16-bit PCM directly from the phone mic and streams UDP packets
 * to Fedora 45 PipeWire virtual microphone (zero internet, zero browser HTTPS issues).
 */
public class MicStreamer {
    public interface LevelListener {
        void onLevel(float level);
    }

    private static final int SAMPLE_RATE = 16000;
    private final NetClient net;
    private final LevelListener listener;
    private volatile boolean running = false;
    private Thread thread;

    public MicStreamer(NetClient net, LevelListener listener) {
        this.net = net;
        this.listener = listener;
    }

    public boolean isRunning() {
        return running;
    }

    public void start() {
        if (running) return;
        running = true;
        net.sendMicState(true);
        thread = new Thread(() -> {
            int minBuf = AudioRecord.getMinBufferSize(
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT
            );
            int bufSize = Math.max(minBuf, 1024);
            AudioRecord rec = null;
            try {
                rec = new AudioRecord(
                        MediaRecorder.AudioSource.MIC,
                        SAMPLE_RATE,
                        AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        bufSize
                );
                if (rec.getState() != AudioRecord.STATE_INITIALIZED) {
                    running = false;
                    return;
                }
                rec.startRecording();
                byte[] buf = new byte[640]; // 20 ms chunks at 16 kHz s16le
                while (running) {
                    int n = rec.read(buf, 0, buf.length);
                    if (n > 0) {
                        net.sendAudioPCM(buf, n);
                        long sum = 0;
                        int samples = n / 2;
                        for (int i = 0; i < n - 1; i += 2) {
                            short s = (short) ((buf[i] & 0xFF) | (buf[i + 1] << 8));
                            sum += Math.abs(s);
                        }
                        float avg = samples > 0 ? (sum / (float) samples) / 14000f : 0f;
                        if (listener != null) listener.onLevel(Math.min(1f, avg));
                    }
                }
            } catch (Exception ignored) {
            } finally {
                if (rec != null) {
                    try { rec.stop(); } catch (Exception ignored) {}
                    try { rec.release(); } catch (Exception ignored) {}
                }
                running = false;
                if (listener != null) listener.onLevel(0f);
                net.sendMicState(false);
            }
        }, "AirDeck-Mic");
        thread.start();
    }

    public void stop() {
        running = false;
        if (thread != null) {
            thread.interrupt();
            thread = null;
        }
    }
}
