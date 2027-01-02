package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.ai.CompanionAnimationController;
import com.oalgocraft.mind.companion.ai.CompanionAnimationController.AnimationEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.function.ToIntFunction;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/**
 * Sleek, zero-lag MC 26.4 Companion Selection, Control &amp; 192-Clip Animation Hub.
 *
 * <p>Combines the Companion Control Deck (6 preset cards, voice controls, FBX outfit/GoGoLoco
 * controls, live rotating 3D preview, and Radial Wheel launcher) with a fast, zero-allocation
 * Search &amp; Category Filter browser over all 192 skeletal animations from
 * {@link CompanionAnimationController}. Uses pre-indexed ASCII character bitmasks, reusable
 * primitive filter buffers, cached translated strings, and O(log N) binary-search text truncation
 * for silky-smooth rendering at high FPS.
 */
public final class CompanionHubScreen extends Screen {
    private static final int PANEL_WIDTH = 408;
    private static final int PANEL_HEIGHT_BASE = 266;
    private static final int PANEL_HEIGHT_FBX = 320;
    private static final int PREVIEW_MIN_W = 112;
    private static final int PREVIEW_MAX_W = 142;
    private static final int PREVIEW_GAP = 6;
    private static final int CARD_W = 60;
    private static final int CARD_H = 66;
    private static final int CARD_GAP = 6;
    private static final float GOGOLOCO_HEIGHT_STEP = 0.1f;
    private static final float DEFAULT_PREVIEW_YAW_DEG = 20.0f;
    private static final float AUTO_ROTATE_DEG_PER_SEC = 22.0f;

    private static final int ANIM_ROW_HEIGHT = 19;
    private static final int ANIM_PILL_HEIGHT = 15;
    private static final int ANIM_PILL_GAP = 3;
    private static final int ANIM_SCROLLBAR_W = 6;
    private static final String ELLIPSIS = "...";

    /** Immutable pre-indexed 192-clip search &amp; category index built once at class load. */
    static final AnimationSearchIndex ANIM_INDEX = new AnimationSearchIndex();

    private enum HubTab {
        CONTROLS,
        ANIMATIONS
    }

    private HubTab activeTab = HubTab.CONTROLS;

    private int panelX;
    private int panelY;
    private int panelHeight = PANEL_HEIGHT_BASE;
    private int cardsY;

    // Animation browser viewport geometry
    private int pillBarY;
    private int animListX;
    private int animListY;
    private int animListW;
    private int animListH;
    private int[] pillX = new int[0];
    private int[] pillW = new int[0];
    private int[] quickPillTabIndices = new int[0];

    private final AnimationBrowserModel animModel = new AnimationBrowserModel(ANIM_INDEX);
    private String selectedAnimId = "";
    private int hoveredAnimRow = -1;
    private final String[] cachedRowLabels = new String[ANIM_INDEX.totalCount()];
    private final int[] cachedRowBadgeW = new int[ANIM_INDEX.totalCount()];
    private int cachedRowContentW = -1;

    private boolean previewVisible = false;
    private int previewX;
    private int previewY;
    private int previewWidth;
    private int previewHeight;
    private int vpX;
    private int vpY;
    private int vpW;
    private int vpH;
    private float previewYawDeg = DEFAULT_PREVIEW_YAW_DEG;
    private float previewPitchDeg = 0.0f;
    private boolean draggingPreview = false;
    private boolean autoRotatePreview = true;
    private long lastPreviewFrameMs = 0L;

    private String selectedPreset = "kaira";
    private String selectedSkin = "kaira";
    private String selectedAiMode = "hybrid";
    private boolean fbxAvailable = false;
    private List<String> availableFbxModels = List.of();
    private List<String> availableFbxOutfitSets = List.of();
    private List<String> availableFbxOutfits = List.of();
    private List<String> availableFbxPoses = List.of();
    private String selectedFbxModel = "";
    private int selectedOutfitSetIndex = 0;
    private int selectedOutfitIndex = 0;
    private boolean selectedOutfitOn = true;
    private String selectedFbxPose = "";
    private float selectedHeightOffset = CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET;
    private boolean selectedPoseLock = CompanionProfile.DEFAULT_GOGOLOCO_POSE_LOCK;
    private boolean selectedAutoStand = CompanionProfile.DEFAULT_GOGOLOCO_AUTO_STAND;
    private boolean selectedBargeIn = CompanionProfile.DEFAULT_BARGE_IN_ENABLED;

    // Controls-tab widgets
    private final List<AbstractWidget> controlWidgets = new ArrayList<>(24);
    private EditBox nameBox;
    private Button aiModeBtn;
    private Button skinBtn;
    private Button voiceListenBtn;
    private Button muteMeBtn;
    private Button voiceTestBtn;
    private Button bargeInBtn;
    private Button voiceStopBtn;
    private Button fbxModelBtn;
    private Button fbxOutfitSetBtn;
    private Button fbxOutfitBtn;
    private Button fbxResetOutfitBtn;
    private Button fbxPoseBtn;
    private Button gogoHeightDownBtn;
    private Button gogoHeightResetBtn;
    private Button gogoHeightUpBtn;
    private Button gogoPoseLockBtn;
    private Button gogoAutoStandBtn;

    // Animations-tab widgets
    private final List<AbstractWidget> animWidgets = new ArrayList<>(12);
    private EditBox animSearchBox;
    private Button animCatPrevBtn;
    private Button animCatBtn;
    private Button animCatNextBtn;
    private Button animClearBtn;
    private Button animPlayBtn;
    private Button animStopBtn;
    private Button animDanceBtn;
    private Button animHugBtn;
    private Button animCaressBtn;

    // Shared footer / preview widgets
    private Button hudBtn;
    private Button tabToggleBtn;
    private Button fbxRadialBtn;

    // Render & tick steady-state caches (eliminate per-frame Component/String/JSON allocations)
    private final String[] cachedPresetLabels = new String[CompanionClientBridge.PRESET_IDS.length];
    private final String[] cachedRoleLabels = new String[CompanionClientBridge.PRESET_IDS.length];
    private Component cachedSubtitle;
    private Component cachedPngModeComp;
    private Component cachedLoadingComp;
    private String cachedPngModeStr = "";
    private String cachedDragHintTrunc = "";
    private boolean cachedVoiceAvailInit = false;
    private boolean cachedVoiceAvail = false;
    private String cachedSvcText = "";
    private int cachedSvcWidth = 0;
    private List<CompanionRosterEntry> cachedRosterRef = null;
    private String cachedActiveText = "";
    private int cachedActiveWidth = 0;
    private String cachedRosterSummary = "";
    private final boolean[] cachedPresetActive = new boolean[CompanionClientBridge.PRESET_IDS.length];
    private String cachedFeedbackSource = null;
    private String cachedFeedbackTrunc = "";
    private int cachedFeedbackMaxW = -1;
    private boolean cachedTickVoiceHearingInit = false;
    private boolean cachedTickVoiceHearing = false;
    private boolean cachedTickMutedByMe = false;
    private boolean cachedTickHudVisible = false;

    // Preview panel caches (eliminate per-frame JSON parsing, MD5 UUID, and redundant bridge syncs)
    private String cachedPreviewMenuJson = null;
    private Map<String, Float> cachedPreviewMenuOverrides = Map.of();
    private String cachedFallbackUuidKey = null;
    private UUID cachedFallbackUuid = null;
    private String cachedPreviewNameRaw = null;
    private String cachedPreviewNameTrunc = "";
    private String cachedPreviewModelRaw = null;
    private String cachedPreviewModelTrunc = "";
    private UUID lastPushedPreviewUuid = null;
    private String lastPushedPreviewPose = null;
    private float lastPushedPreviewHeight = Float.NaN;
    private boolean lastPushedPreviewLock = false;

    public CompanionHubScreen() {
        super(Component.translatable("gui.oalgomind.hub.title"));
        this.fbxAvailable = FbxCompanionBridge.isAvailable();
        List<CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
        if (!roster.isEmpty()) {
            CompanionRosterEntry first = roster.get(0);
            this.selectedPreset = CompanionClientBridge.normalizeSkinId(first.skinId());
            this.selectedSkin = CompanionClientBridge.normalizeSkinId(first.skinId());
            this.selectedAiMode = CompanionClientBridge.normalizeAiMode(first.aiMode());
            this.selectedFbxModel = FbxCompanionBridge.resolveEffectiveModel(first.fbxModel());
            this.selectedFbxPose = CompanionProfile.normalizeFbxPose(first.fbxPose());
            CompanionProfile.GoGoLocoState gogo = first.goGoLocoState();
            this.selectedHeightOffset = gogo.heightOffset();
            this.selectedPoseLock = gogo.poseLock();
            this.selectedAutoStand = gogo.autoStand();
            this.selectedBargeIn = first.voiceProfile().bargeInEnabled();
        } else if (this.fbxAvailable) {
            this.selectedFbxModel = FbxCompanionBridge.resolveEffectiveModel("");
        }
    }

    @Override
    protected void init() {
        super.init();
        controlWidgets.clear();
        animWidgets.clear();
        invalidateRenderCaches();

        this.fbxAvailable = FbxCompanionBridge.isAvailable();
        this.panelHeight = this.fbxAvailable ? PANEL_HEIGHT_FBX : PANEL_HEIGHT_BASE;
        this.panelY = Math.max(8, (this.height - this.panelHeight) / 2);

        boolean canShowPreview = this.fbxAvailable
                && FbxCompanionBridge.supportsEntityPreview()
                && this.width >= PANEL_WIDTH + PREVIEW_GAP + PREVIEW_MIN_W + 12;
        if (canShowPreview) {
            this.previewVisible = true;
            this.previewWidth = Math.min(PREVIEW_MAX_W, this.width - PANEL_WIDTH - PREVIEW_GAP - 12);
            int totalW = PANEL_WIDTH + PREVIEW_GAP + this.previewWidth;
            this.panelX = Math.max(6, (this.width - totalW) / 2);
            this.previewX = this.panelX + PANEL_WIDTH + PREVIEW_GAP;
            this.previewY = this.panelY;
            this.previewHeight = this.panelHeight;
            this.vpX = this.previewX + 6;
            this.vpY = this.previewY + 28;
            this.vpW = this.previewWidth - 12;
            this.vpH = Math.max(80, this.previewHeight - 72);
        } else {
            this.previewVisible = false;
            this.panelX = (this.width - PANEL_WIDTH) / 2;
        }
        this.cardsY = this.panelY + 38;
        this.lastPreviewFrameMs = System.currentTimeMillis();

        // Populate static translated label caches once per init()
        this.cachedSubtitle = Component.translatable("gui.oalgomind.hub.subtitle");
        this.cachedPngModeComp = Component.translatable("gui.oalgomind.hub.preview.png_mode");
        this.cachedLoadingComp = Component.translatable("gui.oalgomind.hub.preview.loading");
        this.cachedPngModeStr = this.cachedPngModeComp.getString();
        for (int i = 0; i < CompanionClientBridge.PRESET_IDS.length; i++) {
            String presetId = CompanionClientBridge.PRESET_IDS[i];
            cachedPresetLabels[i] = Component.translatable("gui.oalgomind.hub.preset." + presetId).getString();
            cachedRoleLabels[i] = Component.translatable("gui.oalgomind.hub.role." + presetId).getString();
        }
        if (this.previewVisible) {
            String rawHint = Component.translatable("gui.oalgomind.hub.preview.drag_hint").getString();
            this.cachedDragHintTrunc = truncate(rawHint, this.previewWidth - 10);
        }

        if (this.fbxAvailable) {
            refreshFbxLists();
        }

        int row4Y = panelY + panelHeight - 28;

        // -----------------------------------------------------------------
        // Controls Tab Widgets
        // -----------------------------------------------------------------
        int row1Y = this.cardsY + CARD_H + 10;
        String prevNameVal = (this.nameBox != null && !this.nameBox.getValue().isBlank())
                ? this.nameBox.getValue()
                : CompanionClientBridge.defaultDisplayName(selectedPreset);
        this.nameBox = addControlWidget(new EditBox(this.font, panelX + 12, row1Y, 134, 20,
                Component.translatable("gui.oalgomind.hub.custom_name")));
        this.nameBox.setMaxLength(28);
        this.nameBox.setHint(Component.translatable("gui.oalgomind.hub.custom_name"));
        this.nameBox.setValue(prevNameVal);

        this.skinBtn = addControlWidget(Button.builder(skinLabel(), btn -> {
            selectedSkin = nextSkin(selectedSkin);
            btn.setMessage(skinLabel());
        }).bounds(panelX + 152, row1Y, 118, 20).build());

        this.aiModeBtn = addControlWidget(Button.builder(aiModeLabel(), btn -> {
            selectedAiMode = CompanionClientBridge.nextAiMode(selectedAiMode);
            btn.setMessage(aiModeLabel());
            String target = currentTargetName();
            if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
                CompanionClientBridge.sendMode(target, selectedAiMode);
            }
        }).bounds(panelX + 276, row1Y, 120, 20).build());

