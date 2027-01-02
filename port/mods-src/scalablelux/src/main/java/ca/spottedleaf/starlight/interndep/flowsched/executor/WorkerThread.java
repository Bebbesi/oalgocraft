package ca.spottedleaf.starlight.interndep.flowsched.executor;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class WorkerThread extends Thread {

    private static final Logger LOGGER = LoggerFactory.getLogger("FlowSched Executor Worker Thread");

    private final ExecutorManager executorManager;
    private final Runnable threadPrologue;
    private final Runnable threadEpilogue;
    private volatile boolean shutdown = false;

    public WorkerThread(ExecutorManager executorManager, Runnable threadPrologue) {
        this(executorManager, threadPrologue, null);
    }

    public WorkerThread(ExecutorManager executorManager, Runnable threadPrologue, Runnable threadEpilogue) {
        this.executorManager = executorManager;
        this.threadPrologue = threadPrologue;
        this.threadEpilogue = threadEpilogue;
    }

    @Override
    public void run() {
        try {
            if (this.threadPrologue != null) {
                try {
                    this.threadPrologue.run();
                } catch (Throwable t) {
                    LOGGER.error("Error in threadPrologue", t);
                }
            }

            while (true) {
                this.executorManager.waitObj.acquireUninterruptibly();

                if (this.shutdown) {
                    return;
                }
                while (!this.shutdown && !pollTasks()) {
                    Thread.onSpinWait();
                }
            }
        } finally {
            if (this.threadEpilogue != null) {
                try {
                    this.threadEpilogue.run();
                } catch (Throwable t) {
                    LOGGER.error("Error in threadEpilogue", t);
                }
            }
        }
    }

    private boolean pollTasks() {
        final Task task = this.executorManager.doDequeueFIFO();
        if (task == null) {
            return false;
        }

        if (task == Task.TOMBSTONE) {
            return true;
        }

        this.executorManager.executeTask0(task);
        return true;
    }

    public void shutdown() {
        this.shutdown = true;
    }

}
