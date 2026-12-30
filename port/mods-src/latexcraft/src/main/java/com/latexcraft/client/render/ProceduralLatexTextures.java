package com.latexcraft.client.render;

import com.latexcraft.ModIds;
import com.mojang.blaze3d.platform.NativeImage;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.texture.MipmapStrategy;
import net.minecraft.client.renderer.texture.TextureContents;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.client.renderer.texture.TextureProvider2d;
import net.minecraft.client.resources.metadata.texture.TextureMetadataSection;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;

/**
 * Lazily registered procedural glossy latex textures for client-side renderers.
 *
 * <p>Uses MC 26.4 {@link TextureProvider2d} so textures automatically survive resource reloads,
 * require zero external texture files, and guarantee crisp specular highlights even on very dark
 * dyed latex colors via separate base + gloss passes.
 */
public final class ProceduralLatexTextures {
    public static final Identifier CORD_BASE = ModIds.id("textures/procedural/latex_cord_base.png");
    public static final Identifier GOO_ORB = ModIds.id("textures/procedural/latex_goo_orb.png");

    public static final Identifier ARMOR_BASE = ModIds.id("textures/procedural/latex_armor_base.png");
    public static final Identifier ARMOR_SPECULAR = ModIds.id("textures/procedural/latex_armor_specular.png");
    public static final Identifier HARDWARE_STEEL = ModIds.id("textures/procedural/latex_hardware_steel.png");
    public static final Identifier VISOR_TINT = ModIds.id("textures/procedural/latex_visor_tint.png");

    /** Square pixel resolution for {@link #HARDWARE_STEEL} (accommodates wide beveled steel armor cubes up to 32px UV width). */
    public static final int HARDWARE_STEEL_SIZE = 32;

    /** Square pixel resolution for {@link #VISOR_TINT} (accommodates panoramic curved visors without diagonal glint wrap seams). */
    public static final int VISOR_TINT_SIZE = 32;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ProceduralLatexTextures() {}

