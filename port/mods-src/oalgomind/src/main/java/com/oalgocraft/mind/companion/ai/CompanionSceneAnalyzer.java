package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.Container;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Pure-Java + strictly server-safe semantic visual scene analyzer complementing Azy's POV JPEG
 * with structured, hallucination-proof Italian perception (ZERO {@code net.minecraft.client.*}
 * imports!).
 * <p>
 * Casts a structured {@code 7x5} perspective FOV fan ({@code 78°} horizontal x {@code 50°}
 * vertical) via exact 3D Amanatides-Woo voxel DDA from {@code companion.getEyePosition()} along
 * {@code (yaw, pitch)}, detecting:
 * <ul>
 *   <li>Indoor vs. outdoor environment and whether Azy is looking through a glass window at the
 *       outdoors (sky/trees/foliage beyond glass).</li>
 *   <li>Exact center crosshair target (entity, block with Italian color &amp; distance, or sky).</li>
 *   <li>Clustered visible tree, foliage, and flower colors using {@code state.getMapColor(level, pos).col}
 *       + {@link CompanionWorldQuery#describeBlockColorIt(String, int)}.</li>
 *   <li>Visible machines, workstations, chests, and digital storage terminals (Create, XenoFlux,
 *       AE2, RS2, Mekanism, Furnaces, Chests).</li>
 *   <li>Visible entities with {@code hasLineOfSight == true}, distance, and relative Italian
 *       direction ({@code davanti}, {@code a sinistra}, {@code a destra}).</li>
 * </ul>
 */
public final class CompanionSceneAnalyzer {
    public static final int GRID_COLS = 7;
    public static final int GRID_ROWS = 5;
    public static final float HORIZONTAL_FOV_DEG = 78.0F;
    public static final float VERTICAL_FOV_DEG = 50.0F;
    public static final int DEFAULT_RANGE = 80;
    public static final int MIN_RANGE = 8;
    public static final int MAX_RANGE = 112;

    private static final int MAX_TREE_CLUSTERS = 10;
    private static final int MAX_VISIBLE_MACHINES = 16;
    private static final int MAX_VISIBLE_STORAGE = 16;
    private static final int MAX_VISIBLE_ENTITIES = 16;
    private static final int MAX_GLASS_LAYERS_PER_RAY = 3;
    private static final int MAX_LEAF_DEPTH_PER_RAY = 2;
    private static final int ROOF_CHECK_HEIGHT = 16;
    private static final double ENTITY_RAY_INFLATE = 0.15;

    private static final double TAN_HALF_H_FOV = Math.tan(Math.toRadians(HORIZONTAL_FOV_DEG * 0.5));
    private static final double TAN_HALF_V_FOV = Math.tan(Math.toRadians(VERTICAL_FOV_DEG * 0.5));

    private CompanionSceneAnalyzer() {
    }

    // =========================================================================
    // Public Server-Safe Entry Point
    // =========================================================================

    /**
     * Analyzes Azy's first-person POV scene from {@code companion.getEyePosition()} along
     * {@code (yaw, pitch)} up to {@code range} (clamped {@code 8..48}, default {@code 40}).
     */
    public static JsonObject analyzePovScene(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int range,
            float yaw,
            float pitch
    ) {
        long startNs = System.nanoTime();
        if (level == null || companion == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and companion are required");
        }

        int clampedRange = clamp(range <= 0 ? DEFAULT_RANGE : range, MIN_RANGE, MAX_RANGE);
        float effectiveYaw = Float.isFinite(yaw) ? yaw : companion.getYHeadRot();
        float effectivePitch = clampFloat(Float.isFinite(pitch) ? pitch : companion.getXRot(), -89.5F, 89.5F);

        Vec3 eyePos = companion.getEyePosition();
        BlockPos eyeBlock = BlockPos.containing(eyePos);

        // 1. Environment metadata (biome, time of day, weather, indoor/outdoor overhead probe).
        String biome = level.getBiome(eyeBlock).unwrapKey()
                .map(k -> k.identifier().toString())
                .orElse("unknown");
        String dimension = level.dimension().identifier().toString();
        long dayTime = Math.floorMod(level.getOverworldClockTime(), 24_000L);
        String timeOfDay = classifyTimeOfDayIt(dayTime);
        String weather = classifyWeatherIt(level.isRaining(), level.isThundering());

        OverheadProbe overhead = probeOverhead(level, eyeBlock);

        // 2. Cast 7x5 perspective FOV ray fan via exact 3D Amanatides-Woo voxel DDA.
        Map<String, ColorCluster> colorClusters = new LinkedHashMap<>();
        Map<Long, VisibleBlockHit> visibleMachinesMap = new HashMap<>();
        Map<Long, VisibleBlockHit> visibleStorageMap = new HashMap<>();
        Set<Long> visitedFoliageVoxels = new HashSet<>(256);

        int glassRays = 0;
        int windowOutdoorRays = 0;
        boolean centerSawGlass = false;
        CenterRayResult centerResult = null;

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        int centerCol = GRID_COLS / 2;
        int centerRow = GRID_ROWS / 2;

        for (int row = 0; row < GRID_ROWS; row++) {
            // Top (+1) to bottom (-1)
            double v = (centerRow - row) / (double) centerRow;
            for (int col = 0; col < GRID_COLS; col++) {
                // Left (-1) to right (+1)
                double u = (col - centerCol) / (double) centerCol;
                boolean isCenter = (col == centerCol && row == centerRow);
                Vec3 rayDir = computeFovRayDirection(effectiveYaw, effectivePitch, u, v);

                RayTraceOutcome ray = traceSceneRay(
                        level, eyePos, rayDir, clampedRange, effectiveYaw, isCenter,
                        cursor, visitedFoliageVoxels, colorClusters, visibleMachinesMap, visibleStorageMap
                );

                if (ray.sawGlass) {
                    glassRays++;
                    if (isCenter) {
                        centerSawGlass = true;
                    }
                    if (ray.sawOutdoorBeyondGlass) {
                        windowOutdoorRays++;
                    }
                }
                if (isCenter) {
                    centerResult = ray.centerResult;
                }
            }
        }

        // 3. Determine indoor / outdoor / lookingThroughWindow semantics.
        boolean lookingThroughWindow = isLookingThroughWindow(glassRays, windowOutdoorRays, centerSawGlass);
        boolean indoor = classifyIndoorState(
                overhead.skyDirectlyAbove,
                overhead.overheadIsNaturalCanopy,
                overhead.nearbySkyColumns,
                overhead.totalNearbyColumns,
                lookingThroughWindow
        );

        // 4. Center crosshair target (check entity ray intersection first, then block/window/sky).
        Vec3 centerDir = computeFovRayDirection(effectiveYaw, effectivePitch, 0.0, 0.0);
        CrosshairEntityHit crosshairEntity = findCrosshairEntity(
                level, companion, eyePos, centerDir, clampedRange, centerResult
        );
        JsonObject crosshairJson = buildCrosshairJson(
                crosshairEntity, centerResult, clampedRange, timeOfDay, weather
        );

        // 5. Visible entities with line of sight in forward visual hemisphere.
        List<VisibleEntityHit> visibleEntities = collectVisibleEntities(
                level, companion, eyePos, effectiveYaw, clampedRange
        );

        // 6. Sort & serialize clustered tree colors, machines, storage, and entities.
        List<ColorCluster> sortedColors = new ArrayList<>(colorClusters.values());
        sortedColors.sort(Comparator.comparingInt((ColorCluster c) -> -c.count)
                .thenComparingDouble(c -> c.nearestDist));

        List<VisibleBlockHit> sortedMachines = new ArrayList<>(visibleMachinesMap.values());
        sortedMachines.sort(Comparator.comparingDouble(VisibleBlockHit::distance)
                .thenComparing(VisibleBlockHit::blockId));

        List<VisibleBlockHit> sortedStorage = new ArrayList<>(visibleStorageMap.values());
        sortedStorage.sort(Comparator.comparingDouble(VisibleBlockHit::distance)
                .thenComparing(VisibleBlockHit::blockId));

        JsonArray treeColorsArr = new JsonArray();
        for (int i = 0; i < Math.min(MAX_TREE_CLUSTERS, sortedColors.size()); i++) {
            treeColorsArr.add(sortedColors.get(i).toJson());
        }

        JsonArray machinesArr = new JsonArray();
        for (int i = 0; i < Math.min(MAX_VISIBLE_MACHINES, sortedMachines.size()); i++) {
            machinesArr.add(sortedMachines.get(i).toJson());
        }

        JsonArray storageArr = new JsonArray();
        for (int i = 0; i < Math.min(MAX_VISIBLE_STORAGE, sortedStorage.size()); i++) {
            storageArr.add(sortedStorage.get(i).toJson());
        }

        JsonArray entitiesArr = new JsonArray();
        for (int i = 0; i < Math.min(MAX_VISIBLE_ENTITIES, visibleEntities.size()); i++) {
            entitiesArr.add(visibleEntities.get(i).toJson());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("indoor", indoor);
        out.addProperty("outdoor", !indoor);
        out.addProperty("lookingThroughWindow", lookingThroughWindow);
        out.addProperty("biome", biome);
        out.addProperty("dimension", dimension);
        out.addProperty("timeOfDay", timeOfDay);
        out.addProperty("weather", weather);
        out.addProperty("yaw", round2(effectiveYaw));
        out.addProperty("pitch", round2(effectivePitch));
        out.addProperty("range", clampedRange);
        out.add("crosshair", crosshairJson);
        out.add("treeColors", treeColorsArr);
        out.add("visibleMachines", machinesArr);
        out.add("visibleStorage", storageArr);
        out.add("visibleEntities", entitiesArr);
        out.addProperty("summaryIt", summarizeSceneIt(out));
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);
        return out;
    }

    // =========================================================================
    // Pure-Java Public Unit-Testable Helpers
    // =========================================================================

    /**
     * Classifies a horizontal target offset {@code (dx, dz)} relative to an observer's Minecraft
     * yaw (degrees: {@code 0°=+Z South, 90°=-X West, 180°=-Z North, -90°=+X East}) into natural
     * Italian direction labels: {@code "davanti"}, {@code "a sinistra"}, {@code "a destra"}, or
     * {@code "dietro"}.
     */
    public static String classifyRelativeDirection(float observerYawDeg, double dx, double dz) {
        if ((dx * dx + dz * dz) < 1e-8) {
            return "davanti";
        }
        double targetYawDeg = Math.toDegrees(Math.atan2(-dx, dz));
        double delta = wrapDegrees(targetYawDeg - observerYawDeg);
        if (Math.abs(delta) <= 22.5) {
            return "davanti";
        }
        if (delta > 22.5 && delta <= 120.0) {
            return "a destra";
        }
        if (delta < -22.5 && delta >= -120.0) {
            return "a sinistra";
        }
        return "dietro";
    }

    /**
     * Computes a normalized 3D perspective ray direction for Minecraft camera angles
     * {@code (yawDeg, pitchDeg)} and normalized screen coordinates {@code u in [-1, 1]}
     * (left to right) and {@code v in [-1, 1]} (bottom to top) using the analyzer's
     * {@code 78° x 50°} FOV frustum.
     */
    public static Vec3 computeFovRayDirection(float yawDeg, float pitchDeg, double u, double v) {
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double cosPitch = Math.cos(pitchRad);

        // MC forward look vector
        double fx = -Math.sin(yawRad) * cosPitch;
        double fy = -Math.sin(pitchRad);
        double fz = Math.cos(yawRad) * cosPitch;
        Vec3 forward = new Vec3(fx, fy, fz);

        // Horizontal camera right vector (never singular at ±90° pitch)
        Vec3 right = new Vec3(-Math.cos(yawRad), 0.0, -Math.sin(yawRad));
        // Camera up vector = right x forward
        Vec3 up = right.cross(forward).normalize();

        double rx = forward.x + right.x * (u * TAN_HALF_H_FOV) + up.x * (v * TAN_HALF_V_FOV);
        double ry = forward.y + right.y * (u * TAN_HALF_H_FOV) + up.y * (v * TAN_HALF_V_FOV);
        double rz = forward.z + right.z * (u * TAN_HALF_H_FOV) + up.z * (v * TAN_HALF_V_FOV);
        double len = Math.sqrt(rx * rx + ry * ry + rz * rz);
        if (len < 1e-9) {
            return forward;
        }
        return new Vec3(rx / len, ry / len, rz / len);
    }

    /**
     * Returns {@code true} if {@code blockId} represents a transparent glass block, glass pane,
     * framed window, or modded structural/quartz glass that Azy can look through.
     */
    public static boolean isGlassBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        // Exclude non-window items/blocks that contain "glass"
        if (path.contains("spyglass") || path.contains("glass_bottle") || path.contains("hourglass")
                || path.contains("glass_cutter") || path.contains("glass_dust")
                || path.contains("fiberglass") || path.contains("looking_glass")
                || path.contains("sunglass") || path.contains("eyeglass")
                || path.contains("window_sill") || path.contains("shutter")) {
            return false;
        }

        if (path.equals("glass") || path.equals("glass_pane") || path.equals("tinted_glass")
                || path.equals("fused_quartz") || path.equals("bifrost_perm")) {
            return true;
        }
        return path.contains("_glass") || path.contains("glass_")
                || path.contains("stained_glass") || path.contains("clear_glass")
                || path.contains("quartz_glass") || path.contains("structural_glass")
                || path.contains("reactor_glass") || path.contains("mana_glass")
                || path.contains("elf_glass") || path.contains("framed_glass")
                || path.contains("tiled_glass") || path.contains("window_pane")
                || path.endsWith("_window");
    }

    /**
     * Returns {@code true} if {@code blockId} represents visible tree foliage, blossoms, petals,
     * or flowers whose color should be clustered in {@code treeColors}.
     */
    public static boolean isFoliageOrFlowerBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        if (path.contains("planks") || path.contains("stairs") || path.contains("slab")
                || path.contains("fence") || path.contains("door") || path.contains("trapdoor")
                || path.contains("button") || path.contains("pressure_plate") || path.contains("sign")
                || path.contains("boat") || path.contains("chest") || path.contains("glass")
                || path.contains("window") || path.contains("wood") || path.contains("log")) {
            return false;
        }
        return path.contains("leaves") || path.contains("foliage") || path.contains("blossom")
                || path.contains("flower") || path.contains("petals") || path.contains("azalea")
                || path.contains("sapling") || path.contains("rose") || path.contains("tulip")
                || path.contains("poppy") || path.contains("dandelion") || path.contains("orchid")
                || path.contains("allium") || path.contains("peony") || path.contains("lilac")
                || path.contains("lavender") || path.contains("wisteria") || path.contains("sunflower")
                || path.contains("cornflower") || path.contains("lily_of_the_valley")
                || path.contains("wither_rose") || path.contains("torchflower")
                || path.contains("pitcher_plant") || path.contains("cherry_blossom")
                || path.contains("sakura") || path.contains("jacaranda");
    }

    /**
     * Returns {@code true} if {@code blockId} represents a storage chest, barrel, shulker box,
     * drawer, vault, or digital storage terminal/grid/controller (AE2, RS2, SSN, Sophisticated
     * Storage, Functional Storage, Storage Drawers, Create Item Vault / Stock Ticker, Vanilla).
     */
    public static boolean isStorageBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        if (CompanionWorldQuery.isStorageTerminalBlockId(blockId)) {
            return true;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        // Avoid false positives like chestnut wood/leaves or armor items
        if (path.contains("chestnut") || path.contains("chestplate")) {
            return false;
        }
        if (path.equals("chest") || path.endsWith("_chest") || path.contains("shulker_box")
                || path.equals("barrel") || path.endsWith("_barrel")
                || path.contains("drawer") || path.equals("item_vault")
                || path.equals("crate") || path.endsWith("_crate")
                || path.equals("hopper") || path.equals("ender_chest")
                || path.equals("trapped_chest")) {
            return true;
        }
        if ("mekanism".equals(ns) && (path.endsWith("_bin") || path.endsWith("_fluid_tank"))) {
            return true;
        }
        return ("storagedrawers".equals(ns) || "functionalstorage".equals(ns))
                && !path.contains("trim") && !path.contains("upgrade");
    }

    /**
     * Returns {@code true} if {@code blockId} represents a visible machine, generator, reactor,
     * furnace, or processing workstation across Create, XenoFlux, AE2, RS2, Mekanism, Vanilla,
     * and common tech mods.
     */
    public static boolean isMachineBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        if (isGlassBlockId(blockId)) {
            return false;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        // Exclude structural/decorative building parts and natural blocks
        if (path.endsWith("_ore") || path.endsWith("_stairs") || path.endsWith("_slab")
                || path.endsWith("_wall") || path.endsWith("_fence") || path.endsWith("_planks")
                || path.endsWith("_bricks") || path.endsWith("_tiles") || path.endsWith("_leaves")
                || path.endsWith("_log") || path.endsWith("_ingot") || path.endsWith("_casing")
                || path.equals("cobblestone") || path.equals("stone") || path.equals("dirt")) {
            return false;
        }

        // Vanilla workstations & furnaces
        if (path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.equals("crafter")
                || path.equals("stonecutter") || path.equals("smithing_table")
                || path.equals("anvil") || path.equals("chipped_anvil") || path.equals("damaged_anvil")
                || path.equals("grindstone") || path.equals("brewing_stand")
                || path.equals("enchanting_table") || path.equals("loom")
                || path.equals("cartography_table") || path.equals("beacon")) {
            return true;
        }

        // Create machines & kinetic processors
        if ("create".equals(ns)) {
            return path.startsWith("mechanical_") || path.equals("crushing_wheel")
                    || path.equals("basin") || path.equals("millstone")
                    || path.equals("deployer") || path.equals("spout")
                    || path.equals("blaze_burner") || path.equals("steam_engine")
                    || path.equals("water_wheel") || path.equals("large_water_wheel")
                    || path.equals("windmill_bearing") || path.equals("encased_fan")
                    || path.equals("rotation_speed_controller") || path.equals("speedometer")
                    || path.equals("stressometer") || path.equals("flywheel")
                    || path.equals("item_drain") || path.equals("hose_pulley")
                    || path.equals("fluid_pump") || path.equals("depot")
                    || path.equals("weighted_ejector") || path.equals("gearbox")
                    || path.equals("belt");
        }

        // XenoFlux tech machines & reactors
        if ("xenoflux".equals(ns)) {
            return path.contains("machine") || path.contains("reactor") || path.contains("generator")
                    || path.contains("turbine") || path.contains("infuser") || path.contains("assembler")
                    || path.contains("fabricator") || path.contains("extractor") || path.contains("refinery")
                    || path.contains("converter") || path.contains("processor") || path.contains("crusher")
                    || path.contains("smelter") || path.contains("furnace") || path.contains("compressor")
                    || path.contains("centrifuge") || path.contains("capacitor") || path.contains("battery")
                    || path.contains("chamber") || path.contains("foundry") || path.contains("synthesizer")
                    || path.contains("stabilizer") || path.contains("harvester") || path.contains("miner")
                    || path.contains("quarry") || path.contains("charger") || path.contains("injector")
                    || path.contains("transformer") || path.contains("teleporter") || path.contains("laser")
                    || path.contains("core") || path.contains("console");
        }

        // AE2 processing & autocrafting blocks
        if ("ae2".equals(ns)) {
            return path.contains("inscriber") || path.contains("charger")
                    || path.contains("molecular_assembler") || path.contains("pattern_provider")
                    || path.contains("crafting_unit") || path.contains("crafting_storage")
                    || path.contains("crafting_accelerator") || path.contains("crafting_monitor")
                    || path.contains("energy_acceptor") || path.contains("energy_cell")
                    || path.contains("vibration_chamber") || path.contains("growth_accelerator")
                    || path.contains("condenser") || path.contains("io_port")
                    || path.contains("quantum_ring") || path.contains("quantum_link");
        }

        // Refined Storage 2 automation blocks
        if ("refinedstorage".equals(ns)) {
            return path.contains("autocrafter") || path.contains("importer") || path.contains("exporter")
                    || path.contains("constructor") || path.contains("destructor")
                    || path.contains("interface") || path.contains("wireless_transmitter")
                    || path.contains("network_transmitter") || path.contains("network_receiver");
        }

        // Mekanism & Mekanism Generators
        if ("mekanism".equals(ns) || "mekanismgenerators".equals(ns)) {
            return path.contains("infuser") || path.contains("chamber") || path.contains("crusher")
                    || path.contains("smelter") || path.contains("compressor") || path.contains("combiner")
                    || path.contains("separator") || path.contains("condensentrator")
                    || path.contains("centrifuge") || path.contains("activator") || path.contains("miner")
                    || path.contains("sawmill") || path.contains("factory") || path.contains("generator")
                    || path.contains("reactor") || path.contains("turbine") || path.contains("boiler")
                    || path.contains("energy_cube") || path.contains("induction") || path.contains("teleporter")
                    || path.contains("laser") || path.contains("pump") || path.contains("chargepad")
                    || path.contains("formulaic") || path.contains("oxidizer") || path.contains("crystallizer")
                    || path.contains("dissolution") || path.contains("washer") || path.contains("solar")
                    || path.contains("evaporation") || path.contains("nucleosynthesizer")
                    || path.contains("antiprotonic") || path.contains("sps_");
        }

        // Generic modded machines across Thermal / IE / EnderIO / Powah / Flux Networks / etc.
        return path.contains("alloy_foundry") || path.contains("alloy_smelter")
                || path.contains("electric_furnace") || path.contains("arc_furnace")
                || path.contains("coke_oven") || path.contains("pulverizer")
                || path.contains("macerator") || path.contains("metallurgic_infuser")
                || path.contains("enrichment_chamber") || path.contains("molecular_assembler")
                || path.contains("autocrafter") || path.contains("auto_crafter")
                || path.contains("digital_miner") || path.contains("quarry")
                || path.contains("generator") || path.contains("reactor")
                || path.contains("turbine") || path.contains("dynamo")
                || path.contains("centrifuge") || path.contains("refinery")
                || path.contains("distillery") || path.contains("fermenter")
                || path.contains("squeezer") || path.contains("capacitor_bank")
                || path.contains("energy_cube") || path.contains("solar_panel")
                || path.contains("flux_controller") || path.contains("flux_plug")
                || path.contains("flux_point") || path.contains("mechanical_press")
                || path.contains("mechanical_mixer") || path.contains("crushing_wheel")
                || path.contains("inscriber") || path.contains("smelter");
    }

    /**
     * Pure-Java indoor/outdoor classifier distinguishing enclosed rooms from standing outdoors
     * under a natural tree canopy.
     */
    public static boolean classifyIndoorState(
            boolean skyDirectlyAbove,
            boolean overheadIsNaturalCanopy,
            int nearbySkyColumns,
            int totalNearbyColumns,
            boolean lookingThroughWindow
    ) {
        if (skyDirectlyAbove) {
            return false;
        }
        if (lookingThroughWindow) {
            return true;
        }
        if (overheadIsNaturalCanopy && totalNearbyColumns > 0 && nearbySkyColumns > 0) {
            return false;
        }
        return true;
    }

    /**
     * Pure-Java window-gaze detector: returns {@code true} when FOV rays hit glass followed by
     * outdoor sky or outdoor foliage/blocks beyond the glass.
     */
    public static boolean isLookingThroughWindow(int glassRays, int windowOutdoorRays, boolean centerSawGlass) {
        if (windowOutdoorRays <= 0 || glassRays <= 0) {
            return false;
        }
        return windowOutdoorRays >= 2 || (centerSawGlass && windowOutdoorRays >= 1);
    }

    /**
     * Pure-Java Italian scene summarizer from the structured scene {@link JsonObject}.
     */
    public static String summarizeSceneIt(JsonObject scene) {
        if (scene == null) {
            return "Nessun dato visivo disponibile.";
        }
        boolean indoor = scene.has("indoor") && scene.get("indoor").getAsBoolean();
        boolean lookingThroughWindow = scene.has("lookingThroughWindow")
                && scene.get("lookingThroughWindow").getAsBoolean();
        String biome = JsonUtil.getString(scene, "biome", "unknown");
        String timeOfDay = JsonUtil.getString(scene, "timeOfDay", "");
        String weather = JsonUtil.getString(scene, "weather", "");

        String crosshairDesc = describeCrosshairIt(
                scene.has("crosshair") && scene.get("crosshair").isJsonObject()
                        ? scene.getAsJsonObject("crosshair")
                        : null
        );
        List<String> treeColorParts = extractTreeColorSummaries(scene.getAsJsonArray("treeColors"));
        List<String> machineParts = extractBlockListSummaries(scene.getAsJsonArray("visibleMachines"), 3);
        List<String> storageParts = extractBlockListSummaries(scene.getAsJsonArray("visibleStorage"), 3);
        List<String> entityParts = extractEntitySummaries(scene.getAsJsonArray("visibleEntities"), 4);

        return summarizeSceneIt(
                indoor, lookingThroughWindow, biome, timeOfDay, weather,
                crosshairDesc, treeColorParts, machineParts, storageParts, entityParts
        );
    }

    /**
     * Pure-Java typed Italian scene summarizer producing a concise, truthful visual description
     * for Azy's conversational perception.
     */
    public static String summarizeSceneIt(
            boolean indoor,
            boolean lookingThroughWindow,
            String biome,
            String timeOfDay,
            String weather,
            String crosshairSummaryIt,
            List<String> treeColorSummaries,
            List<String> machineSummaries,
            List<String> storageSummaries,
            List<String> entitySummaries
    ) {
        StringBuilder sb = new StringBuilder();
        if (lookingThroughWindow && indoor) {
            sb.append("Sono al chiuso e guardo fuori attraverso una finestra");
        } else if (lookingThroughWindow) {
            sb.append("Guardo attraverso un vetro verso l'esterno");
        } else if (indoor) {
            sb.append("Sono al chiuso");
        } else {
            sb.append("Sono all'aperto");
        }

        List<String> envBits = new ArrayList<>(3);
        if (biome != null && !biome.isBlank() && !"unknown".equalsIgnoreCase(biome)) {
            envBits.add("bioma " + shortBlockName(biome));
        }
        if (timeOfDay != null && !timeOfDay.isBlank()) {
            envBits.add(timeOfDay.trim());
        }
        if (weather != null && !weather.isBlank()) {
            envBits.add(weather.trim());
        }
        if (!envBits.isEmpty()) {
            sb.append(" (").append(String.join(", ", envBits)).append(')');
        }
        sb.append('.');

        if (crosshairSummaryIt != null && !crosshairSummaryIt.isBlank()) {
            sb.append(" Al centro dello sguardo: ").append(crosshairSummaryIt.trim()).append('.');
        }
        if (treeColorSummaries != null && !treeColorSummaries.isEmpty()) {
            sb.append(" Alberi/foglie visibili: ").append(joinUpTo(treeColorSummaries, 3)).append('.');
        }
        if (machineSummaries != null && !machineSummaries.isEmpty()) {
            sb.append(" Macchinari visibili: ").append(joinUpTo(machineSummaries, 3)).append('.');
        }
        if (storageSummaries != null && !storageSummaries.isEmpty()) {
            sb.append(" Depositi/terminali visibili: ").append(joinUpTo(storageSummaries, 3)).append('.');
        }
        if (entitySummaries != null && !entitySummaries.isEmpty()) {
            sb.append(" Entità visibili: ").append(joinUpTo(entitySummaries, 4)).append('.');
        }
        return sb.toString();
    }

    // =========================================================================
    // Internal Raycasting & Scene Extraction
    // =========================================================================

    private record OverheadProbe(
            boolean skyDirectlyAbove,
            boolean overheadIsNaturalCanopy,
            int nearbySkyColumns,
            int totalNearbyColumns
    ) {
    }

    private record CenterRayResult(
            String blockId,
            String colorIt,
            double distance,
            int x,
            int y,
            int z,
            boolean hitBlock,
            boolean throughGlass,
            String glassBlockId,
            double glassDistance
    ) {
    }

    private record RayTraceOutcome(
            boolean sawGlass,
            boolean sawOutdoorBeyondGlass,
            CenterRayResult centerResult
    ) {
    }

    private record CrosshairEntityHit(
            String name,
            String entityType,
            String uuid,
            double distance,
            boolean throughGlass
    ) {
    }

    private record VisibleBlockHit(
            String blockId,
            String category,
            int x,
            int y,
            int z,
            double distance,
            String direction,
            boolean throughGlass
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("blockId", blockId);
            o.addProperty("category", category);
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            o.addProperty("distance", round2(distance));
            o.addProperty("direction", direction);
            o.addProperty("throughGlass", throughGlass);
            return o;
        }
    }

    private record VisibleEntityHit(
            String uuid,
            String type,
            String name,
            String category,
            double distance,
            String direction,
            boolean hasLineOfSight,
            boolean hostile,
            boolean isPlayer
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("uuid", uuid);
            o.addProperty("type", type);
            o.addProperty("name", name);
            o.addProperty("category", category);
            o.addProperty("distance", round2(distance));
            o.addProperty("direction", direction);
            o.addProperty("hasLineOfSight", hasLineOfSight);
            o.addProperty("hostile", hostile);
            return o;
        }
    }

    private static final class ColorCluster {
        final String color;
        int count = 0;
        double nearestDist = Double.MAX_VALUE;
        String nearestDir = "davanti";
        boolean throughGlass = false;
        final Map<String, Integer> blockCounts = new LinkedHashMap<>();

        ColorCluster(String color) {
            this.color = color;
        }

        void record(String blockId, double dist, String dir, boolean viaGlass) {
            count++;
            blockCounts.merge(blockId, 1, Integer::sum);
            if (dist < nearestDist) {
                nearestDist = dist;
                nearestDir = dir;
            }
            if (viaGlass) {
                throughGlass = true;
            }
        }

        String primaryBlockId() {
            String best = "";
            int bestCount = -1;
            for (Map.Entry<String, Integer> e : blockCounts.entrySet()) {
                if (e.getValue() > bestCount) {
                    bestCount = e.getValue();
                    best = e.getKey();
                }
            }
            return best;
        }

        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("color", color);
            o.addProperty("blockId", primaryBlockId());
            o.addProperty("count", count);
            o.addProperty("distance", round2(nearestDist));
            o.addProperty("direction", nearestDir);
            o.addProperty("throughGlass", throughGlass);
            JsonArray blocks = new JsonArray();
            List<Map.Entry<String, Integer>> sorted = new ArrayList<>(blockCounts.entrySet());
            sorted.sort(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                    .thenComparing(Map.Entry::getKey));
            for (int i = 0; i < Math.min(3, sorted.size()); i++) {
                blocks.add(sorted.get(i).getKey());
            }
            o.add("blocks", blocks);
            return o;
        }
    }

    private static OverheadProbe probeOverhead(ServerLevel level, BlockPos eyeBlock) {
        BlockPos aboveEye = eyeBlock.above();
        boolean skyDirectlyAbove = level.isLoaded(aboveEye) && level.canSeeSky(aboveEye);
        boolean overheadIsNaturalCanopy = false;

        if (!skyDirectlyAbove) {
            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            int maxY = Math.min(level.getMaxY() - 1, eyeBlock.getY() + ROOF_CHECK_HEIGHT);
            for (int y = eyeBlock.getY() + 1; y <= maxY; y++) {
                cursor.set(eyeBlock.getX(), y, eyeBlock.getZ());
                if (!level.isLoaded(cursor)) {
                    break;
                }
                BlockState state = level.getBlockState(cursor);
                if (state.isAir()) {
                    continue;
                }
                String blockId = resolveBlockId(state);
                if (state.is(BlockTags.LEAVES) || state.is(BlockTags.LOGS)
                        || isFoliageOrFlowerBlockId(blockId)
                        || CompanionActionExecutor.isModdedLogId(blockId)) {
                    overheadIsNaturalCanopy = true;
                }
                break;
            }
        }

        // Probe 4 nearby columns (distance 2 in cardinal directions) to distinguish tree shade from a roof.
        int[][] offsets = {{2, 0}, {-2, 0}, {0, 2}, {0, -2}};
        int nearbySky = 0;
        int totalChecked = 0;
        BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();
        for (int[] off : offsets) {
            probe.set(eyeBlock.getX() + off[0], eyeBlock.getY() + 1, eyeBlock.getZ() + off[1]);
            if (level.isLoaded(probe)) {
                totalChecked++;
                if (level.canSeeSky(probe)) {
                    nearbySky++;
                }
            }
        }
        return new OverheadProbe(skyDirectlyAbove, overheadIsNaturalCanopy, nearbySky, totalChecked);
    }

    /**
     * Exact 3D Amanatides-Woo voxel DDA ray tracer for one POV ray.
     */
    private static RayTraceOutcome traceSceneRay(
            ServerLevel level,
            Vec3 origin,
            Vec3 dir,
            int maxRange,
            float observerYawDeg,
            boolean isCenter,
            BlockPos.MutableBlockPos cursor,
            Set<Long> visitedFoliageVoxels,
            Map<String, ColorCluster> colorClusters,
            Map<Long, VisibleBlockHit> visibleMachinesMap,
            Map<Long, VisibleBlockHit> visibleStorageMap
    ) {
        int ix = (int) Math.floor(origin.x);
        int iy = (int) Math.floor(origin.y);
        int iz = (int) Math.floor(origin.z);

        double dx = dir.x;
        double dy = dir.y;
        double dz = dir.z;

        int stepX = dx > 0 ? 1 : (dx < 0 ? -1 : 0);
        int stepY = dy > 0 ? 1 : (dy < 0 ? -1 : 0);
        int stepZ = dz > 0 ? 1 : (dz < 0 ? -1 : 0);

        double tDeltaX = stepX != 0 ? Math.abs(1.0 / dx) : Double.POSITIVE_INFINITY;
        double tDeltaY = stepY != 0 ? Math.abs(1.0 / dy) : Double.POSITIVE_INFINITY;
        double tDeltaZ = stepZ != 0 ? Math.abs(1.0 / dz) : Double.POSITIVE_INFINITY;

        double tMaxX = stepX > 0 ? ((ix + 1.0 - origin.x) * tDeltaX)
                : (stepX < 0 ? ((origin.x - ix) * tDeltaX) : Double.POSITIVE_INFINITY);
        double tMaxY = stepY > 0 ? ((iy + 1.0 - origin.y) * tDeltaY)
                : (stepY < 0 ? ((origin.y - iy) * tDeltaY) : Double.POSITIVE_INFINITY);
        double tMaxZ = stepZ > 0 ? ((iz + 1.0 - origin.z) * tDeltaZ)
                : (stepZ < 0 ? ((origin.z - iz) * tDeltaZ) : Double.POSITIVE_INFINITY);

        String relDir = classifyRelativeDirection(observerYawDeg, dx, dz);
        int minY = level.getMinY();
        int maxY = level.getMaxY();

        boolean sawGlass = false;
        boolean sawOutdoorBeyondGlass = false;
        int glassLayers = 0;
        int leafDepth = 0;
        String firstGlassId = null;
        double firstGlassDist = 0.0;
        int firstGlassX = ix;
        int firstGlassY = iy;
        int firstGlassZ = iz;
        CenterRayResult centerResult = null;

        double t = 0.0;
        int maxSteps = maxRange * 3 + 8;

        for (int step = 0; step < maxSteps && t <= maxRange; step++) {
            if (iy < minY || iy >= maxY) {
                break;
            }
            cursor.set(ix, iy, iz);
            if (!level.isLoaded(cursor)) {
                break;
            }

            BlockState state = level.getBlockState(cursor);
            if (!state.isAir()) {
                String blockId = resolveBlockId(state);
                boolean isGlass = isGlassBlockId(blockId);

                if (isGlass) {
                    if (!sawGlass) {
                        sawGlass = true;
                        firstGlassId = blockId;
                        firstGlassDist = Math.max(0.1, t);
                        firstGlassX = ix;
                        firstGlassY = iy;
                        firstGlassZ = iz;
                    }
                    glassLayers++;
                    // Continue tracing beyond glass (up to MAX_GLASS_LAYERS_PER_RAY) to inspect outdoors!
                    if (glassLayers > MAX_GLASS_LAYERS_PER_RAY) {
                        if (isCenter && centerResult == null) {
                            String color = describeColor(level, cursor, state, blockId);
                            centerResult = new CenterRayResult(
                                    blockId, color, Math.max(0.1, t), ix, iy, iz,
                                    true, false, firstGlassId, firstGlassDist
                            );
                        }
                        break;
                    }
                } else {
                    boolean isFoliage = isFoliageBlock(state, blockId);
                    boolean isLog = state.is(BlockTags.LOGS) || CompanionActionExecutor.isModdedLogId(blockId);
                    boolean isTerminal = CompanionWorldQuery.isStorageTerminalBlockId(blockId);
                    boolean isStorage = isTerminal || isStorageBlockId(blockId)
                            || isContainerBlockEntity(level, cursor, state);
                    boolean isMachine = isMachineBlockId(blockId);

                    if (sawGlass && !sawOutdoorBeyondGlass) {
                        if (isFoliage || isLog || canSeeSkyAbove(level, ix, iy, iz)) {
                            sawOutdoorBeyondGlass = true;
                        }
                    }

                    // Cluster visible foliage/tree/flower colors.
                    if (isFoliage) {
                        long packed = cursor.asLong();
                        if (visitedFoliageVoxels.add(packed)) {
                            String color = describeColor(level, cursor, state, blockId);
                            colorClusters.computeIfAbsent(color, ColorCluster::new)
                                    .record(blockId, Math.max(0.1, t), relDir, sawGlass);
                        }
                    }

                    // Record visible machines and storage/terminals.
                    if (isStorage) {
                        long packed = cursor.asLong();
                        String cat = isTerminal ? "terminal" : "storage";
                        double hitDist = Math.max(0.1, t);
                        VisibleBlockHit existing = visibleStorageMap.get(packed);
                        if (existing == null || hitDist < existing.distance()) {
                            visibleStorageMap.put(packed, new VisibleBlockHit(
                                    blockId, cat, ix, iy, iz, hitDist, relDir, sawGlass
                            ));
                        }
                    }
                    if (isMachine) {
                        long packed = cursor.asLong();
                        String cat = isFurnaceOrWorkstation(blockId) ? "workstation" : "machine";
                        double hitDist = Math.max(0.1, t);
                        VisibleBlockHit existing = visibleMachinesMap.get(packed);
                        if (existing == null || hitDist < existing.distance()) {
                            visibleMachinesMap.put(packed, new VisibleBlockHit(
                                    blockId, cat, ix, iy, iz, hitDist, relDir, sawGlass
                            ));
                        }
                    }

                    // Determine if this block stops the ray.
                    boolean passablePlant = state.getCollisionShape(level, cursor).isEmpty()
                            && state.getFluidState().isEmpty();
                    boolean stopRay;
                    if (isFoliage && state.is(BlockTags.LEAVES)) {
                        leafDepth++;
                        stopRay = leafDepth >= MAX_LEAF_DEPTH_PER_RAY;
                    } else if (passablePlant) {
                        stopRay = false;
                    } else {
                        // Avoid stopping on eye's own non-opaque voxel at t == 0
                        stopRay = t > 0.0 || state.isSolidRender();
                    }

                    if (isCenter && centerResult == null && (stopRay || isFoliage || isMachine || isStorage)) {
                        String color = describeColor(level, cursor, state, blockId);
                        centerResult = new CenterRayResult(
                                blockId, color, Math.max(0.1, t), ix, iy, iz,
                                true, sawGlass, firstGlassId, firstGlassDist
                        );
                    }

                    if (stopRay) {
                        return new RayTraceOutcome(sawGlass, sawOutdoorBeyondGlass, centerResult);
                    }
                }
            } else if (sawGlass && !sawOutdoorBeyondGlass && t >= firstGlassDist + 1.0) {
                // Air voxel beyond glass: check if it opens to outdoor sky!
                if (level.canSeeSky(cursor)) {
                    sawOutdoorBeyondGlass = true;
                }
            }

            // Advance 3D DDA to the next voxel boundary.
            if (tMaxX < tMaxY) {
                if (tMaxX < tMaxZ) {
                    ix += stepX;
                    t = tMaxX;
                    tMaxX += tDeltaX;
                } else {
                    iz += stepZ;
                    t = tMaxZ;
                    tMaxZ += tDeltaZ;
                }
            } else {
                if (tMaxY < tMaxZ) {
                    iy += stepY;
                    t = tMaxY;
                    tMaxY += tDeltaY;
                } else {
                    iz += stepZ;
                    t = tMaxZ;
                    tMaxZ += tDeltaZ;
                }
            }
        }

        // Ray reached maxRange into open sky/air.
        if (isCenter && centerResult == null && sawGlass && firstGlassId != null) {
            cursor.set(firstGlassX, firstGlassY, firstGlassZ);
            BlockState gs = level.isLoaded(cursor) ? level.getBlockState(cursor) : Blocks.GLASS.defaultBlockState();
            String color = describeColor(level, cursor, gs, firstGlassId);
            centerResult = new CenterRayResult(
                    firstGlassId, color, firstGlassDist, firstGlassX, firstGlassY, firstGlassZ,
                    false, true, firstGlassId, firstGlassDist
            );
        }
        return new RayTraceOutcome(sawGlass, sawOutdoorBeyondGlass, centerResult);
    }

    private static CrosshairEntityHit findCrosshairEntity(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 eyePos,
            Vec3 centerDir,
            int maxRange,
            CenterRayResult centerBlock
    ) {
        double maxDist = (centerBlock != null && centerBlock.hitBlock())
                ? Math.min(maxRange, centerBlock.distance())
                : maxRange;
        Vec3 endPos = eyePos.add(centerDir.scale(maxDist));
        AABB searchBox = new AABB(eyePos, endPos).inflate(1.0);

        List<Entity> candidates = level.getEntities(
                companion, searchBox,
                e -> e != null && e.isAlive() && !e.isRemoved() && e != companion
        );
        CrosshairEntityHit best = null;
        double bestDistSq = maxDist * maxDist;

        for (Entity e : candidates) {
            AABB bb = e.getBoundingBox().inflate(ENTITY_RAY_INFLATE);
            Optional<Vec3> hit = bb.clip(eyePos, endPos);
            if (hit.isEmpty()) {
                continue;
            }
            double dSq = eyePos.distanceToSqr(hit.get());
            if (dSq < bestDistSq) {
                bestDistSq = dSq;
                double dist = Math.sqrt(dSq);
                boolean viaGlass = centerBlock != null
                        && centerBlock.glassBlockId() != null
                        && dist > centerBlock.glassDistance();
                Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
                best = new CrosshairEntityHit(
                        e.getName().getString(),
                        ek != null ? ek.toString() : "unknown",
                        e.getStringUUID(),
                        dist,
                        viaGlass
                );
            }
        }
        return best;
    }

    private static JsonObject buildCrosshairJson(
            CrosshairEntityHit entityHit,
            CenterRayResult blockHit,
            int range,
            String timeOfDay,
            String weather
    ) {
        JsonObject o = new JsonObject();
        if (entityHit != null) {
            o.addProperty("type", "entity");
            o.addProperty("entity", entityHit.name());
            o.addProperty("entityType", entityHit.entityType());
            o.addProperty("entityUuid", entityHit.uuid());
            o.addProperty("distance", round2(entityHit.distance()));
            o.addProperty("throughGlass", entityHit.throughGlass());
            return o;
        }
        if (blockHit != null && blockHit.hitBlock()) {
            o.addProperty("type", "block");
            o.addProperty("blockId", blockHit.blockId());
            o.addProperty("colorIt", blockHit.colorIt());
            o.addProperty("distance", round2(blockHit.distance()));
            o.addProperty("x", blockHit.x());
            o.addProperty("y", blockHit.y());
            o.addProperty("z", blockHit.z());
            o.addProperty("throughGlass", blockHit.throughGlass());
            if (blockHit.glassBlockId() != null) {
                o.addProperty("windowBlockId", blockHit.glassBlockId());
                o.addProperty("windowDistance", round2(blockHit.glassDistance()));
            }
            return o;
        }
        if (blockHit != null && blockHit.throughGlass() && blockHit.glassBlockId() != null) {
            o.addProperty("type", "window_sky");
            o.addProperty("blockId", blockHit.glassBlockId());
            o.addProperty("colorIt", blockHit.colorIt());
            o.addProperty("distance", round2(blockHit.glassDistance()));
            o.addProperty("x", blockHit.x());
            o.addProperty("y", blockHit.y());
            o.addProperty("z", blockHit.z());
            o.addProperty("throughGlass", true);
            o.addProperty("skyColorIt", describeSkyColorIt(timeOfDay, weather));
            return o;
        }
        o.addProperty("type", "sky");
        o.addProperty("blockId", "minecraft:air");
        o.addProperty("colorIt", describeSkyColorIt(timeOfDay, weather));
        o.addProperty("distance", (double) range);
        o.addProperty("throughGlass", false);
        return o;
    }

    private static List<VisibleEntityHit> collectVisibleEntities(
            ServerLevel level,
            OalgoCompanionEntity companion,
            Vec3 eyePos,
            float observerYawDeg,
            int range
    ) {
        int entRange = Math.min(range, 36);
        BlockPos origin = BlockPos.containing(eyePos);
        AABB box = new AABB(
                origin.getX() - entRange, Math.max(level.getMinY(), origin.getY() - 16), origin.getZ() - entRange,
                origin.getX() + entRange + 1, Math.min(level.getMaxY() + 1, origin.getY() + 16), origin.getZ() + entRange + 1
        );
        List<Entity> nearby = level.getEntities(
                companion, box,
                e -> {
                    if (e == null || !e.isAlive() || e.isRemoved() || e == companion || e.isInvisible() || e.isSpectator()) {
                        return false;
                    }
                    Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
                    if (ek != null) {
                        String eid = ek.toString().toLowerCase(Locale.ROOT);
                        if (eid.contains("mts:builder_") || eid.endsWith(":marker") || eid.endsWith(":interaction")
                                || eid.endsWith("_display") || eid.endsWith(":area_effect_cloud")) {
                            return false;
                        }
                    }
                    return true;
                }
        );
        nearby.sort(Comparator.comparingDouble(e -> eyePos.distanceToSqr(e.getEyePosition())));

        List<VisibleEntityHit> visible = new ArrayList<>();
        for (Entity e : nearby) {
            if (!companion.hasLineOfSight(e)) {
                continue;
            }
            String relDir = classifyRelativeDirection(
                    observerYawDeg, e.getX() - eyePos.x, e.getZ() - eyePos.z
            );
            // Exclude entities behind Azy's POV so visibleEntities strictly reflects forward vision.
            if ("dietro".equals(relDir)) {
                continue;
            }
            double dist = Math.sqrt(eyePos.distanceToSqr(e.getEyePosition()));
            if (dist > range) {
                continue;
            }
            Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            boolean isPlayer = e instanceof Player;
            boolean hostile = e instanceof Enemy;
            String cat = isPlayer ? "player"
                    : (hostile ? "hostile" : e.getType().getCategory().getName());
            visible.add(new VisibleEntityHit(
                    e.getStringUUID(),
                    ek != null ? ek.toString() : "unknown",
                    e.getName().getString(),
                    cat,
                    dist,
                    relDir,
                    true,
                    hostile,
                    isPlayer
            ));
            if (visible.size() >= MAX_VISIBLE_ENTITIES) {
                break;
            }
        }
        return visible;
    }

    // =========================================================================
    // Low-Level Utility Helpers
    // =========================================================================

    private static String resolveBlockId(BlockState state) {
        Block block = state.getBlock();
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        return key != null ? key.toString() : "unknown";
    }

    private static String describeColor(ServerLevel level, BlockPos pos, BlockState state, String blockId) {
        int rgbHex = 0;
        try {
            rgbHex = state.getMapColor(level, pos).col;
        } catch (Throwable ignored) {
        }
        return CompanionWorldQuery.describeBlockColorIt(blockId, rgbHex);
    }

    private static boolean isFoliageBlock(BlockState state, String blockId) {
        return state.is(BlockTags.LEAVES)
                || state.is(BlockTags.FLOWERS)
                || state.is(BlockTags.SAPLINGS)
                || isFoliageOrFlowerBlockId(blockId);
    }

    private static boolean isContainerBlockEntity(ServerLevel level, BlockPos pos, BlockState state) {
        if (!state.hasBlockEntity()) {
            return false;
        }
        try {
            BlockEntity be = level.getBlockEntity(pos);
            return be instanceof Container && !isFurnaceOrWorkstation(resolveBlockId(state));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isFurnaceOrWorkstation(String blockId) {
        String path = shortBlockName(blockId).toLowerCase(Locale.ROOT);
        return path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.equals("crafting_table") || path.endsWith("_crafting_table")
                || path.equals("crafting_station") || path.equals("stonecutter")
                || path.equals("smithing_table") || path.equals("anvil")
                || path.equals("grindstone") || path.equals("brewing_stand")
                || path.equals("enchanting_table") || path.equals("loom")
                || path.equals("cartography_table");
    }

    private static boolean canSeeSkyAbove(ServerLevel level, int x, int y, int z) {
        BlockPos above = new BlockPos(x, Math.min(level.getMaxY() - 1, y + 1), z);
        return level.isLoaded(above) && level.canSeeSky(above);
    }

    static String classifyTimeOfDayIt(long dayTimeMod24000) {
        long t = Math.floorMod(dayTimeMod24000, 24_000L);
        if (t < 1000L) {
            return "alba";
        }
        if (t < 12_000L) {
            return "giorno";
        }
        if (t < 13_500L) {
            return "tramonto";
        }
        return "notte";
    }

    static String classifyWeatherIt(boolean raining, boolean thundering) {
        if (thundering) {
            return "temporale";
        }
        if (raining) {
            return "pioggia";
        }
        return "sereno";
    }

    private static String describeSkyColorIt(String timeOfDay, String weather) {
        if ("notte".equals(timeOfDay)) {
            return "blu scuro/notte";
        }
        if ("temporale".equals(weather) || "pioggia".equals(weather)) {
            return "grigio/nuvoloso";
        }
        if ("alba".equals(timeOfDay) || "tramonto".equals(timeOfDay)) {
            return "arancione/tramonto";
        }
        return "blu/azzurro";
    }

    private static String describeCrosshairIt(JsonObject crosshair) {
        if (crosshair == null) {
            return "";
        }
        String type = JsonUtil.getString(crosshair, "type", "");
        boolean viaGlass = crosshair.has("throughGlass") && crosshair.get("throughGlass").getAsBoolean();
        double dist = crosshair.has("distance") ? crosshair.get("distance").getAsDouble() : 0.0;
        String distStr = dist > 0.0 ? String.format(Locale.ROOT, "%.1fm", dist) : "";

        if ("entity".equals(type)) {
            String ent = JsonUtil.getString(crosshair, "entity", "entità");
            return ent + " (" + distStr + (viaGlass ? ", oltre il vetro)" : ")");
        }
        if ("window_sky".equals(type)) {
            return "cielo attraverso la finestra (" + shortBlockName(JsonUtil.getString(crosshair, "blockId", "glass"))
                    + ", " + distStr + ")";
        }
        if ("sky".equals(type)) {
            return "cielo (" + JsonUtil.getString(crosshair, "colorIt", "blu/azzurro") + ")";
        }
        String blockId = JsonUtil.getString(crosshair, "blockId", "");
        if (blockId.isEmpty()) {
            return "";
        }
        String color = JsonUtil.getString(crosshair, "colorIt", "");
        StringBuilder sb = new StringBuilder(shortBlockName(blockId));
        sb.append(" (");
        if (!color.isEmpty()) {
            sb.append(color).append(", ");
        }
        sb.append(distStr);
        if (viaGlass) {
            sb.append(", oltre la finestra");
        }
        sb.append(')');
        return sb.toString();
    }

    private static List<String> extractTreeColorSummaries(JsonArray arr) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String color = JsonUtil.getString(o, "color", "");
            if (color.isEmpty()) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            boolean viaGlass = o.has("throughGlass") && o.get("throughGlass").getAsBoolean();
            StringBuilder sb = new StringBuilder(color).append(" (").append(dir);
            if (dist > 0.0) {
                sb.append(", ").append((int) Math.round(dist)).append('m');
            }
            if (viaGlass) {
                sb.append(", fuori dalla finestra");
            }
            sb.append(')');
            out.add(sb.toString());
        }
        return out;
    }

    private static List<String> extractBlockListSummaries(JsonArray arr, int cap) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        Set<String> seenIds = new LinkedHashSet<>();
        for (JsonElement el : arr) {
            if (out.size() >= cap) {
                break;
            }
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String blockId = JsonUtil.getString(o, "blockId", "");
            if (blockId.isEmpty() || !seenIds.add(blockId)) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            out.add(shortBlockName(blockId) + " (" + dir + ", " + (int) Math.round(dist) + "m)");
        }
        return out;
    }

    private static List<String> extractEntitySummaries(JsonArray arr, int cap) {
        if (arr == null || arr.isEmpty()) {
            return List.of();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement el : arr) {
            if (out.size() >= cap) {
                break;
            }
            if (!el.isJsonObject()) {
                continue;
            }
            JsonObject o = el.getAsJsonObject();
            String name = JsonUtil.getString(o, "name", "");
            if (name.isEmpty()) {
                continue;
            }
            String dir = JsonUtil.getString(o, "direction", "davanti");
            double dist = o.has("distance") ? o.get("distance").getAsDouble() : 0.0;
            out.add(name + " (" + dir + ", " + String.format(Locale.ROOT, "%.1fm", dist) + ")");
        }
        return out;
    }

    private static String shortBlockName(String id) {
        if (id == null) {
            return "";
        }
        int colon = id.indexOf(':');
        return colon >= 0 && colon + 1 < id.length() ? id.substring(colon + 1) : id;
    }

    private static String joinUpTo(List<String> items, int cap) {
        StringBuilder sb = new StringBuilder();
        int limit = Math.min(cap, items.size());
        for (int i = 0; i < limit; i++) {
            if (i > 0) {
                sb.append(", ");
            }
            sb.append(items.get(i));
        }
        return sb.toString();
    }

    private static double wrapDegrees(double deg) {
        double d = deg % 360.0;
        if (d >= 180.0) {
            d -= 360.0;
        }
        if (d < -180.0) {
            d += 360.0;
        }
        return d;
    }

    private static int clamp(int val, int min, int max) {
        return Math.max(min, Math.min(max, val));
    }

    private static float clampFloat(float val, float min, float max) {
        return Math.max(min, Math.min(max, val));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
