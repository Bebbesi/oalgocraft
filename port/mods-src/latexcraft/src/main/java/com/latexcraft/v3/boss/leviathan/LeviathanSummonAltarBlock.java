package com.latexcraft.v3.boss.leviathan;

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
 * Dedicated Caldera Mega-Crucible summoning crucible altar
 * ({@code latexcraft:v3_leviathan_summon_altar}) awakening Giant Boss #1:
 * <b>The Obsidian Latex Leviathan</b> ({@code latexcraft:v3_obsidian_leviathan}).
 *
 * <p>Enforces dimension gating ({@code latexcraft:latex_dimension}), Peaceful guard, atomic
 * in-flight lock, 64-block active-Leviathan exclusion, and 60-second per-altar cooldown. Upon
 * awakening the Leviathan, seals any surrounding {@link ArenaSealedTrimBlock} perimeter so defeat
 * cleanly unseals the Caldera Mega-Crucible.
 */
public class LeviathanSummonAltarBlock extends Block implements SimpleWaterloggedBlock {

    public static final int LIGHT_LEVEL = 13;
    public static final float HARDNESS = 15.0F;
    public static final float BLAST_RESISTANCE = 1_200.0F;
    public static final long ALTAR_COOLDOWN_TICKS = ObsidianLeviathanMath.ALTAR_COOLDOWN_TICKS;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 64.0;
    public static final double ANNOUNCEMENT_RADIUS = 72.0;

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.0, 3.0, 3.0, 13.0, 9.0, 13.0),
            Block.box(1.5, 9.0, 1.5, 14.5, 11.5, 14.5),
            Block.box(5.0, 11.5, 5.0, 11.0, 15.5, 11.0)
    );

    private static final DustParticleOptions CRIMSON_AURA =
            new DustParticleOptions(ObsidianLeviathanMath.CRIMSON_MAGMA_RGB, 0.90F);
    private static final DustParticleOptions EMBER_AURA =
            new DustParticleOptions(ObsidianLeviathanMath.MOLTEN_EMBER_RGB, 0.78F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public LeviathanSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    /** Idempotently attaches server-stop cleanup so cooldown maps never leak across worlds. */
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

    /** Pure-Java guard delegating to {@link ObsidianLeviathanMath#evaluateAltarSummon}. */
    public static ObsidianLeviathanMath.AltarSummonDecision evaluateSummonAttempt(
            boolean inLatexDimension,
            boolean isPeaceful,
            boolean inFlight,
            boolean activeBossNearby,
            long lastSummonTick,
            long currentTick
    ) {
        return ObsidianLeviathanMath.evaluateAltarSummon(
                inLatexDimension, isPeaceful, inFlight, activeBossNearby, lastSummonTick, currentTick);
    }

    /** Pure-Java remaining cooldown in whole ceiling seconds ({@code 0} when ready). */
    public static long computeRemainingCooldownSeconds(long lastSummonTick, long currentTick) {
        return ObsidianLeviathanMath.computeAltarCooldownSeconds(lastSummonTick, currentTick);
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
        if (player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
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
        return tryAwakenLeviathan(serverLevel, pos, player);
    }

    private InteractionResult tryAwakenLeviathan(ServerLevel serverLevel, BlockPos pos, Player player) {
        boolean inLatexDim = ObsidianLeviathanIds.LATEX_DIMENSION_ID.equals(serverLevel.dimension().identifier());
        boolean isPeaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;

        String key = altarKey(serverLevel, pos);
        if (!SUMMONS_IN_FLIGHT.add(key)) {
            return InteractionResult.FAIL;
        }
        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(key, -1L);
            boolean activeNearby = hasActiveLeviathanNearby(serverLevel, pos);

            ObsidianLeviathanMath.AltarSummonDecision decision = evaluateSummonAttempt(
                    inLatexDim, isPeaceful, false, activeNearby, lastTick, now);
            switch (decision) {
                case BLOCKED_WRONG_DIMENSION -> {
                    player.sendOverlayMessage(
                            Component.translatable("message.latexcraft.v3_leviathan_summon_altar.wrong_dimension")
                                    .withStyle(ChatFormatting.RED)
                    );
                    playAltarRejectSound(serverLevel, pos);
                    return InteractionResult.FAIL;
                }
                case BLOCKED_PEACEFUL -> {
                    player.sendOverlayMessage(
                            Component.translatable("message.latexcraft.v3_leviathan_summon_altar.peaceful")
                                    .withStyle(ChatFormatting.RED)
                    );
                    playAltarRejectSound(serverLevel, pos);
                    return InteractionResult.FAIL;
                }
                case BLOCKED_ACTIVE_BOSS -> {
                    player.sendOverlayMessage(
                            Component.translatable("message.latexcraft.v3_leviathan_summon_altar.boss_active")
                                    .withStyle(ChatFormatting.GOLD)
                    );
                    playAltarRejectSound(serverLevel, pos);
                    return InteractionResult.FAIL;
                }
                case BLOCKED_COOLDOWN -> {
                    long secs = computeRemainingCooldownSeconds(lastTick, now);
                    player.sendOverlayMessage(
                            Component.translatable("message.latexcraft.v3_leviathan_summon_altar.cooldown", secs)
                                    .withStyle(ChatFormatting.YELLOW)
                    );
                    playAltarRejectSound(serverLevel, pos);
                    return InteractionResult.FAIL;
                }
                case BLOCKED_IN_FLIGHT -> {
                    return InteractionResult.FAIL;
                }
                case ALLOW -> {
                    // Proceed to awaken The Obsidian Latex Leviathan
                }
            }

            ObsidianLatexLeviathanEntity leviathan =
                    ModObsidianLeviathanV3.OBSIDIAN_LEVIATHAN.get().create(serverLevel, EntitySpawnReason.EVENT);
            if (leviathan == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(pos.getY() + 1.8, serverLevel.getMaxY() - 6.0);
            leviathan.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            leviathan.setPersistenceRequired();
            leviathan.setArenaAnchor(pos);
            if (!serverLevel.addFreshEntity(leviathan)) {
                return InteractionResult.FAIL;
            }

            recordAltarCooldown(key, now);
            sealCalderaArenaPerimeter(serverLevel, pos);
            playAwakenRitualFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(key);
        }
    }

    private static boolean hasActiveLeviathanNearby(ServerLevel level, BlockPos pos) {
        AABB box = new AABB(pos).inflate(ACTIVE_BOSS_EXCLUSION_RADIUS);
        List<ObsidianLatexLeviathanEntity> matches = level.getEntitiesOfClass(
                ObsidianLatexLeviathanEntity.class,
                box,
                Entity::isAlive
        );
        return !matches.isEmpty();
    }

    private static void sealCalderaArenaPerimeter(ServerLevel serverLevel, BlockPos anchor) {
        int minY = ObsidianLeviathanMath.clampWorldY(
                anchor.getY() - ObsidianLeviathanMath.ARENA_BOX_DOWN_Y,
                serverLevel.getMinY(),
                serverLevel.getMaxY() - 1
        );
        int maxY = ObsidianLeviathanMath.clampWorldY(
                anchor.getY() + ObsidianLeviathanMath.ARENA_BOX_UP_Y,
                serverLevel.getMinY(),
                serverLevel.getMaxY() - 1
        );
        int half = ObsidianLeviathanMath.ARENA_BOX_HALF_XZ;
        int minChunkX = SectionPos.blockToSectionCoord(anchor.getX() - half);
        int maxChunkX = SectionPos.blockToSectionCoord(anchor.getX() + half);
        int minChunkZ = SectionPos.blockToSectionCoord(anchor.getZ() - half);
        int maxChunkZ = SectionPos.blockToSectionCoord(anchor.getZ() + half);

        for (int cx = minChunkX; cx <= maxChunkX; cx++) {
            for (int cz = minChunkZ; cz <= maxChunkZ; cz++) {
                if (!serverLevel.hasChunk(cx, cz)) {
                    continue;
                }
                int boxMinX = Math.max(anchor.getX() - half, SectionPos.sectionToBlockCoord(cx));
                int boxMaxX = Math.min(anchor.getX() + half, SectionPos.sectionToBlockCoord(cx) + 15);
                int boxMinZ = Math.max(anchor.getZ() - half, SectionPos.sectionToBlockCoord(cz));
                int boxMaxZ = Math.min(anchor.getZ() + half, SectionPos.sectionToBlockCoord(cz) + 15);
                ArenaSealedTrimBlock.setSealedInBox(
                        serverLevel,
                        new BlockPos(boxMinX, minY, boxMinZ),
                        new BlockPos(boxMaxX, maxY, boxMaxZ),
                        true
                );
            }
        }
    }

    private static void playAltarRejectSound(ServerLevel level, BlockPos pos) {
        if (LatexSoundThrottle.tryAcquireBlockSpatialCooldown(
                level, pos, 3, LatexSoundThrottle.CHANNEL_DECOR_INTERACT, 20L)) {
            level.playSound(null, pos, ModObsidianLeviathanV3.SOUND_HURT.get(), SoundSource.BLOCKS, 0.55F, 0.65F);
        }
    }

    private static void playAwakenRitualFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.1;
        double cz = pos.getZ() + 0.5;

        level.playSound(null, pos, ModObsidianLeviathanV3.SOUND_ROAR.get(), SoundSource.HOSTILE, 1.05F, 0.86F);

        LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(level, EntitySpawnReason.EVENT);
        if (bolt != null) {
            bolt.setPos(cx, cy, cz);
            bolt.setVisualOnly(true);
            if (summoner instanceof ServerPlayer sp) {
                bolt.setCause(sp);
            }
            level.addFreshEntity(bolt);
        }

        for (int i = 0; i < 20; i++) {
            double ang = (Math.PI * 2.0 * i) / 20.0;
            double ox = Math.cos(ang) * 2.8;
            double oz = Math.sin(ang) * 2.8;
            level.sendParticles(
                    (i & 1) == 0 ? CRIMSON_AURA : EMBER_AURA,
                    cx + ox, cy + 0.4, cz + oz,
                    2, 0.14, 0.28, 0.14, 0.06
            );
        }
        level.sendParticles(ParticleTypes.LAVA, cx, cy + 0.8, cz, 18, 0.85, 0.65, 0.85, 0.08);

        Component announcement = Component.translatable("message.latexcraft.v3_leviathan_summon_altar.summoned")
                .withStyle(ChatFormatting.DARK_RED);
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

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) != 0) {
            return;
        }
        double ang = random.nextDouble() * (Math.PI * 2.0);
        double rad = 0.26 + random.nextDouble() * 0.20;
        double x = pos.getX() + 0.5 + Math.cos(ang) * rad;
        double y = pos.getY() + 0.78 + random.nextDouble() * 0.34;
        double z = pos.getZ() + 0.5 + Math.sin(ang) * rad;
        level.addParticle(random.nextBoolean() ? CRIMSON_AURA : EMBER_AURA, x, y, z, 0.0, 0.022, 0.0);
    }
}
