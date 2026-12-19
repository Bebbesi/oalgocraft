package com.oalgocraft.playtest;

import com.mojang.serialization.DataResult;
import com.oalgocraft.playtest.mixin.guard.MenuTypeAccessor;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.lang.reflect.Array;
import java.lang.reflect.Field;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalInt;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.Tag;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.RegistryOps;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ChunkHolder;
import net.minecraft.server.level.ChunkTrackingView;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.ProblemReporter;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.MenuProvider;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.storage.TagValueInput;
import net.minecraft.world.level.storage.loot.LootParams;
import net.minecraft.world.level.storage.loot.LootTable;
import net.minecraft.world.level.storage.loot.parameters.LootContextParamSets;
import net.minecraft.world.level.storage.loot.parameters.LootContextParams;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.event.server.ServerStoppingEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.network.ExtendedMenuSupplier;
import net.neoforged.neoforge.network.connection.ConnectionType;
import net.neoforged.neoforge.transfer.ResourceHandler;
import net.neoforged.neoforge.transfer.energy.EnergyHandler;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import net.neoforged.neoforge.transfer.item.ItemResource;

/**
 * Batched, crash-resumable automated playtest state machine driven by {@link ServerTickEvent.Post}.
 */
public final class PlaytestRunner {
    private static final List<String> PHASE_ORDER = List.of(
            "fluids",
            "recipes",
            "creative_tabs",
            "items",
            "blocks",
            "entities",
            "dimensions"
    );
    private static final Direction[] ALL_SIDES = {
            null, Direction.DOWN, Direction.UP, Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST
    };

    private enum Stage {
        WAITING_FOR_PLAYER,
        INITIAL_DELAY,
        FLUIDS,
        RECIPES,
        CREATIVE_TABS,
        ITEMS_SERVER,
        ITEMS_CLIENT_TOOLTIPS,
        BLOCKS,
        ENTITIES,
        DIMENSIONS,
        DONE
    }

    private enum BlockSub {
        PLACE_BATCH,
        WAIT_TICKS,
        WAIT_CLIENT_BE_SYNC,
        INSPECT_AND_QUEUE_MENUS,
        OPEN_NEXT_MENU,
        WAIT_MENU_RENDER,
        WAIT_MENU_CLOSE,
        TEARDOWN_BATCH
    }

    private enum EntitySub {
        SPAWN_BATCH,
        WAIT_TICKS,
        LOOT_AND_DISCARD
    }

    private record PlacedBlock(BlockPos pos, String id, Block block) {
    }

    private record PendingMenu(String id, BlockPos pos, MenuProvider provider) {
    }

    private record SpawnedEntity(int entityId, Entity entity, EntityType<?> type, String id) {
    }

    private Stage stage = Stage.WAITING_FOR_PLAYER;
    private int waitTicks;
    private int initialClientTickBaseline = -1;
    private int initialClientWaitTicks;
    private long startMillis;
    private boolean finished;
    private boolean clientPresent;

    private String resumePhase;
    private int resumeIndex = -1;
    private boolean resumeConsumed;

    // Phase cursors
    private List<Identifier> fluidIds;
    private int fluidCursor;

    private List<RecipeHolder<?>> recipes;
    private int recipeCursor;

    private List<Identifier> itemIds;
    private int itemCursor;

    private static final int BLOCK_HEAP_LOG_INTERVAL = 256;
    private static final int MAX_CLIENT_BE_SYNC_DIAG_LOGS = 3;
    private static final int CLEAN_SYNC_RESET_STREAK = 20;
    static final double ARENA_PERCH_X = 16.0;
    static final double ARENA_PERCH_Y = PlaytestConfig.ARENA_ORIGIN_Y + 8.0;
    static final double ARENA_PERCH_Z = 4.0;

    private List<Identifier> entityBlockIds;
    private int blockCursor;
    private int nextBlockHeapLog = BLOCK_HEAP_LOG_INTERVAL;
    private int clientBeSyncDiagCount;
    private int cleanClientBeSyncStreak;
    private int lastChunkMismatch00;
    private int lastChunkMismatch10;
    private int firstTimeoutBatch = -1;
    private BlockSub blockSub = BlockSub.PLACE_BATCH;
    private final List<PlacedBlock> activeBatchBlocks = new ArrayList<>();
    private final Deque<PendingMenu> pendingMenus = new ArrayDeque<>();
    private PendingMenu currentMenu;
    private int menuWaitTicks;
    private long menuWaitStartNanos;
    private boolean playerMovedForMenu;
    private boolean arenaBuilt;

    private List<Identifier> entityTypeIds;
    private int entityCursor;
    private EntitySub entitySub = EntitySub.SPAWN_BATCH;
    private final List<SpawnedEntity> activeBatchEntities = new ArrayList<>();
    private boolean cagesBuilt;

    private List<ResourceKey<Level>> dimKeys;
    private int dimCursor;
    private ResourceKey<Level> currentDimKey;
    private boolean dimWaiting;

    public void onServerStopping(ServerStoppingEvent event) {
        if (!finished && PlaytestState.active) {
            PlaytestLogger log = PlaytestLogger.get();
            String msg = "Server stopping before playtest completion at stage=" + stage
                    + " " + PlaytestLogger.heapTelemetry();
            log.progress(msg, true);
            PlaytestLogger.LOG.warn("[playtest] {}", msg);
            log.writeReport(PHASE_ORDER, System.currentTimeMillis() - startMillis);
        }
        clearPhaseState();
        PlaytestState.reset();
        stage = Stage.DONE;
        finished = true;
    }

    public void onServerTick(ServerTickEvent.Post event) {
        if (finished) {
            return;
        }
        MinecraftServer server = event.getServer();
        ServerPlayer player = firstPlayer(server);
        if (player == null) {
            return;
        }
        try {
            tickMachine(server, player);
        } catch (Throwable t) {
            if (PlaytestLogger.isFatalError(t)) {
                abortOnFatalError(
                        stage.name().toLowerCase(),
                        currentPhaseIndex(),
                        PlaytestState.currentEntryId,
                        "runner_tick",
                        t
                );
            }
            PlaytestLogger.get().recordFailure(stage.name().toLowerCase(), PlaytestState.currentEntryId, "runner_tick", t);
            PlaytestLogger.get().progress("Unexpected runner exception in " + stage + "; advancing.", true);
            advanceStageAfterError(server, player);
        }
    }

