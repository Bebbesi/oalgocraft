package com.latexcraft.v2.prison;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LightningBolt;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityTicker;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.jetbrains.annotations.Nullable;

/**
 * Interactive boss-summon altar for {@code latexcraft:latex_leviathan}.
 *
 * <p>Can be awakened either by right-clicking with {@code processed_latex_orb} (or accepted
 * catalysts) OR automatically when a survival/adventure player enters the {@code leviathan_citadel}
 * boss room inside {@code latexcraft:latex_dimension}.
 */
public class LeviathanAltarBlock extends Block implements EntityBlock {
    public static final BooleanProperty ACTIVATED = BooleanProperty.create("activated");
    public static final int IDLE_LIGHT_LEVEL = 9;
    public static final int ACTIVATED_LIGHT_LEVEL = 15;
    public static final double EXISTING_BOSS_SEARCH_RADIUS = 48.0;
    public static final double AUTO_SUMMON_TRIGGER_RADIUS = 10.0;
    public static final double SHOCKWAVE_RADIUS = 8.0;
    /** Minimum ticks between consecutive summon attempts on the same altar (5 seconds). */
    public static final long SUMMON_COOLDOWN_TICKS = 100L;

    /** Pure-Java decision outcome for altar awakening race/cooldown guards. */
    public enum SummonDecision {
        ALLOW,
        BLOCKED_IN_FLIGHT,
        BLOCKED_NEARBY_BOSS,
        BLOCKED_COOLDOWN
    }

    /** Atomic lock set preventing simultaneous double-summon races on the same altar coordinate. */
    private static final Set<String> SUMMONS_IN_FLIGHT = ConcurrentHashMap.newKeySet();

    private static final Identifier PROCESSED_LATEX_ORB_ID = ModIdsV2.id(ModIdsV2.PROCESSED_LATEX_ORB);
    private static final Identifier BLACK_LATEX_BUCKET_ID = ModIdsV2.id(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET);
    private static final Identifier LIQUID_GOO_BUCKET_ID = ModIdsV2.id(ModIdsV2.LIQUID_GOO_BUCKET);
    private static final Identifier LATEX_LEVIATHAN_ID = ModIdsV2.id(ModIdsV2.LATEX_LEVIATHAN);
    public static final Identifier LATEX_DIMENSION_ID = ModIdsV2.id(ModIdsV2.LATEX_DIMENSION);

    @FunctionalInterface
    public interface LeviathanSummonHandler {
        boolean summon(ServerLevel level, BlockPos altarPos, BlockState state, @Nullable Player triggerPlayer);
    }

    private static volatile @Nullable LeviathanSummonHandler summonHandler;

