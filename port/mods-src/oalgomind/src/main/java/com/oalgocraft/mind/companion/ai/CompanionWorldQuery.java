package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collection;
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
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.context.ContextMap;
import net.minecraft.world.Container;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemStackTemplate;
import net.minecraft.world.item.crafting.AbstractCookingRecipe;
import net.minecraft.world.item.crafting.Ingredient;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.ShapedRecipe;
import net.minecraft.world.item.crafting.ShapelessRecipe;
import net.minecraft.world.item.crafting.SingleItemRecipe;
import net.minecraft.world.item.crafting.display.FurnaceRecipeDisplay;
import net.minecraft.world.item.crafting.display.RecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapedCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.ShapelessCraftingRecipeDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplay;
import net.minecraft.world.item.crafting.display.SlotDisplayContext;
import net.minecraft.world.item.crafting.display.SmithingRecipeDisplay;
import net.minecraft.world.item.crafting.display.StonecutterRecipeDisplay;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Fast, strictly server-safe spatial area scanner ({@code companion.scan_area}) and live server
 * recipe lookup engine ({@code companion.lookup_recipe}) for MC 26.4 / NeoForge 26.4.
 * <p>
 * Zero client-side imports (no {@code net.minecraft.client.*}). Core analytical algorithms
 * ({@link #findFlatBuildPads}, {@link #categorizeBlockId}, {@link #groupIngredients},
 * {@link #matchesRecipeQuery}) are pure Java and unit-testable without booting Minecraft.
 */
public final class CompanionWorldQuery {
    public static final int DEFAULT_SCAN_RADIUS = 8;
    public static final int MIN_SCAN_RADIUS = 2;
    public static final int MAX_SCAN_RADIUS = 12;
    public static final int DEFAULT_Y_RANGE = 4;
    public static final int MIN_Y_RANGE = 2;
    public static final int MAX_Y_RANGE = 6;
    public static final int DEFAULT_MAX_PER_CATEGORY = 8;
    public static final int DEFAULT_RECIPE_LIMIT = 10;
    public static final int MAX_RECIPE_LIMIT = 30;
    private static final int MAX_BLOCKS_SUMMARY = 20;
    private static final int MAX_INGREDIENT_ITEMS_PREVIEW = 16;
    private static final int MAX_DISPLAY_RECURSION = 6;

    private static final String[] OUTPUT_METHOD_CANDIDATES = {
            "result", "getResult", "getOutput", "getResults", "getOutputs", "getResultItem",
            "getRollableResults", "getProcessingOutput"
    };
    private static final String[] INPUT_METHOD_CANDIDATES = {
            "getIngredients", "ingredients", "input", "getInput"
    };
    private static final MethodHandle[] EMPTY_HANDLES = new MethodHandle[0];
    private static final Map<Class<?>, MethodHandle[]> OUTPUT_HANDLE_CACHE = new ConcurrentHashMap<>();
    private static final Map<Class<?>, MethodHandle[]> INPUT_HANDLE_CACHE = new ConcurrentHashMap<>();

    public enum BlockCategory {
        TREE,
        ORE,
        CHEST,
        CRAFTING_TABLE,
        WORKSTATION,
        NONE
    }

    /**
     * Pure-Java build pad recommendation record.
     */
    public record BuildPad(
            int size,
            int originX,
            int originY,
            int originZ,
            int centerX,
            int centerY,
            int centerZ,
            double distance,
            double flatnessScore,
            int foliageToClear,
            boolean dry
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("size", size);
            o.addProperty("originX", originX);
            o.addProperty("originY", originY);
            o.addProperty("groundY", originY - 1);
            o.addProperty("originZ", originZ);
            o.addProperty("centerX", centerX);
            o.addProperty("centerY", centerY);
            o.addProperty("centerZ", centerZ);
            o.addProperty("distance", round2(distance));
            o.addProperty("flatnessScore", round3(flatnessScore));
            o.addProperty("foliageToClear", foliageToClear);
            o.addProperty("dry", dry);
            return o;
        }
    }

    /**
     * Pure-Java recipe output entry.
     */
    public record OutputItem(String item, int count) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("item", item);
            o.addProperty("count", Math.max(1, count));
            return o;
        }
    }

    /**
     * Pure-Java single-slot ingredient before grouping.
     */
    public record IngredientSlot(String tag, List<String> items) {
    }

    /**
     * Pure-Java grouped ingredient entry (e.g. {@code 8x #minecraft:planks}).
     */
    public record GroupedIngredient(String key, int count, String tag, List<String> items) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("key", key);
            o.addProperty("count", count);
            o.addProperty("tag", tag == null ? "" : tag);
            JsonArray arr = new JsonArray();
            if (items != null) {
                int cap = Math.min(items.size(), MAX_INGREDIENT_ITEMS_PREVIEW);
                for (int i = 0; i < cap; i++) {
                    arr.add(items.get(i));
                }
            }
            o.add("items", arr);
            return o;
        }
    }

    private record LocatedBlock(int x, int y, int z, String blockId, double distance, int extra) {
    }

    private record HazardSpot(String type, String blockId, int x, int y, int z, double distance) {
    }

    private CompanionWorldQuery() {
    }

    // =========================================================================
    // 1. companion.scan_area (fast single-pass <10ms 3D scan)
    // =========================================================================

    public static JsonObject scanArea(
            OalgoCompanionEntity companion,
            int rawRadius,
            int rawYRange,
            List<Integer> rawPadSizes,
            int rawMaxPerCategory
    ) {
        long startNs = System.nanoTime();
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return JsonUtil.err("NO_LEVEL", "Missing companion or server level");
        }
        int radius = clamp(rawRadius <= 0 ? DEFAULT_SCAN_RADIUS : rawRadius, MIN_SCAN_RADIUS, MAX_SCAN_RADIUS);
        int yRange = clamp(rawYRange <= 0 ? DEFAULT_Y_RANGE : rawYRange, MIN_Y_RANGE, MAX_Y_RANGE);
        int maxCat = clamp(rawMaxPerCategory <= 0 ? DEFAULT_MAX_PER_CATEGORY : rawMaxPerCategory, 1, 20);
        List<Integer> padSizes = normalizePadSizes(rawPadSizes);

        BlockPos center = companion.blockPosition();
        int cx = center.getX();
        int cy = center.getY();
        int cz = center.getZ();
        int minY = Math.max(level.getMinY(), cy - yRange);
        int maxY = Math.min(level.getMaxY() - 1, cy + yRange + 2);
        int gridSize = radius * 2 + 1;

        int[][] groundY = new int[gridSize][gridSize];
        boolean[][] drySolid = new boolean[gridSize][gridSize];
        int[][] foliageCount = new int[gridSize][gridSize];
        boolean[][] headroomClear = new boolean[gridSize][gridSize];

        Map<String, Integer> blockCounts = new HashMap<>(64);
        Map<Long, int[]> treeTrunksByXZ = new HashMap<>();
        Map<Long, String> treeBlockByXZ = new HashMap<>();
        List<LocatedBlock> ores = new ArrayList<>();
        List<LocatedBlock> chests = new ArrayList<>();
        List<LocatedBlock> terminals = new ArrayList<>();
        List<LocatedBlock> craftingTables = new ArrayList<>();
        List<LocatedBlock> workstations = new ArrayList<>();
        List<HazardSpot> hazardSpots = new ArrayList<>();

        int lavaCount = 0;
        int waterCount = 0;
        int moddedFluidCount = 0;
        int fireCount = 0;
        int magmaCount = 0;

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dx = -radius; dx <= radius; dx++) {
            int gx = dx + radius;
            int wx = cx + dx;
            for (int dz = -radius; dz <= radius; dz++) {
                int gz = dz + radius;
                int wz = cz + dz;
                groundY[gx][gz] = Integer.MIN_VALUE;
                if (!level.isLoaded(cursor.set(wx, cy, wz))) {
                    continue;
                }

                // Scan vertical column once for blocks, categories, hazards, and dry flat surface.
                int bestSurfaceY = Integer.MIN_VALUE;
                boolean columnHasSurfaceHazard = false;

                for (int y = minY; y <= maxY; y++) {
                    cursor.set(wx, y, wz);
                    BlockState state = level.getBlockState(cursor);
                    if (state.isAir()) {
                        continue;
                    }
                    Block block = state.getBlock();
                    Identifier key = BuiltInRegistries.BLOCK.getKey(block);
                    String blockId = key != null ? key.toString() : "unknown";
                    blockCounts.merge(blockId, 1, Integer::sum);

                    // Fluid / hazard detection
                    FluidState fs = state.getFluidState();
                    if (!fs.isEmpty()) {
                        double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
                        if (isLavaFluid(fs)) {
                            lavaCount++;
                            if (hazardSpots.size() < 48) {
                                hazardSpots.add(new HazardSpot("lava", blockId, wx, y, wz, dist));
                            }
                            columnHasSurfaceHazard = true;
                        } else if (fs.is(FluidTags.WATER) || fs.getType() == Fluids.WATER) {
                            waterCount++;
                            if (hazardSpots.size() < 48) {
                                hazardSpots.add(new HazardSpot("water", blockId, wx, y, wz, dist));
                            }
                            columnHasSurfaceHazard = true;
                        } else {
                            moddedFluidCount++;
                            if (hazardSpots.size() < 48) {
                                hazardSpots.add(new HazardSpot("fluid", blockId, wx, y, wz, dist));
                            }
                            columnHasSurfaceHazard = true;
                        }
                        continue;
                    }
                    if (state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)) {
                        fireCount++;
                        double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
                        if (hazardSpots.size() < 48) {
                            hazardSpots.add(new HazardSpot("fire", blockId, wx, y, wz, dist));
                        }
                        columnHasSurfaceHazard = true;
                        continue;
                    }
                    if (state.is(Blocks.MAGMA_BLOCK)) {
                        magmaCount++;
                        double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
                        if (hazardSpots.size() < 48) {
                            hazardSpots.add(new HazardSpot("magma", blockId, wx, y, wz, dist));
                        }
                        columnHasSurfaceHazard = true;
                    }

                    // Track candidate surface ground (topmost solid non-log non-leaf non-hazard block).
                    boolean solidFloor = !state.getCollisionShape(level, cursor).isEmpty()
                            && !state.is(BlockTags.LEAVES)
                            && !state.is(BlockTags.LOGS)
                            && !CompanionActionExecutor.isModdedLogId(blockId)
                            && !state.is(Blocks.MAGMA_BLOCK)
                            && !state.is(Blocks.CACTUS);
                    if (solidFloor) {
                        // Candidate floor is valid if block directly above is open or replaceable foliage.
                        BlockState above1 = level.getBlockState(cursor.set(wx, y + 1, wz));
                        if (isWalkableOrFoliage(level, cursor, above1)) {
                            if (bestSurfaceY == Integer.MIN_VALUE
                                    || Math.abs((y + 1) - cy) < Math.abs(bestSurfaceY - cy)) {
                                bestSurfaceY = y + 1;
                            }
                        }
                        cursor.set(wx, y, wz);
                    }

                    // Categorize point-of-interest blocks.
                    BlockCategory cat = categorizeBlock(level, cursor, state, blockId);
                    double poiDist = -1.0;
                    if (isStorageTerminalBlockId(blockId)) {
                        poiDist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
                        terminals.add(new LocatedBlock(wx, y, wz, blockId, poiDist, 0));
                    }
                    if (cat != BlockCategory.NONE) {
                        double dist = poiDist >= 0.0
                                ? poiDist
                                : Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
                        switch (cat) {
                            case TREE -> {
                                long xzKey = (((long) wx) << 32) ^ (wz & 0xFFFFFFFFL);
                                int[] span = treeTrunksByXZ.get(xzKey);
                                if (span == null) {
                                    treeTrunksByXZ.put(xzKey, new int[]{wx, y, wz, y, 1});
                                    treeBlockByXZ.put(xzKey, blockId);
                                } else {
                                    span[1] = Math.min(span[1], y);
                                    span[3] = Math.max(span[3], y);
                                    span[4]++;
                                }
                            }
                            case ORE -> ores.add(new LocatedBlock(wx, y, wz, blockId, dist, 0));
                            case CHEST -> chests.add(new LocatedBlock(wx, y, wz, blockId, dist, 0));
                            case CRAFTING_TABLE -> craftingTables.add(new LocatedBlock(wx, y, wz, blockId, dist, 0));
                            case WORKSTATION -> workstations.add(new LocatedBlock(wx, y, wz, blockId, dist, 0));
                            default -> {
                            }
                        }
                    }
                }

                // Evaluate pad column suitability (solid dry ground at bestSurfaceY-1, 4 blocks headroom).
                if (bestSurfaceY != Integer.MIN_VALUE && !columnHasSurfaceHazard) {
                    groundY[gx][gz] = bestSurfaceY;
                    drySolid[gx][gz] = true;
                    boolean clearHead = true;
                    int foliage = 0;
                    for (int h = 0; h < 4; h++) {
                        cursor.set(wx, bestSurfaceY + h, wz);
                        BlockState hs = level.getBlockState(cursor);
                        if (!hs.getFluidState().isEmpty() || hs.is(Blocks.FIRE) || hs.is(Blocks.SOUL_FIRE)) {
                            drySolid[gx][gz] = false;
                            clearHead = false;
                            break;
                        }
                        if (!hs.isAir()) {
                            if (isWalkableOrFoliage(level, cursor, hs)) {
                                foliage++;
                            } else {
                                clearHead = false;
                                break;
                            }
                        }
                    }
                    foliageCount[gx][gz] = foliage;
                    headroomClear[gx][gz] = clearHead;
                }
            }
        }

        // Assemble grouped trees (sorted nearest first).
        List<LocatedBlock> trees = new ArrayList<>(treeTrunksByXZ.size());
        for (Map.Entry<Long, int[]> e : treeTrunksByXZ.entrySet()) {
            int[] s = e.getValue();
            double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, s[0], s[1], s[2]));
            int trunkHeight = Math.max(s[4], s[3] - s[1] + 1);
            trees.add(new LocatedBlock(s[0], s[1], s[2], treeBlockByXZ.get(e.getKey()), dist, trunkHeight));
        }
        Comparator<LocatedBlock> byDist = Comparator.comparingDouble(LocatedBlock::distance);
        trees.sort(byDist);
        ores.sort(byDist);
        chests.sort(byDist);
        terminals.sort(byDist);
        craftingTables.sort(byDist);
        workstations.sort(byDist);
        hazardSpots.sort(Comparator.comparingDouble(HazardSpot::distance));

        // Find nearest dry flat build pads for each requested size (default 5x5 & 7x7).
        List<BuildPad> buildPads = findFlatBuildPads(
                groundY, drySolid, foliageCount, headroomClear,
                cx - radius, cz - radius, cx, cy, cz, padSizes, 2);

        // Scan nearby entities & players in the same box.
        AABB entBox = new AABB(
                cx - radius, Math.max(level.getMinY(), cy - yRange - 1), cz - radius,
                cx + radius + 1, Math.min(level.getMaxY() + 1, cy + yRange + 3), cz + radius + 1);
        JsonArray entitiesArr = new JsonArray();
        JsonArray playersArr = new JsonArray();
        List<Entity> nearby = level.getEntities(companion, entBox, e -> {
            if (e == null || !e.isAlive() || e.isRemoved() || e.isInvisible() || e.isSpectator()) {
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
        });
        nearby.sort(Comparator.comparingDouble(companion::distanceToSqr));
        for (Entity e : nearby) {
            double dist = Math.sqrt(companion.distanceToSqr(e));
            if (e instanceof Player pl) {
                JsonObject po = new JsonObject();
                po.addProperty("uuid", pl.getStringUUID());
                po.addProperty("name", pl.getName().getString());
                po.addProperty("x", round2(pl.getX()));
                po.addProperty("y", round2(pl.getY()));
                po.addProperty("z", round2(pl.getZ()));
                po.addProperty("distance", round2(dist));
                po.addProperty("hp", round2(pl.getHealth()));
                playersArr.add(po);
            } else if (entitiesArr.size() < 24) {
                Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
                JsonObject eo = new JsonObject();
                eo.addProperty("uuid", e.getStringUUID());
                eo.addProperty("type", ek != null ? ek.toString() : "unknown");
                eo.addProperty("name", e.getName().getString());
                boolean hostile = e instanceof Enemy;
                eo.addProperty("category", hostile ? "hostile" : e.getType().getCategory().getName());
                eo.addProperty("x", round2(e.getX()));
                eo.addProperty("y", round2(e.getY()));
                eo.addProperty("z", round2(e.getZ()));
                eo.addProperty("distance", round2(dist));
                eo.addProperty("hp", e instanceof LivingEntity le ? round2(le.getHealth()) : 0.0);
                eo.addProperty("hostile", hostile);
                eo.addProperty("hasLineOfSight", companion.hasLineOfSight(e));
                eo.addProperty("sameFloor", Math.abs(e.getY() - companion.getY()) <= 3.5);
                entitiesArr.add(eo);
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("uuid", companion.getStringUUID());
        out.addProperty("name", companion.getCompanionName());
        out.addProperty("dimension", level.dimension().identifier().toString());
        JsonObject centerObj = new JsonObject();
        centerObj.addProperty("x", cx);
        centerObj.addProperty("y", cy);
        centerObj.addProperty("z", cz);
        out.add("center", centerObj);
        out.addProperty("radius", radius);
        out.addProperty("yRange", yRange);
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);

        out.add("blocksSummary", buildBlocksSummary(blockCounts, MAX_BLOCKS_SUMMARY));
        out.add("trees", buildTreeArray(trees, maxCat));
        out.add("ores", buildLocatedArray(ores, maxCat));
        out.add("chests", buildLocatedArray(chests, maxCat));
        out.add("terminals", buildLocatedArray(terminals, maxCat));
        out.add("craftingTables", buildLocatedArray(craftingTables, maxCat));
        out.add("workstations", buildLocatedArray(workstations, maxCat));

        JsonObject hazardsObj = new JsonObject();
        hazardsObj.addProperty("lavaCount", lavaCount);
        hazardsObj.addProperty("waterCount", waterCount);
        hazardsObj.addProperty("moddedFluidCount", moddedFluidCount);
        hazardsObj.addProperty("fireCount", fireCount);
        hazardsObj.addProperty("magmaCount", magmaCount);
        JsonArray nearestHaz = new JsonArray();
        for (int i = 0; i < Math.min(maxCat, hazardSpots.size()); i++) {
            HazardSpot h = hazardSpots.get(i);
            JsonObject ho = new JsonObject();
            ho.addProperty("type", h.type());
            ho.addProperty("blockId", h.blockId());
            ho.addProperty("x", h.x());
            ho.addProperty("y", h.y());
            ho.addProperty("z", h.z());
            ho.addProperty("distance", round2(h.distance()));
            nearestHaz.add(ho);
        }
        hazardsObj.add("nearest", nearestHaz);
        out.add("hazards", hazardsObj);

        JsonArray padsArr = new JsonArray();
        for (BuildPad pad : buildPads) {
            padsArr.add(pad.toJson());
        }
        out.add("buildPads", padsArr);
        out.add("entities", entitiesArr);
        out.add("players", playersArr);
        return out;
    }

    // =========================================================================
    // 1b. companion.look_around (real RGB map-color & scenery vision)
    // =========================================================================

    private static final class SceneryBucket {
        final String blockId;
        final String color;
        int count = 0;
        double nearestDist = Double.MAX_VALUE;
        String nearestDir = "davanti";

        SceneryBucket(String blockId, String color) {
            this.blockId = blockId;
            this.color = color;
        }

        void record(double dist, String dir) {
            count++;
            if (dist < nearestDist) {
                nearestDist = dist;
                nearestDir = dir;
            }
        }
    }

    /**
     * Real color &amp; scenery vision scanner: casts rays across the forward view cone (using the
     * online owner's look vector when {@code rawDirection} is empty/{@code "owner"} and the owner
     * is within 24 blocks, otherwise the companion's look vector) plus a 360° sweep, inspecting
     * real {@code state.getMapColor(level, pos).col} RGB values and block IDs to report accurate
     * Italian colors for trees, foliage, landmarks, weather, biome, and visible entities.
     */
    public static JsonObject lookAround(
            ServerLevel level,
            OalgoCompanionEntity companion,
            int rawRange,
            String rawDirection
    ) {
        long startNs = System.nanoTime();
        if (level == null || companion == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel and companion are required");
        }
        int range = clamp(rawRange <= 0 ? 64 : rawRange, 8, 96);
        String dirArg = rawDirection == null ? "" : rawDirection.trim().toLowerCase(Locale.ROOT);

        // Choose origin & forward look vector.
        Vec3 eyePos = companion.getEyePosition();
        Vec3 forward = companion.getLookAngle();
        if (dirArg.isEmpty() || "owner".equals(dirArg) || "owner_gaze".equals(dirArg)
                || "out".equals(dirArg) || "outside".equals(dirArg) || "fuori".equals(dirArg)
                || "window".equals(dirArg) || "finestra".equals(dirArg)
                || "all".equals(dirArg) || "around".equals(dirArg) || "attorno".equals(dirArg)) {
            Optional<ServerPlayer> ownerOpt = companion.findOnlineOwner();
            if (ownerOpt.isPresent()) {
                ServerPlayer owner = ownerOpt.get();
                if (owner.level() == level
                        && owner.distanceToSqr(companion.getX(), companion.getY(), companion.getZ()) <= 24.0 * 24.0) {
                    eyePos = owner.getEyePosition();
                    forward = owner.getLookAngle();
                }
            }
        } else {
            Vec3 cardinal = parseDirectionVector(dirArg);
            if (cardinal != null) {
                forward = cardinal;
            }
        }
        Vec3 flatForward = new Vec3(forward.x, 0.0, forward.z);
        if (flatForward.lengthSqr() < 1e-6) {
            flatForward = new Vec3(0.0, 0.0, 1.0);
        } else {
            flatForward = flatForward.normalize();
        }
        double baseYawRad = Math.atan2(flatForward.z, flatForward.x);
        String facing = describeCompassFacingIt(flatForward.x, flatForward.z);

        Map<String, SceneryBucket> treeBuckets = new LinkedHashMap<>();
        Map<String, SceneryBucket> notableBuckets = new LinkedHashMap<>();
        Set<Long> visited = new HashSet<>(512);
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();

        // 1. Forward view cone (-50..+50 deg yaw, -28..+24 deg pitch so elevated windows see valleys/trees below)
        double[] coneYaws = {-50, -35, -20, -10, 0, 10, 20, 35, 50};
        double[] conePitches = {-28, -16, -6, 0, 12, 24};
        for (double dyDeg : coneYaws) {
            double yaw = baseYawRad + Math.toRadians(dyDeg);
            for (double pDeg : conePitches) {
                double pitch = Math.toRadians(pDeg);
                castSceneryRay(level, eyePos, yaw, pitch, range, flatForward, visited, cursor, treeBuckets, notableBuckets);
            }
        }

        // 2. 360-degree surroundings sweep (16 directions x 2 pitches)
        double[] sweepPitches = {0, 18};
        for (int i = 0; i < 16; i++) {
            double yaw = baseYawRad + (i * Math.PI / 8.0);
            for (double pDeg : sweepPitches) {
                castSceneryRay(level, eyePos, yaw, Math.toRadians(pDeg), Math.min(range, 32),
                        flatForward, visited, cursor, treeBuckets, notableBuckets);
            }
        }

        List<SceneryBucket> sortedTrees = new ArrayList<>(treeBuckets.values());
        sortedTrees.sort(Comparator.comparingInt((SceneryBucket b) -> -b.count)
                .thenComparingDouble(b -> b.nearestDist));

        List<SceneryBucket> sortedNotable = new ArrayList<>(notableBuckets.values());
        sortedNotable.sort(Comparator.comparingInt((SceneryBucket b) -> -b.count)
                .thenComparingDouble(b -> b.nearestDist));

        JsonArray treeColorsArr = new JsonArray();
        for (int i = 0; i < Math.min(12, sortedTrees.size()); i++) {
            SceneryBucket b = sortedTrees.get(i);
            JsonObject o = new JsonObject();
            o.addProperty("color", b.color);
            o.addProperty("blockId", b.blockId);
            o.addProperty("count", b.count);
            o.addProperty("sampleDistance", round2(b.nearestDist));
            o.addProperty("direction", b.nearestDir);
            treeColorsArr.add(o);
        }

        JsonArray notableArr = new JsonArray();
        for (int i = 0; i < Math.min(12, sortedNotable.size()); i++) {
            SceneryBucket b = sortedNotable.get(i);
            JsonObject o = new JsonObject();
            o.addProperty("blockId", b.blockId);
            o.addProperty("color", b.color);
            o.addProperty("count", b.count);
            o.addProperty("sampleDistance", round2(b.nearestDist));
            o.addProperty("direction", b.nearestDir);
            notableArr.add(o);
        }

        // Visible entities within range (capped at 32 blocks).
        int entRange = Math.min(range, 32);
        BlockPos originBlock = BlockPos.containing(eyePos);
        AABB entBox = new AABB(
                originBlock.getX() - entRange, Math.max(level.getMinY(), originBlock.getY() - 12), originBlock.getZ() - entRange,
                originBlock.getX() + entRange + 1, Math.min(level.getMaxY() + 1, originBlock.getY() + 12), originBlock.getZ() + entRange + 1);
        List<Entity> nearby = level.getEntities(companion, entBox, e -> {
            if (e == null || !e.isAlive() || e.isRemoved() || e.isInvisible() || e.isSpectator()) {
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
        });
        nearby.sort(Comparator.comparingDouble(companion::distanceToSqr));
        JsonArray visibleEntsArr = new JsonArray();
        for (Entity e : nearby) {
            if (visibleEntsArr.size() >= 16) {
                break;
            }
            Identifier ek = BuiltInRegistries.ENTITY_TYPE.getKey(e.getType());
            JsonObject eo = new JsonObject();
            eo.addProperty("type", ek != null ? ek.toString() : "unknown");
            eo.addProperty("name", e.getName().getString());
            eo.addProperty("distance", round2(Math.sqrt(companion.distanceToSqr(e))));
            eo.addProperty("hasLineOfSight", companion.hasLineOfSight(e));
            eo.addProperty("sameFloor", Math.abs(e.getY() - companion.getY()) <= 3.5);
            visibleEntsArr.add(eo);
        }

        String biome = level.getBiome(originBlock).unwrapKey()
                .map(k -> k.identifier().toString())
                .orElse("unknown");
        long dayTime = Math.floorMod(level.getOverworldClockTime(), 24_000L);
        String timeOfDay = dayTime < 1000L ? "alba"
                : (dayTime < 12000L ? "giorno" : (dayTime < 13500L ? "tramonto" : "notte"));
        String weather = level.isThundering() ? "temporale"
                : (level.isRaining() ? "pioggia" : "sereno");
        boolean skyVisible = level.canSeeSky(originBlock.above());

        StringBuilder summary = new StringBuilder();
        summary.append("Bioma ").append(biome)
                .append(", ").append(timeOfDay).append(", ").append(weather)
                .append(", sguardo verso ").append(facing)
                .append(skyVisible ? " (all'aperto)" : " (al chiuso/sottoterra)");
        if (!sortedTrees.isEmpty()) {
            summary.append(". Alberi/foglie: ");
            for (int i = 0; i < Math.min(3, sortedTrees.size()); i++) {
                SceneryBucket b = sortedTrees.get(i);
                if (i > 0) summary.append(", ");
                summary.append(b.color).append(" (").append(b.blockId).append(" ")
                        .append(b.nearestDir).append(" a ").append((int) Math.round(b.nearestDist)).append("m)");
            }
        }
        if (!sortedNotable.isEmpty()) {
            summary.append(". Elementi notevoli: ");
            for (int i = 0; i < Math.min(3, sortedNotable.size()); i++) {
                SceneryBucket b = sortedNotable.get(i);
                if (i > 0) summary.append(", ");
                summary.append(b.blockId).append(" (").append(b.color).append(", ").append(b.nearestDir).append(")");
            }
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("biome", biome);
        out.addProperty("timeOfDay", timeOfDay);
        out.addProperty("weather", weather);
        out.addProperty("facing", facing);
        out.addProperty("skyVisible", skyVisible);
        out.addProperty("range", range);
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);
        out.add("treeColors", treeColorsArr);
        out.add("notableBlocks", notableArr);
        out.add("visibleEntities", visibleEntsArr);
        out.addProperty("summaryIt", summary.toString());
        return out;
    }

    private static void castSceneryRay(
            ServerLevel level,
            Vec3 origin,
            double yawRad,
            double pitchRad,
            int range,
            Vec3 flatForward,
            Set<Long> visited,
            BlockPos.MutableBlockPos cursor,
            Map<String, SceneryBucket> treeBuckets,
            Map<String, SceneryBucket> notableBuckets
    ) {
        double cosPitch = Math.cos(pitchRad);
        double dx = Math.cos(yawRad) * cosPitch;
        double dy = Math.sin(pitchRad);
        double dz = Math.sin(yawRad) * cosPitch;
        String relDir = describeRelativeDirectionIt(flatForward, dx, dz);

        for (int step = 2; step <= range; step += (step > 20 ? 2 : 1)) {
            int bx = (int) Math.floor(origin.x + dx * step);
            int by = (int) Math.floor(origin.y + dy * step);
            int bz = (int) Math.floor(origin.z + dz * step);
            if (by < level.getMinY() || by >= level.getMaxY()) {
                break;
            }
            cursor.set(bx, by, bz);
            if (!level.isLoaded(cursor)) {
                break;
            }
            BlockState state = level.getBlockState(cursor);
            if (state.isAir()) {
                continue;
            }
            long packed = cursor.asLong();
            boolean firstVisit = visited.add(packed);
            Block block = state.getBlock();
            Identifier key = BuiltInRegistries.BLOCK.getKey(block);
            String blockId = key != null ? key.toString() : "unknown";
            boolean isLeaves = state.is(BlockTags.LEAVES)
                    || blockId.contains("leaves") || blockId.contains("foliage") || blockId.contains("blossom");
            boolean isLog = !isLeaves && (state.is(BlockTags.LOGS) || CompanionActionExecutor.isModdedLogId(blockId));
            boolean isOutdoorTree = isLeaves
                    || (isLog && !blockId.startsWith("latexcraft:") && level.canSeeSky(cursor.above(4)));
            boolean isWindowGlass = CompanionGazeController.isTransparentWindowBlockId(blockId);

            if (firstVisit) {
                int rgbHex = 0;
                try {
                    rgbHex = state.getMapColor(level, cursor).col;
                } catch (Throwable ignored) {
                }
                String color = describeBlockColorIt(blockId, rgbHex);
                if (isOutdoorTree) {
                    String bKey = blockId + "|" + color;
                    treeBuckets.computeIfAbsent(bKey, k -> new SceneryBucket(blockId, color)).record(step, relDir);
                } else if (isLog || isNotableSceneryBlock(state, blockId)) {
                    String bKey = blockId + "|" + color;
                    notableBuckets.computeIfAbsent(bKey, k -> new SceneryBucket(blockId, color)).record(step, relDir);
                }
            }

            // Stop ray on solid opaque non-leaf, non-glass obstacles; pass cleanly through glass windows & leaves.
            if (!isLeaves && !isWindowGlass && !state.getCollisionShape(level, cursor).isEmpty()) {
                break;
            }
        }
    }

    private static boolean isNotableSceneryBlock(BlockState state, String blockId) {
        if (state.is(Blocks.DIRT) || state.is(Blocks.GRASS_BLOCK) || state.is(Blocks.STONE)
                || state.is(Blocks.DEEPSLATE) || state.is(Blocks.BEDROCK) || state.is(Blocks.AIR)
                || state.is(Blocks.SHORT_GRASS) || state.is(Blocks.TALL_GRASS)) {
            return false;
        }
        if (!state.getFluidState().isEmpty() || state.is(BlockTags.FLOWERS) || state.is(BlockTags.ORES)) {
            return true;
        }
        String low = blockId.toLowerCase(Locale.ROOT);
        return low.contains("flower") || low.contains("blossom") || low.contains("crystal")
                || low.contains("chest") || low.contains("terminal") || low.contains("grid")
                || low.contains("furnace") || low.contains("crafting") || low.contains("lantern")
                || low.contains("torch") || low.contains("glass") || low.contains("planks")
                || low.contains("bricks") || low.contains("water") || low.contains("lava")
                || low.contains("portal") || low.contains("shrine") || low.contains("stalactite");
    }

    /**
     * Pure-Java Italian color classifier combining block ID semantics and MC {@code MapColor.col}
     * RGB hex values into natural Italian color descriptions for Azy's scenery vision.
     */
    public static String describeBlockColorIt(String blockId, int rgbHex) {
        String low = blockId == null ? "" : blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        // 1. High-confidence block-name color/species cues (covers modded leaves/woods cleanly).
        if (path.contains("cherry") || path.contains("sakura") || path.contains("pink")
                || path.contains("peach") || path.contains("blossom") || path.contains("magenta")
                || path.contains("peony") || path.contains("flowering_azalea") || path.contains("rose")) {
            return "rosa/ciliegio";
        }
        if (path.contains("jacaranda") || path.contains("lavender") || path.contains("purple")
                || path.contains("violet") || path.contains("amethyst") || path.contains("wisteria")
                || path.contains("latex") || path.contains("purpur") || path.contains("chorus")
                || path.contains("lilac")) {
            return "viola/lavanda";
        }
        if (path.contains("red_maple") || path.contains("maple_red") || path.contains("crimson")
                || path.contains("scarlet") || path.contains("ruby") || path.contains("poppy")
                || path.contains("lava") || path.contains("nether_wart") || path.contains("red_")) {
            return "rosso/cremisi";
        }
        if (path.contains("orange") || path.contains("autumn") || path.contains("maple")
                || path.contains("amber") || path.contains("pumpkin") || path.contains("acacia")
                || path.contains("copper") || path.contains("honey")) {
            return "arancione/autunnale";
        }
        if (path.contains("blue") || path.contains("cyan") || path.contains("aqua")
                || path.contains("magic") || path.contains("warped") || path.contains("frost")
                || path.contains("ice") || path.contains("lapis") || path.contains("water")
                || path.contains("prismarine") || path.contains("azure") || path.contains("sculk")) {
            return "blu/azzurro";
        }
        if (path.contains("yellow") || path.contains("gold") || path.contains("sunflower")
                || path.contains("dandelion") || path.contains("glowstone") || path.contains("hay")
                || path.contains("sand")) {
            return "giallo/oro";
        }
        if (path.contains("white") || path.contains("snow") || path.contains("birch")
                || path.contains("pale_oak") || path.contains("quartz") || path.contains("calcite")
                || path.contains("marble") || path.contains("ivory") || path.contains("silver")) {
            return "bianco/neve";
        }
        if (path.contains("spruce") || path.contains("dark_oak") || path.contains("pine")
                || path.contains("fir") || path.contains("redwood") || path.contains("cypress")
                || path.contains("mangrove") || path.contains("moss") || path.contains("dark_green")) {
            return "verde scuro";
        }
        if (path.contains("oak_leaves") || path.contains("jungle_leaves") || path.contains("bamboo")
                || path.contains("lime") || path.contains("grass") || path.contains("fern")
                || path.contains("emerald") || path.contains("green") || path.contains("willow")) {
            return "verde chiaro";
        }

        // 2. Real RGB (HSV) classification from state.getMapColor(level, pos).col.
        int rgb = rgbHex & 0xFFFFFF;
        if (rgb != 0) {
            int r = (rgb >> 16) & 0xFF;
            int g = (rgb >> 8) & 0xFF;
            int b = rgb & 0xFF;
            float rf = r / 255.0f;
            float gf = g / 255.0f;
            float bf = b / 255.0f;
            float max = Math.max(rf, Math.max(gf, bf));
            float min = Math.min(rf, Math.min(gf, bf));
            float delta = max - min;
            float sat = max <= 1e-5f ? 0.0f : (delta / max);
            float val = max;

            if (sat < 0.16f) {
                if (val >= 0.78f) {
                    return "bianco/neve";
                }
                return "grigio/nero";
            }

            float hue;
            if (delta <= 1e-5f) {
                hue = 0.0f;
            } else if (max == rf) {
                hue = 60.0f * (((gf - bf) / delta) % 6.0f);
            } else if (max == gf) {
                hue = 60.0f * (((bf - rf) / delta) + 2.0f);
            } else {
                hue = 60.0f * (((rf - gf) / delta) + 4.0f);
            }
            if (hue < 0.0f) {
                hue += 360.0f;
            }

            if (hue >= 305.0f && hue <= 350.0f) {
                return "rosa/ciliegio";
            }
            if (hue >= 255.0f && hue < 305.0f) {
                return "viola/lavanda";
            }
            if (hue >= 175.0f && hue < 255.0f) {
                return "blu/azzurro";
            }
            if (hue >= 75.0f && hue < 175.0f) {
                return val >= 0.48f ? "verde chiaro" : "verde scuro";
            }
            if (hue >= 45.0f && hue < 75.0f) {
                return "giallo/oro";
            }
            if (hue >= 18.0f && hue < 45.0f) {
                return val < 0.45f ? "marrone" : "arancione/autunnale";
            }
            // Red-ish wraparound (0..18 or 350..360)
            if (val < 0.38f) {
                return "marrone";
            }
            if (sat < 0.55f && val > 0.70f) {
                return "rosa/ciliegio";
            }
            return "rosso/cremisi";
        }

        // 3. Generic fallback on block ID when MapColor is 0 (NONE).
        if (path.contains("log") || path.contains("wood") || path.contains("planks")
                || path.contains("dirt") || path.contains("mud") || path.contains("brown")) {
            return "marrone";
        }
        if (path.contains("leaves") || path.contains("foliage")) {
            return "verde chiaro";
        }
        return "grigio/nero";
    }

    private static Vec3 parseDirectionVector(String dir) {
        return switch (dir) {
            case "north", "nord", "n" -> new Vec3(0, 0, -1);
            case "south", "sud", "s" -> new Vec3(0, 0, 1);
            case "east", "est", "e" -> new Vec3(1, 0, 0);
            case "west", "ovest", "w", "o" -> new Vec3(-1, 0, 0);
            default -> null;
        };
    }

    private static String describeCompassFacingIt(double fx, double fz) {
        double deg = Math.toDegrees(Math.atan2(fz, fx));
        if (deg < 0) deg += 360.0;
        // +X=est (0), +Z=sud (90), -X=ovest (180), -Z=nord (270)
        if (deg >= 337.5 || deg < 22.5) return "est";
        if (deg < 67.5) return "sud-est";
        if (deg < 112.5) return "sud";
        if (deg < 157.5) return "sud-ovest";
        if (deg < 202.5) return "ovest";
        if (deg < 247.5) return "nord-ovest";
        if (deg < 292.5) return "nord";
        return "nord-est";
    }

    private static String describeRelativeDirectionIt(Vec3 flatForward, double dx, double dz) {
        double len = Math.hypot(dx, dz);
        if (len < 1e-5) {
            return "davanti";
        }
        double nx = dx / len;
        double nz = dz / len;
        double dot = flatForward.x * nx + flatForward.z * nz;
        if (dot >= 0.5) {
            return "davanti";
        }
        if (dot <= -0.5) {
            return "dietro";
        }
        // Cross product in XZ plane: forward.x * nz - forward.z * nx > 0 => right in MC (+X east, +Z south)
        double cross = flatForward.x * nz - flatForward.z * nx;
        return cross >= 0.0 ? "a destra" : "a sinistra";
    }

    /**
     * Pure-Java 2D dry flat build-pad finder over scanned surface arrays. Evaluates every
     * {@code size x size} window (preferring perfectly flat pads at a single elevation with dry
     * solid foundation, clear 4-block headroom, and minimum foliage to clear).
     */
    public static List<BuildPad> findFlatBuildPads(
            int[][] groundY,
            boolean[][] drySolid,
            int[][] foliageCount,
            boolean[][] headroomClear,
            int gridOriginX,
            int gridOriginZ,
            int centerX,
            int centerY,
            int centerZ,
            List<Integer> padSizes,
            int maxPerSize
    ) {
        if (groundY == null || groundY.length == 0 || groundY[0].length == 0) {
            return List.of();
        }
        int width = groundY.length;
        int depth = groundY[0].length;
        List<Integer> sizes = normalizePadSizes(padSizes);
        int perSize = Math.max(1, maxPerSize);
        List<BuildPad> results = new ArrayList<>();

        for (int size : sizes) {
            if (size > width || size > depth) {
                continue;
            }
            List<BuildPad> candidates = new ArrayList<>();
            int area = size * size;
            for (int gx = 0; gx <= width - size; gx++) {
                for (int gz = 0; gz <= depth - size; gz++) {
                    int baseY = Integer.MIN_VALUE;
                    int minY = Integer.MAX_VALUE;
                    int maxY = Integer.MIN_VALUE;
                    int foliage = 0;
                    boolean valid = true;

                    for (int ix = 0; ix < size && valid; ix++) {
                        for (int iz = 0; iz < size; iz++) {
                            int cxIdx = gx + ix;
                            int czIdx = gz + iz;
                            if (!drySolid[cxIdx][czIdx] || !headroomClear[cxIdx][czIdx]
                                    || groundY[cxIdx][czIdx] == Integer.MIN_VALUE) {
                                valid = false;
                                break;
                            }
                            int y = groundY[cxIdx][czIdx];
                            if (baseY == Integer.MIN_VALUE) {
                                baseY = y;
                            }
                            minY = Math.min(minY, y);
                            maxY = Math.max(maxY, y);
                            if (maxY - minY > 1) {
                                valid = false;
                                break;
                            }
                            foliage += Math.max(0, foliageCount[cxIdx][czIdx]);
                        }
                    }
                    if (!valid || baseY == Integer.MIN_VALUE) {
                        continue;
                    }
                    int matchingMax = 0;
                    for (int ix = 0; ix < size; ix++) {
                        for (int iz = 0; iz < size; iz++) {
                            if (groundY[gx + ix][gz + iz] == maxY) {
                                matchingMax++;
                            }
                        }
                    }
                    double flatness = (maxY == minY) ? 1.0 : ((double) matchingMax / area);
                    if (flatness < 0.75) {
                        continue;
                    }
                    int ox = gridOriginX + gx;
                    int oz = gridOriginZ + gz;
                    int padCx = ox + size / 2;
                    int padCz = oz + size / 2;
                    double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(
                            centerX, centerY, centerZ, padCx, maxY, padCz));
                    candidates.add(new BuildPad(size, ox, maxY, oz, padCx, maxY, padCz, dist, flatness, foliage, true));
                }
            }
            candidates.sort(Comparator.comparingDouble((BuildPad p) -> -p.flatnessScore())
                    .thenComparingDouble(BuildPad::distance)
                    .thenComparingInt(BuildPad::foliageToClear));
            // Pick non-overlapping top pads for this size.
            List<BuildPad> picked = new ArrayList<>();
            for (BuildPad cand : candidates) {
                boolean overlaps = false;
                for (BuildPad existing : picked) {
                    if (Math.abs(existing.centerX() - cand.centerX()) < size - 1
                            && Math.abs(existing.centerZ() - cand.centerZ()) < size - 1) {
                        overlaps = true;
                        break;
                    }
                }
                if (!overlaps) {
                    picked.add(cand);
                    if (picked.size() >= perSize) {
                        break;
                    }
                }
            }
            results.addAll(picked);
        }
        return results;
    }

    /**
     * Pure-Java detector for digital storage terminals, grids, controllers, and drawer/vault hubs
     * (AE2 ME, Refined Storage 2, Simple Storage Network, Sophisticated Storage, Storage Drawers,
     * Functional Storage, Create Stock Ticker / Item Vault).
     */
    public static boolean isStorageTerminalBlockId(String blockId) {
        if (blockId == null || blockId.isBlank()) {
            return false;
        }
        String low = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = low.indexOf(':');
        String ns = colon >= 0 ? low.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? low.substring(colon + 1) : low;

        if ("ae2".equals(ns)) {
            return path.contains("terminal") || path.contains("controller") || path.contains("drive")
                    || path.contains("chest") || path.equals("cable_bus") || path.contains("interface")
                    || path.contains("pattern_provider");
        }
        if ("refinedstorage".equals(ns)) {
            return path.contains("grid") || path.contains("controller") || path.contains("disk_drive")
                    || path.contains("disk_interface") || path.contains("autocrafter")
                    || path.contains("storage_block");
        }
        if ("storagenetwork".equals(ns)) {
            return path.contains("master") || path.contains("main") || path.contains("request")
                    || path.contains("inventory") || path.contains("root");
        }
        if ("sophisticatedstorage".equals(ns)) {
            return path.contains("controller") || path.contains("storage_io")
                    || path.contains("storage_input") || path.contains("storage_output");
        }
        if ("storagedrawers".equals(ns) || "functionalstorage".equals(ns)) {
            return path.contains("controller") || path.contains("comp_drawers");
        }
        if ("create".equals(ns)) {
            return path.equals("stock_ticker") || path.equals("stock_link")
                    || path.equals("item_vault") || path.equals("packager");
        }
        return path.contains("crafting_terminal") || path.contains("storage_terminal")
                || path.contains("crafting_grid") || path.contains("storage_controller")
                || path.contains("drawer_controller") || path.contains("me_controller")
                || path.contains("me_drive") || path.contains("me_chest");
    }

    /**
     * Pure-Java block ID categorizer for {@code companion.scan_area}.
     */
    public static BlockCategory categorizeBlockId(String blockId, boolean hasLogsTag, boolean hasOresTag, boolean isContainer) {
        if (blockId == null || blockId.isBlank()) {
            return BlockCategory.NONE;
        }
        String lower = blockId.trim().toLowerCase(Locale.ROOT);
        int colon = lower.indexOf(':');
        String path = colon >= 0 ? lower.substring(colon + 1) : lower;

        if (hasLogsTag || CompanionActionExecutor.isModdedLogId(lower)) {
            return BlockCategory.TREE;
        }
        if (hasOresTag || CompanionActionExecutor.isModdedOreId(lower)) {
            return BlockCategory.ORE;
        }
        if (path.equals("crafting_table") || path.endsWith("_crafting_table") || path.equals("crafting_station")) {
            return BlockCategory.CRAFTING_TABLE;
        }
        if (isContainer || path.contains("chest") || path.equals("barrel") || path.endsWith("_barrel")
                || path.contains("shulker_box") || path.contains("drawer") || path.equals("item_vault")) {
            return BlockCategory.CHEST;
        }
        if (path.equals("furnace") || path.equals("blast_furnace") || path.equals("smoker")
                || path.equals("stonecutter") || path.equals("smithing_table") || path.equals("anvil")
                || path.equals("chipped_anvil") || path.equals("damaged_anvil")
                || path.equals("grindstone") || path.equals("loom") || path.equals("cartography_table")
                || path.equals("brewing_stand") || path.equals("enchanting_table")
                || path.contains("mechanical_press") || path.contains("mechanical_mixer")
                || path.contains("crushing_wheel") || path.contains("basin") || path.contains("millstone")
                || path.contains("alloy_foundry") || path.contains("crucible") || path.contains("smelter")
                || path.contains("metallurgic_infuser") || path.contains("enrichment_chamber")
                || path.contains("grid") || path.contains("terminal")) {
            return BlockCategory.WORKSTATION;
        }
        return BlockCategory.NONE;
    }

    private static BlockCategory categorizeBlock(ServerLevel level, BlockPos pos, BlockState state, String blockId) {
        boolean isContainer = false;
        if (state.hasBlockEntity()) {
            BlockEntity be = level.getBlockEntity(pos);
            isContainer = be instanceof Container;
        }
        return categorizeBlockId(blockId, state.is(BlockTags.LOGS), state.is(BlockTags.ORES), isContainer);
    }

    private static boolean isWalkableOrFoliage(ServerLevel level, BlockPos pos, BlockState state) {
        if (state == null || state.isAir()) {
            return true;
        }
        if (!state.getFluidState().isEmpty() || state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)
                || state.is(Blocks.SWEET_BERRY_BUSH) || state.is(Blocks.CACTUS)) {
            return false;
        }
        return state.canBeReplaced() && state.getCollisionShape(level, pos).isEmpty();
    }

    private static boolean isLavaFluid(FluidState fs) {
        return fs != null && !fs.isEmpty()
                && (fs.is(FluidTags.LAVA) || fs.getType() == Fluids.LAVA);
    }

    private static List<Integer> normalizePadSizes(List<Integer> raw) {
        if (raw == null || raw.isEmpty()) {
            return List.of(5, 7);
        }
        Set<Integer> unique = new LinkedHashSet<>();
        for (Integer s : raw) {
            if (s != null) {
                unique.add(clamp(s, 3, 9));
            }
        }
        return unique.isEmpty() ? List.of(5, 7) : new ArrayList<>(unique);
    }

    private static JsonArray buildBlocksSummary(Map<String, Integer> counts, int maxEntries) {
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(counts.entrySet());
        sorted.sort(Map.Entry.<String, Integer>comparingByValue(Comparator.reverseOrder())
                .thenComparing(Map.Entry::getKey));
        JsonArray arr = new JsonArray();
        int cap = Math.min(maxEntries, sorted.size());
        for (int i = 0; i < cap; i++) {
            Map.Entry<String, Integer> e = sorted.get(i);
            JsonObject o = new JsonObject();
            o.addProperty("blockId", e.getKey());
            o.addProperty("count", e.getValue());
            arr.add(o);
        }
        return arr;
    }

    private static JsonArray buildTreeArray(List<LocatedBlock> trees, int max) {
        JsonArray arr = new JsonArray();
        for (int i = 0; i < Math.min(max, trees.size()); i++) {
            LocatedBlock b = trees.get(i);
            JsonObject o = new JsonObject();
            o.addProperty("x", b.x());
            o.addProperty("y", b.y());
            o.addProperty("z", b.z());
            o.addProperty("blockId", b.blockId());
            o.addProperty("distance", round2(b.distance()));
            o.addProperty("trunkHeight", b.extra());
            arr.add(o);
        }
        return arr;
    }

    private static JsonArray buildLocatedArray(List<LocatedBlock> list, int max) {
        JsonArray arr = new JsonArray();
        for (int i = 0; i < Math.min(max, list.size()); i++) {
            LocatedBlock b = list.get(i);
            JsonObject o = new JsonObject();
            o.addProperty("x", b.x());
            o.addProperty("y", b.y());
            o.addProperty("z", b.z());
            o.addProperty("blockId", b.blockId());
            o.addProperty("distance", round2(b.distance()));
            arr.add(o);
        }
        return arr;
    }

    // =========================================================================
    // 2. companion.lookup_recipe (live server RecipeManager across all types)
    // =========================================================================

    public static JsonObject lookupRecipe(
            ServerLevel level,
            OalgoCompanionEntity companionOpt,
            String rawQuery,
            String rawMode,
            String rawTypeFilter,
            int rawLimit
    ) {
        long startNs = System.nanoTime();
        if (level == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel is required");
        }
        String query = rawQuery == null ? "" : rawQuery.trim().toLowerCase(Locale.ROOT);
        if (query.isEmpty()) {
            return JsonUtil.err("MISSING_QUERY", "Parameter 'query' (or 'item'/'output'/'input') is required");
        }
        String mode = normalizeLookupMode(rawMode);
        String typeFilter = rawTypeFilter == null ? "" : rawTypeFilter.trim().toLowerCase(Locale.ROOT);
        int limit = clamp(rawLimit <= 0 ? DEFAULT_RECIPE_LIMIT : rawLimit, 1, MAX_RECIPE_LIMIT);

        RecipeManager manager = level.recipeAccess();
        if (manager == null) {
            return JsonUtil.err("NO_RECIPE_MANAGER", "Server RecipeManager is unavailable");
        }

        ContextMap ctx = SlotDisplayContext.fromLevel(level);
        CompanionInventory inv = companionOpt != null ? companionOpt.getInventory() : null;
        Map<String, Integer> invStock = inv != null ? snapshotCompanionInventory(inv) : Map.of();
        Map<String, Integer> combinedStock = invStock;
        Map<String, Integer> storageOnlyStock = Map.of();
        Set<String> autocraftables = Set.of();
        if (companionOpt != null) {
            try {
                Map<String, Integer> fetched = CompanionStorageNetworkBridge.getCombinedStockMap(
                        companionOpt, CompanionCraftingHelper.DEFAULT_STORAGE_RADIUS);
                if (fetched != null && !fetched.isEmpty()) {
                    combinedStock = fetched;
                    storageOnlyStock = subtractStockMaps(combinedStock, invStock);
                }
            } catch (Throwable ignored) {
            }
            try {
                Set<String> ac = CompanionStorageNetworkBridge.getAutocraftableItems(
                        level, companionOpt.blockPosition(), CompanionCraftingHelper.DEFAULT_STORAGE_RADIUS);
                if (ac != null) {
                    autocraftables = ac;
                }
            } catch (Throwable ignored) {
            }
        }
        List<ScoredRecipeJson> matches = new ArrayList<>();

        Collection<RecipeHolder<?>> all = manager.getRecipes();
        for (RecipeHolder<?> holder : all) {
            if (holder == null || holder.value() == null) {
                continue;
            }
            try {
                Recipe<?> recipe = holder.value();
                String recipeId = holder.id().identifier().toString();
                String typeId = resolveRecipeTypeId(recipe.getType());
                if (!typeFilter.isEmpty() && !typeId.toLowerCase(Locale.ROOT).contains(typeFilter)) {
                    continue;
                }

                List<OutputItem> outputs = new ArrayList<>();
                List<IngredientSlot> rawIngredients = new ArrayList<>();
                String station = "";
                int cookingTime = 0;
                float experience = 0.0F;
                boolean requiresTable = false;

                List<RecipeDisplay> displays = safeDisplays(recipe);
                if (!displays.isEmpty()) {
                    RecipeDisplay primary = displays.get(0);
                    if (primary != null) {
                        station = extractFirstItemId(primary.craftingStation(), ctx);
                        extractOutputsFromSlot(primary.result(), outputs, ctx);
                        if (primary instanceof ShapedCraftingRecipeDisplay shaped) {
                            requiresTable = shaped.width() > 2 || shaped.height() > 2;
                            for (SlotDisplay sd : shaped.ingredients()) {
                                addSlotIngredient(sd, rawIngredients, ctx);
                            }
                        } else if (primary instanceof ShapelessCraftingRecipeDisplay shapeless) {
                            requiresTable = shapeless.ingredients().size() > 4;
                            for (SlotDisplay sd : shapeless.ingredients()) {
                                addSlotIngredient(sd, rawIngredients, ctx);
                            }
                        } else if (primary instanceof FurnaceRecipeDisplay furnace) {
                            cookingTime = furnace.duration();
                            experience = furnace.experience();
                            addSlotIngredient(furnace.ingredient(), rawIngredients, ctx);
                        } else if (primary instanceof StonecutterRecipeDisplay stonecutter) {
                            addSlotIngredient(stonecutter.input(), rawIngredients, ctx);
                        } else if (primary instanceof SmithingRecipeDisplay smithing) {
                            addSlotIngredient(smithing.template(), rawIngredients, ctx);
                            addSlotIngredient(smithing.base(), rawIngredients, ctx);
                            addSlotIngredient(smithing.addition(), rawIngredients, ctx);
                        }
                    }
                }

                // Concrete vanilla fallbacks + cooking metadata.
                if (recipe instanceof ShapedRecipe shaped) {
                    requiresTable = shaped.getWidth() > 2 || shaped.getHeight() > 2;
                    if (rawIngredients.isEmpty()) {
                        for (Optional<Ingredient> opt : shaped.getIngredients()) {
                            if (opt != null && opt.isPresent()) {
                                addIngredientObject(opt.get(), rawIngredients, ctx);
                            }
                        }
                    }
                } else if (recipe instanceof ShapelessRecipe shapeless) {
                    if (outputs.isEmpty()) {
                        addTemplateOutput(shapeless.result(), outputs);
                    }
                } else if (recipe instanceof AbstractCookingRecipe cooking) {
                    if (cookingTime == 0) {
                        cookingTime = cooking.cookingTime();
                    }
                    if (experience == 0.0F) {
                        experience = cooking.experience();
                    }
                } else if (recipe instanceof SingleItemRecipe single) {
                    if (rawIngredients.isEmpty() && single.input() != null) {
                        addIngredientObject(single.input(), rawIngredients, ctx);
                    }
                }

                if (rawIngredients.isEmpty()) {
                    try {
                        PlacementInfo pi = recipe.placementInfo();
                        if (pi != null && pi.ingredients() != null && !pi.ingredients().isEmpty()) {
                            for (Ingredient ing : pi.ingredients()) {
                                addIngredientObject(ing, rawIngredients, ctx);
                            }
                            if ("minecraft:crafting".equals(typeId) && !requiresTable) {
                                requiresTable = rawIngredients.size() > 4;
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                }

                // Reflective fallback for custom modded recipes (Create, XenoFlux, Mekanism, IE, etc.).
                if (outputs.isEmpty()) {
                    extractModdedOutputsReflective(recipe, outputs);
                }
                if (rawIngredients.isEmpty()) {
                    extractModdedInputsReflective(recipe, rawIngredients, ctx);
                }

                if (outputs.isEmpty() && rawIngredients.isEmpty()) {
                    continue;
                }

                List<GroupedIngredient> grouped = groupIngredients(rawIngredients);
                int score = matchesRecipeQuery(recipeId, outputs, grouped, query, mode);
                if (score <= 0) {
                    continue;
                }

                if (station.isEmpty()) {
                    station = inferStationFromType(typeId, requiresTable);
                }
                String catalyst = resolveJeiCatalyst(typeId, station, requiresTable);

                JsonObject ro = new JsonObject();
                ro.addProperty("recipeId", recipeId);
                ro.addProperty("type", typeId);
                ro.addProperty("jeiCategory", typeId);
                ro.addProperty("station", station);
                ro.addProperty("catalyst", catalyst);
                ro.addProperty("requiresTable", requiresTable);
                OutputItem primaryOut = outputs.isEmpty() ? new OutputItem("", 0) : outputs.get(0);
                ro.addProperty("output", primaryOut.item());
                ro.addProperty("resultCount", primaryOut.count());

                JsonArray outArr = new JsonArray();
                for (OutputItem oi : outputs) {
                    outArr.add(oi.toJson());
                }
                ro.add("outputs", outArr);

                JsonArray ingArr = new JsonArray();
                for (GroupedIngredient gi : grouped) {
                    JsonObject ingObj = gi.toJson();
                    if (companionOpt != null) {
                        ingObj.addProperty("inInventory", countIngredientInStock(gi, invStock));
                        ingObj.addProperty("inNearbyStorage", countIngredientInStock(gi, storageOnlyStock));
                        ingObj.addProperty("terminalAutocraftable", isIngredientAutocraftable(gi, autocraftables));
                    }
                    ingArr.add(ingObj);
                }
                ro.add("ingredients", ingArr);
                ro.addProperty("cookingTimeTicks", cookingTime);
                ro.addProperty("experience", round2(experience));

                if (companionOpt != null) {
                    String outKey = CompanionCraftingHelper.normalizeItemId(primaryOut.item());
                    ro.addProperty("inInventory", invStock.getOrDefault(outKey, 0));
                    ro.addProperty("inNearbyStorage", storageOnlyStock.getOrDefault(outKey, 0));
                    boolean craftableInvOnly = canSatisfyFromStock(invStock, grouped);
                    boolean craftableWithStorage = canSatisfyFromStock(combinedStock, grouped);
                    ro.addProperty("craftableByCompanion", craftableInvOnly);
                    ro.addProperty("craftableNow", craftableWithStorage);
                    ro.addProperty("terminalAutocraftable", !outKey.isEmpty() && autocraftables.contains(outKey));
                }

                matches.add(new ScoredRecipeJson(score, recipeId, typeId, ro));
            } catch (Throwable ignored) {
                // Isolate any unusual modded recipe cleanly.
            }
        }

        matches.sort(Comparator.comparingInt(ScoredRecipeJson::score).reversed()
                .thenComparing(ScoredRecipeJson::typeId)
                .thenComparing(ScoredRecipeJson::recipeId));

        JsonArray recipesArr = new JsonArray();
        int cap = Math.min(limit, matches.size());
        for (int i = 0; i < cap; i++) {
            recipesArr.add(matches.get(i).json());
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("query", query);
        out.addProperty("mode", mode);
        out.addProperty("typeFilter", typeFilter);
        out.addProperty("found", !recipesArr.isEmpty());
        out.addProperty("count", recipesArr.size());
        out.addProperty("totalMatches", matches.size());
        out.addProperty("elapsedMs", (System.nanoTime() - startNs) / 1_000_000L);
        out.add("recipes", recipesArr);
        return out;
    }

    // =========================================================================
    // 3. companion.craft_tree (recursive JEI-style crafting tree + raw BOM)
    // =========================================================================

    /**
     * Builds a recursive JEI-style crafting tree and aggregated raw materials BOM for
     * {@code targetQuery}, annotated with companion inventory, nearby storage/terminal stock,
     * missing materials, and AE2/RS2 terminal autocraftability.
     */
    public static JsonObject buildCraftTree(
            ServerLevel level,
            OalgoCompanionEntity companionOpt,
            String targetQuery,
            int count,
            int maxDepth,
            int storageRadius
    ) {
        if (level == null) {
            return JsonUtil.err("NO_LEVEL", "ServerLevel is required");
        }
        String query = targetQuery == null ? "" : targetQuery.trim();
        if (query.isEmpty()) {
            return JsonUtil.err("MISSING_QUERY", "Parameter 'item' (or 'query') is required");
        }
        int requested = clamp(count <= 0 ? 1 : count, 1, 256);
        int depthCap = clamp(maxDepth <= 0 ? 4 : maxDepth, 1, 8);
        int radius = clamp(storageRadius <= 0 ? CompanionCraftingHelper.DEFAULT_STORAGE_RADIUS : storageRadius, 1, 32);

        Map<String, Integer> invStock = companionOpt != null
                ? snapshotCompanionInventory(companionOpt.getInventory())
                : Map.of();
        Map<String, Integer> combinedStock = invStock;
        Map<String, Integer> storageOnlyStock = Map.of();
        Set<String> autocraftables = Set.of();

        if (companionOpt != null) {
            try {
                Map<String, Integer> fetched = CompanionStorageNetworkBridge.getCombinedStockMap(companionOpt, radius);
                if (fetched != null && !fetched.isEmpty()) {
                    combinedStock = fetched;
                    storageOnlyStock = subtractStockMaps(combinedStock, invStock);
                }
            } catch (Throwable ignored) {
            }
            try {
                Set<String> ac = CompanionStorageNetworkBridge.getAutocraftableItems(
                        level, companionOpt.blockPosition(), radius);
                if (ac != null) {
                    autocraftables = ac;
                }
            } catch (Throwable ignored) {
            }
        }

        String targetId = CompanionCraftingHelper.resolveTargetItemId(level, query, combinedStock);
        List<CompanionCraftingHelper.SimpleRecipe> catalog = new ArrayList<>();
        Map<String, Set<String>> dynamicTags = new LinkedHashMap<>();
        CompanionCraftingHelper.collectServerCraftingGraph(
                level, targetId, query, combinedStock, catalog, dynamicTags, true, true);
        catalog.addAll(CompanionCraftingHelper.defaultBasicRecipes());

        JsonObject out = buildCraftTreePure(
                targetId, requested, depthCap, invStock, storageOnlyStock, autocraftables, catalog, dynamicTags);
        out.addProperty("storageRadius", radius);
        return out;
    }

    /**
     * Pure-Java recursive JEI-style crafting tree &amp; raw materials aggregator (unit-testable
     * without booting Minecraft).
     */
    public static JsonObject buildCraftTreePure(
            String targetItem,
            int count,
            int maxDepth,
            Map<String, Integer> invStock,
            Map<String, Integer> storageStock,
            Set<String> autocraftables,
            List<CompanionCraftingHelper.SimpleRecipe> catalog,
            Map<String, Set<String>> dynamicTags
    ) {
        String normTarget = CompanionCraftingHelper.normalizeItemId(
                CompanionCraftingHelper.resolveCraftAlias(targetItem));
        int requested = Math.max(1, count);
        int depthCap = Math.max(1, Math.min(8, maxDepth <= 0 ? 4 : maxDepth));

        Map<String, Integer> normInv = normalizeStockMap(invStock);
        Map<String, Integer> normStorage = normalizeStockMap(storageStock);
        Map<String, Integer> combined = new LinkedHashMap<>(normInv);
        for (Map.Entry<String, Integer> e : normStorage.entrySet()) {
            combined.merge(e.getKey(), e.getValue(), Integer::sum);
        }
        Set<String> normAuto = new LinkedHashSet<>();
        if (autocraftables != null) {
            for (String s : autocraftables) {
                String n = CompanionCraftingHelper.normalizeItemId(s);
                if (!n.isEmpty()) {
                    normAuto.add(n);
                }
            }
        }

        Map<String, List<CompanionCraftingHelper.SimpleRecipe>> byOutput = new LinkedHashMap<>();
        if (catalog != null) {
            for (CompanionCraftingHelper.SimpleRecipe r : catalog) {
                if (r != null && !r.outputItem().isEmpty() && !r.ingredients().isEmpty()) {
                    byOutput.computeIfAbsent(r.outputItem(), k -> new ArrayList<>()).add(r);
                }
            }
        }
        Map<String, Set<String>> tags = dynamicTags == null ? Map.of() : dynamicTags;

        // Track virtual remaining stock so shared sub-ingredients are accounted accurately across branches.
        Map<String, Integer> remInv = new LinkedHashMap<>(normInv);
        Map<String, Integer> remStorage = new LinkedHashMap<>(normStorage);
        Map<String, Integer> rawMaterials = new LinkedHashMap<>();
        Map<String, Integer> usedFromInv = new LinkedHashMap<>();
        Map<String, Integer> usedFromStorage = new LinkedHashMap<>();
        Map<String, Integer> missing = new LinkedHashMap<>();

        JsonObject treeNode = buildTreeNodeRecursive(
                normTarget, requested, 0, depthCap,
                remInv, remStorage, combined, normAuto, byOutput, tags,
                new LinkedHashSet<>(), rawMaterials, usedFromInv, usedFromStorage, missing);

        JsonObject out = JsonUtil.ok();
        out.addProperty("item", normTarget);
        out.addProperty("count", requested);
        out.addProperty("maxDepth", depthCap);
        out.add("tree", treeNode);
        out.add("rawMaterials", mapToJson(rawMaterials));
        out.add("haveInInventory", mapToJson(usedFromInv));
        out.add("haveInStorage", mapToJson(usedFromStorage));
        out.add("missing", mapToJson(missing));
        out.addProperty("feasibleWithStorage", missing.isEmpty());
        out.addProperty("terminalAutocraftable", normAuto.contains(normTarget));
        return out;
    }

    private static JsonObject buildTreeNodeRecursive(
            String key,
            int needed,
            int depth,
            int maxDepth,
            Map<String, Integer> remInv,
            Map<String, Integer> remStorage,
            Map<String, Integer> totalCombined,
            Set<String> autocraftables,
            Map<String, List<CompanionCraftingHelper.SimpleRecipe>> byOutput,
            Map<String, Set<String>> tagSets,
            Set<String> visiting,
            Map<String, Integer> rawMaterials,
            Map<String, Integer> usedFromInv,
            Map<String, Integer> usedFromStorage,
            Map<String, Integer> missing
    ) {
        JsonObject node = new JsonObject();
        node.addProperty("item", key);
        node.addProperty("needed", needed);

        boolean isTagOrAlt = key.startsWith("#") || key.startsWith("@alt:");
        int invHave = countKeyInMap(key, remInv, tagSets);
        int storageHave = countKeyInMap(key, remStorage, tagSets);
        node.addProperty("haveInInventory", invHave);
        node.addProperty("haveInStorage", storageHave);
        node.addProperty("terminalAutocraftable", isKeyAutocraftable(key, autocraftables, tagSets));

        // For non-root nodes, consume available inventory/storage stock first before expanding sub-recipes.
        int toCraft = needed;
        if (depth > 0) {
            int fromInv = consumeKeyFromMap(key, toCraft, remInv, tagSets, usedFromInv);
            toCraft -= fromInv;
            int fromSto = consumeKeyFromMap(key, toCraft, remStorage, tagSets, usedFromStorage);
            toCraft -= fromSto;
            if (fromInv + fromSto > 0) {
                rawMaterials.merge(key, fromInv + fromSto, Integer::sum);
            }
            if (toCraft <= 0) {
                node.add("children", new JsonArray());
                return node;
            }
        }

        // Resolve concrete item to craft if this node is a tag/alt with a craftable member.
        String craftTarget = key;
        if (isTagOrAlt) {
            craftTarget = pickBestCraftableMember(key, byOutput, tagSets, totalCombined, visiting);
        }

        List<CompanionCraftingHelper.SimpleRecipe> candidates =
                (craftTarget.isEmpty() || depth >= maxDepth || visiting.contains(craftTarget))
                        ? List.of()
                        : byOutput.getOrDefault(craftTarget, List.of());

        if (candidates.isEmpty()) {
            // Leaf raw material!
            if (depth == 0) {
                int fromInv = consumeKeyFromMap(key, toCraft, remInv, tagSets, usedFromInv);
                toCraft -= fromInv;
                int fromSto = consumeKeyFromMap(key, toCraft, remStorage, tagSets, usedFromStorage);
                toCraft -= fromSto;
                rawMaterials.merge(key, needed, Integer::sum);
            } else {
                rawMaterials.merge(key, toCraft, Integer::sum);
            }
            if (toCraft > 0) {
                missing.merge(key, toCraft, Integer::sum);
            }
            node.add("children", new JsonArray());
            return node;
        }

        List<CompanionCraftingHelper.SimpleRecipe> ranked =
                CompanionCraftingHelper.rankCandidateRecipes(candidates, totalCombined, tagSets);
        CompanionCraftingHelper.SimpleRecipe chosen = ranked.get(0);
        int times = (toCraft + chosen.outputCount() - 1) / chosen.outputCount();

        node.addProperty("recipeId", chosen.id());
        node.addProperty("station", chosen.station());
        node.addProperty("catalyst", resolveJeiCatalyst(
                "stonecutter".equals(chosen.station()) ? "minecraft:stonecutting"
                        : ("smithing_table".equals(chosen.station()) ? "minecraft:smithing" : "minecraft:crafting"),
                chosen.station(),
                chosen.requiresTable()));
        node.addProperty("craftTimes", times);
        node.addProperty("outputPerCraft", chosen.outputCount());

        JsonArray children = new JsonArray();
        visiting.add(craftTarget);
        try {
            for (Map.Entry<String, Integer> ing : chosen.ingredients().entrySet()) {
                int childNeed = ing.getValue() * times;
                children.add(buildTreeNodeRecursive(
                        ing.getKey(), childNeed, depth + 1, maxDepth,
                        remInv, remStorage, totalCombined, autocraftables, byOutput, tagSets,
                        visiting, rawMaterials, usedFromInv, usedFromStorage, missing));
            }
        } finally {
            visiting.remove(craftTarget);
        }
        node.add("children", children);
        return node;
    }

    private static String pickBestCraftableMember(
            String tagKey,
            Map<String, List<CompanionCraftingHelper.SimpleRecipe>> byOutput,
            Map<String, Set<String>> tagSets,
            Map<String, Integer> combined,
            Set<String> visiting
    ) {
        Set<String> members = tagSets.getOrDefault(tagKey, Set.of());
        if (members.isEmpty()) {
            // Check well-known vanilla fallback tags
            if ("#minecraft:planks".equals(tagKey)) {
                members = Set.of("minecraft:oak_planks", "minecraft:spruce_planks", "minecraft:birch_planks");
            }
        }
        String best = "";
        int bestScore = Integer.MIN_VALUE;
        for (String m : members) {
            List<CompanionCraftingHelper.SimpleRecipe> recs = byOutput.get(m);
            if (recs == null || recs.isEmpty() || visiting.contains(m)) {
                continue;
            }
            List<CompanionCraftingHelper.SimpleRecipe> ranked =
                    CompanionCraftingHelper.rankCandidateRecipes(recs, combined, tagSets);
            int s = CompanionCraftingHelper.scoreRecipePreference(ranked.get(0), combined, tagSets);
            if (s > bestScore) {
                bestScore = s;
                best = m;
            }
        }
        return best;
    }

    private static int countKeyInMap(String key, Map<String, Integer> stock, Map<String, Set<String>> tagSets) {
        if (stock == null || stock.isEmpty()) {
            return 0;
        }
        if (key.startsWith("#") || key.startsWith("@alt:")) {
            int sum = 0;
            for (String m : tagSets.getOrDefault(key, Set.of())) {
                sum += stock.getOrDefault(m, 0);
            }
            return sum;
        }
        return stock.getOrDefault(key, 0);
    }

    private static int consumeKeyFromMap(
            String key,
            int needed,
            Map<String, Integer> stock,
            Map<String, Set<String>> tagSets,
            Map<String, Integer> accumulator
    ) {
        if (needed <= 0 || stock == null || stock.isEmpty()) {
            return 0;
        }
        int takenTotal = 0;
        if (key.startsWith("#") || key.startsWith("@alt:")) {
            int rem = needed;
            for (String m : tagSets.getOrDefault(key, Set.of())) {
                int have = stock.getOrDefault(m, 0);
                if (have > 0) {
                    int take = Math.min(have, rem);
                    stock.put(m, have - take);
                    accumulator.merge(m, take, Integer::sum);
                    takenTotal += take;
                    rem -= take;
                    if (rem <= 0) {
                        break;
                    }
                }
            }
            return takenTotal;
        }
        int have = stock.getOrDefault(key, 0);
        if (have > 0) {
            int take = Math.min(have, needed);
            stock.put(key, have - take);
            accumulator.merge(key, take, Integer::sum);
            takenTotal = take;
        }
        return takenTotal;
    }

    private static boolean isKeyAutocraftable(String key, Set<String> autocraftables, Map<String, Set<String>> tagSets) {
        if (autocraftables == null || autocraftables.isEmpty()) {
            return false;
        }
        if (key.startsWith("#") || key.startsWith("@alt:")) {
            for (String m : tagSets.getOrDefault(key, Set.of())) {
                if (autocraftables.contains(m)) {
                    return true;
                }
            }
            return false;
        }
        return autocraftables.contains(key);
    }

    private static Map<String, Integer> normalizeStockMap(Map<String, Integer> raw) {
        Map<String, Integer> out = new LinkedHashMap<>();
        if (raw != null) {
            for (Map.Entry<String, Integer> e : raw.entrySet()) {
                String k = CompanionCraftingHelper.normalizeItemId(e.getKey());
                int v = e.getValue() == null ? 0 : e.getValue();
                if (!k.isEmpty() && v > 0) {
                    out.merge(k, v, Integer::sum);
                }
            }
        }
        return out;
    }

    private static Map<String, Integer> snapshotCompanionInventory(CompanionInventory inv) {
        Map<String, Integer> available = new LinkedHashMap<>();
        if (inv == null) {
            return available;
        }
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack s = inv.getItem(i);
            if (!s.isEmpty()) {
                Identifier k = BuiltInRegistries.ITEM.getKey(s.getItem());
                if (k != null) {
                    available.merge(k.toString(), s.getCount(), Integer::sum);
                }
            }
        }
        return available;
    }

    private static Map<String, Integer> subtractStockMaps(Map<String, Integer> combined, Map<String, Integer> inv) {
        Map<String, Integer> out = new LinkedHashMap<>();
        if (combined == null) {
            return out;
        }
        for (Map.Entry<String, Integer> e : combined.entrySet()) {
            int rem = (e.getValue() == null ? 0 : e.getValue()) - inv.getOrDefault(e.getKey(), 0);
            if (rem > 0) {
                out.put(e.getKey(), rem);
            }
        }
        return out;
    }

    private static int countIngredientInStock(GroupedIngredient gi, Map<String, Integer> stock) {
        if (gi == null || stock == null || stock.isEmpty()) {
            return 0;
        }
        List<String> opts = (gi.items() == null || gi.items().isEmpty()) ? List.of(gi.key()) : gi.items();
        int total = 0;
        for (String opt : opts) {
            total += stock.getOrDefault(CompanionCraftingHelper.normalizeItemId(opt), 0);
        }
        return total;
    }

    private static boolean isIngredientAutocraftable(GroupedIngredient gi, Set<String> autocraftables) {
        if (gi == null || autocraftables == null || autocraftables.isEmpty()) {
            return false;
        }
        List<String> opts = (gi.items() == null || gi.items().isEmpty()) ? List.of(gi.key()) : gi.items();
        for (String opt : opts) {
            if (autocraftables.contains(CompanionCraftingHelper.normalizeItemId(opt))) {
                return true;
            }
        }
        return false;
    }

    private static boolean canSatisfyFromStock(Map<String, Integer> stock, List<GroupedIngredient> grouped) {
        if (stock == null || stock.isEmpty() || grouped == null || grouped.isEmpty()) {
            return false;
        }
        Map<String, Integer> available = new HashMap<>(stock);
        for (GroupedIngredient gi : grouped) {
            int need = gi.count();
            List<String> opts = (gi.items() == null || gi.items().isEmpty()) ? List.of(gi.key()) : gi.items();
            for (String opt : opts) {
                String norm = CompanionCraftingHelper.normalizeItemId(opt);
                int have = available.getOrDefault(norm, 0);
                if (have > 0) {
                    int take = Math.min(have, need);
                    available.put(norm, have - take);
                    need -= take;
                    if (need <= 0) {
                        break;
                    }
                }
            }
            if (need > 0) {
                return false;
            }
        }
        return true;
    }

    private static JsonObject mapToJson(Map<String, Integer> map) {
        JsonObject o = new JsonObject();
        if (map != null) {
            for (Map.Entry<String, Integer> e : map.entrySet()) {
                o.addProperty(e.getKey(), e.getValue());
            }
        }
        return o;
    }

    /**
     * Pure-Java JEI category/station catalyst resolver covering vanilla stations plus Create,
     * Mekanism, EnderIO, XenoFlux, AE2, Refined Storage 2, Immersive Engineering, and modded types.
     */
    public static String resolveJeiCatalyst(String typeId, String stationHint, boolean requiresTable) {
        String low = typeId == null ? "" : typeId.trim().toLowerCase(Locale.ROOT);
        if (low.equals("minecraft:crafting") || low.endsWith(":crafting")) {
            return "minecraft:crafting_table";
        }
        if (low.contains("smelting") && !low.contains("alloy")) return "minecraft:furnace";
        if (low.contains("blasting")) return "minecraft:blast_furnace";
        if (low.contains("smoking")) return "minecraft:smoker";
        if (low.contains("campfire")) return "minecraft:campfire";
        if (low.contains("stonecutting")) return "minecraft:stonecutter";
        if (low.contains("smithing")) return "minecraft:smithing_table";
        if (low.contains("brewing")) return "minecraft:brewing_stand";
        // Create
        if (low.equals("create:mixing") || low.equals("create:compacting")) return "create:mechanical_mixer";
        if (low.equals("create:pressing")) return "create:mechanical_press";
        if (low.equals("create:crushing")) return "create:crushing_wheel";
        if (low.equals("create:milling")) return "create:millstone";
        if (low.equals("create:cutting")) return "create:mechanical_saw";
        if (low.equals("create:filling")) return "create:spout";
        if (low.equals("create:mechanical_crafting")) return "create:mechanical_crafter";
        if (low.equals("create:deploying")) return "create:deployer";
        // XenoFlux
        if (low.contains("xenoflux") && low.contains("alloy")) return "xenoflux:alloy_foundry";
        if (low.contains("xenoflux") && low.contains("crucible")) return "xenoflux:crucible";
        // Mekanism
        if (low.equals("mekanism:metallurgic_infusing")) return "mekanism:metallurgic_infuser";
        if (low.equals("mekanism:enriching")) return "mekanism:enrichment_chamber";
        if (low.equals("mekanism:crushing")) return "mekanism:crusher";
        if (low.equals("mekanism:smelting")) return "mekanism:energized_smelter";
        // EnderIO
        if (low.contains("enderio") && low.contains("alloy")) return "enderio:alloy_smelter";
        if (low.contains("enderio") && low.contains("sag")) return "enderio:sag_mill";
        // AE2
        if (low.equals("ae2:inscriber")) return "ae2:inscriber";
        if (low.equals("ae2:charger")) return "ae2:charger";
        // Immersive Engineering
        if (low.contains("immersiveengineering") && low.contains("metal_press")) return "immersiveengineering:metal_press";
        if (low.contains("immersiveengineering") && low.contains("arc_furnace")) return "immersiveengineering:arc_furnace";

        if (stationHint != null && !stationHint.isBlank() && !"inventory_2x2".equals(stationHint) && !"inventory".equals(stationHint)) {
            return stationHint.contains(":") ? stationHint : ("minecraft:" + stationHint);
        }
        return low.isEmpty() ? "minecraft:crafting_table" : low;
    }

    /**
     * Pure-Java ingredient grouper that merges identical slot requirements into compact
     * {@code (key, count, tag, items)} entries (e.g., 8 slots of {@code #minecraft:planks}
     * become one entry with {@code count = 8}).
     */
    public static List<GroupedIngredient> groupIngredients(List<IngredientSlot> slots) {
        if (slots == null || slots.isEmpty()) {
            return List.of();
        }
        Map<String, GroupedMutable> map = new LinkedHashMap<>();
        for (IngredientSlot slot : slots) {
            if (slot == null) {
                continue;
            }
            String tag = slot.tag() == null ? "" : slot.tag().trim();
            List<String> items = slot.items() == null ? List.of() : slot.items();
            if (tag.isEmpty() && items.isEmpty()) {
                continue;
            }
            String key;
            String groupId;
            if (!tag.isEmpty()) {
                key = tag;
                groupId = "tag:" + tag;
            } else if (items.size() == 1) {
                key = items.get(0);
                groupId = "item:" + key;
            } else {
                key = items.get(0);
                groupId = "alt:" + String.join("|", items.subList(0, Math.min(4, items.size())));
            }
            GroupedMutable gm = map.computeIfAbsent(groupId, k -> new GroupedMutable(key, tag, items));
            gm.count++;
        }
        List<GroupedIngredient> out = new ArrayList<>(map.size());
        for (GroupedMutable gm : map.values()) {
            out.add(new GroupedIngredient(gm.key, gm.count, gm.tag, gm.items));
        }
        return out;
    }

    private static final class GroupedMutable {
        final String key;
        final String tag;
        final List<String> items;
        int count = 0;

        GroupedMutable(String key, String tag, List<String> items) {
            this.key = key;
            this.tag = tag;
            this.items = items;
        }
    }

    /**
     * Pure-Java relevance scorer for {@code companion.lookup_recipe} matching output IDs, recipe IDs,
     * and/or ingredient IDs/tags depending on {@code mode} ({@code "output"}, {@code "input"}, {@code "both"}).
     */
    public static int matchesRecipeQuery(
            String recipeId,
            List<OutputItem> outputs,
            List<GroupedIngredient> ingredients,
            String rawQuery,
            String rawMode
    ) {
        if (rawQuery == null || rawQuery.isBlank()) {
            return 0;
        }
        String q = rawQuery.trim().toLowerCase(Locale.ROOT);
        String qNorm = q.contains(":") || q.startsWith("#") ? q : ("minecraft:" + q);
        String mode = normalizeLookupMode(rawMode);
        int best = 0;

        if ("output".equals(mode) || "both".equals(mode)) {
            if (recipeId != null) {
                String rid = recipeId.toLowerCase(Locale.ROOT);
                if (rid.equals(q) || rid.equals(qNorm)) {
                    best = Math.max(best, 95);
                } else if (rid.endsWith(":" + q)) {
                    best = Math.max(best, 85);
                } else if (rid.contains(q)) {
                    best = Math.max(best, 40);
                }
            }
            if (outputs != null) {
                for (OutputItem oi : outputs) {
                    best = Math.max(best, scoreItemMatch(oi.item(), q, qNorm, 100));
                }
            }
        }

        if ("input".equals(mode) || "both".equals(mode)) {
            if (ingredients != null) {
                for (GroupedIngredient gi : ingredients) {
                    if (gi.tag() != null && !gi.tag().isEmpty()) {
                        String tl = gi.tag().toLowerCase(Locale.ROOT);
                        if (tl.equals(q) || tl.contains(q)) {
                            best = Math.max(best, tl.equals(q) ? 90 : 55);
                        }
                    }
                    best = Math.max(best, scoreItemMatch(gi.key(), q, qNorm, 85));
                    if (gi.items() != null) {
                        for (String item : gi.items()) {
                            best = Math.max(best, scoreItemMatch(item, q, qNorm, 80));
                        }
                    }
                }
            }
        }
        return best;
    }

    private static int scoreItemMatch(String itemId, String q, String qNorm, int exactScore) {
        if (itemId == null || itemId.isEmpty()) {
            return 0;
        }
        String low = itemId.toLowerCase(Locale.ROOT);
        if (low.equals(q) || low.equals(qNorm)) {
            return exactScore;
        }
        int colon = low.indexOf(':');
        String path = colon >= 0 ? low.substring(colon + 1) : low;
        if (path.equals(q)) {
            return exactScore - 5;
        }
        if (path.contains(q) || low.contains(q)) {
            return exactScore - 40;
        }
        return 0;
    }

    public static String normalizeLookupMode(String rawMode) {
        if (rawMode == null || rawMode.isBlank()) {
            return "output";
        }
        String m = rawMode.trim().toLowerCase(Locale.ROOT);
        if ("input".equals(m) || "uses".equals(m) || "ingredient".equals(m)) {
            return "input";
        }
        if ("both".equals(m) || "all".equals(m) || "any".equals(m)) {
            return "both";
        }
        return "output";
    }

    private static boolean canSatisfyDirectInventory(CompanionInventory inv, List<GroupedIngredient> grouped) {
        if (inv == null || grouped.isEmpty()) {
            return false;
        }
        Map<String, Integer> available = new HashMap<>();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack s = inv.getItem(i);
            if (!s.isEmpty()) {
                Identifier k = BuiltInRegistries.ITEM.getKey(s.getItem());
                if (k != null) {
                    available.merge(k.toString(), s.getCount(), Integer::sum);
                }
            }
        }
        for (GroupedIngredient gi : grouped) {
            int need = gi.count();
            List<String> opts = gi.items().isEmpty() ? List.of(gi.key()) : gi.items();
            for (String opt : opts) {
                int have = available.getOrDefault(opt, 0);
                if (have > 0) {
                    int take = Math.min(have, need);
                    available.put(opt, have - take);
                    need -= take;
                    if (need <= 0) {
                        break;
                    }
                }
            }
            if (need > 0) {
                return false;
            }
        }
        return true;
    }

    private static String inferStationFromType(String typeId, boolean requiresTable) {
        String low = typeId == null ? "" : typeId.toLowerCase(Locale.ROOT);
        if (low.contains("crafting")) {
            return requiresTable ? "minecraft:crafting_table" : "inventory_2x2";
        }
        if (low.contains("smelting")) return "minecraft:furnace";
        if (low.contains("blasting")) return "minecraft:blast_furnace";
        if (low.contains("smoking")) return "minecraft:smoker";
        if (low.contains("campfire")) return "minecraft:campfire";
        if (low.contains("stonecutting")) return "minecraft:stonecutter";
        if (low.contains("smithing")) return "minecraft:smithing_table";
        return typeId;
    }

    private static List<RecipeDisplay> safeDisplays(Recipe<?> recipe) {
        try {
            List<RecipeDisplay> list = recipe.display();
            return list != null ? list : List.of();
        } catch (Throwable ignored) {
            return List.of();
        }
    }

    private static void addSlotIngredient(SlotDisplay slot, List<IngredientSlot> out, ContextMap ctx) {
        if (slot == null) {
            return;
        }
        List<String> ids = new ArrayList<>();
        Set<String> tags = new LinkedHashSet<>();
        collectSlotDisplayItems(slot, ids, tags, ctx, 0);
        if (ids.isEmpty() && tags.isEmpty()) {
            return;
        }
        String primaryTag = tags.isEmpty() ? "" : tags.iterator().next();
        out.add(new IngredientSlot(primaryTag, dedupeLimited(ids, MAX_INGREDIENT_ITEMS_PREVIEW)));
    }

    private static void addIngredientObject(Ingredient ing, List<IngredientSlot> out, ContextMap ctx) {
        if (ing == null || ing.isEmpty()) {
            return;
        }
        List<String> ids = new ArrayList<>();
        Set<String> tags = new LinkedHashSet<>();
        if (!ing.isCustom()) {
            try {
                HolderSet<Item> vals = ing.getValues();
                if (vals != null) {
                    vals.unwrapKey().ifPresent(k -> tags.add("#" + k.location()));
                    vals.stream().limit(MAX_INGREDIENT_ITEMS_PREVIEW).forEach(h -> {
                        String id = resolveItemHolderId(h);
                        if (!id.isEmpty()) {
                            ids.add(id);
                        }
                    });
                }
            } catch (Throwable ignored) {
            }
        } else {
            try {
                ing.items().limit(MAX_INGREDIENT_ITEMS_PREVIEW).forEach(h -> {
                    String id = resolveItemHolderId(h);
                    if (!id.isEmpty()) {
                        ids.add(id);
                    }
                });
            } catch (Throwable ignored) {
            }
        }
        if (ids.isEmpty() && tags.isEmpty()) {
            try {
                collectSlotDisplayItems(ing.display(), ids, tags, ctx, 0);
            } catch (Throwable ignored) {
            }
        }
        if (!ids.isEmpty() || !tags.isEmpty()) {
            String primaryTag = tags.isEmpty() ? "" : tags.iterator().next();
            out.add(new IngredientSlot(primaryTag, dedupeLimited(ids, MAX_INGREDIENT_ITEMS_PREVIEW)));
        }
    }

    private static void extractOutputsFromSlot(SlotDisplay slot, List<OutputItem> outputs, ContextMap ctx) {
        if (slot == null) {
            return;
        }
        if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            addTemplateOutput(stackSlot.stack(), outputs);
            return;
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            String id = resolveItemHolderId(itemSlot.item());
            if (!id.isEmpty()) {
                outputs.add(new OutputItem(id, 1));
            }
            return;
        }
        if (slot instanceof SlotDisplay.Composite composite) {
            for (SlotDisplay sub : composite.contents()) {
                extractOutputsFromSlot(sub, outputs, ctx);
                if (!outputs.isEmpty()) {
                    return;
                }
            }
            return;
        }
        if (slot instanceof SlotDisplay.WithRemainder wr) {
            extractOutputsFromSlot(wr.input(), outputs, ctx);
            return;
        }
        if (slot instanceof SlotDisplay.OnlyWithComponent owc) {
            extractOutputsFromSlot(owc.source(), outputs, ctx);
            return;
        }
        if (ctx != null) {
            try {
                ItemStack first = slot.resolveForFirstStack(ctx);
                if (first != null && !first.isEmpty()) {
                    addStackOutput(first, outputs);
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static String extractFirstItemId(SlotDisplay slot, ContextMap ctx) {
        if (slot == null) {
            return "";
        }
        List<String> ids = new ArrayList<>();
        Set<String> tags = new LinkedHashSet<>();
        collectSlotDisplayItems(slot, ids, tags, ctx, 0);
        return ids.isEmpty() ? "" : ids.get(0);
    }

    private static void collectSlotDisplayItems(
            SlotDisplay slot, List<String> itemIds, Set<String> tags, ContextMap ctx, int depth) {
        if (slot == null || depth > MAX_DISPLAY_RECURSION || itemIds.size() >= MAX_INGREDIENT_ITEMS_PREVIEW) {
            return;
        }
        if (slot instanceof SlotDisplay.ItemSlotDisplay itemSlot) {
            String id = resolveItemHolderId(itemSlot.item());
            if (!id.isEmpty()) {
                itemIds.add(id);
            }
        } else if (slot instanceof SlotDisplay.ItemStackSlotDisplay stackSlot) {
            ItemStackTemplate tpl = stackSlot.stack();
            if (tpl != null) {
                String id = resolveItemHolderId(tpl.item());
                if (!id.isEmpty()) {
                    itemIds.add(id);
                }
            }
        } else if (slot instanceof SlotDisplay.TagSlotDisplay tagSlot) {
            HolderSet<Item> hs = tagSlot.tag();
            if (hs != null) {
                hs.unwrapKey().ifPresent(k -> tags.add("#" + k.location()));
                hs.stream().limit(MAX_INGREDIENT_ITEMS_PREVIEW - itemIds.size()).forEach(h -> {
                    String id = resolveItemHolderId(h);
                    if (!id.isEmpty()) {
                        itemIds.add(id);
                    }
                });
            }
        } else if (slot instanceof SlotDisplay.Composite comp) {
            for (SlotDisplay sub : comp.contents()) {
                collectSlotDisplayItems(sub, itemIds, tags, ctx, depth + 1);
                if (itemIds.size() >= MAX_INGREDIENT_ITEMS_PREVIEW) {
                    break;
                }
            }
        } else if (slot instanceof SlotDisplay.WithRemainder wr) {
            collectSlotDisplayItems(wr.input(), itemIds, tags, ctx, depth + 1);
        } else if (slot instanceof SlotDisplay.OnlyWithComponent owc) {
            collectSlotDisplayItems(owc.source(), itemIds, tags, ctx, depth + 1);
        } else if (ctx != null) {
            try {
                for (ItemStack s : slot.resolveForStacks(ctx)) {
                    if (s != null && !s.isEmpty()) {
                        Identifier k = BuiltInRegistries.ITEM.getKey(s.getItem());
                        if (k != null) {
                            itemIds.add(k.toString());
                        }
                    }
                    if (itemIds.size() >= MAX_INGREDIENT_ITEMS_PREVIEW) {
                        break;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static void extractModdedOutputsReflective(Recipe<?> recipe, List<OutputItem> outputs) {
        MethodHandle[] handles = OUTPUT_HANDLE_CACHE.computeIfAbsent(recipe.getClass(),
                cls -> lookupZeroArgHandles(cls, OUTPUT_METHOD_CANDIDATES));
        for (MethodHandle h : handles) {
            try {
                Object val = h.invoke(recipe);
                if (val instanceof ItemStack stack && !stack.isEmpty()) {
                    addStackOutput(stack, outputs);
                    return;
                }
                if (val instanceof ItemStackTemplate tpl) {
                    addTemplateOutput(tpl, outputs);
                    if (!outputs.isEmpty()) {
                        return;
                    }
                }
                if (val instanceof Collection<?> col) {
                    for (Object elem : col) {
                        if (elem instanceof ItemStack s && !s.isEmpty()) {
                            addStackOutput(s, outputs);
                        } else if (elem instanceof ItemStackTemplate t) {
                            addTemplateOutput(t, outputs);
                        } else if (elem != null) {
                            // Support Create ProcessingOutput-like wrappers exposing getStack() / stack().
                            extractWrappedStackOutput(elem, outputs);
                        }
                    }
                    if (!outputs.isEmpty()) {
                        return;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static void extractWrappedStackOutput(Object wrapper, List<OutputItem> outputs) {
        for (String mName : new String[]{"getStack", "stack", "getItemStack"}) {
            try {
                Method m = wrapper.getClass().getMethod(mName);
                if (m.getParameterCount() == 0) {
                    Object res = m.invoke(wrapper);
                    if (res instanceof ItemStack s && !s.isEmpty()) {
                        addStackOutput(s, outputs);
                        return;
                    }
                    if (res instanceof ItemStackTemplate t) {
                        addTemplateOutput(t, outputs);
                        return;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static void extractModdedInputsReflective(Recipe<?> recipe, List<IngredientSlot> out, ContextMap ctx) {
        MethodHandle[] handles = INPUT_HANDLE_CACHE.computeIfAbsent(recipe.getClass(),
                cls -> lookupZeroArgHandles(cls, INPUT_METHOD_CANDIDATES));
        for (MethodHandle h : handles) {
            try {
                Object val = h.invoke(recipe);
                if (val instanceof Ingredient ing) {
                    addIngredientObject(ing, out, ctx);
                    if (!out.isEmpty()) {
                        return;
                    }
                } else if (val instanceof Collection<?> col) {
                    for (Object elem : col) {
                        if (elem instanceof Ingredient ing) {
                            addIngredientObject(ing, out, ctx);
                        } else if (elem instanceof Optional<?> opt && opt.isPresent() && opt.get() instanceof Ingredient ing) {
                            addIngredientObject(ing, out, ctx);
                        }
                    }
                    if (!out.isEmpty()) {
                        return;
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static MethodHandle[] lookupZeroArgHandles(Class<?> cls, String[] candidates) {
        MethodHandles.Lookup lookup = MethodHandles.publicLookup();
        List<MethodHandle> found = null;
        for (String name : candidates) {
            try {
                Method m = cls.getMethod(name);
                if (m.getParameterCount() != 0) {
                    continue;
                }
                if (found == null) {
                    found = new ArrayList<>(2);
                }
                found.add(lookup.unreflect(m));
            } catch (ReflectiveOperationException ignored) {
            }
        }
        return found == null ? EMPTY_HANDLES : found.toArray(new MethodHandle[0]);
    }

    private static void addTemplateOutput(ItemStackTemplate tpl, List<OutputItem> outputs) {
        if (tpl == null) {
            return;
        }
        String id = resolveItemHolderId(tpl.item());
        if (!id.isEmpty() && !id.equals("minecraft:air")) {
            outputs.add(new OutputItem(id, Math.max(1, tpl.count())));
        }
    }

    private static void addStackOutput(ItemStack stack, List<OutputItem> outputs) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (key != null && !key.toString().equals("minecraft:air")) {
            outputs.add(new OutputItem(key.toString(), Math.max(1, stack.getCount())));
        }
    }

    private static String resolveRecipeTypeId(RecipeType<?> type) {
        if (type == null) {
            return "unknown";
        }
        try {
            Identifier k = BuiltInRegistries.RECIPE_TYPE.getKey(type);
            if (k != null) {
                return k.toString();
            }
        } catch (Throwable ignored) {
        }
        String s = type.toString();
        return s == null || s.isBlank() ? "unknown" : s.trim().toLowerCase(Locale.ROOT);
    }

    private static String resolveItemHolderId(Holder<Item> holder) {
        if (holder == null) {
            return "";
        }
        Optional<String> fromKey = holder.unwrapKey().map(rk -> rk.identifier().toString());
        if (fromKey.isPresent()) {
            return fromKey.get();
        }
        try {
            Identifier k = BuiltInRegistries.ITEM.getKey(holder.value());
            return k != null ? k.toString() : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static List<String> dedupeLimited(List<String> input, int limit) {
        Set<String> seen = new LinkedHashSet<>();
        for (String s : input) {
            if (s != null && !s.isBlank()) {
                seen.add(s);
                if (seen.size() >= limit) {
                    break;
                }
            }
        }
        return new ArrayList<>(seen);
    }

    private record ScoredRecipeJson(int score, String recipeId, String typeId, JsonObject json) {
    }

    private static int clamp(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static double round3(double v) {
        return Math.round(v * 1000.0) / 1000.0;
    }
}