    private void tickMachine(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        switch (stage) {
            case WAITING_FOR_PLAYER -> {
                startMillis = System.currentTimeMillis();
                clientPresent = !server.isDedicatedServer();
                PlaytestState.reset();
                PlaytestState.active = true;
                if (PlaytestConfig.RESET_CHECKPOINT) {
                    log.resetRunFiles();
                } else {
                    PlaytestLogger.Checkpoint cp = log.loadCheckpoint();
                    if (cp != null) {
                        resumePhase = cp.phase();
                        resumeIndex = cp.index();
                        log.recordFailure(cp.phase(), cp.id(), "SUSPECT_CRASH", "JvmCrashOrAbort",
                                "Previous run ended on checkpoint " + cp.phase() + ":" + cp.index() + ":" + cp.id());
                        log.progress("Resuming after checkpoint " + cp.phase() + ":" + cp.index() + ":" + cp.id(), true);
                    }
                }
                waitTicks = PlaytestConfig.INITIAL_DELAY_TICKS;
                initialClientTickBaseline = -1;
                initialClientWaitTicks = 0;
                stage = Stage.INITIAL_DELAY;
                log.progress("Playtest scheduled; waiting " + waitTicks + " ticks before start.", true);
            }
            case INITIAL_DELAY -> {
                if (waitTicks > 0) {
                    waitTicks--;
                    return;
                }
                if (clientPresent) {
                    int observed = PlaytestState.clientTicksObserved();
                    if (initialClientTickBaseline < 0) {
                        initialClientTickBaseline = observed;
                        initialClientWaitTicks = 0;
                        log.progress("Initial delay elapsed; waiting for "
                                + PlaytestConfig.INITIAL_CLIENT_TICKS_REQUIRED
                                + " client ticks before start (observed=" + observed + ").", true);
                        return;
                    }
                    int delta = observed - initialClientTickBaseline;
                    if (!isInitialClientReady(true, delta)) {
                        initialClientWaitTicks++;
                        if ((initialClientWaitTicks % 200) == 0) {
                            log.progress("Waiting for client ticks before start: "
                                    + delta + "/" + PlaytestConfig.INITIAL_CLIENT_TICKS_REQUIRED
                                    + " (extraServerTicks=" + initialClientWaitTicks + ").", true);
                        }
                        return;
                    }
                    log.progress("Client ready after initial delay (clientTicks=" + delta
                            + ", extraServerTicks=" + initialClientWaitTicks + ").", true);
                }
                preparePlayerAndArena(server, player);
                if (clientPresent) {
                    PlaytestState.dismissInitialScreenRequested = true;
                }
                enterNextEnabledPhase(server, player, 0);
            }
            case FLUIDS -> stepFluids(server, player);
            case RECIPES -> stepRecipes(server);
            case CREATIVE_TABS -> stepCreativeTabs(server, player);
            case ITEMS_SERVER -> stepItemsServer(server, player);
            case ITEMS_CLIENT_TOOLTIPS -> stepItemsClientTooltips(server, player);
            case BLOCKS -> stepBlocks(server, player);
            case ENTITIES -> stepEntities(server, player);
            case DIMENSIONS -> stepDimensions(server, player);
            case DONE -> {
                finished = true;
                PlaytestState.active = false;
            }
        }
    }

    private void preparePlayerAndArena(MinecraftServer server, ServerPlayer player) {
        ServerLevel overworld = server.overworld();
        for (int cx = -1; cx <= 3; cx++) {
            for (int cz = -1; cz <= 3; cz++) {
                overworld.setChunkForced(cx, cz, true);
            }
        }
        player.setGameMode(GameType.CREATIVE);
        player.getAbilities().invulnerable = true;
        player.getAbilities().mayfly = true;
        player.getAbilities().flying = true;
        player.onUpdateAbilities();
        if (player.level() != overworld) {
            player.teleportTo(overworld, ARENA_PERCH_X, ARENA_PERCH_Y, ARENA_PERCH_Z, Set.of(), 0.0f, 60.0f, false);
        } else {
            player.teleportTo(ARENA_PERCH_X, ARENA_PERCH_Y, ARENA_PERCH_Z);
        }
    }

    private void enterNextEnabledPhase(MinecraftServer server, ServerPlayer player, int startIdx) {
        PlaytestLogger log = PlaytestLogger.get();
        for (int i = startIdx; i < PHASE_ORDER.size(); i++) {
            String phase = PHASE_ORDER.get(i);
            if (!PlaytestConfig.isPhaseEnabled(phase)) {
                log.progress("Skipping disabled phase: " + phase, true);
                continue;
            }
            if (resumePhase != null && !resumeConsumed && !resumePhase.equals(phase)) {
                log.progress("Skipping already-completed phase before checkpoint: " + phase, true);
                continue;
            }
            PlaytestState.currentPhase = phase;
            log.progress("=== PHASE START: " + phase + " " + PlaytestLogger.heapTelemetry() + " ===", true);
            switch (phase) {
                case "fluids" -> {
                    fluidIds = sortedIds(BuiltInRegistries.FLUID.keySet());
                    fluidCursor = consumeResumeIndex("fluids");
                    stage = Stage.FLUIDS;
                }
                case "recipes" -> {
                    recipes = new ArrayList<>(server.getRecipeManager().getRecipes());
                    recipes.sort(Comparator.comparing(r -> r.id().identifier().toString()));
                    recipeCursor = consumeResumeIndex("recipes");
                    stage = Stage.RECIPES;
                }
                case "creative_tabs" -> {
                    if (!clientPresent) {
                        log.progress("creative_tabs skipped (dedicated server)", true);
                        continue;
                    }
                    consumeResumeIndex("creative_tabs");
                    PlaytestState.clientInitPhaseDone = false;
                    PlaytestState.clientInitPhaseRequested = true;
                    waitTicks = 1200;
                    stage = Stage.CREATIVE_TABS;
                }
                case "items" -> {
                    itemIds = sortedIds(BuiltInRegistries.ITEM.keySet());
                    itemCursor = consumeResumeIndex("items");
                    stage = Stage.ITEMS_SERVER;
                }
                case "blocks" -> {
                    entityBlockIds = new ArrayList<>();
                    for (Identifier id : BuiltInRegistries.BLOCK.keySet()) {
                        Block b = BuiltInRegistries.BLOCK.getValue(id);
                        if (b instanceof EntityBlock) {
                            entityBlockIds.add(id);
                        }
                    }
                    entityBlockIds.sort(Comparator.comparing(Identifier::toString));
                    blockCursor = consumeResumeIndex("blocks");
                    nextBlockHeapLog = ((blockCursor / BLOCK_HEAP_LOG_INTERVAL) + 1) * BLOCK_HEAP_LOG_INTERVAL;
                    clientBeSyncDiagCount = 0;
                    cleanClientBeSyncStreak = 0;
                    lastChunkMismatch00 = 0;
                    lastChunkMismatch10 = 0;
                    firstTimeoutBatch = -1;
                    blockSub = BlockSub.PLACE_BATCH;
                    ensureArenaFloor(server.overworld());
                    log.progress("blocks discovered EntityBlock count=" + entityBlockIds.size(), true);
                    stage = Stage.BLOCKS;
                }
                case "entities" -> {
                    entityTypeIds = sortedIds(BuiltInRegistries.ENTITY_TYPE.keySet());
                    entityCursor = consumeResumeIndex("entities");
                    entitySub = EntitySub.SPAWN_BATCH;
                    ensureArenaFloor(server.overworld());
                    ensureEntityCages(server.overworld());
                    log.progress("entities discovered EntityType count=" + entityTypeIds.size(), true);
                    stage = Stage.ENTITIES;
                }
                case "dimensions" -> {
                    clearEntityCages(server.overworld());
                    clearArenaFloor(server.overworld());
                    dimKeys = new ArrayList<>();
                    for (ResourceKey<Level> key : server.levelKeys()) {
                        if (!Level.OVERWORLD.equals(key)) {
                            dimKeys.add(key);
                        }
                    }
                    dimKeys.sort(Comparator.comparing(k -> k.identifier().toString()));
                    dimCursor = consumeResumeIndex("dimensions");
                    dimWaiting = false;
                    log.progress("dimensions discovered non-overworld count=" + dimKeys.size(), true);
                    stage = Stage.DIMENSIONS;
                }
                default -> {
                    continue;
                }
            }
            return;
        }
        completeRun(server, player);
    }

    private int consumeResumeIndex(String phase) {
        if (resumePhase != null && !resumeConsumed && resumePhase.equals(phase)) {
            resumeConsumed = true;
            return Math.max(0, resumeIndex + 1);
        }
        return 0;
    }

    private void stepFluids(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        int end = Math.min(fluidCursor + 200, fluidIds.size());
        for (int i = fluidCursor; i < end; i++) {
            Identifier id = fluidIds.get(i);
            String keyStr = id.toString();
            PlaytestState.currentEntryId = keyStr;
            log.saveCheckpoint("fluids", i, keyStr);
            try {
                Fluid fluid = BuiltInRegistries.FLUID.getValue(id);
                if (fluid == null) {
                    continue;
                }
                fluid.defaultFluidState();
                fluid.getBucket();
                fluid.getExtendedProperties();
                if (fluid != Fluids.EMPTY) {
                    FluidStack fs = new FluidStack(fluid, 1000);
                    fluid.getBucket(fs);
                }
                log.recordPass("fluids");
            } catch (Throwable t) {
                recordOrAbort("fluids", i, keyStr, "fluid_check", t);
            }
            log.progress("fluids " + (i + 1) + "/" + fluidIds.size() + " " + keyStr, false);
        }
        fluidCursor = end;
        if (fluidCursor >= fluidIds.size()) {
            int count = fluidIds.size();
            fluidIds = null;
            endPhaseAndGc(log, "fluids (" + count + ")");
            enterNextEnabledPhase(server, player, 1);
        }
    }

