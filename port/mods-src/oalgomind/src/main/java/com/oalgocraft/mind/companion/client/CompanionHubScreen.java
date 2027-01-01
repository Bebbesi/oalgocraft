package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.VoiceStatus;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/**
 * Sleek MC 26.4 Companion Selection &amp; Control Hub (inspired by Player2NPC's Character Hub
 * combined with OalgoMind's Debug Deck).
 */
public final class CompanionHubScreen extends Screen {
    private static final int PANEL_WIDTH = 408;
    private static final int PANEL_HEIGHT_BASE = 246;
    private static final int PANEL_HEIGHT_FBX = 274;
    private static final int CARD_W = 60;
    private static final int CARD_H = 66;
    private static final int CARD_GAP = 6;

    private int panelX;
    private int panelY;
    private int panelHeight = PANEL_HEIGHT_BASE;
    private int cardsY;

    private String selectedPreset = "kaira";
    private String selectedSkin = "kaira";
    private String selectedAiMode = "hybrid";
    private boolean fbxAvailable = false;
    private List<String> availableFbxModels = List.of();
    private List<String> availableFbxOutfits = List.of();
    private List<String> availableFbxPoses = List.of();
    private String selectedFbxModel = "";
    private int selectedOutfitIndex = 0;
    private boolean selectedOutfitOn = true;
    private String selectedFbxPose = "";
    private EditBox nameBox;

