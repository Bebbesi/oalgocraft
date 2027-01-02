package com.oalgocraft.client.skills;

import com.oalgocraft.client.skills.anim.EnergyPulseSystem;
import com.oalgocraft.client.skills.anim.NodeGlowClock;
import com.oalgocraft.client.skills.anim.SpringCamera;
import com.oalgocraft.client.skills.anim.StarfieldParallax;
import com.oalgocraft.client.skills.hud.HudHitResult;
import com.oalgocraft.client.skills.hud.HudLayout;
import com.oalgocraft.client.skills.hud.HudRenderState;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.CanvasBounds;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.EdgeMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.PuffishUiAdapter;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillTier;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.skills.model.TierMeta;
import com.oalgocraft.client.skills.render.CanvasRenderContext;
import com.oalgocraft.client.ui.UiRect;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.Function;

/**
 * Pure-Java state and interaction controller for {@link OalgoSkillsScreen}.
 *
 * <p>Coordinates {@link SpringCamera}, {@link StarfieldParallax}, {@link EnergyPulseSystem},
 * {@link NodeGlowClock}, {@link HudLayout}, search filtering/cycling, directional keyboard
 * navigation, Tab cycling, click-on-affordable / double-click unlocking, reset confirmation,
 * and throttled ({@code <= 4 Hz}) snapshot syncing.
 *
 * <p>Contains ZERO Minecraft, OpenGL, GLFW, or Puffish compile dependencies so all navigation,
 * filtering, camera-framing, and interaction state machines can be unit-tested headlessly.
 */
public final class SkillsScreenController {
    /** Periodic snapshot refresh floor: 250 ms = 4 Hz max. */
    public static final long PERIODIC_REFRESH_INTERVAL_MS = 250L;
    public static final double DRAG_THRESHOLD_PX = 4.0;
    public static final long DOUBLE_CLICK_WINDOW_MS = 380L;
    public static final long UNLOCK_DEBOUNCE_MS = 250L;
    public static final long CELEBRATION_DEDUPE_MS = 2500L;
    public static final int MAX_SEARCH_LENGTH = 48;

    private static final float MIN_FRAME_SCREEN_PX = 8.0f;
    private static final float MIN_HIT_RADIUS_PX = 10.0f;
    private static final double MIN_DIRECTIONAL_COSINE = 0.35;
    private static final double FIT_ZOOM_FLOOR = 0.35;
    private static final double FIT_ZOOM_CAP = 2.6;
    private static final double BRANCH_ZOOM_FLOOR = 0.72;
    private static final double BRANCH_ZOOM_CAP = 1.45;
    private static final double NODE_READABLE_ZOOM = 0.90;
    private static final float TWO_PI = (float) (Math.PI * 2.0);

    /** Logical sound cue emitted on user interactions and skill unlocks. */
    public enum SoundCue {
        NONE,
        UI_CLICK,
        BRANCH_JUMP,
        FOCUS_STEP,
        BLOCKED,
        UNLOCK_NEXUS,
        UNLOCK_MINOR,
        UNLOCK_NOTABLE,
        UNLOCK_BRIDGE,
        UNLOCK_KEYSTONE,
        RESET_CONFIRMED
    }

    private final ConstellationMeta meta;
    private PuffishUiAdapter adapter;
    private final Function<NodeMeta, String> extraSearchTextProvider;

    private final SpringCamera camera;
    private final StarfieldParallax starfield;
    private final EnergyPulseSystem pulses;
    private final NodeGlowClock clock;

    private final Set<String> knownUnlockedIds = new LinkedHashSet<>();
    private final Map<String, Long> recentlyCelebratedMs = new HashMap<>();

    private Consumer<SoundCue> soundListener;

    private SkillsStateSnapshot snapshot = SkillsStateSnapshot.EMPTY;
    private HudLayout layout;
    private int viewportWidth;
    private int viewportHeight;
    private boolean initialFitApplied;
    private boolean initialSnapshotCaptured;
    private boolean vanillaFallbackAvailable;
    private boolean reducedMotion;

    private String activeBranchFilter = "";
    private String searchQuery = "";
    private boolean searchFocused;
    private List<NodeMeta> searchMatches = List.of();
    private Set<String> matchedNodeIds = Set.of();
    private int searchMatchIndex = -1;

    private String hoveredNodeId;
    private String focusedNodeId;
    private String selectedNodeId;
    private boolean showTooltipForFocused;
    private boolean resetConfirmOpen;

    private boolean pointerDownOnCanvas;
    private boolean draggingCanvas;
    private double pressScreenX;
    private double pressScreenY;
    private double lastDragScreenX;
    private double lastDragScreenY;
    private String pressedNodeId;
    private String lastClickedNodeId;
    private long lastClickTimeMs;

    private String pendingUnlockNodeId;
    private long pendingUnlockTimeMs;
    private long lastRefreshMs;
    private int postActionFastRefreshTicks;

    public SkillsScreenController(ConstellationMeta meta, PuffishUiAdapter adapter) {
        this(meta, adapter, true, null);
    }

    public SkillsScreenController(
            ConstellationMeta meta,
            PuffishUiAdapter adapter,
            boolean vanillaFallbackAvailable,
            Function<NodeMeta, String> extraSearchTextProvider) {
        this.meta = meta == null ? ConstellationMeta.EMPTY : meta;
        this.adapter = adapter;
        this.vanillaFallbackAvailable = vanillaFallbackAvailable;
        this.extraSearchTextProvider = extraSearchTextProvider;

        this.camera = new SpringCamera(
                this.meta.canvas().centerX(),
                this.meta.canvas().centerY(),
                this.meta.canvas().defaultZoom());
        this.starfield = new StarfieldParallax();
        this.pulses = new EnergyPulseSystem();
        this.clock = new NodeGlowClock();

        configureCameraFromMeta();
        syncStarfieldFromMeta();
        this.layout = HudLayout.solve(640, 360, this.meta);
    }

    public void setSoundListener(Consumer<SoundCue> soundListener) {
        this.soundListener = soundListener;
    }

    public void setReducedMotion(boolean reducedMotion) {
        this.reducedMotion = reducedMotion;
        this.camera.setReducedMotion(reducedMotion);
        this.starfield.setReducedMotion(reducedMotion);
        this.pulses.setReducedMotion(reducedMotion);
        this.clock.setReducedMotion(reducedMotion);
    }

    public boolean isReducedMotion() {
        return reducedMotion;
    }

    public void setVanillaFallbackAvailable(boolean available) {
        this.vanillaFallbackAvailable = available;
    }

    public boolean isVanillaFallbackAvailable() {
        return vanillaFallbackAvailable;
    }

    // ---- Component Accessors ----

    public ConstellationMeta meta() {
        return meta;
    }

    public SkillsStateSnapshot snapshot() {
        return snapshot;
    }

