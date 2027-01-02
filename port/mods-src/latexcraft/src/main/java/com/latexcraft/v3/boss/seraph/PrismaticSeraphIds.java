package com.latexcraft.v3.boss.seraph;

import net.minecraft.resources.Identifier;

/**
 * Canonical registry IDs, sound event paths, and translation keys for Giant Boss #5:
 * the <b>Prismatic Resin Seraph</b> ({@code latexcraft:v3_prismatic_seraph}).
 */
public final class PrismaticSeraphIds {

    public static final String MOD_ID = "latexcraft";

    // Entity IDs
    public static final String ENTITY_ID = "v3_prismatic_seraph";
    public static final String SHARD_ENTITY_ID = "v3_seraph_shard";

    // Block & Item IDs
    public static final String SUMMON_ALTAR_ID = "v3_seraph_summon_altar";
    public static final String PRISM_CROWN_ID = "v3_seraph_prism_crown";
    public static final String SPAWN_EGG_ID = "v3_prismatic_seraph_spawn_egg";

    // Sound Event IDs (all 44.1 kHz mono Vorbis, peak <= -1.5 dBFS, RMS <= -14.5 dBFS, 0 clicks)
    public static final String SOUND_IDLE = "v3_seraph_idle";
    public static final String SOUND_WING_SURGE = "v3_seraph_wing_surge";
    public static final String SOUND_SHARD_BARRAGE = "v3_seraph_shard_barrage";
    public static final String SOUND_LASER_SWEEP = "v3_seraph_laser_sweep";
    public static final String SOUND_PHASE_SHIFT = "v3_seraph_phase_shift";
    public static final String SOUND_SUPERNOVA = "v3_seraph_supernova";
    public static final String SOUND_HURT = "v3_seraph_hurt";
    public static final String SOUND_DEATH = "v3_seraph_death";

    public static final Identifier LATEX_DIMENSION_ID = id("latex_dimension");

    private PrismaticSeraphIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
