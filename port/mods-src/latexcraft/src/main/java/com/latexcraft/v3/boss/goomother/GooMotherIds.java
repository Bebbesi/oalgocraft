package com.latexcraft.v3.boss.goomother;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Pure-Java canonical IDs and asset contract constants for Giant Boss #6 —
 * <b>The Primordial Goo-Mother Hive</b> ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Contains zero FML or Minecraft client references so both common/server code and headless
 * JUnit verification suites can inspect every canonical identifier directly.
 */
public final class GooMotherIds {

    public static final String MOD_ID = ModIds.MOD_ID;

    // Entity, block, and item paths
    public static final String BOSS_ENTITY_ID = "v3_primordial_goomother";
    public static final String SUMMON_ALTAR_ID = "v3_goomother_summon_altar";
    public static final String BROOD_CORE_ID = "v3_goomother_brood_core";
    public static final String SPAWN_EGG_ID = "v3_primordial_goomother_spawn_egg";

    // Dedicated calibrated sound event paths (44.1 kHz mono OGG Vorbis under assets/latexcraft/sounds/v3/)
    public static final String SOUND_IDLE_ID = "v3_goomother_idle";
    public static final String SOUND_ROAR_ID = "v3_goomother_roar";
    public static final String SOUND_ERUPTION_ID = "v3_goomother_eruption";
    public static final String SOUND_FLOODWAVE_ID = "v3_goomother_floodwave";
    public static final String SOUND_VORTEX_ID = "v3_goomother_vortex";
    public static final String SOUND_DEATH_ID = "v3_goomother_death";

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_IDLE_ID,
            SOUND_ROAR_ID,
            SOUND_ERUPTION_ID,
            SOUND_FLOODWAVE_ID,
            SOUND_VORTEX_ID,
            SOUND_DEATH_ID
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            SUMMON_ALTAR_ID,
            BROOD_CORE_ID,
            SPAWN_EGG_ID
    );

    public static final List<String> ALL_BLOCK_IDS = List.of(
            SUMMON_ALTAR_ID
    );

    // Subterranean broodling candidate IDs hatched from Phase 2 Hive Brood-Spawn Pods
    public static final List<String> BROODLING_ENTITY_IDS = List.of(
            "latexcraft:cavern_spore_stalker",
            "latexcraft:goo_slime_stalker",
            "latexcraft:velvet_lasher_polyp"
    );

    private GooMotherIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