    public SpringCamera camera() {
        return camera;
    }

    public StarfieldParallax starfield() {
        return starfield;
    }

    public EnergyPulseSystem pulses() {
        return pulses;
    }

    public NodeGlowClock clock() {
        return clock;
    }

    public HudLayout layout() {
        return layout;
    }

    public int viewportWidth() {
        return viewportWidth;
    }

    public int viewportHeight() {
        return viewportHeight;
    }

    // ---- Lifecycle & Refresh ----

    /** Updates layout and camera bounds for a new GUI-scaled viewport size. */
    public void onViewportChanged(int width, int height) {
        if (width <= 0 || height <= 0) {
            return;
        }
        boolean sizeChanged = (width != this.viewportWidth || height != this.viewportHeight);
        this.viewportWidth = width;
        this.viewportHeight = height;
        if (sizeChanged || this.layout == null) {
            this.layout = HudLayout.solve(width, height, meta);
        }
        if (!initialFitApplied) {
            initialFitApplied = true;
            fitWholeAstrolabe(true);
            if (focusedNodeId == null && meta.nodeOrNull("origin_nexus") != null) {
                focusedNodeId = "origin_nexus";
                clock.setFocusedNode(focusedNodeId);
            }
            showTooltipForFocused = false;
        }
    }

    /** Advances all animation systems by {@code dtSeconds} (clamped internally to {@code <= 0.05s}). */
    public void stepAnimation(double dtSeconds) {
        camera.step(dtSeconds);
        starfield.update(dtSeconds);
        pulses.update(dtSeconds);
        clock.update(dtSeconds);
    }

    /** Called at 20 Hz from {@code Screen.tick()}; enforces {@code <= 4 Hz} periodic snapshot polling. */
    public void onClientTick(long nowMs) {
        if (postActionFastRefreshTicks > 0) {
            postActionFastRefreshTicks--;
            if (nowMs - lastRefreshMs >= 80L) {
                refreshSnapshot(nowMs);
                return;
            }
        }
        maybePeriodicRefresh(nowMs);
    }

    /** Refreshes the snapshot only when at least {@link #PERIODIC_REFRESH_INTERVAL_MS} has elapsed. */
    public boolean maybePeriodicRefresh(long nowMs) {
        if (nowMs - lastRefreshMs < PERIODIC_REFRESH_INTERVAL_MS) {
            return false;
        }
        refreshSnapshot(nowMs);
        return true;
    }

    /** Reads a fresh immutable snapshot and fires unlock visuals for any newly unlocked nodes. */
    public void refreshSnapshot() {
        refreshSnapshot(System.currentTimeMillis());
    }

    /** Reads a fresh immutable snapshot using an explicit monotonic/wall clock timestamp. */
    public void refreshSnapshot(long nowMs) {
        lastRefreshMs = nowMs;
        PuffishUiAdapter currentAdapter = this.adapter;
        SkillsStateSnapshot next = (currentAdapter != null)
                ? currentAdapter.readSnapshot(meta)
                : SkillsStateSnapshot.EMPTY;
        if (next == null) {
            next = SkillsStateSnapshot.EMPTY;
        }

        pruneExpiredCelebrations(nowMs);

        if (initialSnapshotCaptured) {
            for (Map.Entry<String, SkillNodeState> entry : next.nodeStates().entrySet()) {
                if (entry.getValue() == SkillNodeState.UNLOCKED) {
                    String id = entry.getKey();
                    if (!knownUnlockedIds.contains(id) && !recentlyCelebratedMs.containsKey(id)) {
                        NodeMeta unlockedNode = meta.nodeOrNull(id);
                        if (unlockedNode != null) {
                            celebrateUnlock(unlockedNode, nowMs);
                        }
                    }
                }
            }
        }

        knownUnlockedIds.clear();
        for (Map.Entry<String, SkillNodeState> entry : next.nodeStates().entrySet()) {
            if (entry.getValue() == SkillNodeState.UNLOCKED) {
                knownUnlockedIds.add(entry.getKey());
            }
        }

        if (pendingUnlockNodeId != null
                && (knownUnlockedIds.contains(pendingUnlockNodeId)
                        || (nowMs - pendingUnlockTimeMs) >= UNLOCK_DEBOUNCE_MS)) {
            pendingUnlockNodeId = null;
        }

        this.snapshot = next;
        this.initialSnapshotCaptured = true;
        this.clock.setTargetXpProgress(next.isMaxLevel() ? 1.0f : next.xpProgress());
        recomputeFilterMatches(false);
    }

    /** Releases transient runtime references cleanly on {@code Screen.removed()}. */
    public void dispose() {
        this.adapter = null;
        this.soundListener = null;
        this.pulses.clear();
        this.knownUnlockedIds.clear();
        this.recentlyCelebratedMs.clear();
        this.hoveredNodeId = null;
        this.pressedNodeId = null;
        this.lastClickedNodeId = null;
        this.pendingUnlockNodeId = null;
        this.pointerDownOnCanvas = false;
        this.draggingCanvas = false;
        this.resetConfirmOpen = false;
        this.searchFocused = false;
        this.clock.setHoveredNode(null);
        this.clock.setFocusedNode(null);
        this.clock.setTooltipVisible(false);
    }

    // ---- Camera Framing & Branch Selection ----

    /** Smoothly (or immediately when {@code snap} is true) frames the entire astrolabe inside safe canvas bounds. */
    public void fitWholeAstrolabe(boolean snap) {
        CanvasBounds bounds = meta.bounds();
        double minX;
        double maxX;
        double minY;
        double maxY;
        if (bounds == null || bounds.isEmpty()) {
            minX = SpringCamera.DEFAULT_WORLD_MIN_X;
            maxX = SpringCamera.DEFAULT_WORLD_MAX_X;
            minY = SpringCamera.DEFAULT_WORLD_MIN_Y;
            maxY = SpringCamera.DEFAULT_WORLD_MAX_Y;
        } else {
            double nodeMargin = 42.0;
            minX = bounds.minX() - nodeMargin;
            maxX = bounds.maxX() + nodeMargin;
            minY = bounds.minY() - nodeMargin;
            maxY = bounds.maxY() + nodeMargin;
        }
        double pad = safePaddingForDensity();
        fitWorldBoundsInSafeArea(minX, minY, maxX, maxY, FIT_ZOOM_FLOOR, 1.15, pad, snap);
    }

    /** Selects a branch filter pill (or resets to {@code All} when empty/already active) and glides camera smoothly. */
    public void selectBranchFilter(String branchId) {
        String normalized = normalizeBranch(branchId);
        if (normalized.isEmpty() || normalized.equals(activeBranchFilter)) {
            activeBranchFilter = "";
            recomputeFilterMatches(false);
            fitWholeAstrolabe(false);
            emitSound(SoundCue.BRANCH_JUMP);
            return;
        }

        activeBranchFilter = normalized;
        recomputeFilterMatches(false);
        focusBranchConstellation(normalized);
        emitSound(SoundCue.BRANCH_JUMP);
    }