    private void stepRecipes(MinecraftServer server) {
        PlaytestLogger log = PlaytestLogger.get();
        RegistryAccess registries = server.registryAccess();
        ByteBuf raw = Unpooled.buffer(256);
        try {
            RegistryFriendlyByteBuf buf = new RegistryFriendlyByteBuf(raw, registries, ConnectionType.NEOFORGE);
            int end = Math.min(recipeCursor + PlaytestConfig.RECIPE_BATCH_PER_TICK, recipes.size());
            for (int i = recipeCursor; i < end; i++) {
                RecipeHolder<?> holder = recipes.get(i);
                String keyStr = holder.id().identifier().toString();
                PlaytestState.currentEntryId = keyStr;
                if ((i % 100) == 0) {
                    log.saveCheckpoint("recipes", i, keyStr);
                }
                try {
                    Recipe<?> recipe = holder.value();
                    recipe.placementInfo();
                    recipe.recipeBookCategory();
                    recipe.showNotification();
                    raw.clear();
                    RecipeHolder.STREAM_CODEC.encode(buf, holder);
                    RecipeHolder.STREAM_CODEC.decode(buf);
                    log.recordPass("recipes");
                } catch (UnsupportedOperationException ignored) {
                    log.recordSkip("recipes");
                } catch (Throwable t) {
                    recordOrAbort("recipes", i, keyStr, "recipe_check", t);
                }
            }
            recipeCursor = end;
        } finally {
            raw.release();
        }
        if (recipeCursor % 5000 == 0 || recipeCursor >= recipes.size()) {
            log.progress("recipes " + recipeCursor + "/" + recipes.size(), true);
        }
        if (recipeCursor >= recipes.size()) {
            int count = recipes.size();
            recipes = null;
            endPhaseAndGc(log, "recipes (" + count + ")");
            enterNextEnabledPhase(server, firstPlayer(server), 2);
        }
    }

    private void stepCreativeTabs(MinecraftServer server, ServerPlayer player) {
        if (PlaytestState.clientInitPhaseDone) {
            endPhaseAndGc(PlaytestLogger.get(), "creative_tabs");
            enterNextEnabledPhase(server, player, 3);
            return;
        }
        if (waitTicks-- <= 0) {
            PlaytestLogger.get().recordFailure("creative_tabs", "timeout", "client_init_wait",
                    "Timeout", "Client init phase did not complete within 1200 ticks");
            PlaytestState.clientInitPhaseRequested = false;
            endPhaseAndGc(PlaytestLogger.get(), "creative_tabs (timeout)");
            enterNextEnabledPhase(server, player, 3);
        }
    }

    private void stepItemsServer(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        RegistryAccess registries = server.registryAccess();
        RegistryOps<Tag> ops = RegistryOps.create(NbtOps.INSTANCE, registries);
        ByteBuf raw = Unpooled.buffer(256);
        try {
            RegistryFriendlyByteBuf buf = new RegistryFriendlyByteBuf(raw, registries, ConnectionType.NEOFORGE);
            int end = Math.min(itemCursor + PlaytestConfig.ITEM_BATCH_PER_TICK, itemIds.size());
            for (int i = itemCursor; i < end; i++) {
                Identifier id = itemIds.get(i);
                String keyStr = id.toString();
                PlaytestState.currentEntryId = keyStr;
                if ((i % 100) == 0) {
                    log.saveCheckpoint("items", i, keyStr);
                }
                Item item = BuiltInRegistries.ITEM.getValue(id);
                if (item == null || item == Items.AIR) {
                    log.recordSkip("items");
                    continue;
                }
                ItemStack stack;
                try {
                    stack = new ItemStack(item);
                } catch (Throwable t) {
                    recordOrAbort("items", i, keyStr, "new_item_stack", t);
                    continue;
                }
                if (stack.isEmpty()) {
                    log.recordSkip("items");
                    continue;
                }
                boolean ok = true;
                try {
                    DataResult<Tag> encoded = ItemStack.CODEC.encodeStart(ops, stack);
                    if (encoded.error().isPresent()) {
                        log.recordFailure("items", keyStr, "codec_encode", "CodecError", encoded.error().get().message());
                        ok = false;
                    } else {
                        DataResult<ItemStack> decoded = ItemStack.CODEC.parse(ops, encoded.getOrThrow());
                        if (decoded.error().isPresent()) {
                            log.recordFailure("items", keyStr, "codec_decode", "CodecError", decoded.error().get().message());
                            ok = false;
                        }
                    }
                } catch (Throwable t) {
                    recordOrAbort("items", i, keyStr, "codec_roundtrip", t);
                    ok = false;
                }
                try {
                    raw.clear();
                    ItemStack.STREAM_CODEC.encode(buf, stack);
                    ItemStack.STREAM_CODEC.decode(buf);
                } catch (Throwable t) {
                    recordOrAbort("items", i, keyStr, "stream_codec_roundtrip", t);
                    ok = false;
                }
                if (ok) {
                    log.recordPass("items");
                }
            }
            itemCursor = end;
        } finally {
            raw.release();
        }
        if (itemCursor % 5000 == 0 || itemCursor >= itemIds.size()) {
            log.progress("items(server_codecs) " + itemCursor + "/" + itemIds.size(), true);
        }
        if (itemCursor >= itemIds.size()) {
            itemIds = null;
            if (clientPresent) {
                PlaytestState.clientTooltipPhaseDone = false;
                PlaytestState.clientTooltipPhaseRequested = true;
                waitTicks = 6000;
                stage = Stage.ITEMS_CLIENT_TOOLTIPS;
            } else {
                endPhaseAndGc(log, "items");
                enterNextEnabledPhase(server, player, 4);
            }
        }
    }

    private void stepItemsClientTooltips(MinecraftServer server, ServerPlayer player) {
        if (PlaytestState.clientTooltipPhaseDone) {
            itemIds = null;
            endPhaseAndGc(PlaytestLogger.get(), "items");
            enterNextEnabledPhase(server, player, 4);
            return;
        }
        if (waitTicks-- <= 0) {
            PlaytestLogger.get().recordFailure("items", "timeout", "client_tooltip_wait",
                    "Timeout", "Client tooltip sweep timed out");
            PlaytestState.clientTooltipPhaseRequested = false;
            itemIds = null;
            endPhaseAndGc(PlaytestLogger.get(), "items (timeout)");
            enterNextEnabledPhase(server, player, 4);
        }
    }

