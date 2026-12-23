package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.ForkJoinPool;
import java.util.concurrent.ForkJoinTask;
import java.util.concurrent.RecursiveAction;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Parallelizes NeoForge {@code NeoForgeRegistryCallbacks$BlockCallbacks.lambda$onBake$0()}
 * ({@code BlockStateBase::initCache}) across all available CPU cores.
 *
 * <p>Blocks are sorted largest-state-count-first (LPT scheduling) and dispatched via a shared
 * work-stealing index so each {@link Block}'s {@code getPossibleStates()} runs sequentially on a
 * single worker thread (preventing any per-block non-concurrent lazy shape cache races) while
 * distinct blocks execute in parallel across cores.
 *
 * <p>Safety guard: if FerriteCore's {@code BlockStateCacheImpl} is present on the classpath and
 * its {@code CACHE_COLLIDE} or {@code CACHE_FACE_STURDY} maps are NOT synchronized/concurrent,
 * falls back cleanly to sequential execution.
 */
public final class BlockCallbacksParallelInit {
    static final int MIN_PARALLEL_BLOCKS = 256;

    private BlockCallbacksParallelInit() {}

    /**
     * Checks whether it is safe to run {@code BlockStateBase.initCache()} concurrently across
     * distinct {@link Block} instances.
     */
    public static boolean isSafeToParallelize() {
        if (!OalgoPerfFlags.PARALLEL_BLOCKSTATE_INIT) {
            return false;
        }
        if (Runtime.getRuntime().availableProcessors() <= 1) {
            return false;
        }
        return isFerriteCoreThreadSafe();
    }

    static boolean isFerriteCoreThreadSafe() {
        try {
            Class<?> impl = Class.forName(
                    "malte0811.ferritecore.impl.BlockStateCacheImpl",
                    false,
                    BlockCallbacksParallelInit.class.getClassLoader());
            return isThreadSafeMapField(impl, "CACHE_COLLIDE")
                    && isThreadSafeMapField(impl, "CACHE_FACE_STURDY");
        } catch (ClassNotFoundException ignored) {
            // FerriteCore not installed -> vanilla Block.SHAPE_FULL_BLOCK_CACHE (Guava LoadingCache)
            // and Block.OCCLUSION_CACHE (ThreadLocal) are thread-safe.
            return true;
        } catch (Throwable t) {
            OalgoCraft.LOG.warn(
                    "[oalgocraft-perf] Unable to verify FerriteCore thread-safety; using sequential initCache: {}",
                    t.toString());
            return false;
        }
    }

    static boolean isThreadSafeMapField(Class<?> owner, String fieldName) throws Exception {
        Field f = owner.getDeclaredField(fieldName);
        f.setAccessible(true);
        Object value = f.get(null);
        return isThreadSafeMapInstance(value);
    }

    static boolean isThreadSafeMapInstance(Object value) {
        if (value == null) {
            return true;
        }
        if (value instanceof ConcurrentMap<?, ?>) {
            return true;
        }
        String className = value.getClass().getName();
        return className.contains("SynchronizedMap") || className.contains("Concurrent");
    }

    /**
     * Runs {@code BlockStateBase::initCache} across all {@code addedBlocks} in parallel (by block)
     * and clears {@code addedBlocks}. Returns {@code true} if handled in parallel; {@code false}
     * to let vanilla sequential loop run.
     */
    public static boolean initAllParallel(Set<Block> addedBlocks) {
        if (addedBlocks == null || addedBlocks.size() < MIN_PARALLEL_BLOCKS) {
            return false;
        }
        if (!isSafeToParallelize()) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] Parallel BlockState.initCache skipped (FerriteCore maps unsynchronized or disabled); using sequential init");
            return false;
        }

        long t0 = System.nanoTime();
        List<Block> blocks = new ArrayList<>(addedBlocks);
        // LPT scheduling: largest state-count blocks first so no single massive block straggles at the end.
        blocks.sort(Comparator.comparingInt(
                (Block b) -> b.getStateDefinition().getPossibleStates().size()).reversed());

        int totalStates = 0;
        for (int i = 0, n = blocks.size(); i < n; i++) {
            totalStates += blocks.get(i).getStateDefinition().getPossibleStates().size();
        }

        int workers = Math.max(1, Math.min(Runtime.getRuntime().availableProcessors(), blocks.size()));
        runWorkStealing(blocks, workers, block -> {
            List<BlockState> states = block.getStateDefinition().getPossibleStates();
            for (int i = 0, n = states.size(); i < n; i++) {
                states.get(i).initCache();
            }
        });
        addedBlocks.clear();

        long elapsedMs = (System.nanoTime() - t0) / 1_000_000L;
        OalgoCraft.LOG.info(
                "[oalgocraft-perf] Parallel BlockState.initCache completed: {} states across {} blocks in {} ms ({} workers)",
                totalStates,
                blocks.size(),
                elapsedMs,
                workers);
        return true;
    }

    static <T> void runWorkStealing(List<T> items, int workers, Consumer<T> action) {
        int count = items.size();
        if (count == 0) {
            return;
        }
        if (workers <= 1 || count == 1) {
            for (int i = 0; i < count; i++) {
                action.accept(items.get(i));
            }
            return;
        }
        AtomicInteger nextIndex = new AtomicInteger(0);
        List<RecursiveAction> tasks = new ArrayList<>(workers);
        for (int w = 0; w < workers; w++) {
            tasks.add(new RecursiveAction() {
                @Override
                protected void compute() {
                    while (true) {
                        int idx = nextIndex.getAndIncrement();
                        if (idx >= count) {
                            return;
                        }
                        action.accept(items.get(idx));
                    }
                }
            });
        }
        if (ForkJoinTask.inForkJoinPool()) {
            ForkJoinTask.invokeAll(tasks);
        } else {
            ForkJoinPool.commonPool().invoke(new RecursiveAction() {
                @Override
                protected void compute() {
                    ForkJoinTask.invokeAll(tasks);
                }
            });
        }
    }
}