    /** Smoothly frames the constellation nodes of {@code branchId} inside the safe canvas region. */
    public void focusBranchConstellation(String branchId) {
        List<NodeMeta> nodes = meta.nodesForBranchIncludingBridges(branchId);
        if (nodes.isEmpty()) {
            double cx = meta.branchCenterX(branchId);
            double cy = meta.branchCenterY(branchId);
            focusWorldInSafeCenter(cx, cy, 1.0, false);
            return;
        }
        double minX = Double.POSITIVE_INFINITY;
        double maxX = Double.NEGATIVE_INFINITY;
        double minY = Double.POSITIVE_INFINITY;
        double maxY = Double.NEGATIVE_INFINITY;
        for (NodeMeta node : nodes) {
            minX = Math.min(minX, node.x());
            maxX = Math.max(maxX, node.x());
            minY = Math.min(minY, node.y());
            maxY = Math.max(maxY, node.y());
        }
        double nodeMargin = 44.0;
        double pad = safePaddingForDensity() + 8.0;
        fitWorldBoundsInSafeArea(
                minX - nodeMargin,
                minY - nodeMargin,
                maxX + nodeMargin,
                maxY + nodeMargin,
                BRANCH_ZOOM_FLOOR,
                BRANCH_ZOOM_CAP,
                pad,
                false);
    }

    /** Smoothly glides camera to keep {@code node} centered in the safe canvas area and focuses it. */
    public void focusNodeSmooth(NodeMeta node, boolean ensureReadableZoom) {
        if (node == null) {
            return;
        }
        this.focusedNodeId = node.id();
        this.selectedNodeId = node.id();
        this.showTooltipForFocused = true;
        this.clock.setFocusedNode(node.id());

        double desiredZoom = camera.getTargetZoom();
        if (ensureReadableZoom && desiredZoom < NODE_READABLE_ZOOM) {
            desiredZoom = NODE_READABLE_ZOOM;
        }
        focusWorldInSafeCenter(node.x(), node.y(), desiredZoom, false);
    }

    /** Zooms in/out around the center of the HUD-free safe canvas area. */
    public void zoomStepAroundSafeCenter(double notches) {
        if (viewportWidth <= 0 || viewportHeight <= 0 || !Double.isFinite(notches) || notches == 0.0) {
            return;
        }
        UiRect safe = effectiveSafeArea();
        camera.zoomAt(safe.centerX(), safe.centerY(), notches, viewportWidth, viewportHeight);
    }

    /** Resets camera target zoom smoothly to 100% ({@code 1.0}). */
    public void resetZoomTo100() {
        camera.setTargetZoom(1.0);
    }

    // ---- Search & Live Filtering ----

    public String searchQuery() {
        return searchQuery;
    }

    public boolean hasSearchQuery() {
        return !searchQuery.isEmpty();
    }

    public boolean isSearchFocused() {
        return searchFocused;
    }

    public void setSearchFocused(boolean focused) {
        this.searchFocused = focused;
    }

    public String activeBranchFilter() {
        return activeBranchFilter;
    }

    public boolean hasBranchFilter() {
        return !activeBranchFilter.isEmpty();
    }

    public boolean isFilterActive() {
        return hasSearchQuery() || hasBranchFilter();
    }

    public List<NodeMeta> searchMatches() {
        return searchMatches;
    }

    public Set<String> matchedNodeIds() {
        return matchedNodeIds;
    }

    public int searchMatchCount() {
        return hasSearchQuery() ? searchMatches.size() : -1;
    }

    public int searchMatchIndex() {
        return searchMatchIndex;
    }

    public void setSearchQuery(String query) {
        String sanitized = sanitizeSearch(query);
        if (sanitized.equals(this.searchQuery)) {
            return;
        }
        this.searchQuery = sanitized;
        recomputeFilterMatches(true);
    }

    public void appendSearchText(String text) {
        if (text == null || text.isEmpty() || searchQuery.length() >= MAX_SEARCH_LENGTH) {
            return;
        }
        int remaining = MAX_SEARCH_LENGTH - searchQuery.length();
        String add = text.length() > remaining ? text.substring(0, remaining) : text;
        setSearchQuery(searchQuery + add);
    }

    public void backspaceSearch(boolean wholeWord) {
        if (searchQuery.isEmpty()) {
            return;
        }
        if (wholeWord) {
            int idx = searchQuery.length();
            while (idx > 0 && Character.isWhitespace(searchQuery.charAt(idx - 1))) {
                idx--;
            }
            while (idx > 0 && !Character.isWhitespace(searchQuery.charAt(idx - 1))) {
                idx--;
            }
            setSearchQuery(searchQuery.substring(0, idx));
            return;
        }
        int prevIndex = searchQuery.offsetByCodePoints(searchQuery.length(), -1);
        setSearchQuery(searchQuery.substring(0, prevIndex));
    }

    public void clearSearch() {
        if (searchQuery.isEmpty()) {
            return;
        }
        searchQuery = "";
        searchMatchIndex = -1;
        recomputeFilterMatches(false);
    }

    /** Cycles through live search matches (Enter = next, Shift+Enter = previous) and focuses the match. */
    public NodeMeta cycleSearchMatch(boolean backward) {
        if (!hasSearchQuery() || searchMatches.isEmpty()) {
            emitSound(SoundCue.BLOCKED);
            return null;
        }
        int size = searchMatches.size();
        int nextIdx;
        if (searchMatchIndex < 0 || searchMatchIndex >= size) {
            nextIdx = backward ? size - 1 : 0;
        } else {
            nextIdx = backward ? (searchMatchIndex - 1 + size) % size : (searchMatchIndex + 1) % size;
        }
        searchMatchIndex = nextIdx;
        NodeMeta match = searchMatches.get(nextIdx);
        focusNodeSmooth(match, true);
        emitSound(SoundCue.FOCUS_STEP);
        return match;
    }

    // ---- Keyboard Navigation (Arrows/WASD + Tab/Shift+Tab + Enter/Space + Esc) ----

    /**
     * Jumps focus to the nearest node in direction {@code (dirX, dirY)} where
     * {@code dirX in {-1,0,1}}, {@code dirY in {-1,0,1}} (Arrow / WASD keys).
     */
    public NodeMeta navigateDirection(int dirX, int dirY) {
        if (meta.isEmpty() || (dirX == 0 && dirY == 0)) {
            return null;
        }
        NodeMeta current = meta.nodeOrNull(focusedNodeId);
        if (current == null) {
            NodeMeta start = pickInitialFocusNode();
            if (start != null) {
                focusNodeSmooth(start, false);
                emitSound(SoundCue.FOCUS_STEP);
            }
            return start;
        }

        List<NodeMeta> preferred = (isFilterActive() && !searchMatches.isEmpty())
                ? searchMatches
                : meta.nodeList();
        NodeMeta next = pickNearestInDirection(meta, current, dirX, dirY, preferred);
        if (next == null && preferred != meta.nodeList()) {
            next = pickNearestInDirection(meta, current, dirX, dirY, meta.nodeList());
        }
        if (next == null) {
            emitSound(SoundCue.BLOCKED);
            return null;
        }
        focusNodeSmooth(next, false);
        emitSound(SoundCue.FOCUS_STEP);
        return next;
    }

