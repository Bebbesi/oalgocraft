package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

/**
 * Canonical V3 registry paths and helper collections for the Industrial Vulcanizer
 * and High-Pressure Polymer Extruder machine suite.
 *
 * <p>Deliberately free of Minecraft static registry initialization so pure-Java JUnit 5 tests can
 * inspect IDs and validate asset/data completeness without bootstrapping the game registries.
 */
public final class VulcanizerExtruderIds {
    public static final String MOD_ID = ModIds.MOD_ID;

    // Flagship V3 Machines (Blocks + BlockItems + BlockEntities + Menus)
    public static final String INDUSTRIAL_VULCANIZER = "industrial_vulcanizer";
    public static final String POLYMER_EXTRUDER = "polymer_extruder";

    // RecipeTypes & Serializers (strictly distinct from v1 latexcraft:vulcanizing)
    public static final String INDUSTRIAL_VULCANIZING_RECIPE = "industrial_vulcanizing";
    public static final String EXTRUDING_RECIPE = "extruding";

    // Machine-crafted industrial components (prefixed vulcanizer_* / polymer_extruder_*)
    public static final String VULCANIZER_RUBBER_SHEET = "vulcanizer_rubber_sheet";
    public static final String VULCANIZER_HARDENED_CORE = "vulcanizer_hardened_core";
    public static final String VULCANIZER_ELASTOMER_PLATE = "vulcanizer_elastomer_plate";

    public static final String POLYMER_EXTRUDER_CABLE = "polymer_extruder_cable";
    public static final String POLYMER_EXTRUDER_TUBING = "polymer_extruder_tubing";
    public static final String POLYMER_EXTRUDER_ELASTIC_BAND = "polymer_extruder_elastic_band";
    public static final String POLYMER_EXTRUDER_WEAPON_CHASSIS = "polymer_extruder_weapon_chassis";
    public static final String POLYMER_EXTRUDER_ARMOR_PLATE = "polymer_extruder_armor_plate";

    // Subtle non-spammy machine sound events
    public static final String SOUND_INDUSTRIAL_VULCANIZER_HUM = "vulcanizer_industrial_hum";
    public static final String SOUND_POLYMER_EXTRUDER_PRESS = "polymer_extruder_press";

    // Cross-module canonical fluid IDs (checked by Identifier without hard compile-time coupling)
    public static final String FLUID_MOLTEN_LATEX = MOD_ID + ":molten_latex";
    public static final String FLUID_MOLTEN_LATEX_FLOWING = MOD_ID + ":molten_latex_flowing";
    public static final String ITEM_MOLTEN_LATEX_BUCKET = MOD_ID + ":molten_latex_bucket";

    public static final List<String> MACHINE_BLOCK_IDS = List.of(
            INDUSTRIAL_VULCANIZER,
            POLYMER_EXTRUDER
    );

    public static final List<String> COMPONENT_ITEM_IDS = List.of(
            VULCANIZER_RUBBER_SHEET,
            VULCANIZER_HARDENED_CORE,
            VULCANIZER_ELASTOMER_PLATE,
            POLYMER_EXTRUDER_CABLE,
            POLYMER_EXTRUDER_TUBING,
            POLYMER_EXTRUDER_ELASTIC_BAND,
            POLYMER_EXTRUDER_WEAPON_CHASSIS,
            POLYMER_EXTRUDER_ARMOR_PLATE
    );

    public static final List<String> ALL_CREATIVE_ITEM_IDS = List.of(
            INDUSTRIAL_VULCANIZER,
            POLYMER_EXTRUDER,
            VULCANIZER_RUBBER_SHEET,
            VULCANIZER_HARDENED_CORE,
            VULCANIZER_ELASTOMER_PLATE,
            POLYMER_EXTRUDER_CABLE,
            POLYMER_EXTRUDER_TUBING,
            POLYMER_EXTRUDER_ELASTIC_BAND,
            POLYMER_EXTRUDER_WEAPON_CHASSIS,
            POLYMER_EXTRUDER_ARMOR_PLATE
    );

    public static final List<String> SOUND_IDS = List.of(
            SOUND_INDUSTRIAL_VULCANIZER_HUM,
            SOUND_POLYMER_EXTRUDER_PRESS
    );

    private static final Pattern VALID_PATH = Pattern.compile("^[a-z0-9_]+$");

    private VulcanizerExtruderIds() {}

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
