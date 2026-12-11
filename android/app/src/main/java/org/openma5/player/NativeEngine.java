package org.openma5.player;

final class NativeEngine {
    static { System.loadLibrary("openma5_jni"); }
    private NativeEngine() {}
    static native long open(byte[] song, int rate, int fm, int pcm, boolean loop);
    static native int render(long handle, short[] stereo, int frames);
    static native double duration(long handle);
    static native int deviceState(long handle);
    static native String warnings(long handle);
    static native void close(long handle);
}