        // Row 2: Summon / Dismiss / Teleport / Follow / Stay / Guard
        int row2Y = row1Y + 26;
        int btnW6 = 61;
        int gap = 4;
        int bx = panelX + 12;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.summon"), btn -> {
            String fbxArg = fbxAvailable ? (selectedFbxModel.isEmpty() ? CompanionProfile.FBX_MODEL_NONE : selectedFbxModel) : "";
            CompanionClientBridge.sendSummon(selectedPreset, nameBox.getValue(), selectedSkin, selectedAiMode, fbxArg);
            CompanionClientBridge.setLastFeedback("Summon " + effectiveName());
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.dismiss"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendDismiss(target);
            CompanionClientBridge.setLastFeedback("Dismiss " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.teleport"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.teleport", target);
            CompanionClientBridge.setLastFeedback("Teleport " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.follow"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.follow", target);
            CompanionClientBridge.setLastFeedback("Follow " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.stay"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.stay", target);
            CompanionClientBridge.setLastFeedback("Stay " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.guard"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.guard", target);
            CompanionClientBridge.setLastFeedback("Guard " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());

        // Row 3: Voice Listen ON/OFF | Mute Me | Inspect Crosshair | Area Lag Audit
        int row3Y = row2Y + 26;
        int wHalf = 93;
        int rx = panelX + 12;

        this.voiceListenBtn = addControlWidget(Button.builder(voiceListenLabel(), btn -> {
            boolean next = !CompanionClientBridge.getVoiceStatus().hearingEnabled();
            CompanionClientBridge.sendVoiceListen(next);
            CompanionClientBridge.setLastFeedback(next ? "Voice Listen ON" : "Voice Listen OFF");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        this.muteMeBtn = addControlWidget(Button.builder(muteMeLabel(), btn -> {
            boolean next = !CompanionClientBridge.getVoiceStatus().mutedByMe();
            CompanionClientBridge.sendMuteMe(next);
            CompanionClientBridge.setLastFeedback(next ? "Mic muted for AI" : "Mic unmuted for AI");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.inspect"), btn -> {
            CompanionClientBridge.sendInspectCrosshair();
            CompanionClientBridge.setLastFeedback("Inspecting crosshair");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        addControlWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.audit"), btn -> {
            CompanionClientBridge.sendAreaLagAudit(24);
            CompanionClientBridge.setLastFeedback("Area lag audit requested");
        }).bounds(rx, row3Y, wHalf, 20).build());

        // Row 3v: Per-Companion Voice Test | Barge-In Toggle | Stop Voice
        int row3vY = row3Y + 24;
        int vx = panelX + 12;

        this.voiceTestBtn = addControlWidget(Button.builder(
                Component.translatable("gui.oalgomind.hub.btn.voice_test"),
                btn -> {
                    String target = currentTargetName();
                    CompanionClientBridge.sendVoiceTest(target);
                    CompanionClientBridge.setLastFeedback("Voice test -> " + target);
                }
        ).bounds(vx, row3vY, 124, 20).build());
        vx += 128;

        this.bargeInBtn = addControlWidget(Button.builder(bargeInLabel(), btn -> {
            selectedBargeIn = !selectedBargeIn;
            String target = currentTargetName();
            CompanionClientBridge.sendVoiceBargeIn(target, selectedBargeIn);
            btn.setMessage(bargeInLabel());
            CompanionClientBridge.setLastFeedback("Barge-In " + (selectedBargeIn ? "ON" : "OFF"));
        }).bounds(vx, row3vY, 126, 20).build());
        vx += 130;

        this.voiceStopBtn = addControlWidget(Button.builder(
                Component.translatable("gui.oalgomind.hub.btn.voice_stop"),
                btn -> {
                    String target = currentTargetName();
                    CompanionClientBridge.sendVoiceStop(target);
                    CompanionClientBridge.setLastFeedback("Voice stop -> " + target);
                }
        ).bounds(vx, row3vY, 126, 20).build());

        // Optional Rows 3b & 3c: FBXCraft 3D Avatar / Outfit Sets / Toggles / Reset & GoGoLoco controls
        if (this.fbxAvailable) {
            int fbxRow1Y = row3vY + 24;
            int fx = panelX + 12;

            this.fbxModelBtn = addControlWidget(Button.builder(fbxModelLabel(), btn -> {
                cycleFbxModel();
                updateFbxButtonLabels();
            }).bounds(fx, fbxRow1Y, 104, 20).build());
            fx += 108;

            this.fbxOutfitSetBtn = addControlWidget(Button.builder(fbxOutfitSetLabel(), btn -> {
                cycleAndApplyOutfitSet();
                btn.setMessage(fbxOutfitSetLabel());
            }).bounds(fx, fbxRow1Y, 114, 20).build());
            fx += 118;

            this.fbxOutfitBtn = addControlWidget(Button.builder(fbxOutfitLabel(), btn -> {
                cycleOrToggleFbxOutfit();
                btn.setMessage(fbxOutfitLabel());
            }).bounds(fx, fbxRow1Y, 108, 20).build());
            fx += 112;

            this.fbxResetOutfitBtn = addControlWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.fbx.reset"),
                    btn -> resetFbxOutfit()
            ).bounds(fx, fbxRow1Y, 46, 20).build());

            // Row 3c: GoGoLoco Pose | Height (- / 0 / +) | Pose Lock | Auto-Stand
            int fbxRow2Y = fbxRow1Y + 24;
            int gx = panelX + 12;

            this.fbxPoseBtn = addControlWidget(Button.builder(fbxPoseLabel(), btn -> {
                cycleFbxPose();
                btn.setMessage(fbxPoseLabel());
            }).bounds(gx, fbxRow2Y, 136, 20).build());
            gx += 140;

            this.gogoHeightDownBtn = addControlWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.gogoloco.height_down"),
                    btn -> adjustGoGoHeight(-GOGOLOCO_HEIGHT_STEP)
            ).bounds(gx, fbxRow2Y, 24, 20).build());
            gx += 26;

