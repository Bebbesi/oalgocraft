package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.entity.item.FallingBlockEntity;
import net.minecraft.world.entity.item.PrimedTnt;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CampfireBlock;
import net.minecraft.world.level.block.Fallable;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;

/**
 * Real-time environmental hazard detection for MC 26.4 (NeoForge 26.4.0.32-beta).
 * Provides both live ClientLevel scanning for RPCs / SurvivalReflexEngine / SafeMinerTask
 * and pure-logic static evaluation helpers usable from JUnit without booting Minecraft.
 */
public final class HazardAnalyzer {
    private static final HazardAnalyzer INSTANCE = new HazardAnalyzer();

    public static final int DEFAULT_RADIUS_X = 8;
    public static final int DEFAULT_RADIUS_Y = 6;
    public static final int DEFAULT_RADIUS_Z = 8;
    public static final int MAX_RADIUS_X = 16;
    public static final int MAX_RADIUS_Y = 10;
    public static final int MAX_RADIUS_Z = 16;
    public static final int OVERHEAD_CHECK_DEPTH = 3;
    public static final int UNDERFOOT_CHECK_DEPTH = 16;
    public static final int DROP_HAZARD_THRESHOLD = 4;
    public static final int VOID_DROP_THRESHOLD = 10;

    private static final Set<String> BLOCKING_BREAK_CODES = Set.of(
            "IN_LAVA",
            "LAVA_ADJACENT",
            "LAVA_ABOVE",
            "LAVA_BELOW",
            "LAVA_PROXIMITY",
            "WATER_BREACH",
            "WATER_ABOVE",
            "OVERHEAD_GRAVEL",
            "OVERHEAD_SAND",
            "OVERHEAD_ANVIL",
            "OVERHEAD_FALLING_BLOCK",
            "OVERHEAD_FALLING_FLUID",
            "DRIPSTONE_ABOVE",
            "VOID_BELOW",
            "CLIFF_DROP",
            "UNDERFOOT_DROP",
            "PRIMED_TNT",
            "CREEPER_FUSE",
            "EXPLOSIVE_ENTITY"
    );

