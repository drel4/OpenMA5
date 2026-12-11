package org.openma5.player;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.database.Cursor;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.net.Uri;
import android.os.Binder;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.Process;
import android.provider.OpenableColumns;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

public final class PlaybackService extends Service {
    static final String PLAY="org.openma5.player.PLAY", TOGGLE="org.openma5.player.TOGGLE", STOP="org.openma5.player.STOP", VIBRO="org.openma5.player.VIBRO";
    private static final String CHANNEL="playback";
    private static final int NOTIFICATION=1, BLOCK=512, MAX_FILE=32*1024*1024;
    public static final class State {
        public final String uri,name,status,details;
        public final double position,duration;
        public final int device;
        State(String u,String n,String s,String d,double p,double length,int lights) {
            uri=u;name=n;status=s;details=d;position=p;duration=length;device=lights;
        }
        public boolean active() {return status.equals("Playing") || status.equals("Paused") || status.equals("Loading");}
    }
    private volatile State state=new State("","Choose an MMF or MIDI file","Ready","",0,0,0);
    private final LinkedBlockingQueue<Runnable> commands=new LinkedBlockingQueue<Runnable>();
    private volatile boolean quitting;
    private Thread worker;
    private AudioManager manager;
    private PowerManager.WakeLock wake;
    private ScoreVibration vibration;
    private final DeviceTimeline deviceTimeline=new DeviceTimeline();
    // Everything below is owned by the playback thread, including all JNI calls.
    private long engine,written,headWrap,lastHead;
    private AudioTrack track;
    private boolean paused,draining,repeat,focused,focusPaused;
    private int rate;
    private String uri="",name="",details="";
    private double length;
    private final short[] buffer=new short[BLOCK*2];
    private final Binder binder=new LocalBinder();
    public final class LocalBinder extends Binder { PlaybackService getService() {return PlaybackService.this;} }
    State snapshot() {return state;}
    void setVibrationEnabled(final boolean enabled) {post(new Runnable() {public void run() {vibration.setEnabled(enabled);}});}

    private final AudioManager.OnAudioFocusChangeListener focusListener=new AudioManager.OnAudioFocusChangeListener() {
        @Override public void onAudioFocusChange(final int change) {
            post(new Runnable() {public void run() {
                if(track==null)return;
                if(change==AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK)track.setStereoVolume(.2f,.2f);
                else if(change==AudioManager.AUDIOFOCUS_GAIN) {
                    focused=true;
                    track.setStereoVolume(1,1);
                    if(focusPaused && paused) {focusPaused=false;setPaused(false);}
                } else {
                    focused=false;
                    focusPaused=change==AudioManager.AUDIOFOCUS_LOSS_TRANSIENT && !paused;
                    setPaused(true);
                }
            }});
        }
    };
    private final BroadcastReceiver noisy=new BroadcastReceiver() {
        @Override public void onReceive(Context c,Intent i) {
            post(new Runnable() {public void run() {focusPaused=false;setPaused(true);}});
        }
    };

