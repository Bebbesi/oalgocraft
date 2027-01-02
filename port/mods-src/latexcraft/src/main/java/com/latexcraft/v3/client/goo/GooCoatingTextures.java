package com.latexcraft.v3.client.goo;

import com.latexcraft.ModIds;
import net.minecraft.resources.Identifier;

/**
 * Pre-cached {@link Identifier} table for all V3 goo coating textures under
 * {@code assets/latexcraft/textures/misc/goo_coating_*.png}.
 *
 * <p>Iris/Bliss shaders automatically pair each albedo texture with its adjacent LabPBR 1.3
 * {@code _n.png} and {@code _s.png} maps. Zero runtime {@code Identifier} allocations occur on the
 * render hot path.
 */
public final class GooCoatingTextures {
    public static final Identifier BLACK = ModIds.id("textures/misc/goo_coating_black.png");
    public static final Identifier WHITE = ModIds.id("textures/misc/goo_coating_white.png");
    public static final Identifier MOLTEN = ModIds.id("textures/misc/goo_coating_molten.png");
    public static final Identifier MOLTEN_EMISSIVE = ModIds.id("textures/misc/goo_coating_molten_emissive.png");
    public static final Identifier BIOLUMINESCENT = ModIds.id("textures/misc/goo_coating_bioluminescent.png");
    public static final Identifier BIOLUMINESCENT_EMISSIVE = ModIds.id("textures/misc/goo_coating_bioluminescent_emissive.png");
    public static final Identifier SPECULAR = ModIds.id("textures/misc/goo_coating_specular.png");
    public static final Identifier RIBBON = ModIds.id("textures/misc/goo_coating_ribbon.png");

    private GooCoatingTextures() {}

    /** Returns the seamless dripping base goo texture for {@code variant}. */
    public static Identifier baseFor(GooCoatingVariant variant) {
        if (variant == null) {
            return BLACK;
        }
        return switch (variant) {
            case WHITE_GOO -> WHITE;
            case MOLTEN_LATEX -> MOLTEN;
            case BIOLUMINESCENT -> BIOLUMINESCENT;
            default -> BLACK;
        };
    }

    /** Returns the emissive/shimmer overlay texture for {@code variant}. */
    public static Identifier emissiveFor(GooCoatingVariant variant) {
        if (variant == GooCoatingVariant.MOLTEN_LATEX) {
            return MOLTEN_EMISSIVE;
        }
        if (variant == GooCoatingVariant.BIOLUMINESCENT) {
            return BIOLUMINESCENT_EMISSIVE;
        }
        return SPECULAR;
    }
}
