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
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.stats.ServerRecipeBook;
import org.junit.jupiter.api.Test;
import org.slf4j.Logger;

final class ServerRecipeBookLogGuardTest {
    private static final String VANILLA_MSG = "Tried to load unrecognized recipe: {} removed now.";

    @Test
    void batchesUnrecognizedRecipesHandlesReentrancyAndPassesUnrelatedThrough() {
        List<String> infos = new ArrayList<>();
        Logger logger = capturingLogger(infos);

        assertFalse(ServerRecipeBookLogGuard.tryRecordAndDowngrade(
                VANILLA_MSG, ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("removed_a", "x"))));

        ServerRecipeBookLogGuard.begin();
        try {
            assertTrue(ServerRecipeBookLogGuard.tryRecordAndDowngrade(
                    VANILLA_MSG,
                    ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("removed_a", "one"))));
            ServerRecipeBookLogGuard.begin();
            try {
                assertTrue(ServerRecipeBookLogGuard.tryRecordAndDowngrade(
                        VANILLA_MSG,
                        ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("removed_a", "two"))));
                assertTrue(ServerRecipeBookLogGuard.tryRecordAndDowngrade(
                        VANILLA_MSG,
                        ResourceKey.create(Registries.RECIPE, Identifier.fromNamespaceAndPath("removed_b", "one"))));
                assertFalse(ServerRecipeBookLogGuard.tryRecordAndDowngrade(
                        "Failed to parse recipe book header: {}", "bad"));
                assertFalse(ServerRecipeBookLogGuard.tryRecordAndDowngrade(null, "bad"));
            } finally {
                ServerRecipeBookLogGuard.end(logger);
            }
            assertTrue(ServerRecipeBookLogGuard.hasActiveBatch());
            assertTrue(infos.isEmpty(), "Nested end() must wait for outer batch");
        } finally {
            ServerRecipeBookLogGuard.end(logger);
        }

        assertFalse(ServerRecipeBookLogGuard.hasActiveBatch());
        assertEquals(1, infos.size());
        assertTrue(infos.getFirst().contains("3 unrecognized recipe-book entries"));
        assertTrue(infos.getFirst().contains("removed_a=2, removed_b=1"));
    }

    @Test
    void emptyBatchLogsNoSummaryAndCapsTopNamespaces() {
        List<String> infos = new ArrayList<>();
        Logger logger = capturingLogger(infos);

        ServerRecipeBookLogGuard.begin();
        ServerRecipeBookLogGuard.end(logger);
        assertTrue(infos.isEmpty());

        String formatted = ServerRecipeBookLogGuard.formatCounts(Map.of(
                "n1", 10, "n2", 9, "n3", 8, "n4", 7, "n5", 6,
                "n6", 5, "n7", 4, "n8", 3, "n9", 2, "n10", 1));
        assertTrue(formatted.startsWith("n1=10, n2=9, n3=8, n4=7, n5=6, n6=5, n7=4, n8=3"));
        assertTrue(formatted.endsWith(", +2 more"));
    }

    @Test
    void mixinRegisteredAndTargetMatchesMc26_4() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            assertTrue(root.getAsJsonArray("mixins").toString().contains("\"ServerRecipeBookLogMixin\""));
        }
        assertNotNull(ServerRecipeBook.class.getDeclaredMethod("loadRecipes", List.class, Consumer.class, Predicate.class));
        assertNotNull(ServerRecipeBook.class.getDeclaredField("LOGGER"));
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
