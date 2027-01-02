package com.latexcraft.client.fbx;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import com.latexcraft.v3.client.ui.LatexUiKit;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Util;
import net.minecraft.world.item.ItemStack;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.gui.HudLayer;
import net.neoforged.neoforge.client.gui.VanillaHudLayers;

/**
 * Subtle translucent gas-mask visor rim/vignette HUD overlay rendered when the local player wears
 * {@code gas_mask} or {@code tactical_gas_mask} in first-person camera view.
 *
 * <p>Toggleable via {@link ModConfig#enableGasMaskHudOverlay()} and works identically whether or
 * not {@code fbxskins} or {@code curios} is installed.
 */
public final class GasMaskHudOverlay implements HudLayer {
    public static final Identifier LAYER_ID = ModIds.id("gas_mask_hud_overlay");
    public static final Identifier OVERLAY_TEXTURE = ModIds.id("textures/misc/gas_mask_overlay.png");

    public static final GasMaskHudOverlay INSTANCE = new GasMaskHudOverlay();

    /** Subtle visor opacity (0x8C ≈ 55% alpha) so first-person visibility remains clear. */
    private static final int STANDARD_VISOR_TINT = 0x8CFFFFFF;

    /** Cool subtle green-cyan visor rim tint for {@code tactical_gas_mask}. */
    private static final int TACTICAL_VISOR_TINT = 0x8CD8FFF0;

    private static volatile Boolean textureAvailable;

    private GasMaskHudOverlay() {}

    /** Mod-bus event hook for {@link RegisterHudLayersEvent}. */
    public static void onRegisterHudLayers(RegisterHudLayersEvent event) {
        event.registerAbove(VanillaHudLayers.CAMERA_OVERLAYS, LAYER_ID, INSTANCE);
    }

    /** Resets cached texture presence probe on resource reload. */
    public static void invalidateResourceCache() {
        textureAvailable = null;
    }

    @Override
    public void render(GuiGraphicsExtractor guiGraphics) {
        if (!ModConfig.enableGasMaskHudOverlay()) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || mc.options == null) {
            return;
        }
        if (!mc.options.getCameraType().isFirstPerson()) {
            return;
        }
        // Respect F1 / hidden HUD cleanly (matches RubberscreenHudOverlay)
        if (mc.gui != null && mc.gui.hud != null && mc.gui.hud.isHidden()) {
            return;
        }

        ItemStack mask = FbxWearableRenderData.findEquippedGasMask(mc.player);
        if (mask.isEmpty()) {
            return;
        }

        int width = guiGraphics.guiWidth();
        int height = guiGraphics.guiHeight();
        if (width <= 0 || height <= 0) {
            return;
        }

        Identifier maskId = BuiltInRegistries.ITEM.getKey(mask.getItem());
        boolean tactical = FbxWearableSlot.isTacticalGasMaskItem(maskId);

        if (isOverlayTexturePresent(mc)) {
            int tint = tactical ? TACTICAL_VISOR_TINT : STANDARD_VISOR_TINT;
            guiGraphics.blit(
                    GuiPipeline.TEXTURED,
                    OVERLAY_TEXTURE,
                    0, 0,
                    0.0f, 0.0f,
                    width, height,
                    width, height,
                    tint
            );
        } else {
            renderProceduralVisorRim(guiGraphics, width, height, tactical);
        }

        // Sleek non-intrusive filter durability gauge in bottom-right corner when mask filter is worn down
        renderFilterIntegrityPill(guiGraphics, mask, width, height, tactical);
    }

    private static void renderFilterIntegrityPill(
            GuiGraphicsExtractor gui,
            ItemStack mask,
            int screenW,
            int screenH,
            boolean tactical
    ) {
        if (!mask.isDamageableItem() || mask.getMaxDamage() <= 0) {
            return;
        }
        int maxDmg = mask.getMaxDamage();
        int remaining = Math.max(0, maxDmg - mask.getDamageValue());
        if (remaining >= maxDmg) {
            return;
        }
        float ratio = LatexUiKit.clamp01((float) remaining / (float) maxDmg);
        int pillW = 54;
        int pillH = 10;
        int px = screenW - pillW - 8;
        int py = screenH - pillH - 8;

        // Translucent obsidian pill backdrop + steel rim
        gui.fill(px, py, px + pillW, py + pillH, 0xA811141E);
        gui.outline(px, py, pillW, pillH, tactical ? 0xBB3EE0F6 : 0xBB4A5366);

        // Inner progress bar (46x4)
        int barX = px + 4;
        int barY = py + 3;
        int barW = pillW - 8;
        gui.fill(barX, barY, barX + barW, barY + 4, 0xCC0A0C11);
        int fillW = LatexUiKit.scalePixels(remaining, maxDmg, barW);
        int barCol;
        if (ratio <= 0.25F) {
            double pulse = 0.5 + 0.5 * Math.sin(((Util.getMillis() % 600L) * Math.PI * 2.0) / 600.0);
            int alpha = (int) (175.0 + 75.0 * pulse);
            barCol = (alpha << 24) | 0x00EC4034;
        } else if (ratio <= 0.55F) {
            barCol = 0xE8F4AE3A;
        } else {
            barCol = tactical ? 0xE83EE0F6 : 0xE848E494;
        }
        if (fillW > 0) {
            gui.fill(barX, barY, barX + fillW, barY + 4, barCol);
            gui.fill(barX, barY, barX + fillW, barY + 1, 0x44FFFFFF);
        }
    }

    private static boolean isOverlayTexturePresent(Minecraft mc) {
        Boolean cached = textureAvailable;
        if (cached != null) {
            return cached;
        }
        boolean present = mc.getResourceManager().getResource(OVERLAY_TEXTURE).isPresent();
        textureAvailable = present;
        return present;
    }

    /**
     * Subtle procedural edge vignette fallback so the HUD never displays a missing checkerboard
     * texture if a resource pack omits {@code textures/misc/gas_mask_overlay.png}.
     */
    private static void renderProceduralVisorRim(GuiGraphicsExtractor gui, int w, int h, boolean tactical) {
        int edgeColor = tactical ? 0x66061812 : 0x66080A0D;
        int clearColor = tactical ? 0x00061812 : 0x00080A0D;
        int topBand = Math.max(12, h / 8);
        int bottomBand = Math.max(16, h / 6);
        int sideBand = Math.max(14, w / 12);

        gui.fillGradient(0, 0, w, topBand, edgeColor, clearColor);
        gui.fillGradient(0, h - bottomBand, w, h, clearColor, edgeColor);
        LatexUiKit.drawFeatheredSideVignette(
                gui, w, h, topBand, bottomBand, sideBand,
                tactical ? 0x061812 : 0x080A0D,
                0.35F
        );
    }
}
