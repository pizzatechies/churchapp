package com.pizzatechnologies.ecclesia.connect;

import android.content.Intent;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebView;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    private AppLock appLock;
    private PictureInPicture pictureInPicture;
    // A page to open once the church's site is showing (from tapping the home-screen widget).
    private String pendingUrl;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WebView webView = getBridge() != null ? getBridge().getWebView() : null;
        appLock = new AppLock(this, webView);
        pictureInPicture = new PictureInPicture(this, webView);
        new ExternalLinks(this, webView);
        NextEventWidget.attach(this, webView);
        if (getBridge() != null) {
            getBridge().addWebViewListener(new WebViewListener() {
                @Override
                public void onPageLoaded(WebView view) {
                    openPendingUrl(view);
                }
            });
        }
        handleWidgetTap(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleWidgetTap(intent);
    }

    private void handleWidgetTap(Intent intent) {
        String url = intent != null ? intent.getStringExtra(NextEventWidget.EXTRA_OPEN_URL) : null;
        if (url == null || url.isEmpty()) {
            return;
        }
        intent.removeExtra(NextEventWidget.EXTRA_OPEN_URL);
        pendingUrl = url;
        WebView webView = getBridge() != null ? getBridge().getWebView() : null;
        if (webView != null) {
            openPendingUrl(webView);
        }
    }

    /** Opens the widget's page, but only on the church site the app is already showing. */
    private void openPendingUrl(WebView webView) {
        if (pendingUrl == null || webView == null) {
            return;
        }
        Uri target = Uri.parse(pendingUrl);
        Uri current = Uri.parse(webView.getUrl() == null ? "" : webView.getUrl());
        if (target.getHost() == null || !target.getHost().equalsIgnoreCase(current.getHost())) {
            return; // still starting up, or showing the church chooser: wait for the church's site
        }
        String url = pendingUrl;
        pendingUrl = null;
        if (!url.equals(webView.getUrl())) {
            webView.loadUrl(url);
        }
    }

    @Override
    public void onUserLeaveHint() {
        super.onUserLeaveHint();
        if (pictureInPicture != null) {
            pictureInPicture.onUserLeaveHint();
        }
    }

    @Override
    public void onPictureInPictureModeChanged(boolean isInPictureInPictureMode, Configuration newConfig) {
        super.onPictureInPictureModeChanged(isInPictureInPictureMode, newConfig);
        if (pictureInPicture != null) {
            pictureInPicture.onModeChanged(isInPictureInPictureMode);
        }
    }

    @Override
    public void onStart() {
        super.onStart();
        if (appLock != null) {
            appLock.onStart();
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        if (appLock != null) {
            appLock.onResume();
        }
    }

    @Override
    public void onStop() {
        super.onStop();
        if (appLock != null) {
            appLock.onStop();
        }
    }
}
