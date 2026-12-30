package ca.spottedleaf.starlight.interndep.flowsched.executor;

import ca.spottedleaf.starlight.interndep.flowsched.util.Assertions;
import it.unimi.dsi.fastutil.objects.ReferenceArrayList;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.Executor;
import java.util.concurrent.Semaphore;
import java.util.function.Consumer;

public class ExecutorManager {

    private static final Logger LOGGER = LoggerFactory.getLogger(ExecutorManager.class);

    private final BucketTaskPriorityQueue globalWorkQueue;
    private final ConcurrentMap<LockToken, FreeableTaskList> lockListeners = new ConcurrentHashMap<>();
    private final WorkerThread[] workerThreads;
    public final Semaphore waitObj = new Semaphore(0);

    public ExecutorManager(int workerThreadCount) {
        this(workerThreadCount, thread -> {});
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer) {
        this(workerThreadCount, threadInitializer, 64);
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer, int priorityCount) {
        this(workerThreadCount, threadInitializer, null, priorityCount);
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer, Runnable threadPrologue, int priorityCount) {
        this.globalWorkQueue = new BucketTaskPriorityQueue(priorityCount);
        this.workerThreads = new WorkerThread[workerThreadCount];
        for (int i = 0; i < workerThreadCount; i++) {
            final WorkerThread thread = new WorkerThread(this, threadPrologue);
            threadInitializer.accept(thread);
            thread.start();
            this.workerThreads[i] = thread;
        }
    }

    boolean tryLock(Task task) {
        retry:
        while (true) {
            final LockToken[] lockTokens = task.lockTokens();
            if (lockTokens.length == 0) {
                return true;
            }

            final FreeableTaskList listenerSet = new FreeableTaskList();
            for (int i = 0; i < lockTokens.length; i++) {
                final LockToken token = lockTokens[i];
                final FreeableTaskList present = this.lockListeners.putIfAbsent(token, listenerSet);
                if (present != null) {
                    for (int j = 0; j < i; j++) {
                        this.lockListeners.remove(lockTokens[j], listenerSet);
                    }
                    callListeners(listenerSet);
                    synchronized (present) {
                        if (present.freed) {
                            continue retry;
                        } else {
                            present.add(task);
                        }
                    }
                    return false;
                }
            }
            return true;
        }
    }

    void releaseLocks(Task task) {
        FreeableTaskList expectedListeners = null;
        for (LockToken token : task.lockTokens()) {
            final FreeableTaskList listeners = this.lockListeners.remove(token);
            if (listeners != null) {
                if (expectedListeners == null) {
                    expectedListeners = listeners;
                } else {
                    Assertions.assertTrue(expectedListeners == listeners, "Inconsistent lock listeners");
                }
            } else {
                throw new IllegalStateException("Lock token " + token + " is not locked");
            }
        }
        if (expectedListeners != null) {
            callListeners(expectedListeners);
        }
    }

    private void callListeners(FreeableTaskList listeners) {
        synchronized (listeners) {
            listeners.freed = true;
            if (listeners.isEmpty()) {
                return;
            }
            for (Task listener : listeners) {
                listener.reset();
                this.reschedule0(listener, listener.pendingPriority);
            }
        }
    }

    Task doDequeueFIFO() {
        return this.globalWorkQueue.dequeue();
    }

    Task doDequeueAtPriority(int priority) {
        return this.globalWorkQueue.dequeue(priority);
    }

    void executeTask0(Task task) {
        if (task == Task.TOMBSTONE) {
            return;
        }

        try {
            if (!this.tryLock(task)) {
                return;
            }
            final ReleaseOnce release = new ReleaseOnce(this, task);
            try {
                task.run(release);
            } catch (Throwable t) {
                try {
                    release.run();
                } catch (Throwable t1) {
                    t.addSuppressed(t1);
                    LOGGER.error("Exception thrown while releasing locks", t);
                }
                try {
                    task.propagateException(t);
                } catch (Throwable t1) {
                    t.addSuppressed(t1);
                    LOGGER.error("Exception thrown while propagating exception", t);
                }
            }
        } catch (Throwable t) {
            LOGGER.error("Exception thrown while executing task", t);
        }
    }

    public void shutdown() {
        for (WorkerThread workerThread : this.workerThreads) {
            workerThread.shutdown();
        }
        this.waitObj.release(Math.max(1, this.workerThreads.length) * 128);
    }

    public void schedule(Task task, int priority) {
        reschedule0(task, priority);
    }

    private void reschedule0(Task task, int priority) {
        task.pendingPriority = priority;
        if (this.globalWorkQueue.requeue(task, priority)) {
            this.waitObj.release(1);
        }
    }

    public void schedule(Runnable runnable, int priority) {
        this.schedule(new SimpleTask(runnable), priority);
    }

    public Executor executor(int priority) {
        return runnable -> this.schedule(runnable, priority);
    }

    public void changePriority(Task task, int priority) {
        this.reschedule0(task, priority);
    }

    private static final class ReleaseOnce implements Runnable {
        private static final VarHandle VH_RELEASED;

        static {
            try {
                VH_RELEASED = MethodHandles.lookup().findVarHandle(ReleaseOnce.class, "released", boolean.class);
            } catch (ReflectiveOperationException e) {
                throw new ExceptionInInitializerError(e);
            }
        }

        private final ExecutorManager owner;
        private final Task task;
        @SuppressWarnings("unused")
        private boolean released;

        private ReleaseOnce(ExecutorManager owner, Task task) {
            this.owner = owner;
            this.task = task;
        }

        @Override
        public void run() {
            if (VH_RELEASED.compareAndSet(this, false, true)) {
                this.owner.releaseLocks(this.task);
            }
        }
    }

    private static class FreeableTaskList extends ReferenceArrayList<Task> {
        private boolean freed = false;
    }

}
