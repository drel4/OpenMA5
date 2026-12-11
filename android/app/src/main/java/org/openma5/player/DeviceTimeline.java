package org.openma5.player;

import java.util.ArrayDeque;

/** Queue render-block device transitions until AudioTrack actually reaches them. */
final class DeviceTimeline {
    private static final class Mark {
        final long frame;final int state;
        Mark(long at,int value) {frame=at;state=value;}
    }
    private final ArrayDeque<Mark> events=new ArrayDeque<Mark>();
    private int rendered,audible;
    void reset(int initial) {events.clear();rendered=audible=initial;}
    void record(long frame,int state) {
        if(state!=rendered) {events.addLast(new Mark(frame,state));rendered=state;}
    }
    int at(long frame) {
        while(!events.isEmpty() && events.peekFirst().frame<=frame)audible=events.removeFirst().state;
        return audible;
    }
}
