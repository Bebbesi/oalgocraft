package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;

final class VulkanVmaConfigTest {
    private static final long MIB = 1024L * 1024L;

    @Test
    void resolvesSystemPropertyWithClampingAndKillSwitch() {
        assertEquals(64L * MIB, VulkanVmaConfig.resolveBlockSizeBytes(null));
        assertEquals(64L * MIB, VulkanVmaConfig.resolveBlockSizeBytes("   "));
        assertEquals(32L * MIB, VulkanVmaConfig.resolveBlockSizeBytes("32"));
        assertEquals(128L * MIB, VulkanVmaConfig.resolveBlockSizeBytes(" 128 "));
        assertEquals(16L * MIB, VulkanVmaConfig.resolveBlockSizeBytes("4"));
        assertEquals(256L * MIB, VulkanVmaConfig.resolveBlockSizeBytes("1024"));
        assertEquals(0L, VulkanVmaConfig.resolveBlockSizeBytes("0"));
        assertEquals(0L, VulkanVmaConfig.resolveBlockSizeBytes("-1"));
        assertEquals(0L, VulkanVmaConfig.resolveBlockSizeBytes("off"));
        assertEquals(0L, VulkanVmaConfig.resolveBlockSizeBytes("false"));
        assertEquals(64L * MIB, VulkanVmaConfig.resolveBlockSizeBytes("not_a_number"));
    }

    @Test
    void configureAllocatorCreateInfoToleratesNullAndZero() {
        VulkanVmaConfig.configureAllocatorCreateInfo(null);
        VulkanVmaConfig.configureAllocatorCreateInfo(null, 64L * MIB);
        VulkanVmaConfig.configureAllocatorCreateInfo(null, 0L);
    }

    @Test
    void mixinIsGuardedByPluginAndRegisteredClientOnly() throws Exception {
        String mixinName = "com.oalgocraft.client.mixin.VulkanVmaBlockSizeMixin";
        String target = "com.mojang.renderpearl.backend.vulkan.VulkanBackend";
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(target, mixinName, cls -> target.equals(cls)));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(target, mixinName, cls -> false));

        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("VulkanVmaBlockSizeMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "VulkanVmaBlockSizeMixin must be registered in client mixins");
        }
    }
}
