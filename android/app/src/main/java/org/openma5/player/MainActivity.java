package org.openma5.player;

import android.Manifest;
import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

public final class MainActivity extends Activity {
    private static final int PICK_FILE=1, BG=0xff101c24, CARD=0xff1b2a35, ACCENT=0xff4de2c5, TEXT=0xffedf5f6, MUTED=0xff9cb0bb;
    private final Handler handler=new Handler();
    private SharedPreferences prefs;
    private PlaybackService service;
    private boolean bound;
    private Uri selected;
    private TextView title,status,clock,info,lights;
    private Button play,stop;
    private Spinner rate,fm,pcm;
    private CheckBox repeat,vibro;
    private ProgressBar progress;
    private final ServiceConnection connection=new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName n,IBinder b) {service=((PlaybackService.LocalBinder)b).getService();service.setVibrationEnabled(vibro.isChecked());update();}
        @Override public void onServiceDisconnected(ComponentName n) {service=null;}
    };
    private final Runnable refresh=new Runnable() {public void run() {update();handler.postDelayed(this,250);}};

    private int dp(int n) {return Math.round(n*getResources().getDisplayMetrics().density);}
    private TextView text(String value,int size,int color) {
        TextView v=new TextView(this);v.setText(value);v.setTextColor(color);v.setTextSize(size);v.setPadding(0,dp(5),0,dp(5));return v;
    }
    private GradientDrawable shape(int color) {
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(10));return d;
    }
    private Button button(String value,boolean primary) {
        Button b=new Button(this);b.setText(value);b.setTextColor(primary?BG:TEXT);b.setTextSize(16);
        b.setBackground(shape(primary?ACCENT:CARD));b.setMinHeight(dp(52));b.setAllCaps(false);return b;
    }
    private LinearLayout column() {LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);return v;}
    private void add(LinearLayout parent,View child,int margin) {
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.topMargin=dp(margin);parent.addView(child,p);
    }
    private Spinner choice(final String[] values,int initial) {
        Spinner s=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<String>(this,android.R.layout.simple_spinner_item,values) {
            private View decorate(View v) {TextView t=(TextView)v;t.setTextColor(TEXT);t.setBackgroundColor(CARD);t.setPadding(dp(12),dp(12),dp(12),dp(12));return t;}
            @Override public View getView(int pos,View v,ViewGroup parent) {return decorate(super.getView(pos,v,parent));}
            @Override public View getDropDownView(int pos,View v,ViewGroup parent) {return decorate(super.getDropDownView(pos,v,parent));}
        };
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);s.setAdapter(adapter);s.setSelection(initial);return s;
    }
    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);setVolumeControlStream(AudioManager.STREAM_MUSIC);
        prefs=getSharedPreferences("player",MODE_PRIVATE);
        String last=saved==null?prefs.getString("uri",null):saved.getString("uri");if(last!=null)selected=Uri.parse(last);
        final ScrollView scroll=new ScrollView(this);scroll.setBackgroundColor(BG);scroll.setFillViewport(true);
        final LinearLayout root=column();root.setPadding(dp(22),dp(24),dp(22),dp(24));scroll.addView(root);
        if(Build.VERSION.SDK_INT>=20)scroll.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override public WindowInsets onApplyWindowInsets(View v,WindowInsets insets) {
                root.setPadding(dp(22)+insets.getSystemWindowInsetLeft(),dp(24)+insets.getSystemWindowInsetTop(),
                                dp(22)+insets.getSystemWindowInsetRight(),dp(24)+insets.getSystemWindowInsetBottom());return insets;
            }
        });
        TextView brand=text("OpenMA5",34,TEXT);brand.setTypeface(Typeface.create("sans-serif-light",Typeface.NORMAL));add(root,brand,0);
        add(root,text("MA3 / MA5  ·  MMF / MIDI",13,ACCENT),0);
        LinearLayout now=column();now.setPadding(dp(16),dp(14),dp(16),dp(16));now.setBackground(shape(CARD));add(root,now,24);
        status=text("READY",12,ACCENT);add(now,status,0);
        title=text("Choose an MMF or MIDI file",22,TEXT);title.setMaxLines(3);add(now,title,3);
        clock=text("0:00  /  0:00",15,MUTED);clock.setTypeface(Typeface.MONOSPACE);add(now,clock,12);
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);progress.setMax(1000);add(now,progress,4);
        lights=text("LED  ○     Vibro  ○",13,MUTED);add(now,lights,8);
        Button choose=button("Choose file",false);add(root,choose,18);choose.setOnClickListener(new View.OnClickListener() {public void onClick(View v) {pick();}});
        LinearLayout transport=new LinearLayout(this);transport.setGravity(Gravity.CENTER_VERTICAL);add(root,transport,12);
        play=button("Play",true);stop=button("Stop",false);
        LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,dp(54),2);left.rightMargin=dp(12);transport.addView(play,left);
        transport.addView(stop,new LinearLayout.LayoutParams(0,dp(54),1));
        play.setOnClickListener(new View.OnClickListener() {public void onClick(View v) {play();}});
        stop.setOnClickListener(new View.OnClickListener() {public void onClick(View v) {send(PlaybackService.STOP);}});
        add(root,text("PLAYBACK SETTINGS",12,MUTED),28);
        repeat=new CheckBox(this);repeat.setText("Seamless loop");repeat.setTextColor(TEXT);repeat.setChecked(prefs.getBoolean("loop",true));add(root,repeat,3);
        vibro=new CheckBox(this);vibro.setText("Score vibration");vibro.setTextColor(TEXT);vibro.setChecked(prefs.getBoolean("vibro",true));add(root,vibro,0);
        vibro.setOnCheckedChangeListener(new android.widget.CompoundButton.OnCheckedChangeListener() {
            @Override public void onCheckedChanged(android.widget.CompoundButton button,boolean enabled) {
                prefs.edit().putBoolean("vibro",enabled).apply();
                if(service!=null)service.setVibrationEnabled(enabled);
            }
        });
        rate=choice(new String[]{"48,000 Hz","44,100 Hz","32,000 Hz"},prefs.getInt("rate",0));
        fm=choice(new String[]{"32 FM voices","16 FM voices"},prefs.getInt("fm",0));
        pcm=choice(new String[]{"16 PCM voices","8 PCM voices","32 PCM voices","7 PCM voices","6 PCM voices"},prefs.getInt("pcm",0));
        add(root,rate,8);add(root,fm,8);add(root,pcm,8);
        add(root,text("Vibration can be toggled during playback. Stop to change the other settings.\n32,000 Hz is available for demanding scores on older phones.",12,MUTED),8);
        info=text("Open a file with the system picker. No sound bank files are required.",13,MUTED);add(root,info,16);
        setContentView(scroll);handleIntent(getIntent());
        if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},2);
    }
    @Override protected void onStart() {
        super.onStart();bound=bindService(new Intent(this,PlaybackService.class),connection,Context.BIND_AUTO_CREATE);handler.post(refresh);
    }
    @Override protected void onStop() {
        handler.removeCallbacks(refresh);if(bound) {unbindService(connection);bound=false;}service=null;super.onStop();
    }
    @Override protected void onSaveInstanceState(Bundle out) {super.onSaveInstanceState(out);if(selected!=null)out.putString("uri",selected.toString());}
    @Override protected void onNewIntent(Intent intent) {super.onNewIntent(intent);setIntent(intent);handleIntent(intent);}
    private void handleIntent(Intent intent) {
        if(Intent.ACTION_VIEW.equals(intent.getAction()) && intent.getData()!=null)select(intent.getData(),intent.getFlags());
    }
    private void pick() {
        Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        try {startActivityForResult(intent,PICK_FILE);}catch(android.content.ActivityNotFoundException ex) {
            try {startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).setType("*/*"),PICK_FILE);}
            catch(android.content.ActivityNotFoundException ignored) {Toast.makeText(this,"No file picker is installed",Toast.LENGTH_LONG).show();}
        }
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==PICK_FILE && result==RESULT_OK && data!=null && data.getData()!=null)select(data.getData(),data.getFlags());
    }
    private void select(Uri uri,int flags) {
        if(service!=null && service.snapshot().active())send(PlaybackService.STOP);
        selected=uri;prefs.edit().putString("uri",uri.toString()).apply();
        try {getContentResolver().takePersistableUriPermission(uri,flags&Intent.FLAG_GRANT_READ_URI_PERMISSION);}catch(SecurityException ignored) {}
        update();
    }
    private void send(String action) {startService(new Intent(this,PlaybackService.class).setAction(action));}
    private void play() {
        if(selected==null) {pick();return;}
        PlaybackService.State s=service==null?null:service.snapshot();
        if(s!=null && s.uri.equals(selected.toString()) && (s.status.equals("Playing") || s.status.equals("Paused"))) {send(PlaybackService.TOGGLE);return;}
        int r=rate.getSelectedItemPosition(),f=fm.getSelectedItemPosition(),p=pcm.getSelectedItemPosition();
        prefs.edit().putInt("rate",r).putInt("fm",f).putInt("pcm",p).putBoolean("loop",repeat.isChecked()).apply();
        Intent intent=new Intent(this,PlaybackService.class).setAction(PlaybackService.PLAY).putExtra("uri",selected.toString())
            .putExtra("rate",new int[]{48000,44100,32000}[r]).putExtra("fm",f==0?32:16)
            .putExtra("pcm",new int[]{16,8,32,7,6}[p]).putExtra("loop",repeat.isChecked());
        if(Build.VERSION.SDK_INT>=26)startForegroundService(intent);else startService(intent);
    }
    private static String time(double seconds) {int value=(int)Math.max(0,seconds);return (value/60)+":"+(value%60<10?"0":"")+(value%60);}
    private static void label(TextView view,String value) {if(!value.contentEquals(view.getText()))view.setText(value);}
    private void update() {
        if(title==null)return;
        PlaybackService.State s=service==null?null:service.snapshot();
        boolean same=s!=null && selected!=null && s.uri.equals(selected.toString());
        boolean active=same && s.active();
        String filename=selected==null?"Choose an MMF or MIDI file":selected.getLastPathSegment();
        label(title,same?s.name:(filename==null?"Selected file":filename));
        label(status,same?s.status.toUpperCase(java.util.Locale.US):"READY");
        label(clock,same?time(s.position)+"  /  "+time(s.duration):"0:00  /  0:00");
        int amount=same && s.duration>0?(int)(1000*s.position/s.duration):0;
        if(progress.getProgress()!=amount)progress.setProgress(amount);
        label(lights,"LED  "+(same && (s.device&1)!=0?"●":"○")+"     Vibro  "+(same && (s.device&2)!=0?"●":"○"));
        label(play,same && s.status.equals("Playing")?"Pause":same && s.status.equals("Paused")?"Resume":"Play");
        play.setEnabled(!(same && s.status.equals("Loading")));stop.setEnabled(active);
        rate.setEnabled(!active);fm.setEnabled(!active);pcm.setEnabled(!active);repeat.setEnabled(!active);
        label(info,same && s.details.length()>0?s.details:"Open a file with the system picker. No sound bank files are required.");
    }
}