    public record HazardFlag(
            String code,
            String severity,
            String detail,
            int x,
            int y,
            int z
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("code", code != null ? code : "");
            o.addProperty("severity", severity != null ? severity : "LOW");
            o.addProperty("detail", detail != null ? detail : "");
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            return o;
        }
    }

    public record HazardReport(
            boolean safeToBreak,
            int riskScore,
            String riskLevel,
            List<String> reasons,
            List<HazardFlag> flags,
            String recommendation
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("safeToBreak", safeToBreak);
            o.addProperty("riskScore", riskScore);
            o.addProperty("riskLevel", riskLevel != null ? riskLevel : "SAFE");
            o.addProperty("recommendation", recommendation != null ? recommendation : "");
            JsonArray rArr = new JsonArray();
            if (reasons != null) {
                for (String r : reasons) {
                    rArr.add(r);
                }
            }
            o.add("reasons", rArr);
            JsonArray fArr = new JsonArray();
            if (flags != null) {
                for (HazardFlag f : flags) {
                    fArr.add(f.toJson());
                }
            }
            o.add("flags", fArr);
            return o;
        }
    }

    public HazardAnalyzer() {
    }

    public static HazardAnalyzer get() {
        return INSTANCE;
    }

    public static void registerAll() {
        INSTANCE.register();
    }

    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(HazardAnalyzer.class, this);
        ctx.registerRpc("hazard.scan", this::handleScanRpc);
        ctx.registerRpc("hazard.check_block", this::handleCheckBlockRpc);
    }

    private JsonObject handleScanRpc(JsonObject params) {
        int baseRadius = JsonUtil.getInt(params, "radius", -1);
        int rx = JsonUtil.getInt(params, "rx", baseRadius > 0 ? baseRadius : DEFAULT_RADIUS_X);
        int ry = JsonUtil.getInt(params, "ry", baseRadius > 0 ? Math.min(baseRadius, MAX_RADIUS_Y) : DEFAULT_RADIUS_Y);
        int rz = JsonUtil.getInt(params, "rz", baseRadius > 0 ? baseRadius : DEFAULT_RADIUS_Z);
        int maxHazards = clamp(JsonUtil.getInt(params, "maxHazards", 64), 1, 256);
        boolean includeDarkZones = JsonUtil.getBool(params, "includeDarkZones", true);
        return scanArea(rx, ry, rz, maxHazards, includeDarkZones);
    }

    private JsonObject handleCheckBlockRpc(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return JsonUtil.err("MISSING_PARAMS", "hazard.check_block requires integer x, y, z");
        }
        int x = JsonUtil.getInt(params, "x", Integer.MIN_VALUE);
        int y = JsonUtil.getInt(params, "y", Integer.MIN_VALUE);
        int z = JsonUtil.getInt(params, "z", Integer.MIN_VALUE);
        if (x == Integer.MIN_VALUE || y == Integer.MIN_VALUE || z == Integer.MIN_VALUE) {
            return JsonUtil.err("INVALID_PARAMS", "Invalid block coordinates");
        }
        return checkBlockJson(x, y, z);
    }

    // -------------------------------------------------------------------------
    // Pure-logic static helpers (safe to invoke in JUnit without Minecraft)
    // -------------------------------------------------------------------------

    public static int computeRiskScore(Collection<String> hazardCodes) {
        if (hazardCodes == null || hazardCodes.isEmpty()) {
            return 0;
        }
        int total = 0;
        for (String raw : hazardCodes) {
            if (raw == null || raw.isBlank()) {
                continue;
            }
            total += riskWeight(raw.trim().toUpperCase(Locale.ROOT));
        }
        return Math.min(100, total);
    }

    public static int riskWeight(String code) {
        if (code == null) {
            return 0;
        }
        return switch (code.toUpperCase(Locale.ROOT)) {
            case "IN_LAVA", "PRIMED_TNT" -> 95;
            case "CREEPER_FUSE", "LAVA_ABOVE" -> 90;
            case "VOID_BELOW", "LAVA_BELOW", "EXPLOSIVE_ENTITY" -> 85;
            case "LAVA_ADJACENT" -> 80;
            case "SUFFOCATION_RISK", "OVERHEAD_ANVIL" -> 75;
            case "DROWNING_RISK", "OVERHEAD_FALLING_FLUID" -> 70;
            case "OVERHEAD_GRAVEL", "OVERHEAD_SAND", "OVERHEAD_FALLING_BLOCK" -> 60;
            case "DRIPSTONE_ABOVE", "WATER_ABOVE" -> 55;
            case "WATER_BREACH", "CLIFF_DROP" -> 50;
            case "UNDERFOOT_DROP", "LAVA_PROXIMITY" -> 45;
            case "FIRE_ADJACENT", "WITHER_ROSE_ADJACENT" -> 40;
            case "FREEZING_RISK" -> 35;
            case "MAGMA_ADJACENT", "POWDER_SNOW_ADJACENT" -> 30;
            case "CAMPFIRE_ADJACENT", "CACTUS_ADJACENT", "PORTAL_ADJACENT" -> 25;
            case "SWEET_BERRY_ADJACENT" -> 15;
            case "DARK_ZONE" -> 10;
            default -> 15;
        };
    }

    public static String riskLevelForScore(int score) {
        if (score >= 80) {
            return "CRITICAL";
        }
        if (score >= 50) {
            return "HIGH";
        }
        if (score >= 25) {
            return "MEDIUM";
        }
        if (score > 0) {
            return "LOW";
        }
        return "SAFE";
    }

    public static String severityForCode(String code) {
        int w = riskWeight(code);
        if (w >= 80) {
            return "CRITICAL";
        }
        if (w >= 50) {
            return "HIGH";
        }
        if (w >= 25) {
            return "MEDIUM";
        }
        return "LOW";
    }

    public static String normalizeBlockId(String rawId) {
        if (rawId == null || rawId.isBlank()) {
            return "";
        }
        String lower = rawId.trim().toLowerCase(Locale.ROOT);
        int bracket = lower.indexOf('[');
        if (bracket >= 0) {
            lower = lower.substring(0, bracket);
        }
        return lower;
    }

    private static String blockPath(String rawId) {
        String id = normalizeBlockId(rawId);
        int colon = id.indexOf(':');
        return colon >= 0 ? id.substring(colon + 1) : id;
    }

    public static boolean isLavaId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("lava") || path.equals("flowing_lava") || path.equals("lava_cauldron");
    }

    public static boolean isWaterId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("water") || path.equals("flowing_water") || path.equals("bubble_column");
    }

    public static boolean isGravelId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("gravel") || path.equals("suspicious_gravel");
    }

    public static boolean isSandId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("sand") || path.equals("red_sand") || path.equals("suspicious_sand");
    }

    public static boolean isAnvilId(String rawId) {
        String path = blockPath(rawId);
        return path.equals("anvil") || path.equals("chipped_anvil") || path.equals("damaged_anvil");
    }

    public static boolean isFallingBlockId(String rawId) {
        String path = blockPath(rawId);
        return isGravelId(path)
                || isSandId(path)
                || isAnvilId(path)
                || path.endsWith("_concrete_powder")
                || path.equals("dragon_egg");
    }

    public static HazardReport evaluateBreakRisk(
            String targetBlockId,
            List<String> adjacentFaceIds,
            List<String> overheadIds,
            int dropDepthBelow,
            boolean fluidBelowIsLava,
            int blockLight
    ) {
        return evaluateBreakRisk(targetBlockId, adjacentFaceIds, overheadIds,
                false, dropDepthBelow, fluidBelowIsLava, blockLight);
    }

    public static HazardReport evaluateBreakRisk(
            String targetBlockId,
            List<String> adjacentFaceIds,
            List<String> overheadIds,
            boolean overheadFallingFluid,
            int dropDepthBelow,
            boolean fluidBelowIsLava,
            int blockLight
    ) {
        Set<String> reasonSet = new LinkedHashSet<>();
        List<HazardFlag> flags = new ArrayList<>();

        String targetPath = blockPath(targetBlockId);
        if (isLavaId(targetPath)) {
            addReason(reasonSet, flags, "IN_LAVA", "Target block is lava: " + targetBlockId, 0, 0, 0);
        }

        if (adjacentFaceIds != null) {
            for (int i = 0; i < adjacentFaceIds.size(); i++) {
                String id = adjacentFaceIds.get(i);
                String path = blockPath(id);
                if (path.isEmpty() || path.equals("air") || path.equals("cave_air") || path.equals("void_air")) {
                    continue;
                }
                if (isLavaId(path)) {
                    addReason(reasonSet, flags, "LAVA_ADJACENT", "Adjacent lava block: " + id, 0, 0, 0);
                } else if (isWaterId(path)) {
                    addReason(reasonSet, flags, "WATER_BREACH", "Adjacent water block: " + id, 0, 0, 0);
                } else if (path.equals("fire") || path.equals("soul_fire")) {
                    addReason(reasonSet, flags, "FIRE_ADJACENT", "Adjacent fire: " + id, 0, 0, 0);
                } else if (path.equals("magma_block")) {
                    addReason(reasonSet, flags, "MAGMA_ADJACENT", "Adjacent magma block", 0, 0, 0);
                } else if (path.equals("cactus")) {
                    addReason(reasonSet, flags, "CACTUS_ADJACENT", "Adjacent cactus", 0, 0, 0);
                } else if (path.equals("powder_snow")) {
                    addReason(reasonSet, flags, "POWDER_SNOW_ADJACENT", "Adjacent powder snow", 0, 0, 0);
                } else if (path.equals("wither_rose")) {
                    addReason(reasonSet, flags, "WITHER_ROSE_ADJACENT", "Adjacent wither rose", 0, 0, 0);
                } else if (path.equals("campfire") || path.equals("soul_campfire")) {
                    addReason(reasonSet, flags, "CAMPFIRE_ADJACENT", "Adjacent campfire: " + id, 0, 0, 0);
                } else if (path.equals("sweet_berry_bush")) {
                    addReason(reasonSet, flags, "SWEET_BERRY_ADJACENT", "Adjacent sweet berry bush", 0, 0, 0);
                } else if (path.equals("nether_portal") || path.equals("end_portal")) {
                    addReason(reasonSet, flags, "PORTAL_ADJACENT", "Adjacent portal: " + id, 0, 0, 0);
                }
            }
        }

        if (overheadFallingFluid) {
            addReason(reasonSet, flags, "OVERHEAD_FALLING_FLUID", "Falling fluid detected overhead", 0, 1, 0);
        }

        if (overheadIds != null) {
            for (int i = 0; i < overheadIds.size(); i++) {
                String id = overheadIds.get(i);
                String path = blockPath(id);
                if (path.isEmpty() || path.equals("air") || path.equals("cave_air") || path.equals("void_air")) {
                    continue;
                }
                int dy = i + 1;
                if (isLavaId(path)) {
                    addReason(reasonSet, flags, "LAVA_ABOVE", "Lava " + dy + " block(s) above", 0, dy, 0);
                } else if (isWaterId(path)) {
                    addReason(reasonSet, flags, "WATER_ABOVE", "Water " + dy + " block(s) above", 0, dy, 0);
                } else if (isGravelId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_GRAVEL", "Gravel " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isSandId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_SAND", "Sand " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isAnvilId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_ANVIL", "Anvil " + dy + " block(s) above: " + id, 0, dy, 0);
                } else if (isFallingBlockId(path)) {
                    addReason(reasonSet, flags, "OVERHEAD_FALLING_BLOCK", "Falling block " + dy + " above: " + id, 0, dy, 0);
                } else if (path.equals("pointed_dripstone")) {
                    addReason(reasonSet, flags, "DRIPSTONE_ABOVE", "Pointed dripstone " + dy + " above", 0, dy, 0);
                }
            }
        }

        if (dropDepthBelow >= DROP_HAZARD_THRESHOLD) {
            if (fluidBelowIsLava || dropDepthBelow >= VOID_DROP_THRESHOLD) {
                addReason(reasonSet, flags, "VOID_BELOW",
                        (fluidBelowIsLava ? "Drop into lava (" : "Deep void/cave drop (")
                                + dropDepthBelow + " blocks)",
                        0, -dropDepthBelow, 0);
            } else {
                addReason(reasonSet, flags, "CLIFF_DROP",
                        "Open drop below (" + dropDepthBelow + " blocks)",
                        0, -dropDepthBelow, 0);
            }
        } else if (fluidBelowIsLava) {
            addReason(reasonSet, flags, "LAVA_BELOW",
                    "Lava below floor (" + dropDepthBelow + " air block(s))",
                    0, -Math.max(1, dropDepthBelow + 1), 0);
        }

        if (blockLight <= 0) {
            addReason(reasonSet, flags, "DARK_ZONE", "Unlit block light (" + blockLight + ")", 0, 0, 0);
        }

        List<String> reasons = List.copyOf(reasonSet);
        int score = computeRiskScore(reasons);
        boolean blocking = false;
        for (String code : reasons) {
            if (BLOCKING_BREAK_CODES.contains(code)) {
                blocking = true;
                break;
            }
        }
        boolean safeToBreak = !blocking && score < 50;
        String level = riskLevelForScore(score);
        String recommendation = recommendAction(reasons, safeToBreak);
        return new HazardReport(safeToBreak, score, level, reasons, List.copyOf(flags), recommendation);
    }

    private static String recommendAction(List<String> reasons, boolean safeToBreak) {
        if (safeToBreak) {
            return reasons.contains("DARK_ZONE") ? "SAFE_PLACE_TORCH" : "SAFE_TO_BREAK";
        }
        if (reasons.contains("LAVA_ABOVE") || reasons.contains("LAVA_ADJACENT")
                || reasons.contains("LAVA_BELOW") || reasons.contains("IN_LAVA")) {
            return "SEAL_LAVA_FIRST";
        }
        if (reasons.contains("OVERHEAD_GRAVEL") || reasons.contains("OVERHEAD_SAND")
                || reasons.contains("OVERHEAD_ANVIL") || reasons.contains("OVERHEAD_FALLING_BLOCK")
                || reasons.contains("DRIPSTONE_ABOVE")) {
            return "SUPPORT_OR_CLEAR_OVERHEAD";
        }
        if (reasons.contains("OVERHEAD_FALLING_FLUID") || reasons.contains("WATER_ABOVE")
                || reasons.contains("WATER_BREACH")) {
            return "PLUG_FLUID_SOURCE";
        }
        if (reasons.contains("VOID_BELOW") || reasons.contains("CLIFF_DROP") || reasons.contains("UNDERFOOT_DROP")) {
            return "ABORT_OR_BRIDGE_FLOOR";
        }
        return "ABORT_UNSAFE";
    }

    private static void addReason(Set<String> reasons, List<HazardFlag> flags,
                                  String code, String detail, int x, int y, int z) {
        reasons.add(code);
        flags.add(new HazardFlag(code, severityForCode(code), detail, x, y, z));
    }

    // -------------------------------------------------------------------------
    // Live MC 26.4 inspection
    // -------------------------------------------------------------------------

    @SuppressWarnings("deprecation")
    public HazardReport checkBlock(ClientLevel level, BlockPos pos) {
        if (level == null || pos == null || !level.isInWorldBounds(pos) || !level.isLoaded(pos)) {
            return new HazardReport(false, 50, "HIGH",
                    List.of("UNLOADED_CHUNK"),
                    List.of(new HazardFlag("UNLOADED_CHUNK", "HIGH", "Block outside loaded bounds",
                            pos != null ? pos.getX() : 0, pos != null ? pos.getY() : 0, pos != null ? pos.getZ() : 0)),
                    "WAIT_FOR_CHUNK");
        }

        BlockState targetState = level.getBlockState(pos);
        String targetId = blockId(targetState);
        Set<String> reasonSet = new LinkedHashSet<>();
        List<HazardFlag> flags = new ArrayList<>();

        if (isLavaState(targetState)) {
            addReason(reasonSet, flags, "IN_LAVA", "Target block is lava: " + targetId,
                    pos.getX(), pos.getY(), pos.getZ());
        }

        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (Direction dir : Direction.values()) {
            cursor.set(pos.getX() + dir.getStepX(), pos.getY() + dir.getStepY(), pos.getZ() + dir.getStepZ());
            if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
                continue;
            }
            BlockState adj = level.getBlockState(cursor);
            String adjCode = classifyAdjacentHazardCode(adj);
            if (adjCode != null) {
                addReason(reasonSet, flags, adjCode,
                        dir.getName() + ": " + blockId(adj),
                        cursor.getX(), cursor.getY(), cursor.getZ());
            }
        }

        int maxY = level.getMaxY();
        for (int dy = 1; dy <= OVERHEAD_CHECK_DEPTH; dy++) {
            int y = pos.getY() + dy;
            if (y > maxY) {
                break;
            }
            cursor.set(pos.getX(), y, pos.getZ());
            if (!level.isLoaded(cursor)) {
                break;
            }
            BlockState above = level.getBlockState(cursor);
            FluidState aboveFluid = above.getFluidState();
            if (!aboveFluid.isEmpty()) {
                if (aboveFluid.is(FluidTags.LAVA)) {
                    addReason(reasonSet, flags, "LAVA_ABOVE", "Lava " + dy + " above",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                } else if (aboveFluid.is(FluidTags.WATER)) {
                    addReason(reasonSet, flags, "WATER_ABOVE", "Water " + dy + " above",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                }
                if (aboveFluid.isFalling()) {
                    addReason(reasonSet, flags, "OVERHEAD_FALLING_FLUID",
                            "Falling fluid " + dy + " above: " + blockId(above),
                            cursor.getX(), cursor.getY(), cursor.getZ());
                }
            }
            String fallCode = classifyOverheadFallingBlock(above);
            if (fallCode != null) {
                addReason(reasonSet, flags, fallCode,
                        blockId(above) + " " + dy + " block(s) above",
                        cursor.getX(), cursor.getY(), cursor.getZ());
            }
            if (dy == 1 && !above.isAir() && aboveFluid.isEmpty() && fallCode == null) {
                // Keep checking up to OVERHEAD_CHECK_DEPTH for gravel stacked over stone? No,
                // once a solid non-falling support block sits directly above, blocks higher won't fall immediately.
                if (isSolidSupport(level, cursor, above)) {
                    break;
                }
            }
        }

        int minY = level.getMinY();
        int dropAir = 0;
        boolean fluidBelowIsLava = false;
        boolean hitVoidBottom = false;
        for (int dy = 1; dy <= UNDERFOOT_CHECK_DEPTH; dy++) {
            int y = pos.getY() - dy;
            if (y < minY) {
                hitVoidBottom = true;
                dropAir += (UNDERFOOT_CHECK_DEPTH - dy + 1);
                break;
            }
            cursor.set(pos.getX(), y, pos.getZ());
            if (!level.isLoaded(cursor)) {
                break;
            }
            BlockState below = level.getBlockState(cursor);
            FluidState belowFluid = below.getFluidState();
            if (belowFluid.is(FluidTags.LAVA) || isLavaState(below)) {
                fluidBelowIsLava = true;
                if (dy == 1 || dropAir >= 1) {
                    break;
                }
            }
            if (isSolidSupport(level, cursor, below) || belowFluid.is(FluidTags.WATER)) {
                break;
            }
            dropAir++;
        }

        if (dropAir >= DROP_HAZARD_THRESHOLD || hitVoidBottom) {
            if (fluidBelowIsLava || hitVoidBottom || dropAir >= VOID_DROP_THRESHOLD) {
                addReason(reasonSet, flags, "VOID_BELOW",
                        hitVoidBottom ? "Drop into void below world minY"
                                : (fluidBelowIsLava ? "Drop into lava (" + dropAir + " air blocks)"
                                : "Deep cave/void drop (" + dropAir + " blocks)"),
                        pos.getX(), Math.max(minY, pos.getY() - dropAir), pos.getZ());
            } else {
                addReason(reasonSet, flags, "CLIFF_DROP",
                        "Cliff/cave drop (" + dropAir + " air blocks below)",
                        pos.getX(), pos.getY() - dropAir, pos.getZ());
            }
        } else if (fluidBelowIsLava) {
            addReason(reasonSet, flags, "LAVA_BELOW",
                    "Lava below block (" + dropAir + " air block(s))",
                    pos.getX(), pos.getY() - Math.max(1, dropAir + 1), pos.getZ());
        }

        int blockLight = level.getBrightness(LightLayer.BLOCK, pos);
        if (blockLight <= 0) {
            addReason(reasonSet, flags, "DARK_ZONE", "Block light is 0", pos.getX(), pos.getY(), pos.getZ());
        }

        List<String> reasons = List.copyOf(reasonSet);
        int score = computeRiskScore(reasons);
        boolean blocking = false;
        for (String code : reasons) {
            if (BLOCKING_BREAK_CODES.contains(code)) {
                blocking = true;
                break;
            }
        }
        boolean safe = !blocking && score < 50;
        return new HazardReport(safe, score, riskLevelForScore(score), reasons, List.copyOf(flags),
                recommendAction(reasons, safe));
    }

    public JsonObject checkBlockJson(int x, int y, int z) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }
            BlockPos pos = new BlockPos(x, y, z);
            BlockState state = level.isInWorldBounds(pos) && level.isLoaded(pos) ? level.getBlockState(pos) : null;
            HazardReport report = checkBlock(level, pos);
            JsonObject out = JsonUtil.ok();
            out.addProperty("x", x);
            out.addProperty("y", y);
            out.addProperty("z", z);
            out.addProperty("blockId", state != null ? blockId(state) : "");
            out.addProperty("blockLight", state != null ? level.getBrightness(LightLayer.BLOCK, pos) : -1);
            out.addProperty("skyLight", state != null ? level.getBrightness(LightLayer.SKY, pos) : -1);
            out.add("report", report.toJson());
            // Flatten convenience fields for callers checking top-level safeToBreak / riskScore
            out.addProperty("safeToBreak", report.safeToBreak());
            out.addProperty("riskScore", report.riskScore());
            out.addProperty("riskLevel", report.riskLevel());
            return out;
        });
    }

    @SuppressWarnings("deprecation")
    public JsonObject scanArea(int radiusX, int radiusY, int radiusZ, int maxHazards, boolean includeDarkZones) {
        Minecraft mc = safeMinecraft();
        if (mc == null) {
            return JsonUtil.err("NO_CLIENT", "Minecraft client instance unavailable");
        }
        int rx = clamp(radiusX, 1, MAX_RADIUS_X);
        int ry = clamp(radiusY, 1, MAX_RADIUS_Y);
        int rz = clamp(radiusZ, 1, MAX_RADIUS_Z);
        int cap = clamp(maxHazards, 1, 256);

        return runOnMainThread(mc, () -> {
            ClientLevel level = mc.level;
            LocalPlayer player = mc.player;
            if (level == null || player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player is not currently in a world");
            }

            BlockPos feet = player.blockPosition();
            BlockPos head = feet.above();
            int minY = level.getMinY();
            int maxY = level.getMaxY();

            Set<String> overallReasons = new LinkedHashSet<>();
            List<HazardFlag> immediateFlags = new ArrayList<>();
            Map<String, Integer> countsByType = new LinkedHashMap<>();
            List<RankedHazard> found = new ArrayList<>();
            List<int[]> darkZoneSamples = new ArrayList<>();
            int darkZoneCount = 0;

            // Player self-state hazards
            if (player.isInLava()) {
                addReason(overallReasons, immediateFlags, "IN_LAVA", "Player is inside lava",
                        feet.getX(), feet.getY(), feet.getZ());
                increment(countsByType, "IN_LAVA");
            }
            if (player.isOnFire()) {
                addReason(overallReasons, immediateFlags, "FIRE_ADJACENT", "Player is burning",
                        feet.getX(), feet.getY(), feet.getZ());
                increment(countsByType, "FIRE_ADJACENT");
            }
            if (player.isFreezing()) {
                addReason(overallReasons, immediateFlags, "FREEZING_RISK", "Player is freezing in powder snow",
                        feet.getX(), feet.getY(), feet.getZ());
                increment(countsByType, "FREEZING_RISK");
            }
            boolean inWaterHead = player.isEyeInFluid(FluidTags.WATER) || player.isUnderWater();
            int air = player.getAirSupply();
            int maxAir = Math.max(1, player.getMaxAirSupply());
            if (inWaterHead && air < Math.min(120, maxAir / 2)) {
                addReason(overallReasons, immediateFlags, "DROWNING_RISK",
                        "Underwater with air " + air + "/" + maxAir,
                        head.getX(), head.getY(), head.getZ());
                increment(countsByType, "DROWNING_RISK");
            }
            if (level.isInWorldBounds(head) && level.isLoaded(head)) {
                BlockState headState = level.getBlockState(head);
                if (headState.isSuffocating(level, head) || headState.is(BlockTags.CAUSES_SUFFOCATION)) {
                    addReason(overallReasons, immediateFlags, "SUFFOCATION_RISK",
                            "Head inside suffocating block: " + blockId(headState),
                            head.getX(), head.getY(), head.getZ());
                    increment(countsByType, "SUFFOCATION_RISK");
                }
            }

            // 6-face adjacency around player feet & head
            BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
            for (BlockPos body : new BlockPos[]{feet, head}) {
                for (Direction dir : Direction.values()) {
                    cursor.set(body.getX() + dir.getStepX(), body.getY() + dir.getStepY(), body.getZ() + dir.getStepZ());
                    if (!level.isInWorldBounds(cursor) || !level.isLoaded(cursor)) {
                        continue;
                    }
                    String code = classifyAdjacentHazardCode(level.getBlockState(cursor));
                    if (code != null && !code.equals("WATER_BREACH")) {
                        addReason(overallReasons, immediateFlags, code,
                                dir.getName() + " of player: " + blockId(level.getBlockState(cursor)),
                                cursor.getX(), cursor.getY(), cursor.getZ());
                    }
                }
            }

            // Overhead falling blocks & falling fluids directly above player head
            for (int dy = 1; dy <= 6; dy++) {
                int y = head.getY() + dy;
                if (y > maxY) {
                    break;
                }
                cursor.set(head.getX(), y, head.getZ());
                if (!level.isLoaded(cursor)) {
                    break;
                }
                BlockState above = level.getBlockState(cursor);
                FluidState aboveFluid = above.getFluidState();
                if (aboveFluid.isFalling() || aboveFluid.is(FluidTags.LAVA)) {
                    String c = aboveFluid.is(FluidTags.LAVA) ? "LAVA_ABOVE" : "OVERHEAD_FALLING_FLUID";
                    addReason(overallReasons, immediateFlags, c,
                            blockId(above) + " " + dy + " above head",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                    increment(countsByType, c);
                }
                String fallCode = classifyOverheadFallingBlock(above);
                if (fallCode != null) {
                    addReason(overallReasons, immediateFlags, fallCode,
                            blockId(above) + " " + dy + " above head",
                            cursor.getX(), cursor.getY(), cursor.getZ());
                    increment(countsByType, fallCode);
                }
                if (dy == 1 && isSolidSupport(level, cursor, above) && fallCode == null && aboveFluid.isEmpty()) {
                    break;
                }
            }

            // Underfoot drop directly below player
            int dropUnderFeet = measureDropAirBelow(level, feet, UNDERFOOT_CHECK_DEPTH);
            if (dropUnderFeet >= DROP_HAZARD_THRESHOLD) {
                String c = dropUnderFeet >= VOID_DROP_THRESHOLD ? "VOID_BELOW" : "CLIFF_DROP";
                addReason(overallReasons, immediateFlags, c,
                        dropUnderFeet + " air blocks under player feet",
                        feet.getX(), Math.max(minY, feet.getY() - dropUnderFeet), feet.getZ());
                increment(countsByType, c);
            }

            // Area voxel scan
            double px = feet.getX() + 0.5;
            double py = feet.getY() + 0.5;
            double pz = feet.getZ() + 0.5;
            int yStart = Math.max(minY, feet.getY() - ry);
            int yEnd = Math.min(maxY, feet.getY() + ry);

            for (int x = feet.getX() - rx; x <= feet.getX() + rx; x++) {
                for (int z = feet.getZ() - rz; z <= feet.getZ() + rz; z++) {
                    for (int y = yStart; y <= yEnd; y++) {
                        cursor.set(x, y, z);
                        if (!level.isLoaded(cursor)) {
                            continue;
                        }
                        BlockState st = level.getBlockState(cursor);
                        if (st.isAir()) {
                            if (includeDarkZones && y > minY) {
                                int bl = level.getBrightness(LightLayer.BLOCK, cursor);
                                if (bl <= 0) {
                                    BlockPos belowPos = cursor.below();
                                    BlockState floor = level.getBlockState(belowPos);
                                    if (isSolidSupport(level, belowPos, floor) && !isHazardBlock(floor)) {
                                        darkZoneCount++;
                                        if (darkZoneSamples.size() < 24) {
                                            darkZoneSamples.add(new int[]{x, y, z});
                                        }
                                    }
                                }
                            }
                            continue;
                        }

                        String hazCode = classifyAreaHazard(st);
                        if (hazCode != null) {
                            double dist = Math.sqrt(sq(x + 0.5 - px) + sq(y + 0.5 - py) + sq(z + 0.5 - pz));
                            increment(countsByType, hazCode);
                            if (dist <= 4.0 && hazCode.equals("LAVA_PROXIMITY")) {
                                overallReasons.add("LAVA_PROXIMITY");
                            }
                            found.add(new RankedHazard(
                                    hazCode,
                                    severityForCode(hazCode),
                                    blockId(st),
                                    x, y, z,
                                    round2(dist)
                            ));
                        }
                    }
                }
            }

            if (darkZoneCount > 0 && includeDarkZones) {
                overallReasons.add("DARK_ZONE");
                countsByType.put("DARK_ZONE", darkZoneCount);
            }

            // Explosive & falling entities in surrounding zone
            double entityScanRadius = Math.max(Math.max(rx, rz), 12) + 8.0;
            JsonArray explosiveEntities = new JsonArray();
            for (Entity entity : level.entitiesForRendering()) {
                if (entity == null || entity == player || entity.isRemoved()) {
                    continue;
                }
                double dx = entity.getX() - player.getX();
                double dy = entity.getY() - player.getY();
                double dz = entity.getZ() - player.getZ();
                double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
                if (dist > entityScanRadius) {
                    continue;
                }

                if (entity instanceof PrimedTnt tnt) {
                    JsonObject eo = baseEntityHazardJson(entity, "PRIMED_TNT", dist);
                    eo.addProperty("fuseTicks", tnt.getFuse());
                    explosiveEntities.add(eo);
                    increment(countsByType, "PRIMED_TNT");
                    addReason(overallReasons, immediateFlags, "PRIMED_TNT",
                            "Primed TNT fuse=" + tnt.getFuse() + " dist=" + round2(dist),
                            tnt.blockPosition().getX(), tnt.blockPosition().getY(), tnt.blockPosition().getZ());
                } else if (entity instanceof Creeper creeper) {
                    float swell = creeper.getSwelling(1.0f);
                    boolean fusing = creeper.getSwellDir() > 0 || creeper.isIgnited() || swell > 0.05f;
                    if (fusing) {
                        JsonObject eo = baseEntityHazardJson(entity, "CREEPER_FUSE", dist);
                        eo.addProperty("swelling", round2(swell));
                        eo.addProperty("powered", creeper.isPowered());
                        explosiveEntities.add(eo);
                        increment(countsByType, "CREEPER_FUSE");
                        addReason(overallReasons, immediateFlags, "CREEPER_FUSE",
                                "Creeper fusing swell=" + round2(swell) + " dist=" + round2(dist),
                                creeper.blockPosition().getX(), creeper.blockPosition().getY(), creeper.blockPosition().getZ());
                    }
                } else if (entity instanceof EndCrystal && dist <= 8.0) {
                    JsonObject eo = baseEntityHazardJson(entity, "EXPLOSIVE_ENTITY", dist);
                    explosiveEntities.add(eo);
                    increment(countsByType, "EXPLOSIVE_ENTITY");
                    if (dist <= 6.0) {
                        addReason(overallReasons, immediateFlags, "EXPLOSIVE_ENTITY",
                                "End Crystal nearby dist=" + round2(dist),
                                entity.blockPosition().getX(), entity.blockPosition().getY(), entity.blockPosition().getZ());
                    }
                } else if (entity instanceof FallingBlockEntity fbe && dist <= 8.0) {
                    if (Math.abs(dx) <= 1.5 && Math.abs(dz) <= 1.5 && dy >= 0.0) {
                        String fallId = blockId(fbe.getBlockState());
                        addReason(overallReasons, immediateFlags, "OVERHEAD_FALLING_BLOCK",
                                "Active falling block entity overhead: " + fallId,
                                fbe.blockPosition().getX(), fbe.blockPosition().getY(), fbe.blockPosition().getZ());
                        increment(countsByType, "OVERHEAD_FALLING_BLOCK");
                    }
                }
            }

            found.sort(Comparator.comparingDouble(RankedHazard::distance));
            JsonArray nearestHazards = new JsonArray();
            int limit = Math.min(cap, found.size());
            for (int i = 0; i < limit; i++) {
                nearestHazards.add(found.get(i).toJson());
            }

            JsonObject countsObj = new JsonObject();
            for (Map.Entry<String, Integer> e : countsByType.entrySet()) {
                countsObj.addProperty(e.getKey(), e.getValue());
            }

            JsonArray darkArr = new JsonArray();
            for (int[] p : darkZoneSamples) {
                JsonObject dp = new JsonObject();
                dp.addProperty("x", p[0]);
                dp.addProperty("y", p[1]);
                dp.addProperty("z", p[2]);
                darkArr.add(dp);
            }

            JsonArray immArr = new JsonArray();
            for (HazardFlag f : immediateFlags) {
                immArr.add(f.toJson());
            }

            int score = computeRiskScore(overallReasons);
            String levelStr = riskLevelForScore(score);

            JsonObject out = JsonUtil.ok();
            out.addProperty("originX", feet.getX());
            out.addProperty("originY", feet.getY());
            out.addProperty("originZ", feet.getZ());
            out.addProperty("radiusX", rx);
            out.addProperty("radiusY", ry);
            out.addProperty("radiusZ", rz);
            out.addProperty("riskScore", score);
            out.addProperty("riskLevel", levelStr);
            out.addProperty("safeToStand", score < 50);
            out.addProperty("inLava", player.isInLava());
            out.addProperty("onFire", player.isOnFire());
            out.addProperty("freezing", player.isFreezing());
            out.addProperty("underWater", inWaterHead);
            out.addProperty("airSupply", air);
            out.addProperty("maxAirSupply", maxAir);
            out.addProperty("dropUnderFeet", dropUnderFeet);
            out.addProperty("darkZoneCount", darkZoneCount);
            out.addProperty("totalHazardBlocksFound", found.size());
            out.add("countsByType", countsObj);
            out.add("immediateThreats", immArr);
            out.add("explosiveEntities", explosiveEntities);
            out.add("hazards", nearestHazards);
            out.add("darkZoneSamples", darkArr);
            return out;
        });
    }

    @SuppressWarnings("deprecation")
    private static int measureDropAirBelow(ClientLevel level, BlockPos start, int maxDepth) {
        int minY = level.getMinY();
        int airCount = 0;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dy = 1; dy <= maxDepth; dy++) {
            int y = start.getY() - dy;
            if (y < minY) {
                return Math.max(airCount, maxDepth);
            }
            cursor.set(start.getX(), y, start.getZ());
            if (!level.isLoaded(cursor)) {
                return airCount;
            }
            BlockState st = level.getBlockState(cursor);
            FluidState fs = st.getFluidState();
            if (isSolidSupport(level, cursor, st) || (!fs.isEmpty() && fs.is(FluidTags.WATER))) {
                break;
            }
            airCount++;
        }
        return airCount;
    }

    private static boolean isSolidSupport(ClientLevel level, BlockPos pos, BlockState state) {
        if (state == null || state.isAir() || !state.getFluidState().isEmpty()) {
            return false;
        }
        return !state.getCollisionShape(level, pos).isEmpty() || state.is(BlockTags.BLOCKS_MOTION);
    }

    @SuppressWarnings("deprecation")
    private static boolean isLavaState(BlockState state) {
        return state.is(Blocks.LAVA)
                || state.is(Blocks.LAVA_CAULDRON)
                || state.getFluidState().is(FluidTags.LAVA);
    }

    private static boolean isHazardBlock(BlockState state) {
        return classifyAreaHazard(state) != null;
    }

    @SuppressWarnings("deprecation")
    private static String classifyAdjacentHazardCode(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        FluidState fluid = state.getFluidState();
        if (isLavaState(state)) {
            return "LAVA_ADJACENT";
        }
        if (fluid.is(FluidTags.WATER)) {
            return "WATER_BREACH";
        }
        if (state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)) {
            return "FIRE_ADJACENT";
        }
        if (state.is(Blocks.MAGMA_BLOCK)) {
            return "MAGMA_ADJACENT";
        }
        if (state.is(Blocks.CACTUS)) {
            return "CACTUS_ADJACENT";
        }
        if (state.is(Blocks.POWDER_SNOW)) {
            return "POWDER_SNOW_ADJACENT";
        }
        if (state.is(Blocks.WITHER_ROSE)) {
            return "WITHER_ROSE_ADJACENT";
        }
        if ((state.is(Blocks.CAMPFIRE) || state.is(Blocks.SOUL_CAMPFIRE)) && CampfireBlock.isLitCampfire(state)) {
            return "CAMPFIRE_ADJACENT";
        }
        if (state.is(Blocks.SWEET_BERRY_BUSH)) {
            return "SWEET_BERRY_ADJACENT";
        }
        if (state.is(Blocks.NETHER_PORTAL) || state.is(Blocks.END_PORTAL)) {
            return "PORTAL_ADJACENT";
        }
        return null;
    }

    private static String classifyAreaHazard(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        if (isLavaState(state)) {
            return "LAVA_PROXIMITY";
        }
        if (state.is(Blocks.FIRE) || state.is(Blocks.SOUL_FIRE)) {
            return "FIRE_ADJACENT";
        }
        if (state.is(Blocks.MAGMA_BLOCK)) {
            return "MAGMA_ADJACENT";
        }
        if (state.is(Blocks.CACTUS)) {
            return "CACTUS_ADJACENT";
        }
        if (state.is(Blocks.POWDER_SNOW)) {
            return "POWDER_SNOW_ADJACENT";
        }
        if (state.is(Blocks.WITHER_ROSE)) {
            return "WITHER_ROSE_ADJACENT";
        }
        if ((state.is(Blocks.CAMPFIRE) || state.is(Blocks.SOUL_CAMPFIRE)) && CampfireBlock.isLitCampfire(state)) {
            return "CAMPFIRE_ADJACENT";
        }
        if (state.is(Blocks.SWEET_BERRY_BUSH)) {
            return "SWEET_BERRY_ADJACENT";
        }
        if (state.is(Blocks.POINTED_DRIPSTONE)) {
            return "DRIPSTONE_ABOVE";
        }
        if (state.is(Blocks.NETHER_PORTAL) || state.is(Blocks.END_PORTAL)) {
            return "PORTAL_ADJACENT";
        }
        return null;
    }

    private static String classifyOverheadFallingBlock(BlockState state) {
        if (state == null || state.isAir()) {
            return null;
        }
        if (state.is(Blocks.GRAVEL) || state.is(Blocks.SUSPICIOUS_GRAVEL)) {
            return "OVERHEAD_GRAVEL";
        }
        if (state.is(Blocks.SAND) || state.is(Blocks.RED_SAND) || state.is(Blocks.SUSPICIOUS_SAND)) {
            return "OVERHEAD_SAND";
        }
        if (state.is(Blocks.ANVIL) || state.is(Blocks.CHIPPED_ANVIL) || state.is(Blocks.DAMAGED_ANVIL)) {
            return "OVERHEAD_ANVIL";
        }
        if (state.is(Blocks.POINTED_DRIPSTONE)) {
            return "DRIPSTONE_ABOVE";
        }
        Block block = state.getBlock();
        if (block instanceof FallingBlock || block instanceof Fallable) {
            return "OVERHEAD_FALLING_BLOCK";
        }
        String id = blockId(state);
        if (isFallingBlockId(id)) {
            return "OVERHEAD_FALLING_BLOCK";
        }
        return null;
    }

    private static String blockId(BlockState state) {
        if (state == null) {
            return "";
        }
        var key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return key != null ? key.toString() : "";
    }

    private static JsonObject baseEntityHazardJson(Entity entity, String code, double dist) {
        JsonObject o = new JsonObject();
        o.addProperty("code", code);
        o.addProperty("severity", severityForCode(code));
        o.addProperty("id", entity.getId());
        o.addProperty("uuid", entity.getUUID().toString());
        var key = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
        o.addProperty("typeId", key != null ? key.toString() : "");
        o.addProperty("x", round2(entity.getX()));
        o.addProperty("y", round2(entity.getY()));
        o.addProperty("z", round2(entity.getZ()));
        o.addProperty("distance", round2(dist));
        return o;
    }

    private record RankedHazard(String code, String severity, String blockId,
                                int x, int y, int z, double distance) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("code", code);
            o.addProperty("severity", severity);
            o.addProperty("blockId", blockId);
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("z", z);
            o.addProperty("distance", distance);
            return o;
        }
    }

    private static void increment(Map<String, Integer> map, String key) {
        map.merge(key, 1, Integer::sum);
    }

    private static double sq(double v) {
        return v * v;
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static int clamp(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static Minecraft safeMinecraft() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static <T> T runOnMainThread(Minecraft mc, Supplier<T> action) {
        if (mc == null || mc.isSameThread()) {
            return action.get();
        }
        CompletableFuture<T> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(action.get());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(3, TimeUnit.SECONDS);
        } catch (Exception e) {
            throw new IllegalStateException("HazardAnalyzer main-thread call failed: " + e.getMessage(), e);
        }
    }
}
