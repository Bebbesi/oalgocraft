package com.latexcraft.v3.machine.vulcanizer;

import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Optional;
import java.util.Set;

/**
 * Pure-Java hydraulic pressure, recipe-resolution, power-switching, and clamping helpers for the
 * V3 High-Pressure Polymer Extruder ({@code latexcraft:polymer_extruder}).
 *
 * <p>Deliberately free of Minecraft static registry initialization so JUnit 5 tests can directly
 * verify extrusion recipes, hydraulic pressure build-up, die overdrive, NBT bounds, and GUI math.
 */
public final class PolymerExtruderLogic {
    // Capacities & hydraulic constants (all <= Short.MAX_VALUE for 16-bit ContainerData sync)
    public static final int ENERGY_CAPACITY_FE = 32_000;
    public static final int ENERGY_MAX_RECEIVE_FE = 400;
    public static final int DEFAULT_FE_PER_TICK = 36;
    public static final int DEFAULT_EXTRUSION_TIME = 140;
    public static final int MAX_SYNCED_SHORT = Short.MAX_VALUE;

    // Hydraulic pressure scale (0 .. 1000 bar)
    public static final int MIN_PRESSURE = 0;
    public static final int MAX_PRESSURE = 1_000;
    public static final int OVERDRIVE_PRESSURE_THRESHOLD = 800;
    public static final int PRESSURE_BUILD_PER_TICK = 8;
    public static final int PRESSURE_DECAY_PER_TICK = 3;

    // Subtle audio cooldown (minimum ticks between active hydraulic press sound triggers)
    public static final int SOUND_COOLDOWN_TICKS = 85;

    // Container slots
    public static final int SLOT_POLYMER = 0;
    public static final int SLOT_CORE = 1;
    public static final int SLOT_FUEL = 2;
    public static final int SLOT_OUTPUT = 3;
    public static final int SLOT_BYPRODUCT = 4;
    public static final int SLOT_COUNT = 5;

    // ContainerData indices
    public static final int DATA_PROGRESS = 0;
    public static final int DATA_MAX_PROGRESS = 1;
    public static final int DATA_BURN_TIME = 2;
    public static final int DATA_BURN_DURATION = 3;
    public static final int DATA_PRESSURE = 4;
    public static final int DATA_MAX_PRESSURE = 5;
    public static final int DATA_ENERGY = 6;
    public static final int DATA_ENERGY_CAPACITY = 7;
    public static final int DATA_COUNT = 8;

