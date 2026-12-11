package org.openma5.player;

public final class DeviceOutputTest {
    private static final class Motor implements ScoreVibration.Driver {
        int starts,stops;boolean on;
        public void start() {starts++;on=true;}
        public void cancel() {stops++;on=false;}
    }
    private static void check(boolean ok,String message) {if(!ok)throw new AssertionError(message);}
    public static void main(String[] args) throws Exception {
        Motor motor=new Motor();ScoreVibration vibro=new ScoreVibration(motor,true);
        vibro.update(true,1);check(!motor.on,"LED-only state must not vibrate");
        vibro.update(true,2);check(motor.on && motor.starts==1,"Vibro gate must start");
        for(int i=0;i<100;i++)vibro.update(true,3);
        check(motor.starts==1,"A held gate must not repeatedly restart the motor");
        vibro.update(false,3);check(!motor.on,"Pause must cancel");
        vibro.update(true,3);check(motor.on && motor.starts==2,"Resume must restore an active gate");
        vibro.setEnabled(false);check(!motor.on,"Live opt-out must cancel immediately");
        vibro.update(true,2);check(!motor.on,"Disabled output must stay off");
        vibro.setEnabled(true);check(motor.on,"Live opt-in must follow the current score gate");
        vibro.update(true,0);check(!motor.on,"Gate OFF must cancel");
        vibro.update(true,2);vibro.update(false,0);check(!motor.on,"Stop/error/EOF must cancel");
        vibro.update(true,2);vibro.shutdown();int count=motor.starts;
        Thread late=new Thread(new Runnable() {public void run() {for(int i=0;i<1000;i++)vibro.update(true,2);}});
        late.start();late.join();vibro.setEnabled(true);
        check(!motor.on && motor.starts==count,"Late worker activity must not restart a destroyed service's motor");

        DeviceTimeline timeline=new DeviceTimeline();timeline.reset(0);
        timeline.record(512,2);timeline.record(1024,2);timeline.record(1536,0);
        check(timeline.at(0)==0 && timeline.at(511)==0,"Rendered-ahead ON must wait for audio playback");
        check(timeline.at(512)==2 && timeline.at(1535)==2,"Audible ON must remain held");
        check(timeline.at(1536)==0,"Audible OFF must cancel at its boundary");
        timeline.record(2048,3);timeline.reset(0);
        check(timeline.at(4096)==0,"Opening/stopping a song must discard stale device events");
        System.out.println("PASS: vibro gates, edge-only updates, pause/resume, live toggle, stop/error/EOF, shutdown race and audio-head timing");
    }
}
