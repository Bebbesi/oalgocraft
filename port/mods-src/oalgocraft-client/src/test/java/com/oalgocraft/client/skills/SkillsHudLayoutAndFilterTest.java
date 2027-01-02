package com.oalgocraft.client.skills;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.skills.SkillsScreenController.SoundCue;
import com.oalgocraft.client.skills.hud.HudHitResult;
import com.oalgocraft.client.skills.hud.HudLayout;
import com.oalgocraft.client.skills.hud.HudLayout.BranchPillLayout;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.MockPuffishUiAdapter;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.ui.UiRect;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

final class SkillsHudLayoutAndFilterTest {

    // -------------------------------------------------------------------------
    // HudLayout Zero-Overlap & Bounds Across Required Viewports & GUI Scales
    // -------------------------------------------------------------------------

    @Test
    void hudLayoutHasZeroOverlapsAcrossDesktopViewportsAndGuiScales() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();

        // Required matrix: 854x480, 1280x720 at GUI scales 1..4, 1920x1080 at GUI scales 1..4.
        int[][] viewports = {
                // 854x480 (scale 1, 2)
                {854, 480},
                {427, 240},
                // 1280x720 at GUI scales 1, 2, 3, 4
                {1280, 720},
                {640, 360},
                {427, 240},
                {320, 180},
                // 1920x1080 at GUI scales 1, 2, 3, 4
                {1920, 1080},
                {960, 540},
                {640, 360},
                {480, 270}
        };

