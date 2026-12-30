package ca.spottedleaf.starlight.interndep.flowsched.executor;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class WorkerThread extends Thread {

    private static final Logger LOGGER = LoggerFactory.getLogger("FlowSched Executor Worker Thread");

    private final ExecutorManager executorManager;
    private final Runnable threadPrologue;
    private volatile boolean shutdown = false;

    public WorkerThread(ExecutorManager executorManager, Runnable threadPrologue) {
        this.executorManager = executorManager;
        this.threadPrologue = threadPrologue;
    }

    @Override
    public void run() {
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
