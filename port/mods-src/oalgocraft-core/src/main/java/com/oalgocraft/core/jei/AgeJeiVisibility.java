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
    private final Map<K, Object> hiddenStacks = new HashMap<>();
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
     * Reconciles visible and cached-hidden stacks against {@code isLocked}.
     * <ul>
     *   <li>When items are restored via {@code addAtRuntime}, {@code refreshAtRuntime} is invoked
     *       immediately afterwards so JEI rebuilds its {@code ListElementInfo} / Lucene search
     *       index now that locked items' real display names (previously masked to {@code "???"}
     *       by {@code ItemStackHoverNameMixin}) are exposed.</li>
     *   <li>On the first active refresh after {@link #clear()} (i.e. right after JEI runtime
     *       startup), any currently-visible unlocked stack matching {@code needsInitialRefresh}
     *       (for example Age &gt; 1 stacks if {@code AgeSyncPacket} or Creative mode raced ahead
     *       of {@code onRuntimeAvailable} after {@code JeiGuiStarter} already indexed them as
     *       {@code "???"}) is also passed to {@code refreshAtRuntime} once.</li>
     * </ul>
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

        Collection<S> visible = visibleSupplier.get();
        int visibleCount = visible.size();
        List<S> hide = visibleCount > 64 ? new ArrayList<>(Math.min(visibleCount, 1024)) : new ArrayList<>();
        List<S> show = hiddenStacks.isEmpty() ? new ArrayList<>() : new ArrayList<>(Math.min(hiddenStacks.size(), 1024));
        List<S> initialRefresh = firstPass && needsInitialRefresh != null ? new ArrayList<>() : null;

        // 1. Check currently visible stacks and hide any newly locked items (caching them for later restore).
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

        // 2. Check cached hidden stacks and restore any that are now unlocked.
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
        if (!hide.isEmpty()) removeAtRuntime.accept(hide);
        return Math.max(0, visibleCount - hide.size() + show.size());
    }
}