    /**
     * Pure geometric directional neighbor selector. Prefers nodes inside a forward cone
     * along {@code (dirX, dirY)}, gently favoring directly connected constellation edges.
     */
    public static NodeMeta pickNearestInDirection(
            ConstellationMeta meta,
            NodeMeta from,
            int dirX,
            int dirY,
            List<NodeMeta> candidates) {
        if (from == null || candidates == null || candidates.isEmpty()) {
            return null;
        }
        double len = Math.hypot(dirX, dirY);
        if (len < 1e-6) {
            return null;
        }
        double ux = dirX / len;
        double uy = dirY / len;
        List<String> adjacent = meta != null ? meta.neighbors(from.id()) : List.of();

        NodeMeta bestInCone = null;
        double bestConeScore = Double.POSITIVE_INFINITY;
        NodeMeta bestWide = null;
        double bestWideScore = Double.POSITIVE_INFINITY;

        for (int i = 0; i < candidates.size(); i++) {
            NodeMeta cand = candidates.get(i);
            if (cand == null || cand.id().equals(from.id())) {
                continue;
            }
            double vx = cand.x() - from.x();
            double vy = cand.y() - from.y();
            double dist = Math.hypot(vx, vy);
            if (dist < 1e-4) {
                continue;
            }
            double proj = vx * ux + vy * uy;
            if (proj <= 1.0) {
                continue;
            }
            double perp = Math.abs(vx * (-uy) + vy * ux);
            double cosAngle = proj / dist;
            double adjFactor = adjacent.contains(cand.id()) ? 0.84 : 1.0;
            double score = (dist + perp * 1.45) * adjFactor;

            if (cosAngle >= MIN_DIRECTIONAL_COSINE) {
                if (score < bestConeScore) {
                    bestConeScore = score;
                    bestInCone = cand;
                }
            } else if (score < bestWideScore) {
                bestWideScore = score;
                bestWide = cand;
            }
        }
        return bestInCone != null ? bestInCone : bestWide;
    }

    /**
     * Cycles focus across search matches (when searching), affordable nodes (priority),
     * frontier available nodes, or visible/filtered nodes ({@code Tab} / {@code Shift+Tab}).
     */
    public NodeMeta cycleFocusTab(boolean backward) {
        List<NodeMeta> pool = buildTabCycleCandidates();
        if (pool.isEmpty()) {
            emitSound(SoundCue.BLOCKED);
            return null;
        }
        int currentIdx = -1;
        if (focusedNodeId != null) {
            for (int i = 0; i < pool.size(); i++) {
                if (pool.get(i).id().equals(focusedNodeId)) {
                    currentIdx = i;
                    break;
                }
            }
        }
        int nextIdx;
        if (currentIdx < 0) {
            nextIdx = backward ? pool.size() - 1 : 0;
        } else {
            nextIdx = backward ? (currentIdx - 1 + pool.size()) % pool.size() : (currentIdx + 1) % pool.size();
        }
        NodeMeta next = pool.get(nextIdx);
        focusNodeSmooth(next, true);
        emitSound(SoundCue.FOCUS_STEP);
        return next;
    }

    /** Builds the ordered candidate list used by {@link #cycleFocusTab(boolean)}. */
    public List<NodeMeta> buildTabCycleCandidates() {
        if (meta.isEmpty()) {
            return List.of();
        }
        if (hasSearchQuery() && !searchMatches.isEmpty()) {
            return searchMatches;
        }

        List<NodeMeta> basePool = (hasBranchFilter() && !searchMatches.isEmpty())
                ? searchMatches
                : meta.nodeList();

        List<NodeMeta> affordable = collectByState(basePool, SkillNodeState.AFFORDABLE);
        if (affordable.isEmpty() && basePool != meta.nodeList()) {
            affordable = collectByState(meta.nodeList(), SkillNodeState.AFFORDABLE);
        }
        if (!affordable.isEmpty()) {
            return sortCycleOrder(affordable);
        }

        List<NodeMeta> available = collectByState(basePool, SkillNodeState.AVAILABLE);
        if (available.isEmpty() && basePool != meta.nodeList()) {
            available = collectByState(meta.nodeList(), SkillNodeState.AVAILABLE);
        }
        if (!available.isEmpty()) {
            return sortCycleOrder(available);
        }

        List<NodeMeta> visible = new ArrayList<>();
        if (viewportWidth > 0 && viewportHeight > 0) {
            for (NodeMeta node : basePool) {
                if (camera.isWorldRectVisible(node.x(), node.y(), 24.0, viewportWidth, viewportHeight)) {
                    visible.add(node);
                }
            }
        }
        return sortCycleOrder(visible.isEmpty() ? basePool : visible);
    }

    /**
     * Activates the currently focused (or hovered) node on {@code Enter} / {@code Space}.
     * Unlocks immediately if affordable; focuses/selects with muted cue otherwise.
     */
    public boolean activateFocusedNode(long nowMs) {
        String targetId = focusedNodeId != null ? focusedNodeId : hoveredNodeId;
        if (targetId == null) {
            NodeMeta start = pickInitialFocusNode();
            if (start != null) {
                focusNodeSmooth(start, true);
                emitSound(SoundCue.FOCUS_STEP);
            }
            return false;
        }
        NodeMeta node = meta.nodeOrNull(targetId);
        if (node == null) {
            return false;
        }
        this.focusedNodeId = node.id();
        this.selectedNodeId = node.id();
        this.showTooltipForFocused = true;
        this.clock.setFocusedNode(node.id());
        return tryUnlockNode(node.id(), nowMs);
    }

    /**
     * Escape key cascade: closes reset confirmation modal -> clears &amp; unfocuses search ->
     * returns {@code false} when the caller should close the screen.
     */
    public boolean handleEscape() {
        if (resetConfirmOpen) {
            cancelResetConfirm();
            return true;
        }
        if (searchFocused || hasSearchQuery()) {
            clearSearch();
            setSearchFocused(false);
            emitSound(SoundCue.UI_CLICK);
            return true;
        }
        return false;
    }

    // ---- Unlock, Shockwaves, Edge Surges & Reset Modal ----

