package io.github.mey3rnery.quanta;

import android.content.Context;

/** The encrypted way to the lab's hub, in Rust (mobile/src/lib.rs). */
final class Link {
    static { System.loadLibrary("quanta"); }
    static native void start(Context context, String folder);
    /** Answers in JSON: {"ok": ...} or {"error": "..."}. May take long: never on the window's thread, except "state" and "choose". */
    static native String ask(String what, String hub, String text, String device);
    private Link() {}
}
