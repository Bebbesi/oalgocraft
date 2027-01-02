package com.latexcraft.v2.client.fx;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.client.ui.LatexUiKit;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.resources.Identifier;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.player.Player;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.gui.HudLayer;
import net.neoforged.neoforge.client.gui.VanillaHudLayers;

/**
 * Subtle, crisp, non-intrusive glossy rubber-membrane HUD border/vignette &amp; tiny status sheen
 * rendered when the local player has {@code rubberscreen}, {@code goo_coated_black},
 * {@code goo_coated_white}, or {@code rubber_caged}.
 *
 * <p>Uses NeoForge 26.4 {@link RegisterHudLayersEvent} + {@link HudLayer} +
 * {@link GuiGraphicsExtractor} (matching {@code GasMaskHudOverlay}), respects F1 / hidden HUD
 * ({@code mc.gui.hud.isHidden()}), and draws purely via {@code fill}/{@code fillGradient} with
 * zero custom GL state or missing-texture risk.
 */
public final class RubberscreenHudOverlay implements HudLayer {
    public static final Identifier LAYER_ID = ModIdsV2.id("rubberscreen_hud_overlay");
    public static final RubberscreenHudOverlay INSTANCE = new RubberscreenHudOverlay();

    // Render-thread intra-tick cache (avoids allocating CoatingFxState on every 120-240 FPS frame)
    private int lastEntityId = Integer.MIN_VALUE;
    private int lastTickCount = Integer.MIN_VALUE;
    private boolean lastBlack;
    private int lastBlackTicks;
    private boolean lastWhite;
    private int lastWhiteTicks;
    private boolean lastScreen;
    private int lastScreenTicks;
    private boolean lastCaged;
    private CoatingFxState cachedFx = CoatingFxState.NONE;

    private RubberscreenHudOverlay() {}

    /** Mod-bus hook for {@link RegisterHudLayersEvent}. */
    public static void onRegisterHudLayers(RegisterHudLayersEvent event) {
        event.registerAbove(VanillaHudLayers.CAMERA_OVERLAYS, LAYER_ID, INSTANCE);
    }

    @Override
    public void render(GuiGraphicsExtractor guiGraphics) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || mc.gui == null || mc.gui.hud == null) {
            return;
        }
        // Respect F1 / hidden HUD
        if (mc.gui.hud.isHidden()) {
            return;
        }

        int width = guiGraphics.guiWidth();
        int height = guiGraphics.guiHeight();
        if (width <= 0 || height <= 0) {
            return;
        }

        Player player = mc.player;
        if (player.getActiveEffectsMap().isEmpty()) {
            return;
        }
        MobEffectInstance blackInst = player.getEffect(ModEffectsV2.GOO_COATED_BLACK);
        MobEffectInstance whiteInst = player.getEffect(ModEffectsV2.GOO_COATED_WHITE);
        MobEffectInstance screenInst = player.getEffect(ModEffectsV2.RUBBERSCREEN);
        boolean black = blackInst != null;
        boolean white = whiteInst != null;
        boolean screen = screenInst != null;
        boolean caged = ModEffectsV2.isRubberCaged(player);
        if (!black && !white && !screen && !caged) {
            return;
        }

        int blackTicks = black ? blackInst.getDuration() : LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int whiteTicks = white ? whiteInst.getDuration() : LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int screenTicks = screen ? screenInst.getDuration() : LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS;
        int tickCount = player.tickCount;
        float timeSeconds = tickCount / (float) LatexV2Contracts.TICKS_PER_SECOND;

        int entityId = player.getId();
        CoatingFxState fx;
        if (entityId == lastEntityId
                && tickCount == lastTickCount
                && black == lastBlack
                && blackTicks == lastBlackTicks
                && white == lastWhite
                && whiteTicks == lastWhiteTicks
                && screen == lastScreen
                && screenTicks == lastScreenTicks
                && caged == lastCaged) {
            fx = cachedFx;
        } else {
            fx = CoatingFxState.resolve(
                    black, blackTicks,
                    white, whiteTicks,
                    screen, screenTicks,
                    caged,
                    timeSeconds);
            lastEntityId = entityId;
            lastTickCount = tickCount;
            lastBlack = black;
            lastBlackTicks = blackTicks;
            lastWhite = white;
            lastWhiteTicks = whiteTicks;
            lastScreen = screen;
            lastScreenTicks = screenTicks;
            lastCaged = caged;
            cachedFx = fx;
        }
        if (!fx.hasHudOverlay()) {
            return;
        }

        // Priority for HUD rim tint: rubber_caged > rubberscreen > black_latex > white_latex
        CoatingFxState.CoatingKind hudKind = caged
                ? CoatingFxState.CoatingKind.CAGED_RUBBER
                : (screen ? CoatingFxState.CoatingKind.IRIDESCENT_RUBBERSCREEN : fx.primaryKind());

        int edgeArgb = CoatingFxState.computeHudBorderArgb(hudKind, fx.hudVignetteAlpha(), timeSeconds);
        int clearArgb = edgeArgb & 0x00FFFFFF;

        // Subtle edge bands leaving >85% of the screen center completely clear
        int topBand = Math.max(8, height / 14);
        int bottomBand = Math.max(10, height / 12);
        int sideBand = Math.max(6, width / 26);

        guiGraphics.fillGradient(0, 0, width, topBand, edgeArgb, clearArgb);
        guiGraphics.fillGradient(0, height - bottomBand, width, height, clearArgb, edgeArgb);

        // Smooth 4-strip horizontal alpha feathering on side edges (eliminates hard vertical HUD seams)
        LatexUiKit.drawFeatheredSideVignette(
                guiGraphics,
                width,
                height,
                topBand,
                bottomBand,
                sideBand,
                edgeArgb & 0x00FFFFFF,
                fx.hudVignetteAlpha() * 0.55f
        );

        // Crisp 1-2px glossy specular rim hairline along the outer border
        int rimRgb = screen
                ? (CoatingFxState.computeIridescentArgb(timeSeconds, 1.0f) & 0x00FFFFFF)
                : (caged ? 0xA855F7 : (white ? 0xFFFFFF : 0x8BA6D8));
        int rimArgb = CoatingFxState.withAlpha(rimRgb, Math.min(0.42f, fx.hudVignetteAlpha() * 0.9f));
        guiGraphics.fill(0, 0, width, 2, rimArgb);
        guiGraphics.fill(0, height - 2, width, height, rimArgb);
        guiGraphics.fill(0, 2, 2, height - 2, rimArgb);
        guiGraphics.fill(width - 2, 2, width, height - 2, rimArgb);

        // Tiny glossy top-center status sheen bar when rubberscreen shield is active
        if (screen) {
            int barWidth = Math.min(96, Math.max(40, width / 8));
            int barX0 = (width - barWidth) / 2;
            int sheenArgb = CoatingFxState.computeIridescentArgb(timeSeconds + 0.6f, 0.55f);
            guiGraphics.fill(barX0, 3, barX0 + barWidth, 5, sheenArgb);
        }
    }
}
