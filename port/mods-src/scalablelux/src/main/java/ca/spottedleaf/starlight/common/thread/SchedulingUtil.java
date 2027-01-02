package ca.spottedleaf.starlight.common.thread;

import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.interndep.flowsched.executor.LockToken;

public class SchedulingUtil {

    public static void scheduleTask(int ownerTag, Runnable task, int x, int z, int radius) {
        if (radius < 0) {
            throw new IllegalArgumentException("radius must be non-negative: " + radius);
        }
        final int side = radius * 2 + 1;
        final LockToken[] lockTokens = new LockToken[side * side];
        int idx = 0;
        for (int i = -radius; i <= radius; i++) {
            for (int j = -radius; j <= radius; j++) {
                lockTokens[idx++] = new LockTokenImpl(ownerTag, CoordinateUtils.getChunkKey(x + i, z + j));
            }
        }
        final SimpleTask simpleTask = new SimpleTask(task, lockTokens);
        GlobalExecutors.getPrioritizedScheduler().schedule(simpleTask, 0);
    }

    public static boolean isExternallyManaged() {
        return false;
    }

}
