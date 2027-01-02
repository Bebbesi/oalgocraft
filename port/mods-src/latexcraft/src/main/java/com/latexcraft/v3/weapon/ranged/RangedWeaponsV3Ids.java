package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry identifiers for the 5 Wave 2 LatexCraft V3 Ranged, Grapple &amp; Aquatic
 * Weapons and their 5 custom projectile entities.
 *
 * <p>Pure-Java constants with zero Minecraft registry bootstrap so unit tests can inspect every ID
 * safely without starting a game runtime.
 */
public final class RangedWeaponsV3Ids {

    public static final String MOD_ID = ModIds.MOD_ID;

    // 5 Ranged, Grapple & Aquatic Weapons
    public static final String VULCANIZED_RAIL_HARPOON = "v3_vulcanized_rail_harpoon";
    public static final String CHROME_POLYMER_CROSSBOW = "v3_chrome_polymer_crossbow";
    public static final String TENDRIL_GRAPPLE_WHIP = "v3_tendril_grapple_whip";
    public static final String MOLTEN_CORE_STAFF = "v3_molten_core_staff";
    public static final String ABYSSAL_BIOLUM_TRIDENT = "v3_abyssal_biolum_trident";

    // 5 Custom Projectile Entities
    public static final String RAIL_HARPOON_PROJECTILE = "v3_wpn_ranged_rail_harpoon_projectile";
    public static final String PRESSURIZED_BOLT_PROJECTILE = "v3_wpn_ranged_pressurized_bolt";
    public static final String TENDRIL_GRAPPLE_PROJECTILE = "v3_wpn_ranged_tendril_grapple";
    public static final String MOLTEN_GLOB_PROJECTILE = "v3_wpn_ranged_molten_glob";
    public static final String ABYSSAL_TRIDENT_PROJECTILE = "v3_wpn_ranged_abyssal_trident";

    // Attribute Modifier Path Strings (kept as pure Strings so RangedWeaponsV3Ids stays 100% pure Java)
    public static final String TENDRIL_WHIP_REACH_MODIFIER_PATH = "v3_wpn_ranged_tendril_whip_reach";
    public static final String MOLTEN_STAFF_REACH_MODIFIER_PATH = "v3_wpn_ranged_molten_staff_reach";
    public static final String ABYSSAL_TRIDENT_REACH_MODIFIER_PATH = "v3_wpn_ranged_abyssal_trident_reach";

    /** All 5 weapon item registry paths in creative-tab display order. */
    public static final List<String> WEAPON_IDS = List.of(
            VULCANIZED_RAIL_HARPOON,
            CHROME_POLYMER_CROSSBOW,
            TENDRIL_GRAPPLE_WHIP,
            MOLTEN_CORE_STAFF,
            ABYSSAL_BIOLUM_TRIDENT
    );

    /** All 5 custom projectile entity type registry paths. */
    public static final List<String> PROJECTILE_ENTITY_IDS = List.of(
            RAIL_HARPOON_PROJECTILE,
            PRESSURIZED_BOLT_PROJECTILE,
            TENDRIL_GRAPPLE_PROJECTILE,
            MOLTEN_GLOB_PROJECTILE,
            ABYSSAL_TRIDENT_PROJECTILE
    );

    /** All 10 canonical IDs owned by {@code com.latexcraft.v3.weapon.ranged}. */
    public static final List<String> ALL_IDS = List.of(
            VULCANIZED_RAIL_HARPOON,
            CHROME_POLYMER_CROSSBOW,
            TENDRIL_GRAPPLE_WHIP,
            MOLTEN_CORE_STAFF,
            ABYSSAL_BIOLUM_TRIDENT,
            RAIL_HARPOON_PROJECTILE,
            PRESSURIZED_BOLT_PROJECTILE,
            TENDRIL_GRAPPLE_PROJECTILE,
            MOLTEN_GLOB_PROJECTILE,
            ABYSSAL_TRIDENT_PROJECTILE
    );

    private static final Pattern VALID_PATH = Pattern.compile("^[a-z0-9_]+$");

    private RangedWeaponsV3Ids() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH.matcher(path).matches();
    }
}
