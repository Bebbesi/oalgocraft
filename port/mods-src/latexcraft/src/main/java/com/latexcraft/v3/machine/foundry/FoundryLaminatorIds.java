package com.latexcraft.v3.machine.foundry;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths, item/block/fluid IDs, and helper collections for the Wave-1 v3
 * heavy steel &amp; molten-latex industrial machines:
 * <ul>
 *   <li>{@code latexcraft:molten_latex_foundry} ({@code latexcraft:molten_alloying})</li>
 *   <li>{@code latexcraft:steel_rubber_laminator} ({@code latexcraft:laminating})</li>
 * </ul>
 *
 * <p>Kept strictly free of Minecraft static registry initialization so pure-Java JUnit 5 tests can
 * inspect and validate every ID, fluid reference, and recipe tuple directly.
 */
public final class FoundryLaminatorIds {
    public static final String MOD_ID = ModIds.MOD_ID;

    // --- Machine Block, BlockEntity & Menu IDs (2) ---
    public static final String MOLTEN_LATEX_FOUNDRY = "molten_latex_foundry";
    public static final String STEEL_RUBBER_LAMINATOR = "steel_rubber_laminator";

    // --- Recipe Type & Serializer IDs (2) ---
    public static final String MOLTEN_ALLOYING_RECIPE = "molten_alloying";
    public static final String LAMINATING_RECIPE = "laminating";

    // --- Molten Foundry Output Component Items (6, prefixed molten_foundry_*) ---
    public static final String MOLTEN_FOUNDRY_STEEL_INGOT = "molten_foundry_steel_ingot";
    public static final String MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT = "molten_foundry_obsidian_rubber_ingot";
    public static final String MOLTEN_FOUNDRY_STRUCTURAL_BEAM = "molten_foundry_structural_beam";
    public static final String MOLTEN_FOUNDRY_ALLOY_ROD = "molten_foundry_alloy_rod";
    public static final String MOLTEN_FOUNDRY_SLAG_CATALYST = "molten_foundry_slag_catalyst";
    public static final String MOLTEN_FOUNDRY_TEMPERED_PLATE = "molten_foundry_tempered_plate";

    // --- Steel-Rubber Laminator Output Component Items (6, prefixed steel_laminator_*) ---
    public static final String STEEL_LAMINATOR_ARMORED_PLATE = "steel_laminator_armored_plate";
    public static final String STEEL_LAMINATOR_BALLISTIC_MESH = "steel_laminator_ballistic_mesh";
    public static final String STEEL_LAMINATOR_CONTAINMENT_BULKHEAD = "steel_laminator_containment_bulkhead";
    public static final String STEEL_LAMINATOR_BOSS_ARMOR_LINING = "steel_laminator_boss_armor_lining";
    public static final String STEEL_LAMINATOR_COMPOSITE_SHEET = "steel_laminator_composite_sheet";
    public static final String STEEL_LAMINATOR_HYDRAULIC_SEAL = "steel_laminator_hydraulic_seal";

    // --- Molten Black Latex Lava Fluid & Tag References (cross-module via registry/tag) ---
    public static final String MOLTEN_LATEX_TAG_PATH = "molten_latex";
    public static final String MOLTEN_LATEX_FLUID_PRIMARY = MOD_ID + ":molten_latex";
    public static final String MOLTEN_LATEX_FLUID_FLOWING = MOD_ID + ":molten_latex_flowing";
    public static final String MOLTEN_LATEX_FLUID_ALT = MOD_ID + ":molten_latex_fluid";
    public static final String MOLTEN_LATEX_FLUID_ALT_FLOWING = MOD_ID + ":molten_latex_fluid_flowing";
    public static final String MOLTEN_LATEX_BUCKET_PRIMARY = MOD_ID + ":molten_latex_bucket";

