package com.oalgocraft.client.ui;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.ui.ContainerUiLayoutSolver.ScreenBounds;
import com.oalgocraft.client.ui.ContainerUiLayoutSolver.WidgetEntry;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ContainerUiLayoutGuardTest {
    private static final int SCREEN_W = 480;
    private static final int SCREEN_H = 270;
    private static final UiRect FTB_ZONE = ContainerUiLayoutSolver.FTB_SIDEBAR_SAFE_ZONE;

    @Test
    void inventoryScreenResolvesIpnBottomMinus56AndMacabreAndFtbCollisions() {
        int leftPos = (SCREEN_W - 176) / 2;
        int topPos = (SCREEN_H - 166) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        List<WidgetEntry> widgets = List.of(
                // Fixed vanilla recipe book toggle.
                recipeBook(0, leftPos + 104, topPos + 61, 20, 18),
                // Simulated MC 26.4 SlotGroup wrapper (must be ignored as both movable & obstacle).
                slotGroup(1, leftPos + 8, topPos + 8, 162, 150),
                // Exact audited positions on InventoryScreen: Curios (24,6), Aether (27,68), Nourished (-26,60),
                // unpatched Macabre EyeButton (152,62) vs Quark InventorySorting (158,71) vs IPN (135..169,71).
                button(2, leftPos + 152, topPos + 62, 16, 16, "com.curseforge.macabrefix.eye.client.EyeButton"),
                button(3, leftPos + 158, topPos + 71, 10, 10, "org.violetmoon.quark.addons.oddities.client.MiniInventoryButton"),
                // Four colliding IPN buttons simulating legacy bottom: -56 over the bottom-right 9x3 inventory slots.
                button(4, leftPos + 135, topPos + 127, 10, 10, "org.anti_ad.mc.ipnext.gui.SortButton"),
                button(5, leftPos + 147, topPos + 127, 10, 10, "org.anti_ad.mc.ipnext.gui.SortColumnsButton"),
                button(6, leftPos + 159, topPos + 127, 10, 10, "org.anti_ad.mc.ipnext.gui.SortRowsButton"),
                button(7, leftPos + 159, topPos + 115, 10, 10, "org.anti_ad.mc.ipnext.gui.MoveButton"),
                // Top-left IPN settings & editor widgets stacked at (10,52) inside FTB-adjacent zone.
                button(8, 10, 52, 10, 10, "org.anti_ad.mc.ipnext.gui.SettingsWidget"),
                button(9, 10, 52, 10, 10, "org.anti_ad.mc.ipnext.gui.EditorWidget"),
                // Clean audited buttons that should stay put.
                button(10, leftPos + 24, topPos + 6, 10, 10, "top.theillusivec4.curios.client.gui.CuriosButton"),
                button(11, leftPos + 27, topPos + 68, 12, 8, "com.aetherteam.aether.client.gui.AccessoryButton"),
                button(12, leftPos - 26, topPos + 60, 20, 20, "com.nourished.InventoryDietButton"));

        verifyZeroOverlapsAfterSolve(bounds, slots, List.of(FTB_ZONE), widgets);
    }

    @Test
    void patchedMacabreEyeButtonStaysUntouchedOnInventoryAndCreative() {
        int invLeft = (SCREEN_W - 176) / 2;
        int invTop = (SCREEN_H - 166) / 2;
        ScreenBounds invBounds = new ScreenBounds(SCREEN_W, SCREEN_H, invLeft, invTop, 176, 166);
        List<WidgetEntry> invWidgets = List.of(
                recipeBook(0, invLeft + 104, invTop + 61, 20, 18),
                button(1, invLeft + 77, invTop + 44, 16, 16, "com.curseforge.macabrefix.eye.client.EyeButton"),
                button(2, invLeft + 24, invTop + 6, 10, 10, "top.theillusivec4.curios.client.gui.CuriosButton"),
                button(3, invLeft + 27, invTop + 68, 12, 8, "com.aetherteam.aether.client.gui.AccessoryButton"),
                button(4, invLeft - 26, invTop + 60, 20, 20, "com.nourished.InventoryDietButton"),
                button(5, invLeft + 135, invTop + 71, 10, 10, "org.anti_ad.mc.ipnext.gui.SortButton"),
                button(6, invLeft + 147, invTop + 71, 10, 10, "org.anti_ad.mc.ipnext.gui.SortColumnsButton"),
                button(7, invLeft + 159, invTop + 71, 10, 10, "org.anti_ad.mc.ipnext.gui.SortRowsButton"),
                button(8, 4, 48, 10, 10, "org.anti_ad.mc.ipnext.gui.SettingsWidget"),
                button(9, 18, 48, 10, 10, "org.anti_ad.mc.ipnext.gui.EditorWidget"));
        Map<Integer, UiRect> invMoves = ContainerUiLayoutSolver.solve(
                invBounds, buildInventorySlots(invLeft, invTop), List.of(FTB_ZONE), invWidgets);
        assertTrue(invMoves.isEmpty(), "Audited clean InventoryScreen layout must need zero relocations, got " + invMoves);

        int crLeft = (SCREEN_W - 195) / 2;
        int crTop = (SCREEN_H - 136) / 2;
        ScreenBounds crBounds = new ScreenBounds(SCREEN_W, SCREEN_H, crLeft, crTop, 195, 136);
        List<UiRect> crSlots = new ArrayList<>();
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 9; c++) {
                crSlots.add(new UiRect(crLeft + 9 + c * 18, crTop + 54 + r * 18, 16, 16));
            }
        }
        for (int c = 0; c < 9; c++) {
            crSlots.add(new UiRect(crLeft + 9 + c * 18, crTop + 112, 16, 16));
        }
        crSlots.add(new UiRect(crLeft + 173, crTop + 112, 16, 16));
        List<UiRect> crForbidden = List.of(
                FTB_ZONE,
                new UiRect(crLeft, crTop - 28, 195, 28),
                new UiRect(crLeft, crTop + 136, 195, 28),
                new UiRect(crLeft - 28, crTop, 28, 135));
        List<WidgetEntry> crWidgets = List.of(
                // Matches @ui-jar-patcher's macabre-26.4.jar Creative coordinate (134, 20), symmetric to offhand (35, 20).
                button(0, crLeft + 134, crTop + 20, 16, 16, "com.curseforge.macabrefix.eye.client.EyeButton"),
                button(1, crLeft + 71, crTop + 5, 8, 8, "top.theillusivec4.curios.client.gui.CuriosButton"),
                button(2, crLeft + 74, crTop + 40, 12, 8, "com.aetherteam.aether.client.gui.AccessoryButton"),
                // Left-rail Creative tab button (x < leftPos) marked explicit overlay -> never relocated.
                new WidgetEntry(3, new UiRect(crLeft - 28, crTop + 11, 28, 28),
                        "com.tacz.guns.client.gui.PackFilterButton", true, true, false, false, false, true));
        Map<Integer, UiRect> crMoves = ContainerUiLayoutSolver.solve(crBounds, crSlots, crForbidden, crWidgets);
        assertTrue(crMoves.isEmpty(), "Audited clean CreativeModeInventoryScreen layout must need zero relocations, got " + crMoves);
    }

    @Test
    void craftingScreenResolvesOverlappingModButtons() {
        int leftPos = (SCREEN_W - 176) / 2;
        int topPos = (SCREEN_H - 166) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 176, 166);
        List<UiRect> slots = buildCraftingTableSlots(leftPos, topPos);
        List<WidgetEntry> widgets = List.of(
                recipeBook(0, leftPos + 5, topPos + 34, 20, 18),
                button(1, leftPos + 30, topPos + 17, 12, 12, "mod.CraftingTweaksButton"),
                button(2, leftPos + 30, topPos + 17, 12, 12, "mod.BalanceButton"),
                button(3, leftPos + 124, topPos + 35, 16, 16, "mod.SortButton"),
                button(4, 10, 10, 14, 14, "org.anti_ad.mc.ipnext.gui.SettingsButton"));

        verifyZeroOverlapsAfterSolve(bounds, slots, List.of(FTB_ZONE), widgets);
    }

    @Test
    void creativeModeInventoryScreenPreservesSearchBoxAndProtectsTabs() {
        int leftPos = (SCREEN_W - 195) / 2;
        int topPos = (SCREEN_H - 136) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 195, 136);
        List<UiRect> slots = new ArrayList<>();
        for (int r = 0; r < 5; r++) {
            for (int c = 0; c < 9; c++) {
                slots.add(new UiRect(leftPos + 9 + c * 18, topPos + 18 + r * 18, 16, 16));
            }
        }
        for (int c = 0; c < 9; c++) {
            slots.add(new UiRect(leftPos + 9 + c * 18, topPos + 112, 16, 16));
        }
        List<UiRect> forbidden = List.of(
                FTB_ZONE,
                new UiRect(leftPos, topPos - 28, 195, 28),
                new UiRect(leftPos, topPos + 136, 195, 28),
                new UiRect(leftPos - 28, topPos, 28, 135));
        UiRect searchRect = new UiRect(leftPos + 82, topPos + 6, 80, 12);
        List<WidgetEntry> widgets = List.of(
                new WidgetEntry(0, searchRect, "net.minecraft.client.gui.components.EditBox",
                        true, true, true, false, false, false),
                button(1, leftPos + 127, topPos + 4, 14, 14, "com.curseforge.macabrefix.eye.client.EyeButton"),
                button(2, leftPos + 20, topPos - 18, 14, 14, "top.theillusivec4.curios.client.gui.CuriosButton"),
                button(3, leftPos - 16, topPos + 14, 14, 14, "com.aetherteam.aether.client.gui.AccessoryButton"),
                button(4, 12, 16, 14, 14, "org.anti_ad.mc.ipnext.gui.SettingsButton"));

        Map<Integer, UiRect> moves = verifyZeroOverlapsAfterSolve(bounds, slots, forbidden, widgets);
        assertFalse(moves.containsKey(0), "Creative search EditBox must never be moved");
    }

    @Test
    void chestScreenResolvesSortAndDepositCollisions() {
        int leftPos = (SCREEN_W - 176) / 2;
        int topPos = (SCREEN_H - 222) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 176, 222);
        List<UiRect> slots = new ArrayList<>();
        for (int r = 0; r < 6; r++) {
            for (int c = 0; c < 9; c++) {
                slots.add(new UiRect(leftPos + 8 + c * 18, topPos + 18 + r * 18, 16, 16));
            }
        }
        addPlayerInventorySlots(slots, leftPos + 8, topPos + 140);
        List<WidgetEntry> widgets = List.of(
                button(0, leftPos + 146, topPos + 5, 10, 10, "org.violetmoon.quark.ChestSearchButton"),
                button(1, leftPos + 158, topPos + 5, 10, 10, "org.violetmoon.quark.SortButton"),
                button(2, leftPos + 147, topPos + 5, 10, 10, "org.anti_ad.mc.ipnext.gui.SortColumnsButton"),
                button(3, leftPos + 159, topPos + 5, 10, 10, "org.anti_ad.mc.ipnext.gui.MoveToPlayerButton"),
                button(4, leftPos + 135, topPos + 5, 10, 10, "org.anti_ad.mc.ipnext.gui.SortButton"),
                button(5, 5, 5, 16, 16, "org.anti_ad.mc.ipnext.gui.SettingsButton"));

        verifyZeroOverlapsAfterSolve(bounds, slots, List.of(FTB_ZONE), widgets);
    }

    @Test
    void curiosAndAetherScreensResolveCollisionsWithoutTouchingHugePanels() {
        int leftPos = (SCREEN_W - 176) / 2;
        int topPos = (SCREEN_H - 166) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);
        slots.add(new UiRect(leftPos - 18, topPos + 12, 16, 16));
        slots.add(new UiRect(leftPos - 18, topPos + 30, 16, 16));

        List<WidgetEntry> widgets = List.of(
                // Large panel widget >= 60px must never move.
                button(0, leftPos - 36, topPos + 8, 64, 80, "top.theillusivec4.curios.client.gui.CuriosPanel"),
                button(1, leftPos - 18, topPos + 12, 14, 14, "com.aetherteam.aether.client.gui.AccessoryButton"),
                button(2, leftPos + 77, topPos + 62, 16, 16, "com.nourished.FoodButton"),
                button(3, 4, 4, 14, 14, "org.anti_ad.mc.ipnext.gui.SettingsButton"),
                // Intentional TrashSlot overlay must never move.
                button(4, leftPos + 154, topPos + 142, 16, 16, "net.blay09.mods.trashslot.TrashSlotWidget"));

        Map<Integer, UiRect> moves = ContainerUiLayoutSolver.solve(bounds, slots, List.of(FTB_ZONE), widgets);
        assertFalse(moves.containsKey(0), "Large panel widget must not move");
        assertFalse(moves.containsKey(4), "TrashSlot overlay must not move");
        // Verify moved buttons (1, 2, 3) have zero overlap with slots, FTB zone, or each other.
        List<UiRect> finalMovables = new ArrayList<>();
        for (int id : List.of(1, 2, 3)) {
            UiRect r = moves.getOrDefault(id, widgets.get(id).rect());
            assertFalse(FTB_ZONE.intersects(r), "Button " + id + " still hits FTB zone: " + r);
            for (UiRect s : slots) {
                assertFalse(r.intersects(s), "Button " + id + " still hits slot " + s + ": " + r);
            }
            for (UiRect prev : finalMovables) {
                assertFalse(r.intersects(prev), "Button " + id + " overlaps another button: " + r + " vs " + prev);
            }
            finalMovables.add(r);
        }
    }

    @Test
    void backpackScreenResolvesUpgradeButtonsAndPreservesCleanButtons() {
        int leftPos = (SCREEN_W - 210) / 2;
        int topPos = (SCREEN_H - 200) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 210, 200);
        List<UiRect> slots = new ArrayList<>();
        for (int r = 0; r < 6; r++) {
            for (int c = 0; c < 9; c++) {
                slots.add(new UiRect(leftPos + 8 + c * 18, topPos + 18 + r * 18, 16, 16));
            }
        }
        addPlayerInventorySlots(slots, leftPos + 8, topPos + 124);
        UiRect cleanButton = new UiRect(leftPos + 214, topPos + 24, 16, 16);
        List<WidgetEntry> widgets = List.of(
                button(0, cleanButton.x(), cleanButton.y(), cleanButton.width(), cleanButton.height(), "mod.CleanSortButton"),
                button(1, leftPos + 26, topPos + 36, 16, 16, "mod.ConflictingBackpackButton"),
                button(2, leftPos + 26, topPos + 36, 16, 16, "mod.ConflictingBackpackButton2"),
                button(3, leftPos + 214, topPos + 24, 16, 16, "mod.OverlappingRailButton"),
                button(4, leftPos + 150, topPos + 124, 16, 16, "mod.LockSlotIndicator"));

        Map<Integer, UiRect> moves = ContainerUiLayoutSolver.solve(bounds, slots, List.of(FTB_ZONE), widgets);
        assertFalse(moves.containsKey(0), "Clean already-well-placed button must stay put");
        assertFalse(moves.containsKey(4), "LockSlotIndicator overlay must stay put");
        assertEquals(cleanButton, moves.getOrDefault(0, cleanButton));

        List<UiRect> placed = new ArrayList<>();
        for (int id : List.of(0, 1, 2, 3)) {
            UiRect r = moves.getOrDefault(id, widgets.get(id).rect());
            assertFalse(FTB_ZONE.intersects(r));
            for (UiRect slot : slots) {
                assertFalse(r.intersects(slot), "Widget " + id + " hits slot " + slot);
            }
            for (UiRect other : placed) {
                assertFalse(r.intersects(other), "Widget " + id + " hits widget " + other);
            }
            placed.add(r);
        }
    }

    @Test
    void exclusionsCoverInvisibleInactiveEditBoxRecipeBookTrashLockAndHugeWidgets() {
        UiRect small = new UiRect(10, 10, 16, 16);
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.Btn", small, false, true, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.Btn", small, true, false, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.Btn", new UiRect(0, 0, 60, 16), true, true, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.Btn", new UiRect(0, 0, 16, 60), true, true, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.Search", small, true, true, true, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.RB", small, true, true, false, true, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("net.blay09.mods.trashslot.GuiTrash", small, true, true, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("mod.SlotLockOverlay", small, true, true, false, false, false, false));
        assertFalse(ContainerUiLayoutSolver.isMovableWidget("top.theillusivec4.curios.client.screen.RenderButton", small, true, true, false, false, false, false));
        assertTrue(ContainerUiLayoutSolver.isMovableWidget("mod.NormalButton", small, true, true, false, false, false, false));
    }

    @Test
    void creativeSelfManagedWidgetsExcludedOnlyOnCreativeScreen() {
        String eye = "com.curseforge.macabrefix.eye.client.MacabreEyeClientForge$EyeButton";
        String accessory = "com.aetherteam.aether.client.gui.component.inventory.AccessoryButton";
        assertTrue(ContainerUiLayoutSolver.isSelfManagedCreativeWidget(true, eye));
        assertTrue(ContainerUiLayoutSolver.isSelfManagedCreativeWidget(true, accessory));
        assertFalse(ContainerUiLayoutSolver.isSelfManagedCreativeWidget(false, eye));
        assertFalse(ContainerUiLayoutSolver.isSelfManagedCreativeWidget(false, accessory));
        assertFalse(ContainerUiLayoutSolver.isSelfManagedCreativeWidget(true, "com.example.OtherButton"));
    }

    @Test
    void slotGroupHitTestMixinRegisteredClientOnly() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertTrue(in != null, "Missing oalgocraft_client.mixins.json");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            boolean found = false;
            for (var el : client) {
                if ("SlotGroupHitTestMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "SlotGroupHitTestMixin must be registered in client mixins");
        }
    }

    @Test
    void nativeCreateAeronauticsElectroenergeticsAndCreatingSpaceWidgetsStayAnchoredWhileOverlaysYield() {
        int leftPos = (SCREEN_W - 176) / 2;
        int topPos = (SCREEN_H - 166) / 2;
        ScreenBounds bounds = new ScreenBounds(SCREEN_W, SCREEN_H, leftPos, topPos, 176, 166);
        List<UiRect> slots = buildInventorySlots(leftPos, topPos);

        // Create intentionally layers Label on ScrollInput and Indicator next to/over IconButton.
        WidgetEntry scrollInput = button(0, leftPos + 30, topPos + 20, 40, 18,
                "com.simibubi.create.foundation.gui.widget.ScrollInput");
        WidgetEntry label = button(1, leftPos + 32, topPos + 24, 36, 10,
                "com.simibubi.create.foundation.gui.widget.Label");
        WidgetEntry indicator = button(2, leftPos + 80, topPos + 20, 18, 6,
                "com.simibubi.create.foundation.gui.widget.Indicator");
        WidgetEntry iconBtn = button(3, leftPos + 80, topPos + 24, 18, 18,
                "net.createmod.catnip.gui.widget.IconButton");
        WidgetEntry csWidget = button(4, leftPos + 104, topPos + 24, 18, 18,
                "com.rae.creatingspace.content.rocket.table.EngineerTableScreen$CraftButton");
        WidgetEntry eeWidget = button(5, leftPos + 126, topPos + 24, 18, 18,
                "com.george_vi.electroenergetics.content.panel.ElectricalPanelLinkScreen$ToggleWidget");
        WidgetEntry aeroWidget = button(6, leftPos + 148, topPos + 24, 18, 18,
                "com.aeronautics.client.gui.JoystickScreen$AxisButton");
        // Colliding third-party IPN sort button sits directly on top of the Create IconButton.
        WidgetEntry collidingIpn = button(7, leftPos + 82, topPos + 26, 10, 10,
                "org.anti_ad.mc.ipnext.gui.SortButton");

        List<WidgetEntry> widgets = List.of(
                scrollInput, label, indicator, iconBtn, csWidget, eeWidget, aeroWidget, collidingIpn);

        for (int i = 0; i <= 6; i++) {
            assertFalse(widgets.get(i).isMovable(), "Native screen widget " + widgets.get(i).className() + " must not be movable");
            assertTrue(widgets.get(i).isEligibleObstacle(), "Native screen widget must remain a fixed obstacle");
        }
        assertTrue(collidingIpn.isMovable());

        Map<Integer, UiRect> moves = ContainerUiLayoutSolver.solve(bounds, slots, List.of(FTB_ZONE), widgets);
        for (int i = 0; i <= 6; i++) {
            assertFalse(moves.containsKey(i), "Native widget " + i + " must never be relocated");
        }
        UiRect movedIpn = moves.get(7);
        assertTrue(movedIpn != null, "Colliding third-party IPN button must be relocated away from Create IconButton");
        assertFalse(movedIpn.intersects(iconBtn.rect()), "Relocated IPN button must not overlap native IconButton");
    }

    @Test
    void nativeSimiWidgetHierarchyDetectionHandlesNullAndNonSimiClasses() {
        assertFalse(ContainerUiLayoutGuard.isNativeSimiWidgetClass(null));
        assertFalse(ContainerUiLayoutGuard.isNativeSimiWidgetClass(Object.class));
        assertFalse(ContainerUiLayoutGuard.isNativeSimiWidgetClass(String.class));
    }

    @Test
    void uiRectIntersectsWithPaddingHandlesBoundariesAndEmptyRects() {
        UiRect a = new UiRect(10, 10, 16, 16);
        UiRect adjacent = new UiRect(26, 10, 16, 16);
        UiRect twoPxGap = new UiRect(28, 10, 16, 16);
        UiRect empty = new UiRect(10, 10, 0, 16);

        assertFalse(a.intersectsWithPadding(adjacent, 0));
        assertTrue(a.intersectsWithPadding(adjacent, 1));
        assertFalse(a.intersectsWithPadding(twoPxGap, 2));
        assertTrue(a.intersectsWithPadding(twoPxGap, 3));
        assertFalse(a.intersectsWithPadding(empty, 4));
        assertFalse(empty.intersectsWithPadding(a, 4));
    }

    private static Map<Integer, UiRect> verifyZeroOverlapsAfterSolve(
            ScreenBounds bounds, List<UiRect> slots, List<UiRect> forbidden, List<WidgetEntry> widgets) {
        Map<Integer, UiRect> moves = ContainerUiLayoutSolver.solve(bounds, slots, forbidden, widgets);
        List<UiRect> activeFinal = new ArrayList<>();
        for (WidgetEntry w : widgets) {
            if (!w.isEligibleObstacle()) {
                continue;
            }
            UiRect r = moves.getOrDefault(w.id(), w.rect());
            assertTrue(r.isWithin(0, 0, bounds.screenWidth(), bounds.screenHeight()),
                    "Widget " + w.id() + " out of bounds: " + r);
            if (w.isMovable()) {
                for (UiRect slot : slots) {
                    assertFalse(r.intersects(slot),
                            "Widget " + w.id() + " (" + w.className() + ") at " + r + " overlaps slot " + slot);
                }
                for (UiRect zone : forbidden) {
                    assertFalse(r.intersects(zone),
                            "Widget " + w.id() + " (" + w.className() + ") at " + r + " overlaps forbidden zone " + zone);
                }
            }
            for (UiRect prev : activeFinal) {
                assertFalse(r.intersects(prev),
                        "Widget " + w.id() + " (" + w.className() + ") at " + r + " overlaps widget " + prev);
            }
            activeFinal.add(r);
        }
        return moves;
    }

    private static WidgetEntry button(int id, int x, int y, int w, int h, String className) {
        return new WidgetEntry(id, new UiRect(x, y, w, h), className, true, true, false, false, false, false);
    }

    private static WidgetEntry recipeBook(int id, int x, int y, int w, int h) {
        return new WidgetEntry(id, new UiRect(x, y, w, h),
                "net.minecraft.client.gui.screens.inventory.AbstractRecipeBookScreen$RecipeBookToggleButton",
                true, true, false, true, false, false);
    }

    private static WidgetEntry slotGroup(int id, int x, int y, int w, int h) {
        return new WidgetEntry(id, new UiRect(x, y, w, h),
                "net.minecraft.client.gui.components.inventory.SlotGroup",
                true, true, false, false, true, false);
    }

    private static List<UiRect> buildInventorySlots(int leftPos, int topPos) {
        List<UiRect> slots = new ArrayList<>();
        slots.add(new UiRect(leftPos + 154, topPos + 28, 16, 16));
        for (int r = 0; r < 2; r++) {
            for (int c = 0; c < 2; c++) {
                slots.add(new UiRect(leftPos + 98 + c * 18, topPos + 18 + r * 18, 16, 16));
            }
        }
        for (int i = 0; i < 4; i++) {
            slots.add(new UiRect(leftPos + 8, topPos + 8 + i * 18, 16, 16));
        }
        slots.add(new UiRect(leftPos + 77, topPos + 62, 16, 16));
        addPlayerInventorySlots(slots, leftPos + 8, topPos + 84);
        return slots;
    }

    private static List<UiRect> buildCraftingTableSlots(int leftPos, int topPos) {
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

    private static void addPlayerInventorySlots(List<UiRect> slots, int startX, int startY) {
        for (int r = 0; r < 3; r++) {
            for (int c = 0; c < 9; c++) {
                slots.add(new UiRect(startX + c * 18, startY + r * 18, 16, 16));
            }
        }
        for (int c = 0; c < 9; c++) {
            slots.add(new UiRect(startX + c * 18, startY + 58, 16, 16));
        }
    }

    @Test
    void screensOfModsKeepTheirOwnButtons() {
        assertTrue(ContainerUiLayoutGuard.keepsOwnButtons("mekanism.client.gui.GuiMekanism"));
        assertTrue(ContainerUiLayoutGuard.keepsOwnButtons("me.desht.pneumaticcraft.client.gui.ProgrammerScreen"));
        assertFalse(ContainerUiLayoutGuard.keepsOwnButtons("net.minecraft.client.gui.screens.inventory.InventoryScreen"));

        // a kept button that lies on a slot is no longer a button to move, but others still yield to it
        UiRect place = new UiRect(50, 50, 20, 20);
        ContainerUiLayoutSolver.ScreenBounds bounds = new ContainerUiLayoutSolver.ScreenBounds(427, 240, 40, 40, 176, 166);
        ContainerUiLayoutSolver.WidgetEntry own = new ContainerUiLayoutSolver.WidgetEntry(
                0, place, "a.Own", true, true, false, false, false, true);
        ContainerUiLayoutSolver.WidgetEntry foreign = new ContainerUiLayoutSolver.WidgetEntry(
                1, place, "b.Foreign", true, true, false, false, false, false);
        assertEquals(java.util.Set.of(1), ContainerUiLayoutSolver.solve(
                bounds, java.util.List.of(place), java.util.List.of(), java.util.List.of(own, foreign)).keySet());
    }
}
