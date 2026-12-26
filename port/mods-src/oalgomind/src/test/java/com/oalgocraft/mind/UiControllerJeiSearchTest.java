package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.motor.UiController;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Unit tests for {@code ui.jei_search} screen-opening, overlay readiness retry, and payload
 * helpers in {@link UiController}.
 */
class UiControllerJeiSearchTest {

    @Test
    void shouldOpenInventoryOnlyWhenRequestedNoScreenAndClientReady() {
        assertTrue(UiController.shouldOpenInventoryForJeiSearch(true, false, true));
        assertFalse(UiController.shouldOpenInventoryForJeiSearch(false, false, true));
        assertFalse(UiController.shouldOpenInventoryForJeiSearch(true, true, true));
        assertFalse(UiController.shouldOpenInventoryForJeiSearch(true, false, false));
        assertFalse(UiController.shouldOpenInventoryForJeiSearch(false, true, false));
    }

    @Test
    void clampJeiWaitTicksRespectsDefaultsAndBounds() {
        assertEquals(6, UiController.clampJeiWaitTicks(null, 6));
        assertEquals(6, UiController.clampJeiWaitTicks(new JsonObject(), 6));
        assertEquals(0, UiController.clampJeiWaitTicks(null, -5));
        assertEquals(200, UiController.clampJeiWaitTicks(null, 500));

        JsonObject custom = new JsonObject();
        custom.addProperty("waitTicks", 12);
        assertEquals(12, UiController.clampJeiWaitTicks(custom, 6));

        JsonObject negative = new JsonObject();
        negative.addProperty("waitTicks", -3);
        assertEquals(0, UiController.clampJeiWaitTicks(negative, 6));

        JsonObject huge = new JsonObject();
        huge.addProperty("waitTicks", 9999);
        assertEquals(200, UiController.clampJeiWaitTicks(huge, 6));
    }

    @Test
    void shouldWaitForJeiOverlayStopsOnMainThreadNoScreenBudgetOrReadiness() {
        // Hard stops: main thread, exhausted retries, or no open screen.
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, true, Boolean.FALSE, false, 6, true));
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, true, Boolean.FALSE, false, 0, false));
        assertFalse(UiController.shouldWaitForJeiOverlay(false, false, false, null, false, 6, false));

        // Runtime present + overlay explicitly hidden/initializing + no search widget -> retry.
        assertTrue(UiController.shouldWaitForJeiOverlay(true, true, true, Boolean.FALSE, false, 4, false));

        // Runtime present + overlay ready (or unknown API) -> proceed immediately.
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, true, Boolean.TRUE, false, 4, false));
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, true, null, false, 4, false));

        // Search widget already present -> proceed immediately even if runtime/overlay not ready.
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, true, Boolean.FALSE, true, 4, false));
        assertFalse(UiController.shouldWaitForJeiOverlay(true, true, false, null, true, 4, false));

        // Screen open, runtime absent, no search widget -> retry while ticks remain.
        assertTrue(UiController.shouldWaitForJeiOverlay(true, true, false, null, false, 2, false));
    }

    @Test
    void callerThreadCapturedBeforeMainThreadDispatchEnablesRetries() throws Exception {
        AtomicReference<Thread> mainThread = new AtomicReference<>();
        MindMainThreadExecutor exec = new MindMainThreadExecutor(
                runnable -> {
                    Thread t = new Thread(runnable, "jei-test-main");
                    mainThread.set(t);
                    t.start();
                },
                () -> Thread.currentThread() == mainThread.get(),
                2000L);

        boolean callerOnMain = exec.isOnMainThread();
        AtomicBoolean insideOnMain = new AtomicBoolean(false);
        boolean shouldWaitCapturedOutside = exec.call(() -> {
            insideOnMain.set(exec.isOnMainThread());
            return UiController.shouldWaitForJeiOverlay(true, true, false, null, false, 6, callerOnMain);
        });
        boolean shouldWaitCapturedInside = exec.call(() ->
                UiController.shouldWaitForJeiOverlay(true, true, false, null, false, 6, exec.isOnMainThread()));

        assertFalse(callerOnMain);
        assertTrue(insideOnMain.get());
        assertTrue(shouldWaitCapturedOutside);
        assertFalse(shouldWaitCapturedInside);
    }

    @Test
    void buildJeiSearchResultAndErrorExposeAccurateScreenAndOverlayState() {
        JsonObject ok = UiController.buildJeiSearchResult(
                "jei_runtime",
                "diamond",
                "iron",
                true,
                true,
                "net.minecraft.client.gui.screens.inventory.InventoryScreen",
                Boolean.TRUE,
                null,
                2);
        assertTrue(ok.get("ok").getAsBoolean());
        assertEquals("jei_runtime", ok.get("method").getAsString());
        assertEquals("diamond", ok.get("query").getAsString());
        assertEquals("iron", ok.get("previousFilter").getAsString());
        assertTrue(ok.get("opened").getAsBoolean());
        assertTrue(ok.get("openedInventory").getAsBoolean());
        assertEquals("net.minecraft.client.gui.screens.inventory.InventoryScreen",
                ok.get("screenClass").getAsString());
        assertTrue(ok.get("overlayDisplayed").getAsBoolean());
        assertEquals(2, ok.get("waitedTicks").getAsInt());
        assertFalse(ok.has("reflectionWarning"));

        JsonObject okNoScreen = UiController.buildJeiSearchResult(
                "jei_runtime",
                "copper",
                "",
                false,
                false,
                "",
                null,
                "JEI getFilterText failed: IllegalStateException: boom",
                -1);
        assertTrue(okNoScreen.get("ok").getAsBoolean());
        assertFalse(okNoScreen.get("opened").getAsBoolean());
        assertFalse(okNoScreen.get("openedInventory").getAsBoolean());
        assertEquals("", okNoScreen.get("screenClass").getAsString());
        assertEquals(0, okNoScreen.get("waitedTicks").getAsInt());
        assertFalse(okNoScreen.has("overlayDisplayed"));
        assertTrue(okNoScreen.get("reflectionWarning").getAsString().contains("boom"));

        JsonObject err = UiController.buildJeiSearchError(
                "JEI reflection failed: IllegalStateException: not started",
                "diamond",
                true,
                true,
                "net.minecraft.client.gui.screens.inventory.InventoryScreen",
                Boolean.FALSE,
                6);
        assertFalse(err.get("ok").getAsBoolean());
        assertEquals("JEI_UNAVAILABLE", err.get("code").getAsString());
        assertTrue(err.get("error").getAsString().contains("not started"));
        assertEquals("diamond", err.get("query").getAsString());
        assertTrue(err.get("opened").getAsBoolean());
        assertTrue(err.get("openedInventory").getAsBoolean());
        assertFalse(err.get("overlayDisplayed").getAsBoolean());
        assertEquals(6, err.get("waitedTicks").getAsInt());
    }
}
