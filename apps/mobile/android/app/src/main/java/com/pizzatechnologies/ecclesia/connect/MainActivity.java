package com.pizzatechnologies.ecclesia.connect;

import android.content.res.Configuration;
import android.os.Bundle;
import android.webkit.WebView;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private AppLock appLock;
    private PictureInPicture pictureInPicture;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WebView webView = getBridge() != null ? getBridge().getWebView() : null;
        appLock = new AppLock(this, webView);
        pictureInPicture = new PictureInPicture(this, webView);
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
