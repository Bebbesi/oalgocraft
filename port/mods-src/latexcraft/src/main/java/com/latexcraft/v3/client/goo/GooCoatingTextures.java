package com.latexcraft.v3.client.goo;

import com.latexcraft.ModIds;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * Pre-cached {@link Identifier} and lazy vanilla {@link RenderType} tables for all V3 goo coating
 * textures under {@code assets/latexcraft/textures/misc/goo_coating_*.png}.
 *
 * <p>Iris/Bliss shaders automatically pair each albedo texture with its adjacent LabPBR 1.3
 * {@code _n.png} and {@code _s.png} maps. Zero runtime {@code Identifier} or static
 * {@code RenderType} allocations occur on the render hot path.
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

    // Lazily populated render-thread caches avoiding per-frame RenderTypes.entityTranslucent* memoization lookups
    private static final RenderType[] VANILLA_SHELL_CACHE = new RenderType[GooCoatingVariant.values().length];
    private static final RenderType[] VANILLA_EMISSIVE_CACHE = new RenderType[GooCoatingVariant.values().length];
    private static RenderType vanillaRibbonTranslucent;
    private static RenderType vanillaRibbonEmissive;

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

    /** Returns the cached vanilla translucent shell {@link RenderType} for {@code variant}. */
    public static RenderType vanillaShellType(GooCoatingVariant variant) {
        GooCoatingVariant key = variant != null ? variant : GooCoatingVariant.BLACK_GOO;
        int ord = key.ordinal();
        RenderType rt = VANILLA_SHELL_CACHE[ord];
        if (rt == null) {
            rt = RenderTypes.entityTranslucent(baseFor(key), false);
            VANILLA_SHELL_CACHE[ord] = rt;
        }
        return rt;
    }

    /** Returns the cached vanilla emissive/shimmer {@link RenderType} for {@code variant}. */
    public static RenderType vanillaEmissiveType(GooCoatingVariant variant) {
        GooCoatingVariant key = variant != null ? variant : GooCoatingVariant.BLACK_GOO;
        int ord = key.ordinal();
        RenderType rt = VANILLA_EMISSIVE_CACHE[ord];
        if (rt == null) {
            rt = RenderTypes.entityTranslucentEmissive(emissiveFor(key));
            VANILLA_EMISSIVE_CACHE[ord] = rt;
        }
        return rt;
    }

    /** Returns the cached vanilla 3D dripping ribbon {@link RenderType}. */
    public static RenderType vanillaRibbonType(boolean emissive) {
        if (emissive) {
            RenderType rt = vanillaRibbonEmissive;
            if (rt == null) {
                rt = RenderTypes.entityTranslucentEmissive(RIBBON);
                vanillaRibbonEmissive = rt;
            }
            return rt;
        }
        RenderType rt = vanillaRibbonTranslucent;
        if (rt == null) {
            rt = RenderTypes.entityTranslucent(RIBBON, false);
            vanillaRibbonTranslucent = rt;
        }
        return rt;
    }
}
