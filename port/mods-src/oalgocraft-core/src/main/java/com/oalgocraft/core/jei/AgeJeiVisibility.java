package com.oalgocraft.core.jei;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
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
    private final Function<S, K> keyExtractor;
    private final Predicate<S> isEmpty;
    // JEI's getAllItemStacks() omits stacks removed at runtime, so we cache them to restore when Age advances.
    private final Map<K, List<S>> hiddenStacks = new HashMap<>();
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
        for (List<S> stacks : hiddenStacks.values()) {
            total += stacks.size();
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
    void refresh(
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
            return;
        }

        boolean firstPass = !initialSyncDone;
        initialSyncDone = true;

        List<S> hide = new ArrayList<>();
        List<S> show = new ArrayList<>();
        List<S> initialRefresh = firstPass && needsInitialRefresh != null ? new ArrayList<>() : null;

        // 1. Check currently visible stacks and hide any newly locked items (caching them for later restore).
        for (S stack : visibleSupplier.get()) {
            if (stack == null || isEmpty.test(stack)) continue;
            if (isLocked.test(stack)) {
                hiddenStacks.computeIfAbsent(keyExtractor.apply(stack), k -> new ArrayList<>()).add(stack);
                hide.add(stack);
            } else if (initialRefresh != null && needsInitialRefresh.test(stack)) {
                initialRefresh.add(stack);
            }
        }

        // 2. Check cached hidden stacks and restore any that are now unlocked.
        Set<K> toRestore = new HashSet<>();
        for (Map.Entry<K, List<S>> entry : hiddenStacks.entrySet()) {
            List<S> stacks = entry.getValue();
            if (!stacks.isEmpty() && !isLocked.test(stacks.getFirst())) {
                show.addAll(stacks);
                toRestore.add(entry.getKey());
            }
        }
        toRestore.forEach(hiddenStacks::remove);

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
    }
}
