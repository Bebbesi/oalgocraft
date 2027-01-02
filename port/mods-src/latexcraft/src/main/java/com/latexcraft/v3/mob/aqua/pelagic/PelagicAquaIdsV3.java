package com.latexcraft.v3.mob.aqua.pelagic;

import com.latexcraft.ModIds;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import java.util.List;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import org.jspecify.annotations.Nullable;

/**
 * Canonical identifiers and shared dual-medium fluid helpers for the V3 Bioluminescent Pelagic
 * Aquatic fauna module ({@code com.latexcraft.v3.mob.aqua.pelagic}).
 *
 * <p>Strictly dedicated-server safe (zero client imports).
 */
public final class PelagicAquaIdsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    // 3 Bioluminescent Pelagic Aquatic Species
    public static final String LUMINOUS_MANTA_RAY = "v3_luminous_manta_ray";
    public static final String NEON_JELLYFISH_DRIFTER = "v3_neon_jellyfish_drifter";
    public static final String PHANTOM_COMB_JELLY = "v3_phantom_comb_jelly";

    // 3 Spawn Eggs
    public static final String LUMINOUS_MANTA_RAY_SPAWN_EGG = LUMINOUS_MANTA_RAY + "_spawn_egg";
    public static final String NEON_JELLYFISH_DRIFTER_SPAWN_EGG = NEON_JELLYFISH_DRIFTER + "_spawn_egg";
    public static final String PHANTOM_COMB_JELLY_SPAWN_EGG = PHANTOM_COMB_JELLY + "_spawn_egg";

    // 2 Bespoke Bioluminescent Pelagic Drop Items
    public static final String LUMINOUS_MANTA_MEMBRANE = "v3_luminous_manta_membrane";
    public static final String PHANTOM_COMB_RESIN_DROPLET = "v3_phantom_comb_resin_droplet";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            LUMINOUS_MANTA_RAY,
            NEON_JELLYFISH_DRIFTER,
            PHANTOM_COMB_JELLY
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            LUMINOUS_MANTA_RAY_SPAWN_EGG,
            NEON_JELLYFISH_DRIFTER_SPAWN_EGG,
            PHANTOM_COMB_JELLY_SPAWN_EGG
    );

    public static final List<String> ALL_DROP_ITEM_IDS = List.of(
            LUMINOUS_MANTA_MEMBRANE,
            PHANTOM_COMB_RESIN_DROPLET
    );

    private PelagicAquaIdsV3() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    /**
     * Returns {@code true} strictly for water and non-molten LatexCraft liquid latex / liquid goo
     * fluids ({@code minecraft:water}, {@code black_liquid_latex}, {@code white_liquid_latex},
     * {@code liquid_goo}, and {@code liquid_latex} / {@code #c:latex}).
     *
     * <p>Strictly rejects {@code null}, empty fluid states, lava ({@link FluidTags#LAVA}),
     * superheated {@code molten_latex}, and foreign non-water/non-latex fluids.
     */
    public static boolean isSwimmableFluid(@Nullable FluidState fs) {
        if (fs == null || fs.isEmpty() || fs.is(FluidTags.LAVA)) {
            return false;
        }
        Fluid fluid = fs.getType();
        if (ModMoltenFluidV3.isMoltenLatexFluid(fluid)) {
            return false;
        }
        return fs.is(FluidTags.WATER)
                || ModFluidsV2.isAnyV2Fluid(fluid)
                || FluidRegistry.isLatexFluid(fluid);
    }
}
