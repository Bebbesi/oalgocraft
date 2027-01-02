package com.latexcraft.v3.boss.leviathan;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry identifiers for Giant Boss #1:
 * <b>The Obsidian Latex Leviathan</b> ({@code latexcraft:v3_obsidian_leviathan}).
 *
 * <p>Strictly dedicated-server safe (zero client imports).
 */
public final class ObsidianLeviathanIds {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String ENTITY_ID = "v3_obsidian_leviathan";
    public static final String SPAWN_EGG_ID = "v3_obsidian_leviathan_spawn_egg";
    public static final String SUMMON_ALTAR_ID = "v3_leviathan_summon_altar";
    public static final String HEART_ITEM_ID = "v3_obsidian_leviathan_heart";

    // Dedicated calibrated V3 boss sound event IDs (44.1kHz mono OGG Vorbis)
    public static final String SOUND_AMBIENT = "v3_leviathan_ambient";
    public static final String SOUND_HURT = "v3_leviathan_hurt";
    public static final String SOUND_ROAR = "v3_leviathan_roar";
    public static final String SOUND_GEYSER_SLAM = "v3_leviathan_geyser_slam";
    public static final String SOUND_BREATH_WAVE = "v3_leviathan_breath_wave";
    public static final String SOUND_ERUPTION = "v3_leviathan_eruption";
    public static final String SOUND_DEATH = "v3_leviathan_death";

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_AMBIENT,
            SOUND_HURT,
            SOUND_ROAR,
            SOUND_GEYSER_SLAM,
            SOUND_BREATH_WAVE,
            SOUND_ERUPTION,
            SOUND_DEATH
    );

    public static final Identifier LATEX_DIMENSION_ID = id("latex_dimension");
    public static final Identifier FURY_SPEED_MODIFIER_ID = id("v3_leviathan_caldera_fury_speed");

    private ObsidianLeviathanIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