    private void stepBlocks(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        ServerLevel level = server.overworld();
        switch (blockSub) {
            case PLACE_BATCH -> {
                if (blockCursor >= entityBlockIds.size()) {
                    int count = entityBlockIds.size();
                    entityBlockIds = null;
                    activeBatchBlocks.clear();
                    pendingMenus.clear();
                    currentMenu = null;
                    endPhaseAndGc(log, "blocks (" + count + ")");
                    enterNextEnabledPhase(server, player, 5);
                    return;
                }
                activeBatchBlocks.clear();
                pendingMenus.clear();
                int slot = 0;
                while (slot < PlaytestConfig.BATCH_SIZE && blockCursor < entityBlockIds.size()) {
                    int idx = blockCursor++;
                    Identifier id = entityBlockIds.get(idx);
                    String keyStr = id.toString();
                    PlaytestState.currentEntryId = keyStr;
                    log.saveCheckpoint("blocks", idx, keyStr);
                    if (PlaytestConfig.shouldSkipBlockPlace(keyStr)) {
                        log.recordSkip("blocks");
                        log.progress("blocks SKIP_SAFETY " + keyStr, false);
                        continue;
                    }
                    Block block = BuiltInRegistries.BLOCK.getValue(id);
                    if (block == null || block == Blocks.AIR) {
                        log.recordSkip("blocks");
                        continue;
                    }
                    BlockPos pos = new BlockPos(PlaytestConfig.slotX(slot), PlaytestConfig.ARENA_ORIGIN_Y, PlaytestConfig.slotZ(slot));
                    PlaytestState.ARENA_BLOCKS.put(pos.asLong(), keyStr);
                    try {
                        BlockState state = block.defaultBlockState();
                        level.setBlock(pos, state, Block.UPDATE_ALL, 0);
                        activeBatchBlocks.add(new PlacedBlock(pos, keyStr, block));
                    } catch (Throwable t) {
                        recordOrAbort("blocks", idx, keyStr, "setBlock", t);
                        safeClearBlock(level, pos);
                        PlaytestState.ARENA_BLOCKS.remove(pos.asLong());
                    }
                    slot++;
                }
                if (blockCursor >= nextBlockHeapLog || blockCursor >= entityBlockIds.size()) {
                    log.progress("blocks placed batch up to " + blockCursor + "/" + entityBlockIds.size()
                            + " " + PlaytestLogger.heapTelemetry(), true);
                    while (nextBlockHeapLog <= blockCursor) {
                        nextBlockHeapLog += BLOCK_HEAP_LOG_INTERVAL;
                    }
                } else {
                    log.progress("blocks placed batch up to " + blockCursor + "/" + entityBlockIds.size(), true);
                }
                waitTicks = PlaytestConfig.BLOCK_TICK_WAIT;
                blockSub = BlockSub.WAIT_TICKS;
            }
            case WAIT_TICKS -> {
                if (waitTicks-- > 0) {
                    return;
                }
                if (clientPresent && !activeBatchBlocks.isEmpty()) {
                    Map<BlockPos, BlockEntityType<?>> expected = new HashMap<>(activeBatchBlocks.size() * 2);
                    Map<BlockPos, String> expectedBlocks = new HashMap<>(activeBatchBlocks.size() * 2);
                    for (PlacedBlock pb : activeBatchBlocks) {
                        BlockEntity serverBe = level.getBlockEntity(pb.pos());
                        expected.put(pb.pos(), serverBe != null ? serverBe.getType() : null);
                        Identifier blkKey = BuiltInRegistries.BLOCK.getKey(level.getBlockState(pb.pos()).getBlock());
                        expectedBlocks.put(pb.pos(), blkKey != null ? blkKey.toString() : "null");
                    }
                    PlaytestState.beginClientBeSync(expected, expectedBlocks);
                    waitTicks = PlaytestConfig.CLIENT_BE_SYNC_TIMEOUT_TICKS;
                    blockSub = BlockSub.WAIT_CLIENT_BE_SYNC;
                } else {
                    blockSub = BlockSub.INSPECT_AND_QUEUE_MENUS;
                }
            }
            case WAIT_CLIENT_BE_SYNC -> {
                if (PlaytestState.clientBeSyncMatched) {
                    if (lastChunkMismatch00 > 0 || lastChunkMismatch10 > 0) {
                        log.progress("blocks client_be_sync recovered up to "
                                + blockCursor + "/" + entityBlockIds.size()
                                + " firstTimeoutBatch=" + firstTimeoutBatch
                                + " c00=" + lastChunkMismatch00 + "->0"
                                + " c10=" + lastChunkMismatch10 + "->0 "
                                + formatArenaChunkSyncDiag(level, player, ""), true);
                        lastChunkMismatch00 = 0;
                        lastChunkMismatch10 = 0;
                        firstTimeoutBatch = -1;
                    }
                    if (++cleanClientBeSyncStreak >= CLEAN_SYNC_RESET_STREAK) {
                        clientBeSyncDiagCount = 0;
                    }
                    PlaytestState.endClientBeSync();
                    blockSub = BlockSub.INSPECT_AND_QUEUE_MENUS;
                    return;
                }
                if (waitTicks-- <= 0) {
                    cleanClientBeSyncStreak = 0;
                    int mismatches = PlaytestState.clientBeSyncMismatchCount;
                    int m00 = PlaytestState.clientBeSyncMismatch00;
                    int m10 = PlaytestState.clientBeSyncMismatch10;
                    String sample = PlaytestState.clientBeSyncSampleMismatch;
                    PlaytestState.endClientBeSync();
                    boolean chunkCountChanged = false;
                    if (mismatches > 0 && m00 >= 0 && m10 >= 0) {
                        if (firstTimeoutBatch < 0) {
                            firstTimeoutBatch = blockCursor;
                        }
                        chunkCountChanged = (m00 != lastChunkMismatch00) || (m10 != lastChunkMismatch10);
                        if (chunkCountChanged) {
                            log.progress("blocks client_be_sync transition up to "
                                    + blockCursor + "/" + entityBlockIds.size()
                                    + " firstTimeoutBatch=" + firstTimeoutBatch
                                    + " c00=" + lastChunkMismatch00 + "->" + m00
                                    + " c10=" + lastChunkMismatch10 + "->" + m10, true);
                            lastChunkMismatch00 = m00;
                            lastChunkMismatch10 = m10;
                        }
                    }
                    String chunkPart = (m00 >= 0 && m10 >= 0) ? (" c00=" + m00 + " c10=" + m10) : "";
                    String baseMsg = "blocks client_be_sync timeout after "
                            + PlaytestConfig.CLIENT_BE_SYNC_TIMEOUT_TICKS
                            + " ticks (mismatches=" + mismatches + chunkPart + ") up to "
                            + blockCursor + "/" + entityBlockIds.size();
                    if (mismatches > 0 && (clientBeSyncDiagCount < MAX_CLIENT_BE_SYNC_DIAG_LOGS || chunkCountChanged)) {
                        if (clientBeSyncDiagCount < MAX_CLIENT_BE_SYNC_DIAG_LOGS) {
                            clientBeSyncDiagCount++;
                        }
                        log.progress(baseMsg + " " + formatArenaChunkSyncDiag(level, player, sample), true);
                    } else {
                        log.progress(baseMsg, false);
                    }
                    blockSub = BlockSub.INSPECT_AND_QUEUE_MENUS;
                }
            }
            case INSPECT_AND_QUEUE_MENUS -> {
                RegistryAccess registries = server.registryAccess();
                int batchIdx = Math.max(0, blockCursor - 1);
                for (PlacedBlock pb : activeBatchBlocks) {
                    PlaytestState.currentEntryId = pb.id();
                    BlockState state = level.getBlockState(pb.pos());
                    if (state.isAir()) {
                        log.recordPass("blocks");
                        continue;
                    }
                    boolean ok = true;
                    // 1. Transfer API read-only queries (null + 6 directions)
                    for (Direction side : ALL_SIDES) {
                        try {
                            ResourceHandler<ItemResource> itemCap = level.getCapability(Capabilities.Item.BLOCK, pb.pos(), side);
                            if (itemCap != null) {
                                int sz = itemCap.size();
                                if (sz > 0) {
                                    itemCap.getResource(0);
                                    itemCap.getAmountAsLong(0);
                                }
                            }
                        } catch (Throwable t) {
                            recordOrAbort("blocks", batchIdx, pb.id(), "cap_item_" + side, t);
                            ok = false;
                        }
                        try {
                            ResourceHandler<FluidResource> fluidCap = level.getCapability(Capabilities.Fluid.BLOCK, pb.pos(), side);
                            if (fluidCap != null) {
                                int sz = fluidCap.size();
                                if (sz > 0) {
                                    FluidResource res = fluidCap.getResource(0);
                                    fluidCap.getAmountAsLong(0);
                                    fluidCap.getCapacityAsLong(0, res);
                                }
                            }
                        } catch (Throwable t) {
                            recordOrAbort("blocks", batchIdx, pb.id(), "cap_fluid_" + side, t);
                            ok = false;
                        }
                        try {
                            EnergyHandler energyCap = level.getCapability(Capabilities.Energy.BLOCK, pb.pos(), side);
                            if (energyCap != null) {
                                energyCap.getAmountAsLong();
                                energyCap.getCapacityAsLong();
                            }
                        } catch (Throwable t) {
                            recordOrAbort("blocks", batchIdx, pb.id(), "cap_energy_" + side, t);
                            ok = false;
                        }
                    }

                    // 2. NBT round-trip via ValueInput (MC 26.4)
                    BlockEntity be = null;
                    try {
                        be = level.getBlockEntity(pb.pos());
                        if (be != null) {
                            CompoundTag tag = be.saveWithFullMetadata(registries);
                            be.loadWithComponents(TagValueInput.create(ProblemReporter.DISCARDING, registries, tag));
                        }
                    } catch (Throwable t) {
                        recordOrAbort("blocks", batchIdx, pb.id(), "nbt_roundtrip", t);
                        ok = false;
                    }

                    // 3. Match ServerPlayerGameMode.useItemOn: call useItemOn(EMPTY, ...) first
                    //    and fall through to useWithoutItem only on TryEmptyHandInteraction,
                    //    preserving custom writeClientSideData payloads; fall back to
                    //    getMenuProvider + wrapMenuProviderWithPos only if no menu opened.
                    boolean openedByUse = false;
                    boolean useFailed = false;
                    if (PlaytestConfig.USE_ENABLED && !PlaytestConfig.shouldSkipBlockUse(pb.id())) {
                        String[] useStep = {"useItemOn"};
                        try {
                            BlockHitResult hit = new BlockHitResult(Vec3.atCenterOf(pb.pos()), Direction.UP, pb.pos(), false);
                            invokeBlockUse(
                                    () -> state.useItemOn(ItemStack.EMPTY, level, player, InteractionHand.MAIN_HAND, hit),
                                    () -> {
                                        useStep[0] = "useWithoutItem";
                                        return state.useWithoutItem(level, player, hit);
                                    }
                            );
                            if (player.containerMenu != player.inventoryMenu) {
                                openedByUse = true;
                                player.closeContainer();
                            }
                        } catch (Throwable t) {
                            recordOrAbort("blocks", batchIdx, pb.id(), useStep[0], t);
                            useFailed = true;
                            ok = false;
                        }
                    }
                    if (!openedByUse && !useFailed && clientPresent) {
                        BlockState postUseState = level.getBlockState(pb.pos());
                        if (!postUseState.isAir()) {
                            MenuProvider provider = null;
                            try {
                                provider = postUseState.getMenuProvider(level, pb.pos());
                            } catch (Throwable t) {
                                recordOrAbort("blocks", batchIdx, pb.id(), "getMenuProvider", t);
                                ok = false;
                            }
                            if (provider != null) {
                                pendingMenus.add(new PendingMenu(pb.id(), pb.pos(), provider));
                            }
                        }
                    }

                    if (ok) {
                        log.recordPass("blocks");
                    }
                }
                blockSub = pendingMenus.isEmpty() ? BlockSub.TEARDOWN_BATCH : BlockSub.OPEN_NEXT_MENU;
            }
            case OPEN_NEXT_MENU -> {
                if (pendingMenus.isEmpty()) {
                    blockSub = BlockSub.TEARDOWN_BATCH;
                    return;
                }
                currentMenu = pendingMenus.pollFirst();
                PlaytestState.currentEntryId = currentMenu.id();
                log.progress("blocks opening menu: " + currentMenu.id(), true);
                PlaytestState.beginMenuWait(currentMenu.id());
                try {
                    movePlayerNearMenu(level, player, currentMenu.pos());
                    playerMovedForMenu = true;
                    OptionalInt opened = player.openMenu(wrapMenuProviderWithPos(currentMenu.provider(), currentMenu.pos()));
                    if (opened.isEmpty()) {
                        PlaytestState.endMenuWait();
                        currentMenu = null;
                        return;
                    }
                } catch (Throwable t) {
                    recordOrAbort("blocks", Math.max(0, blockCursor - 1), currentMenu.id(), "openMenu", t);
                    PlaytestState.endMenuWait();
                    currentMenu = null;
                    return;
                }
                menuWaitTicks = 0;
                menuWaitStartNanos = System.nanoTime();
                blockSub = BlockSub.WAIT_MENU_RENDER;
            }
            case WAIT_MENU_RENDER -> {
                menuWaitTicks++;
                long elapsedMs = TimeUnit.NANOSECONDS.toMillis(Math.max(0L, System.nanoTime() - menuWaitStartNanos));
                boolean done = PlaytestState.menuFailed
                        || (PlaytestState.menuScreenOpened && PlaytestState.menuFramesRendered >= PlaytestConfig.MENU_FRAMES_TARGET)
                        || isMenuWaitTimedOut(menuWaitTicks, elapsedMs);
                if (!done) {
                    return;
                }
                if (!PlaytestState.menuFailed && !PlaytestState.menuScreenOpened && currentMenu != null) {
                    log.recordFailure("blocks", currentMenu.id(), "menu_screen_timeout", "MenuTimeout",
                            "No client screen opened within " + menuWaitTicks + " ticks (" + elapsedMs + " ms)");
                }
                try {
                    player.closeContainer();
                } catch (Throwable t) {
                    if (PlaytestLogger.isFatalError(t)) {
                        abortOnFatalError(
                                "blocks",
                                Math.max(0, blockCursor - 1),
                                currentMenu != null ? currentMenu.id() : PlaytestState.currentEntryId,
                                "closeContainer",
                                t
                        );
                    }
                    if (currentMenu != null) {
                        log.recordFailure("blocks", currentMenu.id(), "closeContainer", t);
                    }
                }
                PlaytestState.endMenuWait();
                currentMenu = null;
                waitTicks = 2;
                blockSub = BlockSub.WAIT_MENU_CLOSE;
            }
            case WAIT_MENU_CLOSE -> {
                if (waitTicks-- > 0) {
                    return;
                }
                blockSub = pendingMenus.isEmpty() ? BlockSub.TEARDOWN_BATCH : BlockSub.OPEN_NEXT_MENU;
            }
            case TEARDOWN_BATCH -> {
                if (playerMovedForMenu) {
                    restoreArenaPerch(level, player);
                    playerMovedForMenu = false;
                }
                for (PlacedBlock pb : activeBatchBlocks) {
                    safeClearBlock(level, pb.pos());
                    PlaytestState.ARENA_BLOCKS.remove(pb.pos().asLong());
                }
                clearStrayArenaItems(level);
                activeBatchBlocks.clear();
                blockSub = BlockSub.PLACE_BATCH;
            }
        }
    }

