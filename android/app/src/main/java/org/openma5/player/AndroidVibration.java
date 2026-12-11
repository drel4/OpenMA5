package org.openma5.player;

import android.content.Context;
import android.media.AudioAttributes;
import android.os.Build;
import android.os.VibrationEffect;
import android.os.Vibrator;

final class AndroidVibration implements ScoreVibration.Driver {
    private final Vibrator vibrator;
    private boolean unavailable;
    AndroidVibration(Context context) {vibrator=(Vibrator)context.getSystemService(Context.VIBRATOR_SERVICE);}
    @Override public void start() {
        if(unavailable || vibrator==null || !vibrator.hasVibrator())return;
        try {
            // Repeat a continuous gate until the score sends OFF. Do not restart
            // it every audio block. Media usage respects the system's preferences.
            long[] gate={0,1000};
            if(Build.VERSION.SDK_INT>=26)Api26.start(vibrator,gate);
            else if(Build.VERSION.SDK_INT>=21)Api21.start(vibrator,gate);
            else vibrator.vibrate(gate,0);
        } catch(RuntimeException denied) {unavailable=true;}
    }
    @Override public void cancel() {
        if(vibrator!=null)try {vibrator.cancel();}catch(RuntimeException ignored) {}
    }
    private static final class Api21 {
        static AudioAttributes attributes() {
            return new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build();
        }
        static void start(Vibrator vibrator,long[] gate) {vibrator.vibrate(gate,0,attributes());}
    }
    private static final class Api26 {
        static void start(Vibrator vibrator,long[] gate) {vibrator.vibrate(VibrationEffect.createWaveform(gate,0),Api21.attributes());}
    }
}
