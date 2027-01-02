package ca.spottedleaf.starlight.interndep.flowsched.executor;

import java.lang.invoke.VarHandle;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicIntegerArray;
import java.util.concurrent.atomic.AtomicLong;

/**
 * A priority queue with fixed number of priorities and allows changing priorities of elements.
 * Uses a 64-bit non-empty bucket bitmask for O(1) dequeue when priorityCount &lt;= 64.
 */
public class BucketTaskPriorityQueue {

    private final AtomicIntegerArray taskCount;
    private final ConcurrentLinkedQueue<Task>[] priorities;
    private final AtomicLong nonEmptyMask;
    private final boolean useBitmask;

    public BucketTaskPriorityQueue(int priorityCount) {
        if (priorityCount <= 0) {
            throw new IllegalArgumentException("priorityCount must be positive: " + priorityCount);
        }
        this.taskCount = new AtomicIntegerArray(priorityCount);
        //noinspection unchecked
        this.priorities = new ConcurrentLinkedQueue[priorityCount];
        for (int i = 0; i < priorityCount; i++) {
            this.priorities[i] = new ConcurrentLinkedQueue<>();
        }
        this.useBitmask = priorityCount <= Long.SIZE;
        this.nonEmptyMask = this.useBitmask ? new AtomicLong(0L) : null;
        VarHandle.fullFence();
    }

    private void markNonEmpty(int priority) {
        if (!this.useBitmask) {
            return;
        }
        final long bit = 1L << priority;
        long cur;
        do {
            cur = this.nonEmptyMask.get();
            if ((cur & bit) != 0L) {
                return;
            }
        } while (!this.nonEmptyMask.compareAndSet(cur, cur | bit));
    }

    private void clearIfEmpty(int priority) {
        if (!this.useBitmask) {
            return;
        }
        final long bit = 1L << priority;
        long cur;
        do {
            cur = this.nonEmptyMask.get();
            if ((cur & bit) == 0L) {
                break;
            }
        } while (!this.nonEmptyMask.compareAndSet(cur, cur & ~bit));
        // Close enqueue/clear race: if a concurrent enqueue incremented count after we cleared the bit, restore it.
        if (this.taskCount.get(priority) > 0) {
            this.markNonEmpty(priority);
        }
    }

    private void enqueue0(Task element, int priority) {
        this.priorities[priority].add(element);
        this.taskCount.incrementAndGet(priority);
        this.markNonEmpty(priority);
    }

    public Task dequeue() {
        if (this.useBitmask) {
            long mask = this.nonEmptyMask.get();
            while (mask != 0L) {
                final int priority = Long.numberOfTrailingZeros(mask);
                final Task task = this.dequeue(priority);
                if (task != null) {
                    return task;
                }
                mask &= ~(1L << priority);
            }
            return null;
        }
        for (int i = 0; i < this.priorities.length; i++) {
            final Task task = this.dequeue(i);
            if (task != null) {
                return task;
            }
        }
        return null;
    }

    Task dequeue(int priority) {
        if (this.taskCount.get(priority) == 0) {
            this.clearIfEmpty(priority);
            return null;
        }

        final ConcurrentLinkedQueue<Task> queue = this.priorities[priority];
        Task element = queue.poll();
        if (element == null) {
            if (this.taskCount.get(priority) <= 0) {
                this.clearIfEmpty(priority);
            }
            return null;
        }

        if (!element.pollAtPriority(priority)) {
            element = Task.TOMBSTONE;
        }

        if (this.taskCount.decrementAndGet(priority) == 0) {
            this.clearIfEmpty(priority);
        }
        return element;
    }

    public boolean requeue(Task task, int priority) {
        if (priority < 0 || priority >= priorities.length) {
            throw new IllegalArgumentException("Priority out of range");
        }

        task.pendingPriority = priority;
        if (task.changePriority(priority)) {
            this.enqueue0(task, priority);
            return true;
        } else {
            return false;
        }
    }

    /**
     * Requeues a reset task at a previously captured pending priority without clobbering
     * a concurrent {@link Task#pendingPriority} update from {@code changePriority}.
     */
    boolean requeueAtPending(Task task, int priority) {
        if (priority < 0 || priority >= priorities.length) {
            throw new IllegalArgumentException("Priority out of range");
        }

        if (task.changePriority(priority)) {
            this.enqueue0(task, priority);
            return true;
        } else {
            return false;
        }
    }

    public int size() {
        int estimate = 0;
        for (int i = 0; i < this.priorities.length; i++) {
            estimate += taskCount.get(i);
        }
        return estimate;
    }

}
