package com.pizzatechnologies.ecclesia.connect;

import android.os.Bundle;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private AppLock appLock;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        appLock = new AppLock(this, getBridge() != null ? getBridge().getWebView() : null);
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