    /**
     * Ensures all procedural glossy textures are registered on the active {@link TextureManager}.
     * Safe to invoke multiple times from the render thread.
     */
    public static void ensureRegistered() {
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.getTextureManager() == null) {
            REGISTERED.set(false);
            return;
        }
        TextureManager manager = mc.getTextureManager();
        manager.registerProvider(CORD_BASE, new ProceduralProvider(ProceduralLatexTextures::buildCordImage, true));
        manager.registerProvider(GOO_ORB, new ProceduralProvider(ProceduralLatexTextures::buildGooOrbImage, true));
        manager.registerProvider(ARMOR_BASE, new ProceduralProvider(ProceduralLatexTextures::buildArmorBaseImage, false));
        manager.registerProvider(ARMOR_SPECULAR, new ProceduralProvider(ProceduralLatexTextures::buildArmorSpecularImage, false));
        manager.registerProvider(HARDWARE_STEEL, new ProceduralProvider(ProceduralLatexTextures::buildSteelImage, false));
        manager.registerProvider(VISOR_TINT, new ProceduralProvider(ProceduralLatexTextures::buildVisorImage, false));
    }

    /**
     * 16x16 cylindrical glossy latex cord texture: smooth base shading with a crisp longitudinal
     * specular sheen band so cylindrical strips look wet and reflective from every angle.
     */
    private static NativeImage buildCordImage() {
        int size = 16;
        NativeImage img = new NativeImage(size, size, false);
        for (int y = 0; y < size; y++) {
            float pulse = 0.96f + 0.04f * (float) Math.sin((y / (float) size) * Math.PI * 2.0);
            for (int x = 0; x < size; x++) {
                float u = (x + 0.5f) / size;
                // Cylindrical shading across U with bright specular ridge near U = 0.30
                float ridge = (float) Math.exp(-Math.pow((u - 0.30f) / 0.13f, 2.0));
                float rim = (float) Math.exp(-Math.pow((u - 0.78f) / 0.16f, 2.0)) * 0.25f;
                float shade = Math.min(1.0f, (0.72f + 0.28f * ridge + rim) * pulse);
                int c = clampByte(Math.round(shade * 255.0f));
                img.setPixel(x, y, argb(255, c, c, c));
            }
        }
        return img;
    }

    /**
     * 16x16 glossy liquid latex droplet texture with bright wet specular spot and soft creamy edge.
     */
    private static NativeImage buildGooOrbImage() {
        int size = 16;
        NativeImage img = new NativeImage(size, size, false);
        for (int y = 0; y < size; y++) {
            float v = (y + 0.5f) / size;
            for (int x = 0; x < size; x++) {
                float u = (x + 0.5f) / size;
                float dx = u - 0.5f;
                float dy = v - 0.5f;
                float radial = Math.min(1.0f, (float) Math.sqrt(dx * dx + dy * dy) * 2.0f);
                float hdx = u - 0.34f;
                float hdy = v - 0.32f;
                float highlight = (float) Math.exp(-(hdx * hdx + hdy * hdy) / 0.022f);

                float base = 0.84f + 0.14f * (1.0f - radial * radial);
                float r = Math.min(1.0f, base + 0.22f * highlight);
                float g = Math.min(1.0f, base * 0.99f + 0.24f * highlight);
                float b = Math.min(1.0f, base * 0.96f + 0.26f * highlight);
                img.setPixel(x, y, argb(242, clampByte(Math.round(r * 255f)),
                        clampByte(Math.round(g * 255f)), clampByte(Math.round(b * 255f))));
            }
        }
        return img;
    }

    /**
     * 64x32 neutral-white humanoid latex base texture with subtle panel seam shading so vertex
     * tinting cleanly produces any dyed latex color.
     */
    private static NativeImage buildArmorBaseImage() {
        NativeImage img = new NativeImage(64, 32, false);
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 64; x++) {
                // Subtle contoured shading with seam dark lines at panel borders
                float wave = 0.90f + 0.08f * (float) Math.sin((x * 0.55) + (y * 0.35));
                boolean seam = (x % 8 == 0 && y >= 16) || (y == 20 && x >= 16 && x < 40);
                float v = seam ? 0.78f : Math.min(1.0f, wave);
                int c = clampByte(Math.round(v * 255.0f));
                img.setPixel(x, y, argb(255, c, c, c));
            }
        }
        return img;
    }

    /**
     * 64x32 un-tinted white specular highlight pass layered over dark dyed latex armor parts so
     * black and deep-tinted latex still exhibits crisp reflective streaks.
     */
    private static NativeImage buildArmorSpecularImage() {
        NativeImage img = new NativeImage(64, 32, false);
        // Start fully transparent
        img.fillRect(0, 0, 64, 32, 0x00FFFFFF);

        // Diagonal glossy streaks across head (0..32, 0..16), legs (0..16, 16..32),
        // body (16..40, 16..32), arms (40..56, 16..32)
        paintSpecularBand(img, 8, 8, 8, 8);    // head front
        paintSpecularBand(img, 8, 0, 8, 8);    // head top
        paintSpecularBand(img, 20, 20, 8, 12); // body front
        paintSpecularBand(img, 32, 20, 8, 12); // body back
        paintSpecularBand(img, 44, 20, 4, 12); // arm front
        paintSpecularBand(img, 52, 20, 4, 12); // arm back
        paintSpecularBand(img, 4, 20, 4, 12);  // leg front
        paintSpecularBand(img, 12, 20, 4, 12); // leg back

        // Subtle front zipper highlight down torso centerline
        for (int y = 21; y < 31; y++) {
            int alpha = (y % 2 == 0) ? 145 : 85;
            img.setPixel(23, y, argb(alpha, 235, 240, 250));
            img.setPixel(24, y, argb(alpha / 2, 220, 228, 240));
        }
        return img;
    }

    private static void paintSpecularBand(NativeImage img, int x0, int y0, int w, int h) {
        for (int dy = 0; dy < h; dy++) {
            for (int dx = 0; dx < w; dx++) {
                float u = (dx + 0.5f) / w;
                float v = (dy + 0.5f) / h;
                // Curved latex highlight near top-left edge + thin secondary rim
                float primary = (float) Math.exp(-Math.pow((u * 0.85f + v * 0.25f - 0.34f) / 0.14f, 2.0));
                float secondary = (float) Math.exp(-Math.pow((u - 0.80f) / 0.12f, 2.0)) * 0.35f;
                float edgeFade = (float) Math.sin(v * Math.PI);
                float strength = Math.min(1.0f, (primary + secondary) * (0.45f + 0.55f * edgeFade));
                int alpha = clampByte(Math.round(strength * 155.0f));
                if (alpha > 8) {
                    img.setPixel(x0 + dx, y0 + dy, argb(alpha, 246, 250, 255));
                }
            }
        }
    }

    /**
     * 32x32 brushed rubber-steel texture for gas mask bezels/canisters, collar D-rings, buckles,
     * and beveled rubber-steel armor plates (32x32 eliminates UV wrap clipping on wide plates).
     */
    static NativeImage buildSteelImage() {
        int size = HARDWARE_STEEL_SIZE;
        NativeImage img = new NativeImage(size, size, false);
        for (int y = 0; y < size; y++) {
            int bandIdx = (y / 2) % 4;
            float band = (bandIdx == 1) ? 1.0f : (bandIdx == 2 ? 0.84f : 0.72f);
            for (int x = 0; x < size; x++) {
                float brush = 0.90f + 0.10f * (float) Math.sin(((x * 0.5) + y * 0.25) * 0.9);
                float lum = Math.min(1.0f, band * brush);
                int r = clampByte(Math.round(lum * 212.0f));
                int g = clampByte(Math.round(lum * 220.0f));
                int b = clampByte(Math.round(lum * 232.0f));
                img.setPixel(x, y, argb(255, r, g, b));
            }
        }
        return img;
    }

    /**
     * 32x32 dark tinted glossy visor glass texture for vanilla gas masks and rubber-steel helmets
     * (32x32 fits panoramic visor UVs cleanly without wrapping the diagonal glint).
     */
    static NativeImage buildVisorImage() {
        int size = VISOR_TINT_SIZE;
        NativeImage img = new NativeImage(size, size, false);
        for (int y = 0; y < size; y++) {
            float v = (y + 0.5f) / size;
            for (int x = 0; x < size; x++) {
                float u = (x + 0.5f) / size;
                float glint = (float) Math.exp(-Math.pow((u + v - 0.62f) / 0.16f, 2.0));
                int r = clampByte(Math.round(22 + 165 * glint));
                int g = clampByte(Math.round(36 + 185 * glint));
                int b = clampByte(Math.round(48 + 195 * glint));
                img.setPixel(x, y, argb(228, r, g, b));
            }
        }
        return img;
    }

    private static int clampByte(int value) {
        return Math.max(0, Math.min(255, value));
    }

    private static int argb(int a, int r, int g, int b) {
        return ((a & 0xFF) << 24) | ((r & 0xFF) << 16) | ((g & 0xFF) << 8) | (b & 0xFF);
    }

    private static final class ProceduralProvider extends TextureProvider2d {
        private final Supplier<NativeImage> generator;
        private final boolean blur;

        private ProceduralProvider(Supplier<NativeImage> generator, boolean blur) {
            this.generator = generator;
            this.blur = blur;
        }

        @Override
        public TextureContents prepareState(ResourceManager resourceManager, Identifier id) {
            return new TextureContents(
                    generator.get(),
                    new TextureMetadataSection(blur, false, MipmapStrategy.AUTO, 0.0f)
            );
        }
    }
}
