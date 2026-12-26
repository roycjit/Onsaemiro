package com.onsaemiro.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.speech.tts.TextToSpeech;
import android.text.InputType;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.ValueCallback;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;

import java.io.File;
import java.util.Locale;

/**
 * A thin WebView shell around the Onsaemiro phone web app served by the Base.
 * It adds no product behaviour: the app itself is the same HTML/JS/Service Worker
 * as the iPhone PWA, loaded over HTTPS from the Mac on the home network.
 *
 * The home certificate authority is bundled into this APK at build time (res/raw)
 * and trusted only inside the WebView through the network security config, so the
 * phone does not need to install the CA system-wide. Cleartext traffic is refused.
 */
public class MainActivity extends Activity {
    private static final String PREFS = "onsaemiro";
    private static final String KEY_BASE = "base_url";
    private static final String TOKEN_KEY = "onsaemiroToken";
    private static final int REQUEST_MIC = 1;
    private static final int REQUEST_FILE = 2;
    private static final int REQUEST_CAPTURE = 3;

    private WebView webView;
    private PermissionRequest pendingMic;
    private AlertDialog baseDialog;
    private String pendingToken;
    private ValueCallback<Uri[]> filePathCallback;
    private Uri cameraUri;
    private TextToSpeech tts;
    private boolean ttsReady = false;
    private String pendingSpeakText;
    private String pendingSpeakLang;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // Let the window extend behind the status bar / display cutout so the theme's
        // status bar colour applies instead of a black cutout band above the app.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(lp);
        }

        webView = new WebView(this);
        FrameLayout root = new FrameLayout(this);
        root.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            s.setSafeBrowsingEnabled(true);
        }

        webView.addJavascriptInterface(new Bridge(), "OnsaemiroAndroid");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                injectHeaderHook();
                applyPendingToken();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    showBaseDialog("The Base did not answer. Check home Wi-Fi and that the Mac is awake, or change the address.");
                }
            }

            @Override
            public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                handler.cancel();
                showBaseDialog("The Base certificate was not accepted. On the Mac, run scripts/make_certs.py with the Mac's current address, then check the address here.");
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String scheme = uri.getScheme() == null ? "" : uri.getScheme();
                if (!scheme.equals("https") && !scheme.equals("http")) {
                    return true; // block non-web schemes (javascript:, intent:, file:, ...)
                }
                if (uri.toString().startsWith(baseOrigin())) {
                    return false;
                }
                // Nothing in the app links out today; if something ever does, hand it to the browser.
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, uri));
                } catch (Exception ignored) {
                }
                return true;
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                boolean wantsAudio = false;
                for (String res : request.getResources()) {
                    if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(res)) {
                        wantsAudio = true;
                    }
                }
                if (!wantsAudio) {
                    request.deny();
                    return;
                }
                if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                } else {
                    if (pendingMic != null) {
                        pendingMic.deny();
                    }
                    pendingMic = request;
                    requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQUEST_MIC);
                }
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                File dir = new File(getCacheDir(), "captures");
                if (!dir.isDirectory()) {
                    dir.mkdirs();
                }
                if (params.isCaptureEnabled()) {
                    // "Take photo": the camera writes into the app's private cache; the
                    // photo never touches the phone's gallery.
                    try {
                        File[] old = dir.listFiles();
                        if (old != null) {
                            for (File f : old) {
                                f.delete();
                            }
                        }
                        File out = new File(dir, "photo-" + System.currentTimeMillis() + ".jpg");
                        cameraUri = CaptureFileProvider.uriFor(out);
                        Intent take = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                        take.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
                        take.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                        startActivityForResult(take, REQUEST_CAPTURE);
                    } catch (Exception e) {
                        cameraUri = null;
                        filePathCallback = null;
                        callback.onReceiveValue(null);
                    }
                    return true;
                }
                // "From gallery": the system image picker.
                try {
                    String type = "image/*";
                    String[] accept = params.getAcceptTypes();
                    if (accept != null && accept.length > 0 && accept[0] != null && accept[0].trim().startsWith("image/")) {
                        type = accept[0].trim();
                    }
                    Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                    pick.addCategory(Intent.CATEGORY_OPENABLE);
                    pick.setType(type);
                    startActivityForResult(Intent.createChooser(pick, "Choose a photo"), REQUEST_FILE);
                } catch (Exception e) {
                    filePathCallback = null;
                    callback.onReceiveValue(null);
                }
                return true;
            }
        });

        handleTokenIntent(getIntent());

        tts = new TextToSpeech(this, new TextToSpeech.OnInitListener() {
            @Override
            public void onInit(int status) {
                if (status == TextToSpeech.SUCCESS) {
                    ttsReady = true;
                    if (pendingSpeakText != null) {
                        String text = pendingSpeakText;
                        String lang = pendingSpeakLang;
                        pendingSpeakText = null;
                        pendingSpeakLang = null;
                        speakLocalNow(text, lang);
                    }
                }
            }
        });

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState);
        } else {
            webView.loadUrl(baseUrl());
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleTokenIntent(intent);
        if (pendingToken != null) {
            applyPendingToken();
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQUEST_MIC || pendingMic == null) {
            return;
        }
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            pendingMic.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
        } else {
            pendingMic.deny();
        }
        pendingMic = null;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_FILE && requestCode != REQUEST_CAPTURE) {
            return;
        }
        if (filePathCallback == null) {
            return;
        }
        Uri[] result = null;
        if (resultCode == RESULT_OK) {
            if (requestCode == REQUEST_CAPTURE) {
                File photo = CaptureFileProvider.fileFor(this, cameraUri);
                if (cameraUri != null && photo != null && photo.length() > 0) {
                    result = new Uri[]{cameraUri};
                }
            } else if (data != null && data.getData() != null) {
                result = new Uri[]{data.getData()};
            }
        }
        cameraUri = null;
        filePathCallback.onReceiveValue(result);
        filePathCallback = null;
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
            webView.resumeTimers();
            // The phone app sends its Outbox when it becomes visible; nudge that on resume.
            webView.evaluateJavascript(
                    "if (document.visibilityState === 'visible') document.dispatchEvent(new Event('visibilitychange'));",
                    null);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (webView != null) {
            webView.onPause();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (webView != null) {
            webView.saveState(outState);
        }
    }

    @Override
    protected void onDestroy() {
        if (tts != null) {
            tts.stop();
            tts.shutdown();
            tts = null;
            ttsReady = false;
        }
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }

    private void speakLocalNow(String text, String language) {
        if (tts == null) {
            return;
        }
        Locale locale = "de".equalsIgnoreCase(language) ? Locale.GERMANY : Locale.US;
        int result = tts.setLanguage(locale);
        if (result == TextToSpeech.LANG_MISSING_DATA || result == TextToSpeech.LANG_NOT_SUPPORTED) {
            tts.setLanguage(Locale.US);
        }
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "onsaemiro");
    }

    // --- Base address -----------------------------------------------------------

    private SharedPreferences prefs() {
        return getSharedPreferences(PREFS, MODE_PRIVATE);
    }

    private String baseUrl() {
        return prefs().getString(KEY_BASE, getString(R.string.default_base_url));
    }

    private String baseOrigin() {
        Uri u = Uri.parse(baseUrl());
        return u.getScheme() + "://" + u.getAuthority();
    }

    private static String normalizeBase(String raw) {
        String url = raw == null ? "" : raw.trim();
        if (url.isEmpty()) {
            return "";
        }
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            url = "https://" + url;
        }
        Uri uri = Uri.parse(url);
        if (uri.getHost() == null) {
            return "";
        }
        String path = uri.getPath();
        if (path == null || path.isEmpty() || "/".equals(path)) {
            return uri.buildUpon().path("/app/").build().toString();
        }
        if (!path.endsWith("/")) {
            url = url + "/";
        }
        return url;
    }

    private void showBaseDialog(String message) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        if (baseDialog != null && baseDialog.isShowing()) {
            return;
        }
        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(true);
        input.setText(baseUrl());
        input.selectAll();

        FrameLayout box = new FrameLayout(this);
        int pad = Math.round(24 * getResources().getDisplayMetrics().density);
        box.setPadding(pad, pad / 2, pad, 0);
        box.addView(input);

        baseDialog = new AlertDialog.Builder(this)
                .setTitle("Onsaemiro Base")
                .setMessage(message)
                .setView(box)
                .setPositiveButton("Open", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        String url = normalizeBase(input.getText().toString());
                        if (url.isEmpty()) {
                            return;
                        }
                        prefs().edit().putString(KEY_BASE, url).apply();
                        webView.loadUrl(url);
                    }
                })
                .setNegativeButton("Cancel", null)
                .create();
        baseDialog.show();
    }

    // --- Android bridge for the app shell -----------------------------------------

    private final class Bridge {
        @JavascriptInterface
        public void openBaseSettings() {
            // Called from the WebView's Java bridge thread.
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    showBaseDialog("Enter the address of the Onsaemiro Base on your home network.");
                }
            });
        }

        @JavascriptInterface
        public void setBase(String raw) {
            final String url = normalizeBase(raw);
            if (url.isEmpty()) {
                return;
            }
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    prefs().edit().putString(KEY_BASE, url).apply();
                    webView.loadUrl(url);
                }
            });
        }

        @JavascriptInterface
        public void speakLocal(final String text, final String language) {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (text == null || text.trim().isEmpty()) {
                        return;
                    }
                    if (!ttsReady) {
                        pendingSpeakText = text;
                        pendingSpeakLang = language;
                        return;
                    }
                    speakLocalNow(text, language);
                }
            });
        }

        @JavascriptInterface
        public void stopLocal() {
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    pendingSpeakText = null;
                    if (tts != null) {
                        tts.stop();
                    }
                }
            });
        }
    }

    private void injectHeaderHook() {
        // Long-press the app's header bar to change the Base address without reinstalling.
        // Uses pointer events (not the context menu) so the header text is not selected.
        String js = "(function(){if(window.__onsaemiroAndroid)return;window.__onsaemiroAndroid=true;"
                + "var bar=document.querySelector('header.bar');if(!bar)return;"
                + "var timer=null,sx=0,sy=0;"
                + "function clear(){if(timer){clearTimeout(timer);timer=null;}}"
                + "bar.addEventListener('pointerdown',function(e){"
                + "if(e.target.closest&&e.target.closest('button'))return;"
                + "sx=e.clientX;sy=e.clientY;"
                + "timer=setTimeout(function(){timer=null;OnsaemiroAndroid.openBaseSettings();},700);});"
                + "bar.addEventListener('pointermove',function(e){"
                + "if(timer&&(Math.abs(e.clientX-sx)>12||Math.abs(e.clientY-sy)>12))clear();});"
                + "['pointerup','pointercancel','pointerleave'].forEach(function(t){bar.addEventListener(t,clear);});"
                + "})();";
        webView.evaluateJavascript(js, null);
    }

    // --- Optional: `adb shell am start ... --es token <token>` pre-fills the token ---

    private void handleTokenIntent(Intent intent) {
        if (intent != null && intent.hasExtra("token")) {
            String token = intent.getStringExtra("token");
            if (token != null && !token.trim().isEmpty()) {
                pendingToken = token.trim();
            }
        }
    }

    private void applyPendingToken() {
        if (pendingToken == null || webView == null) {
            return;
        }
        String quoted;
        try {
            quoted = org.json.JSONObject.quote(pendingToken);
        } catch (Exception e) {
            pendingToken = null;
            return;
        }
        pendingToken = null;
        webView.evaluateJavascript(
                "localStorage.setItem('" + TOKEN_KEY + "', " + quoted + ");location.reload();",
                null);
    }
}
