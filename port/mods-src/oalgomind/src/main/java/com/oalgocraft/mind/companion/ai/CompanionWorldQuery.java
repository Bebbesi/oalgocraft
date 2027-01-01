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
                    if (cat != BlockCategory.NONE) {
                        double dist = Math.sqrt(CompanionPathNavigator.distanceSq3D(cx, cy, cz, wx, y, wz));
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
        List<Entity> nearby = level.getEntities(companion, entBox, e -> e != null && e.isAlive() && !e.isRemoved());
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

                JsonObject ro = new JsonObject();
                ro.addProperty("recipeId", recipeId);
                ro.addProperty("type", typeId);
                ro.addProperty("station", station);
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
                    ingArr.add(gi.toJson());
                }
                ro.add("ingredients", ingArr);
                ro.addProperty("cookingTimeTicks", cookingTime);
                ro.addProperty("experience", round2(experience));

                if (inv != null && "minecraft:crafting".equals(typeId)) {
                    ro.addProperty("craftableByCompanion", canSatisfyDirectInventory(inv, grouped));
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
