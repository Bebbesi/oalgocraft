package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.ItemStackWithSlot;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Embodied server-side AI companion entity (clean-room, zero client/voicechat dependencies).
 * <p>
 * Never despawns, persists full profile &amp; inventory via MC 26.4 {@link ValueInput}/{@link ValueOutput},
 * syncs display/voice/FBX/GoGoLoco/auto-emote/favorite-outfit state via {@link SynchedEntityData},
 * performs gentle survival upkeep (food, natural regen, auto-eat, item pickup), supports GoGoLoco
 * auto-stand on movement, and exposes clean hooks for AI task/goal wiring.
 */
public class OalgoCompanionEntity extends PathfinderMob {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");

    public static final float WIDTH = 0.6F;
    public static final float HEIGHT = 1.8F;
    public static final float EYE_HEIGHT = 1.62F;

    // Tank survivability base attribute baselines (Wave 2)
    public static final int TANK_STATS_VERSION = 2;
    public static final double LEGACY_BASE_MAX_HEALTH = 20.0;
    public static final double BASE_MAX_HEALTH = 200.0;
    public static final double BASE_ARMOR = 20.0;
    public static final double BASE_ARMOR_TOUGHNESS = 12.0;
    public static final double BASE_KNOCKBACK_RESISTANCE = 0.65;
    public static final double BASE_ATTACK_DAMAGE = 10.0;
    public static final double BASE_MOVEMENT_SPEED = 0.36;
    public static final double BASE_STEP_HEIGHT = 1.05;
    public static final double BASE_FOLLOW_RANGE = 48.0;
    public static final double BASE_BLOCK_INTERACTION_RANGE = 5.5;
    public static final double BASE_ENTITY_INTERACTION_RANGE = 3.5;

    // Passive regeneration & combat survival tuning
    public static final int FED_REGEN_MIN_FOOD = 14;
    public static final float FED_REGEN_AMOUNT = 1.0F;
    public static final int FED_REGEN_INTERVAL_TICKS = 20;
    public static final float COMBAT_REGEN_AMOUNT = 0.5F;
    public static final int COMBAT_REGEN_INTERVAL_TICKS = 40;
    public static final int RECENT_COMBAT_WINDOW_TICKS = 100;

    // Synced Wave 2 animation & combat style constants
    public static final String EMPTY_ANIMATION_JSON = "";
    public static final int MAX_ANIMATION_JSON_CHARS = 2048;
    public static final String COMBAT_STYLE_AUTO = "auto";
    public static final String COMBAT_STYLE_MELEE = "melee";
    public static final String COMBAT_STYLE_RANGED = "ranged";
    public static final String COMBAT_STYLE_DEFENSIVE = "defensive";
    public static final String COMBAT_STYLE_PASSIVE = "passive";
    public static final Set<String> VALID_COMBAT_STYLES = Set.of(
            COMBAT_STYLE_AUTO,
            COMBAT_STYLE_MELEE,
            COMBAT_STYLE_RANGED,
            COMBAT_STYLE_DEFENSIVE,
            COMBAT_STYLE_PASSIVE
    );

    public static final int MAX_FOOD_LEVEL = 20;
    public static final int MIN_IDLE_FOOD_LEVEL = 4;
    public static final double ITEM_PICKUP_RANGE = 2.6;
    public static final double SAY_BROADCAST_RADIUS = 32.0;
    public static final int LOW_AIR_SWIM_THRESHOLD = 160;
    public static final int EMERGENCY_AIR_RESCUE_THRESHOLD = 60;
    /** Horizontal squared speed threshold (~0.05 blocks/tick) triggering GoGoLoco auto-stand. */
    public static final double AUTO_STAND_MOVE_SPEED_SQ = 0.0025;
    /** Grace period after setting a pose so residual stopping momentum does not immediately cancel it. */
    public static final int AUTO_STAND_GRACE_TICKS = 10;
    /** Interval (ticks) between periodic SavedData coordinate & forced-chunk syncs. */
    public static final int SAVED_DATA_SYNC_INTERVAL_TICKS = 40;
    /** Distance (blocks) beyond which a FOLLOW-mode companion immediately teleports near its online owner. */
    public static final double AUTO_FOLLOW_TELEPORT_DISTANCE = 48.0;
    /** Cooldown (ticks) after an auto-follow teleport attempt. */
    public static final int AUTO_FOLLOW_TELEPORT_COOLDOWN_TICKS = 20;
    /** Revalidation interval (ticks) for the cached online owner {@link ServerPlayer} reference. */
    private static final long OWNER_CACHE_REVALIDATE_TICKS = 10L;
    /** Squared displacement threshold (0.1 blocks) triggering a periodic SavedData coordinate update. */
    private static final double SAVED_DATA_POS_CHANGE_SQ = 0.01;
    private static final Predicate<ItemEntity> PICKUPABLE_ITEM_PREDICATE =
            item -> item.isAlive() && !item.hasPickUpDelay() && !item.getItem().isEmpty();

