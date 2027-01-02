package com.oalgocraft.core.jei;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Function;
import java.util.function.Predicate;
import java.util.function.Supplier;

/**
 * Pure (JEI-API-free) visibility state tracker used by {@link AgeJeiPlugin} so disconnect/logout
 * guards and rejoin refresh behavior stay decoupled from optional {@code compileOnly} JEI classes
 * and remain directly unit-testable without a running Minecraft client or bound item components.
 *
 * <p>Guarantees that all age-hidden stacks (e.g. 13,886+ stacks on join) are partitioned in one
 * pass and removed via a single bulk {@code removeAtRuntime} call with zero per-stack filter churn.
 */
final class AgeJeiVisibility<K, S> {
    private static final class MultiStacks<S> extends ArrayList<S> {
        MultiStacks(S first, S second) {
            super(2);
            add(first);
            add(second);
        }
    }

    private final Function<S, K> keyExtractor;
    private final Predicate<S> isEmpty;
    // JEI's getAllItemStacks() omits stacks removed at runtime, so we cache them to restore when Age advances.
    // Single-stack keys store the S instance directly; keys with 2+ stacks promote to MultiStacks<S>.
    private final Map<K, Object> hiddenStacks = new HashMap<>(4096);
    private boolean initialSyncDone;

    AgeJeiVisibility(Function<S, K> keyExtractor, Predicate<S> isEmpty) {
        this.keyExtractor = keyExtractor;
        this.isEmpty = isEmpty;
    }

    static boolean canRefresh(boolean hasRuntime, boolean hasPlayer, boolean hasLevel, boolean isConnected) {
        return hasRuntime && hasPlayer && hasLevel && isConnected;
    }

    void clear() {
        hiddenStacks.clear();
        initialSyncDone = false;
    }

    boolean isInitialSyncDone() {
        return initialSyncDone;
    }

    int hiddenItemCount() {
        return hiddenStacks.size();
    }

    int hiddenStackCount() {
        int total = 0;
        for (Object value : hiddenStacks.values()) {
            if (value instanceof MultiStacks<?> list) {
                total += list.size();
            } else {
                total++;
            }
        }
        return total;
    }

    /**
     * Reconciles visible and cached-hidden stacks against {@code isLocked}. When
     * {@code !hasRuntime || !sessionActive}, returns immediately without invoking any supplier or
     * runtime-mutation callback (preventing JEI {@code addIngredientsAtRuntime} calls during logout
     * while server configs are unloading).
     */
    void refresh(
            boolean hasRuntime,
            boolean sessionActive,
            Supplier<Collection<S>> visibleSupplier,
            Predicate<S> isLocked,
            Consumer<List<S>> addAtRuntime,
            Consumer<List<S>> removeAtRuntime
    ) {
        refresh(hasRuntime, sessionActive, visibleSupplier, isLocked, addAtRuntime, null, removeAtRuntime);
    }

    /**
     * Reconciles visible and cached-hidden stacks against {@code isLocked}. When items are
     * restored via {@code addAtRuntime}, {@code refreshAtRuntime} is invoked immediately afterwards
     * so JEI rebuilds its {@code ListElementInfo} / Lucene search index now that locked items'
     * real display names (previously masked to {@code "???"} by {@code ItemStackHoverNameMixin}
     * at JEI startup) are exposed.
     */
    void refresh(
            boolean hasRuntime,
            boolean sessionActive,
            Supplier<Collection<S>> visibleSupplier,
            Predicate<S> isLocked,
            Consumer<List<S>> addAtRuntime,
            Consumer<List<S>> refreshAtRuntime,
            Consumer<List<S>> removeAtRuntime
    ) {
        refresh(hasRuntime, sessionActive, visibleSupplier, isLocked, null, addAtRuntime, refreshAtRuntime, removeAtRuntime);
    }

