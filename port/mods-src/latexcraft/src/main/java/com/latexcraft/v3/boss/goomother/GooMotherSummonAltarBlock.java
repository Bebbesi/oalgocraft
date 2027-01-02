package com.latexcraft.v3.boss.goomother;

import com.latexcraft.v2.ModIdsV2;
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
import net.minecraft.sounds.SoundEvents;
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
 * Deep Cavern Brood Nexus Summoning Altar ({@code latexcraft:v3_goomother_summon_altar}) for
 * Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b> ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Exact blockstate contract (shared with {@code v3_boss_arena_brood_nexus}):
 * <ul>
 *   <li>{@code facing}: {@code north|south|east|west} (default {@code north})</li>
 *   <li>{@code waterlogged}: {@code false|true} (default {@code false})</li>
 *   <li>{@code activated}: {@code false|true} (default {@code false})</li>
 * </ul>
 *
 * <p>First awakening in a freshly discovered Brood Nexus works with an empty hand OR a catalyst;
 * subsequent replayable summons accept a valid offering catalyst ({@code processed_latex_orb},
 * {@code black_liquid_latex_bucket}, {@code liquid_goo_bucket}, {@code v3_goomother_brood_core},
 * {@code ender_eye}, or {@code nether_star}) after a 60-second cooldown and seals surrounding
 * {@link ArenaSealedTrimBlock} perimeter blocks until the boss is defeated.
 */
public class GooMotherSummonAltarBlock extends Block implements SimpleWaterloggedBlock {

