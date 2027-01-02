package com.latexcraft.v3.weapon.boss;

import com.latexcraft.ModIds;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths, Wave 2 Giant-Boss core pairings, and audio throttle channel IDs for
 * the 6 LatexCraft V3 Endgame Giant-Boss Signature Weapons.
 *
 * <p>Strictly pure-Java and dedicated-server safe (zero client references).
 */
public final class BossWeaponIdsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    // -------------------------------------------------------------------------
    // 6 Endgame Giant-Boss Signature Weapon IDs
    // -------------------------------------------------------------------------

    public static final String LEVIATHAN_MAGMA_CLEAVER = "v3_leviathan_magma_cleaver";
    public static final String INQUISITOR_JUDGMENT_HALBERD = "v3_inquisitor_judgment_halberd";
    public static final String KRAKEN_ABYSSAL_SCEPTER = "v3_kraken_abyssal_scepter";
    public static final String JUGGERNAUT_PILEBUNKER_GAUNTLET = "v3_juggernaut_pilebunker_gauntlet";
    public static final String SERAPH_PRISMATIC_LANCE = "v3_seraph_prismatic_lance";
    public static final String GOOMOTHER_HIVE_BLADE = "v3_goomother_hive_blade";

    // -------------------------------------------------------------------------
    // 6 Corresponding Wave 2 Giant-Boss Core Drop IDs & Forging Reagents
    // -------------------------------------------------------------------------

    public static final String CORE_OBSIDIAN_LEVIATHAN = "v3_obsidian_leviathan_heart";
    public static final String CORE_ARCH_INQUISITOR = "v3_inquisitor_seal_relic";
    public static final String CORE_ABYSSAL_KRAKEN = "v3_kraken_abyssal_pearl";
    public static final String CORE_FERRO_JUGGERNAUT = "v3_juggernaut_reactor_core";
    public static final String CORE_PRISMATIC_SERAPH = "v3_seraph_prism_crown";
    public static final String CORE_PRIMORDIAL_GOOMOTHER = "v3_goomother_brood_core";

    public static final String AETHER_ELASTOMER_INGOT = "aether_elastomer_ingot";
    public static final String INFUSION_WEAPON_BLANK = "infusion_chamber_weapon_blank";

    /** Canonical ordered list of all 6 V3 Giant-Boss Signature Weapon IDs. */
    public static final List<String> ALL_WEAPON_IDS = List.of(
            LEVIATHAN_MAGMA_CLEAVER,
            INQUISITOR_JUDGMENT_HALBERD,
            KRAKEN_ABYSSAL_SCEPTER,
            JUGGERNAUT_PILEBUNKER_GAUNTLET,
            SERAPH_PRISMATIC_LANCE,
            GOOMOTHER_HIVE_BLADE
    );

    /** Deterministic 1:1 mapping from each V3 Boss Weapon ID to its Wave 2 Boss Core item ID. */
    public static final Map<String, String> WEAPON_TO_BOSS_CORE_ID;

    static {
        Map<String, String> map = new LinkedHashMap<>();
        map.put(LEVIATHAN_MAGMA_CLEAVER, CORE_OBSIDIAN_LEVIATHAN);
        map.put(INQUISITOR_JUDGMENT_HALBERD, CORE_ARCH_INQUISITOR);
        map.put(KRAKEN_ABYSSAL_SCEPTER, CORE_ABYSSAL_KRAKEN);
        map.put(JUGGERNAUT_PILEBUNKER_GAUNTLET, CORE_FERRO_JUGGERNAUT);
        map.put(SERAPH_PRISMATIC_LANCE, CORE_PRISMATIC_SERAPH);
        map.put(GOOMOTHER_HIVE_BLADE, CORE_PRIMORDIAL_GOOMOTHER);
        WEAPON_TO_BOSS_CORE_ID = Map.copyOf(map);
    }

    // -------------------------------------------------------------------------
    // Dedicated LatexSoundThrottle Channels & Gentle Volume Ceiling
    // -------------------------------------------------------------------------

    /** Anti-spam sound channel for V3 Boss Weapon melee impact accents. */
    public static final int CHANNEL_BOSS_WEAPON_MELEE = 70;

    /** Anti-spam sound channel for V3 Boss Weapon active ability casts. */
    public static final int CHANNEL_BOSS_WEAPON_ABILITY = 71;

    /** Minimum ticks between throttled melee SFX per player (0.35s). */
    public static final long MELEE_SFX_COOLDOWN_TICKS = 7L;

    /** Minimum ticks between throttled ability SFX per player (0.60s). */
    public static final long ABILITY_SFX_COOLDOWN_TICKS = 12L;

    /** Gentle calibrated volume ceiling for all V3 Boss Weapon playSound calls. */
    public static final float MAX_WEAPON_SFX_VOLUME = 0.88F;

    private static final Pattern VALID_PATH_PATTERN = Pattern.compile("^[a-z0-9_]+$");

    private BossWeaponIdsV3() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH_PATTERN.matcher(path).matches();
    }
}