    /**
     * Reconciles visible and cached-hidden stacks against {@code isLocked} in a single bulk pass:
     * <ol>
     *   <li>First checks previously-hidden stacks and collects any newly unlocked stacks into a
     *       single {@code show} batch (skipping newly hidden stacks that have not been inserted yet).</li>
     *   <li>Next scans currently visible stacks once, partitioning newly locked stacks into a single
     *       {@code hide} batch and (on the first pass) any unlocked stacks needing display-name
     *       refresh into {@code initialRefresh}.</li>
     *   <li>Emits at most ONE bulk {@code addAtRuntime}, ONE bulk {@code refreshAtRuntime}, and ONE
     *       bulk {@code removeAtRuntime} call so JEI updates its filter/visibility in bulk rather
     *       than per-stack.</li>
     * </ol>
     */
    @SuppressWarnings("unchecked")
    int refresh(
            boolean hasRuntime,
            boolean sessionActive,
            Supplier<Collection<S>> visibleSupplier,
            Predicate<S> isLocked,
            Predicate<S> needsInitialRefresh,
            Consumer<List<S>> addAtRuntime,
            Consumer<List<S>> refreshAtRuntime,
            Consumer<List<S>> removeAtRuntime
    ) {
        if (!hasRuntime || !sessionActive) {
            return -1;
        }

        boolean firstPass = !initialSyncDone;
        initialSyncDone = true;

        // 1. Check previously cached hidden stacks FIRST so newly hidden stacks from step 2 are
        //    never re-evaluated a second time inside the same pass.
        List<S> show = hiddenStacks.isEmpty() ? List.of() : new ArrayList<>(Math.min(hiddenStacks.size(), 4096));
        if (!hiddenStacks.isEmpty()) {
            Iterator<Map.Entry<K, Object>> it = hiddenStacks.entrySet().iterator();
            while (it.hasNext()) {
                Object val = it.next().getValue();
                if (val instanceof MultiStacks<?> multi) {
                    MultiStacks<S> list = (MultiStacks<S>) multi;
                    if (!list.isEmpty() && !isLocked.test(list.getFirst())) {
                        show.addAll(list);
                        it.remove();
                    }
                } else {
                    S single = (S) val;
                    if (!isLocked.test(single)) {
                        show.add(single);
                        it.remove();
                    }
                }
            }
        }

        // 2. Scan currently visible stacks once and collect every newly locked stack into a single bulk list.
        Collection<S> visible = visibleSupplier.get();
        int visibleCount = visible.size();
        int hideCap = visibleCount > 1024 ? Math.min(visibleCount, 16_384)
                : (visibleCount > 64 ? Math.min(visibleCount, 1024) : 16);
        List<S> hide = new ArrayList<>(hideCap);
        List<S> initialRefresh = firstPass && needsInitialRefresh != null ? new ArrayList<>() : null;

        for (S stack : visible) {
            if (stack == null || isEmpty.test(stack)) continue;
            if (isLocked.test(stack)) {
                K key = keyExtractor.apply(stack);
                Object existing = hiddenStacks.get(key);
                if (existing == null) {
                    hiddenStacks.put(key, stack);
                } else if (existing instanceof MultiStacks<?> multi) {
                    ((MultiStacks<S>) multi).add(stack);
                } else {
                    hiddenStacks.put(key, new MultiStacks<>((S) existing, stack));
                }
                hide.add(stack);
            } else if (initialRefresh != null && needsInitialRefresh.test(stack)) {
                initialRefresh.add(stack);
            }
        }

        // 3. Emit single bulk JEI mutations (zero per-stack filter churn).
        if (!show.isEmpty()) {
            addAtRuntime.accept(show);
        }
        if (refreshAtRuntime != null) {
            if (!show.isEmpty() && initialRefresh != null && !initialRefresh.isEmpty()) {
                List<S> combined = new ArrayList<>(show.size() + initialRefresh.size());
                combined.addAll(show);
                combined.addAll(initialRefresh);
                refreshAtRuntime.accept(combined);
            } else if (!show.isEmpty()) {
                refreshAtRuntime.accept(show);
            } else if (initialRefresh != null && !initialRefresh.isEmpty()) {
                refreshAtRuntime.accept(initialRefresh);
            }
        }
        if (!hide.isEmpty()) {
            removeAtRuntime.accept(hide);
        }
        return Math.max(0, visibleCount - hide.size() + show.size());
    }
}
