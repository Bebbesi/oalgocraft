package com.oalgocraft.core.safety;

import java.util.HashMap;
import java.util.Map;
import java.util.function.Predicate;
import net.minecraft.resources.Identifier;
import net.neoforged.fml.ModList;
import org.slf4j.Logger;

/**
 * Downgrades {@code PlayerAdvancements#applyFrom} missing-advancement {@code WARN} lines strictly
 * for unloaded non-{@code minecraft} mod namespaces, emitting one concise {@code INFO} summary
 * per batch while keeping loaded mods and {@code minecraft} warnings at {@code WARN}.
 */
public final class PlayerAdvancementsLogGuard {
    static final String IGNORED_MARKER = "Ignored advancement";

    private static final ThreadLocal<BatchState> ACTIVE = new ThreadLocal<>();

    private PlayerAdvancementsLogGuard() {}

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
                    "[oalgocraft] Ignored {} missing {} from unloaded mods ({})",
                    state.total,
                    state.total == 1 ? "advancement" : "advancements",
                    ServerRecipeBookLogGuard.formatCounts(state.byNamespace));
        }
    }

    public static boolean tryRecordAndDowngrade(String message, Object advancementIdArg) {
        return tryRecordAndDowngrade(message, advancementIdArg, PlayerAdvancementsLogGuard::isModUnloaded);
    }

    static boolean tryRecordAndDowngrade(
            String message, Object advancementIdArg, Predicate<String> isUnloadedMod) {
        BatchState state = ACTIVE.get();
        if (state == null || message == null || !message.contains(IGNORED_MARKER)) {
            return false;
        }
        if (!(advancementIdArg instanceof Identifier id)) {
            return false;
        }
        String ns = id.getNamespace();
        if (ns.isEmpty() || "minecraft".equals(ns) || !isUnloadedMod.test(ns)) {
            return false;
        }
        state.total++;
        state.byNamespace.merge(ns, 1, Integer::sum);
        return true;
    }

    private static boolean isModUnloaded(String namespace) {
        ModList list = ModList.get();
        return list != null && !list.isLoaded(namespace);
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