            this.gogoHeightResetBtn = addControlWidget(Button.builder(gogoHeightLabel(), btn -> {
                setGoGoHeight(CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            }).bounds(gx, fbxRow2Y, 62, 20).build());
            gx += 64;

            this.gogoHeightUpBtn = addControlWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.gogoloco.height_up"),
                    btn -> adjustGoGoHeight(GOGOLOCO_HEIGHT_STEP)
            ).bounds(gx, fbxRow2Y, 24, 20).build());
            gx += 28;

            this.gogoPoseLockBtn = addControlWidget(Button.builder(gogoPoseLockLabel(), btn -> {
                selectedPoseLock = !selectedPoseLock;
                pushGoGoLocoState();
                btn.setMessage(gogoPoseLockLabel());
            }).bounds(gx, fbxRow2Y, 66, 20).build());
            gx += 70;

            this.gogoAutoStandBtn = addControlWidget(Button.builder(gogoAutoStandLabel(), btn -> {
                selectedAutoStand = !selectedAutoStand;
                pushGoGoLocoState();
                btn.setMessage(gogoAutoStandLabel());
            }).bounds(gx, fbxRow2Y, 56, 20).build());
        } else {
            this.fbxModelBtn = null;
            this.fbxOutfitSetBtn = null;
            this.fbxOutfitBtn = null;
            this.fbxResetOutfitBtn = null;
            this.fbxPoseBtn = null;
            this.gogoHeightDownBtn = null;
            this.gogoHeightResetBtn = null;
            this.gogoHeightUpBtn = null;
            this.gogoPoseLockBtn = null;
            this.gogoAutoStandBtn = null;
        }

        // -----------------------------------------------------------------
        // Animations Tab Widgets (Fast Search + Category Filter over 192 Clips)
        // -----------------------------------------------------------------
        int animSearchY = this.panelY + 38;
        this.animSearchBox = addAnimWidget(new EditBox(
                this.font, panelX + 12, animSearchY, 204, 20, Component.literal("Search animations")));
        this.animSearchBox.setMaxLength(48);
        this.animSearchBox.setHint(Component.literal("Search 192 animations (EN/IT)..."));
        this.animSearchBox.setValue(this.animModel.query());
        this.animSearchBox.setResponder(this::onAnimSearchChanged);

        this.animCatPrevBtn = addAnimWidget(Button.builder(Component.literal("<"), btn -> {
            animModel.cycleCategory(-1);
            updateAnimCategoryLabel();
        }).bounds(panelX + 220, animSearchY, 18, 20).build());

        this.animCatBtn = addAnimWidget(Button.builder(animCategoryLabel(), btn -> {
            animModel.cycleCategory(1);
            updateAnimCategoryLabel();
        }).bounds(panelX + 240, animSearchY, 104, 20).build());

        this.animCatNextBtn = addAnimWidget(Button.builder(Component.literal(">"), btn -> {
            animModel.cycleCategory(1);
            updateAnimCategoryLabel();
        }).bounds(panelX + 346, animSearchY, 18, 20).build());

        this.animClearBtn = addAnimWidget(Button.builder(Component.literal("X"), btn -> {
            animModel.setFilter(0, "");
            if (animSearchBox != null) {
                animSearchBox.setValue("");
            }
            updateAnimCategoryLabel();
        }).bounds(panelX + 368, animSearchY, 28, 20).build());

        // Quick-jump category pill geometry
        this.pillBarY = animSearchY + 23;
        initQuickCategoryPills();

        // Virtual-scrolled clip list viewport
        int animActionY = row4Y - 25;
        this.animListX = panelX + 12;
        this.animListY = this.pillBarY + ANIM_PILL_HEIGHT + 4;
        this.animListW = PANEL_WIDTH - 24;
        this.animListH = Math.max(ANIM_ROW_HEIGHT * 3, animActionY - this.animListY - 4);

        // Quick animation action row directly above footer
        this.animPlayBtn = addAnimWidget(Button.builder(Component.literal("Play"), btn -> {
            playSelectedOrFirstAnimation();
        }).bounds(panelX + 12, animActionY, 68, 20).build());

        this.animStopBtn = addAnimWidget(Button.builder(Component.literal("Stop / Auto"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendStopAnimation(target);
            selectedAnimId = "";
            CompanionClientBridge.setLastFeedback("Anim -> auto (" + target + ")");
        }).bounds(panelX + 84, animActionY, 78, 20).build());

        this.animDanceBtn = addAnimWidget(Button.builder(Component.literal("Dance"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendDance(target, "");
            CompanionClientBridge.setLastFeedback("Dance -> " + target);
        }).bounds(panelX + 166, animActionY, 66, 20).build());

        this.animHugBtn = addAnimWidget(Button.builder(Component.literal("Hug"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendHug(target, "");
            CompanionClientBridge.setLastFeedback("Hug -> " + target);
        }).bounds(panelX + 236, animActionY, 64, 20).build());

        this.animCaressBtn = addAnimWidget(Button.builder(Component.literal("Caress"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendCaress(target, "");
            CompanionClientBridge.setLastFeedback("Caress -> " + target);
        }).bounds(panelX + 304, animActionY, 92, 20).build());

        // -----------------------------------------------------------------
        // Shared Footer Row 4: HUD | Animations/Controls Tab | (Radial) | Close
        // -----------------------------------------------------------------
        this.hudBtn = addRenderableWidget(Button.builder(hudLabel(), btn -> {
            CompanionClientBridge.toggleHudVisible();
            btn.setMessage(hudLabel());
        }).bounds(panelX + 12, row4Y, 72, 20).build());

        this.tabToggleBtn = addRenderableWidget(Button.builder(tabToggleLabel(), btn -> {
            activeTab = (activeTab == HubTab.CONTROLS) ? HubTab.ANIMATIONS : HubTab.CONTROLS;
            applyActiveTabVisibility();
            if (activeTab == HubTab.ANIMATIONS && animSearchBox != null) {
                setFocused(animSearchBox);
            }
        }).bounds(panelX + 88, row4Y, 96, 20).build());

        if (this.fbxAvailable && FbxCompanionBridge.supportsEntityRadialMenu()) {
            if (this.previewVisible) {
                this.fbxRadialBtn = addRenderableWidget(Button.builder(
                        Component.translatable("gui.oalgomind.hub.btn.radial"),
                        btn -> openCompanionRadial()
                ).bounds(previewX + 6, previewY + previewHeight - 28, previewWidth - 12, 20).build());
            } else {
                this.fbxRadialBtn = addRenderableWidget(Button.builder(
                        Component.translatable("gui.oalgomind.hub.btn.radial"),
                        btn -> openCompanionRadial()
                ).bounds(panelX + 188, row4Y, 124, 20).build());
            }
        } else {
            this.fbxRadialBtn = null;
        }

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.close"), btn -> onClose())
                .bounds(panelX + PANEL_WIDTH - 92, row4Y, 80, 20).build());

        applyActiveTabVisibility();
    }

    private <T extends AbstractWidget> T addControlWidget(T widget) {
        addRenderableWidget(widget);
        controlWidgets.add(widget);
        return widget;
    }

    private <T extends AbstractWidget> T addAnimWidget(T widget) {
        addRenderableWidget(widget);
        animWidgets.add(widget);
        return widget;
    }

    private void applyActiveTabVisibility() {
        boolean controls = (activeTab == HubTab.CONTROLS);
        for (int i = 0, n = controlWidgets.size(); i < n; i++) {
            AbstractWidget w = controlWidgets.get(i);
            w.setVisible(controls);
            w.active = controls;
        }
        boolean anims = !controls;
        for (int i = 0, n = animWidgets.size(); i < n; i++) {
            AbstractWidget w = animWidgets.get(i);
            w.setVisible(anims);
            w.active = anims;
        }
        if (tabToggleBtn != null) {
            tabToggleBtn.setMessage(tabToggleLabel());
        }
    }

    private void initQuickCategoryPills() {
        int[] indices = ANIM_INDEX.quickPillTabIndices;
        int n = indices.length;
        this.quickPillTabIndices = indices;
        this.pillX = new int[n];
        this.pillW = new int[n];
        int x = panelX + 12;
        int maxRight = panelX + PANEL_WIDTH - 12;
        for (int i = 0; i < n; i++) {
            CategoryTab tab = ANIM_INDEX.tabs[indices[i]];
            int w = this.font.width(tab.shortLabel) + 8;
            if (x + w > maxRight) {
                this.pillX[i] = -1;
                this.pillW[i] = 0;
            } else {
                this.pillX[i] = x;
                this.pillW[i] = w;
                x += w + ANIM_PILL_GAP;
            }
        }
    }

    private void onAnimSearchChanged(String rawQuery) {
        animModel.setQuery(rawQuery);
    }

    private void updateAnimCategoryLabel() {
        if (animCatBtn != null) {
            animCatBtn.setMessage(animCategoryLabel());
        }
    }

    private Component tabToggleLabel() {
        return activeTab == HubTab.CONTROLS
                ? Component.literal("Anims (" + ANIM_INDEX.totalCount() + ")")
                : Component.literal("< Controls");
    }

    private Component animCategoryLabel() {
        CategoryTab tab = animModel.activeCategory();
        return Component.literal(truncate(tab.shortLabel + " (" + tab.memberIndices.length + ")", 94));
    }

    private void playSelectedOrFirstAnimation() {
        String clipId = selectedAnimId;
        if ((clipId == null || clipId.isEmpty()) && animModel.filteredCount() > 0) {
            clipId = animModel.entryAt(0).id;
        }
        if (clipId == null || clipId.isEmpty()) {
            CompanionClientBridge.setLastFeedback("No matching animation");
            return;
        }
        triggerAnimationClip(clipId);
    }

    private void triggerAnimationClip(String clipId) {
        selectedAnimId = clipId;
        String target = currentTargetName();
        CompanionClientBridge.sendPlayAnimation(target, clipId);
        CompanionClientBridge.setLastFeedback("Anim -> " + clipId);
    }

    @Override
    public void tick() {
        super.tick();
        VoiceStatus voice = CompanionClientBridge.getVoiceStatus();
        boolean hearing = voice.hearingEnabled();
        boolean muted = voice.mutedByMe();
        boolean hudVis = CompanionClientBridge.isHudVisible();
        if (!cachedTickVoiceHearingInit || hearing != cachedTickVoiceHearing) {
            cachedTickVoiceHearing = hearing;
            if (voiceListenBtn != null) {
                voiceListenBtn.setMessage(voiceListenLabel());
            }
        }
        if (!cachedTickVoiceHearingInit || muted != cachedTickMutedByMe) {
            cachedTickMutedByMe = muted;
            if (muteMeBtn != null) {
                muteMeBtn.setMessage(muteMeLabel());
            }
        }
        if (!cachedTickVoiceHearingInit || hudVis != cachedTickHudVisible) {
            cachedTickHudVisible = hudVis;
            if (hudBtn != null) {
                hudBtn.setMessage(hudLabel());
            }
        }
        cachedTickVoiceHearingInit = true;

        syncVoiceProfileFromRoster();
        if (fbxAvailable) {
            syncGoGoLocoFromRoster();
        }
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor gui) {
        gui.fill(0, 0, this.width, this.height, 0x88060A14);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor gui) {
        extractBackground(gui);

        // Main outer deck panel
        gui.fill(panelX, panelY, panelX + PANEL_WIDTH, panelY + panelHeight, 0xEE0F172A);
        gui.outline(panelX, panelY, PANEL_WIDTH, panelHeight, 0xFF334155);
        gui.fill(panelX, panelY, panelX + PANEL_WIDTH, panelY + 3, 0xFF00E5FF);

        // Header title & cached live badges (zero per-frame translation/String.format allocations)
        gui.text(this.font, this.title, panelX + 12, panelY + 10, 0xFFF8FAFC, true);
        gui.text(this.font, this.cachedSubtitle, panelX + 12, panelY + 22, 0xFF94A3B8, false);

        VoiceStatus voice = CompanionClientBridge.getVoiceStatus();
        boolean voiceAvail = voice.available();
        if (!cachedVoiceAvailInit || voiceAvail != cachedVoiceAvail) {
            cachedVoiceAvailInit = true;
            cachedVoiceAvail = voiceAvail;
            cachedSvcText = Component.translatable(
                    voiceAvail ? "gui.oalgomind.hub.voice_ready" : "gui.oalgomind.hub.voice_offline"
            ).getString();
            cachedSvcWidth = this.font.width(cachedSvcText);
        }
        gui.text(this.font, cachedSvcText, panelX + PANEL_WIDTH - cachedSvcWidth - 12, panelY + 10,
                voiceAvail ? 0xFF22C55E : 0xFF94A3B8, false);

        List<CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
        if (roster != cachedRosterRef) {
            refreshRosterRenderCache(roster);
        }
        gui.text(this.font, cachedActiveText, panelX + PANEL_WIDTH - cachedActiveWidth - 12, panelY + 22,
                0xFF38BDF8, false);

        if (activeTab == HubTab.CONTROLS) {
            renderPresetCards(gui);
        } else {
            renderAnimationBrowser(gui);
        }

        // Optional Side Panel: Live Rotating 3D FBX Avatar Preview
        if (this.previewVisible) {
            renderPreviewPanel(gui);
        }

        // Render widgets (active tab's buttons + EditBox + shared footer)
        super.extractRenderState(gui);

        // Footer feedback line between tab toggle and Close button (only when Radial button isn't occupying that slot)
        int row4Y = panelY + panelHeight - 28;
        if (this.previewVisible || this.fbxRadialBtn == null) {
            String feedback = CompanionClientBridge.getLastFeedback();
            if (feedback == null || feedback.isBlank()) {
                feedback = voice.lastHeardSnippet();
            }
            if (feedback != null && !feedback.isBlank()) {
                int maxW = 122;
                if (!feedback.equals(cachedFeedbackSource) || cachedFeedbackMaxW != maxW) {
                    cachedFeedbackSource = feedback;
                    cachedFeedbackMaxW = maxW;
                    cachedFeedbackTrunc = truncate(feedback, maxW);
                }
                gui.centeredText(this.font, cachedFeedbackTrunc, panelX + 250, row4Y + 6, 0xFF93C5FD);
            }
        }

        // Compact active roster line just above footer (Controls tab only so Animations action row never overlaps)
        if (activeTab == HubTab.CONTROLS && !cachedRosterSummary.isEmpty()) {
            int infoY = row4Y - 14;
            gui.centeredText(this.font, cachedRosterSummary, panelX + PANEL_WIDTH / 2, infoY, 0xFFCBD5E1);
        }
    }

    private void renderPresetCards(GuiGraphicsExtractor gui) {
        int cx = panelX + 9;
        String[] presets = CompanionClientBridge.PRESET_IDS;
        for (int i = 0; i < presets.length; i++) {
            String presetId = presets[i];
            boolean selected = presetId.equals(selectedPreset);
            int accent = CompanionClientBridge.presetAccentColor(presetId);
            int bg = selected ? 0xFF1E293B : 0xFF111A2E;
            gui.fill(cx, cardsY, cx + CARD_W, cardsY + CARD_H, bg);
            gui.outline(cx, cardsY, CARD_W, CARD_H, selected ? accent : 0xFF334155);
            if (selected) {
                gui.fill(cx, cardsY, cx + CARD_W, cardsY + 2, accent);
            }

            // Cached 64x64 companion skin Identifier (0 B/frame)
            Identifier tex = CompanionClientBridge.skinTexture(presetId);
            int headX = cx + (CARD_W - 24) / 2;
            int headY = cardsY + 8;
            gui.fill(headX - 1, headY - 1, headX + 25, headY + 25, 0xFF090D16);
            gui.blit(tex, headX, headY, headX + 24, headY + 24,
                    8f / 64f, 16f / 64f, 8f / 64f, 16f / 64f);
            gui.blit(tex, headX, headY, headX + 24, headY + 24,
                    40f / 64f, 48f / 64f, 8f / 64f, 16f / 64f);

            gui.centeredText(this.font, cachedPresetLabels[i], cx + CARD_W / 2, cardsY + 37,
                    selected ? 0xFFFFFFFF : 0xFFCBD5E1);
            gui.centeredText(this.font, cachedRoleLabels[i], cx + CARD_W / 2, cardsY + 49, accent);

            if (cachedPresetActive[i]) {
                gui.fill(cx + CARD_W - 8, cardsY + 5, cx + CARD_W - 4, cardsY + 9, 0xFF22C55E);
            }

            cx += CARD_W + CARD_GAP;
        }
    }

    private void renderAnimationBrowser(GuiGraphicsExtractor gui) {
        // Quick-jump category pill bar
        int activeCat = animModel.activeCategoryIndex();
        for (int i = 0; i < quickPillTabIndices.length; i++) {
            int px = pillX[i];
            int pw = pillW[i];
            if (px < 0 || pw <= 0) {
                continue;
            }
            int tabIdx = quickPillTabIndices[i];
            CategoryTab tab = ANIM_INDEX.tabs[tabIdx];
            boolean sel = (tabIdx == activeCat);
            gui.fill(px, pillBarY, px + pw, pillBarY + ANIM_PILL_HEIGHT, sel ? 0xFF1E3A5F : 0xFF111A2E);
            gui.outline(px, pillBarY, pw, ANIM_PILL_HEIGHT, sel ? 0xFF00E5FF : 0xFF2B3B54);
            if (sel) {
                gui.fill(px, pillBarY + ANIM_PILL_HEIGHT - 2, px + pw, pillBarY + ANIM_PILL_HEIGHT, 0xFF00E5FF);
            }
            gui.centeredText(this.font, tab.shortLabel, px + pw / 2, pillBarY + 3,
                    sel ? 0xFFFFFFFF : 0xFF94A3B8);
        }

        // Virtual-scrolled animation list viewport
        gui.fill(animListX, animListY, animListX + animListW, animListY + animListH, 0xFF090D16);
        gui.outline(animListX, animListY, animListW, animListH, 0xFF1E293B);

        int count = animModel.filteredCount();
        int visibleRows = Math.max(1, animListH / ANIM_ROW_HEIGHT);
        animModel.clampScroll(visibleRows);

        if (count == 0) {
            gui.centeredText(this.font, "No matching animations",
                    animListX + animListW / 2, animListY + animListH / 2 - 4, 0xFF94A3B8);
            return;
        }

        int scroll = animModel.scrollOffset();
        int contentW = animListW - ANIM_SCROLLBAR_W - 2;
        if (cachedRowContentW != contentW) {
            cachedRowContentW = contentW;
            IndexedAnimClip[] allClips = ANIM_INDEX.clips;
            for (int i = 0; i < allClips.length; i++) {
                int bw = this.font.width(allClips[i].metaBadge);
                cachedRowBadgeW[i] = bw;
                int maxLabelW = Math.max(40, (contentW - bw - 5) - 8 - 6);
                cachedRowLabels[i] = truncate(allClips[i].displayLabel, maxLabelW);
            }
        }
        int endRow = Math.min(count, scroll + visibleRows + 1);

        gui.enableScissor(animListX + 1, animListY + 1, animListX + animListW - 1, animListY + animListH - 1);
        try {
            for (int row = scroll; row < endRow; row++) {
                int ry = animListY + 1 + (row - scroll) * ANIM_ROW_HEIGHT;
                if (ry >= animListY + animListH) {
                    break;
                }
                int clipIdx = animModel.clipIndexAt(row);
                IndexedAnimClip clip = ANIM_INDEX.clips[clipIdx];
                boolean isSelected = clip.id.equals(selectedAnimId);
                boolean isHovered = (row == hoveredAnimRow);

                int rowBg = isSelected ? 0xFF17304A : (isHovered ? 0xFF152038 : ((row & 1) == 0 ? 0xFF0C1220 : 0xFF0A0F1B));
                gui.fill(animListX + 1, ry, animListX + contentW, ry + ANIM_ROW_HEIGHT - 1, rowBg);
                gui.fill(animListX + 1, ry, animListX + 4, ry + ANIM_ROW_HEIGHT - 1, clip.accentColor);
                if (isSelected) {
                    gui.outline(animListX + 1, ry, contentW - 1, ANIM_ROW_HEIGHT - 1, 0xFF00E5FF);
                }

                // Right-aligned pre-computed badge (category + duration/loop) — 0 B/frame cached width
                int badgeX = animListX + contentW - cachedRowBadgeW[clipIdx] - 5;
                gui.text(this.font, clip.metaBadge, badgeX, ry + 5, 0xFF94A3B8, false);

                // Left-aligned pre-truncated display label — 0 B/frame
                gui.text(this.font, cachedRowLabels[clipIdx], animListX + 8, ry + 5,
                        isSelected ? 0xFF38BDF8 : 0xFFF1F5F9, isSelected);
            }
        } finally {
            gui.disableScissor();
        }

        // Scrollbar track & proportional thumb
        int sbX = animListX + animListW - ANIM_SCROLLBAR_W - 1;
        gui.fill(sbX, animListY + 1, sbX + ANIM_SCROLLBAR_W, animListY + animListH - 1, 0xFF111827);
        if (count > visibleRows) {
            int trackH = animListH - 2;
            int thumbH = Math.max(16, (trackH * visibleRows) / count);
            int maxScroll = Math.max(1, count - visibleRows);
            int thumbY = animListY + 1 + ((trackH - thumbH) * scroll) / maxScroll;
            gui.fill(sbX + 1, thumbY, sbX + ANIM_SCROLLBAR_W - 1, thumbY + thumbH, 0xFF38BDF8);
        } else {
            gui.fill(sbX + 1, animListY + 2, sbX + ANIM_SCROLLBAR_W - 1, animListY + animListH - 2, 0xFF334155);
        }
    }

    private void refreshRosterRenderCache(List<CompanionRosterEntry> roster) {
        cachedRosterRef = roster;
        cachedActiveText = Component.translatable("gui.oalgomind.hub.active_count", roster.size()).getString();
        cachedActiveWidth = this.font.width(cachedActiveText);

        String[] presets = CompanionClientBridge.PRESET_IDS;
        for (int i = 0; i < presets.length; i++) {
            cachedPresetActive[i] = hasActiveWithSkin(roster, presets[i]);
        }

        if (roster.isEmpty()) {
            cachedRosterSummary = "";
        } else {
            StringBuilder sb = new StringBuilder(64);
            int limit = Math.min(3, roster.size());
            for (int i = 0; i < limit; i++) {
                CompanionRosterEntry e = roster.get(i);
                if (i > 0) {
                    sb.append("  |  ");
                }
                sb.append(e.name()).append(' ').append(Math.round(e.health())).append("HP");
                if (e.speaking()) {
                    sb.append(" \u266A");
                }
            }
            cachedRosterSummary = truncate(sb.toString(), PANEL_WIDTH - 24);
        }
    }

    private void invalidateRenderCaches() {
        cachedVoiceAvailInit = false;
        cachedRosterRef = null;
        cachedFeedbackSource = null;
        cachedFeedbackMaxW = -1;
        cachedTickVoiceHearingInit = false;
        cachedPreviewNameRaw = null;
        cachedPreviewModelRaw = null;
        cachedRowContentW = -1;
        lastPushedPreviewUuid = null;
        lastPushedPreviewPose = null;
        lastPushedPreviewHeight = Float.NaN;
    }

    private void renderPreviewPanel(GuiGraphicsExtractor gui) {
        long nowMs = System.currentTimeMillis();
        if (lastPreviewFrameMs > 0L && !draggingPreview && autoRotatePreview) {
            float dtSec = Math.min(0.05f, Math.max(0.0f, (nowMs - lastPreviewFrameMs) / 1000.0f));
            previewYawDeg = wrapDegrees(previewYawDeg + AUTO_ROTATE_DEG_PER_SEC * dtSec);
        }
        lastPreviewFrameMs = nowMs;

        // Outer side card matching main deck aesthetic
        gui.fill(previewX, previewY, previewX + previewWidth, previewY + previewHeight, 0xEE0F172A);
        gui.outline(previewX, previewY, previewWidth, previewHeight, 0xFF334155);
        gui.fill(previewX, previewY, previewX + previewWidth, previewY + 3, 0xFF00E5FF);

        // Header: Cached companion name & active model badge
        String effName = effectiveName();
        if (!effName.equals(cachedPreviewNameRaw)) {
            cachedPreviewNameRaw = effName;
            cachedPreviewNameTrunc = truncate(effName, previewWidth - 14);
        }
        gui.centeredText(this.font, cachedPreviewNameTrunc, previewX + previewWidth / 2, previewY + 8, 0xFFF8FAFC);

        if (!selectedFbxModel.equals(cachedPreviewModelRaw)) {
            cachedPreviewModelRaw = selectedFbxModel;
            cachedPreviewModelTrunc = selectedFbxModel.isEmpty()
                    ? cachedPngModeStr
                    : truncate(selectedFbxModel, previewWidth - 14);
        }
        gui.centeredText(this.font, cachedPreviewModelTrunc, previewX + previewWidth / 2, previewY + 18, 0xFF38BDF8);

        // Inner stage viewport
        gui.fill(vpX, vpY, vpX + vpW, vpY + vpH, 0xFF090D16);
        gui.outline(vpX, vpY, vpW, vpH, draggingPreview ? 0xFF00E5FF : 0xFF1E293B);

        // Resolve live companion state (entity > roster > preview defaults)
        String target = currentTargetName();
        OalgoCompanionEntity live = CompanionClientSetup.findClientCompanion(this.minecraft, target);
        Optional<CompanionRosterEntry> rosterEntry = live == null
                ? CompanionClientBridge.findByNameOrUuid(target)
                : Optional.empty();

        UUID previewUuid;
        String previewModel;
        String previewPose;
        Map<String, Float> previewOverrides;
        if (live != null) {
            previewUuid = live.getUUID();
            previewModel = !selectedFbxModel.isEmpty()
                    ? selectedFbxModel
                    : FbxCompanionBridge.resolveEffectiveModel(live.getFbxModel());
            previewPose = !selectedFbxPose.isEmpty() ? selectedFbxPose : live.getFbxPose();
            previewOverrides = live.getFbxMenuOverrides();
        } else if (rosterEntry.isPresent()) {
            CompanionRosterEntry entry = rosterEntry.get();
            previewUuid = resolveCachedPreviewUuid(entry.uuid(), selectedPreset);
            previewModel = !selectedFbxModel.isEmpty()
                    ? selectedFbxModel
                    : FbxCompanionBridge.resolveEffectiveModel(entry.fbxModel());
            previewPose = !selectedFbxPose.isEmpty()
                    ? selectedFbxPose
                    : CompanionProfile.normalizeFbxPose(entry.fbxPose());
            String menuJson = entry.fbxMenuJson();
            if (!menuJson.equals(cachedPreviewMenuJson)) {
                cachedPreviewMenuJson = menuJson;
                cachedPreviewMenuOverrides = CompanionProfile.parseFbxMenuOverrides(menuJson);
            }
            previewOverrides = cachedPreviewMenuOverrides;
        } else {
            previewUuid = resolveCachedPreviewUuid("", selectedPreset);
            previewModel = selectedFbxModel;
            previewPose = selectedFbxPose;
            previewOverrides = Map.of();
        }

        boolean rendered3d = false;
        if (!previewModel.isEmpty()) {
            if (!previewUuid.equals(lastPushedPreviewUuid)
                    || !previewPose.equals(lastPushedPreviewPose)
                    || Float.compare(selectedHeightOffset, lastPushedPreviewHeight) != 0
                    || selectedPoseLock != lastPushedPreviewLock) {
                FbxCompanionBridge.setEntityGoGoLoco(previewUuid, previewPose, selectedHeightOffset, selectedPoseLock);
                lastPushedPreviewUuid = previewUuid;
                lastPushedPreviewPose = previewPose;
                lastPushedPreviewHeight = selectedHeightOffset;
                lastPushedPreviewLock = selectedPoseLock;
            }
            int centerX = vpX + vpW / 2;
            int bottomY = vpY + vpH - 12;
            int scale = Math.max(34, Math.min((int) (vpW * 0.46f), (int) (vpH * 0.43f)));
            gui.enableScissor(vpX + 1, vpY + 1, vpX + vpW - 1, vpY + vpH - 1);
            try {
                rendered3d = FbxCompanionBridge.renderEntityPreview(
                        gui,
                        centerX,
                        bottomY,
                        scale,
                        previewYawDeg,
                        previewPitchDeg,
                        previewUuid,
                        previewModel,
                        previewPose,
                        previewOverrides
                );
            } finally {
                gui.disableScissor();
            }
        }

        if (!rendered3d) {
            Identifier tex = CompanionClientBridge.skinTexture(selectedSkin);
            int headSize = 48;
            int headX = vpX + (vpW - headSize) / 2;
            int headY = vpY + (vpH - headSize) / 2 - 8;
            gui.fill(headX - 1, headY - 1, headX + headSize + 1, headY + headSize + 1, 0xFF111A2E);
            gui.blit(tex, headX, headY, headX + headSize, headY + headSize,
                    8f / 64f, 16f / 64f, 8f / 64f, 16f / 64f);
            gui.blit(tex, headX, headY, headX + headSize, headY + headSize,
                    40f / 64f, 48f / 64f, 8f / 64f, 16f / 64f);
            Component fallbackNote = previewModel.isEmpty() ? cachedPngModeComp : cachedLoadingComp;
            gui.centeredText(this.font, fallbackNote, vpX + vpW / 2, headY + headSize + 8, 0xFF94A3B8);
        }

        // Subtle drag-to-rotate hint between viewport and Radial button
        int hintY = vpY + vpH + 4;
        gui.centeredText(this.font, cachedDragHintTrunc, previewX + previewWidth / 2, hintY, 0xFF94A3B8);
    }

    @Override
    public void mouseMoved(double mx, double my) {
        if (activeTab == HubTab.ANIMATIONS) {
            hoveredAnimRow = animRowAt(mx, my);
        } else {
            hoveredAnimRow = -1;
        }
        super.mouseMoved(mx, my);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double scrollX, double scrollY) {
        if (activeTab == HubTab.ANIMATIONS && isInsideAnimList(mx, my) && scrollY != 0.0) {
            int visibleRows = Math.max(1, animListH / ANIM_ROW_HEIGHT);
            int delta = scrollY > 0.0 ? -2 : 2;
            animModel.scrollBy(delta, visibleRows);
            hoveredAnimRow = animRowAt(mx, my);
            return true;
        }
        return super.mouseScrolled(mx, my, scrollX, scrollY);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        double mx = event.x();
        double my = event.y();
        if (previewVisible && event.button() == 0 && isInsidePreviewViewport(mx, my)) {
            if (doubleClick) {
                previewYawDeg = DEFAULT_PREVIEW_YAW_DEG;
                previewPitchDeg = 0.0f;
                autoRotatePreview = true;
                draggingPreview = false;
            } else {
                draggingPreview = true;
                autoRotatePreview = false;
            }
            return true;
        }

        if (activeTab == HubTab.CONTROLS) {
            if (my >= cardsY && my <= cardsY + CARD_H) {
                int cx = panelX + 9;
                for (String presetId : CompanionClientBridge.PRESET_IDS) {
                    if (mx >= cx && mx <= cx + CARD_W) {
                        selectPreset(presetId);
                        return true;
                    }
                    cx += CARD_W + CARD_GAP;
                }
            }
        } else if (event.button() == 0) {
            // Quick-jump category pill clicks
            if (my >= pillBarY && my <= pillBarY + ANIM_PILL_HEIGHT) {
                for (int i = 0; i < quickPillTabIndices.length; i++) {
                    int px = pillX[i];
                    int pw = pillW[i];
                    if (px >= 0 && mx >= px && mx <= px + pw) {
                        animModel.setCategoryIndex(quickPillTabIndices[i]);
                        updateAnimCategoryLabel();
                        return true;
                    }
                }
            }
            // Animation list row click -> instant play
            int row = animRowAt(mx, my);
            if (row >= 0 && row < animModel.filteredCount()) {
                IndexedAnimClip clip = animModel.entryAt(row);
                triggerAnimationClip(clip.id);
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dragX, double dragY) {
        if (draggingPreview) {
            previewYawDeg = wrapDegrees(previewYawDeg - (float) dragX * 1.6f);
            previewPitchDeg = Math.max(-25.0f, Math.min(25.0f, previewPitchDeg + (float) dragY * 0.6f));
            return true;
        }
        return super.mouseDragged(event, dragX, dragY);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        if (draggingPreview && event.button() == 0) {
            draggingPreview = false;
            return true;
        }
        return super.mouseReleased(event);
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    private boolean isInsidePreviewViewport(double mx, double my) {
        return mx >= vpX && mx <= vpX + vpW && my >= vpY && my <= vpY + vpH;
    }

    private boolean isInsideAnimList(double mx, double my) {
        return mx >= animListX && mx <= animListX + animListW
                && my >= animListY && my <= animListY + animListH;
    }

    private int animRowAt(double mx, double my) {
        if (mx < animListX + 1 || mx > animListX + animListW - ANIM_SCROLLBAR_W - 2
                || my < animListY + 1 || my >= animListY + animListH - 1) {
            return -1;
        }
        int relRow = (int) ((my - (animListY + 1)) / ANIM_ROW_HEIGHT);
        int idx = animModel.scrollOffset() + relRow;
        return (idx >= 0 && idx < animModel.filteredCount()) ? idx : -1;
    }

    private void openCompanionRadial() {
        String target = currentTargetName();
        CompanionClientSetup.openCompanionRadialByTarget(this, target);
    }

    private void selectPreset(String presetId) {
        this.selectedPreset = presetId;
        this.selectedSkin = presetId;
        if (this.nameBox != null) {
            this.nameBox.setValue(CompanionClientBridge.defaultDisplayName(presetId));
        }
        if (this.skinBtn != null) {
            this.skinBtn.setMessage(skinLabel());
        }
        CompanionClientBridge.setLastFeedback("Selected " + CompanionClientBridge.defaultDisplayName(presetId));
    }

    private String effectiveName() {
        if (nameBox != null && !nameBox.getValue().isBlank()) {
            return nameBox.getValue().trim();
        }
        return CompanionClientBridge.defaultDisplayName(selectedPreset);
    }

    private String currentTargetName() {
        String typed = nameBox != null ? nameBox.getValue().trim() : "";
        if (!typed.isEmpty()) {
            return typed;
        }
        List<CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
        return roster.isEmpty() ? CompanionClientBridge.defaultDisplayName(selectedPreset) : roster.get(0).name();
    }

    private Component skinLabel() {
        String label = Component.translatable("gui.oalgomind.hub.preset." + selectedSkin).getString();
        return Component.translatable("gui.oalgomind.hub.skin", label);
    }

    private Component aiModeLabel() {
        String label = Component.translatable("gui.oalgomind.hub.mode." + selectedAiMode).getString();
        return Component.translatable("gui.oalgomind.hub.ai_mode", label);
    }

    private Component voiceListenLabel() {
        boolean on = CompanionClientBridge.getVoiceStatus().hearingEnabled();
        return Component.translatable(on ? "gui.oalgomind.hub.btn.voice_on" : "gui.oalgomind.hub.btn.voice_off");
    }

    private Component muteMeLabel() {
        boolean muted = CompanionClientBridge.getVoiceStatus().mutedByMe();
        return Component.translatable(muted ? "gui.oalgomind.hub.btn.unmute_me" : "gui.oalgomind.hub.btn.mute_me");
    }

    private Component bargeInLabel() {
        return Component.translatable(selectedBargeIn
                ? "gui.oalgomind.hub.btn.bargein_on"
                : "gui.oalgomind.hub.btn.bargein_off");
    }

    private void syncVoiceProfileFromRoster() {
        String target = currentTargetName();
        CompanionClientBridge.findByNameOrUuid(target).ifPresent(entry -> {
            boolean synced = entry.voiceProfile().bargeInEnabled();
            if (synced != selectedBargeIn) {
                selectedBargeIn = synced;
                if (bargeInBtn != null) {
                    bargeInBtn.setMessage(bargeInLabel());
                }
            }
        });
    }

    private Component hudLabel() {
        boolean on = CompanionClientBridge.isHudVisible();
        return Component.translatable(on ? "gui.oalgomind.hub.btn.hud_on" : "gui.oalgomind.hub.btn.hud_off");
    }

    private void refreshFbxLists() {
        this.availableFbxModels = FbxCompanionBridge.listAvailableModels();
        List<String> poses = new ArrayList<>();
        poses.add("");
        for (String p : FbxCompanionBridge.listPoses()) {
            String norm = CompanionProfile.normalizeFbxPose(p);
            if (!norm.isEmpty() && !poses.contains(norm)) {
                poses.add(norm);
            }
        }
        this.availableFbxPoses = List.copyOf(poses);
        refreshFbxOutfits();
    }

    private void refreshFbxOutfits() {
        if (selectedFbxModel == null || selectedFbxModel.isBlank()) {
            this.availableFbxOutfitSets = List.of();
            this.availableFbxOutfits = List.of();
            this.selectedOutfitSetIndex = 0;
            this.selectedOutfitIndex = 0;
            return;
        }
        List<String> allItems = FbxCompanionBridge.listMenuItems(selectedFbxModel);
        List<String> sets = new ArrayList<>();
        List<String> toggles = new ArrayList<>();
        for (String path : allItems) {
            if (isOutfitSetPath(path)) {
                sets.add(path);
            } else {
                toggles.add(path);
            }
        }
        this.availableFbxOutfitSets = List.copyOf(sets);
        this.availableFbxOutfits = List.copyOf(toggles);
        if (this.selectedOutfitSetIndex >= this.availableFbxOutfitSets.size()) {
            this.selectedOutfitSetIndex = 0;
        }
        if (this.selectedOutfitIndex >= this.availableFbxOutfits.size()) {
            this.selectedOutfitIndex = 0;
        }
    }

    private static boolean isOutfitSetPath(String path) {
        if (path == null) {
            return false;
        }
        String lower = path.trim().toLowerCase(Locale.ROOT);
        return lower.startsWith("outfit sets/")
                || lower.startsWith("outfitsets/")
                || lower.startsWith("presets/");
    }

    private void updateFbxButtonLabels() {
        if (this.fbxModelBtn != null) {
            this.fbxModelBtn.setMessage(fbxModelLabel());
        }
        if (this.fbxOutfitSetBtn != null) {
            this.fbxOutfitSetBtn.setMessage(fbxOutfitSetLabel());
        }
        if (this.fbxOutfitBtn != null) {
            this.fbxOutfitBtn.setMessage(fbxOutfitLabel());
        }
        if (this.fbxPoseBtn != null) {
            this.fbxPoseBtn.setMessage(fbxPoseLabel());
        }
        if (this.gogoHeightResetBtn != null) {
            this.gogoHeightResetBtn.setMessage(gogoHeightLabel());
        }
        if (this.gogoPoseLockBtn != null) {
            this.gogoPoseLockBtn.setMessage(gogoPoseLockLabel());
        }
        if (this.gogoAutoStandBtn != null) {
            this.gogoAutoStandBtn.setMessage(gogoAutoStandLabel());
        }
    }

    private void syncGoGoLocoFromRoster() {
        String target = currentTargetName();
        CompanionClientBridge.findByNameOrUuid(target).ifPresent(entry -> {
            String syncedModel = FbxCompanionBridge.resolveEffectiveModel(entry.fbxModel());
            String syncedPose = CompanionProfile.normalizeFbxPose(entry.fbxPose());
            CompanionProfile.GoGoLocoState gogo = entry.goGoLocoState();
            boolean modelChanged = !syncedModel.isEmpty() && !syncedModel.equals(selectedFbxModel);
            boolean changed = modelChanged
                    || !syncedPose.equals(selectedFbxPose)
                    || Math.abs(gogo.heightOffset() - selectedHeightOffset) > 0.001f
                    || gogo.poseLock() != selectedPoseLock
                    || gogo.autoStand() != selectedAutoStand;
            if (changed) {
                if (modelChanged) {
                    selectedFbxModel = syncedModel;
                    refreshFbxOutfits();
                }
                selectedFbxPose = syncedPose;
                selectedHeightOffset = gogo.heightOffset();
                selectedPoseLock = gogo.poseLock();
                selectedAutoStand = gogo.autoStand();
                updateFbxButtonLabels();
            }
        });
    }

    private void cycleFbxModel() {
        List<String> options = new ArrayList<>();
        options.add("");
        options.addAll(availableFbxModels);
        int idx = options.indexOf(selectedFbxModel);
        selectedFbxModel = options.get((idx + 1) % options.size());
        refreshFbxOutfits();
        if (!selectedFbxModel.isEmpty()) {
            FbxCompanionBridge.preloadModel(selectedFbxModel);
        }
        String target = currentTargetName();
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            String sendVal = selectedFbxModel.isEmpty() ? CompanionProfile.FBX_MODEL_NONE : selectedFbxModel;
            CompanionClientBridge.sendSetAvatar(target, sendVal);
            CompanionClientBridge.setLastFeedback("Avatar -> " + (selectedFbxModel.isEmpty() ? "PNG" : selectedFbxModel));
        }
    }

    private void cycleAndApplyOutfitSet() {
        if (availableFbxOutfitSets.isEmpty()) {
            refreshFbxOutfits();
        }
        if (availableFbxOutfitSets.isEmpty()) {
            CompanionClientBridge.setLastFeedback("No Outfit Sets for model");
            return;
        }
        String presetPath = availableFbxOutfitSets.get(selectedOutfitSetIndex % availableFbxOutfitSets.size());
        selectedOutfitSetIndex = (selectedOutfitSetIndex + 1) % availableFbxOutfitSets.size();
        String target = currentTargetName();
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            CompanionClientBridge.sendApplyOutfitSet(target, presetPath);
            CompanionClientBridge.setLastFeedback("Set -> " + shortPath(presetPath));
        }
    }

    private void cycleOrToggleFbxOutfit() {
        if (availableFbxOutfits.isEmpty()) {
            refreshFbxOutfits();
        }
        if (availableFbxOutfits.isEmpty()) {
            CompanionClientBridge.setLastFeedback("No FBX toggles for model");
            return;
        }
        String path = availableFbxOutfits.get(selectedOutfitIndex % availableFbxOutfits.size());
        String target = currentTargetName();
        CompanionClientBridge.findByNameOrUuid(target).ifPresent(entry -> {
            Map<String, Float> current = CompanionProfile.parseFbxMenuOverrides(entry.fbxMenuJson());
            if (current.containsKey(path)) {
                selectedOutfitOn = current.get(path) < 0.5f;
            }
        });
        float nextVal = selectedOutfitOn ? 1.0f : 0.0f;
        selectedOutfitOn = !selectedOutfitOn;
        if (selectedOutfitOn) {
            selectedOutfitIndex = (selectedOutfitIndex + 1) % availableFbxOutfits.size();
        }
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            CompanionClientBridge.sendSetOutfit(target, path, nextVal);
            CompanionClientBridge.setLastFeedback("Outfit " + shortPath(path) + " -> " + (nextVal >= 0.5f ? "ON" : "OFF"));
        }
    }

    private void resetFbxOutfit() {
        String target = currentTargetName();
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            CompanionClientBridge.sendResetOutfit(target);
            CompanionClientBridge.setLastFeedback("Outfit reset -> defaults");
        }
    }

    private void cycleFbxPose() {
        if (availableFbxPoses.isEmpty()) {
            refreshFbxLists();
        }
        if (availableFbxPoses.isEmpty()) {
            return;
        }
        int idx = availableFbxPoses.indexOf(selectedFbxPose);
        selectedFbxPose = availableFbxPoses.get((idx + 1) % availableFbxPoses.size());
        pushGoGoLocoState();
    }

    private void adjustGoGoHeight(float delta) {
        setGoGoHeight(selectedHeightOffset + delta);
    }

    private void setGoGoHeight(float nextHeight) {
        selectedHeightOffset = CompanionProfile.clampGoGoLocoHeightOffset(nextHeight);
        pushGoGoLocoState();
        if (this.gogoHeightResetBtn != null) {
            this.gogoHeightResetBtn.setMessage(gogoHeightLabel());
        }
    }

    private void pushGoGoLocoState() {
        String target = currentTargetName();
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            String sendPose = selectedFbxPose.isEmpty() ? "none" : selectedFbxPose;
            CompanionClientBridge.sendSetGoGoLoco(
                    target, sendPose, selectedHeightOffset, selectedPoseLock, selectedAutoStand
            );
            CompanionClientBridge.setLastFeedback(String.format(
                    Locale.ROOT,
                    "GoGoLoco %s | H:%+.1f | Lock:%s",
                    selectedFbxPose.isEmpty() ? "Stand" : selectedFbxPose,
                    selectedHeightOffset,
                    selectedPoseLock ? "ON" : "OFF"
            ));
        }
    }

    private Component fbxModelLabel() {
        String label = selectedFbxModel.isEmpty()
                ? Component.translatable("gui.oalgomind.hub.fbx.none").getString()
                : truncate(selectedFbxModel, 68);
        return Component.translatable("gui.oalgomind.hub.fbx.avatar", label);
    }

    private Component fbxOutfitSetLabel() {
        if (availableFbxOutfitSets.isEmpty()) {
            return Component.translatable("gui.oalgomind.hub.fbx.set_none");
        }
        String path = availableFbxOutfitSets.get(selectedOutfitSetIndex % availableFbxOutfitSets.size());
        return Component.translatable("gui.oalgomind.hub.fbx.set", truncate(shortPath(path), 76));
    }

    private Component fbxOutfitLabel() {
        if (availableFbxOutfits.isEmpty()) {
            return Component.translatable("gui.oalgomind.hub.fbx.outfit_none");
        }
        String path = availableFbxOutfits.get(selectedOutfitIndex % availableFbxOutfits.size());
        return Component.translatable("gui.oalgomind.hub.fbx.outfit", truncate(shortPath(path), 66));
    }

    private Component fbxPoseLabel() {
        String label = selectedFbxPose.isEmpty()
                ? Component.translatable("gui.oalgomind.hub.fbx.pose_stand").getString()
                : truncate(selectedFbxPose, 84);
        return Component.translatable("gui.oalgomind.hub.fbx.pose", label);
    }

    private Component gogoHeightLabel() {
        String formatted = String.format(Locale.ROOT, "%+.1f", selectedHeightOffset);
        return Component.translatable("gui.oalgomind.hub.gogoloco.height", formatted);
    }

    private Component gogoPoseLockLabel() {
        return Component.translatable(selectedPoseLock
                ? "gui.oalgomind.hub.gogoloco.lock_on"
                : "gui.oalgomind.hub.gogoloco.lock_off");
    }

    private Component gogoAutoStandLabel() {
        return Component.translatable(selectedAutoStand
                ? "gui.oalgomind.hub.gogoloco.autostand_on"
                : "gui.oalgomind.hub.gogoloco.autostand_off");
    }

    private UUID resolveCachedPreviewUuid(String rawUuid, String presetKey) {
        String key = (rawUuid != null && !rawUuid.isBlank()) ? rawUuid.trim() : ("preset:" + presetKey);
        if (key.equals(cachedFallbackUuidKey) && cachedFallbackUuid != null) {
            return cachedFallbackUuid;
        }
        UUID resolved = parseUuidOrFallback(rawUuid, presetKey);
        cachedFallbackUuidKey = key;
        cachedFallbackUuid = resolved;
        return resolved;
    }

    private static float wrapDegrees(float deg) {
        float r = deg % 360.0f;
        if (r >= 180.0f) {
            r -= 360.0f;
        } else if (r < -180.0f) {
            r += 360.0f;
        }
        return r;
    }

    private static UUID parseUuidOrFallback(String rawUuid, String presetKey) {
        if (rawUuid != null && !rawUuid.isBlank()) {
            try {
                return UUID.fromString(rawUuid.trim());
            } catch (IllegalArgumentException ignored) {
            }
        }
        return UUID.nameUUIDFromBytes(("oalgomind-hub-preview:" + presetKey).getBytes(StandardCharsets.UTF_8));
    }

    private static String shortPath(String path) {
        if (path == null) {
            return "";
        }
        int slash = path.lastIndexOf('/');
        return slash >= 0 && slash + 1 < path.length() ? path.substring(slash + 1) : path;
    }

    private static String nextSkin(String current) {
        String norm = CompanionClientBridge.normalizeSkinId(current);
        String[] all = CompanionClientBridge.PRESET_IDS;
        for (int i = 0; i < all.length; i++) {
            if (all[i].equals(norm)) {
                return all[(i + 1) % all.length];
            }
        }
        return all[0];
    }

    private static boolean hasActiveWithSkin(List<CompanionRosterEntry> roster, String skinId) {
        for (int i = 0, n = roster.size(); i < n; i++) {
            if (skinId.equalsIgnoreCase(roster.get(i).skinId())) {
                return true;
            }
        }
        return false;
    }

    private String truncate(String text, int maxWidth) {
        return truncateWithMeasurer(text, maxWidth, this.font::width);
    }

    /**
     * O(log N) binary-search truncation replacing the previous O(N^2) char-by-char concatenation loop.
     */
    static String truncateWithMeasurer(String text, int maxWidth, ToIntFunction<String> widthMeasurer) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        if (widthMeasurer.applyAsInt(text) <= maxWidth) {
            return text;
        }
        int target = Math.max(0, maxWidth - widthMeasurer.applyAsInt(ELLIPSIS));
        if (target <= 0) {
            return ELLIPSIS;
        }
        int lo = 0;
        int hi = text.length();
        while (lo < hi) {
            int mid = (lo + hi + 1) >>> 1;
            if (widthMeasurer.applyAsInt(text.substring(0, mid)) <= target) {
                lo = mid;
            } else {
                hi = mid - 1;
            }
        }
        return lo == 0 ? ELLIPSIS : text.substring(0, lo) + ELLIPSIS;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Fast 192-Clip Animation Search & Category Filter Engine
    // (100% unit-testable without Minecraft client bootstrap)
    // -------------------------------------------------------------------------

    /** Pre-computed immutable metadata for one indexed animation clip. */
    static final class IndexedAnimClip {
        final String id;
        final String displayName;
        final String displayLabel;
        final String category;
        final String subcategory;
        final String metaBadge;
        final int accentColor;
        final String lowerId;
        final String lowerDisplay;
        final String lowerCategory;
        final String lowerSubcategory;
        final String[] lowerAliases;
        final long charMask;

        IndexedAnimClip(AnimationEntry e) {
            this.id = e.id();
            this.displayName = e.displayName();
            this.displayLabel = e.displayName().equalsIgnoreCase(e.id())
                    ? e.id()
                    : (e.displayName() + " [" + e.id() + "]");
            this.category = e.category();
            this.subcategory = e.subcategory();
            String catShort = formatCategoryShort(e.category());
            String dur = e.defaultLoop()
                    ? "Loop"
                    : String.format(Locale.ROOT, "%.1fs", e.defaultDurationSec());
            this.metaBadge = catShort + " \u2022 " + dur;
            this.accentColor = categoryAccentColor(e.category());
            this.lowerId = e.id().toLowerCase(Locale.ROOT);
            this.lowerDisplay = e.displayName().toLowerCase(Locale.ROOT);
            this.lowerCategory = e.category().toLowerCase(Locale.ROOT);
            this.lowerSubcategory = e.subcategory().toLowerCase(Locale.ROOT);

            List<String> rawAliases = e.aliases();
            this.lowerAliases = new String[rawAliases.size()];
            long mask = asciiCharMask(this.lowerId)
                    | asciiCharMask(this.lowerDisplay)
                    | asciiCharMask(this.lowerCategory)
                    | asciiCharMask(this.lowerSubcategory);
            for (int i = 0; i < rawAliases.size(); i++) {
                String lo = rawAliases.get(i).toLowerCase(Locale.ROOT);
                this.lowerAliases[i] = lo;
                mask |= asciiCharMask(lo);
            }
            this.charMask = mask;
        }
    }

    /** Pre-computed category tab holding an immutable dense array of clip indices. */
    static final class CategoryTab {
        final String key;
        final String shortLabel;
        final int[] memberIndices;

        CategoryTab(String key, String shortLabel, int[] memberIndices) {
            this.key = key;
            this.shortLabel = shortLabel;
            this.memberIndices = memberIndices;
        }
    }

    /**
     * Static immutable index built once over all 192 animation clips and all 16 packs + umbrella
     * categories for O(1) category switching and bitmask-accelerated search.
     */
    static final class AnimationSearchIndex {
        final IndexedAnimClip[] clips;
        final CategoryTab[] tabs;
        final int[] quickPillTabIndices;

        AnimationSearchIndex() {
            Map<String, AnimationEntry> all = CompanionAnimationController.allAnimations();
            List<AnimationEntry> sorted = new ArrayList<>(all.values());
            sorted.sort((a, b) -> {
                int catCmp = a.category().compareTo(b.category());
                return catCmp != 0 ? catCmp : a.id().compareTo(b.id());
            });

            int n = sorted.size();
            this.clips = new IndexedAnimClip[n];
            Map<String, List<Integer>> byCat = new LinkedHashMap<>();
            int[] allIndices = new int[n];
            List<Integer> danceAll = new ArrayList<>(64);
            List<Integer> combatAll = new ArrayList<>(32);
            List<Integer> emotesAll = new ArrayList<>(32);
            List<Integer> posesAll = new ArrayList<>(32);

            for (int i = 0; i < n; i++) {
                AnimationEntry e = sorted.get(i);
                this.clips[i] = new IndexedAnimClip(e);
                allIndices[i] = i;
                byCat.computeIfAbsent(e.category(), k -> new ArrayList<>()).add(i);
                if (e.isDance()) {
                    danceAll.add(i);
                }
                if ("combat_melee".equals(e.category()) || "combat_ranged".equals(e.category())) {
                    combatAll.add(i);
                }
                if ("social".equals(e.category()) || "emotional".equals(e.category())) {
                    emotesAll.add(i);
                }
                if ("relax".equals(e.category()) || "fantasy".equals(e.category())) {
                    posesAll.add(i);
                }
            }

            List<CategoryTab> tabList = new ArrayList<>(24);
            tabList.add(new CategoryTab("all", "All", allIndices));
            if (byCat.containsKey("affection")) {
                tabList.add(new CategoryTab("affection", "Affection", toIntArray(byCat.get("affection"))));
            }
            if (!danceAll.isEmpty()) {
                tabList.add(new CategoryTab("dance", "Dance", toIntArray(danceAll)));
            }
            if (byCat.containsKey("social")) {
                tabList.add(new CategoryTab("social", "Social", toIntArray(byCat.get("social"))));
            }
            if (byCat.containsKey("emotional")) {
                tabList.add(new CategoryTab("emotional", "Emotion", toIntArray(byCat.get("emotional"))));
            }
            if (!combatAll.isEmpty()) {
                tabList.add(new CategoryTab("combat", "Combat", toIntArray(combatAll)));
            }
            if (byCat.containsKey("work")) {
                tabList.add(new CategoryTab("work", "Work", toIntArray(byCat.get("work"))));
            }
            if (byCat.containsKey("relax")) {
                tabList.add(new CategoryTab("relax", "Relax", toIntArray(byCat.get("relax"))));
            }
            if (byCat.containsKey("fantasy")) {
                tabList.add(new CategoryTab("fantasy", "Fantasy", toIntArray(byCat.get("fantasy"))));
            }
            if (byCat.containsKey("locomotion")) {
                tabList.add(new CategoryTab("locomotion", "Move", toIntArray(byCat.get("locomotion"))));
            }
            if (byCat.containsKey("survival")) {
                tabList.add(new CategoryTab("survival", "Survival", toIntArray(byCat.get("survival"))));
            }
            if (!emotesAll.isEmpty()) {
                tabList.add(new CategoryTab("emote", "Emotes", toIntArray(emotesAll)));
            }
            if (!posesAll.isEmpty()) {
                tabList.add(new CategoryTab("pose", "Poses", toIntArray(posesAll)));
            }
            // Add remaining exact pack categories (6 dance sub-families + combat_melee/combat_ranged)
            for (Map.Entry<String, List<Integer>> en : byCat.entrySet()) {
                String catKey = en.getKey();
                if (!hasTabKey(tabList, catKey)) {
                    tabList.add(new CategoryTab(catKey, formatCategoryShort(catKey), toIntArray(en.getValue())));
                }
            }

            this.tabs = tabList.toArray(new CategoryTab[0]);
            // Quick-jump pills: first 9 high-level tabs (All, Affection, Dance, Social, Emotion, Combat, Work, Relax, Fantasy)
            int quickCount = Math.min(9, this.tabs.length);
            this.quickPillTabIndices = new int[quickCount];
            for (int i = 0; i < quickCount; i++) {
                this.quickPillTabIndices[i] = i;
            }
        }

        int totalCount() {
            return clips.length;
        }

        int tabCount() {
            return tabs.length;
        }

        int findTabIndex(String categoryKey) {
            if (categoryKey == null || categoryKey.isEmpty()) {
                return 0;
            }
            for (int i = 0; i < tabs.length; i++) {
                if (tabs[i].key.equalsIgnoreCase(categoryKey)) {
                    return i;
                }
            }
            return 0;
        }

        private static boolean hasTabKey(List<CategoryTab> list, String key) {
            for (int i = 0, n = list.size(); i < n; i++) {
                if (list.get(i).key.equals(key)) {
                    return true;
                }
            }
            return false;
        }

        private static int[] toIntArray(List<Integer> list) {
            int n = list.size();
            int[] arr = new int[n];
            for (int i = 0; i < n; i++) {
                arr[i] = list.get(i);
            }
            return arr;
        }
    }

    /**
     * Stateful, zero-allocation animation browser filter model with pre-allocated reusable
     * {@code int[]} buffers and stack-only bitmask + substring scoring.
     */
    static final class AnimationBrowserModel {
        private final AnimationSearchIndex index;
        private final int[] scratchIndices;
        private final int[] scratchScores;
        private int[] activeIndices;
        private int filteredCount;
        private int activeCategoryIndex = 0;
        private String lastQuery = "";
        private int scrollOffset = 0;

        AnimationBrowserModel(AnimationSearchIndex index) {
            this.index = index;
            int cap = Math.max(1, index.totalCount());
            this.scratchIndices = new int[cap];
            this.scratchScores = new int[cap];
            CategoryTab initial = index.tabs[0];
            this.activeIndices = initial.memberIndices;
            this.filteredCount = initial.memberIndices.length;
        }

        int activeCategoryIndex() {
            return activeCategoryIndex;
        }

        CategoryTab activeCategory() {
            return index.tabs[activeCategoryIndex];
        }

        String query() {
            return lastQuery;
        }

        int filteredCount() {
            return filteredCount;
        }

        int scrollOffset() {
            return scrollOffset;
        }

        int clipIndexAt(int filteredRow) {
            return activeIndices[filteredRow];
        }

        IndexedAnimClip entryAt(int filteredRow) {
            return index.clips[activeIndices[filteredRow]];
        }

        void cycleCategory(int delta) {
            int count = index.tabs.length;
            if (count <= 0) {
                return;
            }
            int next = (activeCategoryIndex + delta) % count;
            if (next < 0) {
                next += count;
            }
            setFilter(next, lastQuery);
        }

        void setCategoryIndex(int catIndex) {
            setFilter(catIndex, lastQuery);
        }

        void setCategoryByKey(String categoryKey) {
            setFilter(index.findTabIndex(categoryKey), lastQuery);
        }

        void setQuery(String query) {
            setFilter(activeCategoryIndex, query);
        }

        void scrollBy(int delta, int visibleRows) {
            scrollOffset += delta;
            clampScroll(visibleRows);
        }

        void clampScroll(int visibleRows) {
            int maxScroll = Math.max(0, filteredCount - Math.max(1, visibleRows));
            if (scrollOffset < 0) {
                scrollOffset = 0;
            } else if (scrollOffset > maxScroll) {
                scrollOffset = maxScroll;
            }
        }

        /**
         * Updates the active category and/or search query in-place using strictly {@code 0 B}
         * heap allocations. Empty query is an O(1) array pointer swap; non-empty query uses
         * 64-bit ASCII bitmask rejection + zero-alloc multi-field scoring + primitive insertion sort.
         */
        void setFilter(int catIndex, String rawQuery) {
            int clampedCat = (catIndex >= 0 && catIndex < index.tabs.length) ? catIndex : 0;
            String safeQuery = rawQuery != null ? rawQuery : "";
            if (clampedCat == activeCategoryIndex && safeQuery.equals(lastQuery)) {
                return;
            }
            activeCategoryIndex = clampedCat;
            lastQuery = safeQuery;
            scrollOffset = 0;

            int[] pool = index.tabs[clampedCat].memberIndices;
            int qStart = trimStart(safeQuery);
            int qEnd = trimEnd(safeQuery, qStart);
            if (qStart >= qEnd) {
                // O(1) zero-scan, zero-allocation category switch
                activeIndices = pool;
                filteredCount = pool.length;
                return;
            }

            long qMask = asciiQueryMask(safeQuery, qStart, qEnd);
            int qLen = qEnd - qStart;
            IndexedAnimClip[] clips = index.clips;
            int outCount = 0;

            for (int i = 0, n = pool.length; i < n; i++) {
                int clipIdx = pool[i];
                IndexedAnimClip clip = clips[clipIdx];
                if ((clip.charMask & qMask) != qMask) {
                    continue;
                }
                int score = scoreClipZeroAlloc(clip, safeQuery, qStart, qLen);
                if (score > 0) {
                    // Insertion-sort descending by score (stable by clipIdx) into reusable primitive arrays
                    int pos = outCount;
                    while (pos > 0 && scratchScores[pos - 1] < score) {
                        scratchScores[pos] = scratchScores[pos - 1];
                        scratchIndices[pos] = scratchIndices[pos - 1];
                        pos--;
                    }
                    scratchScores[pos] = score;
                    scratchIndices[pos] = clipIdx;
                    outCount++;
                }
            }
            activeIndices = scratchIndices;
            filteredCount = outCount;
        }

        private static int scoreClipZeroAlloc(IndexedAnimClip clip, String query, int qStart, int qLen) {
            // 1. Exact ID or prefix match (highest priority)
            if (equalsIgnoreCaseAscii(clip.lowerId, query, qStart, qLen)) {
                return 1000;
            }
            if (startsWithIgnoreCaseAscii(clip.lowerId, query, qStart, qLen)) {
                return 800;
            }
            if (startsWithIgnoreCaseAscii(clip.lowerDisplay, query, qStart, qLen)) {
                return 760;
            }
            // 2. Word-boundary segment match on ID or display name
            if (containsSegmentPrefixAscii(clip.lowerId, query, qStart, qLen)) {
                return 680;
            }
            if (containsSegmentPrefixAscii(clip.lowerDisplay, query, qStart, qLen)) {
                return 640;
            }
            // 3. Bilingual EN/IT alias exact/prefix/substring match
            String[] aliases = clip.lowerAliases;
            int bestAlias = 0;
            for (int i = 0; i < aliases.length; i++) {
                String alias = aliases[i];
                if (equalsIgnoreCaseAscii(alias, query, qStart, qLen)) {
                    bestAlias = Math.max(bestAlias, 720);
                } else if (startsWithIgnoreCaseAscii(alias, query, qStart, qLen)) {
                    bestAlias = Math.max(bestAlias, 600);
                } else if (containsIgnoreCaseAscii(alias, query, qStart, qLen)) {
                    bestAlias = Math.max(bestAlias, 460);
                }
            }
            if (bestAlias > 0) {
                return bestAlias;
            }
            // 4. General substring match across ID, display, category, subcategory
            if (containsIgnoreCaseAscii(clip.lowerId, query, qStart, qLen)) {
                return 520;
            }
            if (containsIgnoreCaseAscii(clip.lowerDisplay, query, qStart, qLen)) {
                return 480;
            }
            if (containsIgnoreCaseAscii(clip.lowerCategory, query, qStart, qLen)
                    || containsIgnoreCaseAscii(clip.lowerSubcategory, query, qStart, qLen)) {
                return 340;
            }
            // 5. Multi-token AND match (space-separated tokens all present across clip fields)
            if (hasSpace(query, qStart, qLen)) {
                return scoreMultiTokenZeroAlloc(clip, query, qStart, qStart + qLen);
            }
            return 0;
        }

        private static int scoreMultiTokenZeroAlloc(IndexedAnimClip clip, String query, int start, int end) {
            int pos = start;
            int tokens = 0;
            while (pos < end) {
                while (pos < end && query.charAt(pos) <= ' ') {
                    pos++;
                }
                if (pos >= end) {
                    break;
                }
                int tStart = pos;
                while (pos < end && query.charAt(pos) > ' ') {
                    pos++;
                }
                int tLen = pos - tStart;
                if (!tokenMatchesClip(clip, query, tStart, tLen)) {
                    return 0;
                }
                tokens++;
            }
            return tokens >= 2 ? (380 + Math.min(80, tokens * 20)) : 0;
        }

        private static boolean tokenMatchesClip(IndexedAnimClip clip, String query, int tStart, int tLen) {
            if (containsIgnoreCaseAscii(clip.lowerId, query, tStart, tLen)
                    || containsIgnoreCaseAscii(clip.lowerDisplay, query, tStart, tLen)
                    || containsIgnoreCaseAscii(clip.lowerCategory, query, tStart, tLen)
                    || containsIgnoreCaseAscii(clip.lowerSubcategory, query, tStart, tLen)) {
                return true;
            }
            String[] aliases = clip.lowerAliases;
            for (int i = 0; i < aliases.length; i++) {
                if (containsIgnoreCaseAscii(aliases[i], query, tStart, tLen)) {
                    return true;
                }
            }
            return false;
        }
    }

    private static String formatCategoryShort(String category) {
        if (category == null || category.isEmpty()) {
            return "Other";
        }
        return switch (category) {
            case "affection" -> "Affection";
            case "dance_pop" -> "Pop";
            case "dance_cute" -> "Cute";
            case "dance_electronic" -> "Electro";
            case "dance_classical" -> "Classic";
            case "dance_hiphop" -> "HipHop";
            case "dance_acrobatic" -> "Acro";
            case "locomotion" -> "Move";
            case "work" -> "Work";
            case "combat_melee" -> "Melee";
            case "combat_ranged" -> "Ranged";
            case "survival" -> "Survival";
            case "social" -> "Social";
            case "emotional" -> "Emotion";
            case "relax" -> "Relax";
            case "fantasy" -> "Fantasy";
            default -> category;
        };
    }

    private static int categoryAccentColor(String category) {
        if (category == null) {
            return 0xFF38BDF8;
        }
        return switch (category) {
            case "affection" -> 0xFFFF2E88;
            case "dance_pop", "dance_cute", "dance_electronic",
                 "dance_classical", "dance_hiphop", "dance_acrobatic" -> 0xFFA855F7;
            case "combat_melee", "combat_ranged" -> 0xFFEF4444;
            case "work" -> 0xFFF59E0B;
            case "social" -> 0xFF22C55E;
            case "emotional" -> 0xFF38BDF8;
            case "relax" -> 0xFF2DD4BF;
            case "fantasy" -> 0xFF818CF8;
            case "locomotion" -> 0xFF60A5FA;
            case "survival" -> 0xFF84CC16;
            default -> 0xFF00E5FF;
        };
    }

    private static long asciiCharMask(String lower) {
        long mask = 0L;
        for (int i = 0, n = lower.length(); i < n; i++) {
            mask |= charBit(lower.charAt(i));
        }
        return mask;
    }

    private static long asciiQueryMask(String query, int start, int end) {
        long mask = 0L;
        for (int i = start; i < end; i++) {
            char c = toLowerAscii(query.charAt(i));
            if (c != ' ' && c != '_' && c != '-') {
                mask |= charBit(c);
            }
        }
        return mask;
    }

    private static long charBit(char c) {
        if (c >= 'a' && c <= 'z') {
            return 1L << (c - 'a');
        }
        if (c >= '0' && c <= '9') {
            return 1L << (26 + (c - '0'));
        }
        return 0L;
    }

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
    }

    private static int trimStart(String s) {
        int i = 0;
        int len = s.length();
        while (i < len && s.charAt(i) <= ' ') {
            i++;
        }
        return i;
    }

    private static int trimEnd(String s, int start) {
        int end = s.length();
        while (end > start && s.charAt(end - 1) <= ' ') {
            end--;
        }
        return end;
    }

    private static boolean hasSpace(String s, int start, int len) {
        int end = start + len;
        for (int i = start; i < end; i++) {
            if (s.charAt(i) <= ' ') {
                return true;
            }
        }
        return false;
    }

    private static boolean equalsIgnoreCaseAscii(String lowerHay, String query, int qStart, int qLen) {
        if (lowerHay.length() != qLen) {
            return false;
        }
        for (int i = 0; i < qLen; i++) {
            if (lowerHay.charAt(i) != toLowerAscii(query.charAt(qStart + i))) {
                return false;
            }
        }
        return true;
    }

    private static boolean startsWithIgnoreCaseAscii(String lowerHay, String query, int qStart, int qLen) {
        if (lowerHay.length() < qLen) {
            return false;
        }
        for (int i = 0; i < qLen; i++) {
            if (lowerHay.charAt(i) != toLowerAscii(query.charAt(qStart + i))) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsSegmentPrefixAscii(String lowerHay, String query, int qStart, int qLen) {
        int hLen = lowerHay.length();
        if (hLen < qLen) {
            return false;
        }
        char first = toLowerAscii(query.charAt(qStart));
        for (int i = 0; i + qLen <= hLen; i++) {
            if (i > 0) {
                char prev = lowerHay.charAt(i - 1);
                if (prev != '_' && prev != ' ' && prev != '-' && prev != '/') {
                    continue;
                }
            }
            if (lowerHay.charAt(i) == first && regionMatchesLowerAscii(lowerHay, i, query, qStart, qLen)) {
                return true;
            }
        }
        return false;
    }

    private static boolean containsIgnoreCaseAscii(String lowerHay, String query, int qStart, int qLen) {
        int hLen = lowerHay.length();
        if (qLen == 0) {
            return true;
        }
        if (hLen < qLen) {
            return false;
        }
        char first = toLowerAscii(query.charAt(qStart));
        int max = hLen - qLen;
        for (int i = 0; i <= max; i++) {
            if (lowerHay.charAt(i) == first && regionMatchesLowerAscii(lowerHay, i, query, qStart, qLen)) {
                return true;
            }
        }
        return false;
    }

    private static boolean regionMatchesLowerAscii(String lowerHay, int hOff, String query, int qStart, int qLen) {
        for (int j = 1; j < qLen; j++) {
            if (lowerHay.charAt(hOff + j) != toLowerAscii(query.charAt(qStart + j))) {
                return false;
            }
        }
        return true;
    }
}
