package com.latexcraft.v3.machine.synthesis;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths and grouped collections for the Wave 1 V3 Synthesis Machines module:
 * <ol>
 *   <li>Bioluminescent Resin Synthesizer ({@code bio_resin_synthesizer})</li>
 *   <li>Latex-Steel Infusion Chamber ({@code latex_steel_infuser})</li>
 *   <li>Vacuum Latex Condenser ({@code vacuum_latex_condenser})</li>
 * </ol>
 *
 * <p>Kept strictly free of Minecraft static registry initialization so pure-Java JUnit 5 tests can
 * verify all paths, uniqueness, and naming invariants without triggering MC bootstrap.
 */
public final class SynthesisIdsV3 {
    public static final String MOD_ID = ModIds.MOD_ID;

    // --- Machine Block / BlockEntity / Menu IDs (3) ---
    public static final String BIO_RESIN_SYNTHESIZER = "bio_resin_synthesizer";
    public static final String LATEX_STEEL_INFUSER = "latex_steel_infuser";
    public static final String VACUUM_LATEX_CONDENSER = "vacuum_latex_condenser";

    // --- Custom RecipeType / RecipeSerializer IDs (2) ---
    public static final String RECIPE_BIO_SYNTHESIS = "bio_synthesis";
    public static final String RECIPE_LATEX_INFUSION = "latex_infusion";
    public static final String JEI_VACUUM_CONDENSING = "vacuum_condensing";

    // --- Exclusive Synthesis Specialty Items (10, strictly scoped to owned prefixes) ---
    public static final String BIO_SYNTHESIZER_GEL = "bio_synthesizer_gel";
    public static final String BIO_SYNTHESIZER_NEON_CORE = "bio_synthesizer_neon_core";
    public static final String BIO_SYNTHESIZER_LIGHT_MODULE = "bio_synthesizer_light_module";
    public static final String BIO_SYNTHESIZER_LUMINOUS_RESIN = "bio_synthesizer_luminous_resin";

    public static final String INFUSION_CHAMBER_WEAPON_BLANK = "infusion_chamber_weapon_blank";
    public static final String INFUSION_CHAMBER_RELIC_MATRIX = "infusion_chamber_relic_matrix";
    public static final String INFUSION_CHAMBER_AETHER_CORE = "infusion_chamber_aether_core";
    public static final String INFUSION_CHAMBER_COIL_CELL = "infusion_chamber_coil_cell";

    public static final String VACUUM_CONDENSER_RUBBER_PEARL = "vacuum_condenser_rubber_pearl";
    public static final String VACUUM_CONDENSER_MIST_CANISTER = "vacuum_condenser_mist_canister";

    public static final List<String> MACHINE_BLOCK_IDS = List.of(
            BIO_RESIN_SYNTHESIZER,
            LATEX_STEEL_INFUSER,
            VACUUM_LATEX_CONDENSER
    );

    public static final List<String> SPECIALTY_ITEM_IDS = List.of(
            BIO_SYNTHESIZER_GEL,
            BIO_SYNTHESIZER_NEON_CORE,
            BIO_SYNTHESIZER_LIGHT_MODULE,
            BIO_SYNTHESIZER_LUMINOUS_RESIN,
            INFUSION_CHAMBER_WEAPON_BLANK,
            INFUSION_CHAMBER_RELIC_MATRIX,
            INFUSION_CHAMBER_AETHER_CORE,
            INFUSION_CHAMBER_COIL_CELL,
            VACUUM_CONDENSER_RUBBER_PEARL,
            VACUUM_CONDENSER_MIST_CANISTER
    );

    public static final List<String> RECIPE_TYPE_IDS = List.of(
            RECIPE_BIO_SYNTHESIS,
            RECIPE_LATEX_INFUSION
    );

    public static final List<String> ALL_ITEM_AND_BLOCK_IDS = Stream.concat(
            MACHINE_BLOCK_IDS.stream(),
            SPECIALTY_ITEM_IDS.stream()
    ).toList();

    private static final Pattern VALID_PATH_PATTERN = Pattern.compile("^[a-z0-9_]+$");

    private SynthesisIdsV3() {}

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