    public static final Set<String> ACCEPTED_MOLTEN_LATEX_FLUID_IDS = Set.of(
            MOLTEN_LATEX_FLUID_PRIMARY,
            MOLTEN_LATEX_FLUID_FLOWING,
            MOLTEN_LATEX_FLUID_ALT,
            MOLTEN_LATEX_FLUID_ALT_FLOWING
    );

    public static final List<String> MACHINE_BLOCK_IDS = List.of(
            MOLTEN_LATEX_FOUNDRY,
            STEEL_RUBBER_LAMINATOR
    );

    public static final List<String> FOUNDRY_ITEM_IDS = List.of(
            MOLTEN_FOUNDRY_STEEL_INGOT,
            MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT,
            MOLTEN_FOUNDRY_STRUCTURAL_BEAM,
            MOLTEN_FOUNDRY_ALLOY_ROD,
            MOLTEN_FOUNDRY_SLAG_CATALYST,
            MOLTEN_FOUNDRY_TEMPERED_PLATE
    );

    public static final List<String> LAMINATOR_ITEM_IDS = List.of(
            STEEL_LAMINATOR_ARMORED_PLATE,
            STEEL_LAMINATOR_BALLISTIC_MESH,
            STEEL_LAMINATOR_CONTAINMENT_BULKHEAD,
            STEEL_LAMINATOR_BOSS_ARMOR_LINING,
            STEEL_LAMINATOR_COMPOSITE_SHEET,
            STEEL_LAMINATOR_HYDRAULIC_SEAL
    );

    public static final List<String> ALL_CRAFTED_ITEM_IDS = List.of(
            MOLTEN_FOUNDRY_STEEL_INGOT,
            MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT,
            MOLTEN_FOUNDRY_STRUCTURAL_BEAM,
            MOLTEN_FOUNDRY_ALLOY_ROD,
            MOLTEN_FOUNDRY_SLAG_CATALYST,
            MOLTEN_FOUNDRY_TEMPERED_PLATE,
            STEEL_LAMINATOR_ARMORED_PLATE,
            STEEL_LAMINATOR_BALLISTIC_MESH,
            STEEL_LAMINATOR_CONTAINMENT_BULKHEAD,
            STEEL_LAMINATOR_BOSS_ARMOR_LINING,
            STEEL_LAMINATOR_COMPOSITE_SHEET,
            STEEL_LAMINATOR_HYDRAULIC_SEAL
    );

    public static final List<String> ALL_CREATIVE_ITEM_IDS = List.of(
            MOLTEN_LATEX_FOUNDRY,
            STEEL_RUBBER_LAMINATOR,
            MOLTEN_FOUNDRY_STEEL_INGOT,
            MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT,
            MOLTEN_FOUNDRY_STRUCTURAL_BEAM,
            MOLTEN_FOUNDRY_ALLOY_ROD,
            MOLTEN_FOUNDRY_SLAG_CATALYST,
            MOLTEN_FOUNDRY_TEMPERED_PLATE,
            STEEL_LAMINATOR_ARMORED_PLATE,
            STEEL_LAMINATOR_BALLISTIC_MESH,
            STEEL_LAMINATOR_CONTAINMENT_BULKHEAD,
            STEEL_LAMINATOR_BOSS_ARMOR_LINING,
            STEEL_LAMINATOR_COMPOSITE_SHEET,
            STEEL_LAMINATOR_HYDRAULIC_SEAL
    );

    private static final Pattern VALID_PATH = Pattern.compile("^[a-z0-9_]+$");

    private FoundryLaminatorIds() {}

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    public static String full(String path) {
        return MOD_ID + ":" + path;
    }

    public static boolean isValidPath(String path) {
        return path != null && VALID_PATH.matcher(path).matches();
    }

    public static boolean isAcceptedMoltenLatexFluidId(String fluidId) {
        return fluidId != null && ACCEPTED_MOLTEN_LATEX_FLUID_IDS.contains(fluidId);
    }
}
