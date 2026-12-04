package com.pizzatechnologies.ecclesia.connect;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;

import org.json.JSONException;
import org.json.JSONObject;

/**
 * App lock: the app asks for the phone's fingerprint, face or PIN when it opens and when it comes
 * back after GRACE_MS away. On by default; members can switch it off on their Profile page (which
 * asks for the fingerprint first). Phones without a screen lock are never locked.
 *
 * The church's pages talk to it through window.EcclesiaAndroid.lock(action, ""), action being
 * "status", "enable" or "disable"; the answer arrives as an "ecclesia-app-lock" event.
 */
final class AppLock {
    private static final String PREFS = "ecclesia_app_lock";
    private static final String KEY_ENABLED = "enabled";
    private static final long GRACE_MS = 30_000;
    private static final int AUTHENTICATORS =
        BiometricManager.Authenticators.BIOMETRIC_WEAK | BiometricManager.Authenticators.DEVICE_CREDENTIAL;

    private final FragmentActivity activity;
    private final WebView webView;
    private final SharedPreferences prefs;
    private final BiometricPrompt prompt;

    private View cover;
    private boolean locked;
    private boolean prompting;
    private boolean dismissed;
    private long stoppedAt;
    private Runnable onSuccess;
    private Runnable onFailure;

    AppLock(FragmentActivity activity, WebView webView) {
        this.activity = activity;
        this.webView = webView;
        this.prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        this.prompt = new BiometricPrompt(activity, ContextCompat.getMainExecutor(activity), new Callback());
        if (webView != null) {
            webView.addJavascriptInterface(new Bridge(), "EcclesiaAndroid");
        }
        if (isActive()) {
            lock();
        }
    }

    // ------------------------------------------------------------------ state

    boolean isEnabled() {
        return prefs.getBoolean(KEY_ENABLED, true);
    }

    boolean isAvailable() {
        try {
            return BiometricManager.from(activity).canAuthenticate(AUTHENTICATORS) == BiometricManager.BIOMETRIC_SUCCESS;
        } catch (RuntimeException e) {
            return false;
        }
    }

    private boolean isActive() {
        return isEnabled() && isAvailable();
    }

    // ------------------------------------------------------------------ activity lifecycle

    void onStop() {
        stoppedAt = SystemClock.elapsedRealtime();
    }

    void onStart() {
        if (stoppedAt > 0 && SystemClock.elapsedRealtime() - stoppedAt >= GRACE_MS && !prompting && isActive()) {
            dismissed = false;
            lock();
        }
        stoppedAt = 0;
    }

    void onResume() {
        if (locked && !prompting && !dismissed) {
            authenticateToUnlock();
        }
    }

    // ------------------------------------------------------------------ locking

