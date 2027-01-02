package com.latexcraft.v3.boss.inquisitor;

import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.blocks.structure.ArenaSealedTrimBlock;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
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
 * Grand Fanatic Basilica Sanctum Boss Summoning Altar ({@code latexcraft:v3_inquisitor_summon_altar}).
 *
 * <p>Sculpted gothic obsidian-crimson-gold ritual lectern ({@code lightLevel = 13},
 * {@link SimpleWaterloggedBlock}) placed at the center of {@code v3_boss_arena_fanatic_basilica}.
 * Right-clicking awakens Giant Boss #2 ({@code latexcraft:v3_arch_inquisitor}), seals surrounding
 * {@link ArenaSealedTrimBlock} perimeter blocks, binds the arena anchor to the boss so defeat
 * automatically calls {@link ArenaSealedTrimBlock#unsealArenaBox}, and enforces atomic in-flight
 * locking, 72-block active-boss exclusion, and a 60-second cooldown.
 */
public class InquisitorSummonAltarBlock extends Block implements SimpleWaterloggedBlock {

    public static final int LIGHT_LEVEL = 13;
    public static final long ALTAR_COOLDOWN_TICKS = ArchInquisitorBossMath.ALTAR_COOLDOWN_TICKS;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 72.0;
    public static final double ANNOUNCEMENT_RADIUS = 72.0;

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final int MAX_TRACKED_ALTARS = 128;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.0, 3.0, 3.0, 13.0, 10.0, 13.0),
            Block.box(1.5, 10.0, 1.5, 14.5, 12.5, 14.5),
            Block.box(5.0, 12.5, 5.0, 11.0, 16.0, 11.0)
    );

    private static final DustParticleOptions CRIMSON_AURA =
            new DustParticleOptions(ArchInquisitorBossMath.CRIMSON_SEAL_RGB, 0.85F);
    private static final DustParticleOptions GOLD_AURA =
            new DustParticleOptions(ArchInquisitorBossMath.LITURGICAL_GOLD_RGB, 0.72F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public InquisitorSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    /** Idempotently attaches server-stop cleanup so static altar cooldown maps never leak across worlds. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener((ServerStoppedEvent event) -> clearRuntimeState());
    }

    public static void clearRuntimeState() {
        ALTAR_LAST_SUMMON_TICK.clear();
        SUMMONS_IN_FLIGHT.clear();
    }

    /** Pure-Java summon guard decision logic delegated to {@link ArchInquisitorBossMath}. */
    public static ArchInquisitorBossMath.AltarSummonDecision evaluateSummonAttempt(
            boolean peaceful,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        return ArchInquisitorBossMath.evaluateAltarSummonAttempt(
                peaceful, inFlight, activeBossNearby, lastSummonTick, currentTick);
    }

    public static long computeRemainingCooldownSeconds(long lastSummonTick, long currentTick) {
        return ArchInquisitorBossMath.computeAltarCooldownSeconds(lastSummonTick, currentTick);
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

        String key = altarKey(serverLevel, pos);
        if (!SUMMONS_IN_FLIGHT.add(key)) {
            return InteractionResult.FAIL;
        }
        try {
            boolean peaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;
            boolean activeNearby = hasActiveBossNearby(serverLevel, pos);
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(key, -1L);

            ArchInquisitorBossMath.AltarSummonDecision decision =
                    evaluateSummonAttempt(peaceful, false, activeNearby, lastTick, now);
            if (decision == ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_PEACEFUL) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_inquisitor_summon_altar.peaceful")
                                .withStyle(ChatFormatting.RED)
                );
                return InteractionResult.FAIL;
            }
            if (decision == ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_ACTIVE_BOSS) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_inquisitor_summon_altar.boss_active")
                                .withStyle(ChatFormatting.GOLD)
                );
                return InteractionResult.FAIL;
            }
            if (decision == ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_COOLDOWN) {
                long secs = computeRemainingCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_inquisitor_summon_altar.cooldown", secs)
                                .withStyle(ChatFormatting.YELLOW)
                );
                return InteractionResult.FAIL;
            }

            ArchInquisitorEntity boss = ModArchInquisitorBossV3.ARCH_INQUISITOR.get()
                    .create(serverLevel, EntitySpawnReason.EVENT);
            if (boss == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(pos.getY() + 1.25, serverLevel.getMaxY() - 5.0);
            boss.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            boss.setArenaAnchor(pos);
            boss.setPersistenceRequired();
            if (!serverLevel.addFreshEntity(boss)) {
                return InteractionResult.FAIL;
            }

            // Seal Grand Fanatic Basilica Sanctum perimeter blocks until boss defeat
            int minY = Math.max(serverLevel.getMinY(), ArchInquisitorBossMath.arenaMinY(pos.getY()));
            int maxY = Math.min(serverLevel.getMaxY() - 1, ArchInquisitorBossMath.arenaMaxY(pos.getY()));
            ArenaSealedTrimBlock.setSealedInBox(
                    serverLevel,
                    new BlockPos(ArchInquisitorBossMath.arenaMinX(pos.getX()), minY, ArchInquisitorBossMath.arenaMinZ(pos.getZ())),
                    new BlockPos(ArchInquisitorBossMath.arenaMaxX(pos.getX()), maxY, ArchInquisitorBossMath.arenaMaxZ(pos.getZ())),
                    true
            );

            recordAltarCooldown(key, now);
            playSummonRitualFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(key);
        }
    }

    private static boolean hasActiveBossNearby(ServerLevel level, BlockPos pos) {
        AABB box = new AABB(pos).inflate(ACTIVE_BOSS_EXCLUSION_RADIUS);
        List<Entity> matches = level.getEntities(
                (Entity) null,
                box,
                e -> e.isAlive() && e.getType() == ModArchInquisitorBossV3.ARCH_INQUISITOR.get()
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

    private static void playSummonRitualFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.1;
        double cz = pos.getZ() + 0.5;

        float vol = LatexSoundThrottle.clampBossVolume(1.05F);
        level.playSound(null, pos, ModArchInquisitorBossV3.SOUND_RITUAL_NOVA.get(), SoundSource.HOSTILE, vol, 0.88F);
        level.playSound(null, pos, ModArchInquisitorBossV3.SOUND_CHANT.get(), SoundSource.BLOCKS, 0.78F, 0.92F);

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
            level.sendParticles(
                    (i & 1) == 0 ? CRIMSON_AURA : GOLD_AURA,
                    cx + Math.cos(ang) * 2.4,
                    cy + 0.4,
                    cz + Math.sin(ang) * 2.4,
                    1, 0.14, 0.22, 0.14, 0.05
            );
        }
        level.sendParticles(ParticleTypes.FLAME, cx, cy + 1.2, cz, 12, 0.7, 0.9, 0.7, 0.05);

        Component announcement = Component.translatable("message.latexcraft.v3_inquisitor_summon_altar.summoned")
                .withStyle(ChatFormatting.DARK_RED, ChatFormatting.BOLD);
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
        if (random.nextInt(3) != 0) {
            return;
        }
        double ang = random.nextDouble() * (Math.PI * 2.0);
        double rad = 0.26 + random.nextDouble() * 0.16;
        level.addParticle(
                random.nextBoolean() ? CRIMSON_AURA : GOLD_AURA,
                pos.getX() + 0.5 + Math.cos(ang) * rad,
                pos.getY() + 0.82 + random.nextDouble() * 0.28,
                pos.getZ() + 0.5 + Math.sin(ang) * rad,
                0.0, 0.02, 0.0
        );
    }
}
