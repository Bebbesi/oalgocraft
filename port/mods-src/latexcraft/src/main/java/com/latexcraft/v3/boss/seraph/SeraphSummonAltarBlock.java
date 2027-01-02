package com.latexcraft.v3.boss.seraph;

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
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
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
import net.minecraft.world.item.Items;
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
 * Summon Prism Altar ({@code latexcraft:v3_seraph_summon_altar}) placed at the center of the
 * <b>Prismatic Spire Sanctum</b> ({@code v3_boss_arena_prismatic_sanctum}).
 *
 * <p>Exact 2 blockstate properties ({@link #FACING}, {@link #WATERLOGGED}), light level {@code 14},
 * replayable with 60-second cooldown, atomic in-flight lock, 72-block active Seraph exclusion, and
 * automatic {@link ArenaSealedTrimBlock#setSealedInBox} arena sealing upon awakening.
 */
public final class SeraphSummonAltarBlock extends Block implements SimpleWaterloggedBlock {

    public static final int LIGHT_LEVEL = 14;
    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.5, 3.0, 3.5, 12.5, 9.0, 12.5),
            Block.box(1.5, 9.0, 1.5, 14.5, 11.5, 14.5),
            Block.box(5.0, 11.5, 5.0, 11.0, 16.0, 11.0)
    );

    private static final DustParticleOptions VIOLET_AURA =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_VIOLET_RGB, 0.85F);
    private static final DustParticleOptions CYAN_AURA =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_CYAN_RGB, 0.80F);
    private static final DustParticleOptions GOLD_AURA =
            new DustParticleOptions(PrismaticSeraphMath.PRISM_GOLD_RGB, 0.75F);

    private static final Set<Identifier> OPTIONAL_RESONANCE_CATALYSTS = Set.of(
            PrismaticSeraphIds.id("prismatic_amber_gem"),
            PrismaticSeraphIds.id("aether_elastomer_shard"),
            PrismaticSeraphIds.id("obsidian_quartz_shard")
    );

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public SeraphSummonAltarBlock(Properties properties) {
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
        if (stack.isEmpty()) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        boolean isCatalyst = isResonanceCatalyst(stack);
        if (!isCatalyst) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        return attemptSummon(level, pos, player, stack, true);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return attemptSummon(level, pos, player, ItemStack.EMPTY, false);
    }

    private static boolean isResonanceCatalyst(ItemStack stack) {
        if (stack.is(Items.AMETHYST_SHARD)) {
            return true;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return OPTIONAL_RESONANCE_CATALYSTS.contains(key);
    }

    private InteractionResult attemptSummon(
            Level level,
            BlockPos pos,
            Player player,
            ItemStack offeredStack,
            boolean consumeCatalyst
    ) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        boolean inAllowedDim = PrismaticSeraphIds.LATEX_DIMENSION_ID.equals(serverLevel.dimension().identifier())
                || player.getAbilities().instabuild;
        boolean peaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;

        String altarKey = serverLevel.dimension().identifier() + "#" + pos.asLong();
        boolean acquired = SUMMONS_IN_FLIGHT.add(altarKey);
        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(altarKey, -1L);
            boolean activeNearby = hasActiveSeraphNearby(serverLevel, pos);

            PrismaticSeraphMath.AltarSummonDecision decision = PrismaticSeraphMath.evaluateAltarSummon(
                    inAllowedDim,
                    peaceful,
                    !acquired,
                    activeNearby,
                    lastTick,
                    now
            );

            if (decision != PrismaticSeraphMath.AltarSummonDecision.ALLOW) {
                sendRejectionFeedback(serverLevel, pos, player, decision, lastTick, now);
                return InteractionResult.FAIL;
            }

            PrismaticSeraphEntity seraph = ModPrismaticSeraphBossV3.PRISMATIC_SERAPH.get()
                    .create(serverLevel, EntitySpawnReason.EVENT);
            if (seraph == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(
                    pos.getY() + PrismaticSeraphMath.ALTAR_SPAWN_Y_OFFSET,
                    serverLevel.getMaxY() - 6.0
            );
            seraph.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            seraph.setPersistenceRequired();
            seraph.bindArenaAnchor(pos);

            if (!serverLevel.addFreshEntity(seraph)) {
                return InteractionResult.FAIL;
            }

            // Seal perimeter ArenaSealedTrimBlock rings cleanly for this Sanctum encounter
            PrismaticSeraphMath.ArenaBounds bounds = PrismaticSeraphMath.computeArenaUnsealBounds(
                    pos, serverLevel.getMinY(), serverLevel.getMaxY());
            ArenaSealedTrimBlock.setSealedInBox(serverLevel, bounds.minCorner(), bounds.maxCorner(), true);

            recordAltarCooldown(altarKey, now);
            if (consumeCatalyst && !offeredStack.isEmpty() && !player.getAbilities().instabuild) {
                offeredStack.shrink(1);
            }
            playSummonRitualFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            if (acquired) {
                SUMMONS_IN_FLIGHT.remove(altarKey);
            }
        }
    }

    private static void sendRejectionFeedback(
            ServerLevel level,
            BlockPos pos,
            Player player,
            PrismaticSeraphMath.AltarSummonDecision decision,
            long lastTick,
            long now
    ) {
        switch (decision) {
            case BLOCKED_WRONG_DIMENSION -> player.sendOverlayMessage(
                    Component.translatableWithFallback(
                            "message.latexcraft.v3_seraph_summon_altar.wrong_dimension",
                            "The Prismatic Seraph Altar resonates only inside the Latex Dimension."
                    ).withStyle(ChatFormatting.RED)
            );
            case BLOCKED_PEACEFUL -> player.sendOverlayMessage(
                    Component.translatableWithFallback(
                            "message.latexcraft.v3_seraph_summon_altar.peaceful",
                            "The Prismatic Resin Seraph cannot be awakened on Peaceful difficulty."
                    ).withStyle(ChatFormatting.RED)
            );
            case BLOCKED_ACTIVE_BOSS -> player.sendOverlayMessage(
                    Component.translatableWithFallback(
                            "message.latexcraft.v3_seraph_summon_altar.boss_active",
                            "A Prismatic Resin Seraph already reigns above this sanctum!"
                    ).withStyle(ChatFormatting.GOLD)
            );
            case BLOCKED_COOLDOWN -> {
                long secs = PrismaticSeraphMath.remainingAltarCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(
                        Component.translatableWithFallback(
                                "message.latexcraft.v3_seraph_summon_altar.cooldown",
                                "The prism altar is recharging (%ss remaining).",
                                secs
                        ).withStyle(ChatFormatting.YELLOW)
                );
            }
            default -> {
                // In-flight concurrent click: silent fail
            }
        }
        level.playSound(
                null,
                pos,
                ModPrismaticSeraphBossV3.SOUND_IDLE.get(),
                SoundSource.BLOCKS,
                LatexSoundThrottle.clampBossVolume(0.55F),
                0.72F
        );
    }

    private static boolean hasActiveSeraphNearby(ServerLevel level, BlockPos pos) {
        AABB box = new AABB(pos).inflate(PrismaticSeraphMath.ACTIVE_SERAPH_EXCLUSION_RADIUS);
        List<PrismaticSeraphEntity> active = level.getEntitiesOfClass(
                PrismaticSeraphEntity.class,
                box,
                Entity::isAlive
        );
        return !active.isEmpty();
    }

    private static void recordAltarCooldown(String key, long gameTime) {
        if (ALTAR_LAST_SUMMON_TICK.size() >= MAX_TRACKED_ALTARS) {
            for (Map.Entry<String, Long> e : ALTAR_LAST_SUMMON_TICK.entrySet()) {
                long recorded = e.getValue();
                if (gameTime < recorded || (gameTime - recorded) >= PrismaticSeraphMath.ALTAR_COOLDOWN_TICKS) {
                    ALTAR_LAST_SUMMON_TICK.remove(e.getKey(), recorded);
                }
            }
        }
        ALTAR_LAST_SUMMON_TICK.put(key, gameTime);
    }

    private static void playSummonRitualFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.25;
        double cz = pos.getZ() + 0.5;

        level.playSound(
                null,
                pos,
                ModPrismaticSeraphBossV3.SOUND_PHASE_SHIFT.get(),
                SoundSource.HOSTILE,
                LatexSoundThrottle.clampBossVolume(1.08F),
                1.02F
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

        for (int i = 0; i < 24; i++) {
            double ang = (Math.PI * 2.0 * i) / 24.0;
            double ox = Math.cos(ang) * 3.0;
            double oz = Math.sin(ang) * 3.0;
            DustParticleOptions dust = (i % 3 == 0) ? VIOLET_AURA : ((i % 3 == 1) ? CYAN_AURA : GOLD_AURA);
            level.sendParticles(dust, cx + ox, cy + 0.4, cz + oz, 2, 0.14, 0.25, 0.14, 0.05);
        }
        level.sendParticles(ParticleTypes.END_ROD, cx, cy + 2.0, cz, 32, 0.9, 1.8, 0.9, 0.16);

        Component announcement = Component.translatableWithFallback(
                "message.latexcraft.v3_seraph_summon_altar.summoned",
                "The Prismatic Resin Seraph descends in blinding crystal light!"
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD);
        double maxDistSq = PrismaticSeraphMath.ANNOUNCEMENT_RADIUS * PrismaticSeraphMath.ANNOUNCEMENT_RADIUS;
        List<ServerPlayer> players = level.players();
        for (int i = 0; i < players.size(); i++) {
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
        double rad = 0.26 + random.nextDouble() * 0.22;
        double x = pos.getX() + 0.5 + Math.cos(ang) * rad;
        double y = pos.getY() + 0.85 + random.nextDouble() * 0.35;
        double z = pos.getZ() + 0.5 + Math.sin(ang) * rad;
        DustParticleOptions dust = random.nextInt(3) == 0 ? VIOLET_AURA : (random.nextBoolean() ? CYAN_AURA : GOLD_AURA);
        level.addParticle(dust, x, y, z, 0.0, 0.022, 0.0);
    }
}
