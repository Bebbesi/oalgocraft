package ca.spottedleaf.starlight.common.thread;

import ca.spottedleaf.starlight.interndep.flowsched.executor.LockToken;
import ca.spottedleaf.starlight.interndep.flowsched.executor.Task;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Objects;

public class SimpleTask extends Task {

    private static final Logger LOGGER = LoggerFactory.getLogger("ScalableLux");

    private final Runnable task;
    private final LockToken[] lockTokens;

    public SimpleTask(Runnable task, LockToken[] lockTokens) {
        this.task = Objects.requireNonNull(task, "task");
        this.lockTokens = Objects.requireNonNull(lockTokens, "lockTokens");
    }

    @Override
    public void run(Runnable releaseLocks) {
        try {
            this.task.run();
        } finally {
            releaseLocks.run();
        }
    }

    @Override
    public void propagateException(Throwable t) {
        LOGGER.error("[ScalableLux] Unhandled exception in scheduled lighting task", t);
    }

    @Override
    public LockToken[] lockTokens() {
        return this.lockTokens;
    }

}
