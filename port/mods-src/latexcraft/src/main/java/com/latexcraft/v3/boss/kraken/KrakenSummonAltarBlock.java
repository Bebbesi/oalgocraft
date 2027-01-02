package com.latexcraft.v3.boss.kraken;

import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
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
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.EnumProperty;
import net.minecraft.world.level.material.FluidState;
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
 * Multi-fluid-loggable Boss Summon Altar ({@code latexcraft:v3_kraken_summon_altar}) implementing
 * {@link LatexFluidLoggable} for the Abyssal Maw Mega-Arena ({@code v3_boss_arena_abyssal_maw}).
 *
 * <p>Declares exact 3 blockstate properties: {@code facing}, {@code waterlogged}, and
 * {@code latex_fluid} so the altar sits cleanly submerged inside water, Black Liquid Latex, White
 * Liquid Latex, or Liquid Goo with zero air-pocket artifacts.
 *
 * <p>Right-clicking (non-bucket hand) awakens the Abyssal Bioluminescent Kraken-Empress, seals any
 * surrounding {@link ArenaSealedTrimBlock} perimeter within the arena box, and enforces a 60s
 * per-altar cooldown, an atomic in-flight lock, and a 64-block active-boss exclusion check.
 */
public final class KrakenSummonAltarBlock extends Block implements LatexFluidLoggable {

