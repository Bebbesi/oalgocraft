package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;

final class VulkanMailboxSwapchainHelperTest {
    @Test
    void resolvesSystemPropertyAndFallback() {
        assertEquals(4, VulkanMailboxSwapchainHelper.resolveTargetImages(null));
        assertEquals(4, VulkanMailboxSwapchainHelper.resolveTargetImages("   "));
        assertEquals(3, VulkanMailboxSwapchainHelper.resolveTargetImages("3"));
        assertEquals(5, VulkanMailboxSwapchainHelper.resolveTargetImages(" 5 "));
        assertEquals(0, VulkanMailboxSwapchainHelper.resolveTargetImages("0"));
        assertEquals(0, VulkanMailboxSwapchainHelper.resolveTargetImages("-1"));
        assertEquals(0, VulkanMailboxSwapchainHelper.resolveTargetImages("false"));
        assertEquals(0, VulkanMailboxSwapchainHelper.resolveTargetImages("off"));
        assertEquals(4, VulkanMailboxSwapchainHelper.resolveTargetImages("not_a_number"));
    }

    @Test
    void boostsMailboxOnlyAndRespectsMaxImageCount() {
        // MAILBOX with unbounded max (0) boosts 3 -> 4
        assertEquals(
                4,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 4, 0));
        // MAILBOX with maxImageCount=8 boosts 3 -> 4
        assertEquals(
                4,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 4, 8));
        // MAILBOX with maxImageCount=3 clamps to 3
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 2, 4, 3));
        // Never downgrades if currentMin already >= desired
        assertEquals(
                5,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 5, 4, 8));
        // Kill-switch (desired=0) leaves currentMin unchanged
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 0, 8));
        // Non-MAILBOX present modes are never modified
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_FIFO_KHR, 3, 4, 8));
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_IMMEDIATE_KHR, 3, 4, 8));
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_FIFO_RELAXED_KHR, 3, 4, 8));
    }

    @Test
    void skipsBoostWhenSurfaceCapabilitiesQueryFails() {
        // VK_SUCCESS (0) boosts 3 -> 4 when maxImageCount=0 (unbounded)
        assertEquals(
                4,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        0, VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 4, 0));
        // Non-zero VkResult (e.g. VK_ERROR_SURFACE_LOST_KHR = -1000000000) must NOT assume unbounded
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        -1000000000, VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 4, 0));
        assertEquals(
                3,
                VulkanMailboxSwapchainHelper.computeTargetImageCount(
                        -1, VulkanMailboxSwapchainHelper.VK_PRESENT_MODE_MAILBOX_KHR, 3, 4, 8));
    }

    @Test
    void prepareSwapchainCreateInfoToleratesNullInputs() {
        VulkanMailboxSwapchainHelper.prepareSwapchainCreateInfo(null, null);
    }

    @Test
    void mixinIsRegisteredClientOnly() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("VulkanGpuSurfaceMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "VulkanGpuSurfaceMixin must be registered in client mixins");
        }
    }
}