    private void stepEntities(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        ServerLevel level = server.overworld();
        switch (entitySub) {
            case SPAWN_BATCH -> {
                if (entityCursor >= entityTypeIds.size()) {
                    int count = entityTypeIds.size();
                    entityTypeIds = null;
                    activeBatchEntities.clear();
                    endPhaseAndGc(log, "entities (" + count + ")");
                    enterNextEnabledPhase(server, player, 6);
                    return;
                }
                activeBatchEntities.clear();
                int slot = 0;
                while (slot < PlaytestConfig.BATCH_SIZE && entityCursor < entityTypeIds.size()) {
                    int idx = entityCursor++;
                    Identifier id = entityTypeIds.get(idx);
                    String keyStr = id.toString();
                    PlaytestState.currentEntryId = keyStr;
                    log.saveCheckpoint("entities", idx, keyStr);
                    EntityType<?> type = BuiltInRegistries.ENTITY_TYPE.getValue(id);
                    if (type == null || !type.canSummon() || PlaytestConfig.shouldSkipEntity(keyStr)) {
                        log.recordSkip("entities");
                        log.progress("entities SKIP_SAFETY " + keyStr, false);
                        continue;
                    }
                    double sx = PlaytestConfig.slotX(slot) + 0.5;
                    double sy = PlaytestConfig.ARENA_ORIGIN_Y + 0.1;
                    double sz = PlaytestConfig.slotZ(slot) + 0.5;
                    try {
                        Entity entity = type.create(level, EntitySpawnReason.COMMAND);
                        if (entity == null) {
                            log.recordFailure("entities", keyStr, "create_null", "NullEntity", "EntityType.create returned null");
                            continue;
                        }
                        entity.setPos(sx, sy, sz);
                        entity.setSilent(true);
                        if (level.addFreshEntity(entity)) {
                            int eid = entity.getId();
                            PlaytestState.TRACKED_ENTITY_IDS.add(eid);
                            PlaytestState.ENTITY_ID_TO_KEY.put(eid, keyStr);
                            activeBatchEntities.add(new SpawnedEntity(eid, entity, type, keyStr));
                        } else {
                            entity.discard();
                            log.recordSkip("entities");
                        }
                    } catch (Throwable t) {
                        recordOrAbort("entities", idx, keyStr, "spawn", t);
                    }
                    slot++;
                }
                log.progress("entities spawned batch up to " + entityCursor + "/" + entityTypeIds.size(), true);
                waitTicks = PlaytestConfig.ENTITY_TICK_WAIT;
                entitySub = EntitySub.WAIT_TICKS;
            }
            case WAIT_TICKS -> {
                if (waitTicks-- > 0) {
                    return;
                }
                entitySub = EntitySub.LOOT_AND_DISCARD;
            }
            case LOOT_AND_DISCARD -> {
                int batchIdx = Math.max(0, entityCursor - 1);
                for (SpawnedEntity se : activeBatchEntities) {
                    PlaytestState.currentEntryId = se.id();
                    boolean ok = true;
                    try {
                        Optional<ResourceKey<LootTable>> lootKey = se.type().getDefaultLootTable();
                        if (lootKey.isPresent()) {
                            LootParams params = new LootParams.Builder(level)
                                    .withParameter(LootContextParams.THIS_ENTITY, se.entity())
                                    .withParameter(LootContextParams.ORIGIN, se.entity().position())
                                    .withParameter(LootContextParams.DAMAGE_SOURCE, level.damageSources().generic())
                                    .withOptionalParameter(LootContextParams.ATTACKING_ENTITY, player)
                                    .withOptionalParameter(LootContextParams.DIRECT_ATTACKING_ENTITY, player)
                                    .withOptionalParameter(LootContextParams.LAST_DAMAGE_PLAYER, player)
                                    .create(LootContextParamSets.ENTITY);
                            server.reloadableRegistries().getLootTable(lootKey.get()).getRandomItems(params);
                        }
                    } catch (Throwable t) {
                        recordOrAbort("entities", batchIdx, se.id(), "loot_roll", t);
                        ok = false;
                    }
                    try {
                        se.entity().discard();
                    } catch (Throwable t) {
                        recordOrAbort("entities", batchIdx, se.id(), "discard", t);
                        ok = false;
                    }
                    PlaytestState.TRACKED_ENTITY_IDS.remove(se.entityId());
                    PlaytestState.ENTITY_ID_TO_KEY.remove(se.entityId());
                    if (ok) {
                        log.recordPass("entities");
                    }
                }
                clearStrayArenaItems(level);
                activeBatchEntities.clear();
                entitySub = EntitySub.SPAWN_BATCH;
            }
        }
    }

