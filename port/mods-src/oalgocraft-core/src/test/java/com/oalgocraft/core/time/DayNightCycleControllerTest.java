package com.oalgocraft.core.time;

import java.lang.reflect.Method;
import net.minecraft.server.MinecraftServer;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class DayNightCycleControllerTest {
    @Test
    void enabledConfigTracksDayAndNightRates() {
        DayNightCycleConfig cfg = DayNightCycleConfig.defaults();

        assertEquals(cfg.dayRate(), DayNightCycleController.resolveDesiredRate(cfg, 0L, 1.0F, false, true, false, true), 1.0E-6F);
        assertEquals(cfg.nightRate(), DayNightCycleController.resolveDesiredRate(cfg, 12_000L, cfg.dayRate(), false, true, true, false), 1.0E-6F);
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(cfg, 6_000L, cfg.dayRate(), false, true, true, false)));
    }

    @Test
    void disablingAfterEnabledResetsClockToVanillaRateWithoutClobberingManualRates() {
        DayNightCycleConfig disabled = new DayNightCycleConfig(false, 0.5F, 3.0F, 12_000, 24_000);

        // Runtime /reload transition (wasManaged == true): resets custom rate back to 1.0F.
        assertEquals(1.0F, DayNightCycleController.resolveDesiredRate(disabled, 0L, 0.5F, false, true, true, false), 1.0E-6F);
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(disabled, 0L, 1.0F, false, true, true, false)));

        // Restart with enabled=false and persisted managed rate from world_clocks.dat: resets to 1.0F.
        assertEquals(1.0F, DayNightCycleController.resolveDesiredRate(disabled, 0L, DayNightCycleConfig.DEFAULT_DAY_RATE, false, true, false, true), 1.0E-6F);
        assertEquals(1.0F, DayNightCycleController.resolveDesiredRate(disabled, 0L, DayNightCycleConfig.DEFAULT_NIGHT_RATE, false, true, false, true), 1.0E-6F);
        assertEquals(1.0F, DayNightCycleController.resolveDesiredRate(disabled, 0L, 0.5F, false, true, false, true), 1.0E-6F);

        // Manual /time rate while disabled is left untouched on startup and on subsequent ticks.
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(disabled, 0L, 4.0F, false, true, false, true)));
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(disabled, 0L, 4.0F, false, true, false, false)));
    }

    @Test
    void pausedOrStoppedTimeMakesNoChange() {
        DayNightCycleConfig enabled = DayNightCycleConfig.defaults();
        DayNightCycleConfig disabled = new DayNightCycleConfig(false, DayNightCycleConfig.DEFAULT_DAY_RATE, DayNightCycleConfig.DEFAULT_NIGHT_RATE, 12_000, 24_000);

        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(enabled, 12_000L, 1.0F, true, true, false, true)));
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(enabled, 12_000L, 1.0F, false, false, false, true)));
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(disabled, 0L, DayNightCycleConfig.DEFAULT_DAY_RATE, true, true, true, true)));
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(disabled, 0L, DayNightCycleConfig.DEFAULT_DAY_RATE, false, false, true, true)));
    }

    @Test
    void shouldSkipSyncOnlyWhenDisabledAndSettled() {
        DayNightCycleConfig enabled = DayNightCycleConfig.defaults();
        DayNightCycleConfig disabled = new DayNightCycleConfig(false, 0.5F, 3.0F, 12_000, 24_000);

        assertTrue(DayNightCycleController.shouldSkipSync(null, false, false));
        assertTrue(DayNightCycleController.shouldSkipSync(disabled, false, false));
        assertFalse(DayNightCycleController.shouldSkipSync(disabled, true, false));
        assertFalse(DayNightCycleController.shouldSkipSync(disabled, false, true));
        assertFalse(DayNightCycleController.shouldSkipSync(enabled, false, false));
        assertFalse(DayNightCycleController.shouldSkipSync(enabled, true, false));
    }

    @Test
    void syncRateGuardsNullServerAndNullConfig() throws Exception {
        assertTrue(Float.isNaN(DayNightCycleController.resolveDesiredRate(null, 0L, 1.0F, false, true, false, true)));
        Method syncRate = DayNightCycleController.class.getDeclaredMethod("syncRate", MinecraftServer.class);
        syncRate.setAccessible(true);
        assertDoesNotThrow(() -> syncRate.invoke(null, new Object[]{null}));
    }
}