    public static final int LIGHT_LEVEL = 14;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.0, 3.0, 3.0, 13.0, 9.0, 13.0),
            Block.box(1.5, 9.0, 1.5, 14.5, 11.5, 14.5),
            Block.box(5.0, 11.5, 5.0, 11.0, 15.5, 11.0)
    );

    private static final DustParticleOptions CYAN_AURA = new DustParticleOptions(0x26F6FF, 0.82F);
    private static final DustParticleOptions VIOLET_AURA = new DustParticleOptions(0xC258FF, 0.76F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public KrakenSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(LatexFluidLoggable.WATERLOGGED, false)
                .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.NONE));
    }

    /** Idempotently attaches server-stop cleanup so static cooldown maps never leak across worlds. */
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

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, LatexFluidLoggable.WATERLOGGED, LatexFluidLoggable.LATEX_FLUID);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getLevel().getFluidState(context.getClickedPos());
        BlockState placed = this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite());
        return LatexFluidLoggable.applyFluidState(placed, fluid);
    }

    @Override
    protected FluidState getFluidState(BlockState state) {
        return LatexFluidLoggable.resolveFluidState(state);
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
        LatexFluidLoggable.scheduleLoggedFluidTick(state, level, scheduledTickAccess, pos);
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
        // Allow buckets to fluid-log/drain naturally via LatexFluidLoggable
        if (stack.getItem() instanceof BucketItem) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        return tryAwakenKrakenEmpress(level, pos, player);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return tryAwakenKrakenEmpress(level, pos, player);
    }

    private InteractionResult tryAwakenKrakenEmpress(Level level, BlockPos pos, Player player) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        String key = serverLevel.dimension().identifier() + "#" + pos.asLong();
        if (!SUMMONS_IN_FLIGHT.add(key)) {
            return InteractionResult.FAIL;
        }

        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(key, -1L);
            boolean peaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;
            boolean activeNearby = hasActiveKrakenNearby(serverLevel, pos);

            KrakenEmpressMath.SummonDecision decision = KrakenEmpressMath.evaluateAltarSummon(
                    peaceful, false, activeNearby, lastTick, now
            );
            if (decision == KrakenEmpressMath.SummonDecision.BLOCKED_PEACEFUL) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_kraken_summon_altar.peaceful")
                                .withStyle(ChatFormatting.RED)
                );
                return InteractionResult.FAIL;
            }
            if (decision == KrakenEmpressMath.SummonDecision.BLOCKED_ACTIVE_BOSS) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_kraken_summon_altar.boss_active")
                                .withStyle(ChatFormatting.AQUA)
                );
                return InteractionResult.FAIL;
            }
            if (decision == KrakenEmpressMath.SummonDecision.BLOCKED_COOLDOWN) {
                long secs = KrakenEmpressMath.computeRemainingCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.v3_kraken_summon_altar.cooldown", secs)
                                .withStyle(ChatFormatting.YELLOW)
                );
                return InteractionResult.FAIL;
            }

            AbyssalKrakenEmpressEntity boss = ModKrakenBossV3.ABYSSAL_KRAKEN_EMPRESS.get()
                    .create(serverLevel, EntitySpawnReason.EVENT);
            if (boss == null) {
                return InteractionResult.FAIL;
            }

            double spawnY = Math.min(pos.getY() + 2.5, serverLevel.getMaxY() - 5.0);
            boss.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            boss.setPersistenceRequired();
            boss.setArenaAnchor(pos);
            if (!serverLevel.addFreshEntity(boss)) {
                return InteractionResult.FAIL;
            }

            // Seal arena perimeter trim until the Kraken-Empress is defeated
            ArenaSealedTrimBlock.setSealedInBox(
                    serverLevel,
                    pos.offset(-KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ, -KrakenEmpressMath.ARENA_UNSEAL_BELOW_Y, -KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ),
                    pos.offset(KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ, KrakenEmpressMath.ARENA_UNSEAL_ABOVE_Y, KrakenEmpressMath.ARENA_UNSEAL_HALF_XZ),
                    true
            );

            recordCooldown(key, now);
            playSummonFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(key);
        }
    }

    private static boolean hasActiveKrakenNearby(ServerLevel level, BlockPos pos) {
        AABB box = new AABB(pos).inflate(KrakenEmpressMath.ACTIVE_BOSS_EXCLUSION_RADIUS);
        List<AbyssalKrakenEmpressEntity> matches = level.getEntitiesOfClass(
                AbyssalKrakenEmpressEntity.class,
                box,
                Entity::isAlive
        );
        return !matches.isEmpty();
    }

    private static void recordCooldown(String key, long gameTime) {
        if (ALTAR_LAST_SUMMON_TICK.size() >= MAX_TRACKED_ALTARS) {
            for (Map.Entry<String, Long> e : ALTAR_LAST_SUMMON_TICK.entrySet()) {
                long recorded = e.getValue();
                if (gameTime < recorded || (gameTime - recorded) >= KrakenEmpressMath.ALTAR_COOLDOWN_TICKS) {
                    ALTAR_LAST_SUMMON_TICK.remove(e.getKey(), recorded);
                }
            }
        }
        ALTAR_LAST_SUMMON_TICK.put(key, gameTime);
    }

    private static void playSummonFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.1;
        double cz = pos.getZ() + 0.5;

        level.playSound(null, pos, ModKrakenBossV3.SOUND_ROAR.get(), SoundSource.HOSTILE, 1.08F, 0.88F);
        level.playSound(null, pos, ModKrakenBossV3.SOUND_WHIRLPOOL.get(), SoundSource.BLOCKS, 0.84F, 0.96F);

        LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(level, EntitySpawnReason.EVENT);
        if (bolt != null) {
            bolt.setPos(cx, cy, cz);
            bolt.setVisualOnly(true);
            if (summoner instanceof ServerPlayer sp) {
                bolt.setCause(sp);
            }
            level.addFreshEntity(bolt);
        }

        for (int i = 0; i < 12; i++) {
            double ang = (Math.PI * 2.0 * i) / 12.0;
            level.sendParticles(
                    (i & 1) == 0 ? CYAN_AURA : VIOLET_AURA,
                    cx + Math.cos(ang) * 2.6,
                    cy + 0.4,
                    cz + Math.sin(ang) * 2.6,
                    2, 0.14, 0.24, 0.14, 0.06
            );
        }
        level.sendParticles(ParticleTypes.GLOW, cx, cy + 1.4, cz, 24, 1.0, 1.2, 1.0, 0.12);

        Component announcement = Component.translatable("message.latexcraft.v3_kraken_summon_altar.summoned")
                .withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD);
        double maxDistSq = KrakenEmpressMath.ANNOUNCEMENT_RADIUS * KrakenEmpressMath.ANNOUNCEMENT_RADIUS;
        for (ServerPlayer player : level.players()) {
            double dx = player.getX() - cx;
            double dy = player.getY() - cy;
            double dz = player.getZ() - cz;
            if ((dx * dx + dy * dy + dz * dz) <= maxDistSq) {
                player.sendOverlayMessage(announcement);
            }
        }
    }

    @Override
    public void animateTick(BlockState state, Level level, BlockPos pos, RandomSource random) {
        if (random.nextInt(3) != 0) {
            return;
        }
        double ang = random.nextDouble() * (Math.PI * 2.0);
        double rad = 0.26 + random.nextDouble() * 0.22;
        level.addParticle(
                random.nextBoolean() ? CYAN_AURA : VIOLET_AURA,
                pos.getX() + 0.5 + Math.cos(ang) * rad,
                pos.getY() + 0.80 + random.nextDouble() * 0.35,
                pos.getZ() + 0.5 + Math.sin(ang) * rad,
                0.0, 0.022, 0.0
        );
    }
}
