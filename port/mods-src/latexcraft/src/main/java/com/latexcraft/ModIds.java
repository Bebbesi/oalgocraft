package com.latexcraft;

import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;

/**
 * Canonical registry paths, mod identifiers, and helper collections for LatexCraft.
 *
 * <p>All paths follow Minecraft's lowercase {@code [a-z0-9_]+} convention and are kept free of
 * Minecraft static registry initialization so pure-Java unit tests can inspect them directly.
 */
public final class ModIds {
    public static final String MOD_ID = "latexcraft";

    // Optional soft-integration mod IDs (guarded via ModList.get().isLoaded(...))
    public static final String MOD_INDUSTRIAL_FOREGOING = "industrialforegoing";
    public static final String MOD_CURIOS = "curios";
    public static final String MOD_FBXSKINS = "fbxskins";
    public static final String MOD_TITANIUM = "titanium";
    public static final String MOD_JEI = "jei";

    // Fluids (4)
    public static final String LIQUID_LATEX = "liquid_latex";
    public static final String LIQUID_LATEX_FLOWING = "liquid_latex_flowing";
    public static final String LIQUID_LATEX_BLOCK = "liquid_latex_block";
    public static final String LIQUID_LATEX_BUCKET = "liquid_latex_bucket";

    // Ingredients (9)
    public static final String RAW_LATEX_BOTTLE = "raw_latex_bottle";
    public static final String LATEX_SHEET = "latex_sheet";
    public static final String VULCANIZED_RUBBER = "vulcanized_rubber";
    public static final String RUBBER_STEEL_INGOT = "rubber_steel_ingot";
    public static final String RUBBER_STEEL_NUGGET = "rubber_steel_nugget";
    public static final String LATEX_GOO_BALL = "latex_goo_ball";
    public static final String FILTER_CARTRIDGE = "filter_cartridge";
    public static final String STEEL_RING = "steel_ring";
    public static final String LATEX_STRAP = "latex_strap";

    // Wearables (15)
    public static final String GAS_MASK = "gas_mask";
    public static final String TACTICAL_GAS_MASK = "tactical_gas_mask";
    public static final String LATEX_CATSUIT_CHEST = "latex_catsuit_chest";
    public static final String LATEX_CATSUIT_LEGGINGS = "latex_catsuit_leggings";
    public static final String LATEX_HARNESS = "latex_harness";
    public static final String LATEX_GLOVES = "latex_gloves";
    public static final String LATEX_BOOTS = "latex_boots";
    public static final String LATEX_HEELS = "latex_heels";
    public static final String LATEX_COLLAR = "latex_collar";
    public static final String REINFORCED_COLLAR = "reinforced_collar";
    public static final String RUBBER_STEEL_HELMET = "rubber_steel_helmet";
    public static final String RUBBER_STEEL_CHESTPLATE = "rubber_steel_chestplate";
    public static final String RUBBER_STEEL_LEGGINGS = "rubber_steel_leggings";
    public static final String RUBBER_STEEL_BOOTS = "rubber_steel_boots";
    public static final String LATEX_LEASH = "latex_leash";

    // Weapons (5) & Entity (1)
    public static final String RUBBER_STEEL_BATON = "rubber_steel_baton";
    public static final String RUBBER_STEEL_MAUL = "rubber_steel_maul";
    public static final String LATEX_WHIP = "latex_whip";
    public static final String RUBBER_STEEL_BLADE = "rubber_steel_blade";
    public static final String GOO_SPRAYER = "goo_sprayer";
    public static final String LATEX_GOO_PROJECTILE = "latex_goo_projectile";

    // Blocks (20)
    public static final String LATEX_TAP = "latex_tap";
    public static final String LATEX_VAT = "latex_vat";
    public static final String VULCANIZER = "vulcanizer";
    public static final String BLACK_LATEX_BLOCK = "black_latex_block";
    public static final String CRIMSON_LATEX_BLOCK = "crimson_latex_block";
    public static final String PINK_LATEX_BLOCK = "pink_latex_block";
    public static final String CYAN_LATEX_BLOCK = "cyan_latex_block";
    public static final String WHITE_LATEX_BLOCK = "white_latex_block";
    public static final String SMOKED_LATEX_BLOCK = "smoked_latex_block";
    public static final String LATEX_PANEL = "latex_panel";
    public static final String LATEX_TILES = "latex_tiles";
    public static final String PADDED_LATEX_BLOCK = "padded_latex_block";
    public static final String RUBBER_BLOCK = "rubber_block";
    public static final String RUBBER_STEEL_BLOCK = "rubber_steel_block";
    public static final String RUBBER_STEEL_GRATE = "rubber_steel_grate";
    public static final String HAZARD_RUBBER_BLOCK = "hazard_rubber_block";
    public static final String LATEX_GOO_TRAP = "latex_goo_trap";
    public static final String PRESSURE_GOO_MINE = "pressure_goo_mine";
    public static final String SOLID_GOO_BLOCK = "solid_goo_block";
    public static final String TETHER_POST = "tether_post";

