package com.latexcraft;

import com.mojang.serialization.Codec;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.network.codec.ByteBufCodecs;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Custom {@link DataComponentType} registrations for LatexCraft wearables, tools, and leashes.
 */
public final class ModDataComponents {
    /** Default opaque obsidian-black latex tint (ARGB). */
    public static final int DEFAULT_LATEX_COLOR = 0xFF14161A;

    /** Default high-gloss latex specular intensity in {@code [0.0, 1.0]}. */
    public static final float DEFAULT_LATEX_GLOSS = 0.92f;

    /** Default gas mask filter charge points. */
    public static final int DEFAULT_FILTER_CHARGE = 100;

    /** Upper bound for serialized filter charge values. */
    public static final int MAX_FILTER_CHARGE_STORAGE = 100_000;

    /**
     * ARGB tint color applied to glossy latex wearables, collars, and leashes.
     */
    public static final DeferredHolder<DataComponentType<?>, DataComponentType<Integer>> LATEX_COLOR =
            ModRegistries.DATA_COMPONENTS.registerComponentType(
                    ModIds.COMPONENT_LATEX_COLOR,
                    builder -> builder
                            .persistent(Codec.INT)
                            .networkSynchronized(ByteBufCodecs.INT)
            );

    /**
     * Normalized specular glossiness in {@code [0.0f, 1.0f]}.
     */
    public static final DeferredHolder<DataComponentType<?>, DataComponentType<Float>> LATEX_GLOSS =
            ModRegistries.DATA_COMPONENTS.registerComponentType(
                    ModIds.COMPONENT_LATEX_GLOSS,
                    builder -> builder
                            .persistent(Codec.floatRange(0.0f, 1.0f))
                            .networkSynchronized(ByteBufCodecs.FLOAT)
            );

    /**
     * Remaining filter cartridge charge for {@code gas_mask} and {@code tactical_gas_mask}.
     */
    public static final DeferredHolder<DataComponentType<?>, DataComponentType<Integer>> FILTER_CHARGE =
            ModRegistries.DATA_COMPONENTS.registerComponentType(
                    ModIds.COMPONENT_FILTER_CHARGE,
                    builder -> builder
                            .persistent(Codec.intRange(0, MAX_FILTER_CHARGE_STORAGE))
                            .networkSynchronized(ByteBufCodecs.VAR_INT)
            );

    /**
     * Optional metadata string (e.g., bound entity UUID or anchor label) stored on a leash item.
     */
    public static final DeferredHolder<DataComponentType<?>, DataComponentType<String>> LEASH_TARGET =
            ModRegistries.DATA_COMPONENTS.registerComponentType(
                    ModIds.COMPONENT_LEASH_TARGET,
                    builder -> builder
                            .persistent(Codec.STRING)
                            .networkSynchronized(ByteBufCodecs.STRING_UTF8)
            );

    private ModDataComponents() {}

    /** Ensures static component registrations execute during mod init. */
    public static void init() {}

    /**
     * Normalizes an RGB or ARGB integer to an opaque ARGB value if the alpha channel is zero.
     */
    public static int normalizeArgb(int rgbOrArgb) {
        return (rgbOrArgb & 0xFF000000) == 0 ? (0xFF000000 | rgbOrArgb) : rgbOrArgb;
    }

    /**
     * Clamps gloss intensity to {@code [0.0f, 1.0f]}, substituting {@link #DEFAULT_LATEX_GLOSS} for
     * non-finite inputs.
     */
    public static float clampGloss(float gloss) {
        if (!Float.isFinite(gloss)) {
            return DEFAULT_LATEX_GLOSS;
        }
        return Math.max(0.0f, Math.min(1.0f, gloss));
    }

    /**
     * Clamps a filter charge to {@code [0, maxCharge]}.
     */
    public static int clampFilterCharge(int charge, int maxCharge) {
        int upper = Math.max(0, Math.min(maxCharge, MAX_FILTER_CHARGE_STORAGE));
        return Math.max(0, Math.min(upper, charge));
    }
}