    private Button aiModeBtn;
    private Button skinBtn;
    private Button voiceListenBtn;
    private Button muteMeBtn;
    private Button hudBtn;
    private Button fbxModelBtn;
    private Button fbxOutfitBtn;
    private Button fbxPoseBtn;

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
        } else if (this.fbxAvailable) {
            this.selectedFbxModel = FbxCompanionBridge.resolveEffectiveModel("");
        }
    }

    @Override
    protected void init() {
        super.init();
        this.fbxAvailable = FbxCompanionBridge.isAvailable();
        this.panelHeight = this.fbxAvailable ? PANEL_HEIGHT_FBX : PANEL_HEIGHT_BASE;
        this.panelX = (this.width - PANEL_WIDTH) / 2;
        this.panelY = Math.max(8, (this.height - this.panelHeight) / 2);
        this.cardsY = this.panelY + 38;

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

        // Optional Row 3b: FBXCraft 3D Avatar / Outfit / Pose controls (only when fbxskins is installed)
        if (this.fbxAvailable) {
            int fbxY = row3Y + 26;
            int w3 = 125;
            int fx = panelX + 12;

            this.fbxModelBtn = addRenderableWidget(Button.builder(fbxModelLabel(), btn -> {
                cycleFbxModel();
                btn.setMessage(fbxModelLabel());
                if (this.fbxOutfitBtn != null) {
                    this.fbxOutfitBtn.setMessage(fbxOutfitLabel());
                }
            }).bounds(fx, fbxY, w3, 20).build());
            fx += w3 + 4;

            this.fbxOutfitBtn = addRenderableWidget(Button.builder(fbxOutfitLabel(), btn -> {
                cycleOrToggleFbxOutfit();
                btn.setMessage(fbxOutfitLabel());
            }).bounds(fx, fbxY, w3, 20).build());
            fx += w3 + 4;

            this.fbxPoseBtn = addRenderableWidget(Button.builder(fbxPoseLabel(), btn -> {
                cycleFbxPose();
                btn.setMessage(fbxPoseLabel());
            }).bounds(fx, fbxY, w3 + 1, 20).build());
        } else {
            this.fbxModelBtn = null;
            this.fbxOutfitBtn = null;
            this.fbxPoseBtn = null;
        }

        // Row 4: HUD toggle + Close
        int row4Y = panelY + panelHeight - 28;
        this.hudBtn = addRenderableWidget(Button.builder(hudLabel(), btn -> {
            CompanionClientBridge.toggleHudVisible();
            btn.setMessage(hudLabel());
        }).bounds(panelX + 12, row4Y, 80, 20).build());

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

        // Render widgets (buttons + EditBox)
        super.extractRenderState(gui);

        // Footer status / feedback line between HUD and Close buttons
        int row4Y = panelY + panelHeight - 28;
        String feedback = CompanionClientBridge.getLastFeedback();
        if (feedback == null || feedback.isBlank()) {
            feedback = voice.lastHeardSnippet();
        }
        if (feedback != null && !feedback.isBlank()) {
            gui.centeredText(this.font, truncate(feedback, 206), panelX + PANEL_WIDTH / 2, row4Y + 6, 0xFF93C5FD);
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

    @Override
    public boolean mouseClicked(net.minecraft.client.input.MouseButtonEvent event, boolean doubleClick) {
        double mx = event.x();
        double my = event.y();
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
    public boolean isPauseScreen() {
        return false;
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
            this.availableFbxOutfits = List.of();
            this.selectedOutfitIndex = 0;
            return;
        }
        this.availableFbxOutfits = FbxCompanionBridge.listMenuItems(selectedFbxModel);
        if (this.selectedOutfitIndex >= this.availableFbxOutfits.size()) {
            this.selectedOutfitIndex = 0;
        }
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

    private void cycleOrToggleFbxOutfit() {
        if (availableFbxOutfits.isEmpty()) {
            refreshFbxOutfits();
        }
        if (availableFbxOutfits.isEmpty()) {
            CompanionClientBridge.setLastFeedback("No FBX outfits for model");
            return;
        }
        String path = availableFbxOutfits.get(selectedOutfitIndex % availableFbxOutfits.size());
        String target = currentTargetName();
        float nextVal = selectedOutfitOn ? 1.0f : 0.0f;
        // Check synced roster state if available to toggle cleanly.
        CompanionClientBridge.findByNameOrUuid(target).ifPresent(entry -> {
            Map<String, Float> current = CompanionProfile.parseFbxMenuOverrides(entry.fbxMenuJson());
            if (current.containsKey(path)) {
                selectedOutfitOn = current.get(path) < 0.5f;
            }
        });
        nextVal = selectedOutfitOn ? 1.0f : 0.0f;
        selectedOutfitOn = !selectedOutfitOn;
        if (!selectedOutfitOn) {
            // Keep same item once so user can toggle ON then OFF, then advance on next click.
        } else {
            selectedOutfitIndex = (selectedOutfitIndex + 1) % availableFbxOutfits.size();
        }
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            CompanionClientBridge.sendSetOutfit(target, path, nextVal);
            CompanionClientBridge.setLastFeedback("Outfit " + shortPath(path) + " -> " + (nextVal >= 0.5f ? "ON" : "OFF"));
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
        String target = currentTargetName();
        if (!CompanionClientBridge.getRoster().isEmpty() && !target.isBlank()) {
            String sendVal = selectedFbxPose.isEmpty() ? "none" : selectedFbxPose;
            CompanionClientBridge.sendSetPose(target, sendVal);
            CompanionClientBridge.setLastFeedback("Pose -> " + (selectedFbxPose.isEmpty() ? "Stand" : selectedFbxPose));
        }
    }

    private Component fbxModelLabel() {
        String label = selectedFbxModel.isEmpty()
                ? Component.translatable("gui.oalgomind.hub.fbx.none").getString()
                : truncate(selectedFbxModel, 82);
        return Component.translatable("gui.oalgomind.hub.fbx.avatar", label);
    }

    private Component fbxOutfitLabel() {
        if (availableFbxOutfits.isEmpty()) {
            return Component.translatable("gui.oalgomind.hub.fbx.outfit_none");
        }
        String path = availableFbxOutfits.get(selectedOutfitIndex % availableFbxOutfits.size());
        return Component.translatable("gui.oalgomind.hub.fbx.outfit", truncate(shortPath(path), 74));
    }

    private Component fbxPoseLabel() {
        String label = selectedFbxPose.isEmpty()
                ? Component.translatable("gui.oalgomind.hub.fbx.pose_stand").getString()
                : truncate(selectedFbxPose, 76);
        return Component.translatable("gui.oalgomind.hub.fbx.pose", label);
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
