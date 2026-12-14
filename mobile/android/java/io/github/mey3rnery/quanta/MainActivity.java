package io.github.mey3rnery.quanta;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.provider.Settings;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.json.JSONObject;

/**
 * Quanta on the phone: a window to the lab's hub. The first page (find a hub, type or scan the code) comes with the app; all
 * the others are Quanta's own, which Link brings, encrypted, to http://localhost.
 */
public class MainActivity extends Activity {
    /** Nobody owns this address: everything asked of it is answered here, in shouldInterceptRequest. https, or there is no camera. */
    private static final String FIRST = "https://inicio.quanta/";
    private static final int FILE = 1, ASK_WEB = 2, ASK_FILE = 3, ASK_BELLS = 4;

    private final Handler clock = new Handler(Looper.getMainLooper());
    /** Only the first page knows it, so only it can give orders to the app. */
    private final String token = new java.math.BigInteger(130, new SecureRandom()).toString(32);
    private FrameLayout root;
    private WebView web;
    private WifiManager.MulticastLock mdns;
    private volatile String invite;
    private ValueCallback<Uri[]> choosing;
    private WebChromeClient.FileChooserParams wanted;
    private Uri photo;
    private PermissionRequest waiting;
    private boolean leaving;
    /** The page a notice asked for, until the hub answers. */
    private String go;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        root = new FrameLayout(this);
        setContentView(root);
        root.setOnApplyWindowInsetsListener((v, in) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets i = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            }
            v.setPadding(in.getSystemWindowInsetLeft(), in.getSystemWindowInsetTop(), in.getSystemWindowInsetRight(), in.getSystemWindowInsetBottom());
            return in.consumeSystemWindowInsets();
        });
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        paint();
        mdns = getApplicationContext().getSystemService(WifiManager.class).createMulticastLock("quanta");
        mdns.setReferenceCounted(false);
        Link.start(getApplicationContext(), getFilesDir().getPath());
        // Android brings the app back with the request it was first opened with: an invitation already used must not come up again
        if (saved == null && (getIntent().getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) read(getIntent());
        window();
    }

    private boolean dark() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** The strips behind the clock and the buttons, in the colour of the page. */
    private void paint() {
        root.setBackgroundColor(dark() ? Color.rgb(36, 36, 36) : Color.WHITE);
        if (Build.VERSION.SDK_INT >= 30) {
            int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            WindowInsetsController c = getWindow().getDecorView().getWindowInsetsController();
            if (c != null) c.setSystemBarsAppearance(dark() ? 0 : light, light);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(dark() ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        }
    }

    private void window() {
        // only in the build for the virtual phone
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) WebView.setWebContentsDebuggingEnabled(true);
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setSupportMultipleWindows(true);
        s.setJavaScriptCanOpenWindowsAutomatically(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setTextZoom(100); // the page has its own sizes; the system's zoom breaks the notebook's layout
        web.addJavascriptInterface(new Page(), "QuantaPhone");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, type, size) -> {
            if (url.startsWith("http://localhost:")) new Thread(() -> download(url, disposition, type)).start();
            else if (!url.startsWith("blob:")) outside(Uri.parse(url)); // blob: the page hands it over (PAGE)
        });
        web.loadUrl(FIRST);
    }

    private boolean here() {
        String u = web.getUrl();
        return u == null || u.startsWith(FIRST);
    }

    // ------------------------------------------------------------ opening, leaving, coming back

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (read(intent)) choose();
        else if (go != null && !here()) arrive(web.getUrl());
    }

    /** An invitation only fills the form: the person still has to say yes. */
    private boolean read(Intent i) {
        String page = i == null ? null : i.getStringExtra("go");
        if (page != null && page.matches("/(?!/).*")) go = page; // only a page of Quanta
        Uri u = i == null ? null : i.getData();
        if (u == null || !"quanta".equals(u.getScheme())) return false;
        invite = u.toString();
        Link.ask("choose", "", "", "");
        return true;
    }

    private void arrive(String now) {
        Uri u = Uri.parse(now);
        String to = u.getScheme() + "://" + u.getAuthority() + go;
        go = null;
        web.loadUrl(to);
    }

    private void choose() {
        Link.ask("choose", "", "", "");
        web.loadUrl(FIRST);
    }

    @Override
    protected void onStart() {
        super.onStart();
        mdns.acquire();
        web.onResume();
        Bells.watching = true;
        getSystemService(NotificationManager.class).cancelAll();
        clock.post(watch);
    }

    @Override
    protected void onStop() {
        clock.removeCallbacks(watch);
        mdns.release();
        Bells.watching = false;
        CookieManager.getInstance().flush();
        super.onStop();
    }

    /** Removed from the hub while a page of it is open: the first page explains. */
    private final Runnable watch = new Runnable() {
        @Override public void run() {
            if (!here()) {
                bells(); // the login happens inside the page, which says nothing
                try {
                    String view = new JSONObject(Link.ask("state", "", "", "")).getJSONObject("ok").getString("view");
                    if (view.equals("refused") || view.equals("failed")) web.loadUrl(FIRST);
                } catch (Exception ignored) { }
            }
            clock.postDelayed(this, 2000);
        }
    };

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        paint();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (!here() && web.canGoBack()) web.goBack();
        else moveTaskToBack(true);
    }

    @Override
    protected void onDestroy() {
        clock.removeCallbacksAndMessages(null);
        root.removeAllViews();
        web.destroy();
        super.onDestroy();
    }

    /** Asked once, when the laboratory is on the screen; afterwards it is in the phone's settings. */
    private void bells() {
        Bells.plan(getApplicationContext());
        if (Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        SharedPreferences kept = getSharedPreferences("avisos", MODE_PRIVATE);
        if (kept.getBoolean("asked", false) || CookieManager.getInstance().getCookie("http://localhost") == null) return;
        kept.edit().putBoolean("asked", true).apply();
        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, ASK_BELLS);
    }

    private void say(String text) {
        runOnUiThread(() -> Toast.makeText(this, text, Toast.LENGTH_LONG).show());
    }

    private String word(String pt, String en) {
        return getResources().getConfiguration().getLocales().get(0).getLanguage().equals("pt") ? pt : en;
    }

    private void outside(Uri u) {
        String s = u.getScheme();
        if (!"http".equals(s) && !"https".equals(s) && !"mailto".equals(s) && !"tel".equals(s)) return;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (Exception e) {
            say(word("Nenhum aplicativo abre este link.", "No app opens this link."));
        }
    }

    // ------------------------------------------------------------ the pages

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if ("quanta-app".equals(u.getScheme())) {
                if ("trocar".equals(u.getSchemeSpecificPart())) choose();
                return true;
            }
            if ("localhost".equals(u.getHost()) || u.toString().startsWith(FIRST)) return false;
            if (!r.isForMainFrame()) return false;
            outside(u);
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
            if (!"inicio.quanta".equals(r.getUrl().getHost())) return null;
            try {
                return answer(r.getUrl());
            } catch (Exception e) {
                return give("text/plain", String.valueOf(e).getBytes(StandardCharsets.UTF_8));
            }
        }

        @Override
        public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) {
            v.evaluateJavascript(PAGE, null);
        }

        @Override
        public void onPageFinished(WebView v, String url) {
            v.evaluateJavascript(PAGE, null);
            boolean first = url.startsWith(FIRST);
            if (leaving && !first) v.clearHistory(); // "back" never returns to the first page
            leaving = first;
            if (first || !"localhost".equals(Uri.parse(url).getHost())) return;
            if (go != null && !url.contains("ticket=")) arrive(url);
        }

        @Override
        public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame() && !r.getUrl().toString().startsWith(FIRST)) clock.postDelayed(() -> web.loadUrl(FIRST), 600);
        }

        @Override
        public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            // the system took the memory back: same page again, in a new window
            root.removeView(v);
            v.destroy();
            window();
            return true;
        }
    }

    private WebResourceResponse give(String type, byte[] body) {
        return new WebResourceResponse(type, "utf-8", 200, "OK", Map.of("Cache-Control", "no-store"), new ByteArrayInputStream(body));
    }

    private WebResourceResponse answer(Uri u) throws Exception {
        String path = u.getPath() == null ? "/" : u.getPath();
        if (path.startsWith("/pedido/")) {
            if (!token.equals(u.getQueryParameter("token"))) return give("application/json", "{\"error\":\"não permitido\"}".getBytes(StandardCharsets.UTF_8));
            String what = path.substring(8);
            String out = Link.ask(what, or(u.getQueryParameter("hub")), or(u.getQueryParameter("text")), device());
            if (what.equals("how") && invite != null) {
                JSONObject o = new JSONObject(out);
                o.getJSONObject("ok").put("invite", invite);
                invite = null;
                out = o.toString();
            }
            return give("application/json", out.getBytes(StandardCharsets.UTF_8));
        }
        boolean script = path.equals("/jsqr.js");
        if (!script && !path.equals("/")) return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null, new ByteArrayInputStream(new byte[0]));
        byte[] body;
        try (InputStream in = getAssets().open(script ? "jsqr.js" : "index.html")) {
            body = all(in);
        }
        if (!script) body = new String(body, StandardCharsets.UTF_8).replace("%TOKEN%", token).getBytes(StandardCharsets.UTF_8);
        return give(script ? "text/javascript" : "text/html", body);
    }

    private static String or(String s) { return s == null ? "" : s; }

    private String device() {
        String name = Settings.Global.getString(getContentResolver(), Settings.Global.DEVICE_NAME);
        return name == null || name.trim().isEmpty() ? Build.MANUFACTURER + " " + Build.MODEL : name;
    }

    private final class Chrome extends WebChromeClient {
        @Override
        public boolean onCreateWindow(WebView v, boolean dialog, boolean gesture, Message result) {
            // the address only appears when the new window tries to open it
            WebView ghost = new WebView(MainActivity.this);
            ghost.setWebViewClient(new WebViewClient() {
                @Override
                public boolean shouldOverrideUrlLoading(WebView g, WebResourceRequest r) {
                    Uri u = r.getUrl();
                    if ("localhost".equals(u.getHost())) web.loadUrl(u.toString());
                    else outside(u);
                    clock.post(g::destroy);
                    return true;
                }
            });
            ((WebView.WebViewTransport) result.obj).setWebView(ghost);
            result.sendToTarget();
            return true;
        }

        @Override
        public void onPermissionRequest(PermissionRequest r) {
            String host = r.getOrigin().getHost();
            if (!"localhost".equals(host) && !"inicio.quanta".equals(host)) { r.deny(); return; }
            List<String> need = new ArrayList<>();
            for (String w : r.getResources()) {
                String p = w.equals(PermissionRequest.RESOURCE_VIDEO_CAPTURE) ? Manifest.permission.CAMERA
                    : w.equals(PermissionRequest.RESOURCE_AUDIO_CAPTURE) ? Manifest.permission.RECORD_AUDIO : null;
                if (p == null) { r.deny(); return; }
                if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) need.add(p);
            }
            if (need.isEmpty()) { r.grant(r.getResources()); return; }
            waiting = r;
            requestPermissions(need.toArray(new String[0]), ASK_WEB);
        }

        @Override
        public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
            if (choosing != null) choosing.onReceiveValue(null);
            choosing = cb;
            wanted = params;
            if (pictures() && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) requestPermissions(new String[]{Manifest.permission.CAMERA}, ASK_FILE);
            else pick();
            return true;
        }
    }

    // ------------------------------------------------------------ files in

    private boolean pictures() {
        for (String a : wanted.getAcceptTypes()) if (a.startsWith("image/")) return true;
        return false;
    }

    private void pick() {
        Intent files = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE);
        List<String> types = new ArrayList<>();
        for (String a : wanted.getAcceptTypes()) for (String t : a.split(",")) if (!t.trim().isEmpty()) types.add(t.trim());
        boolean plain = !types.isEmpty() && types.stream().allMatch(t -> t.contains("/"));
        files.setType(plain && types.size() == 1 ? types.get(0) : "*/*"); // ".cif" and the like mean nothing to Android: show everything
        if (plain && types.size() > 1) files.putExtra(Intent.EXTRA_MIME_TYPES, types.toArray(new String[0]));
        files.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, wanted.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
        Intent camera = null;
        photo = null;
        if (pictures() && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DISPLAY_NAME, "quanta-" + System.currentTimeMillis() + ".jpg");
            v.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
            v.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Quanta");
            try {
                photo = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
                camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, photo)
                    .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                camera.setClipData(ClipData.newRawUri("", photo));
            } catch (Exception e) { photo = null; }
        }
        Intent ask = wanted.isCaptureEnabled() && camera != null ? camera : Intent.createChooser(files, null);
        if (camera != null && ask != camera) ask.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
        try {
            startActivityForResult(ask, FILE);
        } catch (Exception e) {
            chosen(null);
        }
    }

    private void chosen(Uri[] uris) {
        if (choosing != null) choosing.onReceiveValue(uris);
        choosing = null;
    }

    @Override
    protected void onActivityResult(int what, int result, Intent data) {
        super.onActivityResult(what, result, data);
        if (what != FILE) return;
        Uri[] out = null;
        if (result == RESULT_OK) {
            ClipData many = data == null ? null : data.getClipData();
            if (data != null && data.getData() != null && many == null) out = new Uri[]{data.getData()};
            else if (many != null && many.getItemCount() > 0 && !many.getItemAt(0).getUri().equals(photo)) {
                out = new Uri[many.getItemCount()];
                for (int i = 0; i < out.length; i++) out[i] = many.getItemAt(i).getUri();
            } else if (photo != null) out = new Uri[]{photo};
        }
        boolean used = out != null && photo != null && out[0].equals(photo);
        if (photo != null && !used) getContentResolver().delete(photo, null, null); // the empty place kept for the camera
        photo = null;
        chosen(out);
    }

    @Override
    public void onRequestPermissionsResult(int what, String[] names, int[] given) {
        if (what == ASK_FILE) { if (choosing != null) pick(); return; }
        if (what != ASK_WEB || waiting == null) return;
        boolean all = given.length > 0;
        for (int g : given) all &= g == PackageManager.PERMISSION_GRANTED;
        if (all) waiting.grant(waiting.getResources()); else waiting.deny();
        waiting = null;
    }

    // ------------------------------------------------------------ files out

    /** What a page can't do in here by itself: save a file it made, and print. */
    private static final String PAGE = "(()=>{if(window.__quantaPhone)return;window.__quantaPhone=1;window.print=()=>QuantaPhone.print();"
        + "const keep=async a=>{const b=await(await fetch(a.href)).blob(),r=new FileReader();r.onload=()=>QuantaPhone.save(a.download||'arquivo',b.type||'',String(r.result).split(',')[1]||'');r.readAsDataURL(b)};"
        + "const ours=a=>a&&a.href&&a.href.startsWith('blob:')&&a.hasAttribute('download');"
        + "const click=HTMLAnchorElement.prototype.click;HTMLAnchorElement.prototype.click=function(){ours(this)?keep(this):click.call(this)};"
        + "addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('a');if(ours(a)){e.preventDefault();keep(a)}},true)})()";

    private final class Page {
        @JavascriptInterface
        public void save(String name, String type, String base64) {
            new Thread(() -> {
                try {
                    keep(name, type, new ByteArrayInputStream(Base64.decode(base64, Base64.DEFAULT)));
                } catch (Exception e) { say(word("O arquivo não pôde ser salvo.", "The file could not be saved.")); }
            }).start();
        }

        @JavascriptInterface
        public void print() {
            runOnUiThread(() -> getSystemService(PrintManager.class).print("Quanta", web.createPrintDocumentAdapter("Quanta"), new PrintAttributes.Builder().build()));
        }
    }

    private void download(String url, String disposition, String type) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) c.setRequestProperty("Cookie", cookie);
            if (c.getResponseCode() != 200) throw new IOException("" + c.getResponseCode());
            keep(name(disposition != null && !disposition.isEmpty() ? disposition : c.getHeaderField("Content-Disposition"), url), type, c.getInputStream());
        } catch (Exception e) {
            say(word("O arquivo não pôde ser baixado.", "The file could not be downloaded."));
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** The accented name (filename*) when there is one. */
    static String name(String disposition, String url) throws IOException {
        if (disposition != null) {
            Matcher m = Pattern.compile("filename\\*=(?:utf-8|UTF-8)''([^;]+)").matcher(disposition);
            if (m.find()) return URLDecoder.decode(m.group(1).replace("+", "%2B"), "UTF-8");
            m = Pattern.compile("filename=\"?([^\";]+)").matcher(disposition);
            if (m.find()) return m.group(1);
        }
        String last = Uri.parse(url).getLastPathSegment();
        return last == null || last.isEmpty() ? "arquivo" : last;
    }

    private void keep(String name, String type, InputStream from) throws IOException {
        name = name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]+", " ").trim();
        int dot = name.lastIndexOf('.');
        String known = dot < 0 ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substring(dot + 1).toLowerCase());
        // Android adds an extension of its own when the type doesn't match the name: ".cif" must stay ".cif"
        String mime = known != null ? known : dot > 0 ? "application/octet-stream" : type == null || type.isEmpty() ? "application/octet-stream" : type.split(";")[0];
        ContentValues v = new ContentValues();
        v.put(MediaStore.Downloads.DISPLAY_NAME, name.isEmpty() ? "arquivo" : name);
        v.put(MediaStore.Downloads.MIME_TYPE, mime);
        v.put(MediaStore.Downloads.IS_PENDING, 1);
        Uri to = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
        if (to == null) throw new IOException("sem lugar");
        try (InputStream in = from; OutputStream out = getContentResolver().openOutputStream(to)) {
            copy(in, out);
        } catch (IOException | RuntimeException e) {
            getContentResolver().delete(to, null, null);
            throw e;
        }
        v.clear();
        v.put(MediaStore.Downloads.IS_PENDING, 0);
        getContentResolver().update(to, v, null, null);
        say(word("Salvo em Downloads: ", "Saved in Downloads: ") + name);
        if (mime.equals("application/pdf")) runOnUiThread(() -> {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(to, mime).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
            } catch (Exception ignored) { }
        });
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] part = new byte[65536];
        for (int n; (n = in.read(part)) > 0; ) out.write(part, 0, n);
    }

    private static byte[] all(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        copy(in, out);
        return out.toByteArray();
    }
}