    // Canonical item IDs
    private static final String ID_LATEX_SHEET = ModIds.full(ModIds.LATEX_SHEET);
    private static final String ID_VULCANIZED_RUBBER = ModIds.full(ModIds.VULCANIZED_RUBBER);
    private static final String ID_RUBBER_STEEL_INGOT = ModIds.full(ModIds.RUBBER_STEEL_INGOT);
    private static final String ID_RUBBER_STEEL_NUGGET = ModIds.full(ModIds.RUBBER_STEEL_NUGGET);
    private static final String ID_LATEX_STRAP = ModIds.full(ModIds.LATEX_STRAP);
    private static final String ID_STEEL_RING = ModIds.full(ModIds.STEEL_RING);
    private static final String ID_FILTER_CARTRIDGE = ModIds.full(ModIds.FILTER_CARTRIDGE);
    private static final String ID_RUBBER_STEEL_GRATE = ModIds.full(ModIds.RUBBER_STEEL_GRATE);
    private static final String ID_LATEX_PANEL = ModIds.full(ModIds.LATEX_PANEL);
    private static final String ID_LATEX_TILES = ModIds.full(ModIds.LATEX_TILES);
    private static final String ID_PRESSURIZED_PIPE = ModIdsV2.full(ModIdsV2.PRESSURIZED_LATEX_PIPE);
    private static final String ID_INDUSTRIAL_STEEL_PILLAR = ModIdsV2.full(ModIdsV2.INDUSTRIAL_STEEL_PILLAR);
    private static final String ID_INDUSTRIAL_CATWALK = ModIdsV2.full(ModIdsV2.INDUSTRIAL_CATWALK);
    private static final String ID_INDUSTRIAL_VENT = ModIdsV2.full(ModIdsV2.INDUSTRIAL_VENT_BLOCK);
    private static final String ID_RUBBER_BUMPER = ModIdsV2.full(ModIdsV2.RUBBER_BUMPER_BLOCK);
    private static final String ID_VULCANIZER_RUBBER_SHEET = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_RUBBER_SHEET);
    private static final String ID_VULCANIZER_HARDENED_CORE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_HARDENED_CORE);
    private static final String ID_VULCANIZER_ELASTOMER_PLATE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.VULCANIZER_ELASTOMER_PLATE);
    private static final String ID_EXTRUDER_CABLE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.POLYMER_EXTRUDER_CABLE);
    private static final String ID_EXTRUDER_TUBING = VulcanizerExtruderIds.full(VulcanizerExtruderIds.POLYMER_EXTRUDER_TUBING);
    private static final String ID_EXTRUDER_ELASTIC_BAND = VulcanizerExtruderIds.full(VulcanizerExtruderIds.POLYMER_EXTRUDER_ELASTIC_BAND);
    private static final String ID_EXTRUDER_WEAPON_CHASSIS = VulcanizerExtruderIds.full(VulcanizerExtruderIds.POLYMER_EXTRUDER_WEAPON_CHASSIS);
    private static final String ID_EXTRUDER_ARMOR_PLATE = VulcanizerExtruderIds.full(VulcanizerExtruderIds.POLYMER_EXTRUDER_ARMOR_PLATE);

    private static final Set<String> CONDUCTOR_CORES = Set.of(
            "minecraft:copper_ingot",
            "minecraft:gold_ingot",
            "minecraft:redstone"
    );

    private static final Set<String> STEEL_ALLOY_CORES = Set.of(
            ID_RUBBER_STEEL_INGOT,
            "minecraft:iron_ingot",
            "latexcraft:chrome_ferrite_ingot",
            "latexcraft:ferro_polymer_ingot"
    );

    private static final Set<String> HEAVY_ALLOY_CORES = Set.of(
            ID_RUBBER_STEEL_INGOT,
            "latexcraft:chrome_ferrite_ingot",
            "latexcraft:elastium_ingot",
            "latexcraft:ferro_polymer_ingot"
    );

    /**
     * Pure-Java extrusion recipe descriptor used for built-in fallback resolution and JUnit testing.
     */
    public record RecipeSpec(
            String id,
            String requiredPolymerId,
            Set<String> allowedCoreIds,
            int minPressure,
            String outputId,
            int outputCount,
            String byproductId,
            int byproductCount,
            float byproductChance,
            int extrusionTimeTicks,
            int fePerTick,
            float experience
    ) {
        public boolean consumesCore() {
            return allowedCoreIds != null && !allowedCoreIds.isEmpty();
        }

        public boolean matchesIngredients(String polymerItemId, String coreItemId) {
            if (polymerItemId == null || !requiredPolymerId.equals(polymerItemId)) {
                return false;
            }
            boolean hasCore = coreItemId != null && !coreItemId.isEmpty();
            if (consumesCore()) {
                return hasCore && allowedCoreIds.contains(coreItemId);
            }
            return !hasCore;
        }

        public boolean matches(String polymerItemId, String coreItemId, int currentPressure) {
            return currentPressure >= minPressure && matchesIngredients(polymerItemId, coreItemId);
        }
    }

    /**
     * 16 built-in High-Pressure Polymer Extruder recipes mirroring the JSON datapack recipes.
     */
    private static final List<RecipeSpec> BUILTIN_RECIPES = List.of(
            // 1. Latex-Insulated Cable (vulcanized rubber + copper/conductor)
            new RecipeSpec(
                    "polymer_extruder_cable_from_rubber",
                    ID_VULCANIZED_RUBBER,
                    CONDUCTOR_CORES,
                    150,
                    ID_EXTRUDER_CABLE,
                    4,
                    ID_LATEX_STRAP,
                    1,
                    0.20F,
                    120,
                    32,
                    0.45F
            ),
            // 2. Latex-Insulated Cable high-yield from Vulcanized Rubber Sheet + conductor
            new RecipeSpec(
                    "polymer_extruder_cable_from_sheet",
                    ID_VULCANIZER_RUBBER_SHEET,
                    CONDUCTOR_CORES,
                    200,
                    ID_EXTRUDER_CABLE,
                    6,
                    null,
                    0,
                    0.0F,
                    130,
                    36,
                    0.55F
            ),
            // 3. Armored Latex Tubing (vulcanized rubber sheet + steel/chrome-ferrite)
            new RecipeSpec(
                    "polymer_extruder_armored_tubing",
                    ID_VULCANIZER_RUBBER_SHEET,
                    STEEL_ALLOY_CORES,
                    300,
                    ID_EXTRUDER_TUBING,
                    3,
                    ID_RUBBER_STEEL_NUGGET,
                    2,
                    0.30F,
                    150,
                    40,
                    0.65F
            ),
            // 4. Pressurized Latex Pipe directly from Armored Tubing + Steel Ring
            new RecipeSpec(
                    "polymer_extruder_pressurized_pipe",
                    ID_EXTRUDER_TUBING,
                    Set.of(ID_STEEL_RING),
                    250,
                    ID_PRESSURIZED_PIPE,
                    4,
                    null,
                    0,
                    0.0F,
                    130,
                    36,
                    0.60F
            ),
            // 5. High-Tension Elastic Band from Vulcanized Rubber Sheet (no core)
            new RecipeSpec(
                    "polymer_extruder_elastic_band_sheet",
                    ID_VULCANIZER_RUBBER_SHEET,
                    Set.of(),
                    120,
                    ID_EXTRUDER_ELASTIC_BAND,
                    4,
                    ID_LATEX_STRAP,
                    1,
                    0.25F,
                    110,
                    28,
                    0.40F
            ),
            // 6. High-Tension Elastic Band from Latex Sheet + String
            new RecipeSpec(
                    "polymer_extruder_elastic_band_string",
                    ID_LATEX_SHEET,
                    Set.of("minecraft:string"),
                    100,
                    ID_EXTRUDER_ELASTIC_BAND,
                    3,
                    null,
                    0,
                    0.0F,
                    110,
                    24,
                    0.35F
            ),
            // 7. Extruded Polymer-Steel Weapon Chassis (reinforced elastomer plate + heavy alloy core)
            new RecipeSpec(
                    "polymer_extruder_weapon_chassis",
                    ID_VULCANIZER_ELASTOMER_PLATE,
                    HEAVY_ALLOY_CORES,
                    550,
                    ID_EXTRUDER_WEAPON_CHASSIS,
                    1,
                    ID_RUBBER_STEEL_NUGGET,
                    3,
                    0.40F,
                    190,
                    48,
                    0.90F
            ),
            // 8. Extruded Elastomer Armor Lining (reinforced elastomer plate + hardened core)
            new RecipeSpec(
                    "polymer_extruder_armor_plate",
                    ID_VULCANIZER_ELASTOMER_PLATE,
                    Set.of(ID_VULCANIZER_HARDENED_CORE),
                    600,
                    ID_EXTRUDER_ARMOR_PLATE,
                    2,
                    ID_EXTRUDER_ELASTIC_BAND,
                    1,
                    0.35F,
                    200,
                    52,
                    0.95F
            ),
            // 9. Rubber-Steel Grate (vulcanized rubber + rubber-steel/iron core)
            new RecipeSpec(
                    "polymer_extruder_rubber_steel_grate",
                    ID_VULCANIZED_RUBBER,
                    STEEL_ALLOY_CORES,
                    250,
                    ID_RUBBER_STEEL_GRATE,
                    4,
                    ID_RUBBER_STEEL_NUGGET,
                    1,
                    0.25F,
                    140,
                    36,
                    0.55F
            ),
            // 10. Latex Strap bulk extrusion from Latex Sheet (no core)
            new RecipeSpec(
                    "polymer_extruder_latex_strap",
                    ID_LATEX_SHEET,
                    Set.of(),
                    80,
                    ID_LATEX_STRAP,
                    4,
                    null,
                    0,
                    0.0F,
                    100,
                    24,
                    0.30F
            ),
            // 11. Steel Rings bulk stamping from Rubber-Steel Ingot (no core)
            new RecipeSpec(
                    "polymer_extruder_steel_ring",
                    ID_RUBBER_STEEL_INGOT,
                    Set.of(),
                    200,
                    ID_STEEL_RING,
                    6,
                    ID_RUBBER_STEEL_NUGGET,
                    1,
                    0.30F,
                    120,
                    32,
                    0.45F
            ),
            // 12. Filter Cartridge extrusion (vulcanized rubber + charcoal/coal)
            new RecipeSpec(
                    "polymer_extruder_filter_cartridge",
                    ID_VULCANIZED_RUBBER,
                    Set.of("minecraft:charcoal", "minecraft:coal"),
                    180,
                    ID_FILTER_CARTRIDGE,
                    2,
                    null,
                    0,
                    0.0F,
                    130,
                    32,
                    0.50F
            ),
            // 13. Latex Panel precision extrusion (latex sheet + iron nugget/quartz)
            new RecipeSpec(
                    "polymer_extruder_latex_panel",
                    ID_LATEX_SHEET,
                    Set.of("minecraft:quartz", "minecraft:iron_nugget"),
                    120,
                    ID_LATEX_PANEL,
                    4,
                    null,
                    0,
                    0.0F,
                    110,
                    28,
                    0.35F
            ),
            // 14. Latex Tiles precision extrusion (vulcanized rubber + clay/stone)
            new RecipeSpec(
                    "polymer_extruder_latex_tiles",
                    ID_VULCANIZED_RUBBER,
                    Set.of("minecraft:smooth_stone", "minecraft:deepslate"),
                    150,
                    ID_LATEX_TILES,
                    4,
                    null,
                    0,
                    0.0F,
                    120,
                    28,
                    0.40F
            ),
            // 15. Industrial Steel Pillar (reinforced elastomer plate + iron bars)
            new RecipeSpec(
                    "polymer_extruder_steel_pillar",
                    ID_VULCANIZER_ELASTOMER_PLATE,
                    Set.of("minecraft:iron_bars"),
                    350,
                    ID_INDUSTRIAL_STEEL_PILLAR,
                    4,
                    null,
                    0,
                    0.0F,
                    150,
                    40,
                    0.60F
            ),
            // 16. Industrial Catwalk (rubber-steel grate + elastic band)
            new RecipeSpec(
                    "polymer_extruder_catwalk",
                    ID_RUBBER_STEEL_GRATE,
                    Set.of(ID_EXTRUDER_ELASTIC_BAND),
                    220,
                    ID_INDUSTRIAL_CATWALK,
                    4,
                    null,
                    0,
                    0.0F,
                    130,
                    32,
                    0.50F
            ),
            // 17. Industrial Vent Block (armored tubing + iron bars)
            new RecipeSpec(
                    "polymer_extruder_industrial_vent",
                    ID_EXTRUDER_TUBING,
                    Set.of("minecraft:iron_bars"),
                    240,
                    ID_INDUSTRIAL_VENT,
                    3,
                    null,
                    0,
                    0.0F,
                    130,
                    32,
                    0.50F
            ),
            // 18. Rubber Bumper Block (vulcanized rubber + elastic band)
            new RecipeSpec(
                    "polymer_extruder_rubber_bumper",
                    ID_VULCANIZED_RUBBER,
                    Set.of(ID_EXTRUDER_ELASTIC_BAND),
                    180,
                    ID_RUBBER_BUMPER,
                    3,
                    null,
                    0,
                    0.0F,
                    120,
                    28,
                    0.45F
            )
    );

    private PolymerExtruderLogic() {}

    public static List<RecipeSpec> getBuiltinRecipes() {
        return BUILTIN_RECIPES;
    }

    /**
     * Resolves the first matching built-in extrusion recipe by ingredients alone (so an
     * unpressurized extruder knows to spin up hydraulic pressure before advancing extrusion).
     */
    public static Optional<RecipeSpec> resolveBuiltinRecipeForPressurizing(
            String polymerItemId,
            String coreItemId
    ) {
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matchesIngredients(polymerItemId, coreItemId)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Resolves the first matching built-in extrusion recipe for the given polymer, core, and
     * current hydraulic pressure.
     */
    public static Optional<RecipeSpec> resolveBuiltinRecipe(
            String polymerItemId,
            String coreItemId,
            int currentPressure
    ) {
        int safePressure = clampPressure(currentPressure);
        for (RecipeSpec spec : BUILTIN_RECIPES) {
            if (spec.matches(polymerItemId, coreItemId, safePressure)) {
                return Optional.of(spec);
            }
        }
        return Optional.empty();
    }

    /**
     * Steps hydraulic cylinder pressure by one server tick.
     */
    public static int stepPressure(int currentPressure, boolean powered) {
        int p = clampPressure(currentPressure);
        if (powered) {
            return clampPressure(p + PRESSURE_BUILD_PER_TICK);
        }
        return clampPressure(p - PRESSURE_DECAY_PER_TICK);
    }

    /**
     * Computes extrusion progress step per tick (grants ~1.4x speed boost at overdrive pressure
     * {@code >= 800 bar}).
     */
    public static int computeProgressStep(int currentPressure, int currentProgress) {
        if (currentPressure >= OVERDRIVE_PRESSURE_THRESHOLD) {
            return (currentProgress % 5) < 2 ? 2 : 1;
        }
        return 1;
    }

    public static int clampPressure(int pressure) {
        return Math.max(MIN_PRESSURE, Math.min(pressure, MAX_PRESSURE));
    }

    public static int clampEnergy(int energyFe, int capacityFe) {
        int safeCap = Math.max(0, capacityFe);
        return Math.max(0, Math.min(energyFe, safeCap));
    }

    public static int clampExtrusionTime(int ticks) {
        if (ticks <= 0) {
            return DEFAULT_EXTRUSION_TIME;
        }
        return Math.min(ticks, MAX_SYNCED_SHORT);
    }

    public static int clampFePerTick(int fePerTick) {
        if (fePerTick < 0) {
            return DEFAULT_FE_PER_TICK;
        }
        return Math.min(fePerTick, ENERGY_MAX_RECEIVE_FE);
    }

    public static int clampProgress(int progress, int maxProgress) {
        return Math.max(0, Math.min(progress, clampExtrusionTime(maxProgress)));
    }

    public static int clampBurnTime(int burnTime) {
        return Math.max(0, Math.min(burnTime, MAX_SYNCED_SHORT));
    }

    public static int clampBurnDuration(int burnDuration, int burnTime) {
        int safeBurn = clampBurnTime(burnTime);
        return Math.max(Math.max(0, Math.min(burnDuration, MAX_SYNCED_SHORT)), safeBurn);
    }

    public static float clampChance(float chance) {
        if (!Float.isFinite(chance)) {
            return 0.0F;
        }
        return Math.max(0.0F, Math.min(1.0F, chance));
    }

    public static float sanitizeExperience(float xp) {
        return Float.isFinite(xp) ? Math.max(0.0F, xp) : 0.0F;
    }

    public static boolean shouldConsumeFe(int burnTimeRemaining, int storedFe, int fePerTick) {
        return burnTimeRemaining <= 0 && fePerTick > 0 && storedFe >= fePerTick;
    }

    public static boolean canAcceptOutput(
            String currentId,
            int currentCount,
            int maxStackSize,
            String resultId,
            int resultCount
    ) {
        if (resultId == null || resultId.isEmpty() || resultCount <= 0 || maxStackSize <= 0) {
            return false;
        }
        if (currentId == null || currentId.isEmpty() || currentCount <= 0) {
            return resultCount <= maxStackSize;
        }
        return currentId.equals(resultId) && (currentCount + resultCount) <= maxStackSize;
    }

    public static float computeProgressRatio(int value, int max) {
        if (max <= 0 || value <= 0) {
            return 0.0F;
        }
        return Math.min(1.0F, (float) value / (float) max);
    }

    public static int computeScaledPixels(int value, int max, int maxPixels) {
        if (value <= 0 || max <= 0 || maxPixels <= 0) {
            return 0;
        }
        if (value >= max) {
            return maxPixels;
        }
        return Math.max(1, (int) Math.ceil((double) value * maxPixels / (double) max));
    }

    public static boolean isPreferredPolymerInputId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        return ID_VULCANIZED_RUBBER.equals(itemId)
                || ID_LATEX_SHEET.equals(itemId)
                || ID_VULCANIZER_RUBBER_SHEET.equals(itemId)
                || ID_VULCANIZER_ELASTOMER_PLATE.equals(itemId)
                || ID_EXTRUDER_TUBING.equals(itemId)
                || ID_RUBBER_STEEL_GRATE.equals(itemId);
    }

    public static boolean isKnownCoreInputId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        return CONDUCTOR_CORES.contains(itemId)
                || STEEL_ALLOY_CORES.contains(itemId)
                || HEAVY_ALLOY_CORES.contains(itemId)
                || ID_STEEL_RING.equals(itemId)
                || ID_VULCANIZER_HARDENED_CORE.equals(itemId)
                || ID_EXTRUDER_ELASTIC_BAND.equals(itemId);
    }
}
