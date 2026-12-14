package io.github.mey3rnery.quanta;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.webkit.CookieManager;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * With the app closed, asks the hub from time to time whether there is something new. Nothing passes through Google or anybody else:
 * the price is that a notice takes up to a quarter of an hour, the least Android allows, and longer when it is saving battery.
 */
public class Bells extends JobService {
    private static final int JOB = 1;
    private static final String NOTICES = "avisos", CHAT = "mensagens";
    /** The window is open: the page shows its own notices. */
    static volatile boolean watching;

    static void plan(Context c) {
        JobScheduler s = c.getSystemService(JobScheduler.class);
        if (s.getPendingJob(JOB) != null) return;
        s.schedule(new JobInfo.Builder(JOB, new ComponentName(c, Bells.class)).setPeriodic(15 * 60_000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    private volatile Thread work;

    @Override
    public boolean onStartJob(JobParameters p) {
        Context app = getApplicationContext();
        work = new Thread(() -> {
            try {
                if (!watching && new File(getFilesDir(), "hub-do-laboratorio.json").exists()) ask(app);
            } catch (Exception ignored) {
                // no hub near now: next time
            }
            jobFinished(p, false);
        });
        work.start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters p) {
        if (work != null) work.interrupt();
        return false;
    }

    private static void ask(Context c) throws Exception {
        Link.start(c, c.getFilesDir().getPath());
        String base = null;
        for (int i = 0; i < 60 && base == null; i++) {
            JSONObject now = new JSONObject(Link.ask("state", "", "", "")).getJSONObject("ok");
            String view = now.getString("view");
            if (view.equals("connected")) base = "http://localhost:" + now.getInt("port");
            else if (!view.equals("looking")) return;
            else Thread.sleep(1000);
        }
        String cookie = base == null ? null : CookieManager.getInstance().getCookie(base);
        if (cookie == null) return; // nobody logged in
        SharedPreferences kept = c.getSharedPreferences("avisos", MODE_PRIVATE);
        JSONObject news = get(base + "/api/notifications/phone?after=" + kept.getInt("last", -1) + "&after_message=" + kept.getInt("message", -1), cookie);
        if (news == null || watching) return;
        channels(c);
        show(c, news.getJSONArray("items"), NOTICES);
        show(c, news.getJSONArray("chats"), CHAT);
        kept.edit().putInt("last", news.getInt("last")).putInt("message", news.getInt("last_message")).apply();
    }

    private static JSONObject get(String url, String cookie) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        try {
            h.setConnectTimeout(15_000);
            h.setReadTimeout(30_000);
            h.setRequestProperty("Cookie", cookie);
            if (h.getResponseCode() != 200) return null;
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try (InputStream in = h.getInputStream()) {
                byte[] part = new byte[8192];
                for (int n; (n = in.read(part)) > 0; ) out.write(part, 0, n);
            }
            return new JSONObject(out.toString("UTF-8"));
        } finally {
            h.disconnect();
        }
    }

    private static void channels(Context c) {
        boolean pt = c.getResources().getConfiguration().getLocales().get(0).getLanguage().equals("pt");
        NotificationManager m = c.getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel(NOTICES, pt ? "Avisos do laboratório" : "Laboratory notices", NotificationManager.IMPORTANCE_DEFAULT));
        m.createNotificationChannel(new NotificationChannel(CHAT, pt ? "Mensagens" : "Messages", NotificationManager.IMPORTANCE_HIGH));
    }

    private static void show(Context c, JSONArray all, String channel) throws Exception {
        NotificationManager m = c.getSystemService(NotificationManager.class);
        for (int i = 0; i < all.length(); i++) {
            JSONObject n = all.getJSONObject(i);
            String text = n.getString("text");
            int id = n.getInt("id");
            Intent open = new Intent(c, MainActivity.class).setAction("abrir-" + channel + id).putExtra("go", n.getString("link")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            m.notify(channel, id, new Notification.Builder(c, channel).setSmallIcon(R.drawable.bell).setColor(c.getColor(R.color.brand)).setContentTitle(n.getString("title")).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true).setVisibility(Notification.VISIBILITY_PRIVATE)
                .setContentIntent(PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build());
        }
    }
}
