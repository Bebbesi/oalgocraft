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
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;

public class ExecutorManager {

    private static final Logger LOGGER = LoggerFactory.getLogger(ExecutorManager.class);

    private final BucketTaskPriorityQueue globalWorkQueue;
    private final ConcurrentMap<LockToken, FreeableTaskList> lockListeners = new ConcurrentHashMap<>();
    private final WorkerThread[] workerThreads;
    private final AtomicBoolean shutdown = new AtomicBoolean(false);
    public final Semaphore waitObj = new Semaphore(0);

    public ExecutorManager(int workerThreadCount) {
        this(workerThreadCount, thread -> {});
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer) {
        this(workerThreadCount, threadInitializer, 64);
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer, int priorityCount) {
        this(workerThreadCount, threadInitializer, null, null, priorityCount);
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer, Runnable threadPrologue, int priorityCount) {
        this(workerThreadCount, threadInitializer, threadPrologue, null, priorityCount);
    }

    public ExecutorManager(int workerThreadCount, Consumer<Thread> threadInitializer, Runnable threadPrologue, Runnable threadEpilogue, int priorityCount) {
        this.globalWorkQueue = new BucketTaskPriorityQueue(priorityCount);
        this.workerThreads = new WorkerThread[workerThreadCount];
        for (int i = 0; i < workerThreadCount; i++) {
            final WorkerThread thread = new WorkerThread(this, threadPrologue, threadEpilogue);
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
                    if (present == listenerSet) {
                        throw new IllegalArgumentException("Duplicate lock token: " + token);
                    }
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
            final int len = listeners.size();
            if (len == 0) {
                return;
            }
            for (int i = 0; i < len; i++) {
                final Task listener = listeners.get(i);
                listener.reset();
                this.reschedulePending(listener, listener.pendingPriority);
            }
            listeners.clear();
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
            final boolean locked;
            try {
                locked = this.tryLock(task);
            } catch (Throwable t) {
                try {
                    task.propagateException(t);
                } catch (Throwable t1) {
                    t.addSuppressed(t1);
                    LOGGER.error("Exception thrown while propagating exception", t);
                }
                LOGGER.error("Exception thrown while locking task", t);
                return;
            }
            if (!locked) {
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

    public boolean isShutdown() {
        return this.shutdown.get();
    }

    public void shutdown() {
        if (!this.shutdown.compareAndSet(false, true)) {
            return;
        }
        for (WorkerThread workerThread : this.workerThreads) {
            workerThread.shutdown();
        }
        if (this.workerThreads.length > 0) {
            this.waitObj.release(this.workerThreads.length);
        }
    }

    public boolean awaitTermination(long timeout, TimeUnit unit) throws InterruptedException {
        final long deadlineNanos = System.nanoTime() + unit.toNanos(Math.max(0L, timeout));
        for (WorkerThread workerThread : this.workerThreads) {
            final long remainingNanos = deadlineNanos - System.nanoTime();
            if (remainingNanos <= 0L) {
                if (workerThread.isAlive()) {
                    return false;
                }
                continue;
            }
            final long millis = remainingNanos / 1_000_000L;
            final int nanos = (int) (remainingNanos % 1_000_000L);
            workerThread.join(millis, nanos);
            if (workerThread.isAlive()) {
                return false;
            }
        }
        return true;
    }

    public void schedule(Task task, int priority) {
        if (this.shutdown.get()) {
            return;
        }
        reschedule0(task, priority);
    }

    private void reschedule0(Task task, int priority) {
        if (this.shutdown.get()) {
            return;
        }
        task.pendingPriority = priority;
        if (this.globalWorkQueue.requeue(task, priority)) {
            this.waitObj.release(1);
        }
    }

    private void reschedulePending(Task task, int priority) {
        if (this.shutdown.get()) {
            return;
        }
        if (this.globalWorkQueue.requeueAtPending(task, priority)) {
            this.waitObj.release(1);
        }
        final int latest = task.pendingPriority;
        if (latest != priority && !this.shutdown.get()) {
            this.reschedule0(task, latest);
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

        private FreeableTaskList() {
            super(0);
        }
    }

}
