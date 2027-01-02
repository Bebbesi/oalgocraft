package com.oalgocraft.client.skills;

import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.skills.hud.HudRenderState;
import com.oalgocraft.client.skills.hud.HudText;
import com.oalgocraft.client.skills.hud.SkillsHudRenderer;
import com.oalgocraft.client.skills.model.BranchMeta;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.ConstellationMetaLoader;
import com.oalgocraft.client.skills.model.MockPuffishUiAdapter;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.PuffishBridge;
import com.oalgocraft.client.skills.model.PuffishUiAdapter;
import com.oalgocraft.client.skills.render.ConstellationCanvasRenderer;
import java.util.Optional;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.CharacterEvent;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.client.sounds.SoundManager;
import net.minecraft.core.Holder;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Animated 10-branch Celestial Constellation Skills screen for OalgoCraft ({@code puffish_skills:classes}).
 *
 * <p>Assembles {@link SkillsScreenController}, {@link ConstellationCanvasRenderer}, and
 * {@link SkillsHudRenderer} on pure MC 26.4 {@link GuiGraphicsExtractor} APIs with ZERO OpenGL,
 * GLFW, {@code GlStateManager}, {@code RenderSystem}, {@code BufferBuilder}, {@code Tesselator},
 * or hard {@code net.puffish.*} references.
 *
 * <p>Invoked reflectively from {@code Puffish-Suite-26.4.jar}'s minimal {@code SkillsClientMod}
 * entry hook via {@link #tryCreate(Object, Object, Optional)}. Returns {@code null} cleanly
 * whenever disabled ({@code -Doalgocraft.skills.ui=false}), for non-{@code classes} categories,
 * or if {@code constellation_meta.json} is unavailable, guaranteeing seamless vanilla fallback.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class OalgoSkillsScreen extends Screen {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-skills");
    public static final String REDUCED_MOTION_PROPERTY = "oalgocraft.skills.reducedMotion";

    private static final double MIN_DT_SECONDS = 0.0;
    private static final double MAX_DT_SECONDS = 0.05;
    private static final double DEFAULT_DRAG_DT_SECONDS = 1.0 / 60.0;

    private final SkillsScreenController controller;
    private final ConstellationCanvasRenderer canvasRenderer;
    private final SkillsHudRenderer hudRenderer;

    private long lastFrameNanos;
    private long lastDragNanos;
    private boolean suppressNextChar;

    private OalgoSkillsScreen(
            ConstellationMeta meta,
            PuffishUiAdapter adapter,
            boolean vanillaFallbackAvailable) {
        super(Component.translatable(HudText.KEY_TITLE));
        this.canvasRenderer = new ConstellationCanvasRenderer();
        this.hudRenderer = new SkillsHudRenderer();
        this.controller = new SkillsScreenController(
                meta,
                adapter,
                vanillaFallbackAvailable,
                node -> localizedSearchText(meta, node));
        this.controller.setSoundListener(this::playSoundCue);
        this.controller.setReducedMotion(isReducedMotionEnabled());
        ConstellationCanvasRenderer.syncStarfieldWithMeta(this.controller.starfield(), meta);

        try {
            if (adapter != null) {
                adapter.onScreenOpened();
            }
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-skills] onScreenOpened notification skipped: {}", t.toString());
        }
        this.controller.refreshSnapshot(System.currentTimeMillis());
    }

    /**
     * Primary reflective entrypoint called by {@code patch_puffish_skills_ui_hook_26_4.py}
     * inside {@code SkillsClientMod.openScreen(Optional)}.
     *
     * @return a ready {@link OalgoSkillsScreen}, or {@code null} to fall back cleanly to vanilla Puffish
     */
    public static Screen tryCreate(
            Object skillsClientMod,
            Object screenData,
            Optional<Identifier> requestedCategoryId) {
        try {
            if (!PuffishBridge.isEnabled()) {
                return null;
            }
            if (!PuffishBridge.shouldIntercept(skillsClientMod, screenData, requestedCategoryId)) {
                return null;
            }
            ConstellationMeta meta = ConstellationMetaLoader.load();
            if (meta == null || meta.isEmpty()) {
                LOGGER.debug("[oalgocraft-skills] constellation_meta.json missing/empty; falling back to vanilla UI");
                return null;
            }
            PuffishUiAdapter adapter = PuffishBridge.createAdapter(
                    skillsClientMod, screenData, requestedCategoryId);
            if (adapter == null || !adapter.isEnabled()) {
                return null;
            }
            return new OalgoSkillsScreen(meta, adapter, true);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed creating OalgoSkillsScreen; falling back to vanilla UI: {}",
                    t.toString());
            return null;
        }
    }

    /** Convenience 2-argument overload delegating to {@link #tryCreate(Object, Object, Optional)}. */
    public static Screen tryCreate(Object puffishHandle, Optional<Identifier> requestedCategoryId) {
        return tryCreate(puffishHandle, null, requestedCategoryId);
    }

    /** Creates a screen backed by an explicit {@link PuffishUiAdapter} (tests or custom preview sessions). */
    public static OalgoSkillsScreen createWithAdapter(ConstellationMeta meta, PuffishUiAdapter adapter) {
        if (meta == null || meta.isEmpty() || adapter == null || !adapter.isEnabled()) {
            return null;
        }
        return new OalgoSkillsScreen(meta, adapter, false);
    }

    /** Creates an offline demo preview screen from loaded {@code constellation_meta.json} (or {@code null} if absent). */
    public static OalgoSkillsScreen createPreview() {
        try {
            if (!PuffishBridge.isEnabled()) {
                return null;
            }
            ConstellationMeta meta = ConstellationMetaLoader.load();
            if (meta == null || meta.isEmpty()) {
                return null;
            }
            return new OalgoSkillsScreen(meta, MockPuffishUiAdapter.demo(meta), false);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-skills] Failed creating preview OalgoSkillsScreen: {}", t.toString());
            return null;
        }
    }

    /** Clears cached constellation metadata on world/server disconnect (zero edits to {@code OalgoCraftClient}). */
    @SubscribeEvent
    public static void onClientLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        ConstellationMetaLoader.clearCache();
    }

    /** Allows external packet callbacks or tests to trigger an immediate snapshot sync. */
    public void notifyStateChanged() {
        controller.refreshSnapshot(System.currentTimeMillis());
    }

    public SkillsScreenController controller() {
        return controller;
    }

    // ---- Screen Lifecycle ----

    @Override
    protected void init() {
        super.init();
        controller.onViewportChanged(this.width, this.height);
        lastFrameNanos = System.nanoTime();
        lastDragNanos = lastFrameNanos;
    }

    @Override
    public void resize(int width, int height) {
        super.resize(width, height);
        controller.onViewportChanged(width, height);
    }

    @Override
    public void tick() {
        super.tick();
        controller.onClientTick(System.currentTimeMillis());
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    @Override
    public void onClose() {
        if (this.minecraft != null && this.minecraft.gui != null) {
            this.minecraft.gui.setScreen(null);
        }
    }

    @Override
    public void removed() {
        super.removed();
        canvasRenderer.clearTextureCache();
        controller.dispose();
    }

    // ---- Pure MC 26.4 GuiGraphicsExtractor Rendering ----

    @Override
    public void extractBackground(GuiGraphicsExtractor gui) {
        // Rendered seamlessly inside extractRenderState by ConstellationCanvasRenderer
        // without running Minecraft's full-screen world blur shader.
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor gui) {
        long nowNanos = System.nanoTime();
        double dt = lastFrameNanos == 0L
                ? DEFAULT_DRAG_DT_SECONDS
                : Math.max(MIN_DT_SECONDS, Math.min(MAX_DT_SECONDS, (nowNanos - lastFrameNanos) * 1.0e-9));
        lastFrameNanos = nowNanos;

        int vpW = gui.guiWidth() > 0 ? gui.guiWidth() : this.width;
        int vpH = gui.guiHeight() > 0 ? gui.guiHeight() : this.height;
        if (vpW != controller.viewportWidth() || vpH != controller.viewportHeight()) {
            controller.onViewportChanged(vpW, vpH);
        }

        controller.stepAnimation(dt);

        int mouseX = gui.mouseX();
        int mouseY = gui.mouseY();
        controller.updateHover(mouseX, mouseY);
        HudRenderState hudState = controller.buildHudRenderState();

        // Layer 1: Full-bleed animated celestial constellation canvas
        canvasRenderer.render(
                gui,
                this.font,
                controller.meta(),
                controller.snapshot(),
                controller.camera(),
                controller.starfield(),
                controller.pulses(),
                controller.clock(),
                controller.buildCanvasContext());

        // Layer 2: Glassmorphic HUD chrome, rich node tooltips & reset confirmation modal
        gui.nextStratum();
        hudRenderer.render(
                gui,
                this.font,
                controller.layout(),
                controller.meta(),
                controller.snapshot(),
                controller.clock(),
                hudState,
                mouseX,
                mouseY);

        super.extractRenderState(gui);
    }

    // ---- MC 26.4 Mouse & Keyboard Input (SDL3 InputConstants) ----

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean isDoubleClick) {
        if (event == null) {
            return false;
        }
        lastDragNanos = System.nanoTime();
        if (controller.handleMousePress(
                event.x(),
                event.y(),
                event.isLeftMouse(),
                event.isMiddleMouse(),
                isDoubleClick,
                System.currentTimeMillis())) {
            return true;
        }
        return super.mouseClicked(event, isDoubleClick);
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dragX, double dragY) {
        if (event == null) {
            return false;
        }
        long nowNanos = System.nanoTime();
        double dt = lastDragNanos == 0L
                ? DEFAULT_DRAG_DT_SECONDS
                : Math.max(1.0e-3, Math.min(MAX_DT_SECONDS, (nowNanos - lastDragNanos) * 1.0e-9));
        lastDragNanos = nowNanos;
        if (controller.handleMouseDrag(event.x(), event.y(), dragX, dragY, dt)) {
            return true;
        }
        return super.mouseDragged(event, dragX, dragY);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        if (event == null) {
            return false;
        }
        if (controller.handleMouseRelease(
                event.x(),
                event.y(),
                event.isLeftMouse(),
                event.isMiddleMouse(),
                System.currentTimeMillis())) {
            return true;
        }
        return super.mouseReleased(event);
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double scrollX, double scrollY) {
        if (controller.handleMouseScroll(mouseX, mouseY, scrollY)) {
            return true;
        }
        return super.mouseScrolled(mouseX, mouseY, scrollX, scrollY);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        if (event == null) {
            return false;
        }
        suppressNextChar = false;

        // 1. Esc cascade: cancel reset modal -> clear/unfocus search -> close screen
        if (event.isEscape()) {
            if (!controller.handleEscape()) {
                onClose();
            }
            return true;
        }

        // 2. Capture all keys while Reset Confirmation modal is open
        if (controller.isResetConfirmOpen()) {
            if (event.isConfirmation()) {
                controller.confirmReset(System.currentTimeMillis());
            }
            return true;
        }

        // 3. Ctrl+F focuses search bar from anywhere
        if (event.hasControlDown()
                && (event.key() == InputConstants.KEY_F || event.keycode() == InputConstants.KEYCODE_F)) {
            controller.setSearchFocused(true);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            suppressNextChar = true;
            return true;
        }

        int key = event.key();

        // 4. Focused search bar input & Enter/Shift+Enter live match cycling
        if (controller.isSearchFocused()) {
            if (event.isConfirmation()) {
                if (controller.hasSearchQuery()) {
                    controller.cycleSearchMatch(event.hasShiftDown());
                } else {
                    controller.setSearchFocused(false);
                }
                return true;
            }
            if (key == InputConstants.KEY_BACKSPACE) {
                controller.backspaceSearch(event.hasControlDown());
                return true;
            }
            if (key == InputConstants.KEY_DELETE) {
                controller.clearSearch();
                return true;
            }
            if (event.isCycleFocus()) {
                controller.setSearchFocused(false);
                controller.cycleFocusTab(event.hasShiftDown());
                return true;
            }
            if (event.isDown()) {
                if (controller.hasSearchQuery() && controller.searchMatchCount() > 0) {
                    controller.cycleSearchMatch(false);
                } else {
                    controller.setSearchFocused(false);
                    controller.navigateDirection(0, 1);
                }
                return true;
            }
            if (event.isUp()) {
                if (controller.hasSearchQuery() && controller.searchMatchCount() > 0) {
                    controller.cycleSearchMatch(true);
                } else {
                    controller.setSearchFocused(false);
                    controller.navigateDirection(0, -1);
                }
                return true;
            }
            return super.keyPressed(event);
        }

        // 5. Global canvas shortcuts & full keyboard navigation
        boolean noMods = !event.hasControlDown() && !event.hasAltDown();

        if (noMods && key == InputConstants.KEY_SLASH) {
            controller.setSearchFocused(true);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            suppressNextChar = true;
            return true;
        }

        if (event.isCycleFocus()) {
            controller.cycleFocusTab(event.hasShiftDown());
            return true;
        }

        if (event.isSelection() || event.isConfirmation() || key == InputConstants.KEY_SPACE) {
            if (key == InputConstants.KEY_SPACE) {
                suppressNextChar = true;
            }
            controller.activateFocusedNode(System.currentTimeMillis());
            return true;
        }

        // Arrow / WASD directional jump to nearest node in direction
        if (event.isUp() || (noMods && key == InputConstants.KEY_W)) {
            if (key == InputConstants.KEY_W) {
                suppressNextChar = true;
            }
            controller.navigateDirection(0, -1);
            return true;
        }
        if (event.isDown() || (noMods && key == InputConstants.KEY_S)) {
            if (key == InputConstants.KEY_S) {
                suppressNextChar = true;
            }
            controller.navigateDirection(0, 1);
            return true;
        }
        if (event.isLeft() || (noMods && key == InputConstants.KEY_A)) {
            if (key == InputConstants.KEY_A) {
                suppressNextChar = true;
            }
            controller.navigateDirection(-1, 0);
            return true;
        }
        if (event.isRight() || (noMods && key == InputConstants.KEY_D)) {
            if (key == InputConstants.KEY_D) {
                suppressNextChar = true;
            }
            controller.navigateDirection(1, 0);
            return true;
        }

        // Home / 0 / Numpad0 fits whole astrolabe
        if (noMods && (key == InputConstants.KEY_HOME
                || key == InputConstants.KEY_0
                || key == InputConstants.KEY_NUMPAD0)) {
            if (key == InputConstants.KEY_0 || key == InputConstants.KEY_NUMPAD0) {
                suppressNextChar = true;
            }
            controller.fitWholeAstrolabe(false);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            return true;
        }

        // + / = zooms in, - zooms out
        if (noMods && (key == InputConstants.KEY_EQUALS || key == InputConstants.KEY_ADD)) {
            suppressNextChar = true;
            controller.zoomStepAroundSafeCenter(1.25);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            return true;
        }
        if (noMods && key == InputConstants.KEY_MINUS) {
            suppressNextChar = true;
            controller.zoomStepAroundSafeCenter(-1.25);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            return true;
        }

        // Puffish open keybind (default K) toggles the screen closed cleanly
        if (noMods && (PuffishBridge.matchesOpenKey(event)
                || (!PuffishBridge.isPuffishAvailable() && key == InputConstants.KEY_K))) {
            suppressNextChar = true;
            onClose();
            return true;
        }

        return super.keyPressed(event);
    }

    @Override
    public boolean charTyped(CharacterEvent event) {
        if (event == null) {
            return false;
        }
        if (controller.isResetConfirmOpen()) {
            return true;
        }
        if (suppressNextChar) {
            suppressNextChar = false;
            return true;
        }
        if (!event.isAllowedChatCharacter()) {
            return false;
        }
        String text = event.codepointAsString();
        if (text == null || text.isEmpty()) {
            return false;
        }
        // Handle '/' on non-US keyboard layouts (e.g. Italian Shift+7) without inserting '/'
        if (!controller.isSearchFocused() && "/".equals(text)) {
            controller.setSearchFocused(true);
            playSoundCue(SkillsScreenController.SoundCue.UI_CLICK);
            return true;
        }
        if (!controller.isSearchFocused()) {
            if (Character.isWhitespace(event.codepoint())) {
                return false;
            }
            controller.setSearchFocused(true);
        }
        controller.appendSearchText(text);
        return true;
    }

    // ---- Celestial UI Audio (MC 26.4 SimpleSoundInstance.forUI(Holder, pitch, volume)) ----

    private void playSoundCue(SkillsScreenController.SoundCue cue) {
        if (cue == null || cue == SkillsScreenController.SoundCue.NONE) {
            return;
        }
        try {
            Minecraft mc = this.minecraft != null ? this.minecraft : Minecraft.getInstance();
            if (mc == null) {
                return;
            }
            SoundManager soundManager = mc.getSoundManager();
            if (soundManager == null) {
                return;
            }
            switch (cue) {
                case UI_CLICK -> playUiSound(soundManager, SoundEvents.UI_BUTTON_CLICK, 1.0f, 0.24f);
                case BRANCH_JUMP -> playUiSound(soundManager, SoundEvents.UI_BUTTON_CLICK, 1.12f, 0.26f);
                case FOCUS_STEP -> playUiSound(soundManager, SoundEvents.UI_BUTTON_CLICK, 1.32f, 0.14f);
                case BLOCKED -> playUiSound(soundManager, SoundEvents.UI_BUTTON_CLICK, 0.65f, 0.18f);
                case UNLOCK_NEXUS -> {
                    playUiSound(soundManager, SoundEvents.NOTE_BLOCK_CHIME, 1.15f, 0.55f);
                    playUiSound(soundManager, Holder.direct(SoundEvents.AMETHYST_BLOCK_CHIME), 1.05f, 0.45f);
                }
                case UNLOCK_MINOR ->
                        playUiSound(soundManager, SoundEvents.NOTE_BLOCK_CHIME, 1.00f, 0.44f);
                case UNLOCK_NOTABLE -> {
                    playUiSound(soundManager, SoundEvents.NOTE_BLOCK_CHIME, 1.22f, 0.50f);
                    playUiSound(soundManager, SoundEvents.NOTE_BLOCK_BELL, 1.22f, 0.22f);
                }
                case UNLOCK_BRIDGE -> {
                    playUiSound(soundManager, SoundEvents.NOTE_BLOCK_CHIME, 1.35f, 0.52f);
                    playUiSound(soundManager, Holder.direct(SoundEvents.AMETHYST_BLOCK_CHIME), 1.28f, 0.35f);
                }
                case UNLOCK_KEYSTONE -> {
                    playUiSound(soundManager, SoundEvents.NOTE_BLOCK_CHIME, 1.50f, 0.55f);
                    playUiSound(soundManager, SoundEvents.UI_TOAST_CHALLENGE_COMPLETE, 1.05f, 0.36f);
                }
                case RESET_CONFIRMED ->
                        playUiSound(soundManager, SoundEvents.BOOK_PAGE_TURN, 0.85f, 0.50f);
                default -> {}
            }
        } catch (Throwable ignored) {
            // Audio failure must never disrupt skills UI interaction.
        }
    }

    private static void playUiSound(
            SoundManager soundManager,
            Holder<SoundEvent> sound,
            float pitch,
            float volume) {
        if (soundManager != null && sound != null) {
            soundManager.play(SimpleSoundInstance.forUI(sound, pitch, volume));
        }
    }

    private static String localizedSearchText(ConstellationMeta meta, NodeMeta node) {
        if (node == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(128);
        String title = HudText.nodeTitle(node, null);
        if (!title.isEmpty()) {
            sb.append(title);
        }
        String desc = HudText.nodeDescription(node, null);
        if (!desc.isEmpty()) {
            sb.append(' ').append(desc);
        }
        BranchMeta branch = meta != null ? meta.branchOrNull(node.branch()) : null;
        if (branch != null) {
            String bTitle = HudText.branchTitle(branch);
            if (!bTitle.isEmpty()) {
                sb.append(' ').append(bTitle);
            }
            String bShort = HudText.branchShort(branch);
            if (!bShort.isEmpty()) {
                sb.append(' ').append(bShort);
            }
        }
        return sb.toString();
    }

    private static boolean isReducedMotionEnabled() {
        String raw = System.getProperty(REDUCED_MOTION_PROPERTY, "false");
        return "true".equalsIgnoreCase(raw == null ? "false" : raw.trim());
    }
}
