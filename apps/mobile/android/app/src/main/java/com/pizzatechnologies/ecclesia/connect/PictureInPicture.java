package com.pizzatechnologies.ecclesia.connect;

import android.app.Activity;
import android.app.PictureInPictureParams;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Rational;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

/**
 * Picture-in-picture for sermon videos: while a video plays, leaving the app (home button or swipe)
 * shrinks it to a small floating window instead of stopping it. The sermon page reports playing
 * and paused through window.EcclesiaPip.playing(true|false), and is told when the window opens or
 * closes with an "ecclesia-pip" event, so it can show just the video in it.
 */
final class PictureInPicture {
    private final Activity activity;
    private final WebView webView;
    private boolean playing;

    PictureInPicture(Activity activity, WebView webView) {
        this.activity = activity;
        this.webView = webView;
        if (webView != null) {
            webView.addJavascriptInterface(new Bridge(), "EcclesiaPip");
        }
    }

    private boolean supported() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            && activity.getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE);
    }

    private PictureInPictureParams params(boolean autoEnter) {
        PictureInPictureParams.Builder builder = new PictureInPictureParams.Builder().setAspectRatio(new Rational(16, 9));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            // Android 12+: go into the window by itself when leaving the app, with a smooth animation.
            builder.setAutoEnterEnabled(autoEnter);
            builder.setSeamlessResizeEnabled(false);
        }
        return builder.build();
    }

    private void setPlaying(boolean on) {
        playing = on;
        if (!supported()) {
            return;
        }
        try {
            activity.setPictureInPictureParams(params(on));
        } catch (RuntimeException ignored) {
            // Some devices refuse picture-in-picture: the video just stops when leaving, as before.
        }
    }

    /** Android 8 to 11: open the window when the member leaves the app while a video plays. */
    void onUserLeaveHint() {
        if (!playing || !supported() || Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            return;
        }
        try {
            activity.enterPictureInPictureMode(params(false));
        } catch (RuntimeException ignored) {
            // Not allowed right now (for example while a dialog is open).
        }
    }

    void onModeChanged(boolean inWindow) {
        if (webView != null) {
            webView.evaluateJavascript(
                "window.dispatchEvent(new CustomEvent('ecclesia-pip', {detail: {active: " + inWindow + "}}));", null);
        }
    }

    private final class Bridge {
        @JavascriptInterface
        public void playing(final boolean on) {
            activity.runOnUiThread(() -> setPlaying(on));
        }
    }
}
