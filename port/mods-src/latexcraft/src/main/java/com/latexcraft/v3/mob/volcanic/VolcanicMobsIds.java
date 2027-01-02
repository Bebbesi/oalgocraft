package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths and identifiers for all 4 LatexCraft V3 Volcanic &amp; Emissive-Spire
 * Biome Creatures, their spawn eggs, and the Molten Cinder Dust drop item.
 *
 * <p>Strictly dedicated-server safe (zero client references).
 */
public final class VolcanicMobsIds {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String V3_MOLTEN_LATEX_STRIDER = "v3_molten_latex_strider";
    public static final String V3_OBSIDIAN_SPIRE_GOLEM = "v3_obsidian_spire_golem";
    public static final String V3_VOLCANIC_MAGMA_SLIME = "v3_volcanic_magma_slime";
    public static final String V3_CINDER_EMBER_WISP = "v3_cinder_ember_wisp";

    public static final String V3_MOLTEN_LATEX_STRIDER_SPAWN_EGG = V3_MOLTEN_LATEX_STRIDER + "_spawn_egg";
    public static final String V3_OBSIDIAN_SPIRE_GOLEM_SPAWN_EGG = V3_OBSIDIAN_SPIRE_GOLEM + "_spawn_egg";
    public static final String V3_VOLCANIC_MAGMA_SLIME_SPAWN_EGG = V3_VOLCANIC_MAGMA_SLIME + "_spawn_egg";
    public static final String V3_CINDER_EMBER_WISP_SPAWN_EGG = V3_CINDER_EMBER_WISP + "_spawn_egg";

    public static final String V3_CINDER_EMBER_WISP_DUST = "v3_cinder_ember_wisp_dust";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            V3_MOLTEN_LATEX_STRIDER,
            V3_OBSIDIAN_SPIRE_GOLEM,
            V3_VOLCANIC_MAGMA_SLIME,
            V3_CINDER_EMBER_WISP
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            V3_MOLTEN_LATEX_STRIDER_SPAWN_EGG,
            V3_OBSIDIAN_SPIRE_GOLEM_SPAWN_EGG,
            V3_VOLCANIC_MAGMA_SLIME_SPAWN_EGG,
            V3_CINDER_EMBER_WISP_SPAWN_EGG
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            V3_CINDER_EMBER_WISP_DUST,
            V3_MOLTEN_LATEX_STRIDER_SPAWN_EGG,
            V3_OBSIDIAN_SPIRE_GOLEM_SPAWN_EGG,
            V3_VOLCANIC_MAGMA_SLIME_SPAWN_EGG,
            V3_CINDER_EMBER_WISP_SPAWN_EGG
    );

    private VolcanicMobsIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