    private static final EntityDataAccessor<String> DATA_COMPANION_NAME =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_ROLE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_SKIN_ID =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Boolean> DATA_SLIM =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<String> DATA_STATUS_TEXT =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_ACTIVE_TASK =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_AI_MODE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_OWNER_UUID =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Integer> DATA_FOOD_LEVEL =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<Boolean> DATA_CROUCHING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SPEAKING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_VOICE_HEARING =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Float> DATA_VOICE_AMPLITUDE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<String> DATA_FBX_MODEL =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_POSE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_MENU_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_FBX_GOGOLOCO_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Boolean> DATA_AUTO_EMOTES =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_AUTO_IDLE_POSE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Integer> DATA_IDLE_DELAY_SEC =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.INT);
    private static final EntityDataAccessor<String> DATA_FAVORITE_OUTFITS_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_VOICE_PROFILE_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_ANIMATION_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_EXPRESSION_WEIGHTS_JSON =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<String> DATA_COMBAT_STYLE =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.STRING);
    private static final EntityDataAccessor<Float> DATA_GAZE_YAW =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Float> DATA_GAZE_PITCH =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Integer> DATA_GAZE_PRIORITY =
            SynchedEntityData.defineId(OalgoCompanionEntity.class, EntityDataSerializers.INT);

    private static volatile Consumer<OalgoCompanionEntity> clientGazeTickHook;

    private static final String KEY_PROFILE_ID = "ProfileId";
    private static final String KEY_NAME = "CompanionName";
    private static final String KEY_ROLE = "Role";
    private static final String KEY_SKIN_ID = "SkinId";
    private static final String KEY_SLIM = "Slim";
    private static final String KEY_PERSONALITY = "Personality";
    private static final String KEY_AI_MODE = "AiMode";
    private static final String KEY_AUTO_CHAT = "AutoChat";
    private static final String KEY_VOICE_ENABLED = "VoiceEnabled";
    private static final String KEY_OWNER_UUID = "OwnerUuid";
    private static final String KEY_OWNER_NAME = "OwnerName";
    private static final String KEY_STATUS_TEXT = "StatusText";
    private static final String KEY_ACTIVE_TASK = "ActiveTask";
    private static final String KEY_LAST_MESSAGE = "LastMessage";
    private static final String KEY_FOOD_LEVEL = "FoodLevel";
    private static final String KEY_SATURATION = "Saturation";
    private static final String KEY_EXHAUSTION = "Exhaustion";
    private static final String KEY_CROUCHING = "Crouching";
    private static final String KEY_MUTED = "Muted";
    private static final String KEY_FBX_MODEL = "FbxModel";
    private static final String KEY_FBX_POSE = "FbxPose";
    private static final String KEY_FBX_MENU_JSON = "FbxMenuJson";
    private static final String KEY_FBX_GOGOLOCO_JSON = "FbxGoGoLocoJson";
    private static final String KEY_AUTO_EMOTES = "AutoEmotes";
    private static final String KEY_AUTO_IDLE_POSE = "AutoIdlePose";
    private static final String KEY_IDLE_DELAY_SEC = "IdleDelaySec";
    private static final String KEY_FAVORITE_OUTFITS_JSON = "FavoriteOutfitsJson";
    private static final String KEY_VOICE_PROFILE_JSON = "VoiceProfileJson";
    private static final String KEY_FBX_ANIM_JSON = "FbxAnimJson";
    private static final String KEY_COMBAT_STYLE = "CombatStyle";
    private static final String KEY_TANK_STATS_VERSION = "TankStatsVersion";
    private static final String KEY_INVENTORY = "CompanionInventory";

    private final CompanionInventory inventory = new CompanionInventory();
    private volatile CompanionFakePlayerBridge fakePlayerBridge;
    private volatile CompanionProfile profile = CompanionProfile.defaultPreset();
    private final CompanionProfile.NbtDirtyTracker profileNbtTracker = new CompanionProfile.NbtDirtyTracker();

    private float saturation = 5.0F;
    private float exhaustion = 0.0F;
    private int regenCooldownTicks = 0;
    private int autoEatCooldownTicks = 0;
    private int recentCombatTicks = 0;
    private int tankStatsVersion = TANK_STATS_VERSION;
    private volatile CachedGoGoLoco cachedGoGoLoco;
    private volatile CachedFbxMenuOverrides cachedFbxMenu;
    private volatile CachedFavoriteOutfits cachedFavoriteOutfits;
    private volatile CachedVoiceProfile cachedVoiceProfile;
    private volatile CachedAnimationActive cachedAnimationActive;
    private volatile CachedAnimationMeta cachedAnimationMeta;
    private volatile String cachedOwnerUuidRaw = "";
    private volatile @Nullable UUID cachedOwnerUuid;
    private @Nullable ServerPlayer cachedOnlineOwner;
    private @Nullable UUID cachedOnlineOwnerUuid;
    private Optional<ServerPlayer> cachedOnlineOwnerOpt = Optional.empty();
    private long cachedOnlineOwnerCheckTick = Long.MIN_VALUE;
    private @Nullable ResourceKey<Level> cachedDimKey;
    private @Nullable String cachedDimId;
    private final CompanionGazeTracker gazeTracker = new CompanionGazeTracker();
    private volatile BlockPos activeBlockFocus;
    private int activeBlockFocusTicks = 0;
    private volatile UUID gazePartnerOverrideUuid;
    private double gazePartnerDesiredDist = CompanionGazeTracker.HUG_DISTANCE_BLOCKS;
    private boolean gazePartnerBehind = false;
    private int gazePartnerOverrideTicks = 0;
    private float clientGazeYawDeg = 0.0F;
    private float clientGazePitchDeg = 0.0F;
    private CompanionGazeTracker.GazePriority clientGazePriority = CompanionGazeTracker.GazePriority.NONE;
    private boolean clientGazeActive = false;

    private static final CachedAnimationMeta EMPTY_ANIMATION_META =
            new CachedAnimationMeta("", "", null, "", null, null);

    private record CachedGoGoLoco(String raw, CompanionProfile.GoGoLocoState state) {
    }

    private record CachedFbxMenuOverrides(String raw, Map<String, Float> overrides, boolean wingsEnabled) {
    }

    private record CachedFavoriteOutfits(String raw, Map<String, String> outfits) {
    }

    private record CachedVoiceProfile(String raw, CompanionProfile.VoiceProfile profile) {
    }

    private record CachedAnimationActive(String raw, boolean active) {
    }

    private record CachedAnimationMeta(
            String raw,
            String animId,
            UUID targetUuid,
            String targetUuidStr,
            Float targetYaw,
            Float targetPitch
    ) {
    }
    private int voiceHearingTimerTicks = 0;
    private int pickupScanTicks = 0;
    private int pickupSuppressTicks = 0;
    private int hazardRescueCooldownTicks = 0;
    private int equipSyncTicks = 0;
    private int autoStandGraceTicks = 0;
    private int savedDataSyncTicks = 0;
    private int lastTrackedChunkX = Integer.MIN_VALUE;
    private int lastTrackedChunkZ = Integer.MIN_VALUE;
    private @Nullable ResourceKey<Level> lastTrackedDimKey;
    private boolean lastForcedChunkOwnerOnline = false;
    private boolean savedDataDirty = true;
    private boolean hasSyncedSavedData = false;
    private @Nullable ResourceKey<Level> lastSyncedDimKey;
    private double lastSyncedX = Double.NaN;
    private double lastSyncedY = Double.NaN;
    private double lastSyncedZ = Double.NaN;
    private @Nullable CompanionProfile lastSyncedProfile;
    private String lastSyncedCombatStyle = COMBAT_STYLE_AUTO;
    private String lastSyncedName = "";
    private String lastSyncedOwnerUuid = "";
    private @Nullable CompanionInventory.SavedSnapshot cachedInventorySnapshot;
    private final BlockPos.MutableBlockPos reusableFluidPos = new BlockPos.MutableBlockPos();
    private float lastSyncedVoiceAmplitude = -1.0F;
    private float lastSyncedGazeYaw = 0.0F;
    private float lastSyncedGazePitch = 0.0F;
    private int lastSyncedGazePriority = 0;
    private int autoFollowTeleportCooldownTicks = 0;
    private boolean wingFlying = false;
    private int wingFlightTicks = 0;
    private int safeLandingGraceTicks = 0;
    private volatile String lastMessage = "";
    private volatile long lastGiftTimeMs = 0L;
    private volatile boolean muted = false;
    private volatile boolean initHooksCalled = false;
    private volatile Consumer<OalgoCompanionEntity> tickHook;

    @SuppressWarnings("this-escape") // Mob.setPersistenceRequired/setCanPickUpLoot only mutate Mob fields.
    public OalgoCompanionEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.setPersistenceRequired();
        this.setCanPickUpLoot(false);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, BASE_MAX_HEALTH)
                .add(Attributes.ARMOR, BASE_ARMOR)
                .add(Attributes.ARMOR_TOUGHNESS, BASE_ARMOR_TOUGHNESS)
                .add(Attributes.KNOCKBACK_RESISTANCE, BASE_KNOCKBACK_RESISTANCE)
                .add(Attributes.ATTACK_DAMAGE, BASE_ATTACK_DAMAGE)
                .add(Attributes.MOVEMENT_SPEED, BASE_MOVEMENT_SPEED)
                .add(Attributes.STEP_HEIGHT, BASE_STEP_HEIGHT)
                .add(Attributes.FOLLOW_RANGE, BASE_FOLLOW_RANGE)
                .add(Attributes.BLOCK_INTERACTION_RANGE, BASE_BLOCK_INTERACTION_RANGE)
                .add(Attributes.ENTITY_INTERACTION_RANGE, BASE_ENTITY_INTERACTION_RANGE);
    }

    /**
     * Pure-Java passive regeneration decision computed on each survival tick.
     */
    public record PassiveRegenDecision(float healAmount, int cooldownTicks, float exhaustionCost) {
        public static final PassiveRegenDecision NONE = new PassiveRegenDecision(0.0F, 0, 0.0F);
        public static final PassiveRegenDecision FED_REGEN =
                new PassiveRegenDecision(FED_REGEN_AMOUNT, FED_REGEN_INTERVAL_TICKS, 0.35F);
        public static final PassiveRegenDecision COMBAT_REGEN =
                new PassiveRegenDecision(COMBAT_REGEN_AMOUNT, COMBAT_REGEN_INTERVAL_TICKS, 0.15F);
    }

    /**
     * Computes proportional HP when a saved legacy companion's max health is upgraded (e.g. 20 -> 200).
     * Preserves zero/dead health, never reduces current health, and clamps cleanly to {@code newMaxHealth}.
     */
    public static float computeProportionalUpgradedHealth(
            float currentHealth,
            double oldMaxHealth,
            double newMaxHealth
    ) {
        if (!Float.isFinite(currentHealth) || !Double.isFinite(oldMaxHealth) || !Double.isFinite(newMaxHealth)) {
            return Math.max(0.0F, Float.isFinite(currentHealth) ? currentHealth : 0.0F);
        }
        if (currentHealth <= 0.0F || oldMaxHealth <= 0.0 || newMaxHealth <= oldMaxHealth) {
            return currentHealth;
        }
        double ratio = Math.max(0.0, Math.min(1.0, currentHealth / oldMaxHealth));
        double scaled = ratio * newMaxHealth;
        return (float) Math.max(currentHealth, Math.min(newMaxHealth, scaled));
    }

    /**
     * Pure-Java passive regeneration schedule:
     * <ul>
     *   <li>Fed ({@code foodLevel >= 14}) outside tough combat: {@code +1.0 HP} every 20 ticks.</li>
     *   <li>During tough fights or when hungry: resilient {@code +0.5 HP} every 40 ticks.</li>
     * </ul>
     */
    public static PassiveRegenDecision computePassiveRegen(
            float currentHealth,
            float maxHealth,
            int foodLevel,
            boolean inToughFight,
            int currentCooldownTicks
    ) {
        if (!Float.isFinite(currentHealth) || !Float.isFinite(maxHealth)
                || currentHealth <= 0.0F || currentHealth >= maxHealth || currentCooldownTicks > 0) {
            return PassiveRegenDecision.NONE;
        }
        if (foodLevel >= FED_REGEN_MIN_FOOD && !inToughFight) {
            return PassiveRegenDecision.FED_REGEN;
        }
        return PassiveRegenDecision.COMBAT_REGEN;
    }

    /**
     * Pure-Java auto-eat predicate: triggers when hungry ({@code food <= 14}), when injured with
     * room in the hunger bar ({@code hp < 85% && food < 20}), or as an emergency vitality snack
     * during heavy damage ({@code hp < 60%} in combat, {@code hp < 40%} out of combat).
     */
    public static boolean shouldAutoEat(
            float currentHealth,
            float maxHealth,
            int foodLevel,
            boolean inCombat
    ) {
        if (!Float.isFinite(currentHealth) || !Float.isFinite(maxHealth)
                || currentHealth <= 0.0F || maxHealth <= 0.0F) {
            return false;
        }
        if (foodLevel <= 14) {
            return true;
        }
        double hpRatio = currentHealth / maxHealth;
        if (hpRatio < 0.85 && foodLevel < MAX_FOOD_LEVEL) {
            return true;
        }
        return hpRatio < (inCombat ? 0.60 : 0.40);
    }

    /**
     * Computes immediate vitality HP restored when eating food from inventory while injured.
     */
    public static float computeFoodHealAmount(int nutrition, String itemId) {
        if (nutrition <= 0) {
            return 0.0F;
        }
        float base = Math.max(2.0F, nutrition * 1.5F);
        if ("minecraft:enchanted_golden_apple".equals(itemId)) {
            return base + 40.0F;
        }
        if ("minecraft:golden_apple".equals(itemId)) {
            return base + 20.0F;
        }
        return base;
    }

    /**
     * Returns {@code true} when {@code raw} matches one of the 5 supported combat styles
     * ({@code auto}, {@code melee}, {@code ranged}, {@code defensive}, {@code passive}).
     */
    public static boolean isValidCombatStyle(String raw) {
        if (raw == null || raw.isBlank()) {
            return false;
        }
        if (VALID_COMBAT_STYLES.contains(raw)) {
            return true;
        }
        return VALID_COMBAT_STYLES.contains(raw.trim().toLowerCase(Locale.ROOT));
    }

    /**
     * Normalizes a combat style string to one of {@link #VALID_COMBAT_STYLES}, defaulting to {@code "auto"}.
     */
    public static String normalizeCombatStyle(String raw) {
        if (raw == null || raw.isBlank()) {
            return COMBAT_STYLE_AUTO;
        }
        if (VALID_COMBAT_STYLES.contains(raw)) {
            return raw;
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        return VALID_COMBAT_STYLES.contains(lower) ? lower : COMBAT_STYLE_AUTO;
    }

    /**
     * Validates and canonicalizes a synced FBX animation payload JSON string.
     * Preserves all valid fields (such as {@code animId}, {@code speed}, {@code blendSec},
     * {@code loop}, {@code layer}, {@code durationSec}, {@code startedAtTick},
     * {@code expressionHint}, {@code targetUuid}, {@code targetYaw}, {@code targetPitch}),
     * returning {@code ""} when blank, cleared, malformed, or exceeding {@link #MAX_ANIMATION_JSON_CHARS}.
     */
    public static String normalizeAnimationJson(String raw) {
        if (raw == null || raw.isBlank()) {
            return EMPTY_ANIMATION_JSON;
        }
        String trimmed = raw.trim();
        if (trimmed.length() > MAX_ANIMATION_JSON_CHARS * 2
                || "{}".equals(trimmed)
                || "none".equalsIgnoreCase(trimmed)
                || "clear".equalsIgnoreCase(trimmed)) {
            return EMPTY_ANIMATION_JSON;
        }
        try {
            JsonElement el = JsonParser.parseString(trimmed);
            if (el == null || !el.isJsonObject()) {
                return EMPTY_ANIMATION_JSON;
            }
            JsonObject obj = el.getAsJsonObject();
            if (obj.isEmpty()) {
                return EMPTY_ANIMATION_JSON;
            }
            if (obj.has("animId") && obj.get("animId").isJsonPrimitive()) {
                String animId = obj.get("animId").getAsString().trim();
                boolean hasLookTarget = obj.has("targetYaw") || obj.has("targetPitch");
                if (animId.isEmpty() && !hasLookTarget) {
                    return EMPTY_ANIMATION_JSON;
                }
            }
            String compact = obj.toString();
            return compact.length() <= MAX_ANIMATION_JSON_CHARS ? compact : EMPTY_ANIMATION_JSON;
        } catch (Throwable ignored) {
            return EMPTY_ANIMATION_JSON;
        }
    }

    /**
     * Builds a canonical compact animation JSON payload for {@link #setAnimationJson(String)}.
     */
    public static String buildAnimationJson(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            long startedAtTick,
            Float targetYaw,
            Float targetPitch
    ) {
        String safeAnim = animId == null ? "" : animId.trim();
        boolean hasYaw = targetYaw != null && Float.isFinite(targetYaw);
        boolean hasPitch = targetPitch != null && Float.isFinite(targetPitch);
        if (safeAnim.isEmpty() && !hasYaw && !hasPitch) {
            return EMPTY_ANIMATION_JSON;
        }
        float safeSpeed = Float.isFinite(speed) ? Math.max(0.1F, Math.min(4.0F, speed)) : 1.0F;
        float safeBlend = Float.isFinite(blendSec) ? Math.max(0.0F, Math.min(3.0F, blendSec)) : 0.25F;
        String safeLayer = (layer == null || layer.isBlank()) ? "FULL_BODY" : layer.trim().toUpperCase(Locale.ROOT);
        JsonObject obj = new JsonObject();
        obj.addProperty("animId", safeAnim);
        obj.addProperty("speed", Math.round(safeSpeed * 1000.0F) / 1000.0F);
        obj.addProperty("blendSec", Math.round(safeBlend * 1000.0F) / 1000.0F);
        obj.addProperty("loop", loop);
        obj.addProperty("layer", safeLayer);
        obj.addProperty("startedAtTick", Math.max(0L, startedAtTick));
        if (hasYaw) {
            obj.addProperty("targetYaw", Math.round(targetYaw * 100.0F) / 100.0F);
        }
        if (hasPitch) {
            obj.addProperty("targetPitch", Math.round(targetPitch * 100.0F) / 100.0F);
        }
        return normalizeAnimationJson(obj.toString());
    }

    /**
     * Pure-Java anti-drown &amp; hazard rescue predicate: returns {@code true} when the companion
     * must immediately escape to safe dry land (touching lava, falling into void, or critically
     * low oxygen while submerged in water/modded fluid).
     */
    public static boolean shouldTriggerHazardRescue(
            boolean inLava,
            boolean submergedOrInFluid,
            int airSupply,
            double y,
            int worldMinY
    ) {
        if (inLava) {
            return true;
        }
        if (Double.isFinite(y) && y < worldMinY + 2.0) {
            return true;
        }
        return submergedOrInFluid && airSupply <= EMERGENCY_AIR_RESCUE_THRESHOLD;
    }

    /**
     * Pure-Java predicate determining whether an active GoGoLoco pose should automatically stand up
     * when the companion begins walking or pathfinding.
     */
    public static boolean shouldAutoStandOnMove(
            String fbxPose,
            boolean autoStand,
            boolean poseLock,
            double horizontalSpeedSq,
            boolean hasActiveNavigationPath
    ) {
        return CompanionProfile.shouldAutoStandOnMove(
                fbxPose, autoStand, poseLock, horizontalSpeedSq, hasActiveNavigationPath
        );
    }

    /**
     * Pure-Java predicate determining whether a companion in {@code FOLLOW} mode should immediately
     * teleport near its online owner (cross-dimension or farther than {@code maxDistance} blocks).
     */
    public static boolean shouldAutoFollowTeleport(
            boolean isFollowMode,
            boolean hasActiveTask,
            boolean sameDimension,
            double distanceSq,
            double maxDistance
    ) {
        if (!isFollowMode || hasActiveTask) {
            return false;
        }
        if (!sameDimension) {
            return true;
        }
        double threshold = (Double.isFinite(maxDistance) && maxDistance > 0.0)
                ? maxDistance : AUTO_FOLLOW_TELEPORT_DISTANCE;
        return Double.isFinite(distanceSq) && distanceSq > (threshold * threshold);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_COMPANION_NAME, "Antigravity");
        builder.define(DATA_ROLE, CompanionProfile.ROLE_ASSISTANT);
        builder.define(DATA_SKIN_ID, CompanionProfile.SKIN_ANTIGRAVITY);
        builder.define(DATA_SLIM, false);
        builder.define(DATA_STATUS_TEXT, "Idle");
        builder.define(DATA_ACTIVE_TASK, "");
        builder.define(DATA_AI_MODE, CompanionProfile.AI_MODE_HYBRID);
        builder.define(DATA_OWNER_UUID, "");
        builder.define(DATA_FOOD_LEVEL, MAX_FOOD_LEVEL);
        builder.define(DATA_CROUCHING, false);
        builder.define(DATA_SPEAKING, false);
        builder.define(DATA_VOICE_HEARING, false);
        builder.define(DATA_VOICE_AMPLITUDE, -1.0F);
        builder.define(DATA_FBX_MODEL, "");
        builder.define(DATA_FBX_POSE, "");
        builder.define(DATA_FBX_MENU_JSON, CompanionProfile.EMPTY_FBX_MENU_JSON);
        builder.define(DATA_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON);
        builder.define(DATA_AUTO_EMOTES, CompanionProfile.DEFAULT_AUTO_EMOTES);
        builder.define(DATA_AUTO_IDLE_POSE, CompanionProfile.DEFAULT_AUTO_IDLE_POSE);
        builder.define(DATA_IDLE_DELAY_SEC, CompanionProfile.DEFAULT_IDLE_DELAY_SEC);
        builder.define(DATA_FAVORITE_OUTFITS_JSON, CompanionProfile.EMPTY_FAVORITE_OUTFITS_JSON);
        builder.define(DATA_VOICE_PROFILE_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON);
        builder.define(DATA_ANIMATION_JSON, EMPTY_ANIMATION_JSON);
        builder.define(DATA_EXPRESSION_WEIGHTS_JSON, "");
        builder.define(DATA_COMBAT_STYLE, COMBAT_STYLE_AUTO);
        builder.define(DATA_GAZE_YAW, 0.0F);
        builder.define(DATA_GAZE_PITCH, 0.0F);
        builder.define(DATA_GAZE_PRIORITY, CompanionGazeTracker.GazePriority.NONE.id());
    }

    @Override
    public boolean isPersistenceRequired() {
        return true;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return false;
    }

    @Override
    public void onAddedToLevel() {
        super.onAddedToLevel();
        if (!level().isClientSide() && level() instanceof ServerLevel serverLevel) {
            ensureTankBaseAttributes();
            if (!CompanionManager.registerLoaded(serverLevel, this)) {
                return;
            }
            syncSavedDataNow(serverLevel, true);
            int cx = getBlockX() >> 4;
            int cz = getBlockZ() >> 4;
            lastTrackedChunkX = cx;
            lastTrackedChunkZ = cz;
            lastTrackedDimKey = serverLevel.dimension();
            boolean ownerOnline = findOnlineOwnerFast(serverLevel) != null;
            lastForcedChunkOwnerOnline = ownerOnline;
            if (ownerOnline) {
                CompanionManager.updateForcedChunk(serverLevel.getServer(), getUUID(), serverLevel, cx, cz);
            }
            if (!initHooksCalled) {
                initHooksCalled = true;
                CompanionManager.invokeEntityInitHooks(this);
            }
            syncEquipmentFromInventory();
        }
    }

    /**
     * Upgrades already-spawned/saved or newly spawned companions to at least the Wave 2 tank base
     * attribute floor ({@code MAX_HEALTH >= 200.0}, {@code ARMOR >= 20.0}, {@code ARMOR_TOUGHNESS >= 12.0},
     * {@code KNOCKBACK_RESISTANCE >= 0.65}, {@code ATTACK_DAMAGE >= 10.0}, {@code MOVEMENT_SPEED >= 0.36},
     * {@code STEP_HEIGHT >= 1.05}), proportionally healing current HP when {@code MAX_HEALTH} increases.
     * Never downgrades higher attribute values.
     *
     * @return {@code true} if any base attribute was upgraded
     */
    public boolean ensureTankBaseAttributes() {
        boolean upgraded = false;
        AttributeInstance maxHpAttr = getAttribute(Attributes.MAX_HEALTH);
        if (maxHpAttr != null && maxHpAttr.getBaseValue() < BASE_MAX_HEALTH) {
            double oldMaxHp = getMaxHealth();
            float oldHp = getHealth();
            maxHpAttr.setBaseValue(BASE_MAX_HEALTH);
            double newMaxHp = getMaxHealth();
            if (oldHp > 0.0F && newMaxHp > oldMaxHp) {
                setHealth(computeProportionalUpgradedHealth(oldHp, oldMaxHp, newMaxHp));
            }
            upgraded = true;
        } else if (tankStatsVersion < TANK_STATS_VERSION) {
            // Legacy NBT may omit default max_health (20.0) while preserving Health <= 20.0.
            float oldHp = getHealth();
            double newMaxHp = getMaxHealth();
            if (oldHp > 0.0F && oldHp <= (float) LEGACY_BASE_MAX_HEALTH && newMaxHp > LEGACY_BASE_MAX_HEALTH) {
                setHealth(computeProportionalUpgradedHealth(oldHp, LEGACY_BASE_MAX_HEALTH, newMaxHp));
                upgraded = true;
            }
        }
        upgraded |= ensureAttributeFloor(Attributes.ARMOR, BASE_ARMOR);
        upgraded |= ensureAttributeFloor(Attributes.ARMOR_TOUGHNESS, BASE_ARMOR_TOUGHNESS);
        upgraded |= ensureAttributeFloor(Attributes.KNOCKBACK_RESISTANCE, BASE_KNOCKBACK_RESISTANCE);
        upgraded |= ensureAttributeFloor(Attributes.ATTACK_DAMAGE, BASE_ATTACK_DAMAGE);
        upgraded |= ensureAttributeFloor(Attributes.MOVEMENT_SPEED, BASE_MOVEMENT_SPEED);
        upgraded |= ensureAttributeFloor(Attributes.STEP_HEIGHT, BASE_STEP_HEIGHT);
        if (tankStatsVersion < TANK_STATS_VERSION) {
            tankStatsVersion = TANK_STATS_VERSION;
        }
        return upgraded;
    }

    private boolean ensureAttributeFloor(Holder<Attribute> attribute, double minBaseValue) {
        AttributeInstance inst = getAttribute(attribute);
        if (inst != null && inst.getBaseValue() < minBaseValue) {
            inst.setBaseValue(minBaseValue);
            return true;
        }
        return false;
    }

    private double safeAttributeValue(Holder<Attribute> attribute, double fallback) {
        AttributeInstance inst = getAttribute(attribute);
        return inst != null ? inst.getValue() : fallback;
    }

    @Override
    public void remove(RemovalReason reason) {
        if (!level().isClientSide()) {
            UUID id = getUUID();
            invalidateCachedOwner();
            if (level() instanceof ServerLevel sl) {
                if (CompanionSavedData.shouldPreserveOnRemoval(reason)) {
                    syncSavedDataNow(sl, true);
                } else {
                    CompanionSavedData saved = CompanionSavedData.get(sl.getServer());
                    if (saved != null) {
                        saved.remove(id);
                    }
                }
                CompanionManager.releaseForcedChunk(sl.getServer(), id);
            }
            CompanionManager.unregister(this);
            if (reason != null && reason.shouldDestroy()) {
                com.oalgocraft.mind.companion.ai.CompanionMeleeCombat.clearState(id);
                com.oalgocraft.mind.companion.ai.CompanionRangedCombat.clearState(id);
                com.oalgocraft.mind.companion.ai.CompanionAnimationController.clearState(id);
            }
        }
        super.remove(reason);
    }

    /**
     * Pure-Java helper returning {@code true} when {@code attackerUuid} belongs to this companion
     * itself or to this companion's {@link CompanionFakePlayerBridge} {@code FakePlayer}.
     */
    public static boolean isSelfOrOwnFakePlayerUuid(UUID selfUuid, UUID fakePlayerUuid, UUID attackerUuid) {
        if (attackerUuid == null) {
            return false;
        }
        if (selfUuid != null && selfUuid.equals(attackerUuid)) {
            return true;
        }
        return fakePlayerUuid != null && fakePlayerUuid.equals(attackerUuid);
    }

    private boolean isSelfOrOwnFakePlayer(Entity entity) {
        if (entity == null) {
            return false;
        }
        if (entity == this) {
            return true;
        }
        CompanionFakePlayerBridge bridge = this.fakePlayerBridge;
        UUID fpUuid = bridge != null ? bridge.fakePlayerUuid() : null;
        return isSelfOrOwnFakePlayerUuid(getUUID(), fpUuid, entity.getUUID());
    }

    @Override
    public void setTarget(LivingEntity target) {
        if (target != null && (isOwner(target) || isSelfOrOwnFakePlayer(target) || target instanceof OalgoCompanionEntity)) {
            return;
        }
        super.setTarget(target);
    }

    @Override
    public boolean canAttack(LivingEntity target) {
        if (target == null || isOwner(target) || isSelfOrOwnFakePlayer(target) || target instanceof OalgoCompanionEntity) {
            return false;
        }
        return super.canAttack(target);
    }

    @Override
    public boolean doHurtTarget(ServerLevel level, Entity target) {
        if (target == null || isOwner(target) || isSelfOrOwnFakePlayer(target) || target instanceof OalgoCompanionEntity) {
            return false;
        }
        return super.doHurtTarget(level, target);
    }

    @Override
    public boolean hurtServer(ServerLevel level, DamageSource source, float amount) {
        Entity attacker = source != null ? source.getEntity() : null;
        Entity direct = source != null ? source.getDirectEntity() : null;
        if (isSelfOrOwnFakePlayer(attacker) || isSelfOrOwnFakePlayer(direct)) {
            return false;
        }
        if (attacker instanceof OalgoCompanionEntity other) {
            UUID myOwner = getOwnerUuid();
            if (myOwner != null && myOwner.equals(other.getOwnerUuid())) {
                return false;
            }
        }
        boolean hurt = super.hurtServer(level, source, amount);
        if (hurt && amount > 0.0F) {
            this.recentCombatTicks = Math.max(this.recentCombatTicks, RECENT_COMBAT_WINDOW_TICKS);
        }
        return hurt;
    }

    public boolean isRecentlyInCombat() {
        return recentCombatTicks > 0 || getTarget() != null;
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (!isAlive()) {
            return;
        }
        if (level().isClientSide()) {
            tickClientGaze();
            return;
        }

        // Keep vanilla posture synchronized with companion crouching flag.
        boolean crouch = isCrouchingFlag();
        if (isShiftKeyDown() != crouch) {
            setShiftKeyDown(crouch);
            setPose(crouch ? Pose.CROUCHING : Pose.STANDING);
        }

        // Dragon wing flight hover damping & smooth glide landing with zero fall damage.
        if (wingFlying) {
            if (wingFlightTicks > 0) {
                wingFlightTicks--;
                if (!isNoGravity()) {
                    setNoGravity(true);
                }
                resetFallDistance();
                Vec3 v = getDeltaMovement();
                setDeltaMovement(v.x * 0.82, v.y * 0.72, v.z * 0.82);
            } else {
                stopWingFlying();
            }
        } else if (safeLandingGraceTicks > 0) {
            safeLandingGraceTicks--;
            resetFallDistance();
            if (onGround()) {
                safeLandingGraceTicks = 0;
            } else {
                Vec3 v = getDeltaMovement();
                if (v.y < -0.22) {
                    setDeltaMovement(v.x, -0.22, v.z);
                }
            }
        }

        // GoGoLoco auto-stand: smoothly exit sit/lay/pose when walking or pathfinding unless poseLock is ON.
        if (autoStandGraceTicks > 0) {
            autoStandGraceTicks--;
        } else {
            String activePose = getFbxPose();
            if (!activePose.isEmpty()) {
                CompanionProfile.GoGoLocoState gogo = getFbxGoGoLocoState();
                boolean navigating = getNavigation() != null && !getNavigation().isDone();
                double horizSpeedSq = getDeltaMovement().horizontalDistanceSqr();
                if (shouldAutoStandOnMove(activePose, gogo.autoStand(), gogo.poseLock(), horizSpeedSq, navigating)) {
                    setFbxPose("");
                }
            }
        }

        if (voiceHearingTimerTicks > 0) {
            voiceHearingTimerTicks--;
            if (voiceHearingTimerTicks == 0 && isVoiceHearing()) {
                setVoiceHearing(false);
            }
        }

        if (isSpeaking()) {
            float liveAmplitude = resolveLiveSpeakingAmplitude(
                    CompanionVoiceManager.getInstance(), getUUID(), true);
            setVoiceAmplitude(liveAmplitude);
        } else if (lastSyncedVoiceAmplitude >= 0.0F) {
            setVoiceAmplitude(-1.0F);
        }

        if (level() instanceof ServerLevel serverLevel) {
            tickSurvival(serverLevel);
            tickPersistenceAndAutoFollow(serverLevel);
            if (pickupSuppressTicks > 0) {
                pickupSuppressTicks--;
            } else {
                int pickupInterval = getActiveTask().isEmpty() ? 10 : 5;
                if (++pickupScanTicks >= pickupInterval) {
                    pickupScanTicks = 0;
                    pickupNearbyItems(serverLevel);
                }
            }
        }

        if (++equipSyncTicks >= 20) {
            equipSyncTicks = 0;
            syncEquipmentFromInventory();
        }

        Consumer<OalgoCompanionEntity> localHook = this.tickHook;
        if (localHook != null) {
            try {
                localHook.accept(this);
            } catch (Exception | LinkageError t) {
                LOG.warn("[oalgomind] Companion local tickHook failed for {}: {}", getCompanionName(), t.toString());
            }
        }
        CompanionManager.invokeEntityTickHooks(this);

        if (activeBlockFocusTicks > 0) {
            activeBlockFocusTicks--;
            if (activeBlockFocusTicks == 0) {
                activeBlockFocus = null;
            }
        }
        if (gazePartnerOverrideTicks > 0) {
            gazePartnerOverrideTicks--;
            if (gazePartnerOverrideTicks == 0) {
                gazePartnerOverrideUuid = null;
            }
        }
        if (level() instanceof ServerLevel serverLevel) {
            tickAffectionPartnerAlignment(serverLevel);
            tickServerGaze(serverLevel);
        }
    }

    // -------------------------------------------------------------------------
    // Real-Time Eye/Neck/Head Gaze Tracking & Hug/Caress Partner Alignment Polish
    // -------------------------------------------------------------------------

    /**
     * Registers a client-only per-tick callback invoked after client-side gaze updates so the
     * client bridge can forward {@code (relYawDeg, relPitchDeg)} to FBXCraft every client tick
     * without introducing any client class references into {@link OalgoCompanionEntity}.
     */
    public static void setClientGazeTickHook(Consumer<OalgoCompanionEntity> hook) {
        clientGazeTickHook = hook;
    }

    /** Returns this companion's dedicated {@link CompanionGazeTracker} smoother instance. */
    public CompanionGazeTracker getGazeTracker() {
        return gazeTracker;
    }

    public float getSyncedGazeYawDeg() {
        return CompanionGazeTracker.clampYawDeg(entityData.get(DATA_GAZE_YAW));
    }

    public float getSyncedGazePitchDeg() {
        return CompanionGazeTracker.clampPitchDeg(entityData.get(DATA_GAZE_PITCH));
    }

    public CompanionGazeTracker.GazePriority getSyncedGazePriority() {
        return CompanionGazeTracker.GazePriority.fromId(entityData.get(DATA_GAZE_PRIORITY));
    }

    public float getClientGazeYawDeg() {
        return clientGazeYawDeg;
    }

    public float getClientGazePitchDeg() {
        return clientGazePitchDeg;
    }

    public CompanionGazeTracker.GazePriority getClientGazePriority() {
        return clientGazePriority;
    }

    public boolean isClientGazeActive() {
        return clientGazeActive;
    }

    /**
     * Marks a block currently being mined, placed, or interacted with so Priority 3
     * ({@link CompanionGazeTracker.GazePriority#ACTIVE_BLOCK}) smoothly locks eye/head gaze onto it.
     */
    public void markActiveBlockFocus(BlockPos pos, int holdTicks) {
        if (pos == null || holdTicks <= 0) {
            return;
        }
        this.activeBlockFocus = pos.immutable();
        this.activeBlockFocusTicks = Math.max(this.activeBlockFocusTicks, Math.min(200, holdTicks));
    }

    public BlockPos getActiveBlockFocus() {
        return activeBlockFocusTicks > 0 ? activeBlockFocus : null;
    }

    public void clearActiveBlockFocus() {
        this.activeBlockFocus = null;
        this.activeBlockFocusTicks = 0;
    }

    /**
     * Explicitly binds a hug/caress partner for Priority 1 eye contact and critically damped
     * {@code 0.72m}/{@code 0.95m} partner spacing polish.
     */
    public void setGazePartnerOverride(UUID partnerUuid, double desiredDist, boolean behindPartner, int holdTicks) {
        if (partnerUuid == null || holdTicks <= 0) {
            clearGazePartnerOverride();
            return;
        }
        this.gazePartnerOverrideUuid = partnerUuid;
        this.gazePartnerDesiredDist = (Double.isFinite(desiredDist) && desiredDist >= 0.45 && desiredDist <= 2.5)
                ? desiredDist : CompanionGazeTracker.HUG_DISTANCE_BLOCKS;
        this.gazePartnerBehind = behindPartner;
        this.gazePartnerOverrideTicks = Math.min(600, holdTicks);
    }

    public void clearGazePartnerOverride() {
        this.gazePartnerOverrideUuid = null;
        this.gazePartnerOverrideTicks = 0;
        this.gazePartnerBehind = false;
    }

    /**
     * Resolves the currently active affection/interaction partner UUID (explicit override or
     * synced {@code animationJson.targetUuid}), cached zero-alloc per JSON string.
     */
    public UUID resolveActiveGazePartnerUuid() {
        if (gazePartnerOverrideTicks > 0 && gazePartnerOverrideUuid != null) {
            return gazePartnerOverrideUuid;
        }
        return getAnimationMetaFast().targetUuid();
    }

    /** Returns the cached active {@code animId} from {@code animationJson} (empty when idle/auto). */
    public String getActiveAnimationIdFast() {
        return getAnimationMetaFast().animId();
    }

    /**
     * Applies critically damped arrival and smooth shortest-arc facing toward {@code partner} at
     * exact {@code 0.72m} (hug) or {@code 0.95m} (caress) spacing so the companion never snaps or
     * overshoots her partner.
     *
     * @return the computed {@link CompanionGazeTracker.PartnerAlignmentStep}, or {@code null} if invalid
     */
    public CompanionGazeTracker.PartnerAlignmentStep applyPartnerAlignmentDamping(
            LivingEntity partner,
            double desiredDistance,
            boolean behindPartner
    ) {
        if (partner == null || !partner.isAlive() || partner == this || partner.level() != level()) {
            return null;
        }
        Vec3 vel = getDeltaMovement();
        CompanionGazeTracker.PartnerAlignmentStep step = CompanionGazeTracker.computePartnerAlignmentStep(
                getX(), getY(), getZ(),
                vel.x, vel.z,
                getYRot(), getXRot(), getEyeHeight(),
                partner.getX(), partner.getY(), partner.getZ(),
                partner.getYRot(), partner.getEyeHeight(),
                desiredDistance,
                behindPartner,
                CompanionGazeTracker.DEFAULT_DT_SEC
        );

        // Smooth shortest-arc body, head, and pitch facing (zero snap)
        setYRot(step.nextBodyYawDeg());
        setYBodyRot(step.nextBodyYawDeg());
        setYHeadRot(step.nextBodyYawDeg());
        setXRot(step.nextHeadPitchDeg());
        double aimY = partner.getY() + partner.getEyeHeight() * 0.94;
        getLookControl().setLookAt(partner.getX(), aimY, partner.getZ(), 18.0F, 18.0F);

        // Critically damped arrival velocity / zero-overshoot hold when on compatible elevation
        if (Math.abs(partner.getY() - getY()) <= 1.25) {
            if (step.arrived() || step.tooClose()) {
                getNavigation().stop();
                getMoveControl().setWantedPosition(getX(), getY(), getZ(), 0.0);
                setDeltaMovement(step.nextVelX(), vel.y, step.nextVelZ());
            } else if (step.distanceToStand() <= CompanionGazeTracker.PARTNER_DAMPED_APPROACH_RADIUS) {
                getNavigation().stop();
                getMoveControl().setWantedPosition(
                        step.standX(), step.standY(), step.standZ(), step.moveSpeedScale());
                setDeltaMovement(step.nextVelX(), vel.y, step.nextVelZ());
            }
        }
        return step;
    }

    private void tickAffectionPartnerAlignment(ServerLevel serverLevel) {
        UUID partnerUuid = null;
        double desiredDist = CompanionGazeTracker.HUG_DISTANCE_BLOCKS;
        boolean behind = false;

        if (gazePartnerOverrideTicks > 0 && gazePartnerOverrideUuid != null) {
            partnerUuid = gazePartnerOverrideUuid;
            desiredDist = gazePartnerDesiredDist;
            behind = gazePartnerBehind;
        } else {
            CachedAnimationMeta meta = getAnimationMetaFast();
            if (meta.targetUuid() != null && CompanionGazeTracker.isAffectionClipId(meta.animId())) {
                partnerUuid = meta.targetUuid();
                desiredDist = CompanionGazeTracker.desiredAffectionDistance(meta.animId());
                behind = CompanionGazeTracker.isBehindPartnerClipId(meta.animId());
            }
        }

        if (partnerUuid == null) {
            return;
        }
        Entity partnerEntity = serverLevel.getPlayerByUUID(partnerUuid);
        if (partnerEntity == null) {
            partnerEntity = serverLevel.getEntity(partnerUuid);
        }
        if (partnerEntity instanceof LivingEntity partner && partner.isAlive()
                && partner.level() == serverLevel && distanceToSqr(partner) <= 36.0) {
            applyPartnerAlignmentDamping(partner, desiredDist, behind);
        }
    }

    private void tickServerGaze(ServerLevel serverLevel) {
        CompanionGazeTracker.GazeInput input = CompanionGazeTracker.buildServerInput(this, serverLevel);
        CompanionGazeTracker.GazeResult result = gazeTracker.update(input, CompanionGazeTracker.DEFAULT_DT_SEC);
        syncGazeToClients(result);
    }

    private void tickClientGaze() {
        CachedAnimationMeta meta = getAnimationMetaFast();
        CompanionGazeTracker.GazeResult raw = CompanionGazeTracker.evaluateClientFrame(
                this,
                this.yBodyRot,
                1.0F,
                meta.animId(),
                meta.targetUuidStr(),
                meta.targetYaw(),
                meta.targetPitch(),
                getFbxPose()
        );
        CompanionGazeTracker.GazeResult smooth = gazeTracker.smoothTowardAtAge(raw, this.tickCount);
        this.clientGazeYawDeg = smooth.relYawDeg();
        this.clientGazePitchDeg = smooth.relPitchDeg();
        this.clientGazePriority = smooth.priority();
        this.clientGazeActive = smooth.active();

        Consumer<OalgoCompanionEntity> hook = clientGazeTickHook;
        if (hook != null) {
            try {
                hook.accept(this);
            } catch (Exception | LinkageError ignored) {
            }
        }
    }

    private void syncGazeToClients(CompanionGazeTracker.GazeResult result) {
        float targetYaw = result.active() ? result.relYawDeg() : 0.0F;
        float targetPitch = result.active() ? result.relPitchDeg() : 0.0F;
        int targetPriorityId = result.active()
                ? result.priority().id()
                : CompanionGazeTracker.GazePriority.NONE.id();

        if (lastSyncedGazePriority != targetPriorityId) {
            lastSyncedGazePriority = targetPriorityId;
            entityData.set(DATA_GAZE_PRIORITY, targetPriorityId);
        }
        if (Math.abs(lastSyncedGazeYaw - targetYaw) >= 0.25F) {
            lastSyncedGazeYaw = targetYaw;
            entityData.set(DATA_GAZE_YAW, targetYaw);
        }
        if (Math.abs(lastSyncedGazePitch - targetPitch) >= 0.25F) {
            lastSyncedGazePitch = targetPitch;
            entityData.set(DATA_GAZE_PITCH, targetPitch);
        }
    }

    private CachedAnimationMeta getAnimationMetaFast() {
        String raw = getAnimationJson();
        if (raw == null || raw.isEmpty()) {
            return EMPTY_ANIMATION_META;
        }
        CachedAnimationMeta cached = this.cachedAnimationMeta;
        if (cached != null && (raw == cached.raw() || raw.equals(cached.raw()))) {
            return cached;
        }
        JsonObject obj = parseAnimationJsonObject(raw);
        String animId = "";
        if (obj.has("animId") && obj.get("animId").isJsonPrimitive()) {
            animId = obj.get("animId").getAsString().trim();
        } else if (obj.has("anim_id") && obj.get("anim_id").isJsonPrimitive()) {
            animId = obj.get("anim_id").getAsString().trim();
        }
        UUID targetUuid = null;
        String targetUuidStr = "";
        String uuidRaw = "";
        if (obj.has("targetUuid") && obj.get("targetUuid").isJsonPrimitive()) {
            uuidRaw = obj.get("targetUuid").getAsString().trim();
        } else if (obj.has("target_uuid") && obj.get("target_uuid").isJsonPrimitive()) {
            uuidRaw = obj.get("target_uuid").getAsString().trim();
        }
        if (!uuidRaw.isEmpty()) {
            targetUuid = CompanionProfile.parseUuidFast(uuidRaw);
            if (targetUuid != null) {
                targetUuidStr = targetUuid.toString();
            }
        }
        Float targetYaw = readOptionalAnimFloat(obj, "targetYaw", "target_yaw");
        Float targetPitch = readOptionalAnimFloat(obj, "targetPitch", "target_pitch");
        CachedAnimationMeta fresh = new CachedAnimationMeta(
                raw, animId, targetUuid, targetUuidStr, targetYaw, targetPitch);
        this.cachedAnimationMeta = fresh;
        return fresh;
    }

    private static Float readOptionalAnimFloat(JsonObject obj, String primary, String fallback) {
        JsonElement el = obj.has(primary) ? obj.get(primary) : obj.get(fallback);
        if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isNumber()) {
            try {
                float v = el.getAsFloat();
                return Float.isFinite(v) ? v : null;
            } catch (RuntimeException ignored) {
                return null;
            }
        }
        return null;
    }

    public void suppressItemPickup(int ticks) {
        this.pickupSuppressTicks = Math.max(this.pickupSuppressTicks, Math.max(0, ticks));
    }

    public boolean isItemPickupSuppressed() {
        return this.pickupSuppressTicks > 0;
    }

    public boolean isWingFlying() {
        return this.wingFlying && this.wingFlightTicks > 0;
    }

    /**
     * Returns {@code true} if the companion's dragon wings are enabled (default {@code true} unless
     * explicitly toggled off via an FBX menu override containing {@code "wing"}).
     */
    public boolean hasWingsEnabled() {
        return getCachedFbxMenu().wingsEnabled();
    }

    private static boolean computeWingsEnabled(Map<String, Float> overrides) {
        if (overrides == null || overrides.isEmpty()) {
            return true;
        }
        for (Map.Entry<String, Float> entry : overrides.entrySet()) {
            String key = entry.getKey();
            if (key != null && containsIgnoreCaseAscii(key, "wing")) {
                Float val = entry.getValue();
                return val != null && val > 0.05F;
            }
        }
        return true;
    }

    private static boolean containsIgnoreCaseAscii(String haystack, String needle) {
        int nLen = needle.length();
        int max = haystack.length() - nLen;
        if (max < 0) {
            return false;
        }
        char firstLo = needle.charAt(0);
        char firstHi = Character.toUpperCase(firstLo);
        for (int i = 0; i <= max; i++) {
            char c = haystack.charAt(i);
            if ((c == firstLo || c == firstHi) && haystack.regionMatches(true, i, needle, 0, nLen)) {
                return true;
            }
        }
        return false;
    }

    /**
     * Activates or refreshes short-range dragon wing flight for reaching elevated treetops/ledges.
     */
    public void keepWingFlying(int ticks) {
        if (!hasWingsEnabled()) {
            return;
        }
        this.wingFlying = true;
        this.wingFlightTicks = Math.max(this.wingFlightTicks, Math.max(1, ticks));
        this.safeLandingGraceTicks = Math.max(this.safeLandingGraceTicks, 120);
        this.setNoGravity(true);
        this.resetFallDistance();
    }

    /**
     * Ends active wing flight and transitions into a gentle glide landing with fall-damage immunity.
     */
    public void stopWingFlying() {
        if (this.wingFlying || this.wingFlightTicks > 0) {
            this.wingFlying = false;
            this.wingFlightTicks = 0;
            this.safeLandingGraceTicks = Math.max(this.safeLandingGraceTicks, 100);
            this.setNoGravity(false);
            this.resetFallDistance();
        }
    }

    public CompanionProfile.NbtDirtyTracker getProfileNbtTracker() {
        return profileNbtTracker;
    }

    public String getCachedDimensionId() {
        Level lvl = level();
        if (lvl == null) {
            return "minecraft:overworld";
        }
        ResourceKey<Level> key = lvl.dimension();
        if (key == this.cachedDimKey && this.cachedDimId != null) {
            return this.cachedDimId;
        }
        String id = key.identifier().toString();
        this.cachedDimKey = key;
        this.cachedDimId = id;
        return id;
    }

    public String getCachedOutfitJson() {
        return profileNbtTracker.getOrSerializeOutfitJson(this.profile, getCombatStyle());
    }

    public CompanionInventory.SavedSnapshot getOrRefreshInventorySnapshot() {
        CompanionInventory.SavedSnapshot prev = this.cachedInventorySnapshot;
        if (prev != null && !hasInventoryChangedSinceSnapshot(prev)) {
            return prev;
        }
        CompanionInventory.SavedSnapshot fresh = inventory.toSavedSnapshot();
        this.cachedInventorySnapshot = fresh;
        return fresh;
    }

    private boolean hasInventoryChangedSinceSnapshot(CompanionInventory.SavedSnapshot snap) {
        if (inventory.getSelectedHotbar() != snap.selectedHotbar()) {
            return true;
        }
        List<ItemStackWithSlot> snapMain = snap.main();
        int idx = 0;
        int mainSnapSize = snapMain.size();
        for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
            ItemStack live = inventory.getItem(i);
            if (!live.isEmpty()) {
                if (idx >= mainSnapSize) {
                    return true;
                }
                ItemStackWithSlot entry = snapMain.get(idx++);
                if (entry.slot() != i
                        || entry.stack().getCount() != live.getCount()
                        || !ItemStack.isSameItemSameComponents(entry.stack(), live)) {
                    return true;
                }
            }
        }
        if (idx != mainSnapSize) {
            return true;
        }
        List<ItemStackWithSlot> snapArmor = snap.armor();
        idx = 0;
        int armorSnapSize = snapArmor.size();
        for (int i = 0; i < CompanionInventory.ARMOR_SIZE; i++) {
            EquipmentSlot slot = CompanionInventory.slotForArmorIndex(i);
            ItemStack live = slot != null ? inventory.getArmor(slot) : ItemStack.EMPTY;
            if (!live.isEmpty()) {
                if (idx >= armorSnapSize) {
                    return true;
                }
                ItemStackWithSlot entry = snapArmor.get(idx++);
                if (entry.slot() != i
                        || entry.stack().getCount() != live.getCount()
                        || !ItemStack.isSameItemSameComponents(entry.stack(), live)) {
                    return true;
                }
            }
        }
        if (idx != armorSnapSize) {
            return true;
        }
        List<ItemStackWithSlot> snapOff = snap.offhand();
        ItemStack liveOff = inventory.getOffHand();
        if (liveOff.isEmpty()) {
            return !snapOff.isEmpty();
        }
        if (snapOff.size() != 1) {
            return true;
        }
        ItemStackWithSlot offEntry = snapOff.get(0);
        return offEntry.slot() != 0
                || offEntry.stack().getCount() != liveOff.getCount()
                || !ItemStack.isSameItemSameComponents(offEntry.stack(), liveOff);
    }

    private boolean hasSavedDataChangedSinceLastSync(ServerLevel serverLevel) {
        if (!hasSyncedSavedData || savedDataDirty) {
            return true;
        }
        if (serverLevel.dimension() != lastSyncedDimKey) {
            return true;
        }
        double dx = getX() - lastSyncedX;
        double dy = getY() - lastSyncedY;
        double dz = getZ() - lastSyncedZ;
        if ((dx * dx + dy * dy + dz * dz) > SAVED_DATA_POS_CHANGE_SQ) {
            return true;
        }
        CompanionProfile currentProfile = this.profile;
        if (currentProfile != lastSyncedProfile && !Objects.equals(currentProfile, lastSyncedProfile)) {
            return true;
        }
        if (!getCombatStyle().equals(lastSyncedCombatStyle)) {
            return true;
        }
        if (!getCompanionName().equals(lastSyncedName)) {
            return true;
        }
        if (!getOwnerUuidStr().equals(lastSyncedOwnerUuid)) {
            return true;
        }
        CompanionInventory.SavedSnapshot prevInv = this.cachedInventorySnapshot;
        return prevInv == null || hasInventoryChangedSinceSnapshot(prevInv);
    }

    private void syncSavedDataNow(ServerLevel serverLevel, boolean force) {
        CompanionSavedData saved = CompanionSavedData.get(serverLevel.getServer());
        if (saved == null) {
            return;
        }
        if (!force && saved.contains(getUUID()) && !hasSavedDataChangedSinceLastSync(serverLevel)) {
            return;
        }
        CompanionSavedData.SavedCompanionRecord record = CompanionSavedData.SavedCompanionRecord.fromEntity(this);
        if (force) {
            saved.upsert(record);
        } else {
            saved.upsertIfChanged(record);
        }
        this.hasSyncedSavedData = true;
        this.savedDataDirty = false;
        this.lastSyncedDimKey = serverLevel.dimension();
        this.lastSyncedX = getX();
        this.lastSyncedY = getY();
        this.lastSyncedZ = getZ();
        this.lastSyncedProfile = this.profile;
        this.lastSyncedCombatStyle = getCombatStyle();
        this.lastSyncedName = getCompanionName();
        this.lastSyncedOwnerUuid = getOwnerUuidStr();
    }

    private void tickPersistenceAndAutoFollow(ServerLevel serverLevel) {
        int cx = getBlockX() >> 4;
        int cz = getBlockZ() >> 4;
        ResourceKey<Level> dimKey = serverLevel.dimension();
        boolean chunkChanged = cx != lastTrackedChunkX || cz != lastTrackedChunkZ || dimKey != lastTrackedDimKey;
        ServerPlayer onlineOwner = findOnlineOwnerFast(serverLevel);
        boolean ownerOnline = onlineOwner != null;
        if (chunkChanged || ++savedDataSyncTicks >= SAVED_DATA_SYNC_INTERVAL_TICKS) {
            savedDataSyncTicks = 0;
            lastTrackedChunkX = cx;
            lastTrackedChunkZ = cz;
            lastTrackedDimKey = dimKey;
            syncSavedDataNow(serverLevel, chunkChanged);
            if (chunkChanged || ownerOnline != lastForcedChunkOwnerOnline) {
                lastForcedChunkOwnerOnline = ownerOnline;
                if (ownerOnline) {
                    CompanionManager.updateForcedChunk(serverLevel.getServer(), getUUID(), serverLevel, cx, cz);
                } else {
                    CompanionManager.releaseForcedChunk(serverLevel.getServer(), getUUID());
                }
            }
        }

        if (autoFollowTeleportCooldownTicks > 0) {
            autoFollowTeleportCooldownTicks--;
            return;
        }
        if (onlineOwner == null) {
            return;
        }
        if (!(onlineOwner.level() instanceof ServerLevel ownerLevel)) {
            return;
        }
        com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorState bState =
                com.oalgocraft.mind.companion.ai.CompanionActionExecutor.getBehavior(getUUID());
        boolean isFollowMode = bState != null
                && bState.mode == com.oalgocraft.mind.companion.ai.CompanionActionExecutor.BehaviorMode.FOLLOW;
        boolean hasActiveTask = com.oalgocraft.mind.companion.ai.CompanionTaskQueue.get(this).hasActiveTask();
        boolean sameDim = dimKey == ownerLevel.dimension();
        double distSq = sameDim ? this.distanceToSqr(onlineOwner) : Double.POSITIVE_INFINITY;
        if (shouldAutoFollowTeleport(isFollowMode, hasActiveTask, sameDim, distSq, AUTO_FOLLOW_TELEPORT_DISTANCE)) {
            autoFollowTeleportCooldownTicks = AUTO_FOLLOW_TELEPORT_COOLDOWN_TICKS;
            com.oalgocraft.mind.companion.ai.CompanionPathNavigator.teleportNear(
                    this, ownerLevel, onlineOwner.blockPosition());
            setStatusText("Following owner");
        }
    }

    private void tickSurvival(ServerLevel level) {
        double moveSq = getDeltaMovement().horizontalDistanceSqr();
        if (moveSq > 0.0025) {
            exhaustion += 0.006F;
        } else if (!getActiveTask().isEmpty()) {
            exhaustion += 0.003F;
        }

        int food = getFoodLevel();
        if (exhaustion >= 4.0F) {
            exhaustion -= 4.0F;
            if (saturation > 0.0F) {
                saturation = Math.max(0.0F, saturation - 1.0F);
            } else if (food > MIN_IDLE_FOOD_LEVEL || (food > 0 && getTarget() != null)) {
                food = Math.max(0, food - 1);
                setFoodLevel(food);
            }
        }

        if (recentCombatTicks > 0) {
            recentCombatTicks--;
        }
        if (regenCooldownTicks > 0) {
            regenCooldownTicks--;
        }
        if (autoEatCooldownTicks > 0) {
            autoEatCooldownTicks--;
        }

        boolean inToughFight = recentCombatTicks > 0 || getTarget() != null;
        PassiveRegenDecision regen = computePassiveRegen(
                getHealth(), getMaxHealth(), food, inToughFight, regenCooldownTicks);
        if (regen.healAmount() > 0.0F) {
            heal(regen.healAmount());
            exhaustion += regen.exhaustionCost();
            regenCooldownTicks = regen.cooldownTicks();
        }

        if (shouldAutoEat(getHealth(), getMaxHealth(), food, inToughFight) && autoEatCooldownTicks <= 0) {
            if (tryAutoEat()) {
                autoEatCooldownTicks = inToughFight ? 30 : 40;
            } else {
                autoEatCooldownTicks = 80;
            }
        }
        if (hazardRescueCooldownTicks > 0) {
            hazardRescueCooldownTicks--;
        }
        boolean inFluid = isInWater() || isUnderWater() || isInLava();
        if (!inFluid) {
            BlockPos bp = blockPosition();
            if (level.isLoaded(bp)) {
                inFluid = !level.getFluidState(bp).isEmpty();
                if (!inFluid) {
                    reusableFluidPos.set(bp.getX(), bp.getY() + 1, bp.getZ());
                    inFluid = !level.getFluidState(reusableFluidPos).isEmpty();
                }
            }
        }
        if (inFluid) {
            // Active upward swim assist even in modded fluids (e.g. liquid latex) that vanilla FloatGoal ignores.
            getJumpControl().jump();
            Vec3 v = getDeltaMovement();
            double minUp = (isUnderWater() || isInLava() || getAirSupply() < LOW_AIR_SWIM_THRESHOLD) ? 0.16 : 0.09;
            if (v.y < minUp) {
                setDeltaMovement(v.x, minUp, v.z);
            }
        }
        if (shouldTriggerHazardRescue(isInLava(), inFluid && (isUnderWater() || getAirSupply() < getMaxAirSupply()),
                getAirSupply(), getY(), level.getMinY()) && hazardRescueCooldownTicks <= 0) {
            hazardRescueCooldownTicks = 40;
            net.minecraft.core.BlockPos safeSpot =
                    com.oalgocraft.mind.companion.ai.CompanionPathNavigator.findNearestDryBank(level, blockPosition(), 16);
            if (safeSpot != null) {
                teleportTo(safeSpot.getX() + 0.5, safeSpot.getY(), safeSpot.getZ() + 0.5);
                resetFallDistance();
                setDeltaMovement(Vec3.ZERO);
                setAirSupply(Math.max(getAirSupply(), LOW_AIR_SWIM_THRESHOLD));
                setStatusText("Escaped hazard");
            } else {
                ServerPlayer owner = findOnlineOwnerFast(level);
                if (owner != null && owner.level() instanceof ServerLevel ownerLevel) {
                    com.oalgocraft.mind.companion.ai.CompanionPathNavigator.teleportNear(
                            this, ownerLevel, owner.blockPosition());
                    setStatusText("Escaped hazard");
                }
            }
        } else if (inFluid && getAirSupply() < LOW_AIR_SWIM_THRESHOLD && getStatusText().equals("Idle")) {
            setStatusText("Swimming to safety");
        } else if (!inFluid && level.getGameTime() % 40L == 0L) {
            String status = getStatusText();
            if ("Low oxygen".equals(status) || "Swimming to safety".equals(status)
                    || "Escaped hazard".equals(status)) {
                setStatusText("Idle");
            }
        }
    }

    private void pickupNearbyItems(ServerLevel level) {
        AABB box = getBoundingBox().inflate(ITEM_PICKUP_RANGE, 1.0, ITEM_PICKUP_RANGE);
        List<ItemEntity> items = level.getEntitiesOfClass(ItemEntity.class, box, PICKUPABLE_ITEM_PREDICATE);
        if (items.isEmpty()) {
            return;
        }
        boolean changed = false;
        for (int i = 0; i < items.size(); i++) {
            ItemEntity itemEntity = items.get(i);
            ItemStack before = itemEntity.getItem();
            int prevCount = before.getCount();
            ItemStack leftover = inventory.addItem(before);
            if (leftover.getCount() < prevCount) {
                changed = true;
                if (leftover.isEmpty()) {
                    itemEntity.discard();
                } else {
                    itemEntity.setItem(leftover);
                }
                level.playSound(null, getX(), getY(), getZ(),
                        SoundEvents.ITEM_PICKUP, SoundSource.NEUTRAL, 0.25F,
                        ((getRandom().nextFloat() - getRandom().nextFloat()) * 0.7F + 1.0F) * 2.0F);
            }
        }
        if (changed) {
            this.savedDataDirty = true;
            inventory.autoEquipBestArmor();
            syncEquipmentFromInventory();
        }
    }

    @Override
    protected InteractionResult mobInteract(Player player, InteractionHand hand) {
        if (hand != InteractionHand.MAIN_HAND) {
            return super.mobInteract(player, hand);
        }
        if (level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(player instanceof ServerPlayer serverPlayer)) {
            return InteractionResult.PASS;
        }
        if (!CompanionManager.isAuthorizedForAi(serverPlayer)) {
            return InteractionResult.PASS;
        }

        getLookControl().setLookAt(serverPlayer, 30.0F, 30.0F);

        // Sneak + right-click: report status and action hint.
        if (serverPlayer.isShiftKeyDown()) {
            String task = getActiveTask().isEmpty() ? getStatusText() : getActiveTask();
            String msg = String.format(
                    "[AI %s] %s | HP %.1f/%.1f | Armor %.0f | Food %d/%d | Inv %d/%d | Mode %s | Combat %s | Voice %s",
                    getCompanionName(),
                    task,
                    getHealth(),
                    getMaxHealth(),
                    safeAttributeValue(Attributes.ARMOR, BASE_ARMOR),
                    getFoodLevel(),
                    MAX_FOOD_LEVEL,
                    inventory.usedSlotCount(),
                    CompanionInventory.MAIN_SIZE,
                    getAiMode(),
                    getCombatStyle(),
                    (profile.voiceEnabled() && !muted) ? "on" : "muted"
            );
            serverPlayer.sendSystemMessage(Component.literal(msg));
            emitInteractEvent(serverPlayer, "status_prompt", "");
            return InteractionResult.SUCCESS_SERVER;
        }

        // Normal right-click with held item (owner or OP): accept gift.
        ItemStack held = serverPlayer.getItemInHand(hand);
        if (!held.isEmpty() && CompanionManager.canControl(serverPlayer, this)) {
            String itemId = itemIdOf(held);
            String itemName = held.getHoverName().getString();
            int countBefore = held.getCount();
            ItemStack leftover = inventory.addItem(held);
            int accepted = countBefore - leftover.getCount();
            if (accepted > 0) {
                this.savedDataDirty = true;
                serverPlayer.setItemInHand(hand, leftover);
                inventory.autoEquipBestArmor();
                syncEquipmentFromInventory();
                level().playSound(null, getX(), getY(), getZ(),
                        SoundEvents.ITEM_PICKUP, SoundSource.PLAYERS, 0.35F, 1.3F);
                String thanks = "Grazie per " + accepted + "x " + itemName + "!";
                lastMessage = thanks;
                this.lastGiftTimeMs = System.currentTimeMillis();
                serverPlayer.sendSystemMessage(Component.literal("[" + getCompanionName() + "] " + thanks));
                emitInteractEvent(serverPlayer, "gift", itemId + "x" + accepted);
                return InteractionResult.SUCCESS_SERVER;
            }
            serverPlayer.sendSystemMessage(Component.literal(
                    "[" + getCompanionName() + "] Inventario pieno! (" + CompanionInventory.MAIN_SIZE + "/36)"));
            return InteractionResult.SUCCESS_SERVER;
        }

        // Empty-hand right-click: greet.
        String greeting = "Ciao " + serverPlayer.getName().getString() + "! Dimmi pure cosa serve (@"
                + getCompanionName() + " o /mind).";
        lastMessage = greeting;
        serverPlayer.sendSystemMessage(Component.literal("[" + getCompanionName() + "] " + greeting));
        emitInteractEvent(serverPlayer, "greet", "");
        return InteractionResult.SUCCESS_SERVER;
    }

    private void emitInteractEvent(ServerPlayer player, String action, String detail) {
        JsonObject payload = new JsonObject();
        payload.addProperty("companionUuid", getStringUUID());
        payload.addProperty("companionName", getCompanionName());
        payload.addProperty("playerUuid", player.getStringUUID());
        payload.addProperty("playerName", player.getName().getString());
        payload.addProperty("action", action);
        if (detail != null && !detail.isEmpty()) {
            payload.addProperty("detail", detail);
        }
        CompanionManager.publishEvent("companion.interact", payload);
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput out) {
        super.addAdditionalSaveData(out);
        CompanionProfile p = this.profile;
        out.putString(KEY_PROFILE_ID, p.id());
        out.putString(KEY_NAME, getCompanionName());
        out.putString(KEY_ROLE, getRole());
        out.putString(KEY_SKIN_ID, getSkinId());
        out.putBoolean(KEY_SLIM, isSlim());
        out.putString(KEY_PERSONALITY, p.personality());
        out.putString(KEY_AI_MODE, getAiMode());
        out.putBoolean(KEY_AUTO_CHAT, p.autoChat());
        out.putBoolean(KEY_VOICE_ENABLED, p.voiceEnabled());
        out.putString(KEY_OWNER_UUID, getOwnerUuidStr());
        out.putString(KEY_OWNER_NAME, p.ownerName());
        out.putString(KEY_STATUS_TEXT, getStatusText());
        out.putString(KEY_ACTIVE_TASK, getActiveTask());
        out.putString(KEY_LAST_MESSAGE, lastMessage);
        out.putInt(KEY_FOOD_LEVEL, getFoodLevel());
        out.putFloat(KEY_SATURATION, saturation);
        out.putFloat(KEY_EXHAUSTION, exhaustion);
        out.putBoolean(KEY_CROUCHING, isCrouchingFlag());
        out.putBoolean(KEY_MUTED, muted);
        out.putString(KEY_FBX_MODEL, getFbxModel());
        out.putString(KEY_FBX_POSE, getFbxPose());
        out.putString(KEY_FBX_MENU_JSON, getFbxMenuJson());
        out.putString(KEY_FBX_GOGOLOCO_JSON, getFbxGoGoLocoJson());
        out.putBoolean(KEY_AUTO_EMOTES, isAutoEmotes());
        out.putBoolean(KEY_AUTO_IDLE_POSE, isAutoIdlePose());
        out.putInt(KEY_IDLE_DELAY_SEC, getIdleDelaySec());
        out.putString(KEY_FAVORITE_OUTFITS_JSON, getFavoriteOutfitsJson());
        out.putString(KEY_VOICE_PROFILE_JSON, getVoiceProfileJson());
        out.putString(KEY_FBX_ANIM_JSON, getAnimationJson());
        out.putString(KEY_COMBAT_STYLE, getCombatStyle());
        out.putInt(KEY_TANK_STATS_VERSION, tankStatsVersion);
        inventory.save(out.child(KEY_INVENTORY));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput in) {
        super.readAdditionalSaveData(in);
        this.tankStatsVersion = in.getIntOr(KEY_TANK_STATS_VERSION, 0);
        ensureTankBaseAttributes();
        String profileId = in.getStringOr(KEY_PROFILE_ID, CompanionProfile.defaultPreset().id());
        String name = in.getStringOr(KEY_NAME, "Antigravity");
        String role = in.getStringOr(KEY_ROLE, CompanionProfile.ROLE_ASSISTANT);
        String skinId = in.getStringOr(KEY_SKIN_ID, CompanionProfile.SKIN_ANTIGRAVITY);
        boolean slim = in.getBooleanOr(KEY_SLIM, false);
        String personality = in.getStringOr(KEY_PERSONALITY, CompanionProfile.defaultPreset().personality());
        String aiMode = in.getStringOr(KEY_AI_MODE, CompanionProfile.AI_MODE_HYBRID);
        boolean autoChat = in.getBooleanOr(KEY_AUTO_CHAT, true);
        boolean voiceEnabled = in.getBooleanOr(KEY_VOICE_ENABLED, true);
        String ownerUuid = in.getStringOr(KEY_OWNER_UUID, "");
        String ownerName = in.getStringOr(KEY_OWNER_NAME, "");
        String fbxModel = in.getStringOr(KEY_FBX_MODEL, "");
        String fbxPose = in.getStringOr(KEY_FBX_POSE, "");
        String fbxMenuJson = in.getStringOr(KEY_FBX_MENU_JSON, CompanionProfile.EMPTY_FBX_MENU_JSON);
        String fbxGoGoLocoJson = in.getStringOr(KEY_FBX_GOGOLOCO_JSON, CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON);
        boolean autoEmotes = in.getBooleanOr(KEY_AUTO_EMOTES, CompanionProfile.DEFAULT_AUTO_EMOTES);
        boolean autoIdlePose = in.getBooleanOr(KEY_AUTO_IDLE_POSE, CompanionProfile.DEFAULT_AUTO_IDLE_POSE);
        int idleDelaySec = in.getIntOr(KEY_IDLE_DELAY_SEC, CompanionProfile.DEFAULT_IDLE_DELAY_SEC);
        Map<String, String> favoriteOutfits = CompanionProfile.parseFavoriteOutfitsJson(
                in.getStringOr(KEY_FAVORITE_OUTFITS_JSON, CompanionProfile.EMPTY_FAVORITE_OUTFITS_JSON)
        );
        CompanionProfile.VoiceProfile voiceProfile = CompanionProfile.VoiceProfile.parse(
                in.getStringOr(KEY_VOICE_PROFILE_JSON, CompanionProfile.DEFAULT_VOICE_PROFILE_JSON)
        );

        applyProfile(new CompanionProfile(
                profileId, name, role, skinId, slim, personality, aiMode, autoChat, voiceEnabled,
                ownerUuid, ownerName, fbxModel, fbxPose, fbxMenuJson, fbxGoGoLocoJson,
                autoEmotes, autoIdlePose, idleDelaySec, favoriteOutfits, voiceProfile
        ));

        setStatusText(in.getStringOr(KEY_STATUS_TEXT, "Idle"));
        setActiveTask(in.getStringOr(KEY_ACTIVE_TASK, ""));
        this.lastMessage = in.getStringOr(KEY_LAST_MESSAGE, "");
        setFoodLevel(in.getIntOr(KEY_FOOD_LEVEL, MAX_FOOD_LEVEL));
        this.saturation = Math.max(0.0F, Math.min(20.0F, in.getFloatOr(KEY_SATURATION, 5.0F)));
        this.exhaustion = Math.max(0.0F, in.getFloatOr(KEY_EXHAUSTION, 0.0F));
        setCrouchingFlag(in.getBooleanOr(KEY_CROUCHING, false));
        this.muted = in.getBooleanOr(KEY_MUTED, false);
        setAnimationJson(in.getStringOr(KEY_FBX_ANIM_JSON, EMPTY_ANIMATION_JSON));
        setCombatStyle(in.getStringOr(KEY_COMBAT_STYLE, COMBAT_STYLE_AUTO));

        in.child(KEY_INVENTORY).ifPresent(inventory::load);
        this.cachedInventorySnapshot = null;
        this.savedDataDirty = true;
        syncEquipmentFromInventory();
    }

    /**
     * Applies a {@link CompanionProfile} to this entity and updates all synced metadata fields.
     */
    public void applyProfile(CompanionProfile newProfile) {
        CompanionProfile safe = newProfile != null ? newProfile : CompanionProfile.defaultPreset();
        String prevName = entityData.get(DATA_COMPANION_NAME);
        this.profile = safe;
        setEntityDataIfChanged(DATA_COMPANION_NAME, safe.name());
        setEntityDataIfChanged(DATA_ROLE, safe.role());
        setEntityDataIfChanged(DATA_SKIN_ID, safe.skinId());
        setEntityDataIfChanged(DATA_SLIM, safe.slim());
        setEntityDataIfChanged(DATA_AI_MODE, safe.aiMode());
        setEntityDataIfChanged(DATA_OWNER_UUID, safe.ownerUuid());
        this.cachedOwnerUuidRaw = safe.ownerUuid();
        this.cachedOwnerUuid = CompanionProfile.parseUuidFast(safe.ownerUuid());
        invalidateCachedOwner();

        setEntityDataIfChanged(DATA_FBX_MODEL, safe.fbxModel());
        setEntityDataIfChanged(DATA_FBX_POSE, safe.fbxPose());
        if (!safe.fbxPose().isEmpty()) {
            this.autoStandGraceTicks = AUTO_STAND_GRACE_TICKS;
        }
        setEntityDataIfChanged(DATA_FBX_MENU_JSON, safe.fbxMenuJson());
        Map<String, Float> parsedMenu = safe.fbxMenuOverrides();
        this.cachedFbxMenu = new CachedFbxMenuOverrides(
                safe.fbxMenuJson(), parsedMenu, computeWingsEnabled(parsedMenu));
        setEntityDataIfChanged(DATA_FBX_GOGOLOCO_JSON, safe.fbxGoGoLocoJson());
        this.cachedGoGoLoco = new CachedGoGoLoco(safe.fbxGoGoLocoJson(), safe.goGoLocoState());
        setEntityDataIfChanged(DATA_AUTO_EMOTES, safe.autoEmotes());
        setEntityDataIfChanged(DATA_AUTO_IDLE_POSE, safe.autoIdlePose());
        setEntityDataIfChanged(DATA_IDLE_DELAY_SEC, safe.idleDelaySec());
        String favJson = safe.favoriteOutfitsJson();
        setEntityDataIfChanged(DATA_FAVORITE_OUTFITS_JSON, favJson);
        this.cachedFavoriteOutfits = new CachedFavoriteOutfits(favJson, safe.favoriteOutfits());
        CompanionProfile.VoiceProfile vp = safe.voiceProfile();
        String vpJson = safe.voiceProfileJson();
        setEntityDataIfChanged(DATA_VOICE_PROFILE_JSON, vpJson);
        this.cachedVoiceProfile = new CachedVoiceProfile(vpJson, vp);
        if (!hasCustomName() || !safe.name().equals(prevName)) {
            setCustomName(Component.literal(safe.name()));
        }
        setCustomNameVisible(true);
        this.savedDataDirty = true;
    }

    private <T> void setEntityDataIfChanged(EntityDataAccessor<T> accessor, T value) {
        if (!Objects.equals(entityData.get(accessor), value)) {
            entityData.set(accessor, value);
        }
    }

    public CompanionProfile getProfile() {
        return profile;
    }

    public CompanionInventory getInventory() {
        return inventory;
    }

    public CompanionFakePlayerBridge getFakePlayerBridge() {
        CompanionFakePlayerBridge bridge = this.fakePlayerBridge;
        if (bridge == null) {
            synchronized (this) {
                bridge = this.fakePlayerBridge;
                if (bridge == null) {
                    bridge = new CompanionFakePlayerBridge(getUUID(), getCompanionName());
                    this.fakePlayerBridge = bridge;
                }
            }
        }
        return bridge;
    }

    /**
     * Mirrors mainhand, offhand, and armor from {@link CompanionInventory} onto entity equipment
     * slots so vanilla rendering and protection calculations stay in sync without redundant copies.
     */
    public void syncEquipmentFromInventory() {
        syncSlotIfChanged(EquipmentSlot.MAINHAND, inventory.getMainHand());
        syncSlotIfChanged(EquipmentSlot.OFFHAND, inventory.getOffHand());
        syncSlotIfChanged(EquipmentSlot.HEAD, inventory.getArmor(EquipmentSlot.HEAD));
        syncSlotIfChanged(EquipmentSlot.CHEST, inventory.getArmor(EquipmentSlot.CHEST));
        syncSlotIfChanged(EquipmentSlot.LEGS, inventory.getArmor(EquipmentSlot.LEGS));
        syncSlotIfChanged(EquipmentSlot.FEET, inventory.getArmor(EquipmentSlot.FEET));
    }

    private void syncSlotIfChanged(EquipmentSlot slot, ItemStack desired) {
        ItemStack current = getItemBySlot(slot);
        if (desired == null || desired.isEmpty()) {
            if (!current.isEmpty()) {
                setItemSlot(slot, ItemStack.EMPTY);
            }
            return;
        }
        if (current.getCount() == desired.getCount()
                && ItemStack.isSameItemSameComponents(current, desired)) {
            return;
        }
        setItemSlot(slot, desired.copy());
    }

    public void setTickHook(Consumer<OalgoCompanionEntity> hook) {
        this.tickHook = hook;
    }

    public boolean tryAutoEat() {
        int slot = selectBestAutoEatSlot();
        if (slot < 0) {
            return false;
        }
        ItemStack stack = inventory.getItem(slot);
        FoodProperties food = stack.get(DataComponents.FOOD);
        if (food == null || food.nutrition() <= 0) {
            return false;
        }
        String itemId = itemIdOf(stack);
        int newFood = Math.min(MAX_FOOD_LEVEL, getFoodLevel() + food.nutrition());
        float newSat = Math.min((float) newFood, saturation + food.nutrition() * food.saturation() * 2.0F);
        setFoodLevel(newFood);
        this.saturation = newSat;
        if (getHealth() < getMaxHealth()) {
            float bonusHeal = computeFoodHealAmount(food.nutrition(), itemId);
            if (bonusHeal > 0.0F) {
                heal(bonusHeal);
            }
        }
        inventory.removeItem(slot, 1);
        this.savedDataDirty = true;
        syncEquipmentFromInventory();
        level().playSound(null, getX(), getY(), getZ(),
                SoundEvents.GENERIC_EAT, SoundSource.NEUTRAL, 0.6F, 1.0F);
        return true;
    }

    private int selectBestAutoEatSlot() {
        if (getHealth() < getMaxHealth() * 0.35F) {
            int enchantedAppleSlot = -1;
            int goldenAppleSlot = -1;
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                ItemStack st = inventory.getItem(i);
                if (st.isEmpty() || st.get(DataComponents.FOOD) == null) {
                    continue;
                }
                String id = itemIdOf(st);
                if ("minecraft:enchanted_golden_apple".equals(id)) {
                    enchantedAppleSlot = i;
                    break;
                }
                if ("minecraft:golden_apple".equals(id) && goldenAppleSlot < 0) {
                    goldenAppleSlot = i;
                }
            }
            if (enchantedAppleSlot >= 0) {
                return enchantedAppleSlot;
            }
            if (goldenAppleSlot >= 0) {
                return goldenAppleSlot;
            }
        }
        return inventory.findFoodSlot();
    }

    public void sayToNearby(String message) {
        if (message == null || message.isBlank()) {
            return;
        }
        String trimmed = message.trim();
        this.lastMessage = trimmed.length() > 256 ? trimmed.substring(0, 256) : trimmed;
        if (!(level() instanceof ServerLevel serverLevel)) {
            return;
        }
        Component line = Component.literal("[" + getCompanionName() + "] " + this.lastMessage);
        double maxDistSq = SAY_BROADCAST_RADIUS * SAY_BROADCAST_RADIUS;
        for (ServerPlayer player : serverLevel.getServer().getPlayerList().getPlayers()) {
            boolean sameDim = player.level().dimension().equals(serverLevel.dimension());
            if ((sameDim && player.distanceToSqr(this) <= maxDistSq) || isOwner(player)) {
                player.sendSystemMessage(line);
            }
        }
        JsonObject event = new JsonObject();
        event.addProperty("companionUuid", getStringUUID());
        event.addProperty("companionName", getCompanionName());
        event.addProperty("message", this.lastMessage);
        event.addProperty("ownerUuid", getOwnerUuidStr());
        CompanionManager.publishEvent("companion.say", event);
    }

    // ---- SynchedEntityData getters/setters ----

    public String getCompanionName() {
        return entityData.get(DATA_COMPANION_NAME);
    }

    public long getLastGiftTimeMs() {
        return lastGiftTimeMs;
    }

    public void setCompanionName(String name) {
        String safe = (name == null || name.isBlank()) ? "Companion" : name.trim();
        if (safe.length() > 32) {
            safe = safe.substring(0, 32);
        }
        if (!safe.equals(entityData.get(DATA_COMPANION_NAME))) {
            entityData.set(DATA_COMPANION_NAME, safe);
            this.profile = this.profile.withName(safe);
            setCustomName(Component.literal(safe));
            this.savedDataDirty = true;
        } else if (!safe.equals(this.profile.name())) {
            this.profile = this.profile.withName(safe);
            this.savedDataDirty = true;
        }
    }

    public String getRole() {
        return entityData.get(DATA_ROLE);
    }

    public void setRole(String role) {
        String norm = CompanionProfile.normalizeRole(role);
        if (!norm.equals(entityData.get(DATA_ROLE))) {
            entityData.set(DATA_ROLE, norm);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withRole(norm);
    }

    public String getSkinId() {
        return entityData.get(DATA_SKIN_ID);
    }

    public void setSkinId(String skinId) {
        String norm = CompanionProfile.normalizeSkinId(skinId);
        if (!norm.equals(entityData.get(DATA_SKIN_ID))) {
            entityData.set(DATA_SKIN_ID, norm);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withSkin(norm, isSlim());
    }

    public boolean isSlim() {
        return entityData.get(DATA_SLIM);
    }

    public void setSlim(boolean slim) {
        if (entityData.get(DATA_SLIM) != slim) {
            entityData.set(DATA_SLIM, slim);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withSkin(getSkinId(), slim);
    }

    public String getStatusText() {
        return entityData.get(DATA_STATUS_TEXT);
    }

    public void setStatusText(String status) {
        String safe = status == null ? "" : status.trim();
        if (safe.length() > 80) {
            safe = safe.substring(0, 80);
        }
        if (!safe.equals(entityData.get(DATA_STATUS_TEXT))) {
            entityData.set(DATA_STATUS_TEXT, safe);
        }
    }

    public String getActiveTask() {
        return entityData.get(DATA_ACTIVE_TASK);
    }

    public void setActiveTask(String task) {
        String safe = task == null ? "" : task.trim();
        if (safe.length() > 80) {
            safe = safe.substring(0, 80);
        }
        if (!safe.equals(entityData.get(DATA_ACTIVE_TASK))) {
            entityData.set(DATA_ACTIVE_TASK, safe);
        }
    }

    public String getAiMode() {
        return entityData.get(DATA_AI_MODE);
    }

    public void setAiMode(String aiMode) {
        String norm = CompanionProfile.normalizeAiMode(aiMode);
        if (!norm.equals(entityData.get(DATA_AI_MODE))) {
            entityData.set(DATA_AI_MODE, norm);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withAiMode(norm);
    }

    public String getOwnerUuidStr() {
        return entityData.get(DATA_OWNER_UUID);
    }

    public void setOwnerUuidStr(String ownerUuid) {
        String safe = ownerUuid == null ? "" : ownerUuid.trim();
        if (!safe.equals(entityData.get(DATA_OWNER_UUID))) {
            entityData.set(DATA_OWNER_UUID, safe);
            this.savedDataDirty = true;
            invalidateCachedOwner();
        }
        this.cachedOwnerUuidRaw = safe;
        this.cachedOwnerUuid = CompanionProfile.parseUuidFast(safe);
        this.profile = this.profile.withOwner(safe, this.profile.ownerName());
    }

    public UUID getOwnerUuid() {
        String raw = getOwnerUuidStr();
        if (raw == null || raw.isEmpty()) {
            return null;
        }
        String prevRaw = this.cachedOwnerUuidRaw;
        if (raw == prevRaw || raw.equals(prevRaw)) {
            return this.cachedOwnerUuid;
        }
        UUID parsed = CompanionProfile.parseUuidFast(raw);
        this.cachedOwnerUuid = parsed;
        this.cachedOwnerUuidRaw = raw;
        return parsed;
    }

    void invalidateCachedOwner() {
        this.cachedOnlineOwner = null;
        this.cachedOnlineOwnerOpt = Optional.empty();
        this.cachedOnlineOwnerCheckTick = Long.MIN_VALUE;
    }

    /**
     * Zero-allocation cached lookup of the online owner {@link ServerPlayer}, revalidating
     * against {@code PlayerList} every {@value #OWNER_CACHE_REVALIDATE_TICKS} ticks or immediately
     * on player removal/disconnect/logout.
     */
    public @Nullable ServerPlayer findOnlineOwnerFast(@Nullable ServerLevel sl) {
        UUID owner = getOwnerUuid();
        if (owner == null || sl == null) {
            if (this.cachedOnlineOwner != null) {
                invalidateCachedOwner();
            }
            return null;
        }
        MinecraftServer srv = sl.getServer();
        if (srv == null) {
            return null;
        }
        long nowTick = sl.getGameTime();
        ServerPlayer cached = this.cachedOnlineOwner;
        if (cached != null
                && owner.equals(this.cachedOnlineOwnerUuid)
                && !cached.isRemoved()
                && cached.connection != null
                && cached.level() != null
                && cached.level().getServer() == srv
                && (nowTick - this.cachedOnlineOwnerCheckTick) < OWNER_CACHE_REVALIDATE_TICKS) {
            return cached;
        }
        if (cached == null
                && owner.equals(this.cachedOnlineOwnerUuid)
                && nowTick == this.cachedOnlineOwnerCheckTick) {
            return null;
        }
        ServerPlayer fresh = srv.getPlayerList().getPlayer(owner);
        this.cachedOnlineOwnerUuid = owner;
        this.cachedOnlineOwnerCheckTick = nowTick;
        if (fresh != this.cachedOnlineOwner) {
            this.cachedOnlineOwner = fresh;
            this.cachedOnlineOwnerOpt = fresh != null ? Optional.of(fresh) : Optional.empty();
        }
        return fresh;
    }

    public Optional<ServerPlayer> findOnlineOwner() {
        if (!(level() instanceof ServerLevel sl)) {
            return Optional.empty();
        }
        ServerPlayer owner = findOnlineOwnerFast(sl);
        return owner == null ? Optional.empty() : this.cachedOnlineOwnerOpt;
    }

    public boolean isOwner(Entity entity) {
        return entity != null && isOwner(entity.getUUID());
    }

    public boolean isOwner(UUID uuid) {
        if (uuid == null) {
            return false;
        }
        UUID owner = getOwnerUuid();
        return owner != null && owner.equals(uuid);
    }

    public int getFoodLevel() {
        return entityData.get(DATA_FOOD_LEVEL);
    }

    public void setFoodLevel(int level) {
        int clamped = Math.max(0, Math.min(MAX_FOOD_LEVEL, level));
        if (entityData.get(DATA_FOOD_LEVEL) != clamped) {
            entityData.set(DATA_FOOD_LEVEL, clamped);
        }
    }

    public float getSaturation() {
        return saturation;
    }

    public void setSaturation(float value) {
        this.saturation = Math.max(0.0F, Math.min(20.0F, value));
    }

    public boolean isCrouchingFlag() {
        return entityData.get(DATA_CROUCHING);
    }

    public void setCrouchingFlag(boolean crouching) {
        if (entityData.get(DATA_CROUCHING) != crouching) {
            entityData.set(DATA_CROUCHING, crouching);
        }
        if (isShiftKeyDown() != crouching) {
            setShiftKeyDown(crouching);
            setPose(crouchPose(crouching));
        }
    }

    private static Pose crouchPose(boolean crouching) {
        return crouching ? Pose.CROUCHING : Pose.STANDING;
    }

    public boolean isSpeaking() {
        return entityData.get(DATA_SPEAKING);
    }

    public void setSpeaking(boolean speaking) {
        if (entityData.get(DATA_SPEAKING) != speaking) {
            entityData.set(DATA_SPEAKING, speaking);
        }
        if (!speaking) {
            setVoiceAmplitude(-1.0F);
        }
    }

    public float getVoiceAmplitude() {
        return entityData.get(DATA_VOICE_AMPLITUDE);
    }

    /**
     * Resolves the real-time speaking amplitude for {@code companionId} from
     * {@link CompanionVoiceManager#getSmoothedSpeakingAmplitude(UUID)} when audio playback is
     * active, returning {@code -1.0f} when speaking without a live audio envelope (allowing
     * client-side synthetic lip-sync fallback) or when not speaking.
     */
    public static float resolveLiveSpeakingAmplitude(
            CompanionVoiceManager voiceMgr,
            UUID companionId,
            boolean speaking
    ) {
        if (!speaking || voiceMgr == null || companionId == null) {
            return -1.0F;
        }
        if (!voiceMgr.isSpeaking(companionId)) {
            return -1.0F;
        }
        float smoothed = voiceMgr.getSmoothedSpeakingAmplitude(companionId);
        return Float.isFinite(smoothed) ? Math.max(0.0F, Math.min(1.0F, smoothed)) : 0.0F;
    }

    public void setVoiceAmplitude(float amplitude) {
        float safe = Float.isFinite(amplitude)
                ? (amplitude < 0.0F ? -1.0F : Math.max(0.0F, Math.min(1.0F, amplitude)))
                : -1.0F;
        if (Math.abs(lastSyncedVoiceAmplitude - safe) > 1e-4F) {
            lastSyncedVoiceAmplitude = safe;
            entityData.set(DATA_VOICE_AMPLITUDE, safe);
        }
    }

    /**
     * Returns the transient server-synced smooth expression weight payload JSON for FBXCraft v5
     * ({@code FbxCompanionBridge.setEntityExpressionWeights}), or {@code ""} when inactive/manual.
     */
    public String getFbxExpressionWeightsJson() {
        return entityData.get(DATA_EXPRESSION_WEIGHTS_JSON);
    }

    /**
     * Updates the transient server-synced smooth expression weight payload JSON (deduplicated
     * to avoid unnecessary {@link SynchedEntityData} packets; not persisted to NBT).
     */
    public void setFbxExpressionWeightsJson(String json) {
        String safe = (json == null || json.isBlank()) ? "" : json.trim();
        if (safe.length() > 2048) {
            safe = "";
        }
        if (!safe.equals(entityData.get(DATA_EXPRESSION_WEIGHTS_JSON))) {
            entityData.set(DATA_EXPRESSION_WEIGHTS_JSON, safe);
        }
    }

    public boolean isVoiceHearing() {
        return entityData.get(DATA_VOICE_HEARING);
    }

    public void setVoiceHearing(boolean hearing) {
        entityData.set(DATA_VOICE_HEARING, hearing);
        if (!hearing) {
            voiceHearingTimerTicks = 0;
        }
    }

    /**
     * Marks this companion as actively hearing voice input for {@code durationTicks} ticks.
     */
    public void pulseVoiceHearing(int durationTicks) {
        entityData.set(DATA_VOICE_HEARING, true);
        voiceHearingTimerTicks = Math.max(voiceHearingTimerTicks, Math.max(10, durationTicks));
    }

    public String getLastMessage() {
        return lastMessage;
    }

    public void setLastMessage(String message) {
        String safe = message == null ? "" : message.trim();
        this.lastMessage = safe.length() > 256 ? safe.substring(0, 256) : safe;
    }

    public boolean isMuted() {
        return muted;
    }

    public void setMuted(boolean muted) {
        this.muted = muted;
    }

    public String getFbxModel() {
        return entityData.get(DATA_FBX_MODEL);
    }

    public void setFbxModel(String fbxModel) {
        String norm = CompanionProfile.normalizeFbxModel(fbxModel);
        if (!norm.equals(entityData.get(DATA_FBX_MODEL))) {
            entityData.set(DATA_FBX_MODEL, norm);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withFbxModel(norm);
    }

    public String getFbxPose() {
        return entityData.get(DATA_FBX_POSE);
    }

    public void setFbxPose(String fbxPose) {
        String norm = CompanionProfile.normalizeFbxPose(fbxPose);
        if (!norm.equals(entityData.get(DATA_FBX_POSE))) {
            entityData.set(DATA_FBX_POSE, norm);
            this.profile = this.profile.withFbxPose(norm);
            this.savedDataDirty = true;
        }
        if (!norm.isEmpty()) {
            this.autoStandGraceTicks = AUTO_STAND_GRACE_TICKS;
        }
    }

    public String getFbxMenuJson() {
        return entityData.get(DATA_FBX_MENU_JSON);
    }

    public void setFbxMenuJson(String fbxMenuJson) {
        String norm = CompanionProfile.normalizeFbxMenuJson(fbxMenuJson);
        if (!norm.equals(entityData.get(DATA_FBX_MENU_JSON))) {
            entityData.set(DATA_FBX_MENU_JSON, norm);
            this.profile = this.profile.withFbxMenuJson(norm);
            Map<String, Float> parsed = CompanionProfile.parseFbxMenuOverrides(norm);
            this.cachedFbxMenu = new CachedFbxMenuOverrides(norm, parsed, computeWingsEnabled(parsed));
            this.savedDataDirty = true;
        }
    }

    public void setFbxMenuValue(String togglePath, float value) {
        String updated = CompanionProfile.withFbxMenuOverride(getFbxMenuJson(), togglePath, value);
        setFbxMenuJson(updated);
    }

    public void setFbxMenuOverridesBatch(Map<String, Float> overrides) {
        String updated = CompanionProfile.withFbxMenuOverridesBatch(getFbxMenuJson(), overrides);
        setFbxMenuJson(updated);
    }

    public void replaceFbxMenuOverrides(Map<String, Float> overrides) {
        setFbxMenuJson(CompanionProfile.serializeFbxMenuOverrides(overrides));
    }

    public void clearFbxMenuOverrides() {
        setFbxMenuJson(CompanionProfile.EMPTY_FBX_MENU_JSON);
    }

    private CachedFbxMenuOverrides getCachedFbxMenu() {
        String raw = getFbxMenuJson();
        CachedFbxMenuOverrides cached = this.cachedFbxMenu;
        if (cached != null && (raw == cached.raw() || raw.equals(cached.raw()))) {
            return cached;
        }
        Map<String, Float> parsed = CompanionProfile.parseFbxMenuOverrides(raw);
        CachedFbxMenuOverrides fresh = new CachedFbxMenuOverrides(raw, parsed, computeWingsEnabled(parsed));
        this.cachedFbxMenu = fresh;
        return fresh;
    }

    public Map<String, Float> getFbxMenuOverrides() {
        return getCachedFbxMenu().overrides();
    }

    // ---- Synced GoGoLoco state ----

    public String getFbxGoGoLocoJson() {
        return entityData.get(DATA_FBX_GOGOLOCO_JSON);
    }

    public void setFbxGoGoLocoJson(String fbxGoGoLocoJson) {
        String norm = CompanionProfile.normalizeFbxGoGoLocoJson(fbxGoGoLocoJson);
        if (!norm.equals(entityData.get(DATA_FBX_GOGOLOCO_JSON))) {
            entityData.set(DATA_FBX_GOGOLOCO_JSON, norm);
            this.profile = this.profile.withFbxGoGoLocoJson(norm);
            this.cachedGoGoLoco = new CachedGoGoLoco(norm, CompanionProfile.GoGoLocoState.parse(norm));
            this.savedDataDirty = true;
        }
    }

    public CompanionProfile.GoGoLocoState getFbxGoGoLocoState() {
        String raw = getFbxGoGoLocoJson();
        CachedGoGoLoco cached = this.cachedGoGoLoco;
        if (cached != null && (raw == cached.raw() || raw.equals(cached.raw()))) {
            return cached.state();
        }
        CompanionProfile.GoGoLocoState parsed = CompanionProfile.GoGoLocoState.parse(raw);
        this.cachedGoGoLoco = new CachedGoGoLoco(raw, parsed);
        return parsed;
    }

    public void setFbxGoGoLocoState(CompanionProfile.GoGoLocoState state) {
        CompanionProfile.GoGoLocoState safe = state != null ? state : CompanionProfile.GoGoLocoState.DEFAULT;
        String json = safe.toJsonString();
        if (!json.equals(entityData.get(DATA_FBX_GOGOLOCO_JSON))) {
            entityData.set(DATA_FBX_GOGOLOCO_JSON, json);
            this.profile = this.profile.withFbxGoGoLocoJson(json);
            this.cachedGoGoLoco = new CachedGoGoLoco(json, safe);
            this.savedDataDirty = true;
        }
    }

    public void setFbxGoGoLoco(String pose, float heightOffset, boolean poseLock, boolean autoStand) {
        setFbxPose(pose != null ? pose : "");
        setFbxGoGoLocoState(new CompanionProfile.GoGoLocoState(heightOffset, poseLock, autoStand));
    }

    /**
     * Atomically updates GoGoLoco pose and options. Any {@code null} argument preserves the
     * companion's existing value for that field.
     */
    public void setFbxGoGoLoco(String pose, Float heightOffset, Boolean poseLock, Boolean autoStand) {
        if (pose != null) {
            setFbxPose(pose);
        }
        CompanionProfile.GoGoLocoState cur = getFbxGoGoLocoState();
        float nextHeight = heightOffset != null ? heightOffset : cur.heightOffset();
        boolean nextLock = poseLock != null ? poseLock : cur.poseLock();
        boolean nextAutoStand = autoStand != null ? autoStand : cur.autoStand();
        setFbxGoGoLocoState(new CompanionProfile.GoGoLocoState(nextHeight, nextLock, nextAutoStand));
    }

    public float getFbxGoGoLocoHeightOffset() {
        return getFbxGoGoLocoState().heightOffset();
    }

    public float getFbxHeightOffset() {
        return getFbxGoGoLocoHeightOffset();
    }

    public void setFbxGoGoLocoHeightOffset(float heightOffset) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withHeightOffset(heightOffset));
    }

    public void setFbxHeightOffset(float heightOffset) {
        setFbxGoGoLocoHeightOffset(heightOffset);
    }

    public boolean isFbxGoGoLocoPoseLock() {
        return getFbxGoGoLocoState().poseLock();
    }

    public boolean isFbxPoseLock() {
        return isFbxGoGoLocoPoseLock();
    }

    public void setFbxGoGoLocoPoseLock(boolean poseLock) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withPoseLock(poseLock));
    }

    public void setFbxPoseLock(boolean poseLock) {
        setFbxGoGoLocoPoseLock(poseLock);
    }

    public boolean isFbxGoGoLocoAutoStand() {
        return getFbxGoGoLocoState().autoStand();
    }

    public boolean isFbxAutoStand() {
        return isFbxGoGoLocoAutoStand();
    }

    public void setFbxGoGoLocoAutoStand(boolean autoStand) {
        setFbxGoGoLocoState(getFbxGoGoLocoState().withAutoStand(autoStand));
    }

    public void setFbxAutoStand(boolean autoStand) {
        setFbxGoGoLocoAutoStand(autoStand);
    }

    // ---- Synced Auto-Emote, Auto-Idle Pose & Favorite Outfits ----

    public boolean isAutoEmotes() {
        return entityData.get(DATA_AUTO_EMOTES);
    }

    public void setAutoEmotes(boolean enabled) {
        if (entityData.get(DATA_AUTO_EMOTES) != enabled) {
            entityData.set(DATA_AUTO_EMOTES, enabled);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withAutoEmotes(enabled);
    }

    public boolean isAutoIdlePose() {
        return entityData.get(DATA_AUTO_IDLE_POSE);
    }

    public void setAutoIdlePose(boolean enabled) {
        if (entityData.get(DATA_AUTO_IDLE_POSE) != enabled) {
            entityData.set(DATA_AUTO_IDLE_POSE, enabled);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withAutoIdlePose(enabled);
    }

    public int getIdleDelaySec() {
        return entityData.get(DATA_IDLE_DELAY_SEC);
    }

    public void setIdleDelaySec(int delaySec) {
        int clamped = CompanionProfile.clampIdleDelaySec(delaySec);
        if (entityData.get(DATA_IDLE_DELAY_SEC) != clamped) {
            entityData.set(DATA_IDLE_DELAY_SEC, clamped);
            this.savedDataDirty = true;
        }
        this.profile = this.profile.withIdleDelaySec(clamped);
    }

    public String getFavoriteOutfitsJson() {
        return entityData.get(DATA_FAVORITE_OUTFITS_JSON);
    }

    public void setFavoriteOutfitsJson(String json) {
        Map<String, String> parsed = CompanionProfile.parseFavoriteOutfitsJson(json);
        setFavoriteOutfits(parsed);
    }

    public Map<String, String> getFavoriteOutfits() {
        String raw = getFavoriteOutfitsJson();
        CachedFavoriteOutfits cached = this.cachedFavoriteOutfits;
        if (cached != null && (raw == cached.raw() || raw.equals(cached.raw()))) {
            return cached.outfits();
        }
        Map<String, String> parsed = CompanionProfile.parseFavoriteOutfitsJson(raw);
        this.cachedFavoriteOutfits = new CachedFavoriteOutfits(raw, parsed);
        return parsed;
    }

    public void setFavoriteOutfits(Map<String, String> outfits) {
        Map<String, String> norm = CompanionProfile.normalizeFavoriteOutfits(outfits);
        String serialized = CompanionProfile.serializeFavoriteOutfitsJson(norm);
        if (!serialized.equals(entityData.get(DATA_FAVORITE_OUTFITS_JSON))) {
            entityData.set(DATA_FAVORITE_OUTFITS_JSON, serialized);
            this.savedDataDirty = true;
        }
        this.cachedFavoriteOutfits = new CachedFavoriteOutfits(serialized, norm);
        this.profile = this.profile.withFavoriteOutfits(norm);
    }

    public Optional<String> getFavoriteOutfit(String slot) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        if (normSlot.isEmpty()) {
            return Optional.empty();
        }
        return Optional.ofNullable(getFavoriteOutfits().get(normSlot));
    }

    public boolean putFavoriteOutfit(String slot, String snapshotJson) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        String normSnap = CompanionProfile.normalizeFavoriteSnapshotJson(snapshotJson);
        if (normSlot.isEmpty() || normSnap.isEmpty()) {
            return false;
        }
        CompanionProfile updated = this.profile.withFavoriteOutfit(normSlot, normSnap);
        if (!updated.favoriteOutfits().containsKey(normSlot)) {
            return false;
        }
        setFavoriteOutfits(updated.favoriteOutfits());
        return true;
    }

    public boolean removeFavoriteOutfit(String slot) {
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slot);
        if (normSlot.isEmpty() || !getFavoriteOutfits().containsKey(normSlot)) {
            return false;
        }
        CompanionProfile updated = this.profile.withoutFavoriteOutfit(normSlot);
        setFavoriteOutfits(updated.favoriteOutfits());
        return true;
    }

    /**
     * Serializes this companion's current FBX model, Outfit Set, menu overrides, pose, and GoGoLoco
     * state into a canonical favorite outfit snapshot JSON string.
     */
    public String buildCurrentFavoriteOutfitSnapshotJson(String activeOutfitSet) {
        return CompanionProfile.buildFavoriteOutfitSnapshotJson(
                getFbxModel(),
                activeOutfitSet,
                getFbxMenuOverrides(),
                getFbxPose(),
                getFbxGoGoLocoState()
        );
    }

    // ---- Synced Per-Companion VoiceProfile ----

    public String getVoiceProfileJson() {
        return entityData.get(DATA_VOICE_PROFILE_JSON);
    }

    public void setVoiceProfileJson(String json) {
        setVoiceProfile(CompanionProfile.VoiceProfile.parse(json));
    }

    public CompanionProfile.VoiceProfile getVoiceProfile() {
        String raw = getVoiceProfileJson();
        CachedVoiceProfile cached = this.cachedVoiceProfile;
        if (cached != null && (raw == cached.raw() || raw.equals(cached.raw()))) {
            return cached.profile();
        }
        CompanionProfile.VoiceProfile parsed = CompanionProfile.VoiceProfile.parse(raw);
        this.cachedVoiceProfile = new CachedVoiceProfile(raw, parsed);
        return parsed;
    }

    public void setVoiceProfile(CompanionProfile.VoiceProfile nextProfile) {
        CompanionProfile.VoiceProfile safe = nextProfile != null
                ? nextProfile : CompanionProfile.VoiceProfile.DEFAULT;
        String json = safe.toJsonString();
        if (!json.equals(entityData.get(DATA_VOICE_PROFILE_JSON))) {
            entityData.set(DATA_VOICE_PROFILE_JSON, json);
            this.savedDataDirty = true;
        }
        this.cachedVoiceProfile = new CachedVoiceProfile(json, safe);
        this.profile = this.profile.withVoiceProfile(safe);
    }

    public boolean isBargeInEnabled() {
        return getVoiceProfile().bargeInEnabled();
    }

    public void setBargeInEnabled(boolean enabled) {
        setVoiceProfile(getVoiceProfile().withBargeInEnabled(enabled));
    }

    public float getVoiceVolume() {
        return getVoiceProfile().voiceVolume();
    }

    // ---- Synced Wave 2 Animation & Combat Style ----

    /**
     * Returns the currently synced FBX animation payload JSON string, or {@code ""} when idle/auto.
     */
    public String getAnimationJson() {
        return entityData.get(DATA_ANIMATION_JSON);
    }

    /**
     * Updates the synced FBX animation payload JSON string (validated/canonicalized; blank clears).
     */
    public void setAnimationJson(String animationJson) {
        String norm = normalizeAnimationJson(animationJson);
        if (!norm.equals(entityData.get(DATA_ANIMATION_JSON))) {
            entityData.set(DATA_ANIMATION_JSON, norm);
            this.cachedAnimationActive = null;
            this.cachedAnimationMeta = null;
        }
    }

    /**
     * Clears any active synced FBX animation override, returning the avatar to natural locomotion/idle.
     */
    public void clearAnimation() {
        if (!entityData.get(DATA_ANIMATION_JSON).isEmpty()) {
            entityData.set(DATA_ANIMATION_JSON, EMPTY_ANIMATION_JSON);
            this.cachedAnimationActive = null;
            this.cachedAnimationMeta = null;
        }
    }

    /**
     * Returns {@code true} when a synced FBX animation payload is currently active (non-empty and
     * not an {@code "auto"} return-to-idle fade state). Cached per raw JSON string for 0-alloc O(1)/tick checks.
     */
    public boolean hasActiveAnimation() {
        String raw = getAnimationJson();
        if (raw == null || raw.isEmpty()) {
            return false;
        }
        CachedAnimationActive cached = this.cachedAnimationActive;
        if (cached != null && raw.equals(cached.raw())) {
            return cached.active();
        }
        JsonObject obj = parseAnimationJsonObject(raw);
        boolean active;
        if (obj.isEmpty()) {
            active = false;
        } else if (obj.has("animId") && obj.get("animId").isJsonPrimitive()) {
            String animId = obj.get("animId").getAsString().trim();
            active = !animId.isEmpty() && !"auto".equalsIgnoreCase(animId);
        } else {
            active = true;
        }
        this.cachedAnimationActive = new CachedAnimationActive(raw, active);
        return active;
    }

    /**
     * Convenience helper building and syncing a structured animation payload without look-target overrides.
     */
    public void playSyncedAnimation(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer
    ) {
        playSyncedAnimation(animId, speed, blendSec, loop, layer, null, null);
    }

    /**
     * Convenience helper building and syncing a structured animation payload with optional look target.
     */
    public void playSyncedAnimation(
            String animId,
            float speed,
            float blendSec,
            boolean loop,
            String layer,
            Float targetYaw,
            Float targetPitch
    ) {
        long tick = level() != null ? level().getGameTime() : (long) this.tickCount;
        setAnimationJson(buildAnimationJson(animId, speed, blendSec, loop, layer, tick, targetYaw, targetPitch));
    }

    /**
     * Returns the companion's synced combat style ({@code auto}, {@code melee}, {@code ranged},
     * {@code defensive}, or {@code passive}).
     */
    public String getCombatStyle() {
        return entityData.get(DATA_COMBAT_STYLE);
    }

    /**
     * Sets the companion's synced combat style. Switching to {@code "passive"} immediately clears
     * any active attack target.
     */
    public void setCombatStyle(String combatStyle) {
        String norm = normalizeCombatStyle(combatStyle);
        if (!norm.equals(entityData.get(DATA_COMBAT_STYLE))) {
            entityData.set(DATA_COMBAT_STYLE, norm);
            this.savedDataDirty = true;
        }
        if (COMBAT_STYLE_PASSIVE.equals(norm) && getTarget() != null) {
            setTarget(null);
        }
    }

    /**
     * Alias for {@link #toSnapshotJson()} exposing full companion status including tank stats
     * ({@code maxHp}, {@code armor}, {@code armorToughness}), {@code combatStyle}, and {@code animationJson}.
     */
    public JsonObject toStatusJson() {
        return toSnapshotJson();
    }

    /**
     * Serializes full companion vitals, pose, inventory summary, task, voice flags, owner, and
     * dimension into a JSON snapshot for RPC, roster sync, HUD, and Web Console consumers.
     */
    public JsonObject toSnapshotJson() {
        JsonObject o = new JsonObject();
        o.addProperty("uuid", getStringUUID());
        o.addProperty("profileId", profile.id());
        o.addProperty("name", getCompanionName());
        o.addProperty("role", getRole());
        o.addProperty("skinId", getSkinId());
        o.addProperty("slim", isSlim());
        o.addProperty("aiMode", getAiMode());
        o.addProperty("autoChat", profile.autoChat());
        o.addProperty("voiceEnabled", profile.voiceEnabled());
        o.addProperty("muted", muted);
        o.addProperty("personality", profile.personality());

        o.addProperty("ownerUuid", getOwnerUuidStr());
        o.addProperty("ownerName", profile.ownerName());
        o.addProperty("dimension", getCachedDimensionId());

        o.addProperty("x", getX());
        o.addProperty("y", getY());
        o.addProperty("z", getZ());
        o.addProperty("yaw", getYRot());
        o.addProperty("pitch", getXRot());
        o.addProperty("headYaw", getYHeadRot());
        o.addProperty("gazeYaw", getSyncedGazeYawDeg());
        o.addProperty("gazePitch", getSyncedGazePitchDeg());
        o.addProperty("gazePriority", getSyncedGazePriority().name());

        Vec3 vel = getDeltaMovement();
        JsonObject velObj = new JsonObject();
        velObj.addProperty("x", vel.x);
        velObj.addProperty("y", vel.y);
        velObj.addProperty("z", vel.z);
        o.add("velocity", velObj);

        o.addProperty("hp", getHealth());
        o.addProperty("maxHp", getMaxHealth());
        o.addProperty("armor", safeAttributeValue(Attributes.ARMOR, BASE_ARMOR));
        o.addProperty("armorToughness", safeAttributeValue(Attributes.ARMOR_TOUGHNESS, BASE_ARMOR_TOUGHNESS));
        o.addProperty("knockbackResistance", safeAttributeValue(Attributes.KNOCKBACK_RESISTANCE, BASE_KNOCKBACK_RESISTANCE));
        o.addProperty("attackDamage", safeAttributeValue(Attributes.ATTACK_DAMAGE, BASE_ATTACK_DAMAGE));
        o.addProperty("combatStyle", getCombatStyle());
        o.addProperty("food", getFoodLevel());
        o.addProperty("maxFood", MAX_FOOD_LEVEL);
        o.addProperty("saturation", saturation);
        o.addProperty("air", getAirSupply());
        o.addProperty("maxAir", getMaxAirSupply());
        o.addProperty("onGround", onGround());
        o.addProperty("inWater", isInWater());
        o.addProperty("alive", isAlive());

        o.addProperty("pose", getPose().getSerializedName());
        o.addProperty("crouching", isCrouchingFlag());
        o.addProperty("statusText", getStatusText());
        o.addProperty("activeTask", getActiveTask());
        o.addProperty("lastMessage", lastMessage);
        o.addProperty("speaking", isSpeaking());
        o.addProperty("voiceHearing", isVoiceHearing());
        o.addProperty("voiceAmplitude", getVoiceAmplitude());
        o.addProperty("fbxModel", getFbxModel());
        o.addProperty("fbxPose", getFbxPose());
        o.addProperty("fbxMenuJson", getFbxMenuJson());
        JsonObject fbxMenuObj = new JsonObject();
        for (Map.Entry<String, Float> entry : getFbxMenuOverrides().entrySet()) {
            fbxMenuObj.addProperty(entry.getKey(), entry.getValue());
        }
        o.add("fbxMenu", fbxMenuObj);
        o.addProperty("fbxGoGoLocoJson", getFbxGoGoLocoJson());
        o.add("fbxGoGoLoco", getFbxGoGoLocoState().toJson());
        String animJson = getAnimationJson();
        o.addProperty("animationJson", animJson);
        o.add("animation", parseAnimationJsonObject(animJson));

        o.addProperty("autoEmotes", isAutoEmotes());
        o.addProperty("autoIdlePose", isAutoIdlePose());
        o.addProperty("idleDelaySec", getIdleDelaySec());
        o.addProperty("favoriteOutfitsJson", getFavoriteOutfitsJson());
        Map<String, String> favs = getFavoriteOutfits();
        JsonObject favObj = new JsonObject();
        JsonArray favSlots = new JsonArray();
        for (Map.Entry<String, String> entry : favs.entrySet()) {
            favObj.addProperty(entry.getKey(), entry.getValue());
            favSlots.add(entry.getKey());
        }
        o.add("favoriteOutfits", favObj);
        o.add("favoriteOutfitSlots", favSlots);

        CompanionProfile.VoiceProfile vp = getVoiceProfile();
        o.addProperty("voiceProfileJson", vp.toJsonString());
        o.add("voiceProfile", vp.toJson());
        o.addProperty("bargeInEnabled", vp.bargeInEnabled());

        o.add("inventory", inventory.toSummaryJson());
        return o;
    }

    private static JsonObject parseAnimationJsonObject(String raw) {
        if (raw == null || raw.isBlank()) {
            return new JsonObject();
        }
        try {
            JsonElement el = JsonParser.parseString(raw);
            return el != null && el.isJsonObject() ? el.getAsJsonObject() : new JsonObject();
        } catch (Throwable ignored) {
            return new JsonObject();
        }
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key != null ? key.toString() : "";
    }
}
