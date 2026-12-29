package ca.spottedleaf.starlight.interndep.flowsched.executor;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Objects;

public class SimpleTask extends Task {
    private static final Logger LOGGER = LoggerFactory.getLogger(SimpleTask.class);
    private static final LockToken[] EMPTY_TOKENS = new LockToken[0];

    private final Runnable wrapped;

    public SimpleTask(Runnable wrapped) {
        this.wrapped = Objects.requireNonNull(wrapped);
    }

    @Override
    public void run(Runnable releaseLocks) {
        try {
            wrapped.run();
        } finally {
            releaseLocks.run();
        }
    }

    @Override
    public void propagateException(Throwable t) {
        LOGGER.error("Unhandled exception in FlowSched SimpleTask", t);
    }

    @Override
    public LockToken[] lockTokens() {
        return EMPTY_TOKENS;
    }
}
