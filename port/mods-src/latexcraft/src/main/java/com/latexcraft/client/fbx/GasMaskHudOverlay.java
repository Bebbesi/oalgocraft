package com.latexcraft.client.fbx;

import com.latexcraft.ModConfig;
import com.latexcraft.ModIds;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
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
        gui.fill(0, 0, sideBand, h, 0x38080A0D);
        gui.fill(w - sideBand, 0, w, h, 0x38080A0D);
    }
}
