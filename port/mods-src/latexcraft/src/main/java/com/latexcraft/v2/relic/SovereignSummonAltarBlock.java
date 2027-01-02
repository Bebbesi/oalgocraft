package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LightningBolt;
import net.minecraft.world.entity.Mob;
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
 * Replayable Boss Summoning Altar ({@code latexcraft:sovereign_summon_altar}): sculpted glowing
 * obsidian-amethyst-gold summoning dais ({@code lightLevel = 13}, {@link SimpleWaterloggedBlock})
 * that accepts any of the 6 craftable Boss Summoning Catalysts inside
 * {@code latexcraft:latex_dimension}.
 *
 * <p>Enforces a 60-second ({@code 1200}-tick) per-altar cooldown, an atomic in-flight lock, and a
 * 64-block active same-boss exclusion check before consuming the catalyst and awakening the boss
 * cleanly via {@code BuiltInRegistries.ENTITY_TYPE.getOptional(...)}.
 */
public class SovereignSummonAltarBlock extends Block implements SimpleWaterloggedBlock {
    public static final int LIGHT_LEVEL = 13;
    public static final long ALTAR_COOLDOWN_TICKS = 1_200L;
    public static final double ACTIVE_BOSS_EXCLUSION_RADIUS = 64.0;
    public static final double ANNOUNCEMENT_RADIUS = 64.0;
    public static final Identifier LATEX_DIMENSION_ID = ModIdsV2.id(ModIdsV2.LATEX_DIMENSION);

    public static final EnumProperty<Direction> FACING = BlockStateProperties.HORIZONTAL_FACING;
    public static final BooleanProperty WATERLOGGED = BlockStateProperties.WATERLOGGED;

    private static final int MAX_TRACKED_ALTARS = 256;

    private static final VoxelShape SHAPE = Shapes.or(
            Block.box(1.0, 0.0, 1.0, 15.0, 3.0, 15.0),
            Block.box(3.5, 3.0, 3.5, 12.5, 8.6, 12.5),
            Block.box(1.4, 8.6, 1.4, 14.6, 11.2, 14.6),
            Block.box(5.6, 11.2, 5.6, 10.4, 15.4, 10.4)
    );

    /** Static pre-allocated ritual dust particles (zero per-tick GC allocations). */
    private static final DustParticleOptions AMETHYST_AURA = new DustParticleOptions(0xAE4CF6, 0.72F);
    private static final DustParticleOptions GOLD_AURA = new DustParticleOptions(0xF4BE4A, 0.62F);
    private static final DustParticleOptions SOVEREIGN_DUST = new DustParticleOptions(0x9C32F4, 1.05F);
    private static final DustParticleOptions BROODMOTHER_DUST = new DustParticleOptions(0xE858C8, 1.05F);
    private static final DustParticleOptions ARCHITECT_DUST = new DustParticleOptions(0x3CF4FF, 1.05F);
    private static final DustParticleOptions SERAPH_DUST = new DustParticleOptions(0xF2445C, 1.05F);
    private static final DustParticleOptions EMPRESS_DUST = new DustParticleOptions(0xB844FF, 1.05F);
    private static final DustParticleOptions COLOSSUS_DUST = new DustParticleOptions(0xF48A36, 1.05F);
    private static final DustParticleOptions BEHEMOTH_DUST = new DustParticleOptions(0x2CF0E8, 1.05F);
    private static final DustParticleOptions MATRIARCH_DUST = new DustParticleOptions(0xD858F8, 1.05F);
    private static final DustParticleOptions ARCHON_DUST = new DustParticleOptions(0xE2AF48, 1.05F);
    private static final DustParticleOptions HYDRA_DUST = new DustParticleOptions(0xB84CE4, 1.05F);

    private static final ConcurrentHashMap<String, Long> ALTAR_LAST_SUMMON_TICK = new ConcurrentHashMap<>();
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();

    /** Pure-Java evaluation outcome for boss altar summon guards. */
    public enum SummonDecision {
        ALLOW,
        BLOCKED_WRONG_DIMENSION,
        BLOCKED_IN_FLIGHT,
        BLOCKED_COOLDOWN,
        BLOCKED_ACTIVE_BOSS
    }

