package com.oalgocraft.core.safety;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.world.entity.player.Player;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.fml.common.EventBusSubscriber;
import org.junit.jupiter.api.Test;

import java.util.Arrays;

import static org.junit.jupiter.api.Assertions.*;

public final class CarryOnSlownessGuardTest {

    @Test
    void clearsStuckCarryOnSlownessWhenNotCarrying() {
        assertTrue(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                99_997_949,
                false,
                false,
                false,
                Boolean.FALSE
        ));
        assertTrue(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                CarryOnSlownessGuard.MIN_CARRYON_DURATION_TICKS,
                false,
                false,
                false,
                Boolean.FALSE
        ));
        assertTrue(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                100_000_000,
                false,
                false,
                false,
                Boolean.FALSE
        ));
    }

    @Test
    void keepsSlownessWhenActivelyCarrying() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                99_997_949,
                false,
                false,
                false,
                Boolean.TRUE
        ));
    }

    @Test
    void keepsSlownessWhenCarryOnAbsentOrLookupUnavailable() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                99_997_949,
                false,
                false,
                false,
                null
        ));
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                false,
                false,
                99_997_949,
                false,
                false,
                false,
                Boolean.FALSE
        ));
    }

    @Test
    void keepsNormalDurationPotions() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                1_800,
                false,
                false,
                false,
                Boolean.FALSE
        ));
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                false,
                CarryOnSlownessGuard.MIN_CARRYON_DURATION_TICKS - 1,
                false,
                false,
                false,
                Boolean.FALSE
        ));
    }

    @Test
    void keepsInfiniteDurationEffects() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                true,
                -1,
                false,
                false,
                false,
                Boolean.FALSE
        ));
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true,
                true,
                true,
                100_000_000,
                false,
                false,
                false,
                Boolean.FALSE
        ));
    }

    @Test
    void keepsVisibleShowIconOrAmbientEffects() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true, true, false, 99_997_949, false, true, false, Boolean.FALSE
        ));
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true, true, false, 99_997_949, false, false, true, Boolean.FALSE
        ));
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                true, true, false, 99_997_949, true, false, false, Boolean.FALSE
        ));
    }

    @Test
    void respectsDisabledFlagAndPropertyParsing() {
        assertFalse(CarryOnSlownessGuard.shouldClearStuckSlowness(
                false, true, false, 99_997_949, false, false, false, Boolean.FALSE
        ));

        assertTrue(CarryOnSlownessGuard.parseEnabledProperty(null));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty(""));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty("   "));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty("true"));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty("TRUE"));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty(" true "));
        assertTrue(CarryOnSlownessGuard.parseEnabledProperty("invalid"));

        assertFalse(CarryOnSlownessGuard.parseEnabledProperty("false"));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty("FALSE"));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty(" false "));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty("off"));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty("OFF"));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty(" off "));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty("0"));
        assertFalse(CarryOnSlownessGuard.parseEnabledProperty(" 0 "));

        String previous = System.getProperty(CarryOnSlownessGuard.PROP_ENABLED);
        try {
            System.clearProperty(CarryOnSlownessGuard.PROP_ENABLED);
            assertTrue(CarryOnSlownessGuard.isEnabled());

            System.setProperty(CarryOnSlownessGuard.PROP_ENABLED, "false");
            assertFalse(CarryOnSlownessGuard.isEnabled());

            System.setProperty(CarryOnSlownessGuard.PROP_ENABLED, "off");
            assertFalse(CarryOnSlownessGuard.isEnabled());

            System.setProperty(CarryOnSlownessGuard.PROP_ENABLED, "0");
            assertFalse(CarryOnSlownessGuard.isEnabled());

            System.setProperty(CarryOnSlownessGuard.PROP_ENABLED, "invalid");
            assertTrue(CarryOnSlownessGuard.isEnabled());
        } finally {
            if (previous == null) {
                System.clearProperty(CarryOnSlownessGuard.PROP_ENABLED);
            } else {
                System.setProperty(CarryOnSlownessGuard.PROP_ENABLED, previous);
            }
        }
    }

    @Test
    void bridgeResolvesCleanlyWhenCarryOnMissingOrPresent() {
        ClassLoader loader = CarryOnSlownessGuardTest.class.getClassLoader();
        assertNull(CarryOnSlownessGuard.CarryOnBridge.resolve(
                "com.example.missing.CarryOnDataManager",
                "com.example.missing.CarryOnData",
                loader
        ));
        assertNull(CarryOnSlownessGuard.CarryOnBridge.resolve(
                FakeCarryOnDataManager.class.getName(),
                Object.class.getName(),
                loader
        ));
        assertNull(CarryOnSlownessGuard.CarryOnBridge.resolve(
                CarryOnSlownessGuard.CarryOnBridge.DATA_MANAGER_CLASS,
                CarryOnSlownessGuard.CarryOnBridge.CARRY_DATA_CLASS,
                loader
        ));
        assertNull(CarryOnSlownessGuard.CarryOnBridge.isCarrying(null));

        CarryOnSlownessGuard.CarryOnBridge bridge = CarryOnSlownessGuard.CarryOnBridge.resolve(
                FakeCarryOnDataManager.class.getName(),
                FakeCarryOnData.class.getName(),
                loader
        );
        assertNotNull(bridge, "MethodHandle bridge must resolve against public Carry On API shape");

        try {
            FakeCarryOnDataManager.nextData = new FakeCarryOnData(false);
            FakeCarryOnDataManager.throwOnLookup = false;
            assertEquals(Boolean.FALSE, bridge.query(null));

            FakeCarryOnDataManager.nextData = new FakeCarryOnData(true);
            assertEquals(Boolean.TRUE, bridge.query(null));

            FakeCarryOnDataManager.nextData = null;
            assertNull(bridge.query(null));

            FakeCarryOnDataManager.throwOnLookup = true;
            assertNull(bridge.query(null));
        } finally {
            FakeCarryOnDataManager.nextData = null;
            FakeCarryOnDataManager.throwOnLookup = false;
        }
    }

    @Test
    void subscriberTargetsBothDedicatedServerAndSingleplayer() {
        EventBusSubscriber annotation = CarryOnSlownessGuard.class.getAnnotation(EventBusSubscriber.class);
        assertNotNull(annotation);
        assertEquals(OalgoCraft.MOD_ID, annotation.modid());
        var dists = Arrays.asList(annotation.value());
        assertTrue(dists.contains(Dist.CLIENT), "Integrated singleplayer server runs under Dist.CLIENT");
        assertTrue(dists.contains(Dist.DEDICATED_SERVER), "Dedicated server runs under Dist.DEDICATED_SERVER");
    }

    public static final class FakeCarryOnData {
        private final boolean carrying;

        public FakeCarryOnData(boolean carrying) {
            this.carrying = carrying;
        }

        public boolean isCarrying() {
            return carrying;
        }
    }

    public static final class FakeCarryOnDataManager {
        static FakeCarryOnData nextData;
        static boolean throwOnLookup;

        private FakeCarryOnDataManager() {}

        public static FakeCarryOnData getCarryData(Player player) {
            if (throwOnLookup) {
                throw new IllegalStateException("simulated Carry On failure");
            }
            return nextData;
        }
    }
}
