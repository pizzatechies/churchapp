package com.pizzatechnologies.ecclesia.connect;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

/**
 * Opens links to other websites (Google Meet, Google Maps, calendars) in the phone's own apps or browser
 * instead of inside the church app. The pages call EcclesiaLinks.open(url) for links marked to open
 * outside (static/js/app.js); only web addresses are opened.
 */
final class ExternalLinks {
    private final Activity activity;

    ExternalLinks(Activity activity, WebView webView) {
        this.activity = activity;
        if (webView != null) {
            webView.addJavascriptInterface(new Bridge(), "EcclesiaLinks");
        }
    }

    private void open(String url) {
        Uri uri = Uri.parse(url == null ? "" : url);
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
        if (!scheme.equals("https") && !scheme.equals("http")) {
            return;
        }
        Intent intent = new Intent(Intent.ACTION_VIEW, uri);
        intent.addCategory(Intent.CATEGORY_BROWSABLE);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            activity.startActivity(intent);
        } catch (ActivityNotFoundException ignored) {
            // No browser at all: nothing to open it with.
        }
    }

    private final class Bridge {
        @JavascriptInterface
        public void open(final String url) {
            activity.runOnUiThread(() -> ExternalLinks.this.open(url));
        }
    }
}
