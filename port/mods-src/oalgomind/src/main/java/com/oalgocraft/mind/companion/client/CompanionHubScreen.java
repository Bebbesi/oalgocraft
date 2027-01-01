package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/**
 * Sleek MC 26.4 Companion Selection &amp; Control Hub (inspired by Player2NPC's Character Hub
 * combined with OalgoMind's Debug Deck, plus live rotating 3D FBX avatar preview, Companion
 * Radial Wheel launcher, and FBX Outfit Set / Toggle / Reset &amp; GoGoLoco controls).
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

    private int panelX;
    private int panelY;
    private int panelHeight = PANEL_HEIGHT_BASE;
    private int cardsY;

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
    private EditBox nameBox;

    private Button aiModeBtn;
    private Button skinBtn;
    private Button voiceListenBtn;
    private Button muteMeBtn;
    private Button voiceTestBtn;
    private Button bargeInBtn;
    private Button voiceStopBtn;
    private Button hudBtn;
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
    private Button fbxRadialBtn;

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

        if (this.fbxAvailable) {
            refreshFbxLists();
        }

        int row1Y = this.cardsY + CARD_H + 10;
        this.nameBox = new EditBox(this.font, panelX + 12, row1Y, 134, 20,
                Component.translatable("gui.oalgomind.hub.custom_name"));
        this.nameBox.setMaxLength(28);
        this.nameBox.setHint(Component.translatable("gui.oalgomind.hub.custom_name"));
        this.nameBox.setValue(CompanionClientBridge.defaultDisplayName(selectedPreset));
        addRenderableWidget(this.nameBox);

        this.skinBtn = addRenderableWidget(Button.builder(skinLabel(), btn -> {
            selectedSkin = nextSkin(selectedSkin);
            btn.setMessage(skinLabel());
        }).bounds(panelX + 152, row1Y, 118, 20).build());

        this.aiModeBtn = addRenderableWidget(Button.builder(aiModeLabel(), btn -> {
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

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.summon"), btn -> {
            String fbxArg = fbxAvailable ? (selectedFbxModel.isEmpty() ? CompanionProfile.FBX_MODEL_NONE : selectedFbxModel) : "";
            CompanionClientBridge.sendSummon(selectedPreset, nameBox.getValue(), selectedSkin, selectedAiMode, fbxArg);
            CompanionClientBridge.setLastFeedback("Summon " + effectiveName());
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.dismiss"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendDismiss(target);
            CompanionClientBridge.setLastFeedback("Dismiss " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.teleport"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.teleport", target);
            CompanionClientBridge.setLastFeedback("Teleport " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.follow"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.follow", target);
            CompanionClientBridge.setLastFeedback("Follow " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.stay"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.stay", target);
            CompanionClientBridge.setLastFeedback("Stay " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());
        bx += btnW6 + gap;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.guard"), btn -> {
            String target = currentTargetName();
            CompanionClientBridge.sendSimpleAction("companion.guard", target);
            CompanionClientBridge.setLastFeedback("Guard " + target);
        }).bounds(bx, row2Y, btnW6, 20).build());

        // Row 3: Voice Listen ON/OFF | Mute Me | Inspect Crosshair | Area Lag Audit
        int row3Y = row2Y + 26;
        int wHalf = 93;
        int rx = panelX + 12;

        this.voiceListenBtn = addRenderableWidget(Button.builder(voiceListenLabel(), btn -> {
            boolean next = !CompanionClientBridge.getVoiceStatus().hearingEnabled();
            CompanionClientBridge.sendVoiceListen(next);
            CompanionClientBridge.setLastFeedback(next ? "Voice Listen ON" : "Voice Listen OFF");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        this.muteMeBtn = addRenderableWidget(Button.builder(muteMeLabel(), btn -> {
            boolean next = !CompanionClientBridge.getVoiceStatus().mutedByMe();
            CompanionClientBridge.sendMuteMe(next);
            CompanionClientBridge.setLastFeedback(next ? "Mic muted for AI" : "Mic unmuted for AI");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.inspect"), btn -> {
            CompanionClientBridge.sendInspectCrosshair();
            CompanionClientBridge.setLastFeedback("Inspecting crosshair");
        }).bounds(rx, row3Y, wHalf, 20).build());
        rx += wHalf + 4;

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.audit"), btn -> {
            CompanionClientBridge.sendAreaLagAudit(24);
            CompanionClientBridge.setLastFeedback("Area lag audit requested");
        }).bounds(rx, row3Y, wHalf, 20).build());

        // Row 3v: Per-Companion Voice Test | Barge-In Toggle | Stop Voice
        int row3vY = row3Y + 24;
        int vx = panelX + 12;

        this.voiceTestBtn = addRenderableWidget(Button.builder(
                Component.translatable("gui.oalgomind.hub.btn.voice_test"),
                btn -> {
                    String target = currentTargetName();
                    CompanionClientBridge.sendVoiceTest(target);
                    CompanionClientBridge.setLastFeedback("Voice test -> " + target);
                }
        ).bounds(vx, row3vY, 124, 20).build());
        vx += 128;

        this.bargeInBtn = addRenderableWidget(Button.builder(bargeInLabel(), btn -> {
            selectedBargeIn = !selectedBargeIn;
            String target = currentTargetName();
            CompanionClientBridge.sendVoiceBargeIn(target, selectedBargeIn);
            btn.setMessage(bargeInLabel());
            CompanionClientBridge.setLastFeedback("Barge-In " + (selectedBargeIn ? "ON" : "OFF"));
        }).bounds(vx, row3vY, 126, 20).build());
        vx += 130;

        this.voiceStopBtn = addRenderableWidget(Button.builder(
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

            this.fbxModelBtn = addRenderableWidget(Button.builder(fbxModelLabel(), btn -> {
                cycleFbxModel();
                updateFbxButtonLabels();
            }).bounds(fx, fbxRow1Y, 104, 20).build());
            fx += 108;

            this.fbxOutfitSetBtn = addRenderableWidget(Button.builder(fbxOutfitSetLabel(), btn -> {
                cycleAndApplyOutfitSet();
                btn.setMessage(fbxOutfitSetLabel());
            }).bounds(fx, fbxRow1Y, 114, 20).build());
            fx += 118;

            this.fbxOutfitBtn = addRenderableWidget(Button.builder(fbxOutfitLabel(), btn -> {
                cycleOrToggleFbxOutfit();
                btn.setMessage(fbxOutfitLabel());
            }).bounds(fx, fbxRow1Y, 108, 20).build());
            fx += 112;

            this.fbxResetOutfitBtn = addRenderableWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.fbx.reset"),
                    btn -> resetFbxOutfit()
            ).bounds(fx, fbxRow1Y, 46, 20).build());

            // Row 3c: GoGoLoco Pose | Height (- / 0 / +) | Pose Lock | Auto-Stand
            int fbxRow2Y = fbxRow1Y + 24;
            int gx = panelX + 12;

            this.fbxPoseBtn = addRenderableWidget(Button.builder(fbxPoseLabel(), btn -> {
                cycleFbxPose();
                btn.setMessage(fbxPoseLabel());
            }).bounds(gx, fbxRow2Y, 136, 20).build());
            gx += 140;

            this.gogoHeightDownBtn = addRenderableWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.gogoloco.height_down"),
                    btn -> adjustGoGoHeight(-GOGOLOCO_HEIGHT_STEP)
            ).bounds(gx, fbxRow2Y, 24, 20).build());
            gx += 26;

            this.gogoHeightResetBtn = addRenderableWidget(Button.builder(gogoHeightLabel(), btn -> {
                setGoGoHeight(CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            }).bounds(gx, fbxRow2Y, 62, 20).build());
            gx += 64;

            this.gogoHeightUpBtn = addRenderableWidget(Button.builder(
                    Component.translatable("gui.oalgomind.hub.gogoloco.height_up"),
                    btn -> adjustGoGoHeight(GOGOLOCO_HEIGHT_STEP)
            ).bounds(gx, fbxRow2Y, 24, 20).build());
            gx += 28;

            this.gogoPoseLockBtn = addRenderableWidget(Button.builder(gogoPoseLockLabel(), btn -> {
                selectedPoseLock = !selectedPoseLock;
                pushGoGoLocoState();
                btn.setMessage(gogoPoseLockLabel());
            }).bounds(gx, fbxRow2Y, 66, 20).build());
            gx += 70;

            this.gogoAutoStandBtn = addRenderableWidget(Button.builder(gogoAutoStandLabel(), btn -> {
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

        // Row 4: HUD toggle + optional Customize Avatar (Radial) + Close
        int row4Y = panelY + panelHeight - 28;
        this.hudBtn = addRenderableWidget(Button.builder(hudLabel(), btn -> {
            CompanionClientBridge.toggleHudVisible();
            btn.setMessage(hudLabel());
        }).bounds(panelX + 12, row4Y, 80, 20).build());

        if (this.fbxAvailable && FbxCompanionBridge.supportsEntityRadialMenu()) {
            if (this.previewVisible) {
                this.fbxRadialBtn = addRenderableWidget(Button.builder(
                        Component.translatable("gui.oalgomind.hub.btn.radial"),
                        btn -> openCompanionRadial()
                ).bounds(previewX + 6, previewY + previewHeight - 28, previewWidth - 12, 20).build());
            } else {
                int radialW = 136;
                this.fbxRadialBtn = addRenderableWidget(Button.builder(
                        Component.translatable("gui.oalgomind.hub.btn.radial"),
                        btn -> openCompanionRadial()
                ).bounds(panelX + (PANEL_WIDTH - radialW) / 2, row4Y, radialW, 20).build());
            }
        } else {
            this.fbxRadialBtn = null;
        }

        addRenderableWidget(Button.builder(Component.translatable("gui.oalgomind.hub.btn.close"), btn -> onClose())
                .bounds(panelX + PANEL_WIDTH - 92, row4Y, 80, 20).build());
    }

    @Override
    public void tick() {
        super.tick();
        if (voiceListenBtn != null) {
            voiceListenBtn.setMessage(voiceListenLabel());
        }
        if (muteMeBtn != null) {
            muteMeBtn.setMessage(muteMeLabel());
        }
        if (hudBtn != null) {
            hudBtn.setMessage(hudLabel());
        }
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

        // Header title & live badges
        gui.text(this.font, this.title, panelX + 12, panelY + 10, 0xFFF8FAFC, true);
        gui.text(this.font, Component.translatable("gui.oalgomind.hub.subtitle"),
                panelX + 12, panelY + 22, 0xFF94A3B8, false);

        VoiceStatus voice = CompanionClientBridge.getVoiceStatus();
        String svcText = Component.translatable(
                voice.available() ? "gui.oalgomind.hub.voice_ready" : "gui.oalgomind.hub.voice_offline"
        ).getString();
        int svcColor = voice.available() ? 0xFF22C55E : 0xFF94A3B8;
        int svcW = this.font.width(svcText);
        gui.text(this.font, svcText, panelX + PANEL_WIDTH - svcW - 12, panelY + 10, svcColor, false);

        List<CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
        String activeText = Component.translatable("gui.oalgomind.hub.active_count", roster.size()).getString();
        int actW = this.font.width(activeText);
        gui.text(this.font, activeText, panelX + PANEL_WIDTH - actW - 12, panelY + 22, 0xFF38BDF8, false);

        // 6 Preset Cards (clickable portraits drawn directly from the 64x64 companion skin PNGs!)
        int cx = panelX + 9;
        for (String presetId : CompanionClientBridge.PRESET_IDS) {
            boolean selected = presetId.equals(selectedPreset);
            int accent = CompanionClientBridge.presetAccentColor(presetId);
            int bg = selected ? 0xFF1E293B : 0xFF111A2E;
            gui.fill(cx, cardsY, cx + CARD_W, cardsY + CARD_H, bg);
            gui.outline(cx, cardsY, CARD_W, CARD_H, selected ? accent : 0xFF334155);
            if (selected) {
                gui.fill(cx, cardsY, cx + CARD_W, cardsY + 2, accent);
            }

            // Render crisp 24x24 face + hat overlay directly from companion skin texture (UV 8..16, 40..48)
            Identifier tex = CompanionClientBridge.skinTexture(presetId);
            int headX = cx + (CARD_W - 24) / 2;
            int headY = cardsY + 8;
            gui.fill(headX - 1, headY - 1, headX + 25, headY + 25, 0xFF090D16);
            gui.blit(tex, headX, headY, headX + 24, headY + 24,
                    8f / 64f, 16f / 64f, 8f / 64f, 16f / 64f);
            gui.blit(tex, headX, headY, headX + 24, headY + 24,
                    40f / 64f, 48f / 64f, 8f / 64f, 16f / 64f);

            String label = Component.translatable("gui.oalgomind.hub.preset." + presetId).getString();
            String role = Component.translatable("gui.oalgomind.hub.role." + presetId).getString();
            gui.centeredText(this.font, label, cx + CARD_W / 2, cardsY + 37,
                    selected ? 0xFFFFFFFF : 0xFFCBD5E1);
            gui.centeredText(this.font, role, cx + CARD_W / 2, cardsY + 49, accent);

            // Active dot if a companion with this skin/preset is currently spawned
            if (hasActiveWithSkin(roster, presetId)) {
                gui.fill(cx + CARD_W - 8, cardsY + 5, cx + CARD_W - 4, cardsY + 9, 0xFF22C55E);
            }

            cx += CARD_W + CARD_GAP;
        }

        // Optional Side Panel: Live Rotating 3D FBX Avatar Preview
        if (this.previewVisible) {
            renderPreviewPanel(gui);
        }

        // Render widgets (buttons + EditBox)
        super.extractRenderState(gui);

        // Footer status / feedback line between HUD and Close buttons (only when Radial button isn't occupying that slot)
        int row4Y = panelY + panelHeight - 28;
        if (this.previewVisible || this.fbxRadialBtn == null) {
            String feedback = CompanionClientBridge.getLastFeedback();
            if (feedback == null || feedback.isBlank()) {
                feedback = voice.lastHeardSnippet();
            }
            if (feedback != null && !feedback.isBlank()) {
                gui.centeredText(this.font, truncate(feedback, 206), panelX + PANEL_WIDTH / 2, row4Y + 6, 0xFF93C5FD);
            }
        }

        // Compact active roster line just above footer
        int infoY = row4Y - 14;
        if (!roster.isEmpty()) {
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < Math.min(3, roster.size()); i++) {
                CompanionRosterEntry e = roster.get(i);
                if (i > 0) {
                    sb.append("  |  ");
                }
                sb.append(e.name()).append(" ").append(String.format(Locale.ROOT, "%.0fHP", e.health()));
                if (e.speaking()) {
                    sb.append(" \u266A");
                }
            }
            gui.centeredText(this.font, truncate(sb.toString(), PANEL_WIDTH - 24),
                    panelX + PANEL_WIDTH / 2, infoY, 0xFFCBD5E1);
        }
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

        // Header: Companion name & active model badge
        String headerName = truncate(effectiveName(), previewWidth - 14);
        gui.centeredText(this.font, headerName, previewX + previewWidth / 2, previewY + 8, 0xFFF8FAFC);
        String modelLabel = selectedFbxModel.isEmpty()
                ? Component.translatable("gui.oalgomind.hub.preview.png_mode").getString()
                : truncate(selectedFbxModel, previewWidth - 14);
        gui.centeredText(this.font, modelLabel, previewX + previewWidth / 2, previewY + 18, 0xFF38BDF8);

        // Inner stage viewport
        gui.fill(vpX, vpY, vpX + vpW, vpY + vpH, 0xFF090D16);
        gui.outline(vpX, vpY, vpW, vpH, draggingPreview ? 0xFF00E5FF : 0xFF1E293B);

        // Resolve live companion state (entity > roster > preview defaults)
        String target = currentTargetName();
        OalgoCompanionEntity live = CompanionClientSetup.findClientCompanion(this.minecraft, target);
        Optional<CompanionRosterEntry> rosterEntry = CompanionClientBridge.findByNameOrUuid(target);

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
            previewUuid = parseUuidOrFallback(entry.uuid(), selectedPreset);
            previewModel = !selectedFbxModel.isEmpty()
                    ? selectedFbxModel
                    : FbxCompanionBridge.resolveEffectiveModel(entry.fbxModel());
            previewPose = !selectedFbxPose.isEmpty()
                    ? selectedFbxPose
                    : CompanionProfile.normalizeFbxPose(entry.fbxPose());
            previewOverrides = CompanionProfile.parseFbxMenuOverrides(entry.fbxMenuJson());
        } else {
            previewUuid = parseUuidOrFallback("", selectedPreset);
            previewModel = selectedFbxModel;
            previewPose = selectedFbxPose;
            previewOverrides = Map.of();
        }

        boolean rendered3d = false;
        if (!previewModel.isEmpty()) {
            FbxCompanionBridge.setEntityGoGoLoco(previewUuid, previewPose, selectedHeightOffset, selectedPoseLock);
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
            Component fallbackNote = previewModel.isEmpty()
                    ? Component.translatable("gui.oalgomind.hub.preview.png_mode")
                    : Component.translatable("gui.oalgomind.hub.preview.loading");
            gui.centeredText(this.font, fallbackNote, vpX + vpW / 2, headY + headSize + 8, 0xFF94A3B8);
        }

        // Subtle drag-to-rotate hint between viewport and Radial button
        int hintY = vpY + vpH + 4;
        String hint = Component.translatable("gui.oalgomind.hub.preview.drag_hint").getString();
        gui.centeredText(this.font, truncate(hint, previewWidth - 10),
                previewX + previewWidth / 2, hintY, 0xFF94A3B8);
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
        for (CompanionRosterEntry entry : roster) {
            if (skinId.equalsIgnoreCase(entry.skinId())) {
                return true;
            }
        }
        return false;
    }

    private String truncate(String text, int maxWidth) {
        if (text == null || this.font.width(text) <= maxWidth) {
            return text != null ? text : "";
        }
        String ell = "...";
        int target = Math.max(0, maxWidth - this.font.width(ell));
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            if (this.font.width(sb.toString() + ch) > target) {
                break;
            }
            sb.append(ch);
        }
        return sb.append(ell).toString();
    }
}