    /** Canonical metadata mapping each of the 6 Boss Catalysts to its summoned Boss entity ID. */
    public enum BossSummonTarget {
        ABYSSAL_SOVEREIGN(
                ModBossAltarsV5.ABYSSAL_SOVEREIGN_IDOL_ID,
                "abyssal_tentacle_sovereign",
                ChatFormatting.DARK_PURPLE,
                0.90F,
                SOVEREIGN_DUST
        ),
        CAVERN_BROODMOTHER(
                ModBossAltarsV5.BROODMOTHER_EGG_CATALYST_ID,
                "cavern_brood_mother",
                ChatFormatting.LIGHT_PURPLE,
                0.96F,
                BROODMOTHER_DUST
        ),
        CHROME_ARCHITECT(
                ModBossAltarsV5.ARCHITECT_OVERRIDE_KEY_ID,
                "chrome_architect_warden",
                ChatFormatting.AQUA,
                1.08F,
                ARCHITECT_DUST
        ),
        CRIMSON_SERAPH(
                ModBossAltarsV5.SERAPH_CRIMSON_CHALICE_ID,
                "crimson_seraph_hydra",
                ChatFormatting.RED,
                1.02F,
                SERAPH_DUST
        ),
        OBSIDIAN_EMPRESS(
                ModBossAltarsV5.EMPRESS_OBSIDIAN_SEAL_ID,
                "abyssal_obsidian_empress",
                ChatFormatting.DARK_PURPLE,
                0.86F,
                EMPRESS_DUST
        ),
        TITAN_COLOSSUS(
                ModBossAltarsV5.COLOSSUS_VULCAN_CORE_ID,
                "vulcanized_titan_colossus",
                ChatFormatting.GOLD,
                0.76F,
                COLOSSUS_DUST
        ),
        TRENCH_BEHEMOTH(
                ModBossTrophiesV6.BEHEMOTH_TRENCH_CONCH_ID,
                ModBossTrophiesV6.ABYSSAL_TRENCH_BEHEMOTH,
                ChatFormatting.AQUA,
                0.78F,
                BEHEMOTH_DUST
        ),
        PRISMATIC_MATRIARCH(
                ModBossTrophiesV6.MATRIARCH_PRISM_CORE_ID,
                ModBossTrophiesV6.PRISMATIC_GEODE_MATRIARCH,
                ChatFormatting.LIGHT_PURPLE,
                1.12F,
                MATRIARCH_DUST
        ),
        ECLIPSE_ARCHON(
                ModRelicPantheonV8.ARCHON_ECLIPSE_SEAL_ID,
                ModRelicPantheonV8.OBSIDIAN_ECLIPSE_ARCHON,
                ChatFormatting.GOLD,
                0.84F,
                ARCHON_DUST
        ),
        HYDRA_QUEEN(
                ModRelicPantheonV8.HYDRA_ABYSS_CHALICE_ID,
                ModRelicPantheonV8.VELVET_ABYSS_HYDRA_QUEEN,
                ChatFormatting.LIGHT_PURPLE,
                0.80F,
                HYDRA_DUST
        );

        private final String catalystItemId;
        private final String bossEntityPath;
        private final Identifier bossEntityId;
        private final ChatFormatting chatColor;
        private final float roarPitch;
        private final DustParticleOptions ritualParticle;

        BossSummonTarget(
                String catalystItemId,
                String bossEntityPath,
                ChatFormatting chatColor,
                float roarPitch,
                DustParticleOptions ritualParticle
        ) {
            this.catalystItemId = catalystItemId;
            this.bossEntityPath = bossEntityPath;
            this.bossEntityId = Identifier.fromNamespaceAndPath(ModBossAltarsV5.MOD_ID, bossEntityPath);
            this.chatColor = chatColor;
            this.roarPitch = roarPitch;
            this.ritualParticle = ritualParticle;
        }

        public String catalystItemId() {
            return this.catalystItemId;
        }

        public String bossEntityPath() {
            return this.bossEntityPath;
        }

        public Identifier bossEntityId() {
            return this.bossEntityId;
        }

        public ChatFormatting chatColor() {
            return this.chatColor;
        }

        public float roarPitch() {
            return this.roarPitch;
        }

        public DustParticleOptions ritualParticle() {
            return this.ritualParticle;
        }

        public String summonMessageKey() {
            return "message.latexcraft.sovereign_summon_altar.summoned." + this.bossEntityPath;
        }
    }