    // Sounds (8)
    public static final String WHIP_CRACK = "whip_crack";
    public static final String HEEL_CLICK = "heel_click";
    public static final String GOO_SQUELCH = "goo_squelch";
    public static final String RUBBER_BOUNCE = "rubber_bounce";
    public static final String GAS_MASK_BREATH = "gas_mask_breath";
    public static final String LATEX_SQUEAK = "latex_squeak";
    public static final String BATON_SHOCK = "baton_shock";
    public static final String LEASH_ATTACH = "leash_attach";

    // Auxiliary registry IDs (components, creative tab, menus, recipes, attachments)
    public static final String CREATIVE_TAB_MAIN = "main";
    public static final String COMPONENT_LATEX_COLOR = "latex_color";
    public static final String COMPONENT_LATEX_GLOSS = "latex_gloss";
    public static final String COMPONENT_FILTER_CHARGE = "filter_charge";
    public static final String COMPONENT_LEASH_TARGET = "leash_target";
    public static final String VULCANIZER_RECIPE = "vulcanizing";
    public static final String VULCANIZER_MENU = "vulcanizer";
    public static final String ATTACHMENT_LEASH_STATE = "leash_state";

    // Canonical grouped ID lists (for datagen & unit test verification)
    public static final List<String> FLUID_IDS = List.of(
            LIQUID_LATEX,
            LIQUID_LATEX_FLOWING,
            LIQUID_LATEX_BLOCK,
            LIQUID_LATEX_BUCKET
    );

    public static final List<String> INGREDIENT_IDS = List.of(
            RAW_LATEX_BOTTLE,
            LATEX_SHEET,
            VULCANIZED_RUBBER,
            RUBBER_STEEL_INGOT,
            RUBBER_STEEL_NUGGET,
            LATEX_GOO_BALL,
            FILTER_CARTRIDGE,
            STEEL_RING,
            LATEX_STRAP
    );

    public static final List<String> WEARABLE_IDS = List.of(
            GAS_MASK,
            TACTICAL_GAS_MASK,
            LATEX_CATSUIT_CHEST,
            LATEX_CATSUIT_LEGGINGS,
            LATEX_HARNESS,
            LATEX_GLOVES,
            LATEX_BOOTS,
            LATEX_HEELS,
            LATEX_COLLAR,
            REINFORCED_COLLAR,
            RUBBER_STEEL_HELMET,
            RUBBER_STEEL_CHESTPLATE,
            RUBBER_STEEL_LEGGINGS,
            RUBBER_STEEL_BOOTS,
            LATEX_LEASH
    );

    public static final List<String> WEAPON_IDS = List.of(
            RUBBER_STEEL_BATON,
            RUBBER_STEEL_MAUL,
            LATEX_WHIP,
            RUBBER_STEEL_BLADE,
            GOO_SPRAYER
    );

    public static final List<String> ENTITY_IDS = List.of(
            LATEX_GOO_PROJECTILE
    );

    public static final List<String> BLOCK_IDS = List.of(
            LATEX_TAP,
            LATEX_VAT,
            VULCANIZER,
            BLACK_LATEX_BLOCK,
            CRIMSON_LATEX_BLOCK,
            PINK_LATEX_BLOCK,
            CYAN_LATEX_BLOCK,
            WHITE_LATEX_BLOCK,
            SMOKED_LATEX_BLOCK,
            LATEX_PANEL,
            LATEX_TILES,
            PADDED_LATEX_BLOCK,
            RUBBER_BLOCK,
            RUBBER_STEEL_BLOCK,
            RUBBER_STEEL_GRATE,
            HAZARD_RUBBER_BLOCK,
            LATEX_GOO_TRAP,
            PRESSURE_GOO_MINE,
            SOLID_GOO_BLOCK,
            TETHER_POST
    );

    public static final List<String> SOUND_IDS = List.of(
            WHIP_CRACK,
            HEEL_CLICK,
            GOO_SQUELCH,
            RUBBER_BOUNCE,
            GAS_MASK_BREATH,
            LATEX_SQUEAK,
            BATON_SHOCK,
            LEASH_ATTACH
    );

    /** All 30 standalone non-block item IDs (bucket + ingredients + wearables + weapons). */
    public static final List<String> STANDALONE_ITEM_IDS = Stream.of(
            List.of(LIQUID_LATEX_BUCKET),
            INGREDIENT_IDS,
            WEARABLE_IDS,
            WEAPON_IDS
    ).flatMap(List::stream).toList();

    /** All 62 canonical content IDs across fluids, ingredients, wearables, weapons, entities, blocks, and sounds. */
    public static final List<String> ALL_CANONICAL_IDS = Stream.of(
            FLUID_IDS,
            INGREDIENT_IDS,
            WEARABLE_IDS,
            WEAPON_IDS,
            ENTITY_IDS,
            BLOCK_IDS,
            SOUND_IDS
    ).flatMap(List::stream).toList();

    private static final Pattern VALID_PATH_PATTERN = Pattern.compile("^[a-z0-9_]+$");

    private ModIds() {}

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
