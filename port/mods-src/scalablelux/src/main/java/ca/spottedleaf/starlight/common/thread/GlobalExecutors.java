package ca.spottedleaf.starlight.common.thread;

import ca.spottedleaf.starlight.common.config.Config;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.interndep.flowsched.executor.ExecutorManager;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

import java.util.concurrent.atomic.AtomicInteger;

public class GlobalExecutors {
    private static final Logger LOGGER = LogManager.getLogger("ScalableLux");

    private static final AtomicInteger prioritizedSchedulerCounter = new AtomicInteger(0);
    private static final boolean FORCE_ENABLED = Boolean.getBoolean("scalablelux.force_enabled");
    public static final boolean ENABLED = SchedulingUtil.isExternallyManaged() || FORCE_ENABLED || Config.PARALLELISM > 1;

    static {
        if (SchedulingUtil.isExternallyManaged()) {
            LOGGER.info("[ScalableLux] Lighting scaling is enabled in externally managed mode");
        } else if (FORCE_ENABLED) {
            LOGGER.info("[ScalableLux] Lighting scaling is forced enabled, using {} threads", Config.PARALLELISM);
        } else if (ENABLED) {
            LOGGER.info("[ScalableLux] Lighting scaling is enabled, using {} threads", Config.PARALLELISM);
        } else {
            LOGGER.info("[ScalableLux] Lighting scaling is disabled (due to low parallelism in the settings)");
        }
    }

    private static final class SchedulerHolder {
        private static final ExecutorManager INSTANCE = new ExecutorManager(
                Math.max(1, Config.PARALLELISM),
                thread -> {
                    thread.setDaemon(true);
                    thread.setName("scalablelux-%d".formatted(prioritizedSchedulerCounter.getAndIncrement()));
                    thread.setPriority(Math.max(Thread.MIN_PRIORITY, Thread.NORM_PRIORITY - 1));
                    thread.setUncaughtExceptionHandler((t, ex) ->
                            LOGGER.error("[ScalableLux] Uncaught exception in worker thread {}", t.getName(), ex));
                },
                null,
                SWMRNibbleArray::clearThreadLocalPool,
                4
        );
    }

    /**
     * Lazily creates the worker pool on first use so zero daemon threads are spawned when ENABLED is false.
     */
    public static ExecutorManager getPrioritizedScheduler() {
        return SchedulerHolder.INSTANCE;
    }

}
