package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import com.oalgocraft.client.mixin.VulkanCommandEncoderMixin;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

final class VulkanSubmitTimeoutHelperTest {
    private static final long SEC = 1_000_000_000L;

    @Test
    void defaultTimeoutIs30SecondsSplit20And10() {
        assertEquals(30, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec(null));
        assertEquals(30, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec(""));
        assertEquals(30, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("   "));
        assertEquals(20 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(30));
        assertEquals(10 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(30));
        assertEquals(20 * SEC, VulkanSubmitTimeoutHelper.primaryTimeoutNanos(VulkanSubmitTimeoutHelper.VANILLA_PRIMARY_NANOS));
        assertEquals(10 * SEC, VulkanSubmitTimeoutHelper.retryTimeoutNanos(VulkanSubmitTimeoutHelper.VANILLA_RETRY_NANOS));
    }

    @Test
    void customTimeoutSplitsTwoThirdsPrimaryAndRemainderRetry() {
        assertEquals(45, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("45"));
        assertEquals(45, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec(" 45 "));
        assertEquals(30 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(45));
        assertEquals(15 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(45));

        // Non-multiple of 3 preserves exact total sum
        assertEquals(7, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("7"));
        assertEquals(4 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(7));
        assertEquals(3 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(7));
    }

    @Test
    void disableValuesRestoreVanilla6SecondsSplit5And1() {
        for (String raw : new String[] {"false", "FALSE", "off", "Off", "0", " 0 "}) {
            int total = VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec(raw);
            assertEquals(6, total, "Expected vanilla 6s for raw='" + raw + "'");
            assertEquals(5 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(total));
            assertEquals(1 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(total));
        }
    }

    @Test
    void invalidStringsFallbackToDefault30Seconds() {
        for (String raw : new String[] {"not_a_number", "30s", "NaN", "12.5", "true"}) {
            assertEquals(
                    30,
                    VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec(raw),
                    "Expected default 30s fallback for raw='" + raw + "'");
        }
    }

    @Test
    void clampsBelowMinimumAndAboveMaximum() {
        assertEquals(6, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("1"));
        assertEquals(6, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("5"));
        assertEquals(6, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("-10"));
        assertEquals(5 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(1));
        assertEquals(1 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(1));

        assertEquals(6, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("6"));
        assertEquals(5 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(6));
        assertEquals(1 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(6));

        assertEquals(120, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("120"));
        assertEquals(120, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("121"));
        assertEquals(120, VulkanSubmitTimeoutHelper.resolveTotalTimeoutSec("999"));
        assertEquals(80 * SEC, VulkanSubmitTimeoutHelper.computePrimaryNanos(999));
        assertEquals(40 * SEC, VulkanSubmitTimeoutHelper.computeRetryNanos(999));
    }

    @Test
    void mixinIsRegisteredClientOnlyAndGuardedByPlugin() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("VulkanCommandEncoderMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "VulkanCommandEncoderMixin must be registered in client mixins");
        }

        OalgoClientMixinPlugin plugin = new OalgoClientMixinPlugin();
        String mixinName = VulkanCommandEncoderMixin.class.getName();
        assertFalse(
                plugin.shouldApplyMixin("com.oalgocraft.nonexistent.MissingVulkanCommandEncoder", mixinName),
                "Mixin plugin must skip VulkanCommandEncoderMixin when target class is absent");
        assertTrue(
                plugin.shouldApplyMixin(Object.class.getName(), mixinName),
                "Mixin plugin must allow VulkanCommandEncoderMixin when target class exists");
    }

    @Test
    void mixinTargetsSubmitConstantsWithoutInstanceFields() {
        assertEquals(
                0,
                VulkanCommandEncoderMixin.class.getDeclaredFields().length,
                "VulkanCommandEncoderMixin must declare zero fields");

        boolean foundPrimary = false;
        boolean foundRetry = false;
        for (Method m : VulkanCommandEncoderMixin.class.getDeclaredMethods()) {
            ModifyConstant mc = m.getAnnotation(ModifyConstant.class);
            if (mc == null) {
                continue;
            }
            assertFalse(mc.remap(), "@ModifyConstant must set remap = false");
            assertEquals(1, mc.method().length);
            assertEquals("submit()V", mc.method()[0]);
            for (Constant c : mc.constant()) {
                if (c.longValue() == VulkanSubmitTimeoutHelper.VANILLA_PRIMARY_NANOS) {
                    foundPrimary = true;
                } else if (c.longValue() == VulkanSubmitTimeoutHelper.VANILLA_RETRY_NANOS) {
                    foundRetry = true;
                }
            }
        }
        assertTrue(foundPrimary, "Missing @ModifyConstant for 5_000_000_000L");
        assertTrue(foundRetry, "Missing @ModifyConstant for 1_000_000_000L");
    }
}
