package com.oalgocraft.client.crafting;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.crafting.CraftingConflictLayout.CyclerPlacement;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import com.oalgocraft.client.ui.UiRect;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.MethodModel;
import java.lang.classfile.instruction.InvokeInstruction;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class CraftingConflictUiTest {

    @AfterEach
    void cleanupBridge() {
        CraftingConflictBridge.clearTestBackend();
        CraftingConflictBridge.resetResolutionForTest();
    }

    @Test
    void inventoryScreenPlacesCyclerWithoutOverlappingSlotsOrWidgets() {
        int leftPos = 152;
        int topPos = 77;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        UiRect resultSlot = new UiRect(leftPos + 154, topPos + 28, 16, 16);
        // Recipe book button (104, 61) + Macabre EyeButton (152, 62) + side buttons + IPN row (y=71).
        List<UiRect> widgets = List.of(
                new UiRect(leftPos + 104, topPos + 61, 20, 18),
                new UiRect(leftPos + 152, topPos + 62, 16, 16),
                new UiRect(leftPos + 135, topPos + 71, 10, 10),
                new UiRect(leftPos + 147, topPos + 71, 10, 10),
                new UiRect(leftPos + 159, topPos + 71, 10, 10),
                new UiRect(leftPos + 180, topPos + 8, 16, 16));

        int width = CraftingConflictLayout.computeWidgetWidth(14);
        assertEquals(34, width);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, widgets);

        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        // Placed cleanly below 2x2 ResultSlot (154, 28) so localized "Fabbricazione" header at (97, 8) is never covered.
        assertEquals(new UiRect(leftPos + 140, topPos + 48, 34, 12), placement.widgetRect());

        // Fallback above (140, 12) when below, below_craft_mid, and above_panel_right_edge are blocked.
        List<UiRect> blockedBelow = new ArrayList<>(widgets);
        blockedBelow.add(new UiRect(leftPos + 140, topPos + 48, 34, 12));
        blockedBelow.add(new UiRect(leftPos + 140, topPos - 14, 34, 12));
        CyclerPlacement fallback = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, blockedBelow);
        assertNoOverlaps(fallback.widgetRect(), slots, blockedBelow, 480, 320);
        assertEquals(new UiRect(leftPos + 140, topPos + 12, 34, 12), fallback.widgetRect());

        // Real MC font widths for "1/2" (18px -> 38px), "1/10" (24px -> 44px), and "10/12" (30px -> 50px).
        for (int counterWidth : List.of(18, 24, 30)) {
            int w = CraftingConflictLayout.computeWidgetWidth(counterWidth);
            CyclerPlacement wide = CraftingConflictLayout.placeCycler(
                    resultSlot, panel, 480, 320, w, slots, widgets);
            assertNoOverlaps(wide.widgetRect(), slots, widgets, 480, 320);
        }
    }

    @Test
    void inventoryScreenAvoidsIpnContinuousCraftingCheckboxAndItalianTitle() {
        int leftPos = 392;
        int topPos = 187;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        UiRect resultSlot = new UiRect(leftPos + 154, topPos + 28, 16, 16);

        // Live OalgoCraft pack on InventoryScreen (FastBench hides RecipeBookToggleButton):
        // IPN overlay obstacles ([check], [up], [Z][||][=]) + Italian "Fabbricazione" header (70px wide) + Macabre Eye.
        List<UiRect> ipnAndTitle = new ArrayList<>(
                CraftingConflictUiHandler.buildInventoryOverlayObstacles(leftPos, topPos, 70, 12, true));
        ipnAndTitle.add(new UiRect(leftPos + 77, topPos + 44, 16, 16));

        int w38 = CraftingConflictLayout.computeWidgetWidth(18);
        assertEquals(38, w38);
        CyclerPlacement placed = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 960, 540, w38, slots, ipnAndTitle);
        assertNoOverlaps(placed.widgetRect(), slots, ipnAndTitle, 960, 540);
        assertEquals(new UiRect(leftPos + 112, topPos + 56, 38, 12), placed.widgetRect());
        assertEquals("below_craft_mid", placed.placementTag());

        // Even wide 2-digit counters ("1/10" = 44px, "10/12" = 50px) clear IPN and "Fabbricazione".
        for (int counterWidth : List.of(24, 30)) {
            int w = CraftingConflictLayout.computeWidgetWidth(counterWidth);
            CyclerPlacement wide = CraftingConflictLayout.placeCycler(
                    resultSlot, panel, 960, 540, w, slots, ipnAndTitle);
            assertNoOverlaps(wide.widgetRect(), slots, ipnAndTitle, 960, 540);
        }

        // If RecipeBookToggleButton is ALSO visible alongside IPN, cycler moves cleanly above top-right panel edge.
        List<UiRect> withRecipeBook = new ArrayList<>(ipnAndTitle);
        withRecipeBook.add(new UiRect(leftPos + 104, topPos + 61, 20, 18));
        CyclerPlacement withBook = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 960, 540, w38, slots, withRecipeBook);
        assertNoOverlaps(withBook.widgetRect(), slots, withRecipeBook, 960, 540);
        assertEquals(new UiRect(leftPos + 136, topPos - 14, 38, 12), withBook.widgetRect());
        assertEquals("above_panel_right_edge", withBook.placementTag());
    }

    @Test
    void curiosScreenPlacesCyclerCleanlyOn2x2GridWithLeftCuriosPanel() {
        int leftPos = 152;
        int topPos = 77;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        // Curios left-side column slots.
        slots.add(new UiRect(leftPos - 18, topPos + 12, 16, 16));
        slots.add(new UiRect(leftPos - 18, topPos + 30, 16, 16));
        UiRect resultSlot = new UiRect(leftPos + 154, topPos + 28, 16, 16);
        List<UiRect> widgets = List.of(
                new UiRect(leftPos + 104, topPos + 61, 20, 18),
                new UiRect(leftPos + 77, topPos + 44, 16, 16),
                new UiRect(leftPos + 24, topPos + 6, 10, 10),
                new UiRect(leftPos + 27, topPos + 68, 12, 8),
                new UiRect(leftPos + 135, topPos + 71, 10, 10));

        int w = CraftingConflictLayout.computeWidgetWidth(18);
        assertEquals(38, w);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, w, slots, widgets);
        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        assertEquals(new UiRect(leftPos + 136, topPos + 48, 38, 12), placement.widgetRect());
    }

    @Test
    void craftingScreenPlacesCyclerCenteredClearOfBigResultFrameAndGrid() {
        int leftPos = 152;
        int topPos = 77;
        UiRect panel = new UiRect(leftPos, topPos, 176, 166);
        List<UiRect> slots = buildCraftingTableSlots(leftPos, topPos);
        UiRect resultSlot = new UiRect(leftPos + 124, topPos + 35, 16, 16);
        // Recipe book toggle + CraftingTweaks left-of-grid buttons.
        List<UiRect> widgets = List.of(
                new UiRect(leftPos + 5, topPos + 34, 20, 18),
                new UiRect(leftPos + 12, topPos + 17, 16, 16),
                new UiRect(leftPos + 12, topPos + 35, 16, 16),
                new UiRect(leftPos + 12, topPos + 53, 16, 16));

        int width = CraftingConflictLayout.computeWidgetWidth(14);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, widgets);

        assertNoOverlaps(placement.widgetRect(), slots, widgets, 480, 320);
        // Exact audited coordinate below 3x3 ResultSlot (124, 35).
        assertEquals(new UiRect(leftPos + 115, topPos + 55, 34, 12), placement.widgetRect());

        // Fallback above (115, 19) when below is blocked.
        List<UiRect> blockedBelow = new ArrayList<>(widgets);
        blockedBelow.add(new UiRect(leftPos + 115, topPos + 55, 34, 12));
        CyclerPlacement fallback = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, width, slots, blockedBelow);
        assertNoOverlaps(fallback.widgetRect(), slots, blockedBelow, 480, 320);
        assertEquals(new UiRect(leftPos + 115, topPos + 19, 34, 12), fallback.widgetRect());

        // Wide counters ("1/2" = 38px, "10/12" = 50px) also stay clear inside 3x3 panel.
        for (int counterWidth : List.of(18, 24, 30)) {
            int w = CraftingConflictLayout.computeWidgetWidth(counterWidth);
            CyclerPlacement wide = CraftingConflictLayout.placeCycler(
                    resultSlot, panel, 480, 320, w, slots, widgets);
            assertNoOverlaps(wide.widgetRect(), slots, widgets, 480, 320);
        }
    }

    @Test
    void tinkersCraftingStationWithSideChestPlacesCyclerCleanly() {
        // MultiModuleScreen renders with cornerX shifted left to accommodate the adjacent side chest.
        int cornerX = 64;
        int cornerY = 77;
        int stationOffsetX = 114;
        UiRect panel = new UiRect(cornerX, cornerY, 176 + stationOffsetX, 166);
        List<UiRect> slots = buildCraftingTableSlots(cornerX + stationOffsetX, cornerY);
        // Side chest module slots on the left.
        for (int r = 0; r < 6; r++) {
            for (int c = 0; c < 6; c++) {
                slots.add(new UiRect(cornerX + 4 + c * 18, cornerY + 18 + r * 18, 16, 16));
            }
        }
        UiRect resultSlot = new UiRect(cornerX + stationOffsetX + 124, cornerY + 35, 16, 16);

        int w = CraftingConflictLayout.computeWidgetWidth(18);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultSlot, panel, 480, 320, w, slots, List.of());
        assertNoOverlaps(placement.widgetRect(), slots, List.of(), 480, 320);
        assertEquals(new UiRect(cornerX + stationOffsetX + 113, cornerY + 55, 38, 12), placement.widgetRect());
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
    void moddedResultSlotClassificationAndOffscreenFilterCoverAllCraftingTables() {
        // Tier 1: vanilla ResultSlot & subclasses (FastBench, RS, Tom's, SSN, IE, Ars, Curios).
        assertEquals(CraftingConflictUiHandler.RESULT_TIER_VANILLA,
                CraftingConflictUiHandler.classifyResultSlotTier(Object.class, true, false));
        // Tier 2: RecipeCraftingHolder / ResultContainer (AE2 CraftingTermSlot).
        assertEquals(CraftingConflictUiHandler.RESULT_TIER_HOLDER_OR_CONTAINER,
                CraftingConflictUiHandler.classifyResultSlotTier(Object.class, false, true));
        // Tier 3: named modded output slots (Tinkers PlayerSensitiveLazyResultSlot, Draconic ModularResultSlot,
        // ExtendedCrafting TableOutputSlot).
        assertEquals(CraftingConflictUiHandler.RESULT_TIER_NAMED_MODDED,
                CraftingConflictUiHandler.classifyResultSlotTier(FakePlayerSensitiveLazyResultSlot.class, false, false));
        assertTrue(CraftingConflictUiHandler.isResultOrOutputClassName("PlayerSensitiveLazyResultSlot"));
        assertTrue(CraftingConflictUiHandler.isResultOrOutputClassName("LazyResultSlot"));
        assertTrue(CraftingConflictUiHandler.isResultOrOutputClassName("ModularResultSlot"));
        assertTrue(CraftingConflictUiHandler.isResultOrOutputClassName("TableOutputSlot"));
        assertFalse(CraftingConflictUiHandler.isResultOrOutputClassName("Slot"));
        assertFalse(CraftingConflictUiHandler.isResultOrOutputClassName("SlotCrafting"));
        assertEquals(CraftingConflictUiHandler.RESULT_TIER_NONE,
                CraftingConflictUiHandler.classifyResultSlotTier(Object.class, false, false));

        // Hidden offscreen slots (Sophisticated / AE2 / Tinkers convention: x=-2000) must be ignored.
        assertTrue(CraftingConflictUiHandler.isSlotOnScreen(276, 112, 480, 320));
        assertFalse(CraftingConflictUiHandler.isSlotOnScreen(-2000, -2000, 480, 320));
        assertFalse(CraftingConflictUiHandler.isSlotOnScreen(500, 112, 480, 320));
        assertFalse(CraftingConflictUiHandler.isSlotOnScreen(276, 350, 480, 320));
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
    void bridgeBindsStaticTargetClassViaMethodHandlesWithJpmsFallback() {
        FakeCoreConflictState.reset();
        assertTrue(CraftingConflictBridge.bindClassForTest(FakeCoreConflictState.class),
                "Bridge must bind static methods via MethodHandles (including package-private JPMS fallback)");
        assertTrue(CraftingConflictBridge.isAvailable());
        assertTrue(CraftingConflictBridge.hasConflict(4));
        assertFalse(CraftingConflictBridge.hasConflict(5));
        assertEquals(1, CraftingConflictBridge.selectedIndex(4));
        assertEquals(3, CraftingConflictBridge.totalCount(4));
        assertEquals("minecraft:oak_trapdoor", CraftingConflictBridge.recipeId(4));
        assertEquals("Oak Trapdoor", CraftingConflictBridge.outputLabel(4));
        assertEquals("Minecraft", CraftingConflictBridge.modName(4));

        CraftingConflictBridge.requestCycle(4, 1);
        assertEquals(4, FakeCoreConflictState.lastContainerId);
        assertEquals(1, FakeCoreConflictState.lastDelta);
    }

    @Test
    void cyclerRendersInForegroundWithNextStratumHighPriorityInputAndRenderParity() throws Exception {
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
        assertTrue(guiCalls.contains("nextStratum"),
                "Expected nextStratum() in ScreenEvent.Render.Foreground handler so cycler clears container slots/overlays: " + guiCalls);
        assertTrue(guiCalls.contains("setTooltipForNextFrame"),
                "Expected setTooltipForNextFrame() in ScreenEvent.Render.Foreground handler: " + guiCalls);
        assertFalse(guiCalls.contains("verticalLine"),
                "Dividers must use fill() rather than verticalLine() (which leaves a 1px top gap): " + guiCalls);
        assertTrue(guiCalls.indexOf("nextStratum") < guiCalls.indexOf("fill"),
                "nextStratum() must be called before fill(): " + guiCalls);

        // Verify mouse click & scroll listeners run at EventPriority.HIGH before JEI/IPN/MouseTweaks/Polymorph.
        Method clickMethod = CraftingConflictUiHandler.class.getDeclaredMethod(
                "onMouseButtonPressedPre", ScreenEvent.MouseButtonPressed.Pre.class);
        Method scrollMethod = CraftingConflictUiHandler.class.getDeclaredMethod(
                "onMouseScrolledPre", ScreenEvent.MouseScrolled.Pre.class);
        assertEquals(EventPriority.HIGH, clickMethod.getAnnotation(SubscribeEvent.class).priority(),
                "Click handler must use EventPriority.HIGH so JEI/IPN/MouseTweaks/Polymorph cannot steal cycler clicks");
        assertEquals(EventPriority.HIGH, scrollMethod.getAnnotation(SubscribeEvent.class).priority(),
                "Scroll handler must use EventPriority.HIGH so scroll-wheel cycling works reliably");

        // Verify click & scroll handlers use resolvePlacementForInput (render-vs-input parity for MultiModuleScreen).
        for (String handlerName : List.of("onMouseButtonPressedPre", "onMouseScrolledPre")) {
            MethodModel handler = cm.methods().stream()
                    .filter(m -> m.methodName().stringValue().equals(handlerName))
                    .findFirst()
                    .orElseThrow();
            List<String> calls = handler.code().orElseThrow().elementList().stream()
                    .filter(InvokeInstruction.class::isInstance)
                    .map(InvokeInstruction.class::cast)
                    .map(inv -> inv.name().stringValue())
                    .toList();
            assertTrue(calls.contains("resolvePlacementForInput"),
                    handlerName + " must use resolvePlacementForInput for MultiModuleScreen parity: " + calls);
        }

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

    @Test
    void conflictMixinsAreRegisteredAndPolymorphSuppressMixinIsGated() throws IOException {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertTrue(in != null, "Missing oalgocraft_client.mixins.json");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            List<String> names = new ArrayList<>();
            for (var el : client) {
                names.add(el.getAsString());
            }
            assertTrue(names.contains("AbstractRecipeBookScreenAccessor"),
                    "AbstractRecipeBookScreenAccessor must be registered in oalgocraft_client.mixins.json");
            assertTrue(names.contains("PolymorphConflictSuppressMixin"),
                    "PolymorphConflictSuppressMixin must be registered in oalgocraft_client.mixins.json");
        }

        String polymorphTarget = "com.illusivesoulworks.polymorph.client.PolymorphClientEvents";
        String mixinName = "com.oalgocraft.client.mixin.PolymorphConflictSuppressMixin";
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(polymorphTarget, mixinName, cls -> false),
                "PolymorphConflictSuppressMixin must be skipped when Polymorph is absent");
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(polymorphTarget, mixinName, polymorphTarget::equals),
                "PolymorphConflictSuppressMixin must apply when Polymorph is installed");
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

    private static class FakeLazyResultSlot {}

    private static final class FakePlayerSensitiveLazyResultSlot extends FakeLazyResultSlot {}

    /** Package-private target mimicking {@code CraftingConflictClientState} to exercise both MethodHandle paths. */
    static final class FakeCoreConflictState {
        static int lastContainerId = -1;
        static int lastDelta = 0;

        static void reset() {
            lastContainerId = -1;
            lastDelta = 0;
        }

        public static boolean hasConflict(int containerId) {
            return containerId == 4;
        }

        public static int selectedIndex(int containerId) {
            return containerId == 4 ? 1 : 0;
        }

        public static int totalCount(int containerId) {
            return containerId == 4 ? 3 : 0;
        }

        public static String recipeId(int containerId) {
            return containerId == 4 ? "minecraft:oak_trapdoor" : "";
        }

        public static String outputLabel(int containerId) {
            return containerId == 4 ? "Oak Trapdoor" : "";
        }

        public static String modName(int containerId) {
            return containerId == 4 ? "Minecraft" : "";
        }

        public static void requestCycle(int containerId, int delta) {
            lastContainerId = containerId;
            lastDelta = delta;
        }
    }
}
