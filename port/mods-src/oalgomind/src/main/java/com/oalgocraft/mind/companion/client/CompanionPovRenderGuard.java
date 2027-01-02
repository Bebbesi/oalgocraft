package com.oalgocraft.mind.companion.client;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Lightweight, leak-proof {@link AutoCloseable} scope guard that hides ONLY the target
 * companion entity's own mesh during its first-person POV render pass (preventing hair,
 * hood, or head geometry from clipping into the POV camera), while keeping the local player
 * (e.g. Kaira), other companions, and all other entities 100% visible.
 *
 * <p>Design properties:
 * <ul>
 *   <li><b>Zero-allocation fast path</b>: when no POV pass is active,
 *       {@link #shouldHideEntity(UUID)} performs a single volatile read and returns {@code false}.
 *       When a single companion is suppressed (the 99.9% hot case), it compares against a single
 *       volatile {@link UUID} reference without hashing or touching the concurrent map.</li>
 *   <li><b>Cross-thread visibility</b>: works seamlessly for both single-threaded render passes
 *       (Engine A off-screen GPU renderer) and parallel scanline workers (Engine B textured DDA
 *       raymarcher).</li>
 *   <li><b>Nestable &amp; idempotent</b>: reference-counted per UUID with unboxed counters; calling
 *       {@link Scope#close()} multiple times is a safe no-op that never corrupts outer scopes.</li>
 *   <li><b>Leak-proof &amp; reset-safe</b>: monotonic generation counter ensures stale scopes
 *       closed after {@link #clearAll()} cannot decrement newly opened scopes.</li>
 * </ul>
 */
public final class CompanionPovRenderGuard {

    private static final Object LOCK = new Object();
    private static final ConcurrentHashMap<UUID, MutableCount> SUPPRESSED_COUNTS = new ConcurrentHashMap<>(4);
    private static final Scope NO_OP_SCOPE = new Scope(null, -1L, true);

    private static volatile int activeDepth = 0;
    private static volatile UUID singleSuppressedUuid = null;
    private static long generation = 0L;

    private CompanionPovRenderGuard() {
    }

    /**
     * Suppresses rendering of ONLY the entity with {@code companionUuid} until the returned
     * {@link Scope} is closed. Intended for use in a {@code try-with-resources} block:
     *
     * <pre>{@code
     * try (CompanionPovRenderGuard.Scope ignored =
     *         CompanionPovRenderGuard.suppressEntity(companion.getUUID())) {
     *     // Render POV pass: companion's own mesh is hidden; Kaira & all other entities render normally.
     * }
     * }</pre>
     *
     * @param companionUuid UUID of the companion entity to hide, or {@code null} for a no-op scope
     * @return an {@link AutoCloseable} scope whose {@link Scope#close()} does not throw checked exceptions
     */
    public static Scope suppressEntity(UUID companionUuid) {
        if (companionUuid == null) {
            return NO_OP_SCOPE;
        }
        final long scopeGen;
        synchronized (LOCK) {
            MutableCount existing = SUPPRESSED_COUNTS.get(companionUuid);
            if (existing == null) {
                int prevSize = SUPPRESSED_COUNTS.size();
                if (prevSize == 1) {
                    // Clear single-target shortcut BEFORE publishing the second map entry and activeDepth++.
                    singleSuppressedUuid = null;
                }
                SUPPRESSED_COUNTS.put(companionUuid, new MutableCount(1));
                if (prevSize == 0) {
                    singleSuppressedUuid = companionUuid;
                }
            } else {
                existing.value = existing.value + 1;
            }
            activeDepth++;
            scopeGen = generation;
        }
        return new Scope(companionUuid, scopeGen, false);
    }

    /**
     * Returns {@code true} iff {@code entityUuid} is currently suppressed by at least one active
     * POV render scope.
     *
     * <p>Hot-path safe: returns {@code false} via a single volatile read whenever no POV pass is
     * active, and compares a single volatile {@link UUID} without map lookup when one companion is
     * suppressed.
     */
    public static boolean shouldHideEntity(UUID entityUuid) {
        if (activeDepth == 0 || entityUuid == null) {
            return false;
        }
        UUID single = singleSuppressedUuid;
        if (single != null) {
            return single.equals(entityUuid);
        }
        return SUPPRESSED_COUNTS.containsKey(entityUuid);
    }

    /**
     * Returns {@code true} if any companion entity is currently suppressed.
     */
    public static boolean isAnySuppressed() {
        return activeDepth > 0;
    }

    /**
     * Returns the total number of active unclosed suppression scopes across all entities.
     */
    public static int activeScopeCount() {
        return activeDepth;
    }

    /**
     * Returns the active nesting depth for {@code entityUuid}, or {@code 0} if not suppressed.
     */
    public static int suppressionDepth(UUID entityUuid) {
        if (activeDepth == 0 || entityUuid == null) {
            return 0;
        }
        MutableCount count = SUPPRESSED_COUNTS.get(entityUuid);
        return count != null ? count.value : 0;
    }

    /**
     * Returns an immutable snapshot of all entity UUIDs currently suppressed.
     */
    public static Set<UUID> suppressedEntitiesSnapshot() {
        if (activeDepth == 0) {
            return Set.of();
        }
        synchronized (LOCK) {
            if (SUPPRESSED_COUNTS.isEmpty()) {
                return Set.of();
            }
            UUID single = singleSuppressedUuid;
            if (single != null && SUPPRESSED_COUNTS.size() == 1) {
                return Set.of(single);
            }
            return Set.copyOf(SUPPRESSED_COUNTS.keySet());
        }
    }

    /**
     * Clears all active entity suppressions (e.g. on client disconnect/logout or test teardown).
     * Previously issued unclosed {@link Scope} handles become safe no-ops on subsequent close.
     */
    public static void clearAll() {
        synchronized (LOCK) {
            singleSuppressedUuid = null;
            SUPPRESSED_COUNTS.clear();
            activeDepth = 0;
            generation++;
        }
    }

    private static void release(UUID companionUuid, long scopeGen) {
        synchronized (LOCK) {
            if (scopeGen != generation) {
                return;
            }
            MutableCount current = SUPPRESSED_COUNTS.get(companionUuid);
            if (current == null) {
                return;
            }
            if (current.value <= 1) {
                int prevSize = SUPPRESSED_COUNTS.size();
                if (prevSize == 1) {
                    singleSuppressedUuid = null;
                }
                current.value = 0;
                SUPPRESSED_COUNTS.remove(companionUuid);
                activeDepth = Math.max(0, activeDepth - 1);
                if (prevSize == 2 && SUPPRESSED_COUNTS.size() == 1) {
                    singleSuppressedUuid = SUPPRESSED_COUNTS.keySet().iterator().next();
                }
            } else {
                current.value = current.value - 1;
                activeDepth = Math.max(0, activeDepth - 1);
            }
        }
    }

    private static final class MutableCount {
        volatile int value;

        MutableCount(int initial) {
            this.value = initial;
        }
    }

    /**
     * Leak-proof, idempotent {@link AutoCloseable} guard handle returned by
     * {@link #suppressEntity(UUID)}. Its {@link #close()} method never throws a checked exception.
     */
    public static final class Scope implements AutoCloseable {
        private static final VarHandle CLOSED_VH;

        static {
            try {
                CLOSED_VH = MethodHandles.lookup().findVarHandle(Scope.class, "closed", boolean.class);
            } catch (ReflectiveOperationException e) {
                throw new ExceptionInInitializerError(e);
            }
        }

        private final UUID entityUuid;
        private final long scopeGeneration;
        @SuppressWarnings("FieldMayBeFinal")
        private volatile boolean closed;

        private Scope(UUID entityUuid, long scopeGeneration, boolean alreadyClosed) {
            this.entityUuid = entityUuid;
            this.scopeGeneration = scopeGeneration;
            this.closed = alreadyClosed;
        }

        /**
         * Returns the UUID suppressed by this scope, or {@code null} for a no-op scope.
         */
        public UUID entityUuid() {
            return entityUuid;
        }

        /**
         * Returns {@code true} if this scope has already been closed (or was created as a no-op).
         */
        public boolean isClosed() {
            return closed;
        }

        @Override
        public void close() {
            if (CLOSED_VH.compareAndSet(this, false, true) && entityUuid != null) {
                release(entityUuid, scopeGeneration);
            }
        }
    }
}
