package com.oalgocraft.createcontrol.server;

import it.unimi.dsi.fastutil.objects.Reference2LongOpenHashMap;
import java.util.function.LongSupplier;

/**
 * Adds up the server-thread time of every ticking object over a window of ticks. It only runs while somebody has the
 * screen open. Time spent on other threads is not counted: it does not slow the server tick down.
 */
public final class TickSampler {
    public static final TickSampler INSTANCE = new TickSampler(System::nanoTime);
    /** The first window is short, so numbers appear soon after opening the screen. */
    static final int FIRST_WINDOW_TICKS = 20;
    static final int WINDOW_TICKS = 40;

    private final LongSupplier clock;
    private volatile boolean active;
    private Thread thread;
    private Reference2LongOpenHashMap<Object> current = new Reference2LongOpenHashMap<>();
    private Reference2LongOpenHashMap<Object> finished = new Reference2LongOpenHashMap<>();
    private int currentTicks;
    private int finishedTicks;

    TickSampler(LongSupplier clock) {
        this.clock = clock;
    }

    /** Call on the server thread. */
    public void start() {
        if (!this.active) {
            this.thread = Thread.currentThread();
            this.active = true;
        }
    }

    public void stop() {
        this.active = false;
        this.thread = null;
        // New maps, not clear(): these hold block entities, and a cleared map keeps its size.
        this.current = new Reference2LongOpenHashMap<>();
        this.finished = new Reference2LongOpenHashMap<>();
        this.currentTicks = 0;
        this.finishedTicks = 0;
    }

    public boolean isActive() {
        return this.active;
    }

    /** @return the start time to give to {@link #end}, or 0 when nothing is measured */
    public long begin() {
        if (!this.active || Thread.currentThread() != this.thread) {
            return 0;
        }
        long now = this.clock.getAsLong();
        return now == 0 ? 1 : now;
    }

    public void end(Object ticked, long start) {
        if (start == 0 || !this.active) {
            return;
        }
        this.current.addTo(ticked, this.clock.getAsLong() - start);
    }

    /** Call once at the end of every server tick. @return true when a window was completed and the numbers are new */
    public boolean endTick() {
        if (!this.active || ++this.currentTicks < (this.finishedTicks == 0 ? FIRST_WINDOW_TICKS : WINDOW_TICKS)) {
            return false;
        }
        Reference2LongOpenHashMap<Object> recycled = this.finished;
        recycled.clear();
        this.finished = this.current;
        this.finishedTicks = this.currentTicks;
        this.current = recycled;
        this.currentTicks = 0;
        return true;
    }

    Object currentMapForTest() {
        return this.current;
    }

    public boolean hasData() {
        return this.finishedTicks > 0;
    }

    /** Average microseconds per server tick in the last completed window. */
    public float microsPerTick(Object ticked) {
        return this.finishedTicks == 0 ? 0 : this.finished.getLong(ticked) / 1000F / this.finishedTicks;
    }
}