    private void lock() {
        locked = true;
        if (cover == null) {
            cover = buildCover();
            activity.addContentView(cover, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        cover.setVisibility(View.VISIBLE);
        cover.bringToFront();
    }

    private void unlock() {
        locked = false;
        dismissed = false;
        if (cover != null) {
            cover.setVisibility(View.GONE);
        }
    }

    private void authenticateToUnlock() {
        if (!isAvailable()) {
            // The phone's screen lock was removed: never trap the member outside the app.
            unlock();
            return;
        }
        authenticate("Unlock Ecclesia Connect", this::unlock, () -> dismissed = true);
    }

    private void authenticate(String title, Runnable success, Runnable failure) {
        if (prompting) {
            return;
        }
        prompting = true;
        onSuccess = success;
        onFailure = failure;
        try {
            prompt.authenticate(new BiometricPrompt.PromptInfo.Builder()
                .setTitle(title)
                .setSubtitle("Use your fingerprint, face or phone PIN")
                .setAllowedAuthenticators(AUTHENTICATORS)
                .build());
        } catch (RuntimeException e) {
            prompting = false;
            if (locked) {
                unlock();
            }
            failure.run();
        }
    }

    private final class Callback extends BiometricPrompt.AuthenticationCallback {
        @Override
        public void onAuthenticationSucceeded(@NonNull BiometricPrompt.AuthenticationResult result) {
            prompting = false;
            Runnable done = onSuccess;
            onSuccess = onFailure = null;
            if (done != null) {
                done.run();
            }
        }

        @Override
        public void onAuthenticationError(int errorCode, @NonNull CharSequence errString) {
            prompting = false;
            Runnable failed = onFailure;
            onSuccess = onFailure = null;
            if (errorCode == BiometricPrompt.ERROR_NO_BIOMETRICS || errorCode == BiometricPrompt.ERROR_HW_NOT_PRESENT
                || errorCode == BiometricPrompt.ERROR_HW_UNAVAILABLE || errorCode == BiometricPrompt.ERROR_NO_DEVICE_CREDENTIAL) {
                // Nothing to unlock with: open the app rather than lock the member out.
                if (locked) {
                    unlock();
                }
            }
            if (failed != null) {
                failed.run();
            }
        }
    }

    // ------------------------------------------------------------------ the church's pages

    private final class Bridge {
        @JavascriptInterface
        public void lock(final String action, final String value) {
            activity.runOnUiThread(() -> handle(action == null ? "" : action));
        }
    }

    private void handle(String action) {
        switch (action) {
            case "enable":
                prefs.edit().putBoolean(KEY_ENABLED, true).apply();
                report(true, "");
                break;
            case "disable":
                if (!isEnabled() || !isAvailable()) {
                    prefs.edit().putBoolean(KEY_ENABLED, false).apply();
                    report(true, "");
                } else {
                    authenticate("Turn off the app lock",
                        () -> {
                            prefs.edit().putBoolean(KEY_ENABLED, false).apply();
                            report(true, "");
                        },
                        () -> report(false, "The app lock is still on."));
                }
                break;
            default:
                report(true, "");
        }
    }

    private void report(boolean ok, String message) {
        if (webView == null) {
            return;
        }
        JSONObject status = new JSONObject();
        try {
            status.put("available", isAvailable());
            status.put("enabled", isEnabled());
            status.put("ok", ok);
            status.put("message", message);
            status.put("graceSeconds", GRACE_MS / 1000);
        } catch (JSONException ignored) {
            // put() with plain values doesn't throw
        }
        webView.evaluateJavascript(
            "window.dispatchEvent(new CustomEvent('ecclesia-app-lock', {detail: " + status + "}));", null);
    }

    // ------------------------------------------------------------------ the lock screen

    private int dp(int value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, activity.getResources().getDisplayMetrics());
    }

    private View buildCover() {
        FrameLayout root = new FrameLayout(activity);
        root.setBackgroundColor(Color.parseColor("#0b1d51"));
        root.setClickable(true);
        root.setFocusable(true);

        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setPadding(dp(32), dp(32), dp(32), dp(32));

        ImageView icon = new ImageView(activity);
        icon.setImageResource(R.mipmap.ic_launcher);
        box.addView(icon, new LinearLayout.LayoutParams(dp(88), dp(88)));

        TextView title = new TextView(activity);
        title.setText("Ecclesia Connect is locked");
        title.setTextColor(Color.WHITE);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        title.setGravity(Gravity.CENTER);
        title.setPadding(0, dp(20), 0, dp(6));
        box.addView(title);

        TextView hint = new TextView(activity);
        hint.setText("Use your fingerprint, face or phone PIN to open it.");
        hint.setTextColor(Color.parseColor("#c9d3ef"));
        hint.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        hint.setGravity(Gravity.CENTER);
        box.addView(hint);

        Button unlock = new Button(activity);
        unlock.setText("Unlock");
        unlock.setAllCaps(false);
        unlock.setTextColor(Color.parseColor("#071541"));
        unlock.setBackgroundColor(Color.parseColor("#e2b43f"));
        unlock.setOnClickListener(v -> {
            dismissed = false;
            authenticateToUnlock();
        });
        LinearLayout.LayoutParams buttonParams = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        buttonParams.topMargin = dp(24);
        box.addView(unlock, buttonParams);

        root.addView(box, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        return root;
    }
}
