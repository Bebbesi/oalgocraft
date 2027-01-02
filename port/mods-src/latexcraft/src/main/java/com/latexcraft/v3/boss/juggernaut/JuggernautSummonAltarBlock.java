package com.latexcraft.v3.boss.juggernaut;

import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import com.latexcraft.v3.boss.juggernaut.FerroJuggernautMath.SummonDecision;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LightningBolt;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.pathfinder.PathComputationType;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.shapes.CollisionContext;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Industrial Foundry Summon Console ({@code latexcraft:v3_juggernaut_summon_altar}) placed at the
 * heart of the Titan Foundry Citadel Arena ({@code v3_boss_arena_titan_foundry}).
 *
 * <p>Blockstate contract (exact 2 properties): {@link #FACING} ({@code north|south|east|west},
 * default {@code north}) and {@link #WATERLOGGED} ({@code false|true}, default {@code false}).
 * Right-clicking ignites the foundry core, seals nearby {@link ArenaSealedTrimBlock} perimeter
 * wards ({@code ±44 XZ, -14..+36 Y}), and awakens {@link FerroPolymerJuggernautEntity} cleanly
 * with peaceful-mode, active-boss, in-flight lock, and 60-second cooldown guards.
 */
public class JuggernautSummonAltarBlock extends Block implements SimpleWaterloggedBlock {

    public static final int LIGHT_LEVEL = 12;
    public static final long ALTAR_COOLDOWN_TICKS = FerroJuggernautMath.ALTAR_COOLDOWN_TICKS;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 64.0;
    public static final double ANNOUNCEMENT_RADIUS = 68.0;
    public static final double BOSS_SPAWN_Y_OFFSET = 1.5;

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(0.5, 0.0, 0.5, 15.5, 3.0, 15.5),
            Block.box(1.5, 3.0, 1.5, 14.5, 10.0, 14.5),
            Block.box(1.0, 10.0, 1.0, 15.0, 12.5, 15.0),
            Block.box(4.5, 12.5, 4.5, 11.5, 16.0, 11.5)
    );

    private static final DustParticleOptions AMBER_SPARK =
            new DustParticleOptions(FerroJuggernautMath.AMBER_REACTOR_RGB, 0.90F);
    private static final DustParticleOptions STEEL_SPARK =
            new DustParticleOptions(FerroJuggernautMath.FERRO_STEEL_RGB, 0.85F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public JuggernautSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    /** Idempotently attaches {@link ServerStoppedEvent} cleanup so static maps never leak across worlds. */
    public static void registerEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener((ServerStoppedEvent event) -> clearRuntimeState());
    }

    public static void clearRuntimeState() {
        ALTAR_LAST_SUMMON_TICK.clear();
        SUMMONS_IN_FLIGHT.clear();
    }

    /** Pure-Java summon decision evaluation (delegates to {@link FerroJuggernautMath}). */
    public static SummonDecision evaluateSummonAttempt(
            boolean peacefulDifficulty,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        return FerroJuggernautMath.evaluateSummonAttempt(
                peacefulDifficulty, inFlight, activeBossNearby, lastSummonTick, currentTick);
    }

    /** Pure-Java remaining cooldown in ceiling seconds (delegates to {@link FerroJuggernautMath}). */
    public static long computeRemainingCooldownSeconds(long lastSummonTick, long currentTick) {
        return FerroJuggernautMath.computeRemainingCooldownSeconds(lastSummonTick, currentTick);
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluidState = context.getClickedFluidState();
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluidState.isSourceOfType(Fluids.WATER));
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return state.getValue(WATERLOGGED) ? Fluids.WATER.getSource() : super.getFluidState(state);
    }

    @Override
    protected BlockState updateShape(
            BlockState state,
            LevelReader level,
            ScheduledTickAccess scheduledTickAccess,
            BlockPos pos,
            Direction direction,
            BlockPos neighborPos,
            BlockState neighborState,
            RandomSource random
    ) {
        if (state.getValue(WATERLOGGED)) {
            scheduledTickAccess.scheduleTick(pos, Fluids.WATER, Fluids.WATER.getTickDelay(level));
        }
        return super.updateShape(state, level, scheduledTickAccess, pos, direction, neighborPos, neighborState, random);
    }

    @Override
    protected VoxelShape getShape(BlockState state, BlockGetter level, BlockPos pos, CollisionContext context) {
        return SHAPE;
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    @Override
    protected BlockState rotate(BlockState state, Rotation rotation) {
        return state.setValue(FACING, rotation.rotate(state.getValue(FACING)));
    }

    @Override
    protected BlockState mirror(BlockState state, Mirror mirror) {
        return state.rotate(mirror.getRotation(state.getValue(FACING)));
    }

    @Override
    protected boolean isPathfindable(BlockState state, PathComputationType type) {
        return false;
    }

    @Override
    protected InteractionResult useItemOn(
            ItemStack stack,
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            BlockHitResult hitResult
    ) {
        // Delegate right-clicks (whether holding a weapon or empty-handed) directly to useWithoutItem
        return InteractionResult.TRY_WITH_EMPTY_HAND;
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        boolean peaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;
        if (peaceful) {
            player.sendOverlayMessage(
                    Component.translatable("message.latexcraft.v3_juggernaut_summon_altar.peaceful")
                            .withStyle(ChatFormatting.RED)
            );
            return InteractionResult.FAIL;
        }

        EntityType<FerroPolymerJuggernautEntity> bossType = ModBossJuggernautV3.FERRO_POLYMER_JUGGERNAUT.get();
        String altarKey = altarKey(serverLevel, pos);
        if (!SUMMONS_IN_FLIGHT.add(altarKey)) {
            return InteractionResult.FAIL;
        }
        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(altarKey, -1L);
            boolean activeNearby = hasActiveBossNearby(serverLevel, pos, bossType);

            SummonDecision decision = evaluateSummonAttempt(false, false, activeNearby, lastTick, now);
            if (decision == SummonDecision.BLOCKED_ACTIVE_BOSS) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_juggernaut_summon_altar.boss_active")
                                .withStyle(ChatFormatting.GOLD)
                );
                return InteractionResult.FAIL;
            }
            if (decision == SummonDecision.BLOCKED_COOLDOWN) {
                long secs = computeRemainingCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_juggernaut_summon_altar.cooldown", secs)
                                .withStyle(ChatFormatting.YELLOW)
                );
                return InteractionResult.FAIL;
            }

            FerroPolymerJuggernautEntity boss = bossType.create(serverLevel, EntitySpawnReason.EVENT);
            if (boss == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(pos.getY() + BOSS_SPAWN_Y_OFFSET, serverLevel.getMaxY() - 6.0);
            boss.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            boss.setPersistenceRequired();
            boss.setArenaOrigin(pos);
            if (!serverLevel.addFreshEntity(boss)) {
                return InteractionResult.FAIL;
            }

            // Seal any Titan Foundry Arena perimeter wards in the arena box
            sealArenaTrimBox(serverLevel, pos);
            recordAltarCooldown(altarKey, now);
            playIgnitionRitualFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(altarKey);
        }
    }

    private static void sealArenaTrimBox(ServerLevel serverLevel, BlockPos origin) {
        if (!serverLevel.hasChunk(
                SectionPos.blockToSectionCoord(origin.getX()),
                SectionPos.blockToSectionCoord(origin.getZ()))) {
            return;
        }
        int r = FerroJuggernautMath.ARENA_UNSEAL_HORIZONTAL_RADIUS;
        int minY = FerroJuggernautMath.clampArenaBoxY(
                origin.getY() - FerroJuggernautMath.ARENA_UNSEAL_DOWN,
                serverLevel.getMinY(),
                serverLevel.getMaxY()
        );
        int maxY = FerroJuggernautMath.clampArenaBoxY(
                origin.getY() + FerroJuggernautMath.ARENA_UNSEAL_UP,
                serverLevel.getMinY(),
                serverLevel.getMaxY()
        );
        BlockPos cornerA = new BlockPos(origin.getX() - r, minY, origin.getZ() - r);
        BlockPos cornerB = new BlockPos(origin.getX() + r, maxY, origin.getZ() + r);
        ArenaSealedTrimBlock.setSealedInBox(serverLevel, cornerA, cornerB, true);
    }

    private static boolean hasActiveBossNearby(ServerLevel level, BlockPos pos, EntityType<?> bossType) {
        AABB box = new AABB(pos).inflate(ACTIVE_BOSS_EXCLUSION_RADIUS);
        List<Entity> matches = level.getEntities(
                (Entity) null,
                box,
                e -> e.isAlive() && e.getType() == bossType
        );
        return !matches.isEmpty();
    }

    private static String altarKey(ServerLevel level, BlockPos pos) {
        return level.dimension().identifier() + "#" + pos.asLong();
    }

    private static void recordAltarCooldown(String key, long gameTime) {
        if (ALTAR_LAST_SUMMON_TICK.size() >= MAX_TRACKED_ALTARS) {
            for (Map.Entry<String, Long> e : ALTAR_LAST_SUMMON_TICK.entrySet()) {
                long recorded = e.getValue();
                if (gameTime < recorded || (gameTime - recorded) >= ALTAR_COOLDOWN_TICKS) {
                    ALTAR_LAST_SUMMON_TICK.remove(e.getKey(), recorded);
                }
            }
        }
        ALTAR_LAST_SUMMON_TICK.put(key, gameTime);
    }

    private static void playIgnitionRitualFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.1;
        double cz = pos.getZ() + 0.5;

        level.playSound(
                null,
                pos,
                ModBossJuggernautV3.SOUND_JUGGERNAUT_OVERDRIVE.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.05F),
                0.92F
        );
        level.playSound(
                null,
                pos,
                ModBossJuggernautV3.SOUND_JUGGERNAUT_STOMP.get(),
                SoundSource.BLOCKS,
                LatexSoundThrottle.clampBossVolume(0.95F),
                0.86F
        );

        LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(level, EntitySpawnReason.EVENT);
        if (bolt != null) {
            bolt.setPos(cx, cy, cz);
            bolt.setVisualOnly(true);
            if (summoner instanceof ServerPlayer sp) {
                bolt.setCause(sp);
            }
            level.addFreshEntity(bolt);
        }

        for (int i = 0; i < 16; i++) {
            double ang = (Math.PI * 2.0 * i) / 16.0;
            double ox = Math.cos(ang) * 2.8;
            double oz = Math.sin(ang) * 2.8;
            level.sendParticles(
                    (i & 1) == 0 ? AMBER_SPARK : STEEL_SPARK,
                    cx + ox, cy + 0.4, cz + oz, 1, 0.16, 0.25, 0.16, 0.06
            );
        }
        level.sendParticles(ParticleTypes.FLAME, cx, cy + 0.9, cz, 14, 0.75, 0.85, 0.75, 0.08);

        Component announcement = Component.translatable("message.latexcraft.v3_juggernaut_summon_altar.awakened")
                .withStyle(ChatFormatting.GOLD, ChatFormatting.BOLD);
        double maxDistSq = ANNOUNCEMENT_RADIUS * ANNOUNCEMENT_RADIUS;
        List<ServerPlayer> players = level.players();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer p = players.get(i);
            double dx = p.getX() - cx;
            double dy = p.getY() - cy;
            double dz = p.getZ() - cz;
            if ((dx * dx + dy * dy + dz * dz) <= maxDistSq) {
                p.sendOverlayMessage(announcement);
            }
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(4) != 0) {
            return;
        }
        double ang = random.nextDouble() * (Math.PI * 2.0);
        double rad = 0.25 + random.nextDouble() * 0.18;
        level.addParticle(
                random.nextBoolean() ? AMBER_SPARK : STEEL_SPARK,
                pos.getX() + 0.5 + Math.cos(ang) * rad,
                pos.getY() + 0.92 + random.nextDouble() * 0.24,
                pos.getZ() + 0.5 + Math.sin(ang) * rad,
                0.0, 0.022, 0.0
        );
    }
}
