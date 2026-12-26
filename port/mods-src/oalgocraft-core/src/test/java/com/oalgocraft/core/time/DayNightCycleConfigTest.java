package com.oalgocraft.core.time;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class DayNightCycleConfigTest {

    @Test
    void defaultsProduce15MinDayAnd5MinNight() {
        DayNightCycleConfig cfg = DayNightCycleConfig.defaults();
        assertTrue(cfg.enabled());
        assertEquals(12_000, cfg.nightStartTick());
        assertEquals(24_000, cfg.nightEndTick());

        double realDayTicks = 12_000.0 / cfg.dayRate();
        double realNightTicks = 12_000.0 / cfg.nightRate();
        assertEquals(18_000.0, realDayTicks, 1.0); // 15 minutes
        assertEquals(6_000.0, realNightTicks, 0.01); // 5 minutes
        assertEquals(24_000.0, realDayTicks + realNightTicks, 1.0); // 20 minutes total
    }

    @Test
    void boundaryTicksAndNegativeTicksSwitchCleanly() {
        DayNightCycleConfig cfg = DayNightCycleConfig.defaults();

        assertFalse(cfg.isNight(0L));
        assertFalse(cfg.isNight(6_000L));
        assertFalse(cfg.isNight(11_999L));
        assertTrue(cfg.isNight(12_000L));
        assertTrue(cfg.isNight(18_000L));
        assertTrue(cfg.isNight(23_999L));
        assertFalse(cfg.isNight(24_000L));
        assertFalse(cfg.isNight(35_999L));
        assertTrue(cfg.isNight(36_000L));

        // Negative totalTicks via Math.floorMod
        assertTrue(cfg.isNight(-1L));       // floorMod(-1, 24000) == 23999 -> night
        assertTrue(cfg.isNight(-12_000L));  // floorMod(-12000, 24000) == 12000 -> night
        assertFalse(cfg.isNight(-12_001L)); // floorMod(-12001, 24000) == 11999 -> day

        assertEquals(cfg.dayRate(), cfg.rateForTime(0L), 1.0E-6F);
        assertEquals(cfg.nightRate(), cfg.rateForTime(12_000L), 1.0E-6F);
    }

    @Test
    void wrappingAndEqualIntervalsBehaveCorrectly() {
        DayNightCycleConfig wrapping = new DayNightCycleConfig(true, 1.0F, 3.0F, 23_000, 1_000);
        assertTrue(wrapping.isNight(23_000L));
        assertTrue(wrapping.isNight(23_999L));
        assertTrue(wrapping.isNight(0L));
        assertTrue(wrapping.isNight(999L));
        assertFalse(wrapping.isNight(1_000L));
        assertFalse(wrapping.isNight(22_999L));

        DayNightCycleConfig emptyWindow = new DayNightCycleConfig(true, 1.0F, 3.0F, 12_000, 12_000);
        assertFalse(emptyWindow.isNight(0L));
        assertFalse(emptyWindow.isNight(12_000L));
        assertFalse(emptyWindow.isNight(18_000L));
    }

    @Test
    void jsonParsingAndSanitizationHandleInvalidAndExtremeValues() {
        DayNightCycleConfig clamped = DayNightCycleConfig.parse(
                "{\"enabled\":false,\"dayRate\":0.001,\"nightRate\":9999.0,\"nightStartTick\":-50,\"nightEndTick\":99999}"
        );
        assertFalse(clamped.enabled());
        assertEquals(DayNightCycleConfig.MIN_RATE, clamped.dayRate(), 1.0E-6F);
        assertEquals(DayNightCycleConfig.MAX_RATE, clamped.nightRate(), 1.0E-6F);
        assertEquals(0, clamped.nightStartTick());
        assertEquals(24_000, clamped.nightEndTick());

        DayNightCycleConfig invalid = new DayNightCycleConfig(true, Float.NaN, -5.0F, 12_000, 24_000);
        assertEquals(DayNightCycleConfig.DEFAULT_DAY_RATE, invalid.dayRate(), 1.0E-6F);
        assertEquals(DayNightCycleConfig.DEFAULT_NIGHT_RATE, invalid.nightRate(), 1.0E-6F);
    }

    @Test
    void loadServerWritesDefaultFileAndReloadsCustomEdits(@TempDir Path tempDir) throws Exception {
        Path cfgPath = tempDir.resolve("oalgocraft").resolve("day_night_cycle.json");
        String prevProp = System.getProperty("oalgocraft.dayNightCycleFile");
        DayNightCycleConfig prevActive = DayNightCycleConfig.current();
        try {
            System.setProperty("oalgocraft.dayNightCycleFile", cfgPath.toString());

            DayNightCycleConfig first = DayNightCycleConfig.loadServer();
            assertTrue(Files.isRegularFile(cfgPath));
            assertEquals(DayNightCycleConfig.DEFAULT_DAY_RATE, first.dayRate(), 1.0E-6F);
            assertEquals(DayNightCycleConfig.DEFAULT_NIGHT_RATE, first.nightRate(), 1.0E-6F);

            Files.writeString(
                    cfgPath,
                    "{\"enabled\":true,\"dayRate\":1.0,\"nightRate\":2.5,\"nightStartTick\":13000,\"nightEndTick\":23000}\n",
                    StandardCharsets.UTF_8
            );
            DayNightCycleConfig reloaded = DayNightCycleConfig.loadServer();
            assertTrue(reloaded.enabled());
            assertEquals(1.0F, reloaded.dayRate(), 1.0E-6F);
            assertEquals(2.5F, reloaded.nightRate(), 1.0E-6F);
            assertEquals(13_000, reloaded.nightStartTick());
            assertEquals(23_000, reloaded.nightEndTick());
        } finally {
            DayNightCycleConfig.setActive(prevActive);
            if (prevProp == null) {
                System.clearProperty("oalgocraft.dayNightCycleFile");
            } else {
                System.setProperty("oalgocraft.dayNightCycleFile", prevProp);
            }
        }
    }
}
