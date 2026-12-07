package com.pizzatechnologies.ecclesia.connect;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * The "Up next" home-screen widget: the church's gathering that is on now or next, and the one after.
 *
 * The members app hands the coming four weeks of gatherings to the app on every page
 * (window.EcclesiaWidget.update, see portal/base.html and portal/widget.py). The widget works out what is
 * on from those times by itself, so it stays right without the app being opened. It refreshes every 30
 * minutes and when a gathering starts or ends. Tapping it opens the app on the Events page.
 */
public class NextEventWidget extends AppWidgetProvider {
    static final String EXTRA_OPEN_URL = "ecclesia_open_url";
    private static final String PREFS = "ecclesia_widget";
    private static final String KEY_DATA = "data";
    private static final long MINUTE = 60_000L;

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        render(context, manager, ids);
    }

    /** Called by the members app's pages (through the app) with the latest gatherings. */
    static void store(Context context, String json) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (json == null || json.equals(prefs.getString(KEY_DATA, null))) {
            return;
        }
        prefs.edit().putString(KEY_DATA, json).apply();
        refresh(context);
    }

    static void refresh(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, NextEventWidget.class));
        if (ids.length > 0) {
            render(context, manager, ids);
        }
    }

    // ------------------------------------------------------------------ what it shows

    static final class Item {
        String title = "", at = "", until = "", day = "", date = "", where = "";
        long start, end;
        boolean online;
    }

    static final class Display {
        String church = "", kicker = "", title = "", when = "", where = "", then = "", url = "";
        boolean live;
        long nextChange; // when what it shows changes next (0: no need)
    }

    static Display compute(String json, long now) {
        Display d = new Display();
        JSONObject data;
        try {
            data = new JSONObject(json == null ? "{}" : json);
        } catch (JSONException e) {
            data = new JSONObject();
        }
        d.church = data.optString("church", "");
        d.url = data.optString("url", "");
        if (data.optBoolean("signedOut", false)) {
            d.title = "Sign in to see your church's events";
            return d;
        }
        List<Item> items = new ArrayList<>();
        JSONArray list = data.optJSONArray("events");
        if (list == null) {
            d.title = "Open the app to see your church's events";
            return d;
        }
        for (int i = 0; i < list.length(); i++) {
            JSONObject o = list.optJSONObject(i);
            if (o == null) continue;
            Item it = new Item();
            it.title = o.optString("title", "");
            it.at = o.optString("at", "");
            it.until = o.optString("until", "");
            it.day = o.optString("day", "");
            it.date = o.optString("date", "");
            it.where = o.optString("where", "");
            it.online = o.optBoolean("online", false);
            it.start = o.optLong("start", 0);
            it.end = o.optLong("end", 0);
            if (it.end > now) items.add(it);
        }
        if (items.isEmpty()) {
            d.title = list.length() == 0 ? "No events coming up" : "Open the app to see what's next";
            return d;
        }
        Item first = items.get(0);
        d.live = first.start <= now;
        d.kicker = d.live ? "HAPPENING NOW" : "UP NEXT";
        d.title = first.title;
        d.when = d.live ? "Until " + first.until : relative(first, now);
        d.where = first.where;
        if (items.size() > 1) {
            Item next = items.get(1);
            boolean sameDay = sameDay(next.start, first.start);
            d.then = "Then: " + next.title + " · " + (sameDay ? "" : next.day + " ") + next.at;
        }
        d.nextChange = d.live ? first.end : Math.min(first.start, nextMidnight(now));
        return d;
    }

    private static String relative(Item it, long now) {
        int days = dayDiff(now, it.start);
        if (days == 0) {
            Calendar c = Calendar.getInstance();
            c.setTimeInMillis(it.start);
            return (c.get(Calendar.HOUR_OF_DAY) >= 17 ? "Tonight" : "Today") + " at " + it.at;
        }
        if (days == 1) return "Tomorrow at " + it.at;
        if (days < 7) return new SimpleDateFormat("EEEE", Locale.ENGLISH).format(new Date(it.start)) + " at " + it.at;
        return it.day + " " + it.date + " at " + it.at;
    }

    private static int dayDiff(long from, long to) {
        Calendar a = startOfDay(from), b = startOfDay(to);
        return (int) Math.round((b.getTimeInMillis() - a.getTimeInMillis()) / 86_400_000.0);
    }

    private static boolean sameDay(long x, long y) {
        return dayDiff(x, y) == 0;
    }

    private static Calendar startOfDay(long t) {
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(t);
        c.set(Calendar.HOUR_OF_DAY, 0);
        c.set(Calendar.MINUTE, 0);
        c.set(Calendar.SECOND, 0);
        c.set(Calendar.MILLISECOND, 0);
        return c;
    }

    private static long nextMidnight(long now) {
        Calendar c = startOfDay(now);
        c.add(Calendar.DAY_OF_MONTH, 1);
        return c.getTimeInMillis();
    }

    // ------------------------------------------------------------------ drawing it

    private static void render(Context context, AppWidgetManager manager, int[] ids) {
        String json = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY_DATA, null);
        long now = System.currentTimeMillis();
        Display d = compute(json, now);

        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_next_event);
        views.setInt(R.id.widget_root, "setBackgroundResource", d.live ? R.drawable.widget_background_live : R.drawable.widget_background);
        views.setTextViewText(R.id.widget_church, d.church.isEmpty() ? context.getString(R.string.app_name) : d.church);
        setText(views, R.id.widget_kicker, d.kicker);
        views.setTextColor(R.id.widget_kicker, d.live ? 0xFFD1F5E0 : 0xFFF0CD72);
        views.setTextViewText(R.id.widget_title, d.title);
        setText(views, R.id.widget_when, d.when);
        setText(views, R.id.widget_where, d.where);
        setText(views, R.id.widget_then, d.then);

        Intent open = new Intent(context, MainActivity.class);
        open.setAction(Intent.ACTION_VIEW);
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if (!d.url.isEmpty()) open.putExtra(EXTRA_OPEN_URL, d.url);
        PendingIntent tap = PendingIntent.getActivity(context, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widget_root, tap);

        manager.updateAppWidget(ids, views);
        schedule(context, ids, d.nextChange, now);
    }

    private static void setText(RemoteViews views, int id, String text) {
        views.setTextViewText(id, text);
        views.setViewVisibility(id, text == null || text.isEmpty() ? View.GONE : View.VISIBLE);
    }

    /** Refresh when the gathering starts or ends (or at midnight, for "Today" and "Tomorrow"). */
    private static void schedule(Context context, int[] ids, long when, long now) {
        AlarmManager alarms = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (alarms == null) return;
        Intent update = new Intent(context, NextEventWidget.class);
        update.setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE);
        update.putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids);
        PendingIntent pending = PendingIntent.getBroadcast(context, 1, update,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        alarms.cancel(pending);
        if (when > now) {
            alarms.set(AlarmManager.RTC, when + MINUTE / 2, pending); // inexact: no special permission needed
        }
    }

    // ------------------------------------------------------------------ the pages' side

    /** window.EcclesiaWidget.update(json), called by the members app's pages. */
    static void attach(final Context context, WebView webView) {
        if (webView == null) return;
        final Context app = context.getApplicationContext();
        webView.addJavascriptInterface(new Object() {
            @JavascriptInterface
            public void update(String json) {
                if (json != null && json.length() < 200_000) {
                    store(app, json);
                }
            }
        }, "EcclesiaWidget");
    }
}