        for (int[] vp : viewports) {
            int w = vp[0];
            int h = vp[1];
            String label = w + "x" + h;
            HudLayout layout = HudLayout.solve(w, h, meta);

            assertEquals(w, layout.screenWidth(), label);
            assertEquals(h, layout.screenHeight(), label);
            assertEquals(10, layout.branchPills().size(), "Must expose all 10 branch pills at " + label);

            assertFalse(layout.hasAnyOverlap(), "HUD rectangles must not overlap at " + label);
            assertFalse(HudLayout.anyPairIntersects(layout.topLevelRegions()), "Top-level panels overlapped at " + label);
            assertFalse(HudLayout.anyPairIntersects(layout.topBarChildren()), "Top-bar children overlapped at " + label);
            assertFalse(HudLayout.anyPairIntersects(layout.allBranchPillRects()), "Branch pills overlapped at " + label);
            assertFalse(HudLayout.anyPairIntersects(layout.controlDockChildren()), "Control dock overlapped at " + label);
            assertFalse(HudLayout.anyPairIntersects(layout.interactiveHitboxes()), "Interactive hitboxes overlapped at " + label);
            assertTrue(layout.allWithinBounds(), "Every HUD rect must stay within screen bounds at " + label);

            // Center safe canvas area must have meaningful non-zero space at all tested scales.
            assertTrue(layout.canvasSafeArea().width() > 0 && layout.canvasSafeArea().height() > 0,
                    "Canvas safe area collapsed at " + label + ": " + layout.canvasSafeArea());

            // Tooltip clamping stays strictly inside viewport even at corners & near top bar.
            int[][] anchors = {
                    {0, 0},
                    {w, 0},
                    {0, h},
                    {w, h},
                    {w / 2, layout.topBar().bottom() + 2},
                    {w - 10, h / 2}
            };
            for (int[] anchor : anchors) {
                UiRect tip = layout.solveTooltipRect(anchor[0], anchor[1], 18, 210, 120);
                assertTrue(tip.isWithin(0, 0, w, h),
                        "Tooltip escaped screen at " + label + " anchor=(" + anchor[0] + "," + anchor[1] + "): " + tip);
                assertFalse(tip.isEmpty());
            }

            // Hit-testing every interactive control hits the exact expected Kind.
            assertEquals(HudHitResult.Kind.SEARCH_BOX,
                    layout.hitTest(layout.searchTextRect().centerX(), layout.searchTextRect().centerY(), false, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.SEARCH_CLEAR,
                    layout.hitTest(layout.searchClearButton().centerX(), layout.searchClearButton().centerY(), true, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.FILTER_ALL,
                    layout.hitTest(layout.allPill().centerX(), layout.allPill().centerY(), false, false).kind(),
                    label);
            for (BranchPillLayout pill : layout.branchPills()) {
                HudHitResult hit = layout.hitTest(pill.rect().centerX(), pill.rect().centerY(), false, false);
                assertEquals(HudHitResult.Kind.FILTER_BRANCH, hit.kind(), label);
                assertEquals(pill.branchId(), hit.branchId(), label);
            }
            assertEquals(HudHitResult.Kind.ZOOM_OUT,
                    layout.hitTest(layout.zoomOutButton().centerX(), layout.zoomOutButton().centerY(), false, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.ZOOM_IN,
                    layout.hitTest(layout.zoomInButton().centerX(), layout.zoomInButton().centerY(), false, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.CENTER,
                    layout.hitTest(layout.centerButton().centerX(), layout.centerButton().centerY(), false, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.RESET,
                    layout.hitTest(layout.resetButton().centerX(), layout.resetButton().centerY(), false, false).kind(),
                    label);
            assertEquals(HudHitResult.Kind.VANILLA_UI,
                    layout.hitTest(layout.vanillaToggleButton().centerX(), layout.vanillaToggleButton().centerY(), false, false).kind(),
                    label);

            // Reset modal buttons are disjoint and capture clicks exclusively while open.
            UiRect yesBtn = layout.resetModal().confirmYesButton();
            UiRect cancelBtn = layout.resetModal().confirmCancelButton();
            assertFalse(yesBtn.intersects(cancelBtn), label);
            assertEquals(HudHitResult.Kind.RESET_CONFIRM_YES,
                    layout.hitTest(yesBtn.centerX(), yesBtn.centerY(), false, true).kind(), label);
            assertEquals(HudHitResult.Kind.RESET_CONFIRM_CANCEL,
                    layout.hitTest(cancelBtn.centerX(), cancelBtn.centerY(), false, true).kind(), label);
            assertEquals(HudHitResult.Kind.RESET_MODAL_BACKDROP,
                    layout.hitTest(0, 0, false, true).kind(), label);
        }

        // Verify responsive 2-column wrapping activates at 1280x720 GUI scale 4 (320x180).
        HudLayout scale4 = HudLayout.solve(320, 180, meta);
        assertEquals(HudLayout.Density.COMPACT, scale4.density());
        assertEquals(2, scale4.branchColumns(), "High-GUI-scale compact viewport must wrap branch pills to 2 columns");
        assertFalse(scale4.hasAnyOverlap());
        assertTrue(scale4.allWithinBounds());
    }

    // -------------------------------------------------------------------------
    // Search & Branch Filtering (Snapshot + Controller)
    // -------------------------------------------------------------------------

    @Test
    void searchAndBranchFilteringMatchExpectedConstellationSubsets() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();
        MockPuffishUiAdapter adapter = MockPuffishUiAdapter.demo(meta);
        SkillsStateSnapshot snapshot = adapter.readSnapshot(meta);

        // No filter -> all 151 nodes.
        assertEquals(151, snapshot.filterNodes(meta, "", "").size());
        assertEquals(151, snapshot.filterNodes(meta, null, "all").size());

        // Single branch without bridges -> 14 nodes; with connected bridges -> 16 nodes.
        for (BranchMeta branch : meta.branches()) {
            List<NodeMeta> pureBranch = snapshot.filterNodes(meta, "", branch.id(), false, null);
            List<NodeMeta> withBridges = snapshot.filterNodes(meta, "", branch.id(), true, null);
            assertEquals(14, pureBranch.size(), "Pure branch count for " + branch.id());
            assertEquals(16, withBridges.size(), "Branch + 2 adjacent bridges count for " + branch.id());
        }

        // Hemisphere group filters: 5 branches * 14 nodes = 70 nodes each.
        assertEquals(70, snapshot.filterNodes(meta, "", "combat", false, null).size());
        assertEquals(70, snapshot.filterNodes(meta, "", "industry", false, null).size());

        // Multi-token AND search + branch scoping.
        List<NodeMeta> engineerKeystones = snapshot.filterNodes(meta, "keystone", "engineer", false, null);
        assertEquals(2, engineerKeystones.size());
        for (NodeMeta ks : engineerKeystones) {
            assertEquals("engineer", ks.branch());
            assertTrue(ks.isKeystone());
        }

        // Constellation name search ("Machina" -> engineer branch) + custom localized text provider.
        List<NodeMeta> machina = snapshot.filterNodes(meta, "machina", "", false, null);
        assertEquals(14, machina.size());
        List<NodeMeta> localizedMatch = snapshot.filterNodes(
                meta,
                "forgia runica",
                "",
                false,
                n -> "artisan_t2_runic_anvil".equals(n.id()) ? "Forgia Runica" : "");
        assertEquals(1, localizedMatch.size());
        assertEquals("artisan_t2_runic_anvil", localizedMatch.get(0).id());

        // Controller live search cycling (Enter / Shift+Enter) wraps cleanly across all matches.
        SkillsScreenController controller = new SkillsScreenController(meta, adapter);
        controller.onViewportChanged(640, 360);
        controller.refreshSnapshot(1_000L);
        controller.setSearchQuery("keystone");
        assertTrue(controller.hasSearchQuery());
        assertEquals(20, controller.searchMatchCount(), "All 20 keystones must match 'keystone'");
        assertEquals(0, controller.searchMatchIndex());
        String firstMatchId = controller.focusedNodeId();
        assertNotNull(firstMatchId);

        NodeMeta second = controller.cycleSearchMatch(false);
        assertNotNull(second);
        assertEquals(1, controller.searchMatchIndex());
        assertNotEquals(firstMatchId, second.id());

        NodeMeta wrappedBack = controller.cycleSearchMatch(true);
        assertEquals(firstMatchId, wrappedBack.id());
        assertEquals(0, controller.searchMatchIndex());

        NodeMeta wrappedEnd = controller.cycleSearchMatch(true);
        assertEquals(19, controller.searchMatchIndex());
        assertEquals(controller.searchMatches().get(19).id(), wrappedEnd.id());

        // Branch pill toggle: select -> active; re-select same branch -> resets to All.
        controller.clearSearch();
        controller.selectBranchFilter("vanguard");
        assertEquals("vanguard", controller.activeBranchFilter());
        assertEquals(16, controller.matchedNodeIds().size());
        controller.selectBranchFilter("vanguard");
        assertEquals("", controller.activeBranchFilter());
        assertFalse(controller.hasBranchFilter());
    }

    // -------------------------------------------------------------------------
    // Keyboard Navigation Math, Unlock Cues, Escape Cascade & Reset Guard
    // -------------------------------------------------------------------------

    @Test
    void directionalAndTabKeyboardNavigationWorkAcrossRealConstellation() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();
        MockPuffishUiAdapter adapter = MockPuffishUiAdapter.fresh(meta, 5);
        List<SoundCue> cues = new ArrayList<>();

        SkillsScreenController controller = new SkillsScreenController(meta, adapter);
        controller.setSoundListener(cues::add);
        controller.onViewportChanged(640, 360);
        controller.refreshSnapshot(1_000L);

        // Initial focus lands on origin_nexus at (0, 0).
        NodeMeta origin = meta.nodeOrNull("origin_nexus");
        assertNotNull(origin);
        assertEquals("origin_nexus", controller.focusedNodeId());

        // Pure directional selector moves strictly into the requested half-plane in all 4 cardinal directions.
        NodeMeta north = SkillsScreenController.pickNearestInDirection(meta, origin, 0, -1, meta.nodeList());
        NodeMeta south = SkillsScreenController.pickNearestInDirection(meta, origin, 0, 1, meta.nodeList());
        NodeMeta east = SkillsScreenController.pickNearestInDirection(meta, origin, 1, 0, meta.nodeList());
        NodeMeta west = SkillsScreenController.pickNearestInDirection(meta, origin, -1, 0, meta.nodeList());

        assertNotNull(north);
        assertNotNull(south);
        assertNotNull(east);
        assertNotNull(west);
        assertTrue(north.y() < origin.y(), "Up navigation must decrease Y, got " + north);
        assertTrue(south.y() > origin.y(), "Down navigation must increase Y, got " + south);
        assertTrue(east.x() > origin.x(), "Right navigation must increase X, got " + east);
        assertTrue(west.x() < origin.x(), "Left navigation must decrease X, got " + west);

        // From origin_nexus, all 4 cardinal moves should pick directly adjacent depth-1 entry nodes.
        assertEquals(1, north.depth());
        assertEquals(1, south.depth());
        assertEquals(1, east.depth());
        assertEquals(1, west.depth());

        // Controller navigateDirection moves focus + emits FOCUS_STEP.
        NodeMeta movedEast = controller.navigateDirection(1, 0);
        assertEquals(east.id(), movedEast.id());
        assertEquals(east.id(), controller.focusedNodeId());
        assertTrue(cues.contains(SoundCue.FOCUS_STEP));

        // Tab cycling prioritizes AFFORDABLE nodes: initially only origin_nexus is affordable.
        List<NodeMeta> initialTabPool = controller.buildTabCycleCandidates();
        assertEquals(1, initialTabPool.size());
        assertEquals("origin_nexus", initialTabPool.get(0).id());

        NodeMeta tabTarget = controller.cycleFocusTab(false);
        assertEquals("origin_nexus", tabTarget.id());

        // Enter/Space activates focused affordable node -> unlocks origin_nexus + fires shockwave & chime!
        assertTrue(controller.activateFocusedNode(1_200L));
        assertTrue(controller.snapshot().isUnlocked("origin_nexus"));
        assertTrue(controller.pulses().hasActiveEffects(), "Unlock must spawn shockwave/sparks/edge surges");
        assertTrue(cues.contains(SoundCue.UNLOCK_NEXUS));

        // After unlocking origin_nexus, Tab cycle should now offer all 10 branch entry nodes (all AFFORDABLE).
        List<NodeMeta> afterNexusTabPool = controller.buildTabCycleCandidates();
        assertEquals(10, afterNexusTabPool.size());
        Set<String> visitedByTab = new HashSet<>();
        for (int i = 0; i < 10; i++) {
            NodeMeta stepped = controller.cycleFocusTab(false);
            assertNotNull(stepped);
            assertEquals(SkillNodeState.AFFORDABLE, controller.snapshot().stateOf(stepped.id()));
            visitedByTab.add(stepped.id());
        }
        assertEquals(10, visitedByTab.size(), "Tab must visit every affordable entry node cleanly");

        // Unlock one minor node via keyboard -> unlocks + emits UNLOCK_MINOR.
        assertTrue(controller.activateFocusedNode(1_500L));
        assertTrue(cues.contains(SoundCue.UNLOCK_MINOR));
        assertEquals(1, controller.snapshot().spentPoints());
    }

    @Test
    void resetRequiresConfirmationModalAndEscapeCascadesCleanly() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();
        MockPuffishUiAdapter adapter = MockPuffishUiAdapter.demo(meta);
        SkillsScreenController controller = new SkillsScreenController(meta, adapter);
        controller.onViewportChanged(640, 360);
        controller.refreshSnapshot(1_000L);

        int initialSpent = controller.snapshot().spentPoints();
        assertTrue(initialSpent > 0);
        assertTrue(controller.snapshot().canReset());

        // Confirming reset while modal is closed must do nothing!
        assertFalse(controller.confirmReset(1_100L));
        assertEquals(initialSpent, controller.snapshot().spentPoints());

        // Requesting reset opens modal WITHOUT resetting yet.
        assertTrue(controller.requestOpenResetConfirm());
        assertTrue(controller.isResetConfirmOpen());
        assertEquals(initialSpent, controller.snapshot().spentPoints());

        // Escape cascade step 1: closes modal (returns true -> screen stays open).
        assertTrue(controller.handleEscape());
        assertFalse(controller.isResetConfirmOpen());
        assertEquals(initialSpent, controller.snapshot().spentPoints());

        // Escape cascade step 2: clears search & unfocuses (returns true -> screen stays open).
        controller.setSearchFocused(true);
        controller.setSearchQuery("miner");
        assertTrue(controller.handleEscape());
        assertFalse(controller.hasSearchQuery());
        assertFalse(controller.isSearchFocused());

        // Escape cascade step 3: nothing open -> returns false so screen closes.
        assertFalse(controller.handleEscape());

        // Now open modal and explicitly confirm -> executes reset cleanly.
        assertTrue(controller.requestOpenResetConfirm());
        assertTrue(controller.confirmReset(1_300L));
        assertFalse(controller.isResetConfirmOpen());
        assertEquals(0, controller.snapshot().spentPoints());
        assertEquals(0, controller.snapshot().totalUnlockedCount());

        // Periodic refresh throttles to <= 4 Hz (PERIODIC_REFRESH_INTERVAL_MS == 250L).
        assertFalse(controller.maybePeriodicRefresh(1_400L), "Refresh within 250 ms must be throttled");
        assertTrue(controller.maybePeriodicRefresh(1_550L), "Refresh at >= 250 ms must proceed");
    }
}
