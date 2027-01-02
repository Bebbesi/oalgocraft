package com.oalgocraft.mind.schematic;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.api.SchematicSpec;
import com.oalgocraft.mind.api.SchematicSpec.BlockEntry;
import com.oalgocraft.mind.companion.ai.CompanionSchematicStudio;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.commands.CommandResultCallback;
import net.minecraft.commands.CommandSource;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.arguments.blocks.BlockStateParser;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.TextColor;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ChunkMap;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.Vec3i;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.TagParser;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.ProblemReporter;
import net.minecraft.util.RandomSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.structure.templatesystem.LiquidSettings;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructurePlaceSettings;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Dual-mode schematic construction, post-placement verification, and region-clearing engine for
 * MC 26.4 (NeoForge 26.4.0.32-beta).
 * <ul>
 *   <li><b>{@code mode="player"}</b>: tick-driven autonomous survival builder iterating layers
 *       bottom-up ({@code y=0..sizeY-1}), navigating via {@code nav.goto}, selecting/swapping items
 *       into the hotbar, aiming for facing/orientation properties, placing via {@code block.place}
 *       (with direct {@code useItemOn} fallback), skipping air/already-matching blocks, and
 *       reporting progress and missing-material BOMs.</li>
 *   <li><b>{@code mode="test"}</b>: accelerated QA builder using the integrated
 *       {@link ServerLevel} ({@link StructureTemplate#load} + {@code placeInWorld} for {@code .nbt}
 *       or palette + {@link TagValueInput} / {@code loadWithComponents} for {@link SchematicSpec}),
 *       forcing chunks loaded, executing coordinate-substituted {@code post_place_cmds}, and
 *       running block-by-block verification audits. Falls back cleanly to command-paced placement
 *       on multiplayer servers.</li>
 * </ul>
 * <p>Registers RPCs: {@code schematic.build}, {@code schematic.verify_placed},
 * {@code schematic.clear_region}.
 */
public final class SchematicBuilderTask implements MindTask {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.schematic");

    public static final String TASK_TYPE = "schematic_build";
    public static final String MODE_PLAYER = "player";
    public static final String MODE_TEST = "test";

    private static final Pattern COORD_EXPR_PATTERN =
            Pattern.compile("\\{([xyzXYZ])(?:\\s*([+-])\\s*(\\d+))?\\}");
    private static final Pattern SETBLOCK_POS_PATTERN =
            Pattern.compile("^setblock\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\s+(\\S+)(?:\\s+.*)?$", Pattern.CASE_INSENSITIVE);
    private static final Pattern DATA_MERGE_BLOCK_POS_PATTERN =
            Pattern.compile("^data\\s+merge\\s+block\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\b.*$", Pattern.CASE_INSENSITIVE);
    private static final Pattern FILL_POS_PATTERN =
            Pattern.compile("^fill\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\s+(-?\\d+)\\b.*$", Pattern.CASE_INSENSITIVE);

    private static final TextColor ERROR_RED = TextColor.fromLegacyFormat(ChatFormatting.RED);
    private static final int MAX_SYNC_FILL_POSITIONS = 256;
    private static final int MAX_CAPTURED_CMD_MESSAGES = 16;
    private static final Map<String, String> AUTO_CONNECT_VARIANT_IDS = Map.of(
            "oritech:energy_pipe", "oritech:energy_pipe_connection",
            "oritech:fluid_pipe", "oritech:fluid_pipe_connection",
            "oritech:item_pipe", "oritech:item_pipe_connection",
            "oritech:framed_energy_pipe", "oritech:framed_energy_pipe_connection",
            "oritech:framed_fluid_pipe", "oritech:framed_fluid_pipe_connection",
            "oritech:framed_item_pipe", "oritech:framed_item_pipe_connection",
            "oritech:transparent_item_pipe", "oritech:transparent_item_pipe_connection"
    );
    private static volatile Method chunkMapGetHolderMethod;
    private static volatile boolean chunkMapGetHolderLookupDone = false;

    private static final int MAX_FORCELOAD_CHUNKS = 256;
    private static final int MAX_CLEAR_VOLUME = 524_288;
    private static final int FILL_CHUNK_DIM = 30; // 30^3 = 27000 <= vanilla 32768 /fill limit
    private static final int DEFAULT_MAX_MISSING_LISTED = 100;
    private static final int DEFAULT_MAX_MISMATCHED_LISTED = 100;
    private static final int MAX_WARNINGS_LISTED = 50;
    private static final long DEFAULT_SERVER_TIMEOUT_MS = 60_000L;
    private static final int PLACE_VERIFY_WAIT_TICKS = 2;
    private static final double DEFAULT_PLACE_REACH = 4.25;
    private static final int DEFAULT_NAV_TIMEOUT_TICKS = 160;
    private static final int DEFAULT_MAX_RETRIES_PER_BLOCK = 2;
    private static final int DEFAULT_COMMANDS_PER_TICK = 16;

    private static final class McDirections {
        static final Direction[] ADJACENT_SEARCH_ORDER = {
                Direction.DOWN, Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST, Direction.UP
        };
    }

    private static volatile MindContext registeredContext;

    private enum PlayerPhase {
        INIT,
        SCAN_NEXT,
        NAVIGATING,
        SELECT_AND_PLACE,
        VERIFY_WAIT,
        AUDIT,
        DONE
    }

    private enum TestPhase {
        INIT,
        AWAIT_SERVER_FUTURE,
        DISPATCH_COMMANDS,
        SETTLE_WAIT,
        VERIFY_ON_SERVER,
        DONE
    }

    private record BuildOptions(
            String mode,
            int originX,
            int originY,
            int originZ,
            String dimension,
            String rotation,
            String mirror,
            boolean ignoreEntities,
            boolean knownShape,
            boolean updateNeighbors,
            boolean skipMatching,
            boolean strictProperties,
            boolean forceload,
            boolean verify,
            boolean preferDirectSpec,
            boolean preferCommands,
            boolean waitForMaterials,
            boolean failOnMissing,
            boolean allowDig,
            boolean allowPlace,
            boolean allowFly,
            boolean allowMaterialSubstitution,
            int verifyDelayTicks,
            int maxRetriesPerBlock,
            int maxMissingListed,
            int commandsPerTick,
            double placeReach,
            String templateId,
            List<String> postPlaceCmds,
            Map<String, String> paletteOverrides
    ) {
    }

    private record PlacedStep(
            int localX,
            int localY,
            int localZ,
            int worldX,
            int worldY,
            int worldZ,
            String expectedState,
            String baseBlockId,
            Map<String, String> properties
    ) {
    }

    private record Bounds(int minX, int minY, int minZ, int maxX, int maxY, int maxZ) {
        long volume() {
            return (long) (maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1);
        }

        int chunkCount() {
            int cMinX = minX >> 4;
            int cMaxX = maxX >> 4;
            int cMinZ = minZ >> 4;
            int cMaxZ = maxZ >> 4;
            return Math.max(0, cMaxX - cMinX + 1) * Math.max(0, cMaxZ - cMinZ + 1);
        }
    }

    private final MindContext context;
    private final String id;
    private final Path schematicPath;
    private final SchematicSpec spec;
    private final BuildOptions options;
    private final Bounds buildBounds;
    private final List<PlacedStep> buildPlan;
    private final Map<String, Integer> requiredBom;
    private final long createdAtMs = System.currentTimeMillis();

    private final AtomicReference<Status> status = new AtomicReference<>(Status.PENDING);
    private final AtomicReference<String> errorMessage = new AtomicReference<>("");
    private final AtomicReference<JsonObject> resultSnapshot = new AtomicReference<>(new JsonObject());

    // Player-mode mutable state (client thread only)
    private PlayerPhase playerPhase = PlayerPhase.INIT;
    private int cursor = 0;
    private int placedCount = 0;
    private int skippedMatchingCount = 0;
    private int skippedMissingCount = 0;
    private int failedCount = 0;
    private int currentRetries = 0;
    private int waitTicks = 0;
    private int navWaitTicks = 0;
    private int currentNavTargetX = 0;
    private int currentNavTargetY = 0;
    private int currentNavTargetZ = 0;
    private String activeNavTaskId = "";
    private final Map<String, Integer> missingMaterialCounts = new LinkedHashMap<>();
    private final Map<String, String> activeSubstitutions = new LinkedHashMap<>();
    private PlacedStep currentEffectiveStep = null;
    private Map<String, Integer> initialAvailableBom = Collections.emptyMap();
    private Map<String, Integer> initialMissingBom = Collections.emptyMap();
    private final JsonArray failedBlocks = new JsonArray();
    private final JsonArray missingBlocks = new JsonArray();
    private final JsonArray orientationWarnings = new JsonArray();
    private JsonObject finalVerification = null;

    // Test-mode mutable state (client thread only)
    private TestPhase testPhase = TestPhase.INIT;
    private CompletableFuture<JsonObject> serverFuture;
    private JsonObject testPlacementSummary = new JsonObject();
    private List<String> pendingCommands = new ArrayList<>();
    private int commandCursor = 0;
    private final JsonArray commandResults = new JsonArray();
    private int settleTicksRemaining = 0;

    private volatile double progress = 0.0;

    public SchematicBuilderTask(
            MindContext context,
            Path schematicPath,
            SchematicSpec spec,
            BuildOptions options) {
        this.context = context != null ? context : MindContext.get();
        this.id = "schem-" + UUID.randomUUID().toString().substring(0, 8);
        this.schematicPath = schematicPath;
        this.options = options;
        this.spec = (options != null && options.paletteOverrides() != null && !options.paletteOverrides().isEmpty())
                ? CompanionSchematicStudio.applyPaletteOverrides(spec, options.paletteOverrides())
                : spec;
        this.buildBounds = computeWorldBounds(this.spec, options);
        this.requiredBom = CompanionSchematicStudio.computeMaterialBom(this.spec);
        this.buildPlan = compileBuildPlan(this.spec, options);
        refreshResultSnapshot();
    }

    /**
     * Registers {@code schematic.build}, {@code schematic.verify_placed}, and
     * {@code schematic.clear_region} on {@link MindContext#get()}. Called automatically by
     * {@code OalgoMindMod}.
     */
    public static void register() {
        register(MindContext.get());
    }

    /**
     * Registers all schematic builder RPC handlers on the supplied {@link MindContext}.
     */
    public static void register(MindContext ctx) {
        MindContext target = ctx != null ? ctx : MindContext.get();
        registeredContext = target;
        target.registerRpc("schematic.build", params -> handleBuildRpc(target, params));
        target.registerRpc("schematic.verify_placed", params -> handleVerifyPlacedRpc(target, params));
        target.registerRpc("schematic.clear_region", params -> handleClearRegionRpc(target, params));
        LOG.info("[oalgomind] SchematicBuilderTask RPCs registered (build, verify_placed, clear_region)");
    }

    // -------------------------------------------------------------------------
    // MindTask contract
    // -------------------------------------------------------------------------

    @Override
    public String id() {
        return id;
    }

    @Override
    public String type() {
        return TASK_TYPE;
    }

    @Override
    public Status status() {
        return status.get();
    }

    @Override
    public double progress() {
        return progress;
    }

    @Override
    public String errorMessage() {
        return errorMessage.get();
    }

    @Override
    public JsonObject resultJson() {
        return resultSnapshot.get().deepCopy();
    }

    @Override
    public void cancel() {
        synchronized (status) {
            Status prev = status.get();
            if (prev == Status.SUCCEEDED || prev == Status.FAILED || prev == Status.CANCELLED) {
                return;
            }
            if (errorMessage.get().isEmpty()) {
                errorMessage.set("Cancelled by user/RPC");
            }
            playerPhase = PlayerPhase.DONE;
            testPhase = TestPhase.DONE;
            status.set(Status.CANCELLED);
        }
        stopActiveNavigation();
        CompletableFuture<JsonObject> f = serverFuture;
        if (f != null && !f.isDone()) {
            f.cancel(false);
        }
        refreshResultSnapshot();
        publishSchematicEvent("build_cancelled", "WARN", resultSnapshot.get().deepCopy());
    }

    @Override
    public void tick(Minecraft mc) {
        boolean justStarted = false;
        synchronized (status) {
            Status cur = status.get();
            if (cur == Status.SUCCEEDED || cur == Status.FAILED || cur == Status.CANCELLED) {
                return;
            }
            if (cur == Status.PENDING) {
                status.set(Status.RUNNING);
                justStarted = true;
            }
        }
        if (justStarted) {
            publishSchematicEvent("build_started", "INFO", buildStartPayload());
        }
        if (mc == null || mc.level == null || mc.player == null) {
            fail("Not in a world (Minecraft level/player unavailable)");
            return;
        }
        try {
            if (MODE_TEST.equals(options.mode())) {
                tickTestMode(mc);
            } else {
                tickPlayerMode(mc);
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] SchematicBuilderTask {} failed: {}", id, t.toString());
            fail(t.getClass().getSimpleName() + ": " + (t.getMessage() != null ? t.getMessage() : "unexpected error"));
        }
        if (!isDone()) {
            refreshResultSnapshot();
        }
    }

    // -------------------------------------------------------------------------
    // Pure static helpers (unit-testable offline without booting Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Substitutes {@code {x}}, {@code {y}}, {@code {z}}, and {@code {x+N}} / {@code {x-N}}
     * (similarly for {@code y} and {@code z}) expressions inside a command string without
     * altering SNBT braces such as {@code {fuelLevel:2}}.
     */
    public static String substituteCoords(String cmd, int originX, int originY, int originZ) {
        if (cmd == null || cmd.isEmpty()) {
            return "";
        }
        Matcher matcher = COORD_EXPR_PATTERN.matcher(cmd);
        StringBuilder sb = new StringBuilder(cmd.length() + 16);
        while (matcher.find()) {
            String axis = matcher.group(1).toLowerCase(Locale.ROOT);
            String sign = matcher.group(2);
            String digits = matcher.group(3);
            int base = switch (axis) {
                case "x" -> originX;
                case "y" -> originY;
                case "z" -> originZ;
                default -> 0;
            };
            int offset = 0;
            if (digits != null && !digits.isEmpty()) {
                int parsed = Integer.parseInt(digits);
                offset = "-".equals(sign) ? -parsed : parsed;
            }
            matcher.appendReplacement(sb, Integer.toString(base + offset));
        }
        matcher.appendTail(sb);
        return sb.toString();
    }

    /**
     * Substitutes coordinate placeholders across a list of post-place commands.
     */
    public static List<String> substituteAllCommands(List<String> cmds, int originX, int originY, int originZ) {
        if (cmds == null || cmds.isEmpty()) {
            return Collections.emptyList();
        }
        List<String> out = new ArrayList<>(cmds.size());
        for (String cmd : cmds) {
            if (cmd != null && !cmd.isBlank()) {
                out.add(substituteCoords(cmd.trim(), originX, originY, originZ));
            }
        }
        return out;
    }

    /**
     * Normalizes a blockstate or block ID string to its lowercase {@code namespace:path} base ID,
     * stripping {@code [...]} properties and adding {@code minecraft:} when no namespace is given.
     */
    public static String normalizeBlockId(String raw) {
        String stripped = SchematicData.stripProperties(raw);
        if (stripped.isEmpty()) {
            return "";
        }
        String lower = stripped.toLowerCase(Locale.ROOT);
        return lower.indexOf(':') >= 0 ? lower : "minecraft:" + lower;
    }

    /**
     * Parses blockstate properties from a string like {@code minecraft:furnace[facing=north,lit=true]}.
     */
    public static Map<String, String> parseBlockStateProperties(String state) {
        if (state == null || state.isEmpty()) {
            return Collections.emptyMap();
        }
        int open = state.indexOf('[');
        int close = state.indexOf(']', open + 1);
        if (open < 0 || close <= open + 1) {
            return Collections.emptyMap();
        }
        String body = state.substring(open + 1, close);
        Map<String, String> props = new TreeMap<>();
        for (String pair : body.split(",")) {
            String trimmed = pair.trim();
            int eq = trimmed.indexOf('=');
            if (eq > 0 && eq < trimmed.length() - 1) {
                props.put(
                        trimmed.substring(0, eq).trim().toLowerCase(Locale.ROOT),
                        trimmed.substring(eq + 1).trim().toLowerCase(Locale.ROOT)
                );
            }
        }
        return props;
    }

    /**
     * Checks normalized base block ID equality, allowing verified auto-connecting pipe variants
     * (e.g. {@code oritech:energy_pipe} -> {@code oritech:energy_pipe_connection}) only when
     * {@code strictProperties} is {@code false}.
     */
    public static boolean baseBlockIdMatches(String expId, String actId, boolean strictProperties) {
        if (expId == null || actId == null) {
            return false;
        }
        if (expId.equals(actId)) {
            return true;
        }
        if (strictProperties) {
            return false;
        }
        String variant = AUTO_CONNECT_VARIANT_IDS.get(expId);
        return variant != null && variant.equals(actId);
    }

    /**
     * Compares an expected palette blockstate against an actual world blockstate string.
     * When {@code strictProperties} is {@code true}, every property specified in
     * {@code expectedState} must also match {@code actualState}.
     */
    public static boolean blockMatches(String expectedState, String actualState, boolean strictProperties) {
        String expId = normalizeBlockId(expectedState);
        String actId = normalizeBlockId(actualState);
        if (!baseBlockIdMatches(expId, actId, strictProperties)) {
            return false;
        }
        if (!strictProperties) {
            return true;
        }
        Map<String, String> expProps = parseBlockStateProperties(expectedState);
        if (expProps.isEmpty()) {
            return true;
        }
        Map<String, String> actProps = parseBlockStateProperties(actualState);
        for (Map.Entry<String, String> e : expProps.entrySet()) {
            String actualVal = actProps.get(e.getKey());
            if (actualVal == null || !actualVal.equals(e.getValue())) {
                return false;
            }
        }
        return true;
    }

    /**
     * Transforms a schematic-relative coordinate around pivot {@code (0, 0, 0)} matching vanilla
     * {@link StructureTemplate#transform(BlockPos, Mirror, Rotation, BlockPos)}.
     */
    public static int[] transformRelativePos(int rx, int ry, int rz, String rotationName, String mirrorName) {
        int x = rx;
        int z = rz;
        String mirror = normalizeMirrorKey(mirrorName);
        if ("LEFT_RIGHT".equals(mirror)) {
            z = -z;
        } else if ("FRONT_BACK".equals(mirror)) {
            x = -x;
        }
        String rot = normalizeRotationKey(rotationName);
        return switch (rot) {
            case "CLOCKWISE_90" -> new int[]{-z, ry, x};
            case "CLOCKWISE_180" -> new int[]{-x, ry, -z};
            case "COUNTERCLOCKWISE_90" -> new int[]{z, ry, -x};
            default -> new int[]{x, ry, z};
        };
    }

    /**
     * Filters out air/structure_void entries and orders blocks strictly bottom-up ({@code y} ascending)
     * using reach-clustered 4x4 serpentine + greedy nearest-neighbor traversal with attachment-safe
     * dependency ordering, cutting walking distance by ~40-50%+ compared to row-major or ring-reset scans.
     */
    public static List<BlockEntry> orderBuildLayers(SchematicSpec spec) {
        return CompanionSchematicStudio.orderBuildLayersOptimized(spec);
    }

    /**
     * Explicit alias for bottom-up, outside-in build layer ordering.
     */
    public static List<BlockEntry> orderBuildLayersOutsideIn(SchematicSpec spec) {
        return CompanionSchematicStudio.orderBuildLayersOutsideIn(spec);
    }

    /**
     * Server-level master oriented-block placement supporting stairs, slabs, 2-block doors, 2-block
     * beds, chests/furnaces/barrels, wall torches/lanterns, logs/pillars, glass panes/fences, and trapdoors.
     */
    public static CompanionSchematicStudio.PlacementResult placeOrientedBlock(
            ServerLevel level,
            BlockPos pos,
            String blockStateSpec,
            Map<String, String> extraProps,
            Rotation rotation,
            Mirror mirror
    ) {
        return CompanionSchematicStudio.placeOrientedBlock(
                level, pos, blockStateSpec, extraProps, rotation, mirror, true);
    }

    /**
     * Infers the preferred support/click face name ({@code up|down|north|south|east|west}) from
     * blockstate orientation properties such as {@code facing}, {@code axis}, {@code half},
     * {@code type} (slabs), or {@code hanging} (lanterns).
     */
    public static String inferPlacementFace(Map<String, String> props) {
        if (props == null || props.isEmpty()) {
            return "up";
        }
        String facing = props.get("facing");
        if (facing != null) {
            return switch (facing) {
                case "north", "south", "east", "west", "up", "down" -> facing;
                default -> "up";
            };
        }
        String verticalDir = props.get("vertical_direction");
        if ("up".equals(verticalDir) || "down".equals(verticalDir)) {
            return verticalDir;
        }
        String hanging = props.get("hanging");
        if ("true".equals(hanging)) {
            return "down";
        }
        if ("false".equals(hanging)) {
            return "up";
        }
        String type = props.get("type");
        if ("top".equals(type)) {
            return "down";
        }
        if ("bottom".equals(type)) {
            return "up";
        }
        String half = props.get("half");
        if ("top".equals(half)) {
            return "down";
        }
        if ("bottom".equals(half)) {
            return "up";
        }
        String axis = props.get("axis");
        if (axis != null) {
            return switch (axis) {
                case "x" -> "east";
                case "z" -> "south";
                default -> "up";
            };
        }
        return "up";
    }

    /**
     * Computes player look {@code [yawDeg, pitchDeg]} that best aligns directional blocks (furnaces,
     * stairs, pistons, observers, Create machines) toward the expected facing property, or
     * {@code null} if the block has no {@code facing} property.
     */
    public static float[] computePlacementAim(Map<String, String> props) {
        if (props == null) {
            return null;
        }
        String facing = props.get("facing");
        if (facing == null) {
            return null;
        }
        // Standard horizontal block placement faces back toward the player (opposite look vector).
        return switch (facing) {
            case "north" -> new float[]{0.0f, 0.0f};     // look south -> block faces north
            case "south" -> new float[]{180.0f, 0.0f};   // look north -> block faces south
            case "west" -> new float[]{-90.0f, 0.0f};    // look east  -> block faces west
            case "east" -> new float[]{90.0f, 0.0f};     // look west  -> block faces east
            case "up" -> new float[]{0.0f, 90.0f};       // look down  -> block faces up
            case "down" -> new float[]{0.0f, -90.0f};    // look up    -> block faces down
            default -> null;
        };
    }

    /**
     * Computes missing materials map ({@code required - available > 0}) sorted descending by count.
     */
    public static Map<String, Integer> computeBomDiff(
            Map<String, Integer> required,
            Map<String, Integer> available) {
        if (required == null || required.isEmpty()) {
            return Collections.emptyMap();
        }
        Map<String, Integer> diff = new HashMap<>();
        for (Map.Entry<String, Integer> e : required.entrySet()) {
            int req = e.getValue() != null ? e.getValue() : 0;
            int have = (available != null && available.get(e.getKey()) != null) ? available.get(e.getKey()) : 0;
            int missing = req - have;
            if (missing > 0) {
                diff.put(e.getKey(), missing);
            }
        }
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(diff.entrySet());
        sorted.sort(Comparator.comparingInt(Map.Entry<String, Integer>::getValue)
                .reversed()
                .thenComparing(Map.Entry::getKey));
        Map<String, Integer> out = new LinkedHashMap<>(sorted.size());
        for (Map.Entry<String, Integer> e : sorted) {
            out.put(e.getKey(), e.getValue());
        }
        return out;
    }

    public static String normalizeRotationKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "NONE";
        }
        String u = raw.trim().toUpperCase(Locale.ROOT);
        return switch (u) {
            case "90", "CW90", "CW_90", "CLOCKWISE_90" -> "CLOCKWISE_90";
            case "180", "CW180", "CW_180", "CLOCKWISE_180" -> "CLOCKWISE_180";
            case "270", "-90", "CCW90", "CCW_90", "COUNTERCLOCKWISE_90" -> "COUNTERCLOCKWISE_90";
            default -> "NONE";
        };
    }

    public static String normalizeMirrorKey(String raw) {
        if (raw == null || raw.isBlank()) {
            return "NONE";
        }
        String u = raw.trim().toUpperCase(Locale.ROOT);
        return switch (u) {
            case "LEFT_RIGHT", "LR", "Z", "FLIP_Z" -> "LEFT_RIGHT";
            case "FRONT_BACK", "FB", "X", "FLIP_X" -> "FRONT_BACK";
            default -> "NONE";
        };
    }

    /**
     * Pure-Java detection of Minecraft/Brigadier command failure messages (e.g. from {@code /setblock},
     * {@code /data merge block}, or unknown/malformed commands) that {@code performPrefixedCommand}
     * reports via {@code CommandSource} rather than throwing exceptions.
     */
    public static boolean isCommandFailureMessage(String message) {
        if (message == null || message.isBlank()) {
            return false;
        }
        String low = message.trim().toLowerCase(Locale.ROOT);
        return low.contains("could not set the block")
                || low.contains("unknown or incomplete command")
                || low.contains("unknown command")
                || low.contains("unknown block type")
                || low.contains("unknown item")
                || low.contains("incorrect argument for command")
                || low.contains("the target block is not a block entity")
                || low.contains("no entity was found")
                || low.contains("found no elements")
                || low.contains("expected whitespace")
                || low.contains("expected literal")
                || low.contains("serialization errors")
                || low.contains("failed to ")
                || low.contains("too many blocks")
                || low.contains("that position is not loaded")
                || low.contains("cannot ")
                || low.contains("can't ")
                || low.contains("unable to ")
                || low.startsWith("invalid ");
    }

    /**
     * Classifies a failed command error for diagnostics without converting any failure into a pass.
     */
    public static String classifyCommandError(String cmd, String errorMsg, boolean targetAlreadyMatching) {
        String lowCmd = cmd != null ? cmd.trim().toLowerCase(Locale.ROOT) : "";
        String lowErr = errorMsg != null ? errorMsg.trim().toLowerCase(Locale.ROOT) : "";
        if (lowErr.contains("could not set the block") && lowCmd.startsWith("setblock ") && targetAlreadyMatching) {
            return "NO_OP_SAME_BLOCK";
        }
        if (lowErr.contains("not a block entity")) {
            return "NOT_BLOCK_ENTITY";
        }
        if (lowErr.contains("unknown or incomplete command")
                || lowErr.contains("unknown command")
                || lowErr.contains("unknown block type")
                || lowErr.contains("unknown item")
                || lowErr.contains("incorrect argument")
                || lowErr.contains("expected ")) {
            return "SYNTAX_OR_UNKNOWN";
        }
        return "COMMAND_FAILED";
    }

    /**
     * Builds a strict, zero-fake-pass JSON record for a single server-executed {@code post_place_cmd}.
     */
    public static JsonObject buildCommandResultJson(
            String cmd,
            boolean callbackCalled,
            boolean callbackSuccess,
            int resultCode,
            List<String> successMessages,
            List<String> failureMessages,
            boolean targetAlreadyMatching) {
        String cleanCmd = cmd != null ? cmd : "";
        String output = successMessages != null && !successMessages.isEmpty()
                ? String.join(" | ", successMessages)
                : "";
        StringBuilder errBuilder = new StringBuilder();
        if (failureMessages != null) {
            for (String fm : failureMessages) {
                if (fm != null && !fm.isBlank()) {
                    if (errBuilder.length() > 0) {
                        errBuilder.append(" | ");
                    }
                    errBuilder.append(fm);
                }
            }
        }
        if (errBuilder.length() == 0 && !output.isEmpty() && isCommandFailureMessage(output)) {
            errBuilder.append(output);
        }
        String errText = errBuilder.toString();
        boolean hasFailureText = !errText.isEmpty();
        boolean ok = !hasFailureText && (!callbackCalled || callbackSuccess);

        JsonObject cr = new JsonObject();
        cr.addProperty("cmd", cleanCmd);
        cr.addProperty("ok", ok);
        cr.addProperty("callbackCalled", callbackCalled);
        cr.addProperty("callbackSuccess", callbackSuccess);
        cr.addProperty("result", resultCode);
        if (!output.isEmpty()) {
            cr.addProperty("output", output);
        }
        if (!ok) {
            String effectiveErr = !errText.isEmpty()
                    ? errText
                    : "Command returned failure status (result=" + resultCode + ")";
            String kind = classifyCommandError(cleanCmd, effectiveErr, targetAlreadyMatching);
            cr.addProperty("error", effectiveErr);
            cr.addProperty("errorKind", kind);
            if ("NO_OP_SAME_BLOCK".equals(kind)) {
                cr.addProperty("alreadyMatching", true);
            }
        }
        return cr;
    }

    /**
     * Parses a {@code setblock X Y Z <stateSpec>} command's integer position and raw blockstate token,
     * stripping trailing SNBT {@code {...}}. Returns {@code null} if not a literal-coord {@code setblock}.
     */
    public static ParsedSetblock parseSetblockTarget(String cmd) {
        if (cmd == null || cmd.isBlank()) {
            return null;
        }
        Matcher m = SETBLOCK_POS_PATTERN.matcher(stripLeadingSlash(cmd));
        if (!m.matches()) {
            return null;
        }
        try {
            int x = Integer.parseInt(m.group(1));
            int y = Integer.parseInt(m.group(2));
            int z = Integer.parseInt(m.group(3));
            String token = m.group(4);
            int brace = token.indexOf('{');
            String stateSpec = brace >= 0 ? token.substring(0, brace) : token;
            return stateSpec.isEmpty() ? null : new ParsedSetblock(x, y, z, stateSpec);
        } catch (NumberFormatException ignored) {
            return null;
        }
    }

    /**
     * Extracts literal integer block coordinates modified by {@code setblock}, {@code data merge block},
     * or small {@code fill} commands (capped at {@value #MAX_SYNC_FILL_POSITIONS} positions) so clients
     * can receive ordered block/BlockEntity sync packets immediately after {@code post_place_cmds}.
     */
    public static List<int[]> extractCommandBlockPositions(String cmd) {
        if (cmd == null || cmd.isBlank()) {
            return Collections.emptyList();
        }
        String clean = stripLeadingSlash(cmd);
        Matcher sm = SETBLOCK_POS_PATTERN.matcher(clean);
        if (sm.matches()) {
            try {
                return List.of(new int[]{
                        Integer.parseInt(sm.group(1)),
                        Integer.parseInt(sm.group(2)),
                        Integer.parseInt(sm.group(3))
                });
            } catch (NumberFormatException ignored) {
                return Collections.emptyList();
            }
        }
        Matcher dm = DATA_MERGE_BLOCK_POS_PATTERN.matcher(clean);
        if (dm.matches()) {
            try {
                return List.of(new int[]{
                        Integer.parseInt(dm.group(1)),
                        Integer.parseInt(dm.group(2)),
                        Integer.parseInt(dm.group(3))
                });
            } catch (NumberFormatException ignored) {
                return Collections.emptyList();
            }
        }
        Matcher fm = FILL_POS_PATTERN.matcher(clean);
        if (fm.matches()) {
            try {
                int x0 = Integer.parseInt(fm.group(1));
                int y0 = Integer.parseInt(fm.group(2));
                int z0 = Integer.parseInt(fm.group(3));
                int x1 = Integer.parseInt(fm.group(4));
                int y1 = Integer.parseInt(fm.group(5));
                int z1 = Integer.parseInt(fm.group(6));
                int minX = Math.min(x0, x1);
                int maxX = Math.max(x0, x1);
                int minY = Math.min(y0, y1);
                int maxY = Math.max(y0, y1);
                int minZ = Math.min(z0, z1);
                int maxZ = Math.max(z0, z1);
                long vol = (long) (maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1);
                if (vol <= 0 || vol > MAX_SYNC_FILL_POSITIONS) {
                    return Collections.emptyList();
                }
                List<int[]> out = new ArrayList<>((int) vol);
                for (int y = minY; y <= maxY; y++) {
                    for (int z = minZ; z <= maxZ; z++) {
                        for (int x = minX; x <= maxX; x++) {
                            out.add(new int[]{x, y, z});
                        }
                    }
                }
                return out;
            } catch (NumberFormatException ignored) {
                return Collections.emptyList();
            }
        }
        return Collections.emptyList();
    }

    public record ParsedSetblock(int x, int y, int z, String stateSpec) {
    }

    // -------------------------------------------------------------------------
    // Player survival/autonomous build mode
    // -------------------------------------------------------------------------

    private void tickPlayerMode(Minecraft mc) {
        LocalPlayer player = mc.player;
        ClientLevel level = mc.level;
        if (player == null || level == null) {
            fail("Client player/level became null during player build");
            return;
        }

        switch (playerPhase) {
            case INIT -> {
                initialAvailableBom = countInventoryBlocks(player);
                initialMissingBom = computeBomDiff(requiredBom, initialAvailableBom);
                if (options.failOnMissing() && !initialMissingBom.isEmpty()) {
                    missingMaterialCounts.clear();
                    missingMaterialCounts.putAll(initialMissingBom);
                    fail("Missing required materials (" + initialMissingBom.size() + " block types)");
                    return;
                }
                if (buildPlan.isEmpty()) {
                    progress = 1.0;
                    playerPhase = options.verify() ? PlayerPhase.AUDIT : PlayerPhase.DONE;
                    if (!options.verify()) {
                        succeed("No non-air blocks to build");
                    }
                    return;
                }
                cursor = 0;
                playerPhase = PlayerPhase.SCAN_NEXT;
            }
            case SCAN_NEXT -> {
                int scannedThisTick = 0;
                while (cursor < buildPlan.size() && scannedThisTick < 128) {
                    PlacedStep step = buildPlan.get(cursor);
                    BlockPos pos = new BlockPos(step.worldX(), step.worldY(), step.worldZ());
                    if (options.skipMatching() && isChunkLoaded(level, pos)) {
                        BlockState actual = level.getBlockState(pos);
                        if (!actual.isAir() && blockMatches(
                                step.expectedState(),
                                serializeBlockState(actual),
                                options.strictProperties())) {
                            skippedMatchingCount++;
                            cursor++;
                            scannedThisTick++;
                            updatePlayerProgress();
                            continue;
                        }
                    }

                    // Check inventory availability before walking across the build site (with optional sticky substitution).
                    PlacedStep effective = resolveEffectivePlayerStep(player, step);
                    if (effective == null) {
                        if (options.waitForMaterials()) {
                            return; // Wait patiently until materials are supplied.
                        }
                        skippedMissingCount++;
                        missingMaterialCounts.merge(step.baseBlockId(), 1, Integer::sum);
                        if (missingBlocks.size() < options.maxMissingListed()) {
                            JsonObject mb = new JsonObject();
                            mb.addProperty("x", step.worldX());
                            mb.addProperty("y", step.worldY());
                            mb.addProperty("z", step.worldZ());
                            mb.addProperty("expected", step.expectedState());
                            mb.addProperty("blockId", step.baseBlockId());
                            mb.addProperty("reason", "MISSING_MATERIAL");
                            missingBlocks.add(mb);
                        }
                        cursor++;
                        scannedThisTick++;
                        updatePlayerProgress();
                        continue;
                    }
                    currentEffectiveStep = effective;

                    currentRetries = 0;
                    double dist = player.getEyePosition().distanceTo(Vec3.atCenterOf(pos));
                    if (dist > options.placeReach()) {
                        if (startNavigationToward(player, level, effective)) {
                            playerPhase = PlayerPhase.NAVIGATING;
                            return;
                        }
                    }
                    playerPhase = PlayerPhase.SELECT_AND_PLACE;
                    return;
                }
                if (cursor >= buildPlan.size()) {
                    playerPhase = options.verify() ? PlayerPhase.AUDIT : PlayerPhase.DONE;
                    if (!options.verify()) {
                        finishPlayerMode();
                    }
                }
            }
            case NAVIGATING -> {
                if (cursor >= buildPlan.size()) {
                    stopActiveNavigation();
                    playerPhase = options.verify() ? PlayerPhase.AUDIT : PlayerPhase.DONE;
                    return;
                }
                PlacedStep step = buildPlan.get(cursor);
                BlockPos targetPos = new BlockPos(step.worldX(), step.worldY(), step.worldZ());
                double dist = player.getEyePosition().distanceTo(Vec3.atCenterOf(targetPos));
                if (dist <= options.placeReach()) {
                    stopActiveNavigation();
                    playerPhase = PlayerPhase.SELECT_AND_PLACE;
                    return;
                }
                navWaitTicks++;
                String navStatus = queryTaskStatus(activeNavTaskId);
                boolean navEnded = "SUCCEEDED".equals(navStatus)
                        || "FAILED".equals(navStatus)
                        || "CANCELLED".equals(navStatus);
                if (navEnded || navWaitTicks >= DEFAULT_NAV_TIMEOUT_TICKS) {
                    stopActiveNavigation();
                    // Attempt placement anyway if within generous reach; else record unreachable.
                    if (dist <= options.placeReach() + 0.75) {
                        playerPhase = PlayerPhase.SELECT_AND_PLACE;
                    } else {
                        recordFailedStep(step, "OUT_OF_REACH (dist=" + round2(dist) + ")");
                        failedCount++;
                        cursor++;
                        updatePlayerProgress();
                        playerPhase = PlayerPhase.SCAN_NEXT;
                    }
                }
            }
            case SELECT_AND_PLACE -> {
                if (cursor >= buildPlan.size()) {
                    playerPhase = options.verify() ? PlayerPhase.AUDIT : PlayerPhase.DONE;
                    return;
                }
                PlacedStep step = currentEffectiveStep != null ? currentEffectiveStep : buildPlan.get(cursor);
                if (!selectBlockItemInHotbar(mc, player, step.baseBlockId())) {
                    PlacedStep reResolved = resolveEffectivePlayerStep(player, buildPlan.get(cursor));
                    if (reResolved != null && selectBlockItemInHotbar(mc, player, reResolved.baseBlockId())) {
                        step = reResolved;
                        currentEffectiveStep = reResolved;
                    } else {
                        if (options.waitForMaterials()) {
                            return;
                        }
                        skippedMissingCount++;
                        missingMaterialCounts.merge(step.baseBlockId(), 1, Integer::sum);
                        if (missingBlocks.size() < options.maxMissingListed()) {
                            JsonObject mb = new JsonObject();
                            mb.addProperty("x", step.worldX());
                            mb.addProperty("y", step.worldY());
                            mb.addProperty("z", step.worldZ());
                            mb.addProperty("expected", step.expectedState());
                            mb.addProperty("blockId", step.baseBlockId());
                            mb.addProperty("reason", "MISSING_MATERIAL");
                            missingBlocks.add(mb);
                        }
                        currentEffectiveStep = null;
                        cursor++;
                        updatePlayerProgress();
                        playerPhase = PlayerPhase.SCAN_NEXT;
                        return;
                    }
                }

                // Orient camera according to expected facing property if directional.
                float[] aim = computePlacementAim(step.properties());
                if (aim != null) {
                    player.setYRot(aim[0]);
                    player.setXRot(aim[1]);
                }

                boolean placedAttempt = attemptPlaceBlock(mc, player, level, step, currentRetries);
                if (!placedAttempt) {
                    currentRetries++;
                    if (currentRetries > options.maxRetriesPerBlock()) {
                        recordFailedStep(step, "PLACE_REJECTED");
                        failedCount++;
                        currentEffectiveStep = null;
                        cursor++;
                        updatePlayerProgress();
                        playerPhase = PlayerPhase.SCAN_NEXT;
                    } else {
                        waitTicks = 1;
                        playerPhase = PlayerPhase.VERIFY_WAIT;
                    }
                    return;
                }
                waitTicks = PLACE_VERIFY_WAIT_TICKS;
                playerPhase = PlayerPhase.VERIFY_WAIT;
            }
            case VERIFY_WAIT -> {
                if (waitTicks > 0) {
                    waitTicks--;
                    return;
                }
                if (cursor >= buildPlan.size()) {
                    playerPhase = options.verify() ? PlayerPhase.AUDIT : PlayerPhase.DONE;
                    return;
                }
                PlacedStep step = currentEffectiveStep != null ? currentEffectiveStep : buildPlan.get(cursor);
                BlockPos pos = new BlockPos(step.worldX(), step.worldY(), step.worldZ());
                BlockState actual = isChunkLoaded(level, pos) ? level.getBlockState(pos) : Blocks.AIR.defaultBlockState();
                String actualStr = serializeBlockState(actual);
                if (!actual.isAir() && blockMatches(step.expectedState(), actualStr, false)) {
                    if (!blockMatches(step.expectedState(), actualStr, true)
                            && orientationWarnings.size() < MAX_WARNINGS_LISTED) {
                        JsonObject warn = new JsonObject();
                        warn.addProperty("x", step.worldX());
                        warn.addProperty("y", step.worldY());
                        warn.addProperty("z", step.worldZ());
                        warn.addProperty("expected", step.expectedState());
                        warn.addProperty("actual", actualStr);
                        orientationWarnings.add(warn);
                    }
                    placedCount++;
                    currentEffectiveStep = null;
                    cursor++;
                    updatePlayerProgress();
                    playerPhase = PlayerPhase.SCAN_NEXT;
                } else {
                    currentRetries++;
                    if (currentRetries > options.maxRetriesPerBlock()) {
                        recordFailedStep(step, "VERIFY_MISMATCH (actual=" + actualStr + ")");
                        failedCount++;
                        currentEffectiveStep = null;
                        cursor++;
                        updatePlayerProgress();
                        playerPhase = PlayerPhase.SCAN_NEXT;
                    } else {
                        playerPhase = PlayerPhase.SELECT_AND_PLACE;
                    }
                }
            }
            case AUDIT -> {
                finalVerification = verifyAgainstLevel(
                        level, spec, options, options.maxMissingListed(), DEFAULT_MAX_MISMATCHED_LISTED);
                playerPhase = PlayerPhase.DONE;
                finishPlayerMode();
            }
            case DONE -> {
                // Terminal state handled above.
            }
        }
    }

    private void finishPlayerMode() {
        stopActiveNavigation();
        progress = 1.0;
        if (placedCount == 0 && skippedMatchingCount == 0 && !buildPlan.isEmpty()
                && (failedCount > 0 || skippedMissingCount > 0)) {
            fail("Build made zero progress (missing=" + skippedMissingCount + ", failed=" + failedCount + ")");
        } else {
            succeed("Player build completed (placed=" + placedCount
                    + ", skippedMatching=" + skippedMatchingCount
                    + ", skippedMissing=" + skippedMissingCount
                    + ", failed=" + failedCount + ")");
        }
    }

    private void updatePlayerProgress() {
        if (buildPlan.isEmpty()) {
            progress = 1.0;
        } else {
            progress = Math.max(0.0, Math.min(1.0, (double) cursor / buildPlan.size()));
        }
    }

    private boolean startNavigationToward(LocalPlayer player, ClientLevel level, PlacedStep step) {
        Optional<RpcHandler> navRpc = context.getRpc("nav.goto");
        if (navRpc.isEmpty()) {
            return false;
        }
        int[] standPos = chooseStandPosition(player, level, step);
        currentNavTargetX = standPos[0];
        currentNavTargetY = standPos[1];
        currentNavTargetZ = standPos[2];
        navWaitTicks = 0;

        JsonObject navParams = new JsonObject();
        navParams.addProperty("x", currentNavTargetX + 0.5);
        navParams.addProperty("y", currentNavTargetY);
        navParams.addProperty("z", currentNavTargetZ + 0.5);
        navParams.addProperty("tolerance", 1.5);
        navParams.addProperty("allowDig", options.allowDig());
        navParams.addProperty("allowPlace", options.allowPlace());
        navParams.addProperty("allowFly", options.allowFly());
        navParams.addProperty("avoidHazards", true);
        navParams.addProperty("maxTicks", DEFAULT_NAV_TIMEOUT_TICKS);

        try {
            JsonObject res = navRpc.get().handle(navParams);
            if (res != null && JsonUtil.getBool(res, "ok", false)) {
                activeNavTaskId = JsonUtil.getString(res, "taskId", JsonUtil.getString(res, "id", ""));
                return true;
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind] nav.goto failed for schematic step: {}", t.getMessage());
        }
        return false;
    }

    private int[] chooseStandPosition(LocalPlayer player, ClientLevel level, PlacedStep step) {
        BlockPos target = new BlockPos(step.worldX(), step.worldY(), step.worldZ());
        String preferred = inferPlacementFace(step.properties());
        int bestOutX = step.worldX();
        int bestOutY = step.worldY();
        int bestOutZ = step.worldZ() + 2;
        double bestOutDistSq = Double.MAX_VALUE;
        boolean foundOutside = false;

        int bestInX = bestOutX;
        int bestInY = bestOutY;
        int bestInZ = bestOutZ;
        double bestInDistSq = Double.MAX_VALUE;

        Direction[] horiz = {Direction.SOUTH, Direction.NORTH, Direction.EAST, Direction.WEST};
        for (Direction d : horiz) {
            for (int dist = 2; dist <= 3; dist++) {
                for (int dy = -2; dy <= 1; dy++) {
                    BlockPos cand = target.relative(d, dist).offset(0, dy, 0);
                    if (!isChunkLoaded(level, cand)) {
                        continue;
                    }
                    BlockState feet = level.getBlockState(cand);
                    BlockState head = level.getBlockState(cand.above());
                    BlockState floor = level.getBlockState(cand.below());
                    if ((feet.isAir() || feet.canBeReplaced())
                            && feet.getFluidState().isEmpty()
                            && (head.isAir() || head.canBeReplaced())
                            && head.getFluidState().isEmpty()
                            && !floor.isAir()
                            && floor.getFluidState().isEmpty()) {
                        double dSq = player.position().distanceToSqr(Vec3.atCenterOf(cand));
                        if (d.getName().equalsIgnoreCase(preferred)) {
                            dSq *= 0.85;
                        }
                        boolean outsideBounds = buildBounds == null
                                || cand.getX() < buildBounds.minX() || cand.getX() > buildBounds.maxX()
                                || cand.getZ() < buildBounds.minZ() || cand.getZ() > buildBounds.maxZ();
                        if (outsideBounds) {
                            if (dSq < bestOutDistSq) {
                                bestOutDistSq = dSq;
                                bestOutX = cand.getX();
                                bestOutY = cand.getY();
                                bestOutZ = cand.getZ();
                                foundOutside = true;
                            }
                        } else if (dSq < bestInDistSq) {
                            bestInDistSq = dSq;
                            bestInX = cand.getX();
                            bestInY = cand.getY();
                            bestInZ = cand.getZ();
                        }
                    }
                }
            }
        }
        return foundOutside
                ? new int[]{bestOutX, bestOutY, bestOutZ}
                : new int[]{bestInX, bestInY, bestInZ};
    }

    private void stopActiveNavigation() {
        if (!activeNavTaskId.isEmpty()) {
            try {
                context.getRpc("nav.stop").ifPresent(h -> {
                    try {
                        h.handle(new JsonObject());
                    } catch (Throwable ignored) {
                    }
                });
            } finally {
                activeNavTaskId = "";
            }
        }
    }

    private String queryTaskStatus(String taskId) {
        if (taskId == null || taskId.isEmpty()) {
            return "";
        }
        Optional<RpcHandler> statusRpc = context.getRpc("task.status");
        if (statusRpc.isEmpty()) {
            return "";
        }
        try {
            JsonObject p = new JsonObject();
            p.addProperty("id", taskId);
            JsonObject res = statusRpc.get().handle(p);
            if (res != null && res.has("task") && res.get("task").isJsonObject()) {
                return JsonUtil.getString(res.getAsJsonObject("task"), "status", "");
            }
        } catch (Throwable ignored) {
        }
        return "";
    }

    private boolean attemptPlaceBlock(
            Minecraft mc,
            LocalPlayer player,
            ClientLevel level,
            PlacedStep step,
            int attempt) {
        String faceHint = inferPlacementFace(step.properties());
        Optional<RpcHandler> placeRpc = context.getRpc("block.place");
        if (placeRpc.isPresent()) {
            try {
                JsonObject p = new JsonObject();
                p.addProperty("x", step.worldX());
                p.addProperty("y", step.worldY());
                p.addProperty("z", step.worldZ());
                p.addProperty("item", step.baseBlockId());
                p.addProperty("face", attempt == 0 ? faceHint : McDirections.ADJACENT_SEARCH_ORDER[attempt % McDirections.ADJACENT_SEARCH_ORDER.length].getName());
                p.addProperty("sneak", true);
                JsonObject res = placeRpc.get().handle(p);
                if (res != null && JsonUtil.getBool(res, "ok", false)) {
                    return true;
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] block.place RPC error, using direct fallback: {}", t.getMessage());
            }
        }
        return directUseItemOnPlace(mc, player, level, step, attempt);
    }

    private boolean directUseItemOnPlace(
            Minecraft mc,
            LocalPlayer player,
            ClientLevel level,
            PlacedStep step,
            int attempt) {
        MultiPlayerGameMode gm = mc.gameMode;
        if (gm == null) {
            return false;
        }
        BlockPos target = new BlockPos(step.worldX(), step.worldY(), step.worldZ());
        Direction preferred = Direction.byName(inferPlacementFace(step.properties()));
        List<Direction> candidates = new ArrayList<>(McDirections.ADJACENT_SEARCH_ORDER.length + 1);
        if (preferred != null) {
            candidates.add(preferred.getOpposite());
        }
        for (Direction d : McDirections.ADJACENT_SEARCH_ORDER) {
            if (!candidates.contains(d)) {
                candidates.add(d);
            }
        }
        int startIdx = attempt % candidates.size();
        for (int i = 0; i < candidates.size(); i++) {
            Direction neighborDir = candidates.get((startIdx + i) % candidates.size());
            BlockPos neighbor = target.relative(neighborDir);
            if (!isChunkLoaded(level, neighbor)) {
                continue;
            }
            BlockState neighborState = level.getBlockState(neighbor);
            if (neighborState.isAir() || neighborState.canBeReplaced()) {
                continue;
            }
            Direction clickFace = neighborDir.getOpposite();
            double yAdjust = 0.0;
            if (clickFace.getAxis().isHorizontal() && step.properties() != null) {
                String halfProp = step.properties().get("half");
                String typeProp = step.properties().get("type");
                if ("top".equals(halfProp) || "top".equals(typeProp)) {
                    yAdjust = 0.3; // Click upper half of neighbor face for top stairs/slabs/trapdoors.
                } else if ("bottom".equals(halfProp) || "bottom".equals(typeProp)) {
                    yAdjust = -0.3; // Click lower half of neighbor face for bottom stairs/slabs/trapdoors.
                }
            }
            Vec3 hitVec = Vec3.atCenterOf(neighbor).add(
                    clickFace.getStepX() * 0.5,
                    clickFace.getStepY() * 0.5 + yAdjust,
                    clickFace.getStepZ() * 0.5
            );
            BlockHitResult hit = new BlockHitResult(hitVec, clickFace, neighbor, false);
            boolean prevShift = player.isShiftKeyDown();
            try {
                player.setShiftKeyDown(true);
                InteractionResult result = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                return result != null && result.consumesAction();
            } finally {
                player.setShiftKeyDown(prevShift);
            }
        }
        return false;
    }

    private static boolean selectBlockItemInHotbar(Minecraft mc, LocalPlayer player, String blockId) {
        Inventory inv = player.getInventory();
        int hotbarMatch = findInventorySlotInRange(inv, blockId, 0, 9);
        if (hotbarMatch >= 0) {
            inv.setSelectedSlot(hotbarMatch);
            return true;
        }
        int mainMatch = findInventorySlotInRange(inv, blockId, 9, 36);
        if (mainMatch < 0 || mc.gameMode == null || player.containerMenu != player.inventoryMenu) {
            return false;
        }
        int targetHotbar = pickHotbarTargetSlot(inv);
        mc.gameMode.handleContainerInput(
                player.inventoryMenu.containerId,
                mainMatch,
                targetHotbar,
                ContainerInput.SWAP,
                player
        );
        inv.setSelectedSlot(targetHotbar);
        return true;
    }

    private static int findInventorySlotForBlock(LocalPlayer player, String blockId) {
        return findInventorySlotInRange(player.getInventory(), blockId, 0, 36);
    }

    private static int findInventorySlotInRange(Inventory inv, String blockId, int start, int end) {
        String normalized = normalizeBlockId(blockId);
        String mappedItem = CompanionSchematicStudio.mapBlockIdToItemId(normalized);
        var items = inv.getNonEquipmentItems();
        int max = Math.min(end, items.size());
        for (int i = start; i < max; i++) {
            ItemStack stack = items.get(i);
            if (stack.isEmpty()) {
                continue;
            }
            String itemId = resolveItemId(stack.getItem());
            if (itemId.equals(normalized) || itemId.equals(mappedItem)) {
                return i;
            }
        }
        // Fallback: resolve Block -> Block.asItem() when block ID differs from item ID.
        Identifier blockKey = Identifier.tryParse(normalized);
        if (blockKey != null) {
            Block block = BuiltInRegistries.BLOCK.getValue(blockKey);
            if (block != null && block != Blocks.AIR) {
                Item blockItem = block.asItem();
                if (blockItem != null) {
                    for (int i = start; i < max; i++) {
                        ItemStack stack = items.get(i);
                        if (!stack.isEmpty() && stack.getItem() == blockItem) {
                            return i;
                        }
                    }
                }
            }
        }
        return -1;
    }

    private static int pickHotbarTargetSlot(Inventory inv) {
        var items = inv.getNonEquipmentItems();
        for (int i = 0; i < 9 && i < items.size(); i++) {
            if (items.get(i).isEmpty()) {
                return i;
            }
        }
        int cur = inv.getSelectedSlot();
        return (cur >= 0 && cur < 9) ? cur : 8;
    }

    private static Map<String, Integer> countInventoryBlocks(LocalPlayer player) {
        Map<String, Integer> counts = new HashMap<>();
        var items = player.getInventory().getNonEquipmentItems();
        for (int i = 0; i < Math.min(36, items.size()); i++) {
            ItemStack stack = items.get(i);
            if (stack.isEmpty()) {
                continue;
            }
            String itemId = resolveItemId(stack.getItem());
            if (!itemId.isEmpty()) {
                counts.merge(itemId, stack.getCount(), Integer::sum);
            }
        }
        return counts;
    }

    private PlacedStep resolveEffectivePlayerStep(LocalPlayer player, PlacedStep step) {
        if (findInventorySlotForBlock(player, step.baseBlockId()) >= 0) {
            return step;
        }
        if (!options.allowMaterialSubstitution()) {
            return null;
        }
        Map<String, Integer> available = countInventoryBlocks(player);
        String subBlockId = CompanionSchematicStudio.selectBestSubstitute(
                step.baseBlockId(), 1, available, activeSubstitutions, true);
        if (subBlockId == null || findInventorySlotForBlock(player, subBlockId) < 0) {
            return null;
        }
        activeSubstitutions.put(step.baseBlockId(), subBlockId);
        String adaptedState = CompanionSchematicStudio.substituteBlockState(step.expectedState(), subBlockId);
        return new PlacedStep(
                step.localX(), step.localY(), step.localZ(),
                step.worldX(), step.worldY(), step.worldZ(),
                adaptedState,
                normalizeBlockId(adaptedState),
                parseBlockStateProperties(adaptedState)
        );
    }

    private void recordFailedStep(PlacedStep step, String reason) {
        if (failedBlocks.size() >= MAX_WARNINGS_LISTED) {
            return;
        }
        JsonObject f = new JsonObject();
        f.addProperty("x", step.worldX());
        f.addProperty("y", step.worldY());
        f.addProperty("z", step.worldZ());
        f.addProperty("expected", step.expectedState());
        f.addProperty("reason", reason);
        failedBlocks.add(f);
    }

    // -------------------------------------------------------------------------
    // Accelerated test-mode builder (singleplayer ServerLevel + MP fallback)
    // -------------------------------------------------------------------------

    private void tickTestMode(Minecraft mc) {
        IntegratedServer server = mc.hasSingleplayerServer() ? mc.getSingleplayerServer() : null;
        switch (testPhase) {
            case INIT -> {
                if (server != null && !options.preferCommands()) {
                    progress = 0.1;
                    serverFuture = server.submit(() -> executeServerTestBuild(server, mc, schematicPath, spec, options));
                    testPhase = TestPhase.AWAIT_SERVER_FUTURE;
                } else {
                    pendingCommands = buildCommandFallbackQueue(schematicPath, spec, options);
                    commandCursor = 0;
                    progress = 0.05;
                    testPhase = TestPhase.DISPATCH_COMMANDS;
                }
            }
            case AWAIT_SERVER_FUTURE -> {
                if (serverFuture == null) {
                    fail("Integrated server future was lost");
                    return;
                }
                if (!serverFuture.isDone()) {
                    return;
                }
                try {
                    testPlacementSummary = serverFuture.get();
                } catch (Exception e) {
                    Throwable cause = e.getCause() != null ? e.getCause() : e;
                    fail("Server test placement failed: " + cause.getMessage());
                    return;
                }
                if (!JsonUtil.getBool(testPlacementSummary, "ok", false)) {
                    fail(JsonUtil.getString(testPlacementSummary, "error", "Server placement failed"));
                    return;
                }
                progress = 0.7;
                if (options.verify()) {
                    settleTicksRemaining = Math.max(0, options.verifyDelayTicks());
                    testPhase = TestPhase.SETTLE_WAIT;
                } else {
                    progress = 1.0;
                    testPhase = TestPhase.DONE;
                    succeed("Test-mode placement completed (verification skipped)");
                }
            }
            case DISPATCH_COMMANDS -> {
                if (mc.player == null || mc.player.connection == null) {
                    fail("Player connection unavailable for command placement");
                    return;
                }
                int sent = 0;
                while (commandCursor < pendingCommands.size() && sent < options.commandsPerTick()) {
                    String cmd = stripLeadingSlash(pendingCommands.get(commandCursor++));
                    if (!cmd.isEmpty()) {
                        mc.player.connection.sendCommand(cmd);
                        if (commandResults.size() < 200) {
                            JsonObject cr = new JsonObject();
                            cr.addProperty("cmd", cmd);
                            cr.addProperty("ok", true);
                            commandResults.add(cr);
                        }
                        sent++;
                    }
                }
                progress = pendingCommands.isEmpty() ? 0.7
                        : 0.05 + 0.65 * ((double) commandCursor / pendingCommands.size());
                if (commandCursor >= pendingCommands.size()) {
                    testPlacementSummary = new JsonObject();
                    testPlacementSummary.addProperty("ok", true);
                    testPlacementSummary.addProperty("engine", "commands");
                    testPlacementSummary.addProperty("commandsSent", pendingCommands.size());
                    if (options.verify()) {
                        settleTicksRemaining = Math.max(2, options.verifyDelayTicks());
                        testPhase = TestPhase.SETTLE_WAIT;
                    } else {
                        progress = 1.0;
                        testPhase = TestPhase.DONE;
                        succeed("Command-based test placement completed");
                    }
                }
            }
            case SETTLE_WAIT -> {
                if (settleTicksRemaining > 0) {
                    settleTicksRemaining--;
                    return;
                }
                if (server != null && !options.preferCommands()) {
                    serverFuture = server.submit(() -> {
                        ServerLevel sl = resolveServerLevel(server, mc, options.dimension());
                        return verifyAgainstLevel(sl, spec, options,
                                options.maxMissingListed(), DEFAULT_MAX_MISMATCHED_LISTED);
                    });
                    testPhase = TestPhase.VERIFY_ON_SERVER;
                } else {
                    finalVerification = verifyAgainstLevel(
                            mc.level, spec, options, options.maxMissingListed(), DEFAULT_MAX_MISMATCHED_LISTED);
                    progress = 1.0;
                    testPhase = TestPhase.DONE;
                    succeed("Command test placement + client verification complete");
                }
            }
            case VERIFY_ON_SERVER -> {
                if (serverFuture == null || !serverFuture.isDone()) {
                    return;
                }
                try {
                    finalVerification = serverFuture.get();
                } catch (Exception e) {
                    Throwable cause = e.getCause() != null ? e.getCause() : e;
                    fail("Post-placement verification failed: " + cause.getMessage());
                    return;
                }
                progress = 1.0;
                testPhase = TestPhase.DONE;
                int matched = JsonUtil.getInt(finalVerification, "matched", 0);
                int total = JsonUtil.getInt(finalVerification, "total", 0);
                succeed("Test build complete (verified " + matched + "/" + total + ")");
            }
            case DONE -> {
                // Terminal state handled above.
            }
        }
    }

    private static JsonObject executeServerTestBuild(
            IntegratedServer server,
            Minecraft mc,
            Path schematicPath,
            SchematicSpec spec,
            BuildOptions options) {
        long startNs = System.nanoTime();
        ServerLevel serverLevel = resolveServerLevel(server, mc, options.dimension());
        if (serverLevel == null) {
            return JsonUtil.err("NO_LEVEL", "Could not resolve target ServerLevel");
        }

        Bounds bounds = computeWorldBounds(spec, options);
        int forcedChunks = 0;
        if (options.forceload()) {
            forcedChunks = forceLoadBounds(serverLevel, bounds);
        }

        BlockPos origin = new BlockPos(options.originX(), options.originY(), options.originZ());
        Rotation rotation = toMcRotation(options.rotation());
        Mirror mirror = toMcMirror(options.mirror());
        int placeFlags = Block.UPDATE_CLIENTS
                | (options.updateNeighbors() ? Block.UPDATE_NEIGHBORS : 0);
        int specPlaceFlags = placeFlags
                | (options.knownShape() ? Block.UPDATE_KNOWN_SHAPE : 0);

        String engine = "";
        int blocksPlaced = 0;
        int blockEntitiesLoaded = 0;
        boolean placedOk = false;
        JsonArray warnings = new JsonArray();
        Set<BlockPos> specSyncedBlockEntities = new HashSet<>();

        // Preferred fast path for .nbt: vanilla StructureTemplate.load + placeInWorld.
        if (!options.preferDirectSpec()
                && (options.paletteOverrides() == null || options.paletteOverrides().isEmpty())
                && schematicPath != null
                && schematicPath.getFileName() != null
                && schematicPath.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".nbt")) {
            try {
                CompoundTag rootTag = NbtIo.readCompressed(schematicPath, NbtAccounter.unlimitedHeap());
                HolderLookup<Block> blockLookup = serverLevel.holderLookup(Registries.BLOCK);
                StructureTemplate template = StructureTemplate.load(blockLookup, rootTag);
                Vec3i tplSize = template.getSize();
                if (tplSize.getX() > 0 && tplSize.getY() > 0 && tplSize.getZ() > 0) {
                    StructurePlaceSettings settings = new StructurePlaceSettings()
                            .setRotation(rotation)
                            .setMirror(mirror)
                            .setIgnoreEntities(options.ignoreEntities())
                            .setKnownShape(options.knownShape())
                            .setLiquidSettings(LiquidSettings.APPLY_WATERLOGGING);
                    placedOk = template.placeInWorld(
                            serverLevel, origin, origin, settings, RandomSource.create(), placeFlags);
                    if (placedOk) {
                        engine = "structure_template";
                        blocksPlaced = spec.blocks() != null ? countNonAir(spec) : 0;
                        // StructureTemplate calls BE.loadWithComponents after setBlock without
                        // sending follow-up BE update packets; sync & flush immediately so clients
                        // never see stale/empty Create, Mekanism, Oritech, or IE tile entities.
                        blockEntitiesLoaded = syncPlacedBoundsAndBlockEntities(
                                serverLevel, bounds, true, Collections.emptyList());
                    } else {
                        addWarning(warnings, "StructureTemplate.placeInWorld returned false; falling back to spec placement");
                    }
                } else {
                    addWarning(warnings, "StructureTemplate loaded empty size; falling back to spec placement");
                }
            } catch (Throwable t) {
                addWarning(warnings, "StructureTemplate load failed (" + t.getMessage() + "); falling back to spec placement");
            }
        }

        // Spec-driven placement (.schem, .litematic, .json, or .nbt fallback) using master oriented placer.
        // Callers (constructor / handleBuildRpc) have already applied paletteOverrides once to `spec`.
        if (!placedOk) {
            engine = "schematic_spec";
            List<String> palette = spec.palette() != null ? spec.palette() : Collections.emptyList();
            Map<String, String> blockEntities = spec.blockEntities() != null
                    ? spec.blockEntities() : Collections.emptyMap();
            List<BlockEntry> ordered = orderBuildLayers(spec);

            for (BlockEntry entry : ordered) {
                if (entry == null) {
                    continue;
                }
                int pIdx = entry.paletteIndex();
                if (pIdx < 0 || pIdx >= palette.size()) {
                    continue;
                }
                String stateStr = palette.get(pIdx);
                if (SchematicData.isAir(stateStr)) {
                    continue;
                }
                int[] rel = transformRelativePos(entry.x(), entry.y(), entry.z(), options.rotation(), options.mirror());
                BlockPos worldPos = new BlockPos(
                        options.originX() + rel[0],
                        options.originY() + rel[1],
                        options.originZ() + rel[2]
                );
                CompanionSchematicStudio.PlacementResult pr = CompanionSchematicStudio.placeOrientedBlock(
                        serverLevel, worldPos, stateStr, null, rotation, mirror, true);
                if (!pr.ok()) {
                    // Fallback to direct BlockStateParser resolution for exotic modded blocks if needed.
                    HolderLookup<Block> blockLookup = serverLevel.holderLookup(Registries.BLOCK);
                    BlockState fallbackState = resolveBlockState(blockLookup, stateStr, rotation, mirror, warnings);
                    if (fallbackState != null && !fallbackState.isAir()) {
                        serverLevel.setBlock(worldPos, fallbackState, specPlaceFlags);
                        blocksPlaced++;
                    }
                } else if (!pr.alreadyMatching()) {
                    blocksPlaced++;
                }

                String beSnbt = blockEntities.get(entry.x() + "," + entry.y() + "," + entry.z());
                if (beSnbt != null && !beSnbt.isBlank()) {
                    if (applyBlockEntityNbt(serverLevel, worldPos, beSnbt, warnings)) {
                        blockEntitiesLoaded++;
                        specSyncedBlockEntities.add(worldPos);
                    }
                }
            }
            // Flush ordered chunk block updates before BE data packets for spec placement too.
            syncPlacedBoundsAndBlockEntities(serverLevel, bounds, false, specSyncedBlockEntities);
            placedOk = true;
        }

        // Execute post_place_cmds with {x}, {y}, {z}, {x+N}, {x-N} substitution and real capture.
        JsonArray postCmdArr = new JsonArray();
        int postCmdSucceeded = 0;
        int postCmdFailed = 0;
        List<BlockPos> postCmdModifiedPositions = new ArrayList<>();
        List<String> substituted = substituteAllCommands(
                options.postPlaceCmds(), options.originX(), options.originY(), options.originZ());
        if (!substituted.isEmpty()) {
            CommandSourceStack baseSrc = server.createCommandSourceStack(serverLevel);
            for (String rawCmd : substituted) {
                String cleanCmd = stripLeadingSlash(rawCmd);
                boolean targetAlreadyMatching = isSetblockTargetAlreadyMatching(serverLevel, cleanCmd);
                List<String> successMsgs = new ArrayList<>();
                List<String> failureMsgs = new ArrayList<>();
                boolean[] callbackState = {false, false}; // [called, success]
                int[] resultValue = {0};

                CommandSource captureSource = new CommandSource() {
                    @Override
                    public void sendSystemMessage(Component message) {
                        if (message == null) {
                            return;
                        }
                        String text = message.getString();
                        if (text == null || text.isBlank()) {
                            return;
                        }
                        TextColor color = message.getStyle() != null ? message.getStyle().getColor() : null;
                        boolean isRed = ERROR_RED != null && ERROR_RED.equals(color);
                        if (isRed || isCommandFailureMessage(text)) {
                            if (failureMsgs.size() < MAX_CAPTURED_CMD_MESSAGES) {
                                failureMsgs.add(text);
                            }
                        } else if (successMsgs.size() < MAX_CAPTURED_CMD_MESSAGES) {
                            successMsgs.add(text);
                        }
                    }

                    @Override
                    public boolean acceptsSuccess() {
                        return true;
                    }

                    @Override
                    public boolean acceptsFailure() {
                        return true;
                    }

                    @Override
                    public boolean shouldInformAdmins() {
                        return false;
                    }
                };
                CommandResultCallback callback = (success, result) -> {
                    callbackState[0] = true;
                    callbackState[1] = success;
                    resultValue[0] = result;
                };

                CommandSourceStack cmdSrc = baseSrc.withSource(captureSource).withCallback(callback);
                JsonObject cr;
                try {
                    server.getCommands().performPrefixedCommand(cmdSrc, cleanCmd);
                    cr = buildCommandResultJson(
                            cleanCmd,
                            callbackState[0],
                            callbackState[1],
                            resultValue[0],
                            successMsgs,
                            failureMsgs,
                            targetAlreadyMatching
                    );
                } catch (Throwable t) {
                    String err = t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName();
                    failureMsgs.add(err);
                    cr = buildCommandResultJson(
                            cleanCmd,
                            callbackState[0],
                            false,
                            0,
                            successMsgs,
                            failureMsgs,
                            targetAlreadyMatching
                    );
                }

                if (JsonUtil.getBool(cr, "ok", false)) {
                    postCmdSucceeded++;
                } else {
                    postCmdFailed++;
                    addWarning(warnings, "post_place_cmd failed ["
                            + JsonUtil.getString(cr, "errorKind", "COMMAND_FAILED")
                            + "]: " + cleanCmd + " -> " + JsonUtil.getString(cr, "error", "unknown"));
                }
                for (int[] coords : extractCommandBlockPositions(cleanCmd)) {
                    postCmdModifiedPositions.add(new BlockPos(coords[0], coords[1], coords[2]));
                }
                postCmdArr.add(cr);
            }
            if (!postCmdModifiedPositions.isEmpty()) {
                syncPositionsAndFlushChunks(serverLevel, postCmdModifiedPositions, true);
            }
        }

        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNs);
        JsonObject out = JsonUtil.ok();
        out.addProperty("engine", engine);
        out.addProperty("dimension", serverLevel.dimension().identifier().toString());
        out.addProperty("forcedChunks", forcedChunks);
        out.addProperty("blocksPlaced", blocksPlaced);
        out.addProperty("blockEntitiesLoaded", blockEntitiesLoaded);
        out.addProperty("placeFlags", placeFlags);
        out.addProperty("elapsedMs", elapsedMs);
        out.addProperty("postPlaceCmdsTotal", substituted.size());
        out.addProperty("postPlaceCmdsSucceeded", postCmdSucceeded);
        out.addProperty("postPlaceCmdsFailed", postCmdFailed);
        out.addProperty("postPlaceCmdsAllOk", postCmdFailed == 0);
        out.add("postPlaceCmdResults", postCmdArr);
        out.add("warnings", warnings);
        return out;
    }

    @SuppressWarnings("deprecation")
    private static BlockState resolveBlockState(
            HolderLookup<Block> blockLookup,
            String stateStr,
            Rotation rotation,
            Mirror mirror,
            JsonArray warnings) {
        BlockState parsed = null;
        try {
            BlockStateParser.BlockResult result = BlockStateParser.parseForBlock(blockLookup, stateStr, false);
            parsed = result.blockState();
        } catch (CommandSyntaxException ignored) {
            String baseId = normalizeBlockId(stateStr);
            Identifier id = Identifier.tryParse(baseId);
            if (id != null) {
                Block block = BuiltInRegistries.BLOCK.getValue(id);
                if (block != null && block != Blocks.AIR) {
                    parsed = block.defaultBlockState();
                    addWarning(warnings, "Property fallback to defaultBlockState for: " + stateStr);
                } else {
                    addWarning(warnings, "Unknown block in palette (skipped): " + stateStr);
                    return null;
                }
            } else {
                addWarning(warnings, "Invalid block identifier in palette (skipped): " + stateStr);
                return null;
            }
        }
        if (parsed != null) {
            if (mirror != Mirror.NONE) {
                parsed = parsed.mirror(mirror);
            }
            if (rotation != Rotation.NONE) {
                parsed = parsed.rotate(rotation);
            }
        }
        return parsed;
    }

    private static boolean applyBlockEntityNbt(
            ServerLevel serverLevel,
            BlockPos worldPos,
            String snbt,
            JsonArray warnings) {
        BlockEntity be = serverLevel.getBlockEntity(worldPos);
        if (be == null) {
            addWarning(warnings, "No BlockEntity at "
                    + worldPos.getX() + "," + worldPos.getY() + "," + worldPos.getZ()
                    + " for SNBT payload");
            return false;
        }
        try {
            CompoundTag tag = TagParser.parseCompoundFully(snbt);
            tag.putInt("x", worldPos.getX());
            tag.putInt("y", worldPos.getY());
            tag.putInt("z", worldPos.getZ());
            if (!tag.contains("id")) {
                Identifier beKey = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
                if (beKey != null) {
                    tag.putString("id", beKey.toString());
                }
            }
            CollectingProblemReporter reporter = new CollectingProblemReporter(
                    worldPos.getX() + "," + worldPos.getY() + "," + worldPos.getZ());
            ValueInput input = TagValueInput.create(reporter, serverLevel.registryAccess(), tag);
            be.loadWithComponents(input);
            for (String problem : reporter.problems()) {
                addWarning(warnings, "BlockEntity NBT warning " + problem);
            }
            be.setChanged();
            syncBlockAndEntityToClients(serverLevel, worldPos);
            return true;
        } catch (Throwable t) {
            addWarning(warnings, "BlockEntity NBT load failed at "
                    + worldPos.getX() + "," + worldPos.getY() + "," + worldPos.getZ()
                    + ": " + t.getMessage());
            return false;
        }
    }

    private static boolean isSetblockTargetAlreadyMatching(ServerLevel serverLevel, String cleanCmd) {
        ParsedSetblock parsed = parseSetblockTarget(cleanCmd);
        if (parsed == null) {
            return false;
        }
        BlockPos pos = new BlockPos(parsed.x(), parsed.y(), parsed.z());
        if (!isChunkLoaded(serverLevel, pos)) {
            return false;
        }
        BlockState actual = serverLevel.getBlockState(pos);
        String actualStr = serializeBlockState(actual);
        return blockMatches(parsed.stateSpec(), actualStr, true);
    }

    private static void syncBlockAndEntityToClients(ServerLevel serverLevel, BlockPos pos) {
        if (serverLevel == null || pos == null || !isChunkLoaded(serverLevel, pos)) {
            return;
        }
        BlockState state = serverLevel.getBlockState(pos);
        serverLevel.sendBlockUpdated(pos, state, state, Block.UPDATE_CLIENTS);
    }

    private static int syncPlacedBoundsAndBlockEntities(
            ServerLevel serverLevel,
            Bounds bounds,
            boolean markBeChanged,
            Collection<BlockPos> extraPositions) {
        if (serverLevel == null || bounds == null) {
            return 0;
        }
        int cMinX = bounds.minX() >> 4;
        int cMaxX = bounds.maxX() >> 4;
        int cMinZ = bounds.minZ() >> 4;
        int cMaxZ = bounds.maxZ() >> 4;
        int beCount = 0;
        Set<Long> touchedChunks = new HashSet<>();

        for (int cx = cMinX; cx <= cMaxX; cx++) {
            for (int cz = cMinZ; cz <= cMaxZ; cz++) {
                LevelChunk chunk = serverLevel.getChunkSource().getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                touchedChunks.add(ChunkPos.pack(cx, cz));
                Map<BlockPos, BlockEntity> bes = chunk.getBlockEntities();
                if (bes == null || bes.isEmpty()) {
                    continue;
                }
                for (Map.Entry<BlockPos, BlockEntity> e : bes.entrySet()) {
                    BlockPos pos = e.getKey();
                    if (pos.getX() < bounds.minX() || pos.getX() > bounds.maxX()
                            || pos.getY() < bounds.minY() || pos.getY() > bounds.maxY()
                            || pos.getZ() < bounds.minZ() || pos.getZ() > bounds.maxZ()) {
                        continue;
                    }
                    BlockEntity be = e.getValue();
                    if (be != null) {
                        if (markBeChanged) {
                            be.setChanged();
                        }
                        BlockState state = chunk.getBlockState(pos);
                        serverLevel.sendBlockUpdated(pos, state, state, Block.UPDATE_CLIENTS);
                        beCount++;
                    }
                }
            }
        }
        if (extraPositions != null) {
            for (BlockPos pos : extraPositions) {
                if (pos == null) {
                    continue;
                }
                int cx = pos.getX() >> 4;
                int cz = pos.getZ() >> 4;
                LevelChunk chunk = serverLevel.getChunkSource().getChunkNow(cx, cz);
                if (chunk == null) {
                    continue;
                }
                touchedChunks.add(ChunkPos.pack(cx, cz));
                BlockState state = chunk.getBlockState(pos);
                serverLevel.sendBlockUpdated(pos, state, state, Block.UPDATE_CLIENTS);
            }
        }
        flushChunkBroadcasts(serverLevel, touchedChunks);
        return beCount;
    }

    private static void syncPositionsAndFlushChunks(
            ServerLevel serverLevel,
            Collection<BlockPos> positions,
            boolean markBeChanged) {
        if (serverLevel == null || positions == null || positions.isEmpty()) {
            return;
        }
        Set<Long> touchedChunks = new HashSet<>();
        for (BlockPos pos : positions) {
            if (pos == null) {
                continue;
            }
            int cx = pos.getX() >> 4;
            int cz = pos.getZ() >> 4;
            LevelChunk chunk = serverLevel.getChunkSource().getChunkNow(cx, cz);
            if (chunk == null) {
                continue;
            }
            touchedChunks.add(ChunkPos.pack(cx, cz));
            if (markBeChanged) {
                BlockEntity be = chunk.getBlockEntity(pos);
                if (be != null) {
                    be.setChanged();
                }
            }
            BlockState state = chunk.getBlockState(pos);
            serverLevel.sendBlockUpdated(pos, state, state, Block.UPDATE_CLIENTS);
        }
        flushChunkBroadcasts(serverLevel, touchedChunks);
    }

    private static void flushChunkBroadcasts(ServerLevel serverLevel, Set<Long> packedChunkKeys) {
        if (serverLevel == null || packedChunkKeys == null || packedChunkKeys.isEmpty()) {
            return;
        }
        ChunkMap chunkMap = serverLevel.getChunkSource().chunkMap;
        Method getHolder = resolveChunkMapGetHolderMethod();
        if (getHolder == null) {
            return;
        }
        for (Long packed : packedChunkKeys) {
            if (packed == null) {
                continue;
            }
            try {
                Object holderObj = getHolder.invoke(chunkMap, packed.longValue());
                if (holderObj instanceof ChunkHolder holder) {
                    LevelChunk chunk = holder.getTickingChunk();
                    if (chunk != null) {
                        holder.broadcastChanges(chunk);
                    }
                }
            } catch (Throwable t) {
                LOG.debug("[oalgomind] flushChunkBroadcasts skipped for chunk {}: {}", packed, t.getMessage());
            }
        }
    }

    private static Method resolveChunkMapGetHolderMethod() {
        if (chunkMapGetHolderLookupDone) {
            return chunkMapGetHolderMethod;
        }
        synchronized (SchematicBuilderTask.class) {
            if (chunkMapGetHolderLookupDone) {
                return chunkMapGetHolderMethod;
            }
            try {
                Method m = ChunkMap.class.getDeclaredMethod("getVisibleChunkIfPresent", long.class);
                m.setAccessible(true);
                chunkMapGetHolderMethod = m;
            } catch (Throwable t) {
                LOG.debug("[oalgomind] ChunkMap.getVisibleChunkIfPresent unavailable: {}", t.getMessage());
                chunkMapGetHolderMethod = null;
            } finally {
                chunkMapGetHolderLookupDone = true;
            }
            return chunkMapGetHolderMethod;
        }
    }

    private static final class CollectingProblemReporter implements ProblemReporter {
        private final String path;
        private final List<String> problems;

        CollectingProblemReporter(String path) {
            this(path, new ArrayList<>());
        }

        private CollectingProblemReporter(String path, List<String> problems) {
            this.path = path;
            this.problems = problems;
        }

        @Override
        public ProblemReporter forChild(PathElement child) {
            String suffix = child != null ? child.get() : "?";
            String childPath = path.isEmpty() ? suffix : path + "/" + suffix;
            return new CollectingProblemReporter(childPath, problems);
        }

        @Override
        public void report(Problem problem) {
            if (problem == null || problems.size() >= MAX_WARNINGS_LISTED) {
                return;
            }
            problems.add("at (" + path + "): " + problem.descriptionWithLevel());
        }

        List<String> problems() {
            return problems;
        }
    }

    private static List<String> buildCommandFallbackQueue(
            Path schematicPath,
            SchematicSpec spec,
            BuildOptions options) {
        List<String> cmds = new ArrayList<>();
        Bounds b = computeWorldBounds(spec, options);
        if (options.forceload()) {
            cmds.add("forceload add " + b.minX() + " " + b.minZ() + " " + b.maxX() + " " + b.maxZ());
        }
        if (options.templateId() != null && !options.templateId().isBlank()) {
            String rot = options.rotation().toLowerCase(Locale.ROOT);
            String mir = options.mirror().toLowerCase(Locale.ROOT);
            cmds.add("place template " + options.templateId()
                    + " " + options.originX() + " " + options.originY() + " " + options.originZ()
                    + " " + rot + " " + mir);
        } else {
            List<String> palette = spec.palette() != null ? spec.palette() : Collections.emptyList();
            Map<String, String> blockEntities = spec.blockEntities() != null ? spec.blockEntities() : Collections.emptyMap();
            for (BlockEntry entry : orderBuildLayers(spec)) {
                String state = palette.get(entry.paletteIndex());
                int[] rel = transformRelativePos(entry.x(), entry.y(), entry.z(), options.rotation(), options.mirror());
                int wx = options.originX() + rel[0];
                int wy = options.originY() + rel[1];
                int wz = options.originZ() + rel[2];
                String snbt = blockEntities.get(entry.x() + "," + entry.y() + "," + entry.z());
                String blockArg = (snbt != null && !snbt.isBlank()) ? state + snbt : state;
                cmds.add("setblock " + wx + " " + wy + " " + wz + " " + blockArg + " replace");
            }
        }
        cmds.addAll(substituteAllCommands(
                options.postPlaceCmds(), options.originX(), options.originY(), options.originZ()));
        return cmds;
    }

    // -------------------------------------------------------------------------
    // Post-placement block-by-block verification audit
    // -------------------------------------------------------------------------

    private record ParsedPaletteEntry(
            boolean air,
            String raw,
            String baseId,
            Map<String, String> properties
    ) {
    }

    private static JsonObject verifyAgainstLevel(
            Level level,
            SchematicSpec spec,
            BuildOptions options,
            int maxMissingListed,
            int maxMismatchedListed) {
        if (level == null) {
            return JsonUtil.err("NO_LEVEL", "Level unavailable for verification");
        }
        long startNs = System.nanoTime();
        List<String> palette = spec.palette() != null ? spec.palette() : Collections.emptyList();
        ParsedPaletteEntry[] parsedPalette = new ParsedPaletteEntry[palette.size()];
        for (int i = 0; i < palette.size(); i++) {
            String raw = palette.get(i);
            boolean air = SchematicData.isAir(raw);
            if (air) {
                parsedPalette[i] = new ParsedPaletteEntry(true, raw, "", Collections.emptyMap());
            } else {
                parsedPalette[i] = new ParsedPaletteEntry(
                        false, raw, normalizeBlockId(raw), parseBlockStateProperties(raw));
            }
        }

        int total = 0;
        int matched = 0;
        int missing = 0;
        int mismatched = 0;
        int unloaded = 0;
        int chunksUnloaded = 0;
        boolean strictProps = options.strictProperties();

        JsonArray missingArr = new JsonArray();
        JsonArray mismatchedArr = new JsonArray();
        Map<String, Integer> missingById = new HashMap<>();

        // Chunk cache + mutable BlockPos eliminate repeated chunk-map lookups and allocations.
        Map<Long, LevelChunk> chunkCache = new HashMap<>();
        int lastCx = Integer.MIN_VALUE;
        int lastCz = Integer.MIN_VALUE;
        LevelChunk lastChunk = null;
        boolean hasLastChunk = false;
        BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();

        // BlockState singletons are canonical in MC registries, so IdentityHashMap caching is exact.
        IdentityHashMap<BlockState, String> baseIdCache = new IdentityHashMap<>();
        IdentityHashMap<BlockState, String> serializedCache = new IdentityHashMap<>();
        Map<String, String> blockEntities = spec.blockEntities() != null ? spec.blockEntities() : Collections.emptyMap();

        for (BlockEntry entry : spec.blocks()) {
            if (entry == null) {
                continue;
            }
            int pIdx = entry.paletteIndex();
            if (pIdx < 0 || pIdx >= parsedPalette.length) {
                continue;
            }
            ParsedPaletteEntry expected = parsedPalette[pIdx];
            if (expected.air()) {
                continue;
            }
            total++;
            int[] rel = transformRelativePos(entry.x(), entry.y(), entry.z(), options.rotation(), options.mirror());
            int wx = options.originX() + rel[0];
            int wy = options.originY() + rel[1];
            int wz = options.originZ() + rel[2];
            int cx = wx >> 4;
            int cz = wz >> 4;
            LevelChunk chunk;
            if (hasLastChunk && cx == lastCx && cz == lastCz) {
                chunk = lastChunk;
            } else {
                long key = ChunkPos.pack(cx, cz);
                if (chunkCache.containsKey(key)) {
                    chunk = chunkCache.get(key);
                } else {
                    chunk = level.hasChunk(cx, cz) ? level.getChunk(cx, cz) : null;
                    chunkCache.put(key, chunk);
                    if (chunk == null) {
                        chunksUnloaded++;
                    }
                }
                lastCx = cx;
                lastCz = cz;
                lastChunk = chunk;
                hasLastChunk = true;
            }

            if (chunk == null) {
                unloaded++;
                missing++;
                missingById.merge(expected.baseId(), 1, Integer::sum);
                if (missingArr.size() < maxMissingListed) {
                    JsonObject o = new JsonObject();
                    o.addProperty("x", wx);
                    o.addProperty("y", wy);
                    o.addProperty("z", wz);
                    o.addProperty("expected", expected.raw());
                    o.addProperty("actual", "<unloaded>");
                    missingArr.add(o);
                }
                continue;
            }

            mpos.set(wx, wy, wz);
            BlockState actual = chunk.getBlockState(mpos);
            String actualBaseId = baseIdCache.computeIfAbsent(actual, SchematicBuilderTask::resolveBlockStateId);
            boolean match;
            String actualStr = null;
            if (!baseBlockIdMatches(expected.baseId(), actualBaseId, strictProps)) {
                match = false;
            } else if (!strictProps || expected.properties().isEmpty()) {
                match = true;
            } else {
                actualStr = serializedCache.computeIfAbsent(actual, SchematicBuilderTask::serializeBlockState);
                match = blockMatches(expected.raw(), actualStr, true);
            }

            if (match) {
                matched++;
            } else if (actual.isAir()) {
                missing++;
                missingById.merge(expected.baseId(), 1, Integer::sum);
                if (missingArr.size() < maxMissingListed) {
                    JsonObject o = new JsonObject();
                    o.addProperty("x", wx);
                    o.addProperty("y", wy);
                    o.addProperty("z", wz);
                    o.addProperty("expected", expected.raw());
                    o.addProperty("actual", actualStr != null
                            ? actualStr
                            : serializedCache.computeIfAbsent(actual, SchematicBuilderTask::serializeBlockState));
                    missingArr.add(o);
                }
            } else {
                mismatched++;
                missingById.merge(expected.baseId(), 1, Integer::sum);
                if (mismatchedArr.size() < maxMismatchedListed) {
                    JsonObject o = new JsonObject();
                    o.addProperty("x", wx);
                    o.addProperty("y", wy);
                    o.addProperty("z", wz);
                    o.addProperty("expected", expected.raw());
                    o.addProperty("actual", actualStr != null
                            ? actualStr
                            : serializedCache.computeIfAbsent(actual, SchematicBuilderTask::serializeBlockState));
                    mismatchedArr.add(o);
                }
            }
        }

        int beExpected = 0;
        int bePresent = 0;
        int beMissing = 0;
        for (String key : blockEntities.keySet()) {
            String[] parts = key.split(",");
            if (parts.length != 3) {
                continue;
            }
            try {
                int lx = Integer.parseInt(parts[0].trim());
                int ly = Integer.parseInt(parts[1].trim());
                int lz = Integer.parseInt(parts[2].trim());
                int[] rel = transformRelativePos(lx, ly, lz, options.rotation(), options.mirror());
                int wx = options.originX() + rel[0];
                int wy = options.originY() + rel[1];
                int wz = options.originZ() + rel[2];
                int cx = wx >> 4;
                int cz = wz >> 4;
                long cKey = ChunkPos.pack(cx, cz);
                LevelChunk chunk;
                if (chunkCache.containsKey(cKey)) {
                    chunk = chunkCache.get(cKey);
                } else {
                    chunk = level.hasChunk(cx, cz) ? level.getChunk(cx, cz) : null;
                    chunkCache.put(cKey, chunk);
                    if (chunk == null) {
                        chunksUnloaded++;
                    }
                }
                beExpected++;
                mpos.set(wx, wy, wz);
                if (chunk != null && chunk.getBlockEntity(mpos) != null) {
                    bePresent++;
                } else {
                    beMissing++;
                }
            } catch (NumberFormatException ignored) {
                // Skip malformed local coordinate key.
            }
        }

        long elapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - startNs);
        double ratio = total == 0 ? 1.0 : (double) matched / total;
        JsonObject out = JsonUtil.ok();
        out.addProperty("name", spec.name());
        out.addProperty("originX", options.originX());
        out.addProperty("originY", options.originY());
        out.addProperty("originZ", options.originZ());
        out.addProperty("matched", matched);
        out.addProperty("total", total);
        out.addProperty("missing", missing);
        out.addProperty("mismatched", mismatched);
        out.addProperty("unloaded", unloaded);
        out.addProperty("chunksChecked", chunkCache.size());
        out.addProperty("chunksUnloaded", chunksUnloaded);
        out.addProperty("blockEntitiesExpected", beExpected);
        out.addProperty("blockEntitiesPresent", bePresent);
        out.addProperty("blockEntitiesMissing", beMissing);
        out.addProperty("strictProperties", strictProps);
        out.addProperty("matchRatio", round4(ratio));
        out.addProperty("elapsedMs", elapsedMs);
        out.addProperty("passed", missing == 0 && mismatched == 0);
        out.add("missingBlocks", missingArr);
        out.add("mismatchedBlocks", mismatchedArr);
        out.add("missingSummary", sortedCountMapToJson(missingById));
        return out;
    }

    private static String resolveBlockStateId(BlockState state) {
        if (state == null) {
            return "minecraft:air";
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return key != null ? key.toString().toLowerCase(Locale.ROOT) : "minecraft:air";
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private static JsonObject handleBuildRpc(MindContext ctx, JsonObject params) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Cannot build schematic: Minecraft client is not in a world");
        }

        String ref = readSchematicRef(params);
        Path resolved;
        SchematicSpec spec;
        try {
            SchematicData service = getOrCreateSchematicData(ctx, mc);
            resolved = service.resolve(ref);
            spec = loadSpecUnified(service, resolved);
        } catch (FileNotFoundException e) {
            return JsonUtil.err("NOT_FOUND", e.getMessage());
        } catch (IOException e) {
            return JsonUtil.err("PARSE_ERROR", e.getMessage());
        }

        BuildOptions options = parseBuildOptions(params, mc.player.blockPosition());
        SchematicSpec effectiveSpec = (options.paletteOverrides() != null && !options.paletteOverrides().isEmpty())
                ? CompanionSchematicStudio.applyPaletteOverrides(spec, options.paletteOverrides())
                : spec;
        boolean asyncExplicit = params != null && params.has("async") && !params.get("async").isJsonNull();
        boolean async = asyncExplicit ? JsonUtil.getBool(params, "async", true) : MODE_PLAYER.equals(options.mode());

        // Fast synchronous singleplayer test-mode path when called from an RPC worker thread.
        if (MODE_TEST.equals(options.mode())
                && !async
                && !options.preferCommands()
                && !mc.isSameThread()
                && mc.hasSingleplayerServer()
                && mc.getSingleplayerServer() != null) {
            IntegratedServer server = mc.getSingleplayerServer();
            long timeoutMs = Math.max(5_000L, JsonUtil.getLong(params, "timeoutMs", DEFAULT_SERVER_TIMEOUT_MS));
            try {
                CompletableFuture<JsonObject> fut = server.submit(() -> {
                    JsonObject placed = executeServerTestBuild(server, mc, resolved, effectiveSpec, options);
                    if (!JsonUtil.getBool(placed, "ok", false)) {
                        return placed;
                    }
                    if (options.verify()) {
                        ServerLevel sl = resolveServerLevel(server, mc, options.dimension());
                        JsonObject audit = verifyAgainstLevel(
                                sl, effectiveSpec, options, options.maxMissingListed(), DEFAULT_MAX_MISMATCHED_LISTED);
                        placed.add("verification", audit);
                        placed.addProperty("matched", JsonUtil.getInt(audit, "matched", 0));
                        placed.addProperty("total", JsonUtil.getInt(audit, "total", 0));
                        placed.addProperty("passed", JsonUtil.getBool(audit, "passed", false));
                        placed.add("missingBlocks", audit.getAsJsonArray("missingBlocks"));
                        placed.add("missingSummary", audit.getAsJsonObject("missingSummary"));
                        if (!options.postPlaceCmds().isEmpty()) {
                            placed.addProperty("verifiedAfterPostPlaceCmds", true);
                        }
                    }
                    placed.addProperty("mode", MODE_TEST);
                    placed.addProperty("name", effectiveSpec.name());
                    placed.addProperty("path", effectiveSpec.path());
                    placed.addProperty("originX", options.originX());
                    placed.addProperty("originY", options.originY());
                    placed.addProperty("originZ", options.originZ());
                    return placed;
                });
                JsonObject res = fut.get(timeoutMs, TimeUnit.MILLISECONDS);
                ctx.publish("schematic", JsonUtil.getBool(res, "ok", false) ? "INFO" : "ERROR",
                        buildEventPayload("build_finished", effectiveSpec.name(), options, res));
                return res;
            } catch (TimeoutException e) {
                return JsonUtil.err("TIMEOUT", "Integrated server placement timed out after " + timeoutMs + "ms");
            } catch (Exception e) {
                Throwable cause = e.getCause() != null ? e.getCause() : e;
                return JsonUtil.err("BUILD_ERROR", cause.getMessage() != null ? cause.getMessage() : cause.toString());
            }
        }

        // Non-blocking MindTask execution (player mode, async test mode, client-thread call, or MP).
        SchematicBuilderTask task = new SchematicBuilderTask(ctx, resolved, spec, options);
        boolean replaceExisting = JsonUtil.getBool(params, "replaceExisting", false);
        boolean submitted = submitToTaskManager(ctx, task, replaceExisting);
        JsonObject out = JsonUtil.ok();
        out.addProperty("taskId", task.id());
        out.addProperty("id", task.id());
        out.addProperty("submitted", submitted);
        out.addProperty("mode", options.mode());
        out.addProperty("name", spec.name());
        out.addProperty("path", spec.path());
        out.addProperty("originX", options.originX());
        out.addProperty("originY", options.originY());
        out.addProperty("originZ", options.originZ());
        out.addProperty("plannedBlocks", task.buildPlan.size());
        out.add("bom", countMapToJson(task.requiredBom));
        if (!submitted) {
            out.addProperty("warning", "TaskManager service not registered; drive task.tick(mc) manually");
        }
        return out;
    }

    private static JsonObject handleVerifyPlacedRpc(MindContext ctx, JsonObject params) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Cannot verify placement: Minecraft client is not in a world");
        }

        String ref = readSchematicRef(params);
        SchematicSpec spec;
        try {
            SchematicData service = getOrCreateSchematicData(ctx, mc);
            Path resolved = service.resolve(ref);
            spec = loadSpecUnified(service, resolved);
        } catch (FileNotFoundException e) {
            return JsonUtil.err("NOT_FOUND", e.getMessage());
        } catch (IOException e) {
            return JsonUtil.err("PARSE_ERROR", e.getMessage());
        }

        BuildOptions options = parseBuildOptions(params, mc.player.blockPosition());
        SchematicSpec effectiveSpec = (options.paletteOverrides() != null && !options.paletteOverrides().isEmpty())
                ? CompanionSchematicStudio.applyPaletteOverrides(spec, options.paletteOverrides())
                : spec;
        int maxMissing = Math.max(1, JsonUtil.getInt(params, "maxMissingListed", DEFAULT_MAX_MISSING_LISTED));
        int maxMismatch = Math.max(1, JsonUtil.getInt(params, "maxMismatchedListed", DEFAULT_MAX_MISMATCHED_LISTED));

        if (!mc.isSameThread() && mc.hasSingleplayerServer() && mc.getSingleplayerServer() != null) {
            IntegratedServer server = mc.getSingleplayerServer();
            try {
                return server.submit(() -> {
                    ServerLevel sl = resolveServerLevel(server, mc, options.dimension());
                    if (options.forceload()) {
                        forceLoadBounds(sl, computeWorldBounds(effectiveSpec, options));
                    }
                    return verifyAgainstLevel(sl, effectiveSpec, options, maxMissing, maxMismatch);
                }).get(30_000L, TimeUnit.MILLISECONDS);
            } catch (Exception e) {
                Throwable cause = e.getCause() != null ? e.getCause() : e;
                return JsonUtil.err("VERIFY_ERROR", cause.getMessage() != null ? cause.getMessage() : cause.toString());
            }
        }
        return verifyAgainstLevel(mc.level, effectiveSpec, options, maxMissing, maxMismatch);
    }

    private static JsonObject handleClearRegionRpc(MindContext ctx, JsonObject params) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Cannot clear region: Minecraft client is not in a world");
        }

        Bounds bounds;
        String schematicName = "";
        String ref = readSchematicRef(params);
        if (ref != null && !ref.isBlank()) {
            try {
                SchematicData service = getOrCreateSchematicData(ctx, mc);
                Path resolved = service.resolve(ref);
                SchematicSpec spec = loadSpecUnified(service, resolved);
                schematicName = spec.name();
                BuildOptions opts = parseBuildOptions(params, mc.player.blockPosition());
                bounds = computeWorldBounds(spec, opts);
            } catch (FileNotFoundException e) {
                return JsonUtil.err("NOT_FOUND", e.getMessage());
            } catch (IOException e) {
                return JsonUtil.err("PARSE_ERROR", e.getMessage());
            }
        } else if (params != null && params.has("x0") && params.has("x1")) {
            int x0 = JsonUtil.getInt(params, "x0", 0);
            int y0 = JsonUtil.getInt(params, "y0", 0);
            int z0 = JsonUtil.getInt(params, "z0", 0);
            int x1 = JsonUtil.getInt(params, "x1", x0);
            int y1 = JsonUtil.getInt(params, "y1", y0);
            int z1 = JsonUtil.getInt(params, "z1", z0);
            bounds = new Bounds(
                    Math.min(x0, x1), Math.min(y0, y1), Math.min(z0, z1),
                    Math.max(x0, x1), Math.max(y0, y1), Math.max(z0, z1)
            );
        } else {
            int[] origin = readOrigin(params, mc.player.blockPosition());
            int sx = Math.max(1, JsonUtil.getInt(params, "sizeX", 0));
            int sy = Math.max(1, JsonUtil.getInt(params, "sizeY", 0));
            int sz = Math.max(1, JsonUtil.getInt(params, "sizeZ", 0));
            if (sx <= 0 || sy <= 0 || sz <= 0) {
                return JsonUtil.err("INVALID_PARAMS",
                        "Provide path/name, (x0..z1), or (originX/Y/Z + sizeX/Y/Z)");
            }
            bounds = new Bounds(
                    origin[0], origin[1], origin[2],
                    origin[0] + sx - 1, origin[1] + sy - 1, origin[2] + sz - 1
            );
        }

        if (bounds.volume() > MAX_CLEAR_VOLUME) {
            return JsonUtil.err("REGION_TOO_LARGE",
                    "Region volume " + bounds.volume() + " exceeds cap " + MAX_CLEAR_VOLUME);
        }

        String fillBlockStr = JsonUtil.getString(params, "block", "minecraft:air");
        String dimension = JsonUtil.getString(params, "dimension", "");
        boolean forceload = JsonUtil.getBool(params, "forceload", true);
        boolean dropBlocks = JsonUtil.getBool(params, "dropBlocks", false);

        if (!mc.isSameThread() && mc.hasSingleplayerServer() && mc.getSingleplayerServer() != null) {
            IntegratedServer server = mc.getSingleplayerServer();
            final Bounds fb = bounds;
            final String fName = schematicName;
            try {
                JsonObject res = server.submit(() -> {
                    ServerLevel sl = resolveServerLevel(server, mc, dimension);
                    if (forceload) {
                        forceLoadBounds(sl, fb);
                    }
                    JsonArray warnings = new JsonArray();
                    BlockState fillState = resolveBlockState(
                            sl.holderLookup(Registries.BLOCK), fillBlockStr, Rotation.NONE, Mirror.NONE, warnings);
                    if (fillState == null) {
                        fillState = Blocks.AIR.defaultBlockState();
                    }
                    int cleared = 0;
                    BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
                    for (int y = fb.maxY(); y >= fb.minY(); y--) {
                        for (int z = fb.minZ(); z <= fb.maxZ(); z++) {
                            for (int x = fb.minX(); x <= fb.maxX(); x++) {
                                mpos.set(x, y, z);
                                if (dropBlocks) {
                                    sl.destroyBlock(mpos, true);
                                    cleared++;
                                } else {
                                    BlockState existing = sl.getBlockState(mpos);
                                    if (!existing.equals(fillState)) {
                                        sl.setBlock(mpos, fillState, Block.UPDATE_CLIENTS);
                                        cleared++;
                                    }
                                }
                            }
                        }
                    }
                    JsonObject o = JsonUtil.ok();
                    o.addProperty("engine", "server_level");
                    o.addProperty("name", fName);
                    o.addProperty("block", fillBlockStr);
                    o.addProperty("minX", fb.minX());
                    o.addProperty("minY", fb.minY());
                    o.addProperty("minZ", fb.minZ());
                    o.addProperty("maxX", fb.maxX());
                    o.addProperty("maxY", fb.maxY());
                    o.addProperty("maxZ", fb.maxZ());
                    o.addProperty("volume", fb.volume());
                    o.addProperty("changed", cleared);
                    o.add("warnings", warnings);
                    return o;
                }).get(30_000L, TimeUnit.MILLISECONDS);
                ctx.publish("schematic", "INFO", res.deepCopy());
                return res;
            } catch (Exception e) {
                Throwable cause = e.getCause() != null ? e.getCause() : e;
                return JsonUtil.err("CLEAR_ERROR", cause.getMessage() != null ? cause.getMessage() : cause.toString());
            }
        }

        // Command-based /fill chunked fallback (multiplayer or client-thread call).
        if (mc.player.connection == null) {
            return JsonUtil.err("NO_CONNECTION", "Player connection unavailable for /fill clear");
        }
        int fillCommands = 0;
        if (forceload) {
            mc.player.connection.sendCommand("forceload add "
                    + bounds.minX() + " " + bounds.minZ() + " " + bounds.maxX() + " " + bounds.maxZ());
        }
        String suffix = dropBlocks ? " destroy" : " replace";
        for (int x = bounds.minX(); x <= bounds.maxX(); x += FILL_CHUNK_DIM) {
            int ex = Math.min(bounds.maxX(), x + FILL_CHUNK_DIM - 1);
            for (int y = bounds.minY(); y <= bounds.maxY(); y += FILL_CHUNK_DIM) {
                int ey = Math.min(bounds.maxY(), y + FILL_CHUNK_DIM - 1);
                for (int z = bounds.minZ(); z <= bounds.maxZ(); z += FILL_CHUNK_DIM) {
                    int ez = Math.min(bounds.maxZ(), z + FILL_CHUNK_DIM - 1);
                    mc.player.connection.sendCommand(
                            "fill " + x + " " + y + " " + z + " " + ex + " " + ey + " " + ez
                                    + " " + fillBlockStr + suffix);
                    fillCommands++;
                }
            }
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("engine", "commands");
        out.addProperty("name", schematicName);
        out.addProperty("block", fillBlockStr);
        out.addProperty("minX", bounds.minX());
        out.addProperty("minY", bounds.minY());
        out.addProperty("minZ", bounds.minZ());
        out.addProperty("maxX", bounds.maxX());
        out.addProperty("maxY", bounds.maxY());
        out.addProperty("maxZ", bounds.maxZ());
        out.addProperty("volume", bounds.volume());
        out.addProperty("fillCommandsSent", fillCommands);
        ctx.publish("schematic", "INFO", out.deepCopy());
        return out;
    }

    // -------------------------------------------------------------------------
    // Internal helpers
    // -------------------------------------------------------------------------

    private void succeed(String note) {
        synchronized (status) {
            Status prev = status.get();
            if (prev == Status.SUCCEEDED || prev == Status.FAILED || prev == Status.CANCELLED) {
                return;
            }
            progress = 1.0;
            status.set(Status.SUCCEEDED);
        }
        refreshResultSnapshot();
        JsonObject payload = resultSnapshot.get().deepCopy();
        payload.addProperty("note", note);
        publishSchematicEvent("build_succeeded", "INFO", payload);
    }

    private void fail(String message) {
        synchronized (status) {
            Status prev = status.get();
            if (prev == Status.SUCCEEDED || prev == Status.FAILED || prev == Status.CANCELLED) {
                return;
            }
            errorMessage.set(message != null ? message : "unknown failure");
            status.set(Status.FAILED);
        }
        stopActiveNavigation();
        refreshResultSnapshot();
        publishSchematicEvent("build_failed", "ERROR", resultSnapshot.get().deepCopy());
    }

    private void refreshResultSnapshot() {
        JsonObject o = new JsonObject();
        o.addProperty("id", id);
        o.addProperty("mode", options.mode());
        o.addProperty("name", spec.name());
        o.addProperty("path", spec.path());
        o.addProperty("format", spec.format());
        o.addProperty("originX", options.originX());
        o.addProperty("originY", options.originY());
        o.addProperty("originZ", options.originZ());
        o.addProperty("status", status.get().name());
        o.addProperty("progress", round4(progress));
        o.addProperty("elapsedMs", Math.max(0L, System.currentTimeMillis() - createdAtMs));
        if (!errorMessage.get().isEmpty()) {
            o.addProperty("error", errorMessage.get());
        }

        if (MODE_TEST.equals(options.mode())) {
            o.addProperty("phase", testPhase.name());
            o.add("placement", testPlacementSummary.deepCopy());
            if (commandResults.size() > 0) {
                o.add("commands", commandResults.deepCopy());
            }
        } else {
            o.addProperty("phase", playerPhase.name());
            o.addProperty("cursor", cursor);
            o.addProperty("plannedBlocks", buildPlan.size());
            o.addProperty("placed", placedCount);
            o.addProperty("skippedMatching", skippedMatchingCount);
            o.addProperty("skippedMissing", skippedMissingCount);
            o.addProperty("failed", failedCount);
            o.add("requiredBom", countMapToJson(requiredBom));
            if (!initialMissingBom.isEmpty()) {
                o.add("initialMissingBom", countMapToJson(initialMissingBom));
            }
            if (!missingMaterialCounts.isEmpty()) {
                o.add("missingMaterials", sortedCountMapToJson(missingMaterialCounts));
            }
            if (missingBlocks.size() > 0) {
                o.add("missingBlocks", missingBlocks.deepCopy());
            }
            if (failedBlocks.size() > 0) {
                o.add("failedBlocks", failedBlocks.deepCopy());
            }
            if (orientationWarnings.size() > 0) {
                o.add("orientationWarnings", orientationWarnings.deepCopy());
            }
        }
        if (finalVerification != null) {
            o.add("verification", finalVerification.deepCopy());
            o.addProperty("matched", JsonUtil.getInt(finalVerification, "matched", 0));
            o.addProperty("total", JsonUtil.getInt(finalVerification, "total", 0));
            o.addProperty("passed", JsonUtil.getBool(finalVerification, "passed", false));
        }
        resultSnapshot.set(o);
    }

    private JsonObject buildStartPayload() {
        JsonObject o = new JsonObject();
        o.addProperty("taskId", id);
        o.addProperty("mode", options.mode());
        o.addProperty("name", spec.name());
        o.addProperty("originX", options.originX());
        o.addProperty("originY", options.originY());
        o.addProperty("originZ", options.originZ());
        o.addProperty("plannedBlocks", buildPlan.size());
        return o;
    }

    private static JsonObject buildEventPayload(String eventName, String name, BuildOptions opts, JsonObject res) {
        JsonObject o = res.deepCopy();
        o.addProperty("event", eventName);
        o.addProperty("name", name);
        o.addProperty("mode", opts.mode());
        return o;
    }

    private void publishSchematicEvent(String eventName, String severity, JsonObject payload) {
        try {
            JsonObject p = payload != null ? payload.deepCopy() : new JsonObject();
            p.addProperty("event", eventName);
            context.publish("schematic", severity, p);
        } catch (Throwable ignored) {
            // Event sink failures must never abort schematic building.
        }
    }

    private static List<PlacedStep> compileBuildPlan(SchematicSpec spec, BuildOptions options) {
        List<BlockEntry> ordered = orderBuildLayers(spec);
        List<String> palette = spec.palette() != null ? spec.palette() : Collections.emptyList();
        int paletteSize = palette.size();
        String[] baseIds = new String[paletteSize];
        @SuppressWarnings("unchecked")
        Map<String, String>[] propsArr = new Map[paletteSize];
        for (int i = 0; i < paletteSize; i++) {
            String raw = palette.get(i);
            if (!SchematicData.isAir(raw)) {
                baseIds[i] = normalizeBlockId(raw);
                propsArr[i] = parseBlockStateProperties(raw);
            }
        }
        List<PlacedStep> steps = new ArrayList<>(ordered.size());
        for (BlockEntry e : ordered) {
            int pIdx = e.paletteIndex();
            String rawState = palette.get(pIdx);
            int[] rel = transformRelativePos(e.x(), e.y(), e.z(), options.rotation(), options.mirror());
            steps.add(new PlacedStep(
                    e.x(), e.y(), e.z(),
                    options.originX() + rel[0],
                    options.originY() + rel[1],
                    options.originZ() + rel[2],
                    rawState,
                    baseIds[pIdx] != null ? baseIds[pIdx] : normalizeBlockId(rawState),
                    propsArr[pIdx] != null ? propsArr[pIdx] : parseBlockStateProperties(rawState)
            ));
        }
        return steps;
    }

    private static Bounds computeWorldBounds(SchematicSpec spec, BuildOptions options) {
        int sx = Math.max(1, spec.sizeX());
        int sy = Math.max(1, spec.sizeY());
        int sz = Math.max(1, spec.sizeZ());
        int minX = Integer.MAX_VALUE;
        int minY = Integer.MAX_VALUE;
        int minZ = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int maxY = Integer.MIN_VALUE;
        int maxZ = Integer.MIN_VALUE;
        int[] xs = {0, sx - 1};
        int[] ys = {0, sy - 1};
        int[] zs = {0, sz - 1};
        for (int x : xs) {
            for (int y : ys) {
                for (int z : zs) {
                    int[] rel = transformRelativePos(x, y, z, options.rotation(), options.mirror());
                    int wx = options.originX() + rel[0];
                    int wy = options.originY() + rel[1];
                    int wz = options.originZ() + rel[2];
                    if (wx < minX) minX = wx;
                    if (wy < minY) minY = wy;
                    if (wz < minZ) minZ = wz;
                    if (wx > maxX) maxX = wx;
                    if (wy > maxY) maxY = wy;
                    if (wz > maxZ) maxZ = wz;
                }
            }
        }
        return new Bounds(minX, minY, minZ, maxX, maxY, maxZ);
    }

    private static int forceLoadBounds(ServerLevel serverLevel, Bounds bounds) {
        int totalChunks = bounds.chunkCount();
        if (totalChunks > MAX_FORCELOAD_CHUNKS) {
            LOG.warn("[oalgomind] Skipping full forceload: {} chunks exceeds cap {}", totalChunks, MAX_FORCELOAD_CHUNKS);
            return 0;
        }
        int cMinX = bounds.minX() >> 4;
        int cMaxX = bounds.maxX() >> 4;
        int cMinZ = bounds.minZ() >> 4;
        int cMaxZ = bounds.maxZ() >> 4;
        int count = 0;
        for (int cx = cMinX; cx <= cMaxX; cx++) {
            for (int cz = cMinZ; cz <= cMaxZ; cz++) {
                serverLevel.setChunkForced(cx, cz, true);
                serverLevel.getChunk(cx, cz);
                count++;
            }
        }
        return count;
    }

    private static ServerLevel resolveServerLevel(IntegratedServer server, Minecraft mc, String dimensionId) {
        if (dimensionId != null && !dimensionId.isBlank()) {
            Identifier id = Identifier.tryParse(dimensionId.trim());
            if (id != null) {
                ResourceKey<Level> key = ResourceKey.create(Registries.DIMENSION, id);
                ServerLevel matched = server.getLevel(key);
                if (matched != null) {
                    return matched;
                }
            }
        }
        if (mc != null && mc.level != null) {
            ServerLevel current = server.getLevel(mc.level.dimension());
            if (current != null) {
                return current;
            }
        }
        return server.overworld();
    }

    private static SchematicSpec loadSpecUnified(SchematicData service, Path resolved) throws IOException {
        if (resolved != null && resolved.getFileName() != null
                && resolved.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".json")) {
            return CompanionSchematicStudio.loadSchematic(resolved);
        }
        return service.parseCached(resolved);
    }

    private static SchematicData getOrCreateSchematicData(MindContext ctx, Minecraft mc) {
        SchematicData service = ctx.findService(SchematicData.class).orElseGet(() -> SchematicData.register(ctx));
        if (mc != null && mc.gameDirectory != null) {
            Path gameSchemDir = mc.gameDirectory.toPath().resolve("schematics");
            if (Files.isDirectory(gameSchemDir)) {
                service.addSearchDir(gameSchemDir);
            }
            Path studioSchemDir = mc.gameDirectory.toPath().resolve("config").resolve("oalgomind").resolve("schematics");
            if (Files.isDirectory(studioSchemDir)) {
                service.addSearchDir(studioSchemDir);
            }
        }
        return service;
    }

    private static boolean submitToTaskManager(MindContext ctx, MindTask task, boolean replaceSameType) {
        // Resolve TaskManager reflectively to avoid hard coupling with concurrent thread classes.
        try {
            Class<?> tmClass = Class.forName(
                    "com.oalgocraft.mind.core.TaskManager", false, SchematicBuilderTask.class.getClassLoader());
            Optional<?> tmOpt = ctx.findService(tmClass);
            if (tmOpt.isPresent()) {
                Method submit = tmClass.getMethod("submit", MindTask.class, boolean.class);
                submit.invoke(tmOpt.get(), task, replaceSameType);
                return true;
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind] Could not submit SchematicBuilderTask to TaskManager: {}", t.getMessage());
        }
        return false;
    }

    private static BuildOptions parseBuildOptions(JsonObject params, BlockPos fallbackOrigin) {
        int[] origin = readOrigin(params, fallbackOrigin);
        String rawMode = JsonUtil.getString(params, "mode", MODE_TEST).trim().toLowerCase(Locale.ROOT);
        String mode = MODE_PLAYER.equals(rawMode) ? MODE_PLAYER : MODE_TEST;
        String rotation = normalizeRotationKey(JsonUtil.getString(params, "rotation", "NONE"));
        String mirror = normalizeMirrorKey(JsonUtil.getString(params, "mirror", "NONE"));
        List<String> postCmds = readStringList(params, "postPlaceCmds", "post_place_cmds");
        Map<String, String> paletteOverrides = readStringMap(params, "palette", "paletteOverrides");
        return new BuildOptions(
                mode,
                origin[0],
                origin[1],
                origin[2],
                JsonUtil.getString(params, "dimension", ""),
                rotation,
                mirror,
                JsonUtil.getBool(params, "ignoreEntities", true),
                JsonUtil.getBool(params, "knownShape", false),
                JsonUtil.getBool(params, "updateNeighbors", false),
                JsonUtil.getBool(params, "skipMatching", true),
                JsonUtil.getBool(params, "strictProperties", false),
                JsonUtil.getBool(params, "forceload", true),
                JsonUtil.getBool(params, "verify", true),
                JsonUtil.getBool(params, "preferDirectSpec", false),
                JsonUtil.getBool(params, "preferCommands", false),
                JsonUtil.getBool(params, "waitForMaterials", false),
                JsonUtil.getBool(params, "failOnMissing", false),
                JsonUtil.getBool(params, "allowDig", false),
                JsonUtil.getBool(params, "allowPlace", false),
                JsonUtil.getBool(params, "allowFly", false),
                JsonUtil.getBool(params, "allowMaterialSubstitution", false),
                Math.max(0, JsonUtil.getInt(params, "verifyDelayTicks", 2)),
                Math.max(0, JsonUtil.getInt(params, "maxRetriesPerBlock", DEFAULT_MAX_RETRIES_PER_BLOCK)),
                Math.max(1, JsonUtil.getInt(params, "maxMissingListed", DEFAULT_MAX_MISSING_LISTED)),
                Math.max(1, JsonUtil.getInt(params, "commandsPerTick", DEFAULT_COMMANDS_PER_TICK)),
                Math.max(2.0, Math.min(5.0, JsonUtil.getDouble(params, "placeReach", DEFAULT_PLACE_REACH))),
                JsonUtil.getString(params, "templateId", ""),
                postCmds,
                paletteOverrides
        );
    }

    private static Map<String, String> readStringMap(JsonObject params, String key1, String key2) {
        if (params == null) {
            return Collections.emptyMap();
        }
        JsonElement el = params.has(key1) ? params.get(key1) : params.get(key2);
        if (el == null || !el.isJsonObject()) {
            return Collections.emptyMap();
        }
        Map<String, String> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonElement> e : el.getAsJsonObject().entrySet()) {
            if (e.getKey() != null && !e.getKey().isBlank()
                    && e.getValue() != null && e.getValue().isJsonPrimitive()) {
                String val = e.getValue().getAsString().trim();
                if (!val.isEmpty()) {
                    out.put(e.getKey().trim(), val);
                }
            }
        }
        return out.isEmpty() ? Collections.emptyMap() : Collections.unmodifiableMap(out);
    }

    private static int[] readOrigin(JsonObject params, BlockPos fallback) {
        int fx = fallback != null ? fallback.getX() : 0;
        int fy = fallback != null ? fallback.getY() : 64;
        int fz = fallback != null ? fallback.getZ() : 0;
        if (params == null) {
            return new int[]{fx, fy, fz};
        }
        if (params.has("origin")) {
            JsonElement el = params.get("origin");
            if (el.isJsonObject()) {
                JsonObject o = el.getAsJsonObject();
                return new int[]{
                        JsonUtil.getInt(o, "x", fx),
                        JsonUtil.getInt(o, "y", fy),
                        JsonUtil.getInt(o, "z", fz)
                };
            }
            if (el.isJsonArray() && el.getAsJsonArray().size() >= 3) {
                JsonArray a = el.getAsJsonArray();
                return new int[]{a.get(0).getAsInt(), a.get(1).getAsInt(), a.get(2).getAsInt()};
            }
        }
        int x = params.has("originX") ? JsonUtil.getInt(params, "originX", fx) : JsonUtil.getInt(params, "x", fx);
        int y = params.has("originY") ? JsonUtil.getInt(params, "originY", fy) : JsonUtil.getInt(params, "y", fy);
        int z = params.has("originZ") ? JsonUtil.getInt(params, "originZ", fz) : JsonUtil.getInt(params, "z", fz);
        return new int[]{x, y, z};
    }

    private static String readSchematicRef(JsonObject params) {
        String ref = JsonUtil.getString(params, "path", null);
        if (ref == null || ref.isBlank()) {
            ref = JsonUtil.getString(params, "name", null);
        }
        return ref;
    }

    private static List<String> readStringList(JsonObject params, String key1, String key2) {
        if (params == null) {
            return Collections.emptyList();
        }
        JsonElement el = params.has(key1) ? params.get(key1) : params.get(key2);
        if (el == null || !el.isJsonArray()) {
            return Collections.emptyList();
        }
        List<String> out = new ArrayList<>();
        for (JsonElement item : el.getAsJsonArray()) {
            if (item != null && item.isJsonPrimitive()) {
                String s = item.getAsString();
                if (!s.isBlank()) {
                    out.add(s);
                }
            }
        }
        return out;
    }

    private static Rotation toMcRotation(String key) {
        return switch (normalizeRotationKey(key)) {
            case "CLOCKWISE_90" -> Rotation.CLOCKWISE_90;
            case "CLOCKWISE_180" -> Rotation.CLOCKWISE_180;
            case "COUNTERCLOCKWISE_90" -> Rotation.COUNTERCLOCKWISE_90;
            default -> Rotation.NONE;
        };
    }

    private static Mirror toMcMirror(String key) {
        return switch (normalizeMirrorKey(key)) {
            case "LEFT_RIGHT" -> Mirror.LEFT_RIGHT;
            case "FRONT_BACK" -> Mirror.FRONT_BACK;
            default -> Mirror.NONE;
        };
    }

    private static String serializeBlockState(BlockState state) {
        if (state == null) {
            return "minecraft:air";
        }
        try {
            return BlockStateParser.serialize(state);
        } catch (Throwable ignored) {
            Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
            return key != null ? key.toString() : "minecraft:air";
        }
    }

    private static String resolveItemId(Item item) {
        if (item == null) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(item);
        return key != null ? key.toString() : "";
    }

    private static int countNonAir(SchematicSpec spec) {
        return SchematicData.countNonAir(spec);
    }

    private static boolean isChunkLoaded(Level level, BlockPos pos) {
        return level != null && pos != null && level.hasChunk(pos.getX() >> 4, pos.getZ() >> 4);
    }

    private static String stripLeadingSlash(String cmd) {
        if (cmd == null) {
            return "";
        }
        String trimmed = cmd.trim();
        return trimmed.startsWith("/") ? trimmed.substring(1).trim() : trimmed;
    }

    private static void addWarning(JsonArray warnings, String message) {
        if (warnings.size() < MAX_WARNINGS_LISTED && message != null) {
            warnings.add(message);
        }
    }

    private static JsonObject countMapToJson(Map<String, Integer> map) {
        JsonObject o = new JsonObject();
        if (map != null) {
            for (Map.Entry<String, Integer> e : map.entrySet()) {
                o.addProperty(e.getKey(), e.getValue());
            }
        }
        return o;
    }

    private static JsonObject sortedCountMapToJson(Map<String, Integer> map) {
        if (map == null || map.isEmpty()) {
            return new JsonObject();
        }
        List<Map.Entry<String, Integer>> sorted = new ArrayList<>(map.entrySet());
        sorted.sort(Comparator.comparingInt(Map.Entry<String, Integer>::getValue)
                .reversed()
                .thenComparing(Map.Entry::getKey));
        JsonObject o = new JsonObject();
        for (Map.Entry<String, Integer> e : sorted) {
            o.addProperty(e.getKey(), e.getValue());
        }
        return o;
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private static double round4(double v) {
        return Math.round(v * 10000.0) / 10000.0;
    }
}