    public SovereignSummonAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any()
                .setValue(FACING, Direction.NORTH)
                .setValue(WATERLOGGED, false));
    }

    private static final AtomicBoolean EVENTS_REGISTERED = new AtomicBoolean(false);

    /** Idempotently attaches server lifecycle cleanup so static cooldown maps never leak across worlds. */
    public static void registerEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener((ServerStoppedEvent event) -> clearRuntimeState());
    }

    public static boolean isEventsRegistered() {
        return EVENTS_REGISTERED.get();
    }

    /** Clears static per-altar cooldown/lock state (used on server stop or unit test teardown). */
    public static void clearRuntimeState() {
        ALTAR_LAST_SUMMON_TICK.clear();
        SUMMONS_IN_FLIGHT.clear();
    }

    /**
     * Pure-Java decision logic validating dimension gate, concurrent lock, 60-second cooldown, and
     * 64-block active same-boss exclusion.
     */
    public static SummonDecision evaluateSummonAttempt(
            boolean inLatexDimension,
            boolean inFlight,
            boolean sameBossActiveNearby,
            long lastSummonTick,
            long currentTick
    ) {
        if (!inLatexDimension) {
            return SummonDecision.BLOCKED_WRONG_DIMENSION;
        }
        if (inFlight) {
            return SummonDecision.BLOCKED_IN_FLIGHT;
        }
        if (sameBossActiveNearby) {
            return SummonDecision.BLOCKED_ACTIVE_BOSS;
        }
        if (lastSummonTick >= 0L && currentTick >= lastSummonTick
                && (currentTick - lastSummonTick) < ALTAR_COOLDOWN_TICKS) {
            return SummonDecision.BLOCKED_COOLDOWN;
        }
        return SummonDecision.ALLOW;
    }

    /** Pure-Java remaining cooldown in whole ceiling seconds ({@code 0} when ready). */
    public static long computeRemainingCooldownSeconds(long lastSummonTick, long currentTick) {
        if (lastSummonTick < 0L || currentTick < lastSummonTick) {
            return 0L;
        }
        long elapsed = currentTick - lastSummonTick;
        if (elapsed >= ALTAR_COOLDOWN_TICKS) {
            return 0L;
        }
        long remainingTicks = ALTAR_COOLDOWN_TICKS - elapsed;
        return (remainingTicks + 19L) / 20L;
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

    private static @Nullable BossSummonTarget resolveSummonTarget(ItemStack stack) {
        if (stack.getItem() instanceof BossCatalystItem catalystItem) {
            return catalystItem.getTarget();
        }
        if (stack.getItem() instanceof ModBossTrophiesV6.BossCatalystV6Item v6Catalyst) {
            return switch (v6Catalyst.getCatalystType()) {
                case BEHEMOTH_TRENCH_CONCH -> BossSummonTarget.TRENCH_BEHEMOTH;
                case MATRIARCH_PRISM_CORE -> BossSummonTarget.PRISMATIC_MATRIARCH;
            };
        }
        if (stack.getItem() instanceof ModRelicPantheonV8.BossCatalystV8Item v8Catalyst) {
            return switch (v8Catalyst.getCatalystType()) {
                case ARCHON_ECLIPSE_SEAL -> BossSummonTarget.ECLIPSE_ARCHON;
                case HYDRA_ABYSS_CHALICE -> BossSummonTarget.HYDRA_QUEEN;
            };
        }
        return null;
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
        BossSummonTarget target = resolveSummonTarget(stack);
        if (target == null) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }

        boolean inLatexDim = LATEX_DIMENSION_ID.equals(serverLevel.dimension().identifier());
        if (!inLatexDim) {
            player.sendOverlayMessage(
                    Component.translatable("message.latexcraft.sovereign_summon_altar.wrong_dimension")
                            .withStyle(ChatFormatting.RED)
            );
            serverLevel.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 0.55F);
            return InteractionResult.FAIL;
        }

        if (serverLevel.getDifficulty() == Difficulty.PEACEFUL) {
            player.sendOverlayMessage(
                    Component.translatableWithFallback(
                            "message.latexcraft.sovereign_summon_altar.peaceful",
                            "Sovereign bosses cannot be summoned on Peaceful difficulty."
                    ).withStyle(ChatFormatting.RED)
            );
            serverLevel.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 0.55F);
            return InteractionResult.FAIL;
        }

        Optional<EntityType<?>> bossTypeOpt = BuiltInRegistries.ENTITY_TYPE.getOptional(target.bossEntityId());
        if (bossTypeOpt.isEmpty()) {
            player.sendOverlayMessage(
                    Component.translatable("message.latexcraft.sovereign_summon_altar.boss_unavailable")
                            .withStyle(ChatFormatting.RED)
            );
            return InteractionResult.FAIL;
        }
        EntityType<?> bossType = bossTypeOpt.get();

        String altarKey = altarKey(serverLevel, pos);
        if (!SUMMONS_IN_FLIGHT.add(altarKey)) {
            return InteractionResult.FAIL;
        }
        try {
            long now = serverLevel.getGameTime();
            long lastTick = ALTAR_LAST_SUMMON_TICK.getOrDefault(altarKey, -1L);
            boolean activeNearby = hasActiveBossNearby(serverLevel, pos, bossType);

            SummonDecision decision = evaluateSummonAttempt(true, false, activeNearby, lastTick, now);
            if (decision == SummonDecision.BLOCKED_ACTIVE_BOSS) {
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.sovereign_summon_altar.boss_active")
                                .withStyle(ChatFormatting.GOLD)
                );
                serverLevel.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.60F, 0.62F);
                return InteractionResult.FAIL;
            }
            if (decision == SummonDecision.BLOCKED_COOLDOWN) {
                long secs = computeRemainingCooldownSeconds(lastTick, now);
                player.sendOverlayMessage(
                        Component.translatable("message.latexcraft.sovereign_summon_altar.cooldown", secs)
                                .withStyle(ChatFormatting.YELLOW)
                );
                serverLevel.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 0.70F);
                return InteractionResult.FAIL;
            }

            Entity boss = bossType.create(serverLevel, EntitySpawnReason.EVENT);
            if (boss == null) {
                return InteractionResult.FAIL;
            }
            double spawnY = Math.min(pos.getY() + 2.0, serverLevel.getMaxY() - 4.0);
            boss.setPos(pos.getX() + 0.5, spawnY, pos.getZ() + 0.5);
            if (boss instanceof Mob mob) {
                mob.setPersistenceRequired();
            }
            if (!serverLevel.addFreshEntity(boss)) {
                return InteractionResult.FAIL;
            }

            recordAltarCooldown(altarKey, now);
            if (!player.getAbilities().instabuild) {
                stack.shrink(1);
            }
            playSummonRitualFx(serverLevel, pos, target, player);
            return InteractionResult.SUCCESS_SERVER;
        } finally {
            SUMMONS_IN_FLIGHT.remove(altarKey);
        }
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

    private static void playSummonRitualFx(
            ServerLevel level,
            BlockPos pos,
            BossSummonTarget target,
            Player summoner
    ) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.05;
        double cz = pos.getZ() + 0.5;

        // Dramatic ritual roar + harmonic crystal resonance
        level.playSound(null, pos, ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.10F, target.roarPitch());
        level.playSound(null, pos, ModSoundsV2.DIM_CRYSTAL_CHIME.get(), SoundSource.BLOCKS, 0.72F, 0.85F);

        // Visual-only ritual lightning strike
        LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(level, EntitySpawnReason.EVENT);
        if (bolt != null) {
            bolt.setPos(cx, cy, cz);
            bolt.setVisualOnly(true);
            if (summoner instanceof ServerPlayer sp) {
                bolt.setCause(sp);
            }
            level.addFreshEntity(bolt);
        }

        // Expanding 24-point themed dust halo + ascending portal pillar
        DustParticleOptions themedDust = target.ritualParticle();
        for (int i = 0; i < 24; i++) {
            double ang = (Math.PI * 2.0 * i) / 24.0;
            double ox = Math.cos(ang) * 2.4;
            double oz = Math.sin(ang) * 2.4;
            level.sendParticles(
                    (i & 1) == 0 ? themedDust : GOLD_AURA,
                    cx + ox,
                    cy + 0.35,
                    cz + oz,
                    2,
                    0.12,
                    0.22,
                    0.12,
                    0.06
            );
        }
        level.sendParticles(ParticleTypes.PORTAL, cx, cy + 1.2, cz, 36, 0.9, 1.1, 0.9, 0.35);

        // Actionbar announcement to all players within 64 blocks
        Component announcement = Component.translatable(target.summonMessageKey()).withStyle(target.chatColor());
        double maxDistSq = ANNOUNCEMENT_RADIUS * ANNOUNCEMENT_RADIUS;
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
        double rad = 0.28 + random.nextDouble() * 0.16;
        double x = pos.getX() + 0.5 + Math.cos(ang) * rad;
        double y = pos.getY() + 0.72 + random.nextDouble() * 0.30;
        double z = pos.getZ() + 0.5 + Math.sin(ang) * rad;
        level.addParticle(random.nextBoolean() ? AMETHYST_AURA : GOLD_AURA, x, y, z, 0.0, 0.018, 0.0);
    }
}
