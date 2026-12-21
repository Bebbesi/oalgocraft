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

    AgeJeiVisibility(Function<S, K> keyExtractor, Predicate<S> isEmpty) {
        this.keyExtractor = keyExtractor;
        this.isEmpty = isEmpty;
    }

    static boolean canRefresh(boolean hasRuntime, boolean hasPlayer, boolean hasLevel, boolean isConnected) {
        return hasRuntime && hasPlayer && hasLevel && isConnected;
    }

    void clear() {
        hiddenStacks.clear();
    }

    int hiddenItemCount() {
        return hiddenStacks.size();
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
        if (!hasRuntime || !sessionActive) {
            return;
        }

        List<S> hide = new ArrayList<>();
        List<S> show = new ArrayList<>();

        // 1. Check currently visible stacks and hide any newly locked items (caching them for later restore).
        for (S stack : visibleSupplier.get()) {
            if (stack == null || isEmpty.test(stack)) continue;
            if (isLocked.test(stack)) {
                hiddenStacks.computeIfAbsent(keyExtractor.apply(stack), k -> new ArrayList<>()).add(stack);
                hide.add(stack);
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
            if (refreshAtRuntime != null) {
                refreshAtRuntime.accept(show);
            }
        }
        if (!hide.isEmpty()) removeAtRuntime.accept(hide);
    }
}