    public LeviathanAltarBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(ACTIVATED, false));
    }

    /** Optional hook allowing the boss module to customize Leviathan awakening behavior. */
    public static void setSummonHandler(@Nullable LeviathanSummonHandler handler) {
        summonHandler = handler;
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(ACTIVATED);
    }

    @Override
    protected VoxelShape getOcclusionShape(BlockState state) {
        return Shapes.empty();
    }

    @Override
    protected boolean useShapeForLightOcclusion(BlockState state) {
        return false;
    }

    /**
     * Pure-Java guard evaluating whether an altar awakening attempt is permitted under atomic
     * in-flight lock, nearby-boss exclusion, and cooldown window rules.
     */
    public static SummonDecision evaluateSummonAttempt(
            boolean inFlight,
            boolean nearbyBossActive,
            long lastSummonTick,
            long currentTick
    ) {
        if (inFlight) {
            return SummonDecision.BLOCKED_IN_FLIGHT;
        }
        if (nearbyBossActive) {
            return SummonDecision.BLOCKED_NEARBY_BOSS;
        }
        if (lastSummonTick >= 0L && currentTick >= lastSummonTick
                && (currentTick - lastSummonTick) < SUMMON_COOLDOWN_TICKS) {
            return SummonDecision.BLOCKED_COOLDOWN;
        }
        return SummonDecision.ALLOW;
    }

    public static boolean isValidCatalyst(@Nullable ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        if (stack.is(Items.ENDER_EYE) || stack.is(Items.NETHER_STAR)) {
            return true;
        }
        Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return PROCESSED_LATEX_ORB_ID.equals(itemId)
                || BLACK_LATEX_BUCKET_ID.equals(itemId)
                || LIQUID_GOO_BUCKET_ID.equals(itemId);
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
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.SUCCESS;
        }
        if (serverLevel.getDifficulty() == Difficulty.PEACEFUL) {
            sendAltarFeedback(serverLevel, pos, player, "The Latex Leviathan cannot be summoned on Peaceful difficulty.");
            return InteractionResult.FAIL;
        }
        long lastTick = getLastSummonTick(serverLevel, pos);
        SummonDecision decision = evaluateSummonAttempt(
                SUMMONS_IN_FLIGHT.contains(summonLockKey(serverLevel, pos)),
                hasNearbyLeviathan(serverLevel, pos),
                lastTick,
                serverLevel.getGameTime()
        );
        if (decision == SummonDecision.BLOCKED_NEARBY_BOSS) {
            sendAltarFeedback(serverLevel, pos, player, "A Latex Leviathan already stalks nearby.");
            return InteractionResult.FAIL;
        }
        if (decision == SummonDecision.BLOCKED_COOLDOWN || decision == SummonDecision.BLOCKED_IN_FLIGHT) {
            sendAltarFeedback(serverLevel, pos, player, "The altar is still resonating — wait a moment.");
            return InteractionResult.FAIL;
        }
        if (!awakenLeviathan(serverLevel, pos, state, player)) {
            return InteractionResult.PASS;
        }
        consumeCatalyst(stack, player, hand);
        return InteractionResult.SUCCESS_SERVER;
    }

    private static void sendAltarFeedback(ServerLevel level, BlockPos pos, @Nullable Player player, String message) {
        if (player != null) {
            player.sendOverlayMessage(Component.literal(message));
        }
        level.playSound(null, pos, ModSoundsV2.PORTAL_HUM.get(), SoundSource.BLOCKS, 0.55F, 0.58F);
    }

    private static String summonLockKey(ServerLevel level, BlockPos pos) {
        return level.dimension().identifier() + "#" + pos.asLong();
    }

    private static long getLastSummonTick(ServerLevel level, BlockPos pos) {
        BlockEntity be = level.getBlockEntity(pos);
        return be instanceof LeviathanAltarBlockEntity altarBe ? altarBe.getLastSummonGameTime() : -1L;
    }

    private static void consumeCatalyst(ItemStack stack, Player player, InteractionHand hand) {
        if (player.isCreative()) {
            return;
        }
        Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (BLACK_LATEX_BUCKET_ID.equals(itemId) || LIQUID_GOO_BUCKET_ID.equals(itemId)) {
            player.setItemInHand(hand, new ItemStack(Items.BUCKET));
        } else {
            stack.shrink(1);
        }
    }

    public static boolean hasNearbyLeviathan(@Nullable ServerLevel level, @Nullable BlockPos pos) {
        if (level == null || pos == null) {
            return false;
        }
        EntityType<?> leviathanType = BuiltInRegistries.ENTITY_TYPE.getValue(LATEX_LEVIATHAN_ID);
        if (leviathanType == null) {
            return false;
        }
        AABB searchBox = new AABB(pos).inflate(EXISTING_BOSS_SEARCH_RADIUS);
        List<Entity> matches = level.getEntities(
                (Entity) null,
                searchBox,
                e -> e.isAlive() && e.getType() == leviathanType
        );
        return !matches.isEmpty();
    }

    /**
     * Triggers the boss-awakening sequence atomically (guarded against concurrent click + tick
     * double-summon races and brief cooldown): {@code leviathan_roar} SFX, visual lightning strike,
     * goo shockwave burst, and spawning {@code latexcraft:latex_leviathan}.
     */
    public static boolean awakenLeviathan(
            @Nullable ServerLevel level,
            @Nullable BlockPos pos,
            @Nullable BlockState state,
            @Nullable Player triggerPlayer
    ) {
        if (level == null || pos == null || state == null || !level.isLoaded(pos)) {
            return false;
        }
        String lockKey = summonLockKey(level, pos);
        if (!SUMMONS_IN_FLIGHT.add(lockKey)) {
            return false;
        }
        try {
            long now = level.getGameTime();
            SummonDecision decision = evaluateSummonAttempt(
                    false,
                    hasNearbyLeviathan(level, pos),
                    getLastSummonTick(level, pos),
                    now
            );
            if (decision != SummonDecision.ALLOW) {
                return false;
            }

            LeviathanSummonHandler handler = summonHandler;
            boolean spawned = handler != null
                    ? handler.summon(level, pos, state, triggerPlayer)
                    : spawnDefaultLeviathan(level, pos);
            if (!spawned) {
                return false;
            }

            if (level.getBlockEntity(pos) instanceof LeviathanAltarBlockEntity altarBe) {
                altarBe.recordSummon(now);
            }
            if (state.hasProperty(ACTIVATED) && !state.getValue(ACTIVATED)) {
                level.setBlock(pos, state.setValue(ACTIVATED, true), Block.UPDATE_ALL);
            }
            playAwakeningEffects(level, pos, triggerPlayer);
            return true;
        } finally {
            SUMMONS_IN_FLIGHT.remove(lockKey);
        }
    }

    private static boolean spawnDefaultLeviathan(ServerLevel level, BlockPos pos) {
        EntityType<?> leviathanType = BuiltInRegistries.ENTITY_TYPE.getValue(LATEX_LEVIATHAN_ID);
        if (leviathanType == null) {
            return false;
        }
        Entity boss = leviathanType.create(level, EntitySpawnReason.EVENT);
        if (boss == null) {
            return false;
        }
        boss.setPos(pos.getX() + 0.5, pos.getY() + 2.0, pos.getZ() + 0.5);
        return level.addFreshEntity(boss);
    }

    private static void playAwakeningEffects(ServerLevel level, BlockPos pos, @Nullable Player triggerPlayer) {
        double cx = pos.getX() + 0.5;
        double cy = pos.getY() + 1.0;
        double cz = pos.getZ() + 0.5;

        level.playSound(null, pos, ModSoundsV2.LEVIATHAN_ROAR.get(), SoundSource.HOSTILE, 1.10F, 0.92F);

        LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(level, EntitySpawnReason.EVENT);
        if (bolt != null) {
            bolt.setPos(cx, cy, cz);
            bolt.setVisualOnly(true);
            if (triggerPlayer instanceof ServerPlayer serverPlayer) {
                bolt.setCause(serverPlayer);
            }
            level.addFreshEntity(bolt);
        }

        // Expanding goo & abyssal shockwave ring
        for (int i = 0; i < 32; i++) {
            double angle = (Math.PI * 2.0 * i) / 32.0;
            double dx = Math.cos(angle) * 2.2;
            double dz = Math.sin(angle) * 2.2;
            level.sendParticles(ParticleTypes.WITCH, cx + dx, cy + 0.4, cz + dz, 3, 0.15, 0.25, 0.15, 0.08);
            level.sendParticles(ParticleTypes.LARGE_SMOKE, cx + dx * 0.6, cy + 0.2, cz + dz * 0.6, 2, 0.1, 0.15, 0.1, 0.05);
        }
        level.sendParticles(ParticleTypes.PORTAL, cx, cy + 1.2, cz, 48, 1.2, 1.2, 1.2, 0.4);

        // Non-lethal dramatic shockwave push on nearby entities
        AABB blastBox = new AABB(pos).inflate(SHOCKWAVE_RADIUS);
        EntityType<?> leviathanType = BuiltInRegistries.ENTITY_TYPE.getValue(LATEX_LEVIATHAN_ID);
        for (LivingEntity target : level.getEntitiesOfClass(LivingEntity.class, blastBox)) {
            if (target.isSpectator() || (leviathanType != null && target.getType() == leviathanType)) {
                continue;
            }
            Vec3 away = target.position().subtract(cx, cy, cz);
            double dist = Math.max(0.5, away.horizontalDistance());
            double strength = Math.max(0.25, (1.0 - dist / SHOCKWAVE_RADIUS) * 1.15);
            Vec3 push = new Vec3(away.x / dist * strength, 0.35, away.z / dist * strength);
            target.push(push.x, push.y, push.z);
        }
    }

    @Override
    public @Nullable BlockEntity newBlockEntity(BlockPos pos, BlockState state) {
        return new LeviathanAltarBlockEntity(pos, state);
    }

    @Override
    public @Nullable <T extends BlockEntity> BlockEntityTicker<T> getTicker(
            Level level,
            BlockState state,
            BlockEntityType<T> type
    ) {
        if (level.isClientSide()) {
            return null;
        }
        return type == ModPrisonBlocksV2.LEVIATHAN_ALTAR_BE.get()
                ? (lvl, pos, st, be) -> LeviathanAltarBlockEntity.serverTick(lvl, pos, st, (LeviathanAltarBlockEntity) be)
                : null;
    }
}
