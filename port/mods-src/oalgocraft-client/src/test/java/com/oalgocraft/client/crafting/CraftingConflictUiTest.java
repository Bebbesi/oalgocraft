package com.oalgocraft.client.crafting;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.crafting.CraftingConflictLayout.CyclerPlacement;
import com.oalgocraft.client.ui.UiRect;
import java.io.IOException;
import java.io.InputStream;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.instruction.InvokeInstruction;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class CraftingConflictUiTest {

    @AfterEach
    void cleanupBridge() {
        CraftingConflictBridge.clearTestBackend();
    }

    @Test
    void inventoryScreenPlacesCyclerWithoutOverlappingSlotsOrWidgets() {
        int leftPos = 152;
        int topPos = 77;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        UiRect resultSlot = new UiRect(leftPos + 154, topPos + 28, 16, 16);
        // Recipe book button (104, 61) + Macabre EyeButton (152, 62) + side buttons.
        List<UiRect> widgets = List.of(
                new UiRect(leftPos + 104, topPos + 61, 20, 18),
                new UiRect(leftPos + 152, topPos + 62, 16, 16),
                new UiRect(leftPos + 180, topPos + 8, 16, 16));

        int width = CraftingConflictLayout.computeWidgetWidth(14);
        assertEquals(34, width);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, widgets);

        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        // Exact audited coordinate above 2x2 ResultSlot (154, 28).
        assertEquals(new UiRect(leftPos + 140, topPos + 12, 34, 12), placement.widgetRect());
    }

    @Test
    void craftingScreenPlacesCyclerCenteredClearOfBigResultFrameAndGrid() {
        int leftPos = 152;
        int topPos = 77;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildCraftingTableSlots(leftPos, topPos);
        UiRect resultSlot = new UiRect(leftPos + 124, topPos + 35, 16, 16);
        List<UiRect> widgets = List.of(new UiRect(leftPos + 5, topPos + 34, 20, 18));

        int width = CraftingConflictLayout.computeWidgetWidth(14);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, widgets);

        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        // Exact audited coordinate below 3x3 ResultSlot (124, 35).
        assertEquals(new UiRect(leftPos + 115, topPos + 55, 34, 12), placement.widgetRect());

        // Fallback above (115, 19) when below is blocked.
        List<UiRect> blockedBelow = List.of(
                new UiRect(leftPos + 5, topPos + 34, 20, 18),
                new UiRect(leftPos + 115, topPos + 55, 34, 12));
        CyclerPlacement fallback = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, blockedBelow);
        assertNoOverlaps(fallback.widgetRect(), slots, blockedBelow, 480, 320);
        assertEquals(new UiRect(leftPos + 115, topPos + 19, 34, 12), fallback.widgetRect());
    }

    @Test
    void backpackCraftingUpgradeAdaptsWhenAboveResultIsBlocked() {
        int leftPos = 120;
        int topPos = 50;
        UiRect panel = new UiRect(leftPos, topPos, 176, 200);
        List<UiRect> slots = new ArrayList<>();
        // Simulated Backpack storage + crafting upgrade tab protruding on the right.
        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 9; col++) {
                slots.add(new UiRect(leftPos + 8 + col * 18, topPos + 18 + row * 18, 16, 16));
            }
        }
        int gridX = leftPos + 186;
        int gridY = topPos + 40;
        for (int row = 0; row < 3; row++) {
            for (int col = 0; col < 3; col++) {
                slots.add(new UiRect(gridX + col * 18, gridY + row * 18, 16, 16));
            }
        }
        UiRect resultSlot = new UiRect(gridX + 18, gridY + 72, 16, 16);
        slots.add(resultSlot);
        // Block directly above result slot (simulating crafting grid + upgrade header buttons).
        List<UiRect> widgets = List.of(
                new UiRect(gridX, gridY + 54, 54, 16),
                new UiRect(gridX + 38, gridY + 72, 16, 16));

        int width = CraftingConflictLayout.computeWidgetWidth(18);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, widgets);

        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        assertTrue(placement.widgetRect().y() >= resultSlot.bottom(),
                "Expected cycler to drop cleanly below blocked Backpack result slot, got " + placement);
    }

    @Test
    void clickAndScrollHitTestingProduceExpectedDeltas() {
        UiRect resultSlot = new UiRect(276, 112, 16, 16);
        UiRect panel = new UiRect(152, 77, 176, 166);
        CyclerPlacement p = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, 42, List.of(resultSlot), List.of());

        assertEquals(-1, p.deltaForClick(p.prevButtonRect().centerX(), p.prevButtonRect().centerY(), false));
        assertEquals(1, p.deltaForClick(p.nextButtonRect().centerX(), p.nextButtonRect().centerY(), false));
        assertEquals(1, p.deltaForClick(p.labelRect().centerX(), p.labelRect().centerY(), false));
        assertEquals(-1, p.deltaForClick(p.nextButtonRect().centerX(), p.nextButtonRect().centerY(), true));
        assertEquals(0, p.deltaForClick(p.widgetRect().x() - 1, p.widgetRect().y(), false));

        assertEquals(-1, p.deltaForScroll(p.widgetRect().centerX(), p.widgetRect().centerY(), 1.0));
        assertEquals(1, p.deltaForScroll(p.widgetRect().centerX(), p.widgetRect().centerY(), -1.0));
        assertEquals(0, p.deltaForScroll(p.widgetRect().centerX(), p.widgetRect().centerY(), 0.0));
        assertEquals(0, p.deltaForScroll(0, 0, 1.0));
    }

    @Test
    void bilingualTooltipAndCounterFormatHandleEdgeCases() {
        assertEquals("1/3", CraftingConflictLayout.formatCounter(0, 3));
        assertEquals("3/3", CraftingConflictLayout.formatCounter(99, 3));
        assertEquals("1/3", CraftingConflictLayout.formatCounter(-5, 3));

        List<String> lines = CraftingConflictLayout.formatTooltipLines(1, 3, "Oak Trapdoor", "minecraft");
        assertEquals(List.of("Ricetta 2/3: Oak Trapdoor (minecraft)", "Click o rotellina per cambiare output"), lines);

        List<String> noMod = CraftingConflictLayout.formatTooltipLines(0, 2, "Wooden Slab", "");
        assertEquals("Ricetta 1/2: Wooden Slab", noMod.get(0));
    }

    @Test
    void bridgeDelegatesCleanlyToMockAndIgnoresZeroDelta() {
        AtomicInteger lastContainer = new AtomicInteger(-1);
        AtomicInteger lastDelta = new AtomicInteger(0);
        CraftingConflictBridge.setTestBackend(new CraftingConflictBridge.Backend() {
            @Override
            public boolean hasConflict(int containerId) {
                return containerId == 7;
            }

            @Override
            public int selectedIndex(int containerId) {
                return 1;
            }

            @Override
            public int totalCount(int containerId) {
                return containerId == 7 ? 3 : 0;
            }

            @Override
            public String recipeId(int containerId) {
                return "minecraft:oak_trapdoor";
            }

            @Override
            public String outputLabel(int containerId) {
                return "Oak Trapdoor";
            }

            @Override
            public String modName(int containerId) {
                return "minecraft";
            }

            @Override
            public void requestCycle(int containerId, int delta) {
                lastContainer.set(containerId);
                lastDelta.set(delta);
            }
        });

        assertTrue(CraftingConflictBridge.isAvailable());
        assertTrue(CraftingConflictBridge.hasConflict(7));
        assertFalse(CraftingConflictBridge.hasConflict(8));
        assertEquals(3, CraftingConflictBridge.totalCount(7));
        assertEquals(1, CraftingConflictBridge.selectedIndex(7));
        assertEquals("Oak Trapdoor", CraftingConflictBridge.outputLabel(7));

        CraftingConflictBridge.requestCycle(7, 0);
        assertEquals(-1, lastContainer.get());

        CraftingConflictBridge.requestCycle(7, -1);
        assertEquals(7, lastContainer.get());
        assertEquals(-1, lastDelta.get());
    }

    @Test
    void cyclerRendersInForegroundBeforeCarriedItemsAndTooltipFlush() throws IOException {
        // ScreenEvent.Render.Foreground runs after slots/widgets/labels and before both
        // extractCarriedItem() and extractDeferredElements(), keeping carried items and all
        // tooltips above the cycler while letting setTooltipForNextFrame() flush normally.
        String classRes = "/com/oalgocraft/client/crafting/CraftingConflictUiHandler.class";
        byte[] bytes;
        try (InputStream in = CraftingConflictUiHandler.class.getResourceAsStream(classRes)) {
            assertTrue(in != null, "Missing compiled class resource: " + classRes);
            bytes = in.readAllBytes();
        }
        ClassModel cm = ClassFile.of().parse(bytes);
        boolean hasRenderPost = cm.methods().stream()
                .anyMatch(m -> m.methodType().stringValue()
                        .equals("(Lnet/neoforged/neoforge/client/event/ScreenEvent$Render$Post;)V"));
        assertFalse(hasRenderPost,
                "CraftingConflictUiHandler must not render in ScreenEvent.Render.Post (draws over tooltips and drops deferred tooltip)");

        MethodModel renderFg = cm.methods().stream()
                .filter(m -> m.methodType().stringValue()
                        .equals("(Lnet/neoforged/neoforge/client/event/ScreenEvent$Render$Foreground;)V"))
                .findFirst()
                .orElseThrow();
        List<String> guiCalls = renderFg.code().orElseThrow().elementList().stream()
                .filter(InvokeInstruction.class::isInstance)
                .map(InvokeInstruction.class::cast)
                .filter(inv -> inv.owner().asInternalName().equals("net/minecraft/client/gui/GuiGraphicsExtractor"))
                .map(inv -> inv.name().stringValue())
                .toList();
        assertTrue(guiCalls.contains("setTooltipForNextFrame"),
                "Expected setTooltipForNextFrame() in ScreenEvent.Render.Foreground handler: " + guiCalls);

        // Verify resolvePlacement hashes screen layout before allocating slot/widget box lists.
        MethodModel resolvePlacement = cm.methods().stream()
                .filter(m -> m.methodName().stringValue().equals("resolvePlacement"))
                .findFirst()
                .orElseThrow();
        List<String> resolveCalls = resolvePlacement.code().orElseThrow().elementList().stream()
                .filter(InvokeInstruction.class::isInstance)
                .map(InvokeInstruction.class::cast)
                .map(inv -> inv.name().stringValue())
                .toList();
        int hashIdx = resolveCalls.indexOf("computeLayoutHashZeroAlloc");
        int collectIdx = resolveCalls.indexOf("collectSlotBoxes");
        assertTrue(hashIdx >= 0 && collectIdx > hashIdx,
                "resolvePlacement must compute zero-alloc layout hash before collectSlotBoxes: " + resolveCalls);
    }

    private static void assertNoOverlaps(
            UiRect cycler, List<UiRect> slots, List<UiRect> widgets, int screenW, int screenH) {
        assertTrue(cycler.isWithin(0, 0, screenW, screenH), "Cycler out of screen bounds: " + cycler);
        for (UiRect slot : slots) {
            assertFalse(cycler.intersects(slot), "Cycler " + cycler + " overlaps slot " + slot);
        }
        for (UiRect widget : widgets) {
            assertFalse(cycler.intersects(widget), "Cycler " + cycler + " overlaps widget " + widget);
        }
    }

    static List<UiRect> buildInventorySlots(int leftPos, int topPos) {
        List<UiRect> slots = new ArrayList<>();
        // Result + 2x2 crafting grid.
        slots.add(new UiRect(leftPos + 154, topPos + 28, 16, 16));
        for (int r = 0; r < 2; r++) {
            for (int c = 0; c < 2; c++) {
                slots.add(new UiRect(leftPos + 98 + c * 18, topPos + 18 + r * 18, 16, 16));
            }
        }
        // Armor + offhand.
        for (int i = 0; i < 4; i++) {
            slots.add(new UiRect(leftPos + 8, topPos + 8 + i * 18, 16, 16));
        }
        slots.add(new UiRect(leftPos + 77, topPos + 62, 16, 16));
        addPlayerInventorySlots(slots, leftPos + 8, topPos + 84);
        return slots;
    }

    static List<UiRect> buildCraftingTableSlots(int leftPos, int topPos) {
        List<UiRect> slots = new ArrayList<>();
        slots.add(new UiRect(leftPos + 124, topPos + 35, 16, 16));
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 3; c++) {
                slots.add(new UiRect(leftPos + 30 + c * 18, topPos + 17 + r * 18, 16, 16));
            }
        }
        addPlayerInventorySlots(slots, leftPos + 8, topPos + 84);
        return slots;
    }

    static void addPlayerInventorySlots(List<UiRect> slots, int startX, int startY) {
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 9; c++) {
                slots.add(new UiRect(startX + c * 18, startY + r * 18, 16, 16));
            }
        }
        for (int c = 0; c < 9; c++) {
            slots.add(new UiRect(startX + c * 18, startY + 58, 16, 16));
        }
    }
}
