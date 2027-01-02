package com.latexcraft.v3.mob.crystal;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry identifiers for the 3 LatexCraft V3 Crystalline &amp; Chrome-Industrial
 * creatures, their spawn eggs, and their studio-calibrated SFX events.
 *
 * <p>Strictly dedicated-server safe (zero client references).
 */
public final class CrystalMobsV3Ids {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String FERRO_POLYMER_SENTINEL = "v3_ferro_polymer_sentinel";
    public static final String PRISMATIC_CRYSTAL_STAG = "v3_prismatic_crystal_stag";
    public static final String CHROME_DRONE_AUTOMATON = "v3_chrome_drone_automaton";

    public static final String FERRO_POLYMER_SENTINEL_SPAWN_EGG = FERRO_POLYMER_SENTINEL + "_spawn_egg";
    public static final String PRISMATIC_CRYSTAL_STAG_SPAWN_EGG = PRISMATIC_CRYSTAL_STAG + "_spawn_egg";
    public static final String CHROME_DRONE_AUTOMATON_SPAWN_EGG = CHROME_DRONE_AUTOMATON + "_spawn_egg";

    public static final String SOUND_FERRO_SENTINEL_PULSE = "v3_ferro_polymer_sentinel_pulse";
    public static final String SOUND_PRISMATIC_STAG_CHIME = "v3_prismatic_crystal_stag_chime";
    public static final String SOUND_CHROME_DRONE_SCAN = "v3_chrome_drone_automaton_scan";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            FERRO_POLYMER_SENTINEL,
            PRISMATIC_CRYSTAL_STAG,
            CHROME_DRONE_AUTOMATON
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            FERRO_POLYMER_SENTINEL_SPAWN_EGG,
            PRISMATIC_CRYSTAL_STAG_SPAWN_EGG,
            CHROME_DRONE_AUTOMATON_SPAWN_EGG
    );

    public static final List<String> ALL_SOUND_IDS = List.of(
            SOUND_FERRO_SENTINEL_PULSE,
            SOUND_PRISMATIC_STAG_CHIME,
            SOUND_CHROME_DRONE_SCAN
    );

    private CrystalMobsV3Ids() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
