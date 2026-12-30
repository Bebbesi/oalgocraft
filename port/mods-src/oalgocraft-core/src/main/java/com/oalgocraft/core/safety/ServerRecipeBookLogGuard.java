package com.oalgocraft.core.safety;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import org.slf4j.Logger;

/**
 * Batches {@code ServerRecipeBook#loadRecipes} unrecognized-recipe {@code ERROR} log floods
 * (commonly hundreds of stale entries on player join after removing mods) into {@code DEBUG}
 * per-entry lines plus a single concise {@code INFO} summary per batch.
 *
 * <p>Vanilla pruning semantics remain completely unchanged; unrelated {@code Logger.error} calls
 * pass straight through.
 */
public final class ServerRecipeBookLogGuard {
    static final String UNRECOGNIZED_MARKER = "unrecognized recipe";
    static final int MAX_SUMMARY_NAMESPACES = 8;

    private static final ThreadLocal<BatchState> ACTIVE = new ThreadLocal<>();

    private ServerRecipeBookLogGuard() {}

    public static void begin() {
        BatchState state = ACTIVE.get();
        if (state == null) {
            state = new BatchState();
            ACTIVE.set(state);
        }
        state.depth++;
    }

    public static void end(Logger logger) {
        BatchState state = ACTIVE.get();
        if (state == null) {
            return;
        }
        state.depth--;
        if (state.depth > 0) {
            return;
        }
        ACTIVE.remove();
        if (state.total > 0 && logger != null) {
            logger.info(
                    "[oalgocraft] Pruned {} unrecognized recipe-book {} on load ({})",
                    state.total,
                    state.total == 1 ? "entry" : "entries",
                    formatCounts(state.byNamespace));
        }
    }

    public static boolean tryRecordAndDowngrade(String message, Object recipeArg) {
        BatchState state = ACTIVE.get();
        if (state == null || !isUnrecognizedRecipeMessage(message)) {
            return false;
        }
        state.total++;
        state.byNamespace.merge(extractNamespace(recipeArg), 1, Integer::sum);
        return true;
    }

    static boolean isUnrecognizedRecipeMessage(String message) {
        return message != null && message.contains(UNRECOGNIZED_MARKER);
    }

    static String extractNamespace(Object recipeArg) {
        if (recipeArg instanceof ResourceKey<?> key) {
            Identifier id = key.identifier();
            if (id != null && !id.getNamespace().isEmpty()) {
                return id.getNamespace();
            }
        } else if (recipeArg instanceof Identifier id) {
            if (!id.getNamespace().isEmpty()) {
                return id.getNamespace();
            }
        }
        return "unknown";
    }

    static String formatCounts(Map<String, Integer> counts) {
        if (counts.isEmpty()) {
            return "";
        }
        List<Map.Entry<String, Integer>> entries = new ArrayList<>(counts.entrySet());
        entries.sort((a, b) -> {
            int cmp = Integer.compare(b.getValue(), a.getValue());
            return cmp != 0 ? cmp : a.getKey().compareTo(b.getKey());
        });
        int shown = Math.min(MAX_SUMMARY_NAMESPACES, entries.size());
        StringBuilder sb = new StringBuilder(shown * 16 + 16);
        for (int i = 0; i < shown; i++) {
            if (i > 0) {
                sb.append(", ");
            }
            Map.Entry<String, Integer> e = entries.get(i);
            sb.append(e.getKey()).append('=').append(e.getValue());
        }
        int remaining = entries.size() - shown;
        if (remaining > 0) {
            sb.append(", +").append(remaining).append(" more");
        }
        return sb.toString();
    }

    static boolean hasActiveBatch() {
        return ACTIVE.get() != null;
    }

    private static final class BatchState {
        int depth;
        int total;
        final Map<String, Integer> byNamespace = new HashMap<>();
    }
}
