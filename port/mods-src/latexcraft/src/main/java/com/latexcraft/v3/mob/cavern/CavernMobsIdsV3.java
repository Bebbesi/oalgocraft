package com.latexcraft.v3.mob.cavern;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry identifiers and calibrated deep-cavern spawn constants for the 3 LatexCraft V3
 * Deep Subterranean Cavern Horrors.
 *
 * <p>Pure-Java constant holder (no static Minecraft registry initialization, 100% dedicated-server
 * safe).
 */
public final class CavernMobsIdsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    // Entity IDs
    public static final String CAVERN_ECHO_STALKER = "v3_cavern_echo_stalker";
    public static final String GOO_MIMIC_CHEST = "v3_goo_mimic_chest";
    public static final String SUBTERRANEAN_DRILL_WORM = "v3_subterranean_drill_worm";

    // Spawn Egg Item IDs
    public static final String CAVERN_ECHO_STALKER_SPAWN_EGG = CAVERN_ECHO_STALKER + "_spawn_egg";
    public static final String GOO_MIMIC_CHEST_SPAWN_EGG = GOO_MIMIC_CHEST + "_spawn_egg";
    public static final String SUBTERRANEAN_DRILL_WORM_SPAWN_EGG = SUBTERRANEAN_DRILL_WORM + "_spawn_egg";

    // Sound Event IDs (12 calibrated studio SFX: idle / ability / hurt / death per species)
    public static final String SOUND_ECHO_STALKER_IDLE = "v3_cavern_echo_stalker_idle";
    public static final String SOUND_ECHO_STALKER_LUNGE = "v3_cavern_echo_stalker_lunge";
    public static final String SOUND_ECHO_STALKER_HURT = "v3_cavern_echo_stalker_hurt";
    public static final String SOUND_ECHO_STALKER_DEATH = "v3_cavern_echo_stalker_death";

    public static final String SOUND_MIMIC_CHEST_IDLE = "v3_goo_mimic_chest_idle";
    public static final String SOUND_MIMIC_CHEST_UNFOLD = "v3_goo_mimic_chest_unfold";
    public static final String SOUND_MIMIC_CHEST_HURT = "v3_goo_mimic_chest_hurt";
    public static final String SOUND_MIMIC_CHEST_DEATH = "v3_goo_mimic_chest_death";

    public static final String SOUND_DRILL_WORM_IDLE = "v3_subterranean_drill_worm_idle";
    public static final String SOUND_DRILL_WORM_DRILL = "v3_subterranean_drill_worm_drill";
    public static final String SOUND_DRILL_WORM_HURT = "v3_subterranean_drill_worm_hurt";
    public static final String SOUND_DRILL_WORM_DEATH = "v3_subterranean_drill_worm_death";

    // Deep subterranean spawn calibration (matches Latex Dimension min_y=-64, sea_level=64, v3_cave_* depth)
    public static final int MIN_CAVERN_SPAWN_Y = -58;
    public static final int MAX_CAVERN_SPAWN_Y = 48;
    public static final int MAX_CAVERN_BLOCK_LIGHT = 10;

    // Audio balance contract caps
    public static final int MIN_AMBIENT_INTERVAL_TICKS = 280;
    public static final float MAX_SOUND_VOLUME = 0.75F;

    public static final List<String> ALL_ENTITY_IDS = List.of(
            CAVERN_ECHO_STALKER,
            GOO_MIMIC_CHEST,
            SUBTERRANEAN_DRILL_WORM
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            CAVERN_ECHO_STALKER_SPAWN_EGG,
            GOO_MIMIC_CHEST_SPAWN_EGG,
            SUBTERRANEAN_DRILL_WORM_SPAWN_EGG
    );

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_ECHO_STALKER_IDLE,
            SOUND_ECHO_STALKER_LUNGE,
            SOUND_ECHO_STALKER_HURT,
            SOUND_ECHO_STALKER_DEATH,
            SOUND_MIMIC_CHEST_IDLE,
            SOUND_MIMIC_CHEST_UNFOLD,
            SOUND_MIMIC_CHEST_HURT,
            SOUND_MIMIC_CHEST_DEATH,
            SOUND_DRILL_WORM_IDLE,
            SOUND_DRILL_WORM_DRILL,
            SOUND_DRILL_WORM_HURT,
            SOUND_DRILL_WORM_DEATH
    );

    private CavernMobsIdsV3() {}

    public static Identifier id(String path) {
        return ModIds.id(path);
    }
}
