package ca.spottedleaf.starlight.interndep.flowsched.structs;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Queue;
import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicBoolean;

public class OneTaskAtATimeExecutor implements Executor {

    private static final Logger LOGGER = LoggerFactory.getLogger(OneTaskAtATimeExecutor.class);

    private final AtomicBoolean currentlyRunning = new AtomicBoolean(false);
    private final Queue<Runnable> queue;
    private final Executor backingExecutor;
    private final Runnable task = this::run0;

    public OneTaskAtATimeExecutor(Queue<Runnable> queue, Executor backingExecutor) {
        this.backingExecutor = backingExecutor;
        this.queue = queue;
    }

    private void run0() {
        try {
            Runnable command;
            while ((command = this.queue.poll()) != null) {
                try {
                    command.run();
                } catch (Throwable t) {
                    LOGGER.error("Unhandled exception in OneTaskAtATimeExecutor task", t);
                }
            }
        } finally {
            this.currentlyRunning.set(false);
            this.trySchedule();
        }
    }

    private void trySchedule() {
        if (!this.queue.isEmpty() && this.needsWakeup()) {
            this.backingExecutor.execute(this.task);
        }
    }

    private boolean needsWakeup() {
        return this.currentlyRunning.compareAndSet(false, true);
    }

    @Override
    public void execute(Runnable command) {
        this.queue.add(command);
        this.trySchedule();
    }
}