    private void stepDimensions(MinecraftServer server, ServerPlayer player) {
        PlaytestLogger log = PlaytestLogger.get();
        if (dimWaiting) {
            if (waitTicks-- > 0) {
                return;
            }
            ServerLevel prev = server.getLevel(currentDimKey);
            if (prev != null) {
                try {
                    prev.setChunkForced(0, 0, false);
                } catch (Throwable ignored) {
                    PlaytestLogger.rethrowIfFatal(ignored);
                }
            }
            dimWaiting = false;
            currentDimKey = null;
            return;
        }
        if (dimCursor >= dimKeys.size()) {
            ServerLevel overworld = server.overworld();
            try {
                player.teleportTo(overworld, 16.0, PlaytestConfig.ARENA_ORIGIN_Y + 8.0, 4.0, Set.of(), 0.0f, 0.0f, false);
            } catch (Throwable t) {
                recordOrAbort("dimensions", Math.max(0, dimCursor - 1), "minecraft:overworld", "return_teleport", t);
            }
            int count = dimKeys.size();
            dimKeys = null;
            endPhaseAndGc(log, "dimensions (" + count + ")");
            completeRun(server, player);
            return;
        }
        int idx = dimCursor++;
        ResourceKey<Level> key = dimKeys.get(idx);
        String keyStr = key.identifier().toString();
        PlaytestState.currentEntryId = keyStr;
        log.saveCheckpoint("dimensions", idx, keyStr);
        log.progress("dimensions visiting " + (idx + 1) + "/" + dimKeys.size() + " " + keyStr, true);
        try {
            ServerLevel dim = server.getLevel(key);
            if (dim == null) {
                log.recordFailure("dimensions", keyStr, "getLevel_null", "NullLevel", "ServerLevel is null");
                return;
            }
            dim.setChunkForced(0, 0, true);
            dim.getChunk(0, 0);
            player.getAbilities().mayfly = true;
            player.getAbilities().flying = true;
            player.onUpdateAbilities();
            player.teleportTo(dim, 0.5, 200.0, 0.5, Set.of(), 0.0f, 0.0f, false);
            currentDimKey = key;
            waitTicks = PlaytestConfig.DIM_TICK_WAIT;
            dimWaiting = true;
            log.recordPass("dimensions");
        } catch (Throwable t) {
            recordOrAbort("dimensions", idx, keyStr, "visit", t);
        }
    }

    private static void endPhaseAndGc(PlaytestLogger log, String summary) {
        log.progress("=== PHASE DONE: " + summary + " " + PlaytestLogger.heapTelemetry() + " ===", true);
    }

    private void clearPhaseState() {
        fluidIds = null;
        recipes = null;
        itemIds = null;
        entityBlockIds = null;
        activeBatchBlocks.clear();
        pendingMenus.clear();
        currentMenu = null;
        playerMovedForMenu = false;
        entityTypeIds = null;
        activeBatchEntities.clear();
        dimKeys = null;
        currentDimKey = null;
        dimWaiting = false;
    }

    private int currentPhaseIndex() {
        return switch (stage) {
            case FLUIDS -> fluidCursor;
            case RECIPES -> recipeCursor;
            case ITEMS_SERVER, ITEMS_CLIENT_TOOLTIPS -> itemCursor;
            case BLOCKS -> Math.max(0, blockCursor - 1);
            case ENTITIES -> Math.max(0, entityCursor - 1);
            case DIMENSIONS -> Math.max(0, dimCursor - 1);
            default -> -1;
        };
    }

    private void recordOrAbort(String phase, int index, String id, String step, Throwable t) {
        if (PlaytestLogger.isFatalError(t)) {
            abortOnFatalError(phase, index, id, step, t);
        }
        PlaytestLogger.get().recordFailure(phase, id, step, t);
    }

    private void abortOnFatalError(String phase, int index, String id, String step, Throwable t) {
        if (!finished) {
            finished = true;
            stage = Stage.DONE;
            clearPhaseState();
            PlaytestState.reset();
            PlaytestLogger log = PlaytestLogger.get();
            if (index >= 0) {
                try {
                    log.saveCheckpoint(phase, index, id);
                } catch (VirtualMachineError ignored) {
                }
            }
            log.recordFatalAndFlush(phase, id, step, t);
        }
        PlaytestLogger.rethrowIfFatal(t);
    }

