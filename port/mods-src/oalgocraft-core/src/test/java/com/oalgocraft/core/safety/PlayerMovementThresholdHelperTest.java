package com.oalgocraft.core.safety;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.InputStream;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import org.junit.jupiter.api.Test;

class PlayerMovementThresholdHelperTest {

    @Test
    void nonElytraThresholdDistinguishesBaselineAndFastMovement() {
        assertEquals(
                PlayerMovementThresholdHelper.BASELINE_PLAYER_MOVED_TOO_QUICKLY_SQR,
                PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(false, 100.0F, true)
        );
        assertEquals(
                PlayerMovementThresholdHelper.FAST_MOVEMENT_MOVED_TOO_QUICKLY_SQR,
                PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(true, 100.0F, true)
        );
        // Never lowers an already higher threshold.
        assertEquals(
                4000.0F,
                PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(true, 4000.0F, true)
        );
    }

    @Test
    void elytraThresholdRaisesBoundedCeilingWithoutLoweringHigherValues() {
        assertEquals(
                PlayerMovementThresholdHelper.FAST_MOVEMENT_MOVED_TOO_QUICKLY_SQR,
                PlayerMovementThresholdHelper.elytraMovedTooQuicklyThreshold(300.0F, true)
        );
        assertEquals(
                5000.0F,
                PlayerMovementThresholdHelper.elytraMovedTooQuicklyThreshold(5000.0F, true)
        );
    }

    @Test
    void movedWronglyOnlyRelaxesForAirborneFlightAndPreservesOnFootAntiCheat() {
        assertEquals(
                0.0625D,
                PlayerMovementThresholdHelper.movedWronglyThreshold(false, 0.0625D, true),
                "On-foot moved-wrongly anti-cheat must stay at exact vanilla 0.0625"
        );
        assertEquals(
                PlayerMovementThresholdHelper.FLIGHT_MOVED_WRONGLY_SQR,
                PlayerMovementThresholdHelper.movedWronglyThreshold(true, 0.0625D, true)
        );
        assertEquals(
                2.0D,
                PlayerMovementThresholdHelper.movedWronglyThreshold(true, 2.0D, true)
        );
    }

    @Test
    void killSwitchAndNullPlayerFallbackToVanilla() {
        assertEquals(
                300.0F,
                PlayerMovementThresholdHelper.elytraMovedTooQuicklyThreshold(300.0F, false)
        );
        assertEquals(
                100.0F,
                PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(true, 100.0F, false)
        );
        assertEquals(
                0.0625D,
                PlayerMovementThresholdHelper.movedWronglyThreshold(true, 0.0625D, false)
        );
        assertEquals(300.0F, PlayerMovementThresholdHelper.elytraMovedTooQuicklyThreshold(null, 300.0F));
        assertEquals(100.0F, PlayerMovementThresholdHelper.nonElytraMovedTooQuicklyThreshold(null, 100.0F));
        assertEquals(0.0625D, PlayerMovementThresholdHelper.movedWronglyThreshold(null, 0.0625D));
    }

    @Test
    void targetMethodAndMixinRegistrationExist() throws Exception {
        Method handlePos = ServerGamePacketListenerImpl.class.getDeclaredMethod(
                "handlePlayerPositionChange",
                double.class,
                double.class,
                double.class,
                float.class,
                float.class,
                boolean.class,
                boolean.class
        );
        assertNotNull(handlePos);

        try (InputStream in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in, "oalgocraft.mixins.json must be on test classpath");
            String json = new String(in.readAllBytes(), StandardCharsets.UTF_8);
            assertTrue(
                    json.contains("\"ServerGamePacketListenerPlayerSpeedMixin\""),
                    "ServerGamePacketListenerPlayerSpeedMixin must be registered in oalgocraft.mixins.json"
            );
        }
    }
}