    public static final int IDLE_LIGHT_LEVEL = 11;
    public static final int ACTIVATED_LIGHT_LEVEL = 15;

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;
    public static final BooleanProperty ACTIVATED = BooleanProperty.create("activated");

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.0, 3.0, 3.0, 13.0, 9.0, 13.0),
            Block.box(1.5, 9.0, 1.5, 14.5, 11.5, 14.5),
            Block.box(4.5, 11.5, 4.5, 11.5, 15.5, 11.5)
    );

    private static final Identifier PROCESSED_LATEX_ORB_ID = ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB);
    private static final Identifier BLACK_LATEX_BUCKET_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET);
    private static final Identifier LIQUID_GOO_BUCKET_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO_BUCKET);
    private static final Identifier BROOD_CORE_ID = GooMotherIds.id(GooMotherIds.BROOD_CORE_ID);

    private static final DustParticleOptions MAGENTA_AURA = new DustParticleOptions(0xDC34C0, 0.85F);
    private static final DustParticleOptions CYAN_AURA = new DustParticleOptions(0x34D6E0, 0.72F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();
    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    public GooMotherSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false)
                .setValue(ACTIVATED, false));
    }

    public static int lightLevelForState(BlockState state) {
        return state.hasProperty(ACTIVATED) && state.getValue(ACTIVATED)
                ? ACTIVATED_LIGHT_LEVEL
                : IDLE_LIGHT_LEVEL;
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

    public static boolean isValidCatalyst(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.is(Items.ENDER_EYE) || stack.is(Items.NETHER_STAR)) {
            return true;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return PROCESSED_LATEX_ORB_ID.equals(key)
                || BLACK_LATEX_BUCKET_ID.equals(key)
                || LIQUID_GOO_BUCKET_ID.equals(key)
                || BROOD_CORE_ID.equals(key);
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(FACING, WATERLOGGED, ACTIVATED);
    }

    @Override
    public @Nullable BlockState getStateForPlacement(BlockPlaceContext context) {
        FluidState fluid = context.getClickedFluidState();
        return this.defaultBlockState()
                .setValue(FACING, context.getHorizontalDirection().getOpposite())
                .setValue(WATERLOGGED, fluid.isSourceOfType(Fluids.WATER))
                .setValue(ACTIVATED, false);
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
        if (!isValidCatalyst(stack)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        return attemptSummon(level, pos, state, player, stack, hand, true);
    }

    @Override
    protected InteractionResult useWithoutItem(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            BlockHitResult hitResult
    ) {
        return attemptSummon(level, pos, state, player, ItemStack.EMPTY, InteractionHand.MAIN_HAND, false);
    }

    private InteractionResult attemptSummon(
            Level level,
            BlockPos pos,
            BlockState state,
            Player player,
            ItemStack heldStack,
            InteractionHand hand,
            boolean hasCatalyst
    ) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        boolean peaceful = serverLevel.getDifficulty() == Difficulty.PEACEFUL;
        boolean alreadyActivated = state.getValue(ACTIVATED);
        String key = altarKey(serverLevel, pos);
        if (!SUMMONS_IN_FLIGHT.add(key)) {
            return InteractionResult.FAIL;
        }

        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(key, -1L);
            boolean activeNearby = hasActiveBossNearby(serverLevel, pos);

            GooMotherPhaseMath.SummonDecision decision = GooMotherPhaseMath.evaluateAltarSummon(
                    peaceful,
                    false,
                    activeNearby,
                    alreadyActivated,
                    hasCatalyst,
                    lastTick,
                    now
            );

            if (decision == GooMotherPhaseMath.SummonDecision.BLOCKED_PEACEFUL) {
                player.sendOverlayMessage(Component.translatable("message.latexcraft.v3_goomother_summon_altar.peaceful")
                        .withStyle(ChatFormatting.RED));
                playFeedbackSound(serverLevel, pos, 0.55F, 0.60F);
                return InteractionResult.FAIL;
            }
            if (decision == GooMotherPhaseMath.SummonDecision.BLOCKED_ACTIVE_BOSS) {
                player.sendOverlayMessage(Component.translatable("message.latexcraft.v3_goomother_summon_altar.boss_active")
                        .withStyle(ChatFormatting.GOLD));
                playFeedbackSound(serverLevel, pos, 0.60F, 0.66F);
                return InteractionResult.FAIL;
            }
            if (decision == GooMotherPhaseMath.SummonDecision.BLOCKED_COOLDOWN) {
                long secs = GooMotherPhaseMath.computeRemainingCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(Component.translatable("message.latexcraft.v3_goomother_summon_altar.cooldown", secs)
                        .withStyle(ChatFormatting.YELLOW));
                playFeedbackSound(serverLevel, pos, 0.55F, 0.72F);
                return InteractionResult.FAIL;
            }
            if (decision == GooMotherPhaseMath.SummonDecision.BLOCKED_NEEDS_CATALYST) {
                player.sendOverlayMessage(Component.translatable("message.latexcraft.v3_goomother_summon_altar.needs_catalyst")
                        .withStyle(ChatFormatting.LIGHT_PURPLE));
                playFeedbackSound(serverLevel, pos, 0.55F, 0.78F);
                return InteractionResult.FAIL;
            }

            PrimordialGooMotherEntity boss = ModGooMotherBossV3.PRIMORDIAL_GOOMOTHER.get()
                    .create(serverLevel, EntitySpawnReason.EVENT);
            if (boss == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(pos.getY() + GooMotherPhaseMath.ALTAR_SPAWN_Y_OFFSET, serverLevel.getMaxY() - 7.0);
            boss.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            if (!serverLevel.addFreshEntity(boss)) {
                return InteractionResult.FAIL;
            }

            // Seal any surrounding Deep Cavern Brood Nexus ArenaSealedTrimBlock perimeter (works for both initial & replay fights!)
            ArenaSealedTrimBlock.setSealedInBox(
                    serverLevel,
                    GooMotherPhaseMath.computeArenaUnsealMin(pos),
                    GooMotherPhaseMath.computeArenaUnsealMax(pos),
                    true
            );

            boss.onSummonedAtArena(serverLevel, pos, player);
            recordAltarCooldown(key, now);

            if (!alreadyActivated) {
                serverLevel.setBlock(pos, state.setValue(ACTIVATED, true), Block.UPDATE_ALL);
            }
            if (hasCatalyst) {
                consumeCatalyst(heldStack, player, hand);
            }
            playSummonRitualFx(serverLevel, pos, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(key);
        }
    }

    private static void consumeCatalyst(ItemStack stack, Player player, InteractionHand hand) {
        if (player.getAbilities().instabuild || stack.isEmpty()) {
            return;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (BLACK_LATEX_BUCKET_ID.equals(key) || LIQUID_GOO_BUCKET_ID.equals(key)) {
            player.setItemInHand(hand, new ItemStack(Items.BUCKET));
        } else {
            stack.shrink(1);
        }
    }

    private static boolean hasActiveBossNearby(ServerLevel level, BlockPos pos) {
        AABB box = new AABB(pos).inflate(GooMotherPhaseMath.ACTIVE_BOSS_EXCLUSION_RADIUS);
        List<Entity> matches = level.getEntities(
                (Entity) null,
                box,
                e -> e.isAlive() && e.getType() == ModGooMotherBossV3.PRIMORDIAL_GOOMOTHER.get()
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
                if (gameTime < recorded || (gameTime - recorded) >= GooMotherPhaseMath.ALTAR_COOLDOWN_TICKS) {
                    ALTAR_LAST_SUMMON_TICK.remove(e.getKey(), recorded);
                }
            }
        }
        ALTAR_LAST_SUMMON_TICK.put(key, gameTime);
    }

    private static void playFeedbackSound(ServerLevel level, BlockPos pos, float vol, float pitch) {
        level.playSound(null, pos, SoundEvents.AMETHYST_BLOCK_CHIME, SoundSource.BLOCKS, vol, pitch);
    }

    private static void playSummonRitualFx(ServerLevel level, BlockPos pos, Player summoner) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.1;
        double cz = pos.getZ() + 0.5;

        float safeVol = LatexSoundThrottle.clampBossVolume(1.10F);
        level.playSound(null, pos, ModGooMotherBossV3.SOUND_ERUPTION.get(), SoundSource.HOSTILE, safeVol, 0.80F);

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
            level.sendParticles(
                    (i & 1) == 0 ? MAGENTA_AURA : CYAN_AURA,
                    cx + Math.cos(ang) * 2.8,
                    cy + 0.4,
                    cz + Math.sin(ang) * 2.8,
                    2, 0.14, 0.24, 0.14, 0.06
            );
        }
        level.sendParticles(ParticleTypes.PORTAL, cx, cy + 1.5, cz, 32, 1.2, 1.4, 1.2, 0.35);

        Component announcement = Component.translatable("message.latexcraft.v3_goomother_summon_altar.summoned")
                .withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.BOLD);
        double maxDistSq = GooMotherPhaseMath.ANNOUNCEMENT_RADIUS * GooMotherPhaseMath.ANNOUNCEMENT_RADIUS;
        for (ServerPlayer p : level.players()) {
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
        int chance = state.getValue(ACTIVATED) ? 2 : 4;
        if (random.nextInt(chance) != 0) {
            return;
        }
        double ang = random.nextDouble() * (Math.PI * 2.0);
        double rad = 0.25 + random.nextDouble() * 0.22;
        level.addParticle(
                random.nextBoolean() ? MAGENTA_AURA : CYAN_AURA,
                pos.getX() + 0.5 + Math.cos(ang) * rad,
                pos.getY() + 0.85 + random.nextDouble() * 0.35,
                pos.getZ() + 0.5 + Math.sin(ang) * rad,
                0.0, 0.022, 0.0
        );
    }
}
