package com.latexcraft.v3.client.goo;

import java.util.Locale;
import org.jetbrains.annotations.Nullable;

/**
 * Canonical visual goo coating variants supported across both vanilla (non-FBX) models and
 * {@code fbxskins} 3D avatars.
 *
 * <p>Strictly pure-Java with ZERO Minecraft client or {@code dev.fbxskins.*} imports so server
 * multiplayer sync and JUnit tests can use it directly without booting a client.
 */
public enum GooCoatingVariant {
    NONE(
            0,
            "none",
            0x000000,
            0x000000,
            0x000000,
            0x000000,
            0x000000,
            0x000000,
            0x000000,
            false,
            0.0f,
            0.0f,
            0.0f,
            0.0f,
            0.0f
    ),
    /** Thick mirror-gloss obsidian black latex goo with crisp cool-silver wet highlights. */
    BLACK_GOO(
            1,
            "black",
            0x141822,
            0xE6F0FF,
            0x000000,
            0x000000,
            0x181D28,
            0x141720,
            0x2C3548,
            false,
            0.22f,
            0.88f,
            0.82f,
            0.0f,
            0.0056f
    ),
    /** Luminous pearlescent ivory-white latex goo with bright opalescent specular streaks. */
    WHITE_GOO(
            2,
            "white",
            0xF0F4FC,
            0xFFFFFF,
            0x000000,
            0x000000,
            0xEDF3FF,
            0xF2F6FF,
            0xD6E0F5,
            false,
            0.20f,
            0.84f,
            0.70f,
            0.0f,
            0.0054f
    ),
    /** Volcanic crimson-black molten latex goo with pulsing glowing magma veins. */
    MOLTEN_LATEX(
            3,
            "molten",
            0x240C12,
            0xFFB894,
            0xFF3418,
            0xFF8C1E,
            0xFF3E1C,
            0xFF3A18,
            0x260A0F,
            true,
            0.28f,
            0.92f,
            0.72f,
            0.92f,
            0.0066f
    ),
    /** Translucent abyssal teal-indigo goo laced with pulsing neon cyan-violet tendrils. */
    BIOLUMINESCENT(
            4,
            "bioluminescent",
            0x14324C,
            0xC8FAFF,
            0x26F6FF,
            0xC258FF,
            0x3CE8FF,
            0x26F4FF,
            0xBA5EFF,
            true,
            0.25f,
            0.86f,
            0.76f,
            0.88f,
            0.0060f
    );

    private static final GooCoatingVariant[] BY_ID = values();

    private final int wireId;
    private final String textureStem;
    private final int baseRgb;
    private final int specularRgb;
    private final int emissiveRgb;
    private final int secondaryEmissiveRgb;
    private final int ribbonRgb;
    private final int particleRgb;
    private final int secondaryParticleRgb;
    private final boolean emissive;
    private final float scrollSpeed;
    private final float baseShellAlpha;
    private final float baseSpecularAlpha;
    private final float baseEmissiveAlpha;
    private final float baseExtrusionMeters;

    GooCoatingVariant(
            int wireId,
            String textureStem,
            int baseRgb,
            int specularRgb,
            int emissiveRgb,
            int secondaryEmissiveRgb,
            int ribbonRgb,
            int particleRgb,
            int secondaryParticleRgb,
            boolean emissive,
            float scrollSpeed,
            float baseShellAlpha,
            float baseSpecularAlpha,
            float baseEmissiveAlpha,
            float baseExtrusionMeters
    ) {
        this.wireId = wireId;
        this.textureStem = textureStem;
        this.baseRgb = baseRgb;
        this.specularRgb = specularRgb;
        this.emissiveRgb = emissiveRgb;
        this.secondaryEmissiveRgb = secondaryEmissiveRgb;
        this.ribbonRgb = ribbonRgb;
        this.particleRgb = particleRgb;
        this.secondaryParticleRgb = secondaryParticleRgb;
        this.emissive = emissive;
        this.scrollSpeed = scrollSpeed;
        this.baseShellAlpha = baseShellAlpha;
        this.baseSpecularAlpha = baseSpecularAlpha;
        this.baseEmissiveAlpha = baseEmissiveAlpha;
        this.baseExtrusionMeters = baseExtrusionMeters;
    }

    public int wireId() {
        return wireId;
    }

    public String textureStem() {
        return textureStem;
    }

    public int baseRgb() {
        return baseRgb;
    }

    public int specularRgb() {
        return specularRgb;
    }

    public int emissiveRgb() {
        return emissiveRgb;
    }

    public int secondaryEmissiveRgb() {
        return secondaryEmissiveRgb;
    }

    public int ribbonRgb() {
        return ribbonRgb;
    }

    public int particleRgb() {
        return particleRgb;
    }

    public int secondaryParticleRgb() {
        return secondaryParticleRgb;
    }

    public boolean isEmissive() {
        return emissive;
    }

    public float scrollSpeed() {
        return scrollSpeed;
    }

    public float baseShellAlpha() {
        return baseShellAlpha;
    }

    public float baseSpecularAlpha() {
        return baseSpecularAlpha;
    }

    public float baseEmissiveAlpha() {
        return baseEmissiveAlpha;
    }

    public float baseExtrusionMeters() {
        return baseExtrusionMeters;
    }

    public boolean isVisible() {
        return this != NONE;
    }

    /** Safely decodes a network wire ID, returning {@link #NONE} for any out-of-range value. */
    public static GooCoatingVariant fromId(int id) {
        if (id < 0 || id >= BY_ID.length) {
            return NONE;
        }
        return BY_ID[id];
    }

    /**
     * Classifies a registry effect, fluid, or block ID path into a {@link GooCoatingVariant}
     * without requiring hard compile-time references to future V3 effect/fluid modules.
     */
    public static GooCoatingVariant classifyRegistryPath(@Nullable String path) {
        if (path == null || path.isEmpty()) {
            return NONE;
        }
        String low = path.toLowerCase(Locale.ROOT);
        if (low.contains("molten_latex") || low.contains("molten_goo") || low.contains("vulcan_molten")) {
            return MOLTEN_LATEX;
        }
        if (low.contains("biolum") || low.contains("phosphor_goo") || low.contains("neon_goo")) {
            return BIOLUMINESCENT;
        }
        if (low.contains("goo_coated_black") || low.contains("black_liquid_latex") || low.contains("liquid_goo")) {
            return BLACK_GOO;
        }
        if (low.contains("goo_coated_white") || low.contains("white_liquid_latex")) {
            return WHITE_GOO;
        }
        if (low.contains("rubberscreen")) {
            return BIOLUMINESCENT;
        }
        return NONE;
    }
}
