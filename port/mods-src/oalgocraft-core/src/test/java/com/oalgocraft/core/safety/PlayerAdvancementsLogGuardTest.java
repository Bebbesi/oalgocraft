package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.advancements.AdvancementProgress;
import net.minecraft.resources.Identifier;
import net.minecraft.server.PlayerAdvancements;
import net.minecraft.server.ServerAdvancementManager;
import org.junit.jupiter.api.Test;
import org.slf4j.Logger;

final class PlayerAdvancementsLogGuardTest {
    private static final String VANILLA_MSG =
            "Ignored advancement '{}' in progress file {} - it doesn't exist anymore?";

    @Test
    void downgradesOnlyUnloadedNonMinecraftNamespacesAndSummarizesOnce() {
        List<String> infos = new ArrayList<>();
        Logger logger = capturingLogger(infos);

        PlayerAdvancementsLogGuard.begin();
        try {
            assertTrue(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("removed_mod", "recipes/a"),
                    ns -> "removed_mod".equals(ns)));
            assertTrue(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("removed_mod", "recipes/b"),
                    ns -> "removed_mod".equals(ns)));
            // Loaded mod stays at WARN.
            assertFalse(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("loaded_mod", "recipes/c"),
                    ns -> "removed_mod".equals(ns)));
            // minecraft namespace always stays at WARN even if predicate says unloaded.
            assertFalse(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("minecraft", "story/root"),
                    ns -> true));
            // Unrelated warning passes through.
            assertFalse(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    "Couldn't load player advancements",
                    Identifier.fromNamespaceAndPath("removed_mod", "recipes/x"),
                    ns -> true));
        } finally {
            PlayerAdvancementsLogGuard.end(logger);
        }

        assertFalse(PlayerAdvancementsLogGuard.hasActiveBatch());
        assertEquals(1, infos.size());
        assertTrue(infos.getFirst().contains("2 missing advancements from unloaded mods"));
        assertTrue(infos.getFirst().contains("removed_mod=2"));
    }

    @Test
    void respectsLiveModListAndSkipsOutsideBatch() {
        // Without an active batch, nothing is downgraded or recorded.
        assertFalse(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                VANILLA_MSG,
                Identifier.fromNamespaceAndPath("removed_mod", "recipes/a"),
                ns -> true));

        // Active batch: loaded mod (oalgocraft) stays at WARN; unloaded mod downgrades iff ModList is initialized.
        boolean modListAvailable = net.neoforged.fml.ModList.get() != null;
        List<String> infos = new ArrayList<>();
        PlayerAdvancementsLogGuard.begin();
        try {
            assertFalse(PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("oalgocraft", "recipes/loaded")));
            assertEquals(modListAvailable, PlayerAdvancementsLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    Identifier.fromNamespaceAndPath("removed_mod", "recipes/a")));
        } finally {
            PlayerAdvancementsLogGuard.end(capturingLogger(infos));
        }
        assertEquals(modListAvailable ? 1 : 0, infos.size());
    }

    @Test
    void mixinRegisteredAndTargetsMatchMc26_4() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertTrue(root.getAsJsonArray("mixins").toString().contains("\"PlayerAdvancementsLogMixin\""));
        }
        Class<?> dataClass = Class.forName("net.minecraft.server.PlayerAdvancements$Data");
        assertNotNull(PlayerAdvancements.class.getDeclaredMethod(
                "applyFrom", ServerAdvancementManager.class, dataClass));
        assertNotNull(PlayerAdvancements.class.getDeclaredMethod(
                "lambda$applyFrom$0", ServerAdvancementManager.class, Identifier.class, AdvancementProgress.class));
        assertNotNull(PlayerAdvancements.class.getDeclaredField("LOGGER"));
    }

    private static Logger capturingLogger(List<String> infos) {
        return (Logger) Proxy.newProxyInstance(
                Logger.class.getClassLoader(),
                new Class<?>[] {Logger.class},
                (proxy, method, args) -> {
                    if ("info".equals(method.getName()) && args != null && args.length == 2 && args[1] instanceof Object[] fmt) {
                        String msg = String.valueOf(args[0]);
                        for (Object a : fmt) {
                            msg = msg.replaceFirst("\\{\\}", String.valueOf(a));
                        }
                        infos.add(msg);
                    }
                    return null;
                });
    }
}
