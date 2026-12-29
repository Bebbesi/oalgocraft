package com.oalgocraft.createcontrol.server;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class TickSamplerTest {
    private long now = 1;
    private final TickSampler sampler = new TickSampler(() -> this.now);
    private final Object machine = new Object();

    private void tick(long nanos) {
        long start = this.sampler.begin();
        this.now += nanos;
        this.sampler.end(this.machine, start);
    }

    @Test
    void measuresNothingUntilStarted() {
        assertEquals(0, this.sampler.begin());
        this.tick(5_000);
        assertFalse(this.sampler.endTick());
        assertEquals(0, this.sampler.microsPerTick(this.machine));
    }

    @Test
    void averagesOverTheWindow() {
        this.sampler.start();
        for (int i = 1; i <= TickSampler.FIRST_WINDOW_TICKS; i++) {
            assertFalse(this.sampler.hasData());
            if (i % 2 == 0) {
                this.tick(8_000);
            }
            assertEquals(i == TickSampler.FIRST_WINDOW_TICKS, this.sampler.endTick());
        }
        assertTrue(this.sampler.hasData());
        assertEquals(4, this.sampler.microsPerTick(this.machine), 0.001);
        assertEquals(0, this.sampler.microsPerTick(new Object()));
    }

    @Test
    void ignoresOtherThreads() throws InterruptedException {
        this.sampler.start();
        long[] start = {-1};
        Thread thread = new Thread(() -> start[0] = this.sampler.begin());
        thread.start();
        thread.join();
        assertEquals(0, start[0]);
    }

    @Test
    void stopForgetsEverything() {
        this.sampler.start();
        for (int i = 0; i < TickSampler.FIRST_WINDOW_TICKS; i++) {
            this.tick(1_000);
            this.sampler.endTick();
        }
        this.sampler.stop();
        assertFalse(this.sampler.hasData());
        assertEquals(0, this.sampler.microsPerTick(this.machine));
    }
}