    /**
     * Attempts to unlock {@code nodeId} through {@link PuffishUiAdapter#requestUnlock(String)}.
     * Fires shockwave + spark burst + outward edge surges and tier-escalated chime on success.
     */
    public boolean tryUnlockNode(String nodeId, long nowMs) {
        if (nodeId == null || nodeId.isBlank()) {
            return false;
        }
        NodeMeta node = meta.nodeOrNull(nodeId);
        if (node == null) {
            return false;
        }
        if (!snapshot.canUnlock(nodeId)) {
            emitSound(SoundCue.BLOCKED);
            return false;
        }
        if (nodeId.equals(pendingUnlockNodeId) && (nowMs - pendingUnlockTimeMs) < UNLOCK_DEBOUNCE_MS) {
            return false;
        }
        PuffishUiAdapter currentAdapter = this.adapter;
        if (currentAdapter == null) {
            return false;
        }
        boolean sent = currentAdapter.requestUnlock(nodeId);
        if (!sent) {
            emitSound(SoundCue.BLOCKED);
            return false;
        }

        pendingUnlockNodeId = nodeId;
        pendingUnlockTimeMs = nowMs;
        postActionFastRefreshTicks = 4;
        celebrateUnlock(node, nowMs);
        refreshSnapshot(nowMs);
        return true;
    }

    /** Opens the Reset Confirmation modal (never resets on single click). */
    public boolean requestOpenResetConfirm() {
        setSearchFocused(false);
        if (!snapshot.canReset()) {
            emitSound(SoundCue.BLOCKED);
            return false;
        }
        resetConfirmOpen = true;
        hoveredNodeId = null;
        clock.setHoveredNode(null);
        emitSound(SoundCue.UI_CLICK);
        return true;
    }

    /** Dismisses the Reset Confirmation modal without resetting. */
    public void cancelResetConfirm() {
        if (!resetConfirmOpen) {
            return;
        }
        resetConfirmOpen = false;
        emitSound(SoundCue.UI_CLICK);
    }

    /** Executes reset ONLY when the Reset Confirmation modal is open and {@code snapshot.canReset()}. */
    public boolean confirmReset(long nowMs) {
        if (!resetConfirmOpen) {
            return false;
        }
        resetConfirmOpen = false;
        if (!snapshot.canReset() || adapter == null) {
            emitSound(SoundCue.BLOCKED);
            return false;
        }
        boolean sent = adapter.requestReset();
        if (sent) {
            emitSound(SoundCue.RESET_CONFIRMED);
            pulses.clear();
            recentlyCelebratedMs.clear();
            pendingUnlockNodeId = null;
            postActionFastRefreshTicks = 4;
            refreshSnapshot(nowMs);
        } else {
            emitSound(SoundCue.BLOCKED);
        }
        return sent;
    }

    public boolean isResetConfirmOpen() {
        return resetConfirmOpen;
    }

    /** Switches to Puffish's classic vanilla {@code SkillsScreen} without recursion. */
    public boolean openVanillaFallback() {
        resetConfirmOpen = false;
        setSearchFocused(false);
        if (!vanillaFallbackAvailable || adapter == null) {
            emitSound(SoundCue.BLOCKED);
            return false;
        }
        emitSound(SoundCue.UI_CLICK);
        return adapter.openVanillaFallback();
    }

    // ---- Pointer Interaction Routing ----

    /** Updates the currently hovered constellation node under {@code (mouseX, mouseY)}. */
    public void updateHover(double mouseX, double mouseY) {
        if (resetConfirmOpen
                || draggingCanvas
                || (layout != null && layout.isOverHud(mouseX, mouseY, false))) {
            setHoveredNodeId(null);
            return;
        }
        NodeMeta hit = hitTestNode(meta, camera, mouseX, mouseY, viewportWidth, viewportHeight);
        setHoveredNodeId(hit != null ? hit.id() : null);
    }

    /** Handles mouse button press across HUD controls, modal buttons, and canvas pan/click start. */
    public boolean handleMousePress(
            double mouseX,
            double mouseY,
            boolean isLeft,
            boolean isMiddle,
            boolean isDoubleClick,
            long nowMs) {
        if (!isLeft && !isMiddle) {
            return false;
        }
        HudHitResult hudHit = layout != null
                ? layout.hitTest(mouseX, mouseY, hasSearchQuery(), resetConfirmOpen)
                : HudHitResult.NONE;

        if (resetConfirmOpen) {
            if (!isLeft) {
                return true;
            }
            switch (hudHit.kind()) {
                case RESET_CONFIRM_YES -> confirmReset(nowMs);
                case RESET_CONFIRM_CANCEL, RESET_MODAL_BACKDROP -> cancelResetConfirm();
                default -> cancelResetConfirm();
            }
            return true;
        }

        if (hudHit.blocksCanvas()) {
            if (hudHit.kind() != HudHitResult.Kind.SEARCH_BOX && hudHit.kind() != HudHitResult.Kind.SEARCH_CLEAR) {
                setSearchFocused(false);
            }
            if (!isLeft) {
                return true;
            }
            switch (hudHit.kind()) {
                case SEARCH_BOX -> {
                    setSearchFocused(true);
                    emitSound(SoundCue.UI_CLICK);
                }
                case SEARCH_CLEAR -> {
                    clearSearch();
                    setSearchFocused(true);
                    emitSound(SoundCue.UI_CLICK);
                }
                case FILTER_ALL -> selectBranchFilter("");
                case FILTER_BRANCH -> selectBranchFilter(hudHit.branchId());
                case ZOOM_OUT -> {
                    zoomStepAroundSafeCenter(-1.35);
                    emitSound(SoundCue.UI_CLICK);
                }
                case ZOOM_LABEL -> {
                    resetZoomTo100();
                    emitSound(SoundCue.UI_CLICK);
                }
                case ZOOM_IN -> {
                    zoomStepAroundSafeCenter(1.35);
                    emitSound(SoundCue.UI_CLICK);
                }
                case CENTER -> {
                    fitWholeAstrolabe(false);
                    emitSound(SoundCue.UI_CLICK);
                }
                case RESET -> requestOpenResetConfirm();
                case VANILLA_UI -> openVanillaFallback();
                default -> {
                    // HUD chrome blocker: consume click cleanly without panning canvas behind it.
                }
            }
            return true;
        }

        // Pointer pressed over the constellation canvas.
        setSearchFocused(false);
        pointerDownOnCanvas = true;
        pressScreenX = mouseX;
        pressScreenY = mouseY;
        lastDragScreenX = mouseX;
        lastDragScreenY = mouseY;

        if (isMiddle) {
            draggingCanvas = true;
            pressedNodeId = null;
            showTooltipForFocused = false;
            setHoveredNodeId(null);
            camera.beginDrag();
            return true;
        }

        draggingCanvas = false;
        NodeMeta hitNode = hitTestNode(meta, camera, mouseX, mouseY, viewportWidth, viewportHeight);
        pressedNodeId = hitNode != null ? hitNode.id() : null;
        return true;
    }