    @Override public void onCreate() {
        super.onCreate();manager=(AudioManager)getSystemService(AUDIO_SERVICE);
        vibration=new ScoreVibration(new AndroidVibration(this),getSharedPreferences("player",MODE_PRIVATE).getBoolean("vibro",true));
        wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"OpenMA5:audio");
        wake.setReferenceCounted(false);
        if(Build.VERSION.SDK_INT>=26) {
            NotificationChannel channel=new NotificationChannel(CHANNEL,"Playback",NotificationManager.IMPORTANCE_LOW);
            ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).createNotificationChannel(channel);
        }
        IntentFilter filter=new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY);
        if(Build.VERSION.SDK_INT>=33)registerReceiver(noisy,filter,Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(noisy,filter);
        worker=new Thread(new Runnable() {public void run() {pump();}},"OpenMA5 audio");worker.start();
    }
    @Override public IBinder onBind(Intent intent) {return binder;}
    private void post(Runnable command) {if(!quitting)commands.offer(command);}

    @Override public int onStartCommand(final Intent intent,int flags,int id) {
        if(intent==null)return START_NOT_STICKY;
        final String action=intent.getAction();
        if(PLAY.equals(action)) {
            // Meet modern foreground-service deadlines before any provider I/O.
            startForeground(NOTIFICATION,notification("Loading…",false));
            post(new Runnable() {public void run() {
                try {open(intent);}catch(Exception ex) {fail(ex);}catch(LinkageError ex) {fail(ex);}
            }});
        } else if(VIBRO.equals(action))setVibrationEnabled(intent.getBooleanExtra("enabled",true));
        else if(TOGGLE.equals(action))post(new Runnable() {public void run() {focusPaused=false;setPaused(!paused);}});
        else if(STOP.equals(action))post(new Runnable() {public void run() {
            closeAudio();state=new State(uri,name,"Stopped",details,0,length,0);removeNotification();
        }});
        return START_NOT_STICKY;
    }

    private PendingIntent action(String command,int code) {
        int flags=PendingIntent.FLAG_UPDATE_CURRENT;
        if(Build.VERSION.SDK_INT>=23)flags|=PendingIntent.FLAG_IMMUTABLE;
        return PendingIntent.getService(this,code,new Intent(this,PlaybackService.class).setAction(command),flags);
    }
    private Notification notification(String text,boolean playing) {
        int flags=PendingIntent.FLAG_UPDATE_CURRENT;
        if(Build.VERSION.SDK_INT>=23)flags|=PendingIntent.FLAG_IMMUTABLE;
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),flags);
        Notification.Builder b=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CHANNEL):new Notification.Builder(this);
        b.setSmallIcon(android.R.drawable.ic_media_play).setContentTitle(name.length()==0?"OpenMA5":name)
            .setContentText(text).setContentIntent(open).setOngoing(true).setShowWhen(false)
            .addAction(playing?android.R.drawable.ic_media_pause:android.R.drawable.ic_media_play,playing?"Pause":"Resume",action(TOGGLE,1))
            .addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop",action(STOP,2));
        if(Build.VERSION.SDK_INT>=21)b.setCategory(Notification.CATEGORY_TRANSPORT).setVisibility(Notification.VISIBILITY_PUBLIC);
        return b.build();
    }
    private void notifyPlayback() {
        ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).notify(NOTIFICATION,notification(paused?"Paused":"Playing",!paused));
    }
    private void removeNotification() {stopForeground(true);stopSelf();}

    private String filename(Uri selected) {
        String result=selected.getLastPathSegment();
        try {
            Cursor cursor=getContentResolver().query(selected,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null);
            if(cursor!=null)try {if(cursor.moveToFirst())result=cursor.getString(0);}finally {cursor.close();}
        } catch(Exception ignored) {}
        return result==null?"Selected song":result;
    }
    private byte[] read(Uri selected) throws IOException {
        InputStream input=getContentResolver().openInputStream(selected);
        if(input==null)throw new IOException("Cannot open this file. Choose it again.");
        try {
            ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] chunk=new byte[16384];int n;
            while((n=input.read(chunk))!=-1) {
                if(quitting)throw new IOException("Playback stopped");
                if(out.size()>MAX_FILE-n)throw new IOException("Choose a file smaller than 32 MiB");
                out.write(chunk,0,n);
            }
            return out.toByteArray();
        } finally {input.close();}
    }
    private void open(Intent intent) throws IOException {
        closeAudio();uri=intent.getStringExtra("uri");if(uri==null)throw new IOException("Choose a file first");
        vibration.setEnabled(getSharedPreferences("player",MODE_PRIVATE).getBoolean("vibro",true));
        Uri selected=Uri.parse(uri);name=filename(selected);length=0;details="";
        state=new State(uri,name,"Loading","",0,0,0);
        rate=intent.getIntExtra("rate",48000);repeat=intent.getBooleanExtra("loop",true);
        if(rate!=32000 && rate!=44100 && rate!=48000)throw new IOException("Unsupported sample rate");
        int fm=intent.getIntExtra("fm",32),pcm=intent.getIntExtra("pcm",16);
        engine=NativeEngine.open(read(selected),rate,fm,pcm,repeat);
        if(engine==0)throw new IOException("Cannot load the selected file");
        length=NativeEngine.duration(engine);details=NativeEngine.warnings(engine).trim();
        if(length<=0)throw new IOException("This file has no playable score");
        if(manager.requestAudioFocus(focusListener,AudioManager.STREAM_MUSIC,AudioManager.AUDIOFOCUS_GAIN)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
            throw new IOException("Audio is busy. Try Play again.");
        focused=true;
        int minimum=AudioTrack.getMinBufferSize(rate,AudioFormat.CHANNEL_OUT_STEREO,AudioFormat.ENCODING_PCM_16BIT);
        if(minimum<=0)throw new IOException("This device does not support the selected output rate");
        track=new AudioTrack(AudioManager.STREAM_MUSIC,rate,AudioFormat.CHANNEL_OUT_STEREO,AudioFormat.ENCODING_PCM_16BIT,
                             Math.max(minimum*2,BLOCK*4*4),AudioTrack.MODE_STREAM);
        if(track.getState()!=AudioTrack.STATE_INITIALIZED)throw new IOException("Cannot initialize audio output");
        written=headWrap=lastHead=0;paused=draining=focusPaused=false;
        deviceTimeline.reset(NativeEngine.deviceState(engine));
        track.play();wake.acquire();state=new State(uri,name,"Playing",details,0,length,0);notifyPlayback();
    }
    private void setPaused(boolean value) {
        if(track==null || paused==value)return;
        if(!value && !focused) {
            if(manager.requestAudioFocus(focusListener,AudioManager.STREAM_MUSIC,AudioManager.AUDIOFOCUS_GAIN)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED)return;
            focused=true;
        }
        paused=value;
        if(value) {track.pause();if(wake.isHeld())wake.release();}
        else {track.play();wake.acquire();}
        publish();notifyPlayback();
    }
    private long played() {
        long head=track.getPlaybackHeadPosition()&0xffffffffL;
        if(head<lastHead)headWrap+=1L<<32;
        lastHead=head;return headWrap+head;
    }
    private void publish() {
        if(track==null)return;
        long head=played();
        double seconds=head/(double)rate;
        if(repeat && length>0)seconds%=length;else seconds=Math.min(seconds,length);
        int device=deviceTimeline.at(head);
        vibration.update(!paused,device);
        state=new State(uri,name,paused?"Paused":"Playing",details,seconds,length,device);
    }
    private void closeAudio() {
        vibration.update(false,0);deviceTimeline.reset(0);
        if(track!=null) {
            try {track.pause();track.flush();track.stop();}catch(IllegalStateException ignored) {}
            track.release();track=null;
        }
        if(engine!=0) {NativeEngine.close(engine);engine=0;}
        if(focused) {manager.abandonAudioFocus(focusListener);focused=false;}
        if(wake.isHeld())wake.release();
        paused=draining=focusPaused=false;
    }
    private void fail(Throwable error) {
        closeAudio();String message=error.getMessage();
        state=new State(uri==null?"":uri,name,"Unable to play",message==null?error.getClass().getSimpleName():message,0,length,0);
        removeNotification();
    }
    private void pump() {
        try {Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);}catch(SecurityException ignored) {}
        try {
            while(!quitting) {
              try {
                Runnable command=track==null || paused?commands.take():commands.poll();
                if(command!=null) {command.run();continue;}
                if(draining) {
                    if(played()>=written) {
                        closeAudio();state=new State(uri,name,"Finished",details,length,length,0);removeNotification();
                    } else {
                        publish();command=commands.poll(10,TimeUnit.MILLISECONDS);if(command!=null)command.run();
                    }
                    continue;
                }
                int frames=NativeEngine.render(engine,buffer,BLOCK);
                if(frames<0)throw new IOException("Audio rendering failed");
                if(frames==0) {draining=true;continue;}
                deviceTimeline.record(written+frames,NativeEngine.deviceState(engine));
                int offset=0,samples=frames*2;
                while(offset<samples && !quitting) {
                    int n=track.write(buffer,offset,samples-offset);
                    if(n<=0)throw new IOException("Audio output was disconnected");
                    offset+=n;
                }
                written+=offset/2;publish();
              } catch(Exception ex) {
                if(quitting)break;
                fail(ex);
              } catch(LinkageError ex) {fail(ex);
              } catch(OutOfMemoryError ex) {fail(new IOException("Not enough memory for this file"));}
            }
        } finally {closeAudio();}
    }
    @Override public void onDestroy() {
        quitting=true;commands.offer(new Runnable() {public void run() {}});
        vibration.shutdown(); // terminal: a late worker update cannot restart it
        if(worker!=null)worker.interrupt();
        unregisterReceiver(noisy);super.onDestroy();
    }
}
