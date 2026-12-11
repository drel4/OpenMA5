package org.openma5.player;

/** Edge-driven score gate. No Android dependency, so lifecycle behavior is testable. */
final class ScoreVibration {
    interface Driver {void start();void cancel();}
    private final Driver driver;
    private boolean enabled,playing,active,closed;
    private int device;
    ScoreVibration(Driver output,boolean initial) {driver=output;enabled=initial;}
    synchronized void setEnabled(boolean value) {enabled=value;apply();}
    synchronized void update(boolean running,int state) {playing=running;device=state;apply();}
    synchronized void shutdown() {closed=true;apply();}
    private void apply() {
        boolean wanted=!closed && enabled && playing && (device&2)!=0;
        if(wanted==active)return;
        active=wanted;
        if(wanted)driver.start();else driver.cancel();
    }
}