    /** Handles pointer drag with deadzone threshold so clicks on nodes never mis-pan or mis-unlock. */
    public boolean handleMouseDrag(double mouseX, double mouseY, double dragX, double dragY, double dtSeconds) {
        if (resetConfirmOpen || !pointerDownOnCanvas) {
            return false;
        }
        if (!draggingCanvas) {
            double moved = Math.hypot(mouseX - pressScreenX, mouseY - pressScreenY);
            if (moved < DRAG_THRESHOLD_PX) {
                return true;
            }
            draggingCanvas = true;
            pressedNodeId = null;
            showTooltipForFocused = false;
            setHoveredNodeId(null);
            camera.beginDrag();
        }
        double dx = mouseX - lastDragScreenX;
        double dy = mouseY - lastDragScreenY;
        if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) {
            dx = dragX;
            dy = dragY;
        }
        lastDragScreenX = mouseX;
        lastDragScreenY = mouseY;
        camera.dragByScreen(dx, dy, dtSeconds);
        return true;
    }

    /** Releases active drag (with smooth inertia) or commits a single/double click on a node. */
    public boolean handleMouseRelease(double mouseX, double mouseY, boolean isLeft, boolean isMiddle, long nowMs) {
        if (!pointerDownOnCanvas) {
            return false;
        }
        pointerDownOnCanvas = false;

        if (draggingCanvas) {
            draggingCanvas = false;
            pressedNodeId = null;
            camera.endDrag();
            return true;
        }

        if (!isLeft || resetConfirmOpen) {
            pressedNodeId = null;
            return false;
        }

        NodeMeta releaseNode = hitTestNode(meta, camera, mouseX, mouseY, viewportWidth, viewportHeight);
        if (releaseNode == null && pressedNodeId != null) {
            NodeMeta candidate = meta.nodeOrNull(pressedNodeId);
            if (candidate != null && isWithinNodeHitRadius(candidate, mouseX, mouseY)) {
                releaseNode = candidate;
            }
        }
        pressedNodeId = null;

        if (releaseNode != null) {
            boolean doubleClick = releaseNode.id().equals(lastClickedNodeId)
                    && (nowMs - lastClickTimeMs) <= DOUBLE_CLICK_WINDOW_MS;
            lastClickedNodeId = releaseNode.id();
            lastClickTimeMs = nowMs;

            this.focusedNodeId = releaseNode.id();
            this.selectedNodeId = releaseNode.id();
            this.showTooltipForFocused = true;
            this.clock.setFocusedNode(releaseNode.id());

            if (snapshot.canUnlock(releaseNode.id())) {
                tryUnlockNode(releaseNode.id(), nowMs);
            } else if (doubleClick) {
                focusNodeSmooth(releaseNode, true);
                emitSound(SoundCue.UI_CLICK);
            } else {
                emitSound(SoundCue.UI_CLICK);
            }
            return true;
        }

        // Clicked empty sky: dismiss focused-node tooltip & selection smoothly.
        this.showTooltipForFocused = false;
        this.selectedNodeId = null;
        this.lastClickedNodeId = null;
        return true;
    }

    /** Cursor-anchored scroll-wheel zoom over the constellation canvas. */
    public boolean handleMouseScroll(double mouseX, double mouseY, double scrollY) {
        if (resetConfirmOpen) {
            return true;
        }
        if (!Double.isFinite(scrollY) || scrollY == 0.0 || viewportWidth <= 0 || viewportHeight <= 0) {
            return false;
        }
        if (layout != null && layout.isOverHud(mouseX, mouseY, false)) {
            return false;
        }
        camera.zoomAt(mouseX, mouseY, scrollY, viewportWidth, viewportHeight);
        return true;
    }

    // ---- Render Context & HUD State Builders ----

    public String hoveredNodeId() {
        return hoveredNodeId;
    }

    public String focusedNodeId() {
        return focusedNodeId;
    }

    public String selectedNodeId() {
        return selectedNodeId;
    }

    public boolean isDraggingCanvas() {
        return draggingCanvas;
    }

    public CanvasRenderContext buildCanvasContext() {
        return CanvasRenderContext.builder(viewportWidth, viewportHeight)
                .hoveredNodeId(hoveredNodeId)
                .focusedNodeId(focusedNodeId)
                .selectedNodeId(selectedNodeId)
                .activeBranchFilter(activeBranchFilter)
                .searchQuery(searchQuery)
                .matchedNodeIds(isFilterActive() ? matchedNodeIds : null)
                .reducedMotion(reducedMotion)
                .build();
    }

    public HudRenderState buildHudRenderState() {
        HudRenderState.Builder builder = HudRenderState.builder()
                .activeBranchFilter(activeBranchFilter)
                .searchQuery(searchQuery)
                .searchFocused(searchFocused)
                .searchMatchCount(searchMatchCount())
                .zoom(camera.getZoom())
                .resetConfirmOpen(resetConfirmOpen)
                .showTooltipForFocused(showTooltipForFocused)
                .reducedMotion(reducedMotion)
                .vanillaFallbackAvailable(vanillaFallbackAvailable);

        NodeMeta hovered = meta.nodeOrNull(hoveredNodeId);
        if (hovered != null && viewportWidth > 0 && viewportHeight > 0) {
            int sx = (int) Math.round(camera.worldToScreenX(hovered.x(), viewportWidth));
            int sy = (int) Math.round(camera.worldToScreenY(hovered.y(), viewportHeight));
            int r = Math.max(8, Math.round(nodeScreenRadius(meta, hovered, camera.getZoom())));
            builder.hoveredNode(hovered.id(), sx, sy, r);
        }

        NodeMeta focused = meta.nodeOrNull(focusedNodeId);
        if (focused != null && viewportWidth > 0 && viewportHeight > 0) {
            int sx = (int) Math.round(camera.worldToScreenX(focused.x(), viewportWidth));
            int sy = (int) Math.round(camera.worldToScreenY(focused.y(), viewportHeight));
            int r = Math.max(8, Math.round(nodeScreenRadius(meta, focused, camera.getZoom())));
            builder.focusedNode(focused.id(), sx, sy, r);
        }

        HudRenderState state = builder.build();
        clock.setTooltipVisible(state.activeTooltipNodeId() != null);
        return state;
    }

    // ---- Pure Node Geometry Helpers (mirrors ConstellationCanvasRenderer without MC imports) ----

    public static float nodeScreenRadius(ConstellationMeta meta, NodeMeta node, double zoom) {
        TierMeta tier = meta != null ? meta.tierMeta(node.tier()) : node.tier().defaultMeta();
        float safeZoom = (float) (Double.isFinite(zoom) && zoom > 0.0 ? zoom : SpringCamera.DEFAULT_ZOOM);
        return Math.max(MIN_FRAME_SCREEN_PX, tier.framePx() * safeZoom) * 0.5f;
    }

    public static NodeMeta hitTestNode(
            ConstellationMeta meta,
            SpringCamera camera,
            double mouseX,
            double mouseY,
            int viewportWidth,
            int viewportHeight) {
        if (meta == null || meta.isEmpty() || camera == null || viewportWidth <= 0 || viewportHeight <= 0) {
            return null;
        }
        if (mouseX < 0 || mouseX > viewportWidth || mouseY < 0 || mouseY > viewportHeight) {
            return null;
        }
        double zoom = camera.getZoom();
        NodeMeta best = null;
        double bestDistSq = Double.MAX_VALUE;
        List<NodeMeta> nodes = meta.nodeList();
        for (int i = 0; i < nodes.size(); i++) {
            NodeMeta node = nodes.get(i);
            double sx = camera.worldToScreenX(node.x(), viewportWidth);
            double sy = camera.worldToScreenY(node.y(), viewportHeight);
            double hitR = Math.max(MIN_HIT_RADIUS_PX, nodeScreenRadius(meta, node, zoom) + 2.5);
            double dx = mouseX - sx;
            double dy = mouseY - sy;
            double distSq = dx * dx + dy * dy;
            if (distSq <= hitR * hitR && distSq < bestDistSq) {
                bestDistSq = distSq;
                best = node;
            }
        }
        return best;
    }

    // ---- Internal Helpers ----

    private void configureCameraFromMeta() {
        CanvasBounds bounds = meta.bounds();
        if (bounds != null && !bounds.isEmpty()) {
            camera.setWorldBounds(
                    bounds.minX(),
                    bounds.minY(),
                    bounds.maxX(),
                    bounds.maxY(),
                    SpringCamera.DEFAULT_MARGIN);
        }
        double minZoom = Math.min(FIT_ZOOM_FLOOR, meta.canvas().minZoom());
        double maxZoom = Math.max(FIT_ZOOM_CAP, meta.canvas().maxZoom());
        camera.setZoomLimits(minZoom, maxZoom);
    }

    private void syncStarfieldFromMeta() {
        List<Integer> rings = meta.canvas().astrolabeRings();
        if (!rings.isEmpty()) {
            float[] radii = new float[rings.size()];
            for (int i = 0; i < rings.size(); i++) {
                radii[i] = rings.get(i);
            }
            starfield.configureRingRadii(radii);
        }
        List<BranchMeta> branches = meta.branches();
        if (!branches.isEmpty()) {
            List<StarfieldParallax.NebulaSpec> specs = new ArrayList<>(branches.size());
            for (int i = 0; i < branches.size(); i++) {
                BranchMeta b = branches.get(i);
                float cx = (float) meta.branchCenterX(b.id());
                float cy = (float) meta.branchCenterY(b.id());
                float phase = i * (TWO_PI / Math.max(1, branches.size()));
                specs.add(new StarfieldParallax.NebulaSpec(
                        b.id(),
                        cx,
                        cy,
                        182.0f,
                        (float) b.angleDeg(),
                        b.accentRgb(),
                        b.nebulaRgb(),
                        phase,
                        0.15f));
            }
            starfield.configureNebulae(specs);
        }
    }

    private void fitWorldBoundsInSafeArea(
            double minX,
            double minY,
            double maxX,
            double maxY,
            double minZoomFloor,
            double maxZoomCap,
            double padding,
            boolean snap) {
        if (viewportWidth <= 0 || viewportHeight <= 0) {
            return;
        }
        UiRect safe = effectiveSafeArea();
        double usableW = Math.max(32.0, safe.width() - 2.0 * padding);
        double usableH = Math.max(32.0, safe.height() - 2.0 * padding);
        double spanW = Math.max(1.0, Math.abs(maxX - minX));
        double spanH = Math.max(1.0, Math.abs(maxY - minY));

        double rawZoom = Math.min(usableW / spanW, usableH / spanH);
        double lo = Math.max(camera.getMinZoom(), minZoomFloor);
        double hi = Math.min(camera.getMaxZoom(), Math.max(lo, maxZoomCap));
        double fitZoom = clamp(rawZoom, lo, hi);

        focusWorldInSafeCenter((minX + maxX) * 0.5, (minY + maxY) * 0.5, fitZoom, snap);
    }

    private void focusWorldInSafeCenter(double worldX, double worldY, double targetZoom, boolean snap) {
        double clampedZoom = clamp(targetZoom, camera.getMinZoom(), camera.getMaxZoom());
        UiRect safe = effectiveSafeArea();
        double offsetX = safe.centerX() - viewportWidth * 0.5;
        double offsetY = safe.centerY() - viewportHeight * 0.5;
        double camX = worldX - offsetX / clampedZoom;
        double camY = worldY - offsetY / clampedZoom;
        camera.focusWorld(camX, camY, clampedZoom);
        if (snap) {
            camera.snapToTarget();
        }
    }

    private UiRect effectiveSafeArea() {
        if (layout != null && !layout.canvasSafeArea().isEmpty()) {
            return layout.canvasSafeArea();
        }
        return new UiRect(0, 0, Math.max(1, viewportWidth), Math.max(1, viewportHeight));
    }

    private double safePaddingForDensity() {
        if (layout == null) {
            return 16.0;
        }
        return switch (layout.density()) {
            case WIDE -> 20.0;
            case MEDIUM -> 12.0;
            case COMPACT -> 6.0;
        };
    }

    private void recomputeFilterMatches(boolean autoFocusFirstMatch) {
        if (!isFilterActive()) {
            this.searchMatches = List.of();
            this.matchedNodeIds = Set.of();
            this.searchMatchIndex = -1;
            return;
        }
        List<NodeMeta> raw = snapshot.filterNodes(
                meta,
                searchQuery,
                activeBranchFilter,
                true,
                extraSearchTextProvider);
        List<NodeMeta> sorted = new ArrayList<>(raw);
        if (hasSearchQuery()) {
            String queryLower = searchQuery.trim().toLowerCase(Locale.ROOT);
            sorted.sort(Comparator
                    .comparingInt((NodeMeta n) -> searchRank(n, queryLower))
                    .thenComparingInt(NodeMeta::depth)
                    .thenComparing(NodeMeta::id));
        } else {
            sorted = sortCycleOrder(sorted);
        }
        Set<String> ids = new LinkedHashSet<>(sorted.size());
        for (NodeMeta node : sorted) {
            ids.add(node.id());
        }
        this.searchMatches = Collections.unmodifiableList(sorted);
        this.matchedNodeIds = Collections.unmodifiableSet(ids);

        if (this.searchMatches.isEmpty()) {
            this.searchMatchIndex = -1;
        } else if (autoFocusFirstMatch && hasSearchQuery()) {
            this.searchMatchIndex = 0;
            focusNodeSmooth(this.searchMatches.get(0), true);
        } else if (searchMatchIndex >= this.searchMatches.size()) {
            this.searchMatchIndex = 0;
        }
    }

    private int searchRank(NodeMeta node, String queryLower) {
        int score = 0;
        String idLower = node.id().toLowerCase(Locale.ROOT);
        if (idLower.equals(queryLower)) {
            score -= 40;
        } else if (idLower.startsWith(queryLower)) {
            score -= 20;
        }
        SkillNodeState state = snapshot.stateOf(node.id());
        if (state == SkillNodeState.AFFORDABLE) {
            score -= 10;
        } else if (state == SkillNodeState.UNLOCKED) {
            score -= 5;
        }
        return score;
    }

    private List<NodeMeta> collectByState(List<NodeMeta> pool, SkillNodeState targetState) {
        List<NodeMeta> out = new ArrayList<>();
        for (int i = 0; i < pool.size(); i++) {
            NodeMeta node = pool.get(i);
            if (snapshot.stateOf(node.id()) == targetState) {
                out.add(node);
            }
        }
        return out;
    }

    private List<NodeMeta> sortCycleOrder(List<NodeMeta> nodes) {
        List<NodeMeta> copy = new ArrayList<>(nodes);
        copy.sort((a, b) -> {
            if (a.isNexus() != b.isNexus()) {
                return a.isNexus() ? -1 : 1;
            }
            int branchCmp = Double.compare(branchOrderAngle(a), branchOrderAngle(b));
            if (branchCmp != 0) {
                return branchCmp;
            }
            int depthCmp = Integer.compare(a.depth(), b.depth());
            if (depthCmp != 0) {
                return depthCmp;
            }
            return a.id().compareTo(b.id());
        });
        return Collections.unmodifiableList(copy);
    }

    private double branchOrderAngle(NodeMeta node) {
        BranchMeta branch = meta.branchOrNull(node.branch());
        if (branch != null) {
            return branch.angleDeg();
        }
        double angle = Math.toDegrees(Math.atan2(node.y(), node.x()));
        return angle < 0.0 ? angle + 360.0 : angle;
    }

    private NodeMeta pickInitialFocusNode() {
        NodeMeta nexus = meta.nodeOrNull("origin_nexus");
        if (nexus != null) {
            return nexus;
        }
        List<NodeMeta> pool = buildTabCycleCandidates();
        return pool.isEmpty() ? (meta.isEmpty() ? null : meta.nodeList().get(0)) : pool.get(0);
    }

    private void celebrateUnlock(NodeMeta node, long nowMs) {
        recentlyCelebratedMs.put(node.id(), nowMs);
        int rgb = resolveBurstRgb(node);
        pulses.triggerUnlockBurst(node.x(), node.y(), rgb, burstTierFor(node.tier()));

        List<EdgeMeta> incident = meta.incidentEdges(node.id());
        for (int i = 0; i < incident.size(); i++) {
            EdgeMeta edge = incident.get(i);
            String otherId = edge.from().equals(node.id()) ? edge.to() : edge.from();
            NodeMeta other = meta.nodeOrNull(otherId);
            if (other != null) {
                pulses.spawnEdgeSurge(
                        node.x(),
                        node.y(),
                        other.x(),
                        other.y(),
                        rgb,
                        edge.isBridgeRing(),
                        0.48f);
            }
        }
        emitSound(unlockCueFor(node.tier()));
    }

    private int resolveBurstRgb(NodeMeta node) {
        BranchMeta branch = meta.branchOrNull(node.branch());
        if (branch != null) {
            return branch.accentRgb();
        }
        return node.accentRgb();
    }

    private static EnergyPulseSystem.BurstTier burstTierFor(SkillTier tier) {
        if (tier == null) {
            return EnergyPulseSystem.BurstTier.MINOR;
        }
        return switch (tier) {
            case NEXUS -> EnergyPulseSystem.BurstTier.NEXUS;
            case MINOR -> EnergyPulseSystem.BurstTier.MINOR;
            case NOTABLE -> EnergyPulseSystem.BurstTier.NOTABLE;
            case BRIDGE -> EnergyPulseSystem.BurstTier.BRIDGE;
            case KEYSTONE -> EnergyPulseSystem.BurstTier.KEYSTONE;
        };
    }

    private static SoundCue unlockCueFor(SkillTier tier) {
        if (tier == null) {
            return SoundCue.UNLOCK_MINOR;
        }
        return switch (tier) {
            case NEXUS -> SoundCue.UNLOCK_NEXUS;
            case MINOR -> SoundCue.UNLOCK_MINOR;
            case NOTABLE -> SoundCue.UNLOCK_NOTABLE;
            case BRIDGE -> SoundCue.UNLOCK_BRIDGE;
            case KEYSTONE -> SoundCue.UNLOCK_KEYSTONE;
        };
    }

    private void pruneExpiredCelebrations(long nowMs) {
        if (recentlyCelebratedMs.isEmpty()) {
            return;
        }
        recentlyCelebratedMs.entrySet().removeIf(e -> (nowMs - e.getValue()) > CELEBRATION_DEDUPE_MS);
    }

    private boolean isWithinNodeHitRadius(NodeMeta node, double mouseX, double mouseY) {
        if (viewportWidth <= 0 || viewportHeight <= 0) {
            return false;
        }
        double sx = camera.worldToScreenX(node.x(), viewportWidth);
        double sy = camera.worldToScreenY(node.y(), viewportHeight);
        double hitR = Math.max(MIN_HIT_RADIUS_PX, nodeScreenRadius(meta, node, camera.getZoom()) + 3.5);
        double dx = mouseX - sx;
        double dy = mouseY - sy;
        return dx * dx + dy * dy <= hitR * hitR;
    }

    private void setHoveredNodeId(String nodeId) {
        this.hoveredNodeId = nodeId;
        this.clock.setHoveredNode(nodeId);
    }

    private void emitSound(SoundCue cue) {
        Consumer<SoundCue> listener = this.soundListener;
        if (listener != null && cue != null && cue != SoundCue.NONE) {
            listener.accept(cue);
        }
    }

    private static String normalizeBranch(String branchId) {
        if (branchId == null) {
            return "";
        }
        String trimmed = branchId.trim().toLowerCase(Locale.ROOT);
        return "all".equals(trimmed) ? "" : trimmed;
    }

    private static String sanitizeSearch(String query) {
        if (query == null || query.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder(Math.min(query.length(), MAX_SEARCH_LENGTH));
        for (int i = 0; i < query.length() && sb.length() < MAX_SEARCH_LENGTH; i++) {
            char c = query.charAt(i);
            if (c >= 0x20 && c != 0x7F) {
                sb.append(c);
            }
        }
        return sb.toString();
    }

    private static double clamp(double value, double lo, double hi) {
        if (!Double.isFinite(value)) {
            return lo;
        }
        return value < lo ? lo : (value > hi ? hi : value);
    }
}
