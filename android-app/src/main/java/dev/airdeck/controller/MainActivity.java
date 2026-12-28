package dev.airdeck.controller;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

public class MainActivity extends Activity implements AirDeckView.HostCallback {
    private static final int REQ_MIC = 101;
    private NetClient net;
    private MicStreamer mic;
    private AirDeckView deck;
    private SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("airdeck_v2", MODE_PRIVATE);

        net = new NetClient((connected, msg) -> runOnUiThread(() -> {
            if (deck != null) deck.showNotice(msg != null && !msg.isEmpty() ? msg : (connected ? "PC CONNECTED" : "OFFLINE"));
        }));

        mic = new MicStreamer(net, level -> runOnUiThread(() -> {
            if (deck != null) deck.setMicLevel(level);
        }));

        deck = new AirDeckView(this, net, this);
        setContentView(deck);
        enterFullscreen();

        String savedIp = prefs.getString("pc_ip", "");
        if (!savedIp.isEmpty()) {
            net.connect(savedIp, 9765, 9766);
        }
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) enterFullscreen();
    }

    private void enterFullscreen() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) {
                c.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                            | View.SYSTEM_UI_FLAG_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                            | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                            | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            );
        }
    }

    @Override
    public void onOpenSettings() {
        runOnUiThread(() -> {
            LinearLayout box = new LinearLayout(this);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(48, 28, 48, 12);

            TextView label = new TextView(this);
            label.setText("Fedora 45 PC IP (Hotspot or USB Tether)");
            box.addView(label);

            EditText ipInput = new EditText(this);
            ipInput.setHint("192.168.43.100");
            ipInput.setText(prefs.getString("pc_ip", "192.168.43.100"));
            ipInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
            box.addView(ipInput);

            new AlertDialog.Builder(this)
                    .setTitle("AirDeck · Fedora 45")
                    .setView(box)
                    .setPositiveButton("Connect", (d, w) -> {
                        String ip = ipInput.getText().toString().trim();
                        prefs.edit().putString("pc_ip", ip).apply();
                        net.connect(ip, 9765, 9766);
                    })
                    .setNeutralButton("Reset Layout", (d, w) -> deck.resetLayout())
                    .setNegativeButton("Close", null)
                    .show();
        });
    }

    @Override
    public void onEditNode(AirDeckView.Node node) {
        runOnUiThread(() -> {
            int l = deck.getLayer();
            LinearLayout box = new LinearLayout(this);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setPadding(48, 24, 48, 12);

            EditText lbl = new EditText(this);
            lbl.setHint("Label");
            lbl.setText(node.label[l]);
            box.addView(lbl);

            EditText cmb = new EditText(this);
            cmb.setHint("Shortcut (e.g. ctrl+c, super+d)");
            cmb.setText(node.combo[l]);
            box.addView(cmb);

            new AlertDialog.Builder(this)
                    .setTitle("Edit [" + node.slot + "] · L" + (l + 1))
                    .setView(box)
                    .setPositiveButton("Save", (d, w) -> {
                        String nl = lbl.getText().toString().trim();
                        String nc = cmb.getText().toString().trim();
                        if (!nl.isEmpty()) node.label[l] = nl.toUpperCase();
                        if (!nc.isEmpty()) node.combo[l] = nc;
                        deck.saveLayout();
                        deck.invalidate();
                    })
                    .setNegativeButton("Cancel", null)
                    .show();
        });
    }

    @Override
    public void onToggleMic() {
        if (mic.isRunning()) {
            mic.stop();
            deck.showNotice("MIC OFF");
            return;
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC);
            return;
        }
        mic.start();
        deck.showNotice("MIC LIVE");
    }

    @Override
    public boolean isMicRunning() {
        return mic != null && mic.isRunning();
    }

    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] results) {
        if (req == REQ_MIC && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            mic.start();
            deck.showNotice("MIC LIVE");
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (mic != null) mic.stop();
        if (net != null) net.disconnect();
    }
}