    private void advanceStageAfterError(MinecraftServer server, ServerPlayer player) {
        int nextIdx = switch (stage) {
            case FLUIDS -> 1;
            case RECIPES -> 2;
            case CREATIVE_TABS -> 3;
            case ITEMS_SERVER, ITEMS_CLIENT_TOOLTIPS -> 4;
            case BLOCKS -> 5;
            case ENTITIES -> 6;
            default -> PHASE_ORDER.size();
        };
        boolean restorePerch = playerMovedForMenu;
        clearPhaseState();
        if (restorePerch && server != null && player != null) {
            try {
                restoreArenaPerch(server.overworld(), player);
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
        PlaytestState.clientInitPhaseRequested = false;
        PlaytestState.clientTooltipPhaseRequested = false;
        PlaytestState.endClientBeSync();
        PlaytestState.endMenuWait();
        enterNextEnabledPhase(server, player, nextIdx);
    }

    private void completeRun(MinecraftServer server, ServerPlayer player) {
        if (finished) {
            return;
        }
        finished = true;
        if (server != null) {
            ServerLevel overworld = server.overworld();
            clearEntityCages(overworld);
            clearArenaFloor(overworld);
            for (int cx = -1; cx <= 3; cx++) {
                for (int cz = -1; cz <= 3; cz++) {
                    try {
                        overworld.setChunkForced(cx, cz, false);
                    } catch (Throwable ignored) {
                        PlaytestLogger.rethrowIfFatal(ignored);
                    }
                }
            }
        }
        clearPhaseState();
        PlaytestState.reset();
        stage = Stage.DONE;
        PlaytestLogger log = PlaytestLogger.get();
        log.clearCheckpoint();
        long elapsed = System.currentTimeMillis() - startMillis;
        log.writeReport(PHASE_ORDER, elapsed);
        String marker = "PLAYTEST_COMPLETE failures=" + log.totalFailed()
                + " passed=" + log.totalPassed()
                + " skipped=" + log.totalSkipped();
        log.progress(marker, true);
        PlaytestLogger.LOG.info("[playtest] {}", marker);
    }

    private void ensureArenaFloor(ServerLevel level) {
        if (arenaBuilt) {
            return;
        }
        int yFloor = PlaytestConfig.ARENA_ORIGIN_Y - 1;
        BlockState barrier = Blocks.BARRIER.defaultBlockState();
        BlockState air = Blocks.AIR.defaultBlockState();
        for (int x = 0; x <= 34; x++) {
            for (int z = 0; z <= 10; z++) {
                level.setBlock(new BlockPos(x, yFloor, z), barrier, Block.UPDATE_SKIP_ALL_SIDEEFFECTS, 0);
                for (int y = PlaytestConfig.ARENA_ORIGIN_Y; y <= PlaytestConfig.ARENA_ORIGIN_Y + 3; y++) {
                    level.setBlock(new BlockPos(x, y, z), air, Block.UPDATE_SKIP_ALL_SIDEEFFECTS, 0);
                }
            }
        }
        arenaBuilt = true;
    }

    private void clearArenaFloor(ServerLevel level) {
        if (!arenaBuilt) {
            return;
        }
        int yFloor = PlaytestConfig.ARENA_ORIGIN_Y - 1;
        BlockState air = Blocks.AIR.defaultBlockState();
        for (int x = 0; x <= 34; x++) {
            for (int z = 0; z <= 10; z++) {
                level.setBlock(new BlockPos(x, yFloor, z), air, Block.UPDATE_SKIP_ALL_SIDEEFFECTS, 0);
            }
        }
        arenaBuilt = false;
    }

    private void ensureEntityCages(ServerLevel level) {
        if (cagesBuilt) {
            return;
        }
        setEntityCages(level, Blocks.BARRIER.defaultBlockState());
        cagesBuilt = true;
    }

    private void clearEntityCages(ServerLevel level) {
        if (!cagesBuilt) {
            return;
        }
        setEntityCages(level, Blocks.AIR.defaultBlockState());
        cagesBuilt = false;
    }

    private static void setEntityCages(ServerLevel level, BlockState state) {
        int y0 = PlaytestConfig.ARENA_ORIGIN_Y;
        for (int slot = 0; slot < PlaytestConfig.BATCH_SIZE; slot++) {
            int cx = PlaytestConfig.slotX(slot);
            int cz = PlaytestConfig.slotZ(slot);
            for (int dx = -1; dx <= 1; dx++) {
                for (int dz = -1; dz <= 1; dz++) {
                    if (dx == 0 && dz == 0) {
                        level.setBlock(new BlockPos(cx, y0 + 3, cz), state, Block.UPDATE_SKIP_ALL_SIDEEFFECTS, 0);
                        continue;
                    }
                    for (int dy = 0; dy <= 3; dy++) {
                        level.setBlock(new BlockPos(cx + dx, y0 + dy, cz + dz), state, Block.UPDATE_SKIP_ALL_SIDEEFFECTS, 0);
                    }
                }
            }
        }
    }

    private static String formatArenaChunkSyncDiag(ServerLevel level, ServerPlayer player, String sampleMismatch) {
        try {
            ServerChunkCache cache = level.getChunkSource();
            Set<?> broadcastSet = null;
            String broadcastErr = null;
            try {
                Field f = ServerChunkCache.class.getDeclaredField("chunkHoldersToBroadcast");
                f.setAccessible(true);
                Object v = f.get(cache);
                if (v instanceof Set<?> s) {
                    broadcastSet = s;
                }
            } catch (Throwable t) {
                PlaytestLogger.rethrowIfFatal(t);
                broadcastErr = t.getClass().getSimpleName();
            }
            Field hasChangedField = null;
            try {
                hasChangedField = ChunkHolder.class.getDeclaredField("hasChangedSections");
                hasChangedField.setAccessible(true);
            } catch (Throwable t) {
                PlaytestLogger.rethrowIfFatal(t);
            }
            Field changedPerSecField = null;
            try {
                changedPerSecField = ChunkHolder.class.getDeclaredField("changedBlocksPerSection");
                changedPerSecField.setAccessible(true);
            } catch (Throwable t) {
                PlaytestLogger.rethrowIfFatal(t);
            }
            int arenaSecIdx = level.getSectionIndex(PlaytestConfig.ARENA_ORIGIN_Y);
            String playerChunk = "null";
            boolean tracking00 = false;
            boolean tracking10 = false;
            boolean view00 = false;
            boolean view10 = false;
            if (player != null) {
                ChunkPos pcp = player.chunkPosition();
                playerChunk = "(" + pcp.x() + "," + pcp.z() + ")";
                tracking00 = cache.chunkMap.getPlayers(new ChunkPos(0, 0), false).contains(player);
                tracking10 = cache.chunkMap.getPlayers(new ChunkPos(1, 0), false).contains(player);
                ChunkTrackingView view = player.getChunkTrackingView();
                view00 = view != null && view.contains(0, 0);
                view10 = view != null && view.contains(1, 0);
            }
            StringBuilder sb = new StringBuilder();
            sb.append("[diag playerChunk=").append(playerChunk)
                    .append(" tracking00=").append(tracking00)
                    .append(" tracking10=").append(tracking10)
                    .append(" view00=").append(view00)
                    .append(" view10=").append(view10)
                    .append(" captureBlockSnapshots=").append(level.captureBlockSnapshots)
                    .append(" restoringBlockSnapshots=").append(level.restoringBlockSnapshots)
                    .append(" broadcastSet=").append(broadcastSet != null ? broadcastSet.size() : broadcastErr);
            if (sampleMismatch != null && !sampleMismatch.isEmpty()) {
                sb.append(" sample=").append(sampleMismatch);
            }
            for (int cx = 0; cx <= 1; cx++) {
                ChunkHolder holder = cache.chunkMap.getVisibleChunkIfPresent(ChunkPos.pack(cx, 0));
                sb.append(" c(").append(cx).append(",0)={");
                if (holder == null) {
                    sb.append("holder=null}");
                    continue;
                }
                Object hasChangedSec = "err";
                if (hasChangedField != null) {
                    try {
                        hasChangedSec = hasChangedField.getBoolean(holder);
                    } catch (Throwable t) {
                        PlaytestLogger.rethrowIfFatal(t);
                    }
                }
                Object changedArr = null;
                if (changedPerSecField != null) {
                    try {
                        changedArr = changedPerSecField.get(holder);
                    } catch (Throwable t) {
                        PlaytestLogger.rethrowIfFatal(t);
                    }
                }
                LevelChunk ticking = holder.getTickingChunk();
                Object inBroadcast = broadcastSet != null ? broadcastSet.contains(holder) : broadcastErr;
                sb.append("hasChangedSections=").append(hasChangedSec)
                        .append(" hasChangesToBroadcast=").append(holder.hasChangesToBroadcast())
                        .append(" changedSec[").append(arenaSecIdx).append("]=").append(describeChangedSection(changedArr, arenaSecIdx));
                if (arenaSecIdx != 12) {
                    sb.append(" changedSec[12]=").append(describeChangedSection(changedArr, 12));
                }
                sb.append(" ticking=").append(ticking != null)
                        .append(" holderStatus=").append(holder.getFullStatus())
                        .append(" ticket=").append(holder.getTicketLevel())
                        .append(" inBroadcast=").append(inBroadcast)
                        .append(" chunkStatus=").append(ticking != null ? ticking.getFullStatus() : "null")
                        .append('}');
            }
            sb.append(']');
            return sb.toString();
        } catch (Throwable t) {
            PlaytestLogger.rethrowIfFatal(t);
            return "[diag err=" + t.getClass().getSimpleName() + "]";
        }
    }

    private static String describeChangedSection(Object arr, int idx) {
        if (arr == null || !arr.getClass().isArray()) {
            return "err";
        }
        int len = Array.getLength(arr);
        if (idx < 0 || idx >= len) {
            return "oob/" + len;
        }
        Object elem = Array.get(arr, idx);
        if (elem == null) {
            return "null";
        }
        if (elem instanceof Set<?> s) {
            return s.isEmpty() ? "empty" : Integer.toString(s.size());
        }
        return elem.getClass().getSimpleName();
    }

    private static void safeClearBlock(ServerLevel level, BlockPos pos) {
        try {
            level.removeBlockEntity(pos);
        } catch (Throwable ignored) {
            PlaytestLogger.rethrowIfFatal(ignored);
        }
        try {
            level.setBlock(pos, Blocks.AIR.defaultBlockState(), Block.UPDATE_SKIP_ALL_SIDEEFFECTS | Block.UPDATE_CLIENTS, 0);
        } catch (Throwable ignored) {
            PlaytestLogger.rethrowIfFatal(ignored);
        }
    }

    private static void clearStrayArenaItems(ServerLevel level) {
        try {
            AABB box = new AABB(-2, PlaytestConfig.ARENA_ORIGIN_Y - 2, -2, 36, PlaytestConfig.ARENA_ORIGIN_Y + 6, 12);
            for (ItemEntity item : level.getEntitiesOfClass(ItemEntity.class, box)) {
                item.discard();
            }
        } catch (Throwable ignored) {
            PlaytestLogger.rethrowIfFatal(ignored);
        }
    }

    /**
     * NeoForge 26.4 removed {@code ServerPlayer.openMenu(MenuProvider, BlockPos)} in favor of
     * {@code IMenuProviderExtension.writeClientSideData}. Some blocks wrap their {@code MenuProvider}
     * with a {@code writeBlockPos} delegate only inside {@code useWithoutItem} (e.g. Aquaculture's
     * {@code TackleBoxBlock$1}). Preserve any bytes written by {@code delegate}, and if none were
     * written for an {@link ExtendedMenuSupplier} menu type, write {@code pos}.
     */
    private static MenuProvider wrapMenuProviderWithPos(MenuProvider delegate, BlockPos pos) {
        return new MenuProvider() {
            @Override
            public Component getDisplayName() {
                return delegate.getDisplayName();
            }

            @Override
            public boolean shouldTriggerClientSideContainerClosingOnOpen() {
                return delegate.shouldTriggerClientSideContainerClosingOnOpen();
            }

            @Override
            public AbstractContainerMenu createMenu(int containerId, Inventory playerInventory, Player player) {
                return delegate.createMenu(containerId, playerInventory, player);
            }

            @Override
            public void writeClientSideData(ServerPlayer player, AbstractContainerMenu menu, RegistryFriendlyByteBuf buf) {
                int before = buf.writerIndex();
                delegate.writeClientSideData(player, menu, buf);
                if (buf.writerIndex() == before && pos != null && isExtendedMenu(menu)) {
                    buf.writeBlockPos(pos);
                }
            }
        };
    }

    private static boolean isExtendedMenu(AbstractContainerMenu menu) {
        if (menu == null) {
            return false;
        }
        MenuType<?> type;
        try {
            type = menu.getType();
        } catch (UnsupportedOperationException e) {
            return false;
        }
        if (type instanceof MenuTypeAccessor acc) {
            return acc.oalgo$getConstructor() instanceof ExtendedMenuSupplier<?>;
        }
        return true;
    }

    static Vec3 menuApproachPos(BlockPos pos) {
        return new Vec3(pos.getX() + 0.5, pos.getY() + 1.5, pos.getZ() + 0.5);
    }

    private static void movePlayerNearMenu(ServerLevel level, ServerPlayer player, BlockPos pos) {
        if (pos == null) {
            return;
        }
        Vec3 target = menuApproachPos(pos);
        movePlayerTo(level, player, target.x, target.y, target.z);
    }

    private static void restoreArenaPerch(ServerLevel level, ServerPlayer player) {
        movePlayerTo(level, player, ARENA_PERCH_X, ARENA_PERCH_Y, ARENA_PERCH_Z);
    }

    private static void movePlayerTo(ServerLevel level, ServerPlayer player, double x, double y, double z) {
        if (!player.getAbilities().invulnerable || !player.getAbilities().mayfly || !player.getAbilities().flying) {
            player.getAbilities().invulnerable = true;
            player.getAbilities().mayfly = true;
            player.getAbilities().flying = true;
            player.onUpdateAbilities();
        }
        if (player.level() != level) {
            player.teleportTo(level, x, y, z, Set.of(), 0.0f, 60.0f, false);
        } else {
            player.teleportTo(x, y, z);
        }
    }

    static boolean isMenuWaitTimedOut(int waitedTicks, long elapsedMs) {
        return waitedTicks >= PlaytestConfig.MENU_TIMEOUT_TICKS
                && elapsedMs >= PlaytestConfig.MENU_TIMEOUT_MIN_MS;
    }

    static boolean isInitialClientReady(boolean clientPresent, int observedClientTicks) {
        return !clientPresent || observedClientTicks >= PlaytestConfig.INITIAL_CLIENT_TICKS_REQUIRED;
    }

    static InteractionResult invokeBlockUse(
            Supplier<InteractionResult> useItemOn,
            Supplier<InteractionResult> useWithoutItem
    ) {
        InteractionResult result = useItemOn.get();
        if (result instanceof InteractionResult.TryEmptyHandInteraction) {
            return useWithoutItem.get();
        }
        return result;
    }

    private static ServerPlayer firstPlayer(MinecraftServer server) {
        if (server == null) {
            return null;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        return players.isEmpty() ? null : players.getFirst();
    }

    private static List<Identifier> sortedIds(Set<Identifier> keys) {
        List<Identifier> list = new ArrayList<>(keys);
        list.sort(Comparator.comparing(Identifier::toString));
        return list;
    }
}
