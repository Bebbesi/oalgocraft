package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindEvent;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.bridge.EventBusStream;
import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Deque;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.ClientInput;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.protocol.game.ServerboundPlayerCommandPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.entity.item.PrimedTnt;
import net.minecraft.world.entity.monster.Creeper;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.monster.skeleton.AbstractSkeleton;
import net.minecraft.world.entity.player.Input;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.alchemy.Potion;
import net.minecraft.world.item.alchemy.PotionContents;
import net.minecraft.world.item.component.Consumable;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec2;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.MovementInputUpdateEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Always-on (toggleable) client-side survival reflex daemon for MC 26.4 / NeoForge 26.4.
 *
 * <p>Ticks on {@link ClientTickEvent.Post} and applies minimal, priority-ordered overrides via
 * {@link MovementInputUpdateEvent} only while an emergency reflex is actively engaged:
 * <ol>
 *   <li><b>Fall Save / MLG / Elytra / Feather Fall:</b> velocity-aware {@code <1 tick} fall save
 *       accounting for Feather Falling &amp; Protection EPF, Slow Falling, landing block mitigation,
 *       Elytra glide deployment, flight rescue, pre-armed MLG water/slime/hay/cobweb/powder snow,
 *       and Slow Falling potions.</li>
 *   <li><b>Suffocation Recovery:</b> instant crouch-escape, adjacent step-out, or fastest-tool
 *       head-block emergency excavation when trapped inside solid/falling blocks.</li>
 *   <li><b>Lava / Fire Emergency:</b> Fire Resistance awareness, water bucket extinguish (outside
 *       the Nether), instant splash/drinkable Fire Resistance potion, and zero-alloc escape
 *       steering toward nearest water or dry solid bank.</li>
 *   <li><b>Drowning Rescue:</b> Water Breathing / Conduit Power awareness, upward surfacing,
 *       open water column / air pocket search, Water Breathing potion fallback, and sealed-ceiling
 *       emergency breakout.</li>
 *   <li><b>Creeper / Hostile / Projectile Reflex:</b> reacts to {@code AudioSenseEngine} DANGER
 *       alerts and world threats with shield blocking and low-HP retreat.</li>
 *   <li><b>Auto-Armor &amp; Clean Shield/Totem Offhand:</b> {@code <1 tick} urgent Totem/Shield
 *       switching without oscillation, conserving Totems on minor scrapes, plus strict-upgrade
 *       auto-armor.</li>
 *   <li><b>Smart Food / Potion / Drink Priority:</b> emergency Healing/Regen/Milk potions,
 *       conservation-aware food scoring (never wasting Golden Apples on minor scrapes), and
 *       soft-reflection Tough As Nails thirst support.</li>
 *   <li><b>Auto-Torch:</b> optional toggle placing torches when {@code blockLight == 0}.</li>
 * </ol>
 *
 * <p>Pure policy helpers and the zero-GC {@link #evaluateReflexes(ReflexInput, ReflexDecision)}
 * kernel have zero Minecraft runtime dependencies and can be tested directly with JUnit 5 without
 * booting Minecraft.
 */
public final class SurvivalReflexEngine {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.survival");

    public static final int DEFAULT_FOOD_THRESHOLD = 14;
    public static final float DEFAULT_HEALTH_EAT_RATIO = 0.7f;
    public static final int DEFAULT_THIRST_THRESHOLD = 12;
    public static final int DEFAULT_EAT_COOLDOWN_TICKS = 20;
    public static final float DEFAULT_TOTEM_HP_THRESHOLD = 10.0f;
    public static final double DEFAULT_MLG_FALL_DISTANCE = 4.0;
    public static final int DEFAULT_AIR_THRESHOLD = 80;
    public static final float DEFAULT_RETREAT_HP_THRESHOLD = 6.0f;
    public static final double DEFAULT_SHIELD_THREAT_DISTANCE = 8.0;
    public static final int DEFAULT_TORCH_COOLDOWN_TICKS = 20;

    public static final int INVENTORY_ARMOR_MENU_SLOT_HEAD = 5;
    public static final int INVENTORY_ARMOR_MENU_SLOT_CHEST = 6;
    public static final int INVENTORY_ARMOR_MENU_SLOT_LEGS = 7;
    public static final int INVENTORY_ARMOR_MENU_SLOT_FEET = 8;
    public static final int INVENTORY_OFFHAND_MENU_SLOT = 45;

    private static final int ARMOR_CHECK_INTERVAL_TICKS = 15;
    private static final int OFFHAND_SWAP_COOLDOWN_TICKS = 6;
    private static final int RECENT_ACTIONS_LIMIT = 40;
    private static final long AUDIO_DANGER_TTL_MS = 2000L;
    private static final double AUDIO_DANGER_MAX_DIST = 12.0;
    private static final long EVENT_THROTTLE_TICKS = 20L;
    private static final int MAX_EAT_DURATION_TICKS = 52;
    private static final int WATER_PICKUP_DELAY_TICKS = 10;
    private static final int WATER_PICKUP_MAX_WAIT_TICKS = 100;
    private static final int MAX_REGISTRY_CACHE_ENTRIES = 16_384;

    // Compact primitive throttle slot IDs (zero-alloc throttle check prior to JSON/string work)
    private static final int THROTTLE_FALL_FLIGHT = 0;
    private static final int THROTTLE_FALL_ELYTRA = 1;
    private static final int THROTTLE_FALL_MLG = 2;
    private static final int THROTTLE_SUFFOCATION = 3;
    private static final int THROTTLE_LAVA_WATER = 4;
    private static final int THROTTLE_LAVA_EVAC = 5;
    private static final int THROTTLE_LAVA_POTION = 6;
    private static final int THROTTLE_DROWNING = 7;
    private static final int THROTTLE_COMBAT_RETREAT = 8;
    private static final int THROTTLE_COMBAT_SHIELD = 9;
    private static final int THROTTLE_STARVING = 10;
    private static final int THROTTLE_POTION_HEAL = 11;
    private static final int THROTTLE_SLOTS = 12;

    // Fixed cardinal offsets for zero-alloc neighbor probing
    private static final int[] CARDINAL_DX = {1, -1, 0, 0};
    private static final int[] CARDINAL_DZ = {0, 0, 1, -1};
    private static final EquipmentSlot[] ARMOR_SLOTS = {
            EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET
    };
    private static final int[] ARMOR_MENU_SLOTS = {
            INVENTORY_ARMOR_MENU_SLOT_HEAD,
            INVENTORY_ARMOR_MENU_SLOT_CHEST,
            INVENTORY_ARMOR_MENU_SLOT_LEGS,
            INVENTORY_ARMOR_MENU_SLOT_FEET
    };

    private static final List<String> MLG_PRIORITY_IDS = List.of(
            "minecraft:water_bucket",
            "minecraft:slime_block",
            "minecraft:hay_block",
            "minecraft:cobweb",
            "minecraft:powder_snow_bucket"
    );

    // Pre-allocated immutable singleton reflex name lists (0 alloc in steady-state active ticks)
    private static final Map<String, List<String>> SINGLETON_REFLEX_LISTS = Map.ofEntries(
            Map.entry("fall_flight_rescue", List.of("fall_flight_rescue")),
            Map.entry("fall_elytra_save", List.of("fall_elytra_save")),
            Map.entry("fall_save_mlg", List.of("fall_save_mlg")),
            Map.entry("fall_pre_arm_mlg", List.of("fall_pre_arm_mlg")),
            Map.entry("suffocation_recovery", List.of("suffocation_recovery")),
            Map.entry("lava_emergency", List.of("lava_emergency")),
            Map.entry("fire_emergency", List.of("fire_emergency")),
            Map.entry("drowning_rescue", List.of("drowning_rescue")),
            Map.entry("creeper_retreat", List.of("creeper_retreat")),
            Map.entry("audio_danger_reflex", List.of("audio_danger_reflex")),
            Map.entry("low_hp_retreat", List.of("low_hp_retreat")),
            Map.entry("projectile_block", List.of("projectile_block")),
            Map.entry("creeper_reflex", List.of("creeper_reflex")),
            Map.entry("shield_block", List.of("shield_block")),
            Map.entry("auto_eat", List.of("auto_eat")),
            Map.entry("auto_drink", List.of("auto_drink")),
            Map.entry("emergency_potion", List.of("emergency_potion")),
            Map.entry("auto_torch", List.of("auto_torch"))
    );

    // Immutable registry metadata caches (bounded, zero per-tick Identifier.toString / lowercase allocs)
    private static final ConcurrentHashMap<Item, ItemMeta> ITEM_META_CACHE = new ConcurrentHashMap<>(256);
    private static final ConcurrentHashMap<EntityType<?>, String> ENTITY_TYPE_ID_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Block, Boolean> BLOCK_FIRE_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Block, Double> LANDING_MITIGATION_CACHE = new ConcurrentHashMap<>(128);
    private static final ConcurrentHashMap<Potion, PotionRole> POTION_ROLE_CACHE = new ConcurrentHashMap<>(64);
    private static final ConcurrentHashMap<Holder<Enchantment>, Integer> ENCHANT_CLASS_CACHE = new ConcurrentHashMap<>(64);

    // Enchantment classification flags packed into a small int
    private static final int ENCH_PROTECTION = 1;
    private static final int ENCH_SPECIAL_PROT = 2;
    private static final int ENCH_FEATHER_FALLING = 4;
    private static final int ENCH_BINDING_CURSE = 8;

    private static final MethodHandle MOVE_VECTOR_SETTER = resolveMoveVectorSetter();

    // Tough As Nails soft-reflection MethodHandles (zero compile-time dependency, zero varargs alloc)
    private static volatile boolean tanProbed = false;
    private static volatile MethodHandle tanGetThirstHandle = null;
    private static volatile MethodHandle tanThirstValueIntHandle = null;
    private static volatile MethodHandle tanThirstValueObjHandle = null;
    private static volatile MethodHandle tanMaxThirstIntHandle = null;
    private static volatile MethodHandle tanMaxThirstObjHandle = null;

    // OalgoCraft AgeLock soft-reflection MethodHandle (zero compile-time dependency, zero varargs alloc)
    private static volatile boolean ageLockProbed = false;
    private static volatile MethodHandle ageLockIsLockedHandle = null;

    // Lifecycle & subscriptions
    private final Object subLock = new Object();
    private final AtomicBoolean busRegistered = new AtomicBoolean(false);
    private volatile boolean stopped = false;
    private final Consumer<ClientTickEvent.Post> tickListener = this::onClientTick;
    private final Consumer<MovementInputUpdateEvent> inputListener = this::onMovementInputUpdate;
    private volatile AutoCloseable eventBusSubscription = null;
    private volatile long lastAudioPollTs = 0L;

    // Mutable configuration (volatile / synchronized via configLock for RPC thread safety)
    private final Object configLock = new Object();
    private volatile boolean enabled = false;
    private volatile boolean autoEat = true;
    private volatile int foodThreshold = DEFAULT_FOOD_THRESHOLD;
    private volatile float healthEatRatio = DEFAULT_HEALTH_EAT_RATIO;
    private volatile int thirstThreshold = DEFAULT_THIRST_THRESHOLD;
    private volatile int eatCooldownTicks = DEFAULT_EAT_COOLDOWN_TICKS;
    private volatile boolean allowHarmfulFood = false;
    private volatile boolean autoArmor = true;
    private volatile boolean autoOffhand = true;
    private volatile boolean preferTotem = true;
    private volatile float totemHpThreshold = DEFAULT_TOTEM_HP_THRESHOLD;
    private volatile boolean lavaFireRescue = true;
    private volatile boolean fallSaveMlg = true;
    private volatile boolean elytraSave = true;
    private volatile double mlgFallDistance = DEFAULT_MLG_FALL_DISTANCE;
    private volatile boolean suffocationRescue = true;
    private volatile boolean drowningRescue = true;
    private volatile int airThreshold = DEFAULT_AIR_THRESHOLD;
    private volatile boolean potionReflex = true;
    private volatile boolean combatReflex = true;
    private volatile float retreatHpThreshold = DEFAULT_RETREAT_HP_THRESHOLD;
    private volatile double shieldThreatDistance = DEFAULT_SHIELD_THREAT_DISTANCE;
    private volatile boolean autoTorch = false;
    private volatile int torchCooldownTicks = DEFAULT_TORCH_COOLDOWN_TICKS;

    // Runtime state (client thread owned except audio danger written from EventBus async thread)
    private volatile long tickCounter = 0L;
    private volatile AudioDangerSignal lastAudioDanger = null;
    private final Map<String, AtomicLong> reflexCounts = new ConcurrentHashMap<>();
    private final Map<String, Long> lastEventTick = new ConcurrentHashMap<>();
    private final long[] fastThrottleTicks = new long[THROTTLE_SLOTS];
    private final Deque<JsonObject> recentActions = new ArrayDeque<>(RECENT_ACTIONS_LIMIT);
    private volatile List<String> activeReflexNames = List.of();
    private volatile ThreatInfo lastThreat = null;

    // Zero-GC client-thread scratch buffers (never allocated per tick)
    private final String[] activeBuf = new String[16];
    private int activeCount = 0;
    private final BlockPos.MutableBlockPos scratchPos1 = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos scratchPos2 = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos scratchPos3 = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos scratchTargetPos = new BlockPos.MutableBlockPos();
    private final BlockPos.MutableBlockPos scratchGroundPos = new BlockPos.MutableBlockPos();
    private double lastProbedGroundDist = -1.0;
    private double lastProbedLandingMitigation = 1.0;
    private boolean lastProbedGroundValid = false;

    // Active reflex control flags
    private boolean movementOverrideActive = false;
    private boolean ovForward = false;
    private boolean ovBackward = false;
    private boolean ovLeft = false;
    private boolean ovRight = false;
    private boolean ovJump = false;
    private boolean ovSneak = false;
    private boolean ovSprint = false;

    // Eating / drinking / potion state
    private boolean isEating = false;
    private boolean eatingDrink = false;
    private boolean weHoldKeyUse = false;
    private int eatTicksElapsed = 0;
    private int eatExpectedTicks = 34;
    private int eatStartFood = -1;
    private int eatStartThirst = -1;
    private int eatRestoreSlot = -1;
    private int eatCooldownRemaining = 0;
    private String eatActiveItemId = "";
    private boolean forceEatRequested = false;
    private boolean forceDrinkRequested = false;

    // Shield & offhand state
    private boolean shieldBlocking = false;
    private int shieldHoldTicks = 0;
    private int offhandSwapCooldown = 0;

    // Armor & torch timers
    private int armorCheckCooldown = 0;
    private int torchCooldownRemaining = 0;

    // Water/powder-snow rescue, MLG, Elytra & suffocation tracking
    private BlockPos placedWaterPos = null;
    private boolean placedRescueIsPowderSnow = false;
    private int placedWaterTicks = 0;
    private int placedWaterRestoreSlot = -1;
    private boolean mlgTriggeredInAir = false;
    private boolean drowningActive = false;
    private boolean flightRescueActive = false;
    private boolean elytraRescueActive = false;
    private BlockPos suffocationDigPos = null;
    private int suffocationRestoreSlot = -1;
    private BlockPos drowningDigPos = null;

    public SurvivalReflexEngine() {
        Arrays.fill(fastThrottleTicks, Long.MIN_VALUE / 4L);
    }

    /**
     * Installs or retrieves the singleton {@link SurvivalReflexEngine} registered in
     * {@link MindContext}, registers its RPCs, and attaches event listeners.
     */
    public static SurvivalReflexEngine install() {
        MindContext ctx = MindContext.get();
        Optional<SurvivalReflexEngine> existing = ctx.findService(SurvivalReflexEngine.class);
        if (existing.isPresent()) {
            SurvivalReflexEngine engine = existing.get();
            engine.start();
            return engine;
        }
        SurvivalReflexEngine engine = new SurvivalReflexEngine();
        ctx.registerService(SurvivalReflexEngine.class, engine);
        engine.registerRpcs(ctx);
        engine.start();
        return engine;
    }

    public static Optional<SurvivalReflexEngine> getInstance() {
        return MindContext.get().findService(SurvivalReflexEngine.class);
    }

    /**
     * Registers {@code survival.status}, {@code survival.configure}, {@code survival.eat_now},
     * and {@code survival.equip_best}.
     */
    public void registerRpcs(MindContext ctx) {
        if (ctx == null) {
            return;
        }
        ctx.registerRpc("survival.status", this::handleStatusRpc);
        ctx.registerRpc("survival.configure", this::handleConfigureRpc);
        ctx.registerRpc("survival.eat_now", this::handleEatNowRpc);
        ctx.registerRpc("survival.equip_best", this::handleEquipBestRpc);
    }

    /**
     * Attaches NeoForge listeners and optional {@link EventBusStream} DANGER audio subscription.
     * Safe to invoke multiple times or outside Minecraft.
     */
    public void start() {
        stopped = false;
        MindContext ctx = MindContext.get();
        ctx.registerService(SurvivalReflexEngine.class, this);
        registerRpcs(ctx);

        if (busRegistered.compareAndSet(false, true)) {
            try {
                NeoForge.EVENT_BUS.addListener(EventPriority.NORMAL, false, ClientTickEvent.Post.class, tickListener);
                NeoForge.EVENT_BUS.addListener(EventPriority.LOW, false, MovementInputUpdateEvent.class, inputListener);
            } catch (Throwable t) {
                busRegistered.set(false);
                LOG.debug("[oalgomind.survival] Failed to register NeoForge listeners: {}", t.toString());
            }
        }
        ensureAudioSubscription();
    }

    /**
     * Releases all active virtual inputs/use holds and detaches listeners cleanly.
     */
    public void shutdown() {
        stopped = true;
        Minecraft mc = getMinecraftSafe();
        if (mc != null && mc.isSameThread()) {
            releaseAllControls(mc);
        } else {
            clearMovementOverride();
            weHoldKeyUse = false;
            isEating = false;
            shieldBlocking = false;
        }

        AutoCloseable sub;
        synchronized (subLock) {
            sub = eventBusSubscription;
            eventBusSubscription = null;
        }
        if (sub != null) {
            try {
                sub.close();
            } catch (Throwable ignored) {
            }
        }
        lastThreat = null;
        lastAudioDanger = null;
        lastProbedGroundValid = false;
        placedWaterPos = null;
        placedRescueIsPowderSnow = false;
        suffocationDigPos = null;
        suffocationRestoreSlot = -1;
        drowningDigPos = null;
        elytraRescueActive = false;
        offhandSwapCooldown = 0;
        activeReflexNames = List.of();

        if (busRegistered.compareAndSet(true, false)) {
            try {
                NeoForge.EVENT_BUS.unregister(tickListener);
            } catch (Throwable ignored) {
            }
            try {
                NeoForge.EVENT_BUS.unregister(inputListener);
            } catch (Throwable ignored) {
            }
        }
    }

    public boolean isEnabled() {
        return enabled;
    }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
        if (!enabled) {
            Minecraft mc = getMinecraftSafe();
            if (mc != null && mc.isSameThread()) {
                releaseAllControls(mc);
            } else {
                clearMovementOverride();
            }
            activeReflexNames = List.of();
        }
    }

    // -------------------------------------------------------------------------
    // Zero-GC Reflex Policy Types (zero Minecraft dependencies — JUnit 5 safe)
    // -------------------------------------------------------------------------

    public enum ReflexKind {
        NONE,
        FALL_FLIGHT_RESCUE,
        FALL_ELYTRA_SAVE,
        FALL_MLG_PLACE,
        FALL_PRE_ARM_MLG,
        FALL_SLOW_FALLING_POTION,
        SUFFOCATION_RECOVERY,
        LAVA_FIRE_ESCAPE,
        LAVA_FIRE_RES_POTION,
        DROWNING_RESCUE,
        COMBAT_RETREAT,
        COMBAT_SHIELD_BLOCK,
        EMERGENCY_POTION,
        AUTO_EAT,
        AUTO_DRINK,
        AUTO_TORCH
    }

    public enum FallSaveAction {
        NONE,
        FLIGHT,
        ELYTRA_DEPLOY,
        ELYTRA_SWAP_AND_DEPLOY,
        WATER_BUCKET,
        SLIME_BLOCK,
        HAY_BALE,
        COBWEB,
        POWDER_SNOW,
        SLOW_FALLING_POTION,
        PRE_ARM_MLG
    }

    public enum SuffocationAction {
        NONE,
        CROUCH_ESCAPE,
        STEP_OUT,
        BREAK_HEAD_BLOCK,
        JUMP_ESCAPE
    }

    public enum LavaFireAction {
        NONE,
        PLACE_WATER,
        USE_FIRE_RES_POTION,
        EVACUATE_TO_WATER,
        EVACUATE_TO_SOLID,
        SWIM_UP_LAVA
    }

    public enum DrowningAction {
        NONE,
        SWIM_UP,
        SEEK_OPEN_COLUMN,
        USE_WATER_BREATHING_POTION,
        BREAK_CEILING
    }

    public enum PotionRole {
        NONE,
        INSTANT_HEALTH,
        REGENERATION,
        FIRE_RESISTANCE,
        WATER_BREATHING,
        SLOW_FALLING,
        MILK_CURE
    }

    public enum OffhandChoice {
        KEEP,
        TOTEM,
        SHIELD
    }

    /**
     * Reusable zero-GC primitive snapshot fed into {@link #evaluateReflexes(ReflexInput, ReflexDecision)}.
     * Call {@link #reset()} between ticks to reuse a single instance with zero heap allocations.
     */
    public static final class ReflexInput {
        public float health = 20.0f;
        public float maxHealth = 20.0f;
        public int foodLevel = 20;
        public float saturation = 5.0f;
        public int airSupply = 300;
        public int maxAirSupply = 300;
        public int thirstLevel = -1;
        public double fallDistance = 0.0;
        public double velocityY = 0.0;
        public double distanceToGround = -1.0;
        public int featherFallingLevel = 0;
        public int generalProtectionLevels = 0;
        public double landingBlockMitigation = 1.0;

        public boolean isSurvival = true;
        public boolean onGround = true;
        public boolean inWater = false;
        public boolean inLava = false;
        public boolean onFire = false;
        public boolean inWall = false;
        public boolean isFallFlying = false;
        public boolean mayFly = false;
        public boolean isNether = false;

        public boolean hasFireResistance = false;
        public boolean hasSlowFalling = false;
        public boolean hasWaterBreathing = false;
        public boolean hasRegeneration = false;
        public boolean hasPoisonOrWither = false;

        public boolean hasEquippedElytra = false;
        public boolean hasInventoryElytra = false;
        public boolean hasWaterBucket = false;
        public boolean hasSlimeBlock = false;
        public boolean hasHayBale = false;
        public boolean hasCobweb = false;
        public boolean hasPowderSnow = false;

        public boolean hasFireResPotion = false;
        public boolean hasFireResSplash = false;
        public boolean hasSlowFallingPotion = false;
        public boolean hasWaterBreathingPotion = false;
        public boolean hasInstantHealthPotion = false;
        public boolean hasInstantHealthSplash = false;
        public boolean hasRegenPotion = false;
        public boolean hasMilkBucket = false;

        public boolean hasTotem = false;
        public boolean hasShield = false;
        public boolean holdingTotemInOffhand = false;
        public boolean holdingShieldInOffhand = false;
        public boolean offhandEmpty = true;

        public boolean crouchClearsSuffocation = false;
        public boolean hasOpenSuffocationExit = false;
        public boolean headBlockBreakable = false;

        public boolean drowningActive = false;
        public boolean drowningCeilingBlocked = false;
        public boolean hasOpenWaterColumn = false;
        public boolean drowningCeilingBreakable = false;

        public boolean hasNearestWaterEscape = false;
        public boolean hasNearestSolidEscape = false;

        public boolean hasActiveThreat = false;
        public double threatDistance = 999.0;
        public boolean threatIsCreeper = false;
        public boolean threatCreeperIgnited = false;
        public boolean threatIsTnt = false;
        public boolean threatIncomingProjectile = false;
        public boolean threatShieldable = false;
        public boolean threatUnshieldableBurst = false;

        public boolean hasNormalFood = false;
        public boolean hasPremiumFood = false;
        public boolean hasDrink = false;
        public boolean inEatCooldown = false;

        public int blockLight = 15;
        public boolean hasTorches = false;
        public boolean onSolidFloor = true;

        // Thresholds (default to engine defaults)
        public double mlgFallThreshold = DEFAULT_MLG_FALL_DISTANCE;
        public int airThreshold = DEFAULT_AIR_THRESHOLD;
        public int foodThreshold = DEFAULT_FOOD_THRESHOLD;
        public float healthEatRatio = DEFAULT_HEALTH_EAT_RATIO;
        public int thirstThreshold = DEFAULT_THIRST_THRESHOLD;
        public float totemHpThreshold = DEFAULT_TOTEM_HP_THRESHOLD;
        public float retreatHpThreshold = DEFAULT_RETREAT_HP_THRESHOLD;
        public double shieldThreatDistance = DEFAULT_SHIELD_THREAT_DISTANCE;
        public boolean preferTotem = true;
        public boolean allowElytraSave = true;
        public boolean allowSuffocationRescue = true;
        public boolean allowPotionReflex = true;
        public boolean allowAutoTorch = false;

        public ReflexInput reset() {
            health = 20.0f;
            maxHealth = 20.0f;
            foodLevel = 20;
            saturation = 5.0f;
            airSupply = 300;
            maxAirSupply = 300;
            thirstLevel = -1;
            fallDistance = 0.0;
            velocityY = 0.0;
            distanceToGround = -1.0;
            featherFallingLevel = 0;
            generalProtectionLevels = 0;
            landingBlockMitigation = 1.0;

            isSurvival = true;
            onGround = true;
            inWater = false;
            inLava = false;
            onFire = false;
            inWall = false;
            isFallFlying = false;
            mayFly = false;
            isNether = false;

            hasFireResistance = false;
            hasSlowFalling = false;
            hasWaterBreathing = false;
            hasRegeneration = false;
            hasPoisonOrWither = false;

            hasEquippedElytra = false;
            hasInventoryElytra = false;
            hasWaterBucket = false;
            hasSlimeBlock = false;
            hasHayBale = false;
            hasCobweb = false;
            hasPowderSnow = false;

            hasFireResPotion = false;
            hasFireResSplash = false;
            hasSlowFallingPotion = false;
            hasWaterBreathingPotion = false;
            hasInstantHealthPotion = false;
            hasInstantHealthSplash = false;
            hasRegenPotion = false;
            hasMilkBucket = false;

            hasTotem = false;
            hasShield = false;
            holdingTotemInOffhand = false;
            holdingShieldInOffhand = false;
            offhandEmpty = true;

            crouchClearsSuffocation = false;
            hasOpenSuffocationExit = false;
            headBlockBreakable = false;

            drowningActive = false;
            drowningCeilingBlocked = false;
            hasOpenWaterColumn = false;
            drowningCeilingBreakable = false;

            hasNearestWaterEscape = false;
            hasNearestSolidEscape = false;

            hasActiveThreat = false;
            threatDistance = 999.0;
            threatIsCreeper = false;
            threatCreeperIgnited = false;
            threatIsTnt = false;
            threatIncomingProjectile = false;
            threatShieldable = false;
            threatUnshieldableBurst = false;

            hasNormalFood = false;
            hasPremiumFood = false;
            hasDrink = false;
            inEatCooldown = false;

            blockLight = 15;
            hasTorches = false;
            onSolidFloor = true;

            mlgFallThreshold = DEFAULT_MLG_FALL_DISTANCE;
            airThreshold = DEFAULT_AIR_THRESHOLD;
            foodThreshold = DEFAULT_FOOD_THRESHOLD;
            healthEatRatio = DEFAULT_HEALTH_EAT_RATIO;
            thirstThreshold = DEFAULT_THIRST_THRESHOLD;
            totemHpThreshold = DEFAULT_TOTEM_HP_THRESHOLD;
            retreatHpThreshold = DEFAULT_RETREAT_HP_THRESHOLD;
            shieldThreatDistance = DEFAULT_SHIELD_THREAT_DISTANCE;
            preferTotem = true;
            allowElytraSave = true;
            allowSuffocationRescue = true;
            allowPotionReflex = true;
            allowAutoTorch = false;
            return this;
        }
    }

    /**
     * Reusable zero-GC evaluation result populated in-place by
     * {@link #evaluateReflexes(ReflexInput, ReflexDecision)}.
     */
    public static final class ReflexDecision {
        public ReflexKind primaryReflex = ReflexKind.NONE;
        public FallSaveAction fallAction = FallSaveAction.NONE;
        public SuffocationAction suffocationAction = SuffocationAction.NONE;
        public LavaFireAction lavaFireAction = LavaFireAction.NONE;
        public DrowningAction drowningAction = DrowningAction.NONE;
        public PotionRole potionAction = PotionRole.NONE;
        public OffhandChoice offhandChoice = OffhandChoice.KEEP;
        public boolean urgentOffhandSwap = false;
        public boolean wantRetreat = false;
        public boolean wantShieldBlock = false;
        public boolean wantEat = false;
        public boolean wantDrink = false;
        public boolean wantTorch = false;
        public float predictedFallDamage = 0.0f;
        public int estimatedTicksToImpact = -1;

        public void reset() {
            primaryReflex = ReflexKind.NONE;
            fallAction = FallSaveAction.NONE;
            suffocationAction = SuffocationAction.NONE;
            lavaFireAction = LavaFireAction.NONE;
            drowningAction = DrowningAction.NONE;
            potionAction = PotionRole.NONE;
            offhandChoice = OffhandChoice.KEEP;
            urgentOffhandSwap = false;
            wantRetreat = false;
            wantShieldBlock = false;
            wantEat = false;
            wantDrink = false;
            wantTorch = false;
            predictedFallDamage = 0.0f;
            estimatedTicksToImpact = -1;
        }
    }

    /**
     * Single-pass, strictly zero-allocation ({@code 0 B/call}), sub-microsecond ({@code << 1 tick})
     * priority-ordered survival reflex evaluator covering Fall/MLG/Elytra/Feather-Fall,
     * Suffocation, Lava/Fire, Drowning, Combat/Shield/Totem offhand, Smart Potions/Food/Drink,
     * and Auto-Torch.
     */
    public static ReflexDecision evaluateReflexes(ReflexInput in, ReflexDecision out) {
        out.reset();
        if (in == null) {
            return out;
        }
        float maxHp = in.maxHealth > 0.0f ? in.maxHealth : 20.0f;
        float hp = Math.max(0.0f, in.health);
        boolean isCreativeOrSpec = !in.isSurvival;

        // 1. Fall Save / MLG / Elytra / Feather Fall
        double predictedTotalFall = in.fallDistance + (in.distanceToGround >= 0.0 ? in.distanceToGround : 12.0);
        float predDmg = estimateFallDamage(
                predictedTotalFall,
                in.featherFallingLevel,
                in.generalProtectionLevels,
                in.hasSlowFalling,
                in.landingBlockMitigation
        );
        out.predictedFallDamage = predDmg;
        out.estimatedTicksToImpact = (!in.onGround && in.velocityY < -0.05 && in.distanceToGround >= 0.0)
                ? estimateTicksToGround(in.distanceToGround, in.velocityY)
                : -1;

        FallSaveAction fallAct = evaluateFallSave(
                in.fallDistance,
                in.distanceToGround,
                in.velocityY,
                hp,
                maxHp,
                in.featherFallingLevel,
                in.generalProtectionLevels,
                in.landingBlockMitigation,
                in.inWater,
                in.onGround,
                in.inLava,
                in.isFallFlying,
                in.isSurvival,
                in.mayFly,
                in.isNether,
                in.hasSlowFalling,
                in.allowElytraSave && in.hasEquippedElytra,
                in.allowElytraSave && in.hasInventoryElytra,
                in.hasWaterBucket,
                in.hasSlimeBlock,
                in.hasHayBale,
                in.hasCobweb,
                in.hasPowderSnow,
                in.allowPotionReflex && in.hasSlowFallingPotion,
                in.mlgFallThreshold
        );
        out.fallAction = fallAct;
        boolean fatalFallImminent = in.isSurvival
                && !in.onGround && !in.inWater && !in.isFallFlying && !in.hasSlowFalling
                && in.velocityY < -0.15
                && predDmg >= hp - 1.5f
                && (fallAct == FallSaveAction.NONE || fallAct == FallSaveAction.PRE_ARM_MLG
                    || (out.estimatedTicksToImpact >= 0 && out.estimatedTicksToImpact <= 3));

        // 2. Suffocation Recovery (zero-latency escape from falling gravel/sand/walls)
        SuffocationAction suffAct = in.allowSuffocationRescue
                ? evaluateSuffocationRecovery(
                        in.inWall, isCreativeOrSpec,
                        in.crouchClearsSuffocation, in.hasOpenSuffocationExit, in.headBlockBreakable)
                : SuffocationAction.NONE;
        out.suffocationAction = suffAct;

        // 3. Lava / Fire Emergency
        LavaFireAction lavaAct = evaluateLavaFireEscape(
                in.inLava,
                in.onFire,
                in.inWater,
                in.isSurvival,
                in.isNether,
                in.hasFireResistance,
                hp,
                maxHp,
                in.hasWaterBucket,
                in.allowPotionReflex && (in.hasFireResPotion || in.hasFireResSplash),
                in.hasNearestWaterEscape,
                in.hasNearestSolidEscape
        );
        out.lavaFireAction = lavaAct;

        // 4. Drowning Recovery
        DrowningAction drownAct = evaluateDrowningRecovery(
                in.airSupply,
                in.maxAirSupply,
                in.airThreshold,
                in.inWater,
                isCreativeOrSpec,
                in.hasWaterBreathing,
                in.drowningActive,
                in.drowningCeilingBlocked,
                in.hasOpenWaterColumn,
                in.allowPotionReflex && in.hasWaterBreathingPotion,
                in.drowningCeilingBreakable
        );
        out.drowningAction = drownAct;

        // 5. Combat Reflex (Retreat vs Shield Block)
        boolean retreat = false;
        boolean wantShield = false;
        if (in.isSurvival && in.hasActiveThreat) {
            retreat = shouldRetreat(hp, in.retreatHpThreshold, true)
                    || (in.threatIsCreeper && in.threatCreeperIgnited && in.threatDistance <= 6.0)
                    || (in.threatIsTnt && in.threatDistance <= 7.0);
            wantShield = !retreat && (in.threatShieldable || in.threatIncomingProjectile
                    || (in.threatIsCreeper && (in.threatCreeperIgnited || in.threatDistance <= 6.5))
                    || (in.threatIsTnt && in.threatDistance <= 8.0));
        }
        out.wantRetreat = retreat;
        out.wantShieldBlock = wantShield;

        // 6. Clean Shield / Totem Offhand Management (ALWAYS evaluated in <1 tick!)
        boolean inLavaNoRes = in.inLava && !in.hasFireResistance;
        boolean lethalBurst = in.threatUnshieldableBurst
                || (in.threatIsCreeper && in.threatCreeperIgnited && in.threatDistance <= 4.5 && !in.hasShield)
                || (in.threatIsTnt && in.threatDistance <= 5.5 && !in.hasShield);
        boolean activeDanger = in.hasActiveThreat || inLavaNoRes || (in.onFire && !in.hasFireResistance)
                || suffAct != SuffocationAction.NONE || fatalFallImminent;

        OffhandChoice offChoice = chooseOffhandItem(
                hp,
                maxHp,
                in.totemHpThreshold,
                in.retreatHpThreshold,
                in.preferTotem,
                activeDanger,
                wantShield,
                lethalBurst,
                inLavaNoRes,
                fatalFallImminent,
                in.hasTotem,
                in.hasShield,
                in.holdingTotemInOffhand,
                in.holdingShieldInOffhand,
                in.offhandEmpty,
                false
        );
        out.offhandChoice = offChoice;
        out.urgentOffhandSwap = (offChoice == OffhandChoice.TOTEM)
                || (offChoice == OffhandChoice.SHIELD && wantShield);

        // 7. Smart Emergency Potion / Food / Drink Priority
        PotionRole bestPotion = PotionRole.NONE;
        double bestPotionScore = 0.0;
        if (in.isSurvival && in.allowPotionReflex) {
            if (in.hasFireResSplash || in.hasFireResPotion) {
                double s = scoreEmergencyPotion(
                        PotionRole.FIRE_RESISTANCE, in.hasFireResSplash, hp, maxHp, activeDanger,
                        in.inLava, in.onFire, in.hasFireResistance, in.hasRegeneration,
                        drownAct != DrowningAction.NONE, in.hasWaterBreathing,
                        fallAct == FallSaveAction.SLOW_FALLING_POTION, in.hasSlowFalling, in.hasPoisonOrWither);
                if (s > bestPotionScore) {
                    bestPotionScore = s;
                    bestPotion = PotionRole.FIRE_RESISTANCE;
                }
            }
            if (in.hasInstantHealthSplash || in.hasInstantHealthPotion) {
                double s = scoreEmergencyPotion(
                        PotionRole.INSTANT_HEALTH, in.hasInstantHealthSplash, hp, maxHp, activeDanger,
                        in.inLava, in.onFire, in.hasFireResistance, in.hasRegeneration,
                        drownAct != DrowningAction.NONE, in.hasWaterBreathing,
                        false, in.hasSlowFalling, in.hasPoisonOrWither);
                if (s > bestPotionScore) {
                    bestPotionScore = s;
                    bestPotion = PotionRole.INSTANT_HEALTH;
                }
            }
            if (in.hasRegenPotion) {
                double s = scoreEmergencyPotion(
                        PotionRole.REGENERATION, false, hp, maxHp, activeDanger,
                        in.inLava, in.onFire, in.hasFireResistance, in.hasRegeneration,
                        drownAct != DrowningAction.NONE, in.hasWaterBreathing,
                        false, in.hasSlowFalling, in.hasPoisonOrWither);
                if (s > bestPotionScore) {
                    bestPotionScore = s;
                    bestPotion = PotionRole.REGENERATION;
                }
            }
            if (in.hasWaterBreathingPotion && drownAct == DrowningAction.USE_WATER_BREATHING_POTION) {
                double s = scoreEmergencyPotion(
                        PotionRole.WATER_BREATHING, false, hp, maxHp, activeDanger,
                        in.inLava, in.onFire, in.hasFireResistance, in.hasRegeneration,
                        true, in.hasWaterBreathing, false, in.hasSlowFalling, in.hasPoisonOrWither);
                if (s > bestPotionScore) {
                    bestPotionScore = s;
                    bestPotion = PotionRole.WATER_BREATHING;
                }
            }
            if (in.hasMilkBucket && in.hasPoisonOrWither) {
                double s = scoreEmergencyPotion(
                        PotionRole.MILK_CURE, false, hp, maxHp, activeDanger,
                        in.inLava, in.onFire, in.hasFireResistance, in.hasRegeneration,
                        false, in.hasWaterBreathing, false, in.hasSlowFalling, true);
                if (s > bestPotionScore) {
                    bestPotionScore = s;
                    bestPotion = PotionRole.MILK_CURE;
                }
            }
        }
        out.potionAction = bestPotion;

        boolean emergencyBusy = (fallAct != FallSaveAction.NONE && fallAct != FallSaveAction.PRE_ARM_MLG)
                || suffAct != SuffocationAction.NONE
                || lavaAct != LavaFireAction.NONE;

        if (!emergencyBusy && !wantShield) {
            out.wantDrink = shouldDrink(in.thirstLevel, in.thirstThreshold, in.hasDrink, in.inEatCooldown);
            boolean allowPremiumNow = in.hasPremiumFood && !shouldConservePremiumFood(
                    "minecraft:golden_apple", hp, maxHp, in.foodLevel, activeDanger,
                    in.inLava || in.onFire, in.hasFireResistance, in.hasRegeneration);
            boolean hasUsableFood = in.hasNormalFood || allowPremiumNow;
            boolean wantNormalEat = shouldEat(
                    in.foodLevel, hp, maxHp, in.foodThreshold, in.healthEatRatio, hasUsableFood, in.inEatCooldown);
            boolean wantEmergencyGapple = !in.inEatCooldown && allowPremiumNow && in.foodLevel >= 20
                    && hp < maxHp * 0.45f;
            out.wantEat = !out.wantDrink && (wantNormalEat || wantEmergencyGapple);
        }

        // 8. Auto-Torch (lowest priority)
        if (in.allowAutoTorch && in.isSurvival && !emergencyBusy && drownAct == DrowningAction.NONE
                && !retreat && !wantShield && bestPotion == PotionRole.NONE && !out.wantEat && !out.wantDrink) {
            out.wantTorch = shouldPlaceTorch(in.blockLight, in.hasTorches, in.onSolidFloor, in.inWater, in.inLava);
        }

        // Assign highest-priority primaryReflex
        if (fallAct == FallSaveAction.FLIGHT) {
            out.primaryReflex = ReflexKind.FALL_FLIGHT_RESCUE;
        } else if (fallAct == FallSaveAction.ELYTRA_DEPLOY || fallAct == FallSaveAction.ELYTRA_SWAP_AND_DEPLOY) {
            out.primaryReflex = ReflexKind.FALL_ELYTRA_SAVE;
        } else if (fallAct == FallSaveAction.SLOW_FALLING_POTION) {
            out.primaryReflex = ReflexKind.FALL_SLOW_FALLING_POTION;
        } else if (fallAct == FallSaveAction.PRE_ARM_MLG) {
            out.primaryReflex = ReflexKind.FALL_PRE_ARM_MLG;
        } else if (fallAct != FallSaveAction.NONE) {
            out.primaryReflex = ReflexKind.FALL_MLG_PLACE;
        } else if (suffAct != SuffocationAction.NONE) {
            out.primaryReflex = ReflexKind.SUFFOCATION_RECOVERY;
        } else if (lavaAct == LavaFireAction.USE_FIRE_RES_POTION) {
            out.primaryReflex = ReflexKind.LAVA_FIRE_RES_POTION;
        } else if (lavaAct != LavaFireAction.NONE) {
            out.primaryReflex = ReflexKind.LAVA_FIRE_ESCAPE;
        } else if (drownAct != DrowningAction.NONE) {
            out.primaryReflex = ReflexKind.DROWNING_RESCUE;
        } else if (retreat) {
            out.primaryReflex = ReflexKind.COMBAT_RETREAT;
        } else if (wantShield) {
            out.primaryReflex = ReflexKind.COMBAT_SHIELD_BLOCK;
        } else if (bestPotion != PotionRole.NONE) {
            out.primaryReflex = ReflexKind.EMERGENCY_POTION;
        } else if (out.wantDrink) {
            out.primaryReflex = ReflexKind.AUTO_DRINK;
        } else if (out.wantEat) {
            out.primaryReflex = ReflexKind.AUTO_EAT;
        } else if (out.wantTorch) {
            out.primaryReflex = ReflexKind.AUTO_TORCH;
        }
        return out;
    }

    // -------------------------------------------------------------------------
    // Pure static policy helpers (zero Minecraft dependencies — JUnit 5 safe)
    // -------------------------------------------------------------------------

    /**
     * Returns true when the player should eat based on hunger threshold (default 14) or
     * health below 70% of max health.
     */
    public static boolean shouldEat(int foodLevel, float health, float maxHealth, int foodThreshold) {
        return shouldEat(foodLevel, health, maxHealth, foodThreshold, DEFAULT_HEALTH_EAT_RATIO, true, false);
    }

    /**
     * Full eating policy gate including health ratio, food availability, and cooldown.
     */
    public static boolean shouldEat(
            int foodLevel,
            float health,
            float maxHealth,
            int foodThreshold,
            float healthEatRatio,
            boolean hasFood,
            boolean inCooldown
    ) {
        if (!hasFood || inCooldown) {
            return false;
        }
        float effectiveMax = maxHealth > 0f ? maxHealth : 20.0f;
        // Starvation / sprint-loss safety takes top priority
        if (foodLevel <= 6) {
            return true;
        }
        if (foodLevel <= foodThreshold) {
            return true;
        }
        return health < effectiveMax * healthEatRatio && foodLevel < 20;
    }

    /**
     * Returns true when Tough As Nails thirst (or similar drink meter) warrants drinking.
     */
    public static boolean shouldDrink(int thirstLevel, int thirstThreshold, boolean hasDrink, boolean inCooldown) {
        if (!hasDrink || inCooldown || thirstLevel < 0) {
            return false;
        }
        return thirstLevel <= thirstThreshold;
    }

    /**
     * Returns true when the player should trigger a survival MLG rescue (water bucket / slime /
     * hay bale / cobweb / powder snow) before hitting the ground.
     */
    public static boolean shouldWaterMlg(
            double fallDistance,
            double distanceToGround,
            boolean inWater,
            boolean onGround,
            boolean isSurvival,
            boolean hasRescueItem
    ) {
        return shouldWaterMlg(
                fallDistance, distanceToGround, inWater, onGround, isSurvival, hasRescueItem, DEFAULT_MLG_FALL_DISTANCE
        );
    }

    /**
     * Configurable threshold overload of {@link #shouldWaterMlg(double, double, boolean, boolean, boolean, boolean)}.
     */
    public static boolean shouldWaterMlg(
            double fallDistance,
            double distanceToGround,
            boolean inWater,
            boolean onGround,
            boolean isSurvival,
            boolean hasRescueItem,
            double fallThreshold
    ) {
        if (!isSurvival || onGround || inWater || !hasRescueItem) {
            return false;
        }
        if (fallDistance <= fallThreshold) {
            return false;
        }
        return distanceToGround >= 0.0 && distanceToGround <= 5.0;
    }

    /**
     * Computes exact Minecraft mitigated fall damage using Feather Falling (3 EPF/level) +
     * general Protection EPF (capped at 20 EPF = 80% max reduction), Slow Falling immunity,
     * and landing block fall-damage multiplier (water/slime/cobweb/powder snow = 0.0,
     * hay/honey = 0.2, bed = 0.5, solid = 1.0). Zero heap allocations.
     */
    public static float estimateFallDamage(
            double totalFallDistance,
            int featherFallingLevel,
            int generalProtectionLevels,
            boolean hasSlowFalling,
            double landingBlockMitigation
    ) {
        if (hasSlowFalling || totalFallDistance <= 3.0 || landingBlockMitigation <= 0.0) {
            return 0.0f;
        }
        double clampedBlockMult = landingBlockMitigation > 1.0 ? 1.0 : landingBlockMitigation;
        double raw = (totalFallDistance - 3.0) * clampedBlockMult;
        int ff = Math.max(0, featherFallingLevel);
        int prot = Math.max(0, generalProtectionLevels);
        int epf = Math.min(20, ff * 3 + prot);
        double mitigated = raw * (1.0 - epf * 0.04);
        return mitigated <= 0.0 ? 0.0f : (float) mitigated;
    }

    /**
     * Returns the fall damage multiplier for a landing block ID (zero-GC ASCII matching).
     */
    public static double landingBlockMitigationFactor(String blockId) {
        if (blockId == null || blockId.isEmpty()) {
            return 1.0;
        }
        if (containsIgnoreCase(blockId, "water")
                || containsIgnoreCase(blockId, "slime_block")
                || containsIgnoreCase(blockId, "cobweb")
                || containsIgnoreCase(blockId, "powder_snow")
                || containsIgnoreCase(blockId, "sweet_berry_bush")
                || containsIgnoreCase(blockId, "scaffolding")
                || containsIgnoreCase(blockId, "twisting_vines")
                || containsIgnoreCase(blockId, "weeping_vines")) {
            return 0.0;
        }
        if (containsIgnoreCase(blockId, "hay_block") || containsIgnoreCase(blockId, "honey_block")) {
            return 0.2;
        }
        if (endsWithIgnoreCase(blockId, "_bed")) {
            return 0.5;
        }
        return 1.0;
    }

    /**
     * Predicts remaining game ticks until ground impact under Minecraft gravity ({@code -0.08/tick},
     * drag {@code 0.98}). Bounded O(1), zero heap allocations.
     */
    public static int estimateTicksToGround(double distanceToGround, double velocityY) {
        if (distanceToGround <= 0.0) {
            return 0;
        }
        double rem = distanceToGround;
        double vy = velocityY;
        for (int t = 1; t <= 40; t++) {
            vy = (vy - 0.08) * 0.98;
            if (vy < -3.92) {
                vy = -3.92;
            }
            if (vy < 0.0) {
                rem += vy;
                if (rem <= 0.0) {
                    return t;
                }
            }
        }
        return 40;
    }

    /**
     * Velocity-aware, Feather-Falling-aware, Elytra-capable fall save planner.
     * Strictly zero allocations ({@code 0 B/call}).
     */
    public static FallSaveAction evaluateFallSave(
            double fallDistance,
            double distanceToGround,
            double velocityY,
            float health,
            float maxHealth,
            int featherFallingLevel,
            int generalProtectionLevels,
            double landingBlockMitigation,
            boolean inWater,
            boolean onGround,
            boolean inLava,
            boolean isFallFlying,
            boolean isSurvival,
            boolean mayFly,
            boolean isNether,
            boolean hasSlowFalling,
            boolean hasEquippedElytra,
            boolean hasInventoryElytra,
            boolean hasWaterBucket,
            boolean hasSlimeBlock,
            boolean hasHayBale,
            boolean hasCobweb,
            boolean hasPowderSnow,
            boolean hasSlowFallingPotion,
            double mlgFallThreshold
    ) {
        if (onGround || inWater || inLava || isFallFlying || hasSlowFalling) {
            return FallSaveAction.NONE;
        }
        if (velocityY >= -0.15) {
            return FallSaveAction.NONE;
        }
        float effectiveMax = maxHealth > 0.0f ? maxHealth : 20.0f;
        double predictedTotalFall = fallDistance + (distanceToGround >= 0.0 ? distanceToGround : 12.0);
        float predictedDmg = estimateFallDamage(
                predictedTotalFall, featherFallingLevel, generalProtectionLevels, false, landingBlockMitigation);

        // Feather Falling / safe-landing filter: skip wasteful MLG on harmless drops
        if (distanceToGround >= 0.0) {
            if (predictedDmg <= 0.5f) {
                return FallSaveAction.NONE;
            }
            if (predictedDmg < 2.0f && health > effectiveMax * 0.5f && predictedDmg < health * 0.15f) {
                return FallSaveAction.NONE;
            }
        }

        boolean fallExceedsThreshold = fallDistance > mlgFallThreshold
                || (distanceToGround >= 0.0 && predictedTotalFall >= mlgFallThreshold + 2.5 && fallDistance >= 2.0)
                || (distanceToGround < 0.0 && fallDistance >= Math.max(3.0, mlgFallThreshold));
        boolean damageMeaningful = predictedDmg >= 2.0f
                || predictedDmg >= health - 4.0f
                || (health <= effectiveMax * 0.4f && predictedDmg >= 1.0f);
        if (!fallExceedsThreshold || !damageMeaningful) {
            return FallSaveAction.NONE;
        }

        // 1. Flight-enabled rescue (creative / angel ring / jetpack-style mayfly)
        if (mayFly) {
            if (distanceToGround < 0.0 || distanceToGround <= 6.5) {
                return FallSaveAction.FLIGHT;
            }
            return FallSaveAction.NONE;
        }
        if (!isSurvival) {
            return FallSaveAction.NONE;
        }

        // 2. Elytra glide save (handles deep drops / void where no ground is in reach, or mid-air pull-out)
        if (hasEquippedElytra && (distanceToGround < 0.0 || distanceToGround >= 2.0)) {
            return FallSaveAction.ELYTRA_DEPLOY;
        }
        if (!hasEquippedElytra && hasInventoryElytra
                && (distanceToGround < 0.0 || distanceToGround >= 5.0)
                && predictedTotalFall >= 10.0) {
            return FallSaveAction.ELYTRA_SWAP_AND_DEPLOY;
        }

        // 3. Ground-targeted MLG (water outside Nether, or slime/hay/cobweb/powder snow anywhere incl. Nether)
        FallSaveAction bestGroundMlg = FallSaveAction.NONE;
        if (!isNether && hasWaterBucket) {
            bestGroundMlg = FallSaveAction.WATER_BUCKET;
        } else if (hasSlimeBlock) {
            bestGroundMlg = FallSaveAction.SLIME_BLOCK;
        } else if (hasHayBale) {
            bestGroundMlg = FallSaveAction.HAY_BALE;
        } else if (hasCobweb) {
            bestGroundMlg = FallSaveAction.COBWEB;
        } else if (hasPowderSnow) {
            bestGroundMlg = FallSaveAction.POWDER_SNOW;
        }

        int ticksToImpact = distanceToGround >= 0.0 ? estimateTicksToGround(distanceToGround, velocityY) : 40;
        if (bestGroundMlg != FallSaveAction.NONE && distanceToGround >= 0.0) {
            double deployRange = Math.max(4.5, -velocityY * 1.65 + 0.8);
            if (distanceToGround <= deployRange || ticksToImpact <= 2) {
                return bestGroundMlg;
            }
            double preArmRange = Math.max(9.0, -velocityY * 4.0);
            if (distanceToGround <= preArmRange || ticksToImpact <= 6) {
                return FallSaveAction.PRE_ARM_MLG;
            }
            return FallSaveAction.NONE;
        }

        // 4. Slow Falling potion fallback on dangerous high fall
        if (hasSlowFallingPotion && predictedDmg >= 4.0f && (distanceToGround < 0.0 || ticksToImpact >= 3)) {
            return FallSaveAction.SLOW_FALLING_POTION;
        }

        // 5. Last-resort low-altitude Elytra deploy
        if (hasEquippedElytra) {
            return FallSaveAction.ELYTRA_DEPLOY;
        }
        return FallSaveAction.NONE;
    }

    /**
     * Returns true when suffocation recovery should activate immediately.
     */
    public static boolean shouldRescueSuffocation(boolean inWall, boolean isCreativeOrSpectator) {
        return inWall && !isCreativeOrSpectator;
    }

    /**
     * Zero-GC suffocation recovery policy: prioritizes instant 0-tick crouch-clearance, then
     * adjacent open-air step-out, then breaking the suffocating head block, then jump escape.
     */
    public static SuffocationAction evaluateSuffocationRecovery(
            boolean inWall,
            boolean isCreativeOrSpectator,
            boolean crouchClearsHead,
            boolean hasOpenExit,
            boolean headBlockBreakable
    ) {
        if (!shouldRescueSuffocation(inWall, isCreativeOrSpectator)) {
            return SuffocationAction.NONE;
        }
        if (crouchClearsHead) {
            return SuffocationAction.CROUCH_ESCAPE;
        }
        if (hasOpenExit) {
            return SuffocationAction.STEP_OUT;
        }
        if (headBlockBreakable) {
            return SuffocationAction.BREAK_HEAD_BLOCK;
        }
        return SuffocationAction.JUMP_ESCAPE;
    }

    /**
     * Zero-GC lava/fire emergency decision policy respecting active Fire Resistance.
     */
    public static LavaFireAction evaluateLavaFireEscape(
            boolean inLava,
            boolean onFire,
            boolean inWater,
            boolean isSurvival,
            boolean isNether,
            boolean hasFireResistance,
            float health,
            float maxHealth,
            boolean hasWaterBucket,
            boolean hasFireResPotion,
            boolean hasNearestWaterEscape,
            boolean hasNearestSolidEscape
    ) {
        if (!isSurvival || (!inLava && !onFire)) {
            return LavaFireAction.NONE;
        }
        // Cosmetic fire while Fire Resistance is active requires zero emergency override
        if (hasFireResistance && !inLava) {
            return LavaFireAction.NONE;
        }
        float effectiveMax = maxHealth > 0.0f ? maxHealth : 20.0f;
        if (!hasFireResistance) {
            if (!isNether && !inWater && hasWaterBucket) {
                return LavaFireAction.PLACE_WATER;
            }
            if (hasFireResPotion && (inLava || health <= effectiveMax * 0.65f)) {
                return LavaFireAction.USE_FIRE_RES_POTION;
            }
        }
        if (!hasFireResistance && hasNearestWaterEscape) {
            return LavaFireAction.EVACUATE_TO_WATER;
        }
        if (inLava) {
            if (hasNearestSolidEscape) {
                return LavaFireAction.EVACUATE_TO_SOLID;
            }
            return LavaFireAction.SWIM_UP_LAVA;
        }
        return hasNearestWaterEscape ? LavaFireAction.EVACUATE_TO_WATER : LavaFireAction.NONE;
    }

    /**
     * Zero-GC drowning recovery decision policy respecting Water Breathing / Conduit Power.
     */
    public static DrowningAction evaluateDrowningRecovery(
            int airSupply,
            int maxAirSupply,
            int airThreshold,
            boolean inWater,
            boolean isCreativeOrSpectator,
            boolean hasWaterBreathing,
            boolean alreadyRecovering,
            boolean ceilingBlocked,
            boolean hasOpenWaterColumn,
            boolean hasWaterBreathingPotion,
            boolean ceilingBreakable
    ) {
        if (isCreativeOrSpectator || !inWater || hasWaterBreathing) {
            return DrowningAction.NONE;
        }
        int effMax = maxAirSupply > 0 ? maxAirSupply : 300;
        int recoverTarget = Math.min(effMax - 20, airThreshold + 60);
        boolean trigger = alreadyRecovering
                ? (airSupply < recoverTarget)
                : shouldRescueDrowning(airSupply, airThreshold, true, false);
        if (!trigger) {
            return DrowningAction.NONE;
        }
        if (ceilingBlocked) {
            if (airSupply <= 40 && hasWaterBreathingPotion) {
                return DrowningAction.USE_WATER_BREATHING_POTION;
            }
            if (hasOpenWaterColumn) {
                return DrowningAction.SEEK_OPEN_COLUMN;
            }
            if (airSupply <= 40 && ceilingBreakable) {
                return DrowningAction.BREAK_CEILING;
            }
        }
        if (airSupply <= 25 && hasWaterBreathingPotion) {
            return DrowningAction.USE_WATER_BREATHING_POTION;
        }
        return DrowningAction.SWIM_UP;
    }

    /**
     * Returns true when a premium consumable (Golden Apple / Enchanted Golden Apple) should be
     * conserved rather than wasted on routine hunger or minor scrapes. Zero allocations.
     */
    public static boolean shouldConservePremiumFood(
            String itemId,
            float health,
            float maxHealth,
            int foodLevel,
            boolean inDanger,
            boolean inLavaOrFire,
            boolean hasFireResistance,
            boolean hasRegeneration
    ) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        float effMax = maxHealth > 0.0f ? maxHealth : 20.0f;
        float hpRatio = health / effMax;
        if (isEnchantedGoldenAppleId(itemId)) {
            boolean criticalHp = hpRatio <= 0.25f || (health <= 6.0f && inDanger);
            boolean lethalFire = inLavaOrFire && !hasFireResistance && hpRatio <= 0.50f;
            return !criticalHp && !lethalFire;
        }
        if (isGoldenAppleId(itemId)) {
            if (hasRegeneration && hpRatio > 0.25f) {
                return true;
            }
            boolean criticalHp = hpRatio <= 0.35f;
            boolean lowHpDanger = hpRatio <= 0.45f && (inDanger || (inLavaOrFire && !hasFireResistance));
            boolean starvingEmergency = foodLevel <= 4 && hpRatio <= 0.50f;
            return !criticalHp && !lowHpDanger && !starvingEmergency;
        }
        return false;
    }

    /**
     * Scores an edible food item for selection (higher is better). Harmful foods receive a
     * strongly negative score so safe food is always preferred.
     */
    public static double chooseBestFoodScore(String itemId, int nutrition, float saturation, boolean isHarmful) {
        return chooseBestFoodScore(itemId, nutrition, saturation, isHarmful, false);
    }

    /**
     * Scores an edible food item, boosting healing foods such as Golden Apple when HP is low
     * and strongly conserving them below normal safe foods when healthy. Zero allocations.
     */
    public static double chooseBestFoodScore(
            String itemId,
            int nutrition,
            float saturation,
            boolean isHarmful,
            boolean lowHealth
    ) {
        boolean harmful = isHarmful || isHarmfulFoodId(itemId);
        double base = nutrition * 2.0 + saturation * 3.0;
        if (harmful) {
            return base - 100.0;
        }
        if (itemId == null || itemId.isEmpty()) {
            return base;
        }
        if (isEnchantedGoldenAppleId(itemId)) {
            return lowHealth ? base + 80.0 : base - 65.0; // strictly conserve below every normal food unless low HP
        }
        if (isGoldenAppleId(itemId)) {
            return lowHealth ? base + 45.0 : base - 45.0; // strictly conserve below every normal food unless low HP
        }
        if (containsIgnoreCase(itemId, "golden_carrot")) {
            return base + 8.0;
        }
        if (containsIgnoreCase(itemId, "cooked_beef")
                || containsIgnoreCase(itemId, "steak")
                || containsIgnoreCase(itemId, "cooked_porkchop")) {
            return base + 4.0;
        }
        if (containsIgnoreCase(itemId, "suspicious_stew")) {
            return base - 50.0;
        }
        return base;
    }

    /**
     * Context-aware food scorer that strictly conserves Golden Apples and Enchanted Golden Apples
     * during minor scrapes and safe regeneration while boosting them in true life-or-death danger.
     */
    public static double chooseBestFoodScore(
            String itemId,
            int nutrition,
            float saturation,
            boolean isHarmful,
            float health,
            float maxHealth,
            int foodLevel,
            boolean inDanger,
            boolean inLavaOrFire,
            boolean hasFireResistance,
            boolean hasRegeneration
    ) {
        boolean harmful = isHarmful || isHarmfulFoodId(itemId);
        double base = nutrition * 2.0 + saturation * 3.0;
        if (harmful) {
            return base - 100.0;
        }
        if (itemId == null || itemId.isEmpty()) {
            return base;
        }
        if (isEnchantedGoldenAppleId(itemId) || isGoldenAppleId(itemId)) {
            boolean conserve = shouldConservePremiumFood(
                    itemId, health, maxHealth, foodLevel, inDanger, inLavaOrFire, hasFireResistance, hasRegeneration);
            return chooseBestFoodScore(itemId, nutrition, saturation, false, !conserve);
        }
        return chooseBestFoodScore(itemId, nutrition, saturation, false, false);
    }

    /**
     * Classifies a potion or cure item into its survival {@link PotionRole} with zero allocations.
     */
    public static PotionRole classifyPotionRole(String itemId, String potionEffectId) {
        if (itemId != null && (equalsIgnoreCaseAscii(itemId, "minecraft:milk_bucket")
                || endsWithIgnoreCase(itemId, ":milk_bucket"))) {
            return PotionRole.MILK_CURE;
        }
        if (potionEffectId == null || potionEffectId.isEmpty()) {
            return PotionRole.NONE;
        }
        if (containsIgnoreCase(potionEffectId, "fire_resistance")) {
            return PotionRole.FIRE_RESISTANCE;
        }
        if (containsIgnoreCase(potionEffectId, "healing") || containsIgnoreCase(potionEffectId, "instant_health")) {
            return PotionRole.INSTANT_HEALTH;
        }
        if (containsIgnoreCase(potionEffectId, "regeneration")) {
            return PotionRole.REGENERATION;
        }
        if (containsIgnoreCase(potionEffectId, "water_breathing")) {
            return PotionRole.WATER_BREATHING;
        }
        if (containsIgnoreCase(potionEffectId, "slow_falling")) {
            return PotionRole.SLOW_FALLING;
        }
        return PotionRole.NONE;
    }

    /**
     * Scores an emergency potion candidate; returns {@code <= 0.0} when the potion would be wasted
     * (e.g. minor scrapes, already buffed, or milk stripping Fire Resistance in lava). Zero allocs.
     */
    public static double scoreEmergencyPotion(
            PotionRole role,
            boolean isSplash,
            float health,
            float maxHealth,
            boolean inDanger,
            boolean inLava,
            boolean onFire,
            boolean hasFireRes,
            boolean hasRegen,
            boolean isDrowning,
            boolean hasWaterBreathing,
            boolean fallingHigh,
            boolean hasSlowFalling,
            boolean hasPoisonOrWither
    ) {
        if (role == null || role == PotionRole.NONE) {
            return -100.0;
        }
        float effMax = maxHealth > 0.0f ? maxHealth : 20.0f;
        float hpRatio = health / effMax;
        float missingHp = effMax - health;
        return switch (role) {
            case FIRE_RESISTANCE -> {
                if (hasFireRes) yield -100.0;
                if (inLava) yield isSplash ? 120.0 : 100.0;
                if (onFire && hpRatio <= 0.65f) yield isSplash ? 85.0 : 65.0;
                yield -100.0;
            }
            case INSTANT_HEALTH -> {
                // Never waste Instant Health potions on minor scrapes
                if (hpRatio > 0.50f || missingHp < 4.0f) yield -100.0;
                if (hpRatio <= 0.30f || (health <= 6.0f && inDanger)) yield isSplash ? 110.0 : 85.0;
                if (hpRatio <= 0.45f && inDanger) yield isSplash ? 85.0 : 65.0;
                yield -100.0;
            }
            case REGENERATION -> {
                if (hasRegen || hpRatio > 0.55f || missingHp < 4.0f) yield -100.0;
                if (hpRatio <= 0.45f && inDanger) yield isSplash ? 70.0 : 55.0;
                yield -100.0;
            }
            case WATER_BREATHING -> (!hasWaterBreathing && isDrowning) ? (isSplash ? 95.0 : 85.0) : -100.0;
            case SLOW_FALLING -> (!hasSlowFalling && fallingHigh) ? (isSplash ? 90.0 : 75.0) : -100.0;
            case MILK_CURE -> {
                // Never drink milk in lava while protected by Fire Resistance
                if (!hasPoisonOrWither || (inLava && hasFireRes)) yield -100.0;
                yield hpRatio <= 0.60f ? 75.0 : -100.0;
            }
            case NONE -> -100.0;
        };
    }

    /**
     * Clean, oscillation-free Shield / Totem offhand policy:
     * <ul>
     *   <li>Immediately selects {@link OffhandChoice#TOTEM} on true lethal / critical risk
     *       (critical HP, fatal fall, unshieldable burst, lava without Fire Resistance, or low HP
     *       without a shield to block).</li>
     *   <li>Selects {@link OffhandChoice#SHIELD} during shieldable combat at healthy HP so Totems
     *       are never wasted on minor scrapes and Shield&lt;-&gt;Totem thrashing cannot occur.</li>
     *   <li>Preserves player offhand utility items ({@link OffhandChoice#KEEP}) when safe.</li>
     * </ul>
     * Strictly zero allocations ({@code 0 B/call}).
     */
    public static OffhandChoice chooseOffhandItem(
            float health,
            float maxHealth,
            float totemHpThreshold,
            float retreatHpThreshold,
            boolean preferTotem,
            boolean inDanger,
            boolean wantShieldBlock,
            boolean lethalBurstOrUnblockable,
            boolean inLavaWithoutFireRes,
            boolean fatalFallImminent,
            boolean hasTotem,
            boolean hasShield,
            boolean holdingTotem,
            boolean holdingShield,
            boolean offhandEmpty,
            boolean forceEquip
    ) {
        float effMax = maxHealth > 0.0f ? maxHealth : 20.0f;
        boolean criticalHp = health <= retreatHpThreshold;
        boolean lethalLava = inLavaWithoutFireRes && health <= Math.max(totemHpThreshold, effMax * 0.60f);
        boolean lethalDanger = fatalFallImminent || lethalBurstOrUnblockable || lethalLava;
        boolean lowHpNeedsTotem = preferTotem && health <= totemHpThreshold
                && (inDanger || inLavaWithoutFireRes)
                && (!hasShield || !wantShieldBlock);

        // 1. True lethal / critical emergency -> Totem takes immediate priority
        if (hasTotem && (criticalHp || lethalDanger || lowHpNeedsTotem)) {
            return holdingTotem ? OffhandChoice.KEEP : OffhandChoice.TOTEM;
        }

        // 2. Active shield-blockable threat -> Shield (conserves Totem on minor scrapes, zero thrash)
        if (hasShield && wantShieldBlock) {
            if (holdingShield) {
                return OffhandChoice.KEEP;
            }
            // If moderately low HP with preferTotem and ALREADY holding Totem, keep Totem (no thrash)
            if (holdingTotem && preferTotem && health <= totemHpThreshold) {
                return OffhandChoice.KEEP;
            }
            return OffhandChoice.SHIELD;
        }

        // 3. General danger at healthy HP -> equip Shield if offhand lacks protection (never waste Totem)
        if (inDanger && hasShield && !holdingShield && !holdingTotem) {
            return OffhandChoice.SHIELD;
        }

        // 4. Explicit equip_best RPC request
        if (forceEquip) {
            if (preferTotem && hasTotem && health <= totemHpThreshold) {
                return holdingTotem ? OffhandChoice.KEEP : OffhandChoice.TOTEM;
            }
            if (hasShield && !holdingShield && !holdingTotem) {
                return OffhandChoice.SHIELD;
            }
            if (preferTotem && hasTotem && offhandEmpty && !hasShield) {
                return OffhandChoice.TOTEM;
            }
            return OffhandChoice.KEEP;
        }

        // 5. Safe idle state -> place Shield into empty offhand, never waste Totem on minor scrapes
        if (!inDanger && offhandEmpty && hasShield && health > retreatHpThreshold) {
            return OffhandChoice.SHIELD;
        }
        return OffhandChoice.KEEP;
    }

    public static boolean isEnchantedGoldenAppleId(String itemId) {
        return itemId != null && containsIgnoreCase(itemId, "enchanted_golden_apple");
    }

    public static boolean isGoldenAppleId(String itemId) {
        return itemId != null && containsIgnoreCase(itemId, "golden_apple") && !containsIgnoreCase(itemId, "enchanted_golden_apple");
    }

    public static boolean isElytraId(String itemId) {
        return itemId != null && containsIgnoreCase(itemId, "elytra");
    }

    /**
     * Returns true for vanilla foods that inflict Hunger, Poison, Nausea, or unwanted teleports.
     * Zero heap allocations.
     */
    public static boolean isHarmfulFoodId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (equalsIgnoreCaseAscii(itemId, "minecraft:suspicious_stew")) {
            return true;
        }
        return containsIgnoreCase(itemId, "rotten_flesh")
                || containsIgnoreCase(itemId, "poisonous_potato")
                || containsIgnoreCase(itemId, "spider_eye")
                || containsIgnoreCase(itemId, "pufferfish")
                || containsIgnoreCase(itemId, "chorus_fruit");
    }

    /**
     * Returns true for drinkable items compatible with Tough As Nails thirst or water bottles.
     * Zero heap allocations.
     */
    public static boolean isDrinkItemId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (startsWithIgnoreCase(itemId, "toughasnails:")) {
            return containsIgnoreCase(itemId, "water")
                    || containsIgnoreCase(itemId, "juice")
                    || containsIgnoreCase(itemId, "canteen")
                    || containsIgnoreCase(itemId, "drink");
        }
        return equalsIgnoreCaseAscii(itemId, "minecraft:water_bottle")
                || endsWithIgnoreCase(itemId, "_juice")
                || containsIgnoreCase(itemId, "purified_water")
                || containsIgnoreCase(itemId, "canteen");
    }

    /**
     * Returns true for standard placeable light torches (excluding redstone torches).
     * Zero heap allocations.
     */
    public static boolean isTorchItemId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        if (containsIgnoreCase(itemId, "redstone_torch")) {
            return false;
        }
        return equalsIgnoreCaseAscii(itemId, "minecraft:torch")
                || equalsIgnoreCaseAscii(itemId, "minecraft:soul_torch")
                || endsWithIgnoreCase(itemId, ":torch")
                || endsWithIgnoreCase(itemId, "_torch");
    }

    /**
     * Computes comparable protection score for an armor piece. Nearly-broken armor
     * ({@code durabilityRatio <= 0.03}) is penalized so mending gear is not destroyed.
     */
    public static double computeArmorScore(
            double armor,
            double toughness,
            int protectionLevels,
            double durabilityRatio
    ) {
        double score = armor * 4.0 + toughness * 2.5 + protectionLevels * 3.0;
        if (durabilityRatio >= 0.0 && durabilityRatio <= 0.03) {
            score -= 50.0;
        } else if (durabilityRatio > 0.0 && durabilityRatio < 0.15) {
            score -= 1.0;
        }
        return score;
    }

    /**
     * Fallback armor heuristic for modded items lacking client-visible attribute modifiers.
     * Zero heap allocations.
     */
    public static double estimateArmorFromId(String itemId, String slotName) {
        if (itemId == null || itemId.isEmpty()) {
            return 0.0;
        }
        if (containsIgnoreCase(itemId, "elytra")) {
            return 0.0; // never auto-replace elytra with random armor heuristically
        }
        double tier;
        if (containsIgnoreCase(itemId, "mekasuit") || containsIgnoreCase(itemId, "draconic") || containsIgnoreCase(itemId, "infinity")) tier = 30.0;
        else if (containsIgnoreCase(itemId, "netherite")) tier = 12.0;
        else if (containsIgnoreCase(itemId, "diamond") || containsIgnoreCase(itemId, "refined_obsidian")) tier = 10.0;
        else if (containsIgnoreCase(itemId, "iron") || containsIgnoreCase(itemId, "steel") || containsIgnoreCase(itemId, "osmium")) tier = 6.0;
        else if (containsIgnoreCase(itemId, "chainmail") || containsIgnoreCase(itemId, "copper") || containsIgnoreCase(itemId, "bronze")) tier = 5.0;
        else if (containsIgnoreCase(itemId, "gold")) tier = 4.0;
        else if (containsIgnoreCase(itemId, "leather")) tier = 2.0;
        else return 0.0;

        double slotMult = 1.0;
        if (slotName != null) {
            if (equalsIgnoreCaseAscii(slotName, "chest")) slotMult = 1.3;
            else if (equalsIgnoreCaseAscii(slotName, "legs")) slotMult = 1.15;
            else if (equalsIgnoreCaseAscii(slotName, "head") || equalsIgnoreCaseAscii(slotName, "feet")) slotMult = 0.85;
        }
        return tier * slotMult;
    }

    /**
     * Returns true when drowning rescue should activate.
     */
    public static boolean shouldRescueDrowning(
            int airSupply,
            int airThreshold,
            boolean inWater,
            boolean isCreativeOrSpectator
    ) {
        return !isCreativeOrSpectator && inWater && airSupply < airThreshold;
    }

    /**
     * Returns true when low HP warrants retreating/sprinting away from an active threat.
     */
    public static boolean shouldRetreat(float health, float retreatHpThreshold, boolean hasImmediateThreat) {
        return hasImmediateThreat && health <= retreatHpThreshold;
    }

    /**
     * Returns true when the player should raise a shield against a detected threat. Zero allocations.
     */
    public static boolean shouldRaiseShield(
            String threatType,
            double distance,
            double maxDistance,
            boolean creeperIgnited,
            boolean incomingProjectile
    ) {
        if (incomingProjectile && distance <= Math.max(maxDistance, 10.0)) {
            return true;
        }
        if (threatType == null || threatType.isEmpty()) {
            return false;
        }
        if (containsIgnoreCase(threatType, "creeper") && (creeperIgnited || distance <= 6.5)) {
            return true;
        }
        if (containsIgnoreCase(threatType, "tnt") && distance <= 8.0) {
            return true;
        }
        if ((containsIgnoreCase(threatType, "skeleton")
                || containsIgnoreCase(threatType, "stray")
                || containsIgnoreCase(threatType, "bogged")
                || containsIgnoreCase(threatType, "pillager"))
                && distance <= maxDistance) {
            return true;
        }
        return containsIgnoreCase(threatType, "hostile") && distance <= Math.min(maxDistance, 4.5);
    }

    /**
     * Returns true when auto-torch should place a torch at the player's feet.
     */
    public static boolean shouldPlaceTorch(
            int blockLight,
            boolean hasTorches,
            boolean onSolidFloor,
            boolean inWater,
            boolean inLava
    ) {
        return blockLight == 0 && hasTorches && onSolidFloor && !inWater && !inLava;
    }

    /**
     * Evaluates whether a moving projectile is heading toward the player within {@code maxEtaSeconds}.
     */
    public static boolean isIncomingProjectile(
            double px, double py, double pz,
            double ex, double ey, double ez,
            double vx, double vy, double vz,
            double maxEtaSeconds
    ) {
        double speedSq = vx * vx + vy * vy + vz * vz;
        if (speedSq < 0.01) {
            return false;
        }
        double dx = px - ex;
        double dy = py - ey;
        double dz = pz - ez;
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq > 144.0 || distSq < 0.01) {
            return false;
        }
        double dist = Math.sqrt(distSq);
        double speed = Math.sqrt(speedSq);
        double dot = (dx * vx + dy * vy + dz * vz) / (dist * speed);
        if (dot < 0.65) {
            return false;
        }
        double etaSeconds = dist / (speed * 20.0); // velocity is blocks/tick -> *20 = blocks/sec
        return etaSeconds <= maxEtaSeconds;
    }

    /**
     * Returns true for audio alerts that should trigger defensive survival reflexes. Zero allocations.
     */
    public static boolean isDangerAudioSound(String soundId, String category) {
        if (category == null || !equalsIgnoreCaseAscii(category, "DANGER")) {
            return false;
        }
        if (soundId == null || soundId.isEmpty()) {
            return false;
        }
        return containsIgnoreCase(soundId, "creeper")
                || containsIgnoreCase(soundId, "hiss")
                || containsIgnoreCase(soundId, "primed")
                || containsIgnoreCase(soundId, "tnt")
                || containsIgnoreCase(soundId, "explosion")
                || containsIgnoreCase(soundId, "explode")
                || containsIgnoreCase(soundId, "ghast")
                || containsIgnoreCase(soundId, "warden")
                || containsIgnoreCase(soundId, "sonic_boom");
    }

    /**
     * Clears static immutable registry metadata caches (useful in tests or world disconnect).
     */
    public static void clearRegistryCaches() {
        ITEM_META_CACHE.clear();
        ENTITY_TYPE_ID_CACHE.clear();
        BLOCK_FIRE_CACHE.clear();
        LANDING_MITIGATION_CACHE.clear();
        POTION_ROLE_CACHE.clear();
        ENCHANT_CLASS_CACHE.clear();
    }

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
    }

    private static boolean equalsIgnoreCaseAscii(String a, String b) {
        int len = a.length();
        if (len != b.length()) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(a.charAt(i)) != toLowerAscii(b.charAt(i))) {
                return false;
            }
        }
        return true;
    }

    private static boolean startsWithIgnoreCase(String s, String lowerPrefix) {
        int pLen = lowerPrefix.length();
        if (s.length() < pLen) {
            return false;
        }
        for (int i = 0; i < pLen; i++) {
            if (toLowerAscii(s.charAt(i)) != lowerPrefix.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean endsWithIgnoreCase(String s, String lowerSuffix) {
        int sLen = s.length();
        int pLen = lowerSuffix.length();
        if (sLen < pLen) {
            return false;
        }
        int offset = sLen - pLen;
        for (int i = 0; i < pLen; i++) {
            if (toLowerAscii(s.charAt(offset + i)) != lowerSuffix.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean containsIgnoreCase(String haystack, String lowerNeedle) {
        int nLen = lowerNeedle.length();
        if (nLen == 0) {
            return true;
        }
        int max = haystack.length() - nLen;
        if (max < 0) {
            return false;
        }
        char first = lowerNeedle.charAt(0);
        for (int i = 0; i <= max; i++) {
            if (toLowerAscii(haystack.charAt(i)) != first) {
                continue;
            }
            boolean match = true;
            for (int j = 1; j < nLen; j++) {
                if (toLowerAscii(haystack.charAt(i + j)) != lowerNeedle.charAt(j)) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return true;
            }
        }
        return false;
    }

    /**
     * Wraps an angle in degrees to {@code [-180, +180]}.
     */
    public static float wrapAngleDeg(float deg) {
        float r = deg % 360.0f;
        if (r > 180.0f) r -= 360.0f;
        if (r <= -180.0f) r += 360.0f;
        return r;
    }

    /**
     * Converts a horizontal world delta {@code (dx, dz)} into Minecraft player yaw degrees.
     */
    public static float yawToDirectionDeg(double dx, double dz) {
        return (float) (Math.toDegrees(Math.atan2(-dx, dz)));
    }

    // -------------------------------------------------------------------------
    // Client tick & movement input hooks
    // -------------------------------------------------------------------------

    private void onClientTick(ClientTickEvent.Post event) {
        if (stopped || !enabled) {
            return;
        }
        tickCounter++;
        Minecraft mc = getMinecraftSafe();
        if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
            clearMovementOverride();
            weHoldKeyUse = false;
            isEating = false;
            shieldBlocking = false;
            mlgTriggeredInAir = false;
            elytraRescueActive = false;
            placedWaterPos = null;
            placedRescueIsPowderSnow = false;
            suffocationDigPos = null;
            drowningDigPos = null;
            lastThreat = null;
            if (!activeReflexNames.isEmpty()) {
                activeReflexNames = List.of();
            }
            return;
        }
        if (mc.isPaused() || !mc.player.isAlive()) {
            releaseAllControls(mc);
            if (!activeReflexNames.isEmpty()) {
                activeReflexNames = List.of();
            }
            return;
        }

        ensureAudioSubscription();
        pollAudioDangerFallback();

        LocalPlayer player = mc.player;
        ClientLevel level = mc.level;
        MultiPlayerGameMode gm = mc.gameMode;
        GameType mode = gm.getPlayerMode();
        boolean isCreativeOrSpec = mode == GameType.CREATIVE || mode == GameType.SPECTATOR || player.isCreative() || player.isSpectator();
        boolean isSurvival = !isCreativeOrSpec;

        if (eatCooldownRemaining > 0) eatCooldownRemaining--;
        if (armorCheckCooldown > 0) armorCheckCooldown--;
        if (torchCooldownRemaining > 0) torchCooldownRemaining--;
        if (shieldHoldTicks > 0) shieldHoldTicks--;
        if (offhandSwapCooldown > 0) offhandSwapCooldown--;

        // Reset per-tick movement override and zero-alloc active reflex buffer.
        clearMovementOverride();
        activeCount = 0;
        try {
            // Reset fall-save latches once landed / in water
            if (player.onGround() || player.isInWater()) {
                mlgTriggeredInAir = false;
                if (flightRescueActive && player.onGround()) {
                    flightRescueActive = false;
                }
                if (elytraRescueActive) {
                    elytraRescueActive = false;
                }
            }

            // Pick up previously placed rescue water or powder snow once safely grounded and not burning
            if (placedWaterPos != null) {
                tickRescueWaterPickup(mc, player, level, gm);
            }

            // 1. Fall Save / MLG / Elytra / Feather Fall (highest priority, <1 tick)
            boolean mlgBusy = tickFallSaveMlg(mc, player, level, gm, isSurvival);

            // 2. Suffocation Recovery (instant crouch/step-out/head-block excavation)
            boolean suffBusy = !mlgBusy && tickSuffocationRecovery(player, level, gm, isCreativeOrSpec);

            // 3. Lava / Fire Emergency (Fire Resistance aware, water/potion/evac)
            boolean lavaBusy = !mlgBusy && !suffBusy && tickLavaFireEmergency(mc, player, level, gm, isSurvival);

            // 4. Drowning Rescue (Water Breathing aware, surface/open-column/potion/breakout)
            boolean drownBusy = !mlgBusy && !suffBusy && !lavaBusy
                    && tickDrowningRescue(mc, player, level, gm, isCreativeOrSpec);

            // 5. Threat detection + <1 tick Urgent Totem / Shield Offhand Management
            ThreatInfo threat = detectBestThreat(player, level);
            lastThreat = threat;

            boolean hasFireRes = player.hasEffect(MobEffects.FIRE_RESISTANCE);
            boolean inLavaNoRes = player.isInLava() && !hasFireRes;
            boolean fatalFallImminent = mlgBusy && lastProbedGroundValid && !player.isFallFlying()
                    && estimateFallDamage(
                            player.fallDistance + Math.max(0.0, lastProbedGroundDist),
                            computeFeatherFallingLevel(player),
                            computeGeneralProtectionLevels(player),
                            player.hasEffect(MobEffects.SLOW_FALLING),
                            lastProbedLandingMitigation) >= player.getHealth() - 1.5f;
            boolean danger = threat != null || inLavaNoRes || (player.isOnFire() && !hasFireRes) || suffBusy || fatalFallImminent;

            boolean wantShieldForThreat = isSurvival && combatReflex && !mlgBusy && !suffBusy && !lavaBusy && threat != null
                    && !shouldRetreat(player.getHealth(), retreatHpThreshold, true)
                    && !(threat.type.equals("creeper") && threat.creeperIgnited && threat.distance <= 6.0)
                    && !(threat.type.equals("tnt") && threat.distance <= 7.0)
                    && shouldRaiseShield(threat.type, threat.distance, shieldThreatDistance, threat.creeperIgnited, threat.incomingProjectile);

            // <1 tick urgent offhand evaluation (bypasses 15-tick armor timer for lethal Totem/Shield saves!)
            if (autoOffhand && player.containerMenu == player.inventoryMenu) {
                boolean urgentOnly = armorCheckCooldown > 0;
                optimizeOffhandFast(player, gm, danger, wantShieldForThreat, threat, inLavaNoRes, fatalFallImminent, false, urgentOnly, null, null);
            }

            // 6. Creeper / Hostile / Projectile Reflex
            boolean combatBusy = false;
            if (!mlgBusy && !suffBusy && !lavaBusy && combatReflex) {
                combatBusy = tickCombatReflex(mc, player, level, gm, threat, isSurvival);
            } else if (shieldBlocking) {
                stopShieldBlock(mc, player, gm);
            }

            // 7. Periodic Auto-Armor & Non-Urgent Offhand Maintenance
            if (player.containerMenu == player.inventoryMenu && (autoArmor || autoOffhand) && armorCheckCooldown <= 0) {
                armorCheckCooldown = ARMOR_CHECK_INTERVAL_TICKS;
                if (autoArmor) {
                    equipBestArmor(player, gm, false);
                }
                if (autoOffhand) {
                    optimizeOffhandFast(player, gm, danger, wantShieldForThreat, threat, inLavaNoRes, fatalFallImminent, false, false, null, null);
                }
            }

            // 8. Smart Emergency Potion / Auto-Eat / Auto-Drink (deferred during MLG/suffocation/lava/shield)
            boolean canStartConsume = !mlgBusy && !suffBusy && !lavaBusy && !shieldBlocking && mc.gui.screen() == null
                    && player.containerMenu == player.inventoryMenu;
            if (isEating) {
                tickActiveEating(mc, player, level, gm, mlgBusy || suffBusy || lavaBusy || shieldBlocking);
            } else if (canStartConsume) {
                boolean potionHandled = isSurvival && potionReflex
                        && tryUseEmergencyPotion(mc, player, gm, danger, inLavaNoRes, hasFireRes, drownBusy, false);
                if (!potionHandled && (autoEat || forceEatRequested || forceDrinkRequested)) {
                    tryStartEatingOrDrinking(mc, player, gm, danger, hasFireRes);
                }
            }

            // 9. Auto-Torch (optional toggle, lowest priority)
            if (autoTorch && !mlgBusy && !suffBusy && !lavaBusy && !drownBusy && !combatBusy && !isEating
                    && mc.gui.screen() == null && player.containerMenu == player.inventoryMenu
                    && torchCooldownRemaining <= 0 && isSurvival) {
                tickAutoTorch(player, level, gm);
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind.survival] Tick error caught safely: {}", t.toString());
            releaseAllControls(mc);
        }

        publishActiveReflexNames();
    }

    private void addActiveReflex(String name) {
        if (name == null || activeCount >= activeBuf.length) {
            return;
        }
        activeBuf[activeCount++] = name;
    }

    private void publishActiveReflexNames() {
        int n = activeCount;
        List<String> prev = activeReflexNames;
        if (n == 0) {
            if (!prev.isEmpty()) {
                activeReflexNames = List.of();
            }
            return;
        }
        if (n == 1) {
            String only = activeBuf[0];
            if (prev.size() == 1 && only.equals(prev.get(0))) {
                return;
            }
            List<String> cached = SINGLETON_REFLEX_LISTS.get(only);
            activeReflexNames = cached != null ? cached : List.of(only);
            return;
        }
        if (prev.size() == n) {
            boolean same = true;
            for (int i = 0; i < n; i++) {
                if (!activeBuf[i].equals(prev.get(i))) {
                    same = false;
                    break;
                }
            }
            if (same) {
                return;
            }
        }
        String[] copy = Arrays.copyOf(activeBuf, n);
        activeReflexNames = List.of(copy);
    }

    private void onMovementInputUpdate(MovementInputUpdateEvent event) {
        if (!enabled || !movementOverrideActive || event == null) {
            return;
        }
        Minecraft mc = getMinecraftSafe();
        LocalPlayer mcPlayer = mc != null ? mc.player : null;
        if (mcPlayer == null || event.getEntity() != mcPlayer) {
            return;
        }
        ClientInput input = event.getInput();
        if (input == null) {
            return;
        }
        int mask = (ovForward ? 1 : 0)
                | (ovBackward ? 2 : 0)
                | (ovLeft ? 4 : 0)
                | (ovRight ? 8 : 0)
                | (ovJump ? 16 : 0)
                | (ovSneak ? 32 : 0)
                | (ovSprint ? 64 : 0);
        input.keyPresses = InputLutHolder.INPUT_LUT[mask];
        int fwdIdx = (ovForward ? 1 : 0) - (ovBackward ? 1 : 0) + 1;   // 0, 1, 2
        int leftIdx = (ovLeft ? 1 : 0) - (ovRight ? 1 : 0) + 1;        // 0, 1, 2
        // Keep moveVector unscaled: LocalPlayer.modifyInput() applies sneak/use speed scaling in MC 26.4
        setMoveVector(input, InputLutHolder.MOVE_VEC_LUT[leftIdx * 3 + fwdIdx]);
    }

    // -------------------------------------------------------------------------
    // Reflex 1: Fall Save / MLG / Elytra / Feather Fall
    // -------------------------------------------------------------------------

    private boolean tickFallSaveMlg(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean isSurvival
    ) {
        lastProbedGroundValid = false;
        if (!fallSaveMlg || player.onGround() || player.isInWater() || player.isInLava()) {
            return false;
        }
        // If we deployed Elytra to save a fall, gently pull out of steep nose-dives to avoid kinetic slam
        if (player.isFallFlying()) {
            if (elytraRescueActive && player.getXRot() > 25.0f) {
                float nextPitch = moveToward(player.getXRot(), 0.0f, 18.0f);
                player.setXRot(nextPitch);
                player.xRotO = nextPitch;
                addActiveReflex("fall_elytra_save");
            }
            return false;
        }

        double vy = player.getDeltaMovement().y;
        double fallDist = player.fallDistance;
        if (vy >= -0.15 || fallDist <= Math.min(mlgFallDistance, 2.5)) {
            return false;
        }
        if (player.hasEffect(MobEffects.SLOW_FALLING)) {
            return false;
        }

        // Single zero-alloc downward probe capturing ground distance, solid block, and landing mitigation
        double distToGround = probeGroundBelow(player, level, 14);
        int ffLevel = computeFeatherFallingLevel(player);
        int protLevels = computeGeneralProtectionLevels(player);
        boolean nether = isNetherDimension(level);

        ItemStack chest = player.getItemBySlot(EquipmentSlot.CHEST);
        boolean hasEquippedElytra = elytraSave && LivingEntity.canGlideUsing(chest, EquipmentSlot.CHEST);
        boolean chestSwappable = !hasEquippedElytra && elytraSave
                && player.containerMenu == player.inventoryMenu && player.inventoryMenu.getCarried().isEmpty()
                && (chest.isEmpty() || (!hasEnchantmentFlag(chest, ENCH_BINDING_CURSE) && !isAgeLocked(player, chest)));

        // Single-pass 36-slot inventory scan for Elytra, all 5 MLG item tiers, and Slow Falling potion
        boolean allowMainInvMlg = distToGround < 0.0 || distToGround > 2.2;
        int mlgLimit = allowMainInvMlg ? 36 : 9;
        int invElytraSlot = -1;
        int waterSlot = -1;
        int slimeSlot = -1;
        int haySlot = -1;
        int cobwebSlot = -1;
        int powderSnowSlot = -1;
        int slowFallSplashSlot = -1;
        int slowFallDrinkSlot = -1;
        Inventory scanInv = player.getInventory();
        for (int i = 0; i < 36; i++) {
            ItemStack st = scanInv.getItem(i);
            if (st.isEmpty()) continue;
            ItemMeta meta = itemMetaOf(st);
            if (i < mlgLimit && meta.mlgPriority >= 0) {
                int p = meta.mlgPriority;
                if (p == 0 && !nether && waterSlot < 0 && !isAgeLocked(player, st)) waterSlot = i;
                else if (p == 1 && slimeSlot < 0 && !isAgeLocked(player, st)) slimeSlot = i;
                else if (p == 2 && haySlot < 0 && !isAgeLocked(player, st)) haySlot = i;
                else if (p == 3 && cobwebSlot < 0 && !isAgeLocked(player, st)) cobwebSlot = i;
                else if (p == 4 && powderSnowSlot < 0 && !isAgeLocked(player, st)) powderSnowSlot = i;
            }
            if (chestSwappable && invElytraSlot < 0 && LivingEntity.canGlideUsing(st, EquipmentSlot.CHEST)
                    && !isAgeLocked(player, st)) {
                invElytraSlot = i;
            }
            if (potionReflex && (meta.splashPotion || meta.drinkPotion)
                    && resolveStackPotionRole(st, meta) == PotionRole.SLOW_FALLING
                    && !isAgeLocked(player, st)) {
                if (meta.splashPotion) {
                    if (slowFallSplashSlot < 0) slowFallSplashSlot = i;
                } else if (slowFallDrinkSlot < 0) {
                    slowFallDrinkSlot = i;
                }
            }
        }
        int slowFallSlot = slowFallSplashSlot >= 0 ? slowFallSplashSlot : slowFallDrinkSlot;

        FallSaveAction action = evaluateFallSave(
                fallDist,
                distToGround,
                vy,
                player.getHealth(),
                player.getMaxHealth(),
                ffLevel,
                protLevels,
                lastProbedLandingMitigation,
                false,
                false,
                false,
                false,
                isSurvival,
                player.getAbilities().mayfly && !player.getAbilities().flying,
                nether,
                false,
                hasEquippedElytra,
                invElytraSlot >= 0,
                waterSlot >= 0,
                slimeSlot >= 0,
                haySlot >= 0,
                cobwebSlot >= 0,
                powderSnowSlot >= 0,
                slowFallSlot >= 0,
                mlgFallDistance
        );

        if (action == FallSaveAction.NONE) {
            return false;
        }

        if (action == FallSaveAction.FLIGHT) {
            player.getAbilities().flying = true;
            player.onUpdateAbilities();
            flightRescueActive = true;
            addActiveReflex("fall_flight_rescue");
            if (!isFastThrottled(THROTTLE_FALL_FLIGHT)) {
                markFastThrottle(THROTTLE_FALL_FLIGHT);
                recordReflex("fall_save_mlg", "flight_enabled", "Activated flight to cancel fall",
                        buildFallJson(fallDist, distToGround, "flight"), "WARN", false);
            }
            return true;
        }

        if (action == FallSaveAction.ELYTRA_SWAP_AND_DEPLOY && invElytraSlot >= 0) {
            int menuId = player.inventoryMenu.containerId;
            int srcMenuSlot = toInventoryMenuSlot(invElytraSlot);
            boolean hadChest = !chest.isEmpty();
            gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
            gm.handleContainerInput(menuId, INVENTORY_ARMOR_MENU_SLOT_CHEST, 0, ContainerInput.PICKUP, player);
            if (hadChest || !player.inventoryMenu.getCarried().isEmpty()) {
                gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
            }
            if (!player.inventoryMenu.getCarried().isEmpty()) {
                gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
            }
            hasEquippedElytra = LivingEntity.canGlideUsing(player.getItemBySlot(EquipmentSlot.CHEST), EquipmentSlot.CHEST);
            if (hasEquippedElytra) {
                action = FallSaveAction.ELYTRA_DEPLOY;
            }
        }

        if (action == FallSaveAction.ELYTRA_DEPLOY && hasEquippedElytra) {
            // Level pitch slightly before deploying glide so player doesn't slam downward
            if (player.getXRot() > 10.0f) {
                player.setXRot(0.0f);
                player.xRotO = 0.0f;
            }
            boolean started = player.tryToStartFallFlying();
            if (started && player.connection != null) {
                player.connection.send(new ServerboundPlayerCommandPacket(
                        player, ServerboundPlayerCommandPacket.Action.START_FALL_FLYING));
            }
            setMovementOverride(false, false, false, false, true, false, false);
            elytraRescueActive = true;
            addActiveReflex("fall_elytra_save");
            if (!isFastThrottled(THROTTLE_FALL_ELYTRA)) {
                markFastThrottle(THROTTLE_FALL_ELYTRA);
                recordReflex("fall_save_mlg", "elytra_deployed", "Deployed Elytra glide to cancel fall",
                        buildFallJson(fallDist, distToGround, "elytra"), "WARN", false);
            }
            return true;
        }

        if (action == FallSaveAction.SLOW_FALLING_POTION && slowFallSlot >= 0) {
            if (useEmergencyPotionSlot(mc, player, gm, slowFallSlot, PotionRole.SLOW_FALLING)) {
                addActiveReflex("fall_save_mlg");
                if (!isFastThrottled(THROTTLE_FALL_MLG)) {
                    markFastThrottle(THROTTLE_FALL_MLG);
                    recordReflex("fall_save_mlg", "slow_falling_used", "Used Slow Falling potion to cancel fall",
                            buildFallJson(fallDist, distToGround, "slow_falling_potion"), "WARN", false);
                }
                return true;
            }
        }

        // Resolve exact rescue slot for ground MLG or pre-arming
        int rescueSlot = switch (action) {
            case WATER_BUCKET -> waterSlot;
            case SLIME_BLOCK -> slimeSlot;
            case HAY_BALE -> haySlot;
            case COBWEB -> cobwebSlot;
            case POWDER_SNOW -> powderSnowSlot;
            case PRE_ARM_MLG -> firstNonNegative(waterSlot, slimeSlot, haySlot, cobwebSlot, powderSnowSlot);
            default -> -1;
        };
        if (rescueSlot < 0) {
            return false;
        }

        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        int hotbarSlot = rescueSlot;
        if (rescueSlot >= 9) {
            if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
                return false;
            }
            hotbarSlot = prevSlot;
            gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(rescueSlot), hotbarSlot, ContainerInput.SWAP, player);
        }
        if (inv.getSelectedSlot() != hotbarSlot) {
            inv.setSelectedSlot(hotbarSlot);
        }

        // Pre-arm phase: hotbar selected & aimed straight down 2-6 ticks BEFORE impact for <1 tick deploy!
        player.setXRot(88.0f);
        player.xRotO = 88.0f;
        if (action == FallSaveAction.PRE_ARM_MLG) {
            addActiveReflex("fall_pre_arm_mlg");
            return false; // don't block other checks while merely pre-arming high above ground
        }

        if (mlgTriggeredInAir && distToGround > 2.2) {
            addActiveReflex("fall_save_mlg");
            return true;
        }

        ItemStack stack = inv.getItem(hotbarSlot);
        ItemMeta meta = itemMetaOf(stack);
        String itemId = meta.id;
        boolean used = false;
        if (lastProbedGroundValid) {
            BlockPos targetSolid = scratchGroundPos.immutable();
            Vec3 hitPos = new Vec3(targetSolid.getX() + 0.5, targetSolid.getY() + 1.0, targetSolid.getZ() + 0.5);
            BlockHitResult hit = new BlockHitResult(hitPos, Direction.UP, targetSolid, false);
            if (meta.mlgPriority == 0 || meta.mlgPriority == 4) {
                InteractionResult r = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                used = r.consumesAction();
                if (!used) {
                    used = gm.useItem(player, InteractionHand.MAIN_HAND).consumesAction();
                }
                if (used) {
                    placedWaterPos = targetSolid.above();
                    placedRescueIsPowderSnow = (meta.mlgPriority == 4);
                    placedWaterTicks = 0;
                    placedWaterRestoreSlot = prevSlot;
                }
            } else {
                used = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit).consumesAction();
            }
        }

        mlgTriggeredInAir = used || mlgTriggeredInAir;
        addActiveReflex("fall_save_mlg");
        if (used) {
            recordReflex("fall_save_mlg", "mlg_deployed", "Deployed " + itemId + " to cancel fall",
                    buildFallJson(fallDist, distToGround, itemId), "WARN", false);
        }
        return true;
    }

    private void tickRescueWaterPickup(
            Minecraft mc, LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm
    ) {
        placedWaterTicks++;
        if (placedWaterTicks < WATER_PICKUP_DELAY_TICKS) {
            return;
        }
        if (placedWaterTicks > WATER_PICKUP_MAX_WAIT_TICKS || player.isInLava() || player.isOnFire()) {
            if (placedWaterTicks > WATER_PICKUP_MAX_WAIT_TICKS) {
                placedWaterPos = null;
                placedRescueIsPowderSnow = false;
            }
            return;
        }
        if (!player.onGround() && !player.isInWater()) {
            return;
        }
        double dx = (placedWaterPos.getX() + 0.5) - player.getX();
        double dy = (placedWaterPos.getY() + 0.5) - player.getEyeY();
        double dz = (placedWaterPos.getZ() + 0.5) - player.getZ();
        if (dx * dx + dy * dy + dz * dz > 20.25) {
            placedWaterPos = null;
            placedRescueIsPowderSnow = false;
            return;
        }
        if (placedRescueIsPowderSnow) {
            BlockState st = level.getBlockState(placedWaterPos);
            if (!containsIgnoreCase(BuiltInRegistries.BLOCK.getKey(st.getBlock()).getPath(), "powder_snow")) {
                placedWaterPos = null;
                placedRescueIsPowderSnow = false;
                return;
            }
        } else {
            FluidState fs = level.getFluidState(placedWaterPos);
            if (!fs.is(FluidTags.WATER) || !fs.isSource()) {
                placedWaterPos = null;
                return;
            }
        }
        int emptyBucketSlot = findHotbarItemById(player, "minecraft:bucket");
        if (emptyBucketSlot < 0) {
            placedWaterPos = null;
            placedRescueIsPowderSnow = false;
            return;
        }
        Inventory inv = player.getInventory();
        int prev = inv.getSelectedSlot();
        inv.setSelectedSlot(emptyBucketSlot);
        aimInstantCoords(player, placedWaterPos.getX() + 0.5, placedWaterPos.getY() + 0.5, placedWaterPos.getZ() + 0.5);
        if (placedRescueIsPowderSnow) {
            BlockHitResult hit = new BlockHitResult(
                    new Vec3(placedWaterPos.getX() + 0.5, placedWaterPos.getY() + 0.5, placedWaterPos.getZ() + 0.5),
                    Direction.UP, placedWaterPos, false);
            if (!gm.useItemOn(player, InteractionHand.MAIN_HAND, hit).consumesAction()) {
                gm.useItem(player, InteractionHand.MAIN_HAND);
            }
        } else {
            gm.useItem(player, InteractionHand.MAIN_HAND);
        }
        if (placedWaterRestoreSlot >= 0 && placedWaterRestoreSlot < 9) {
            inv.setSelectedSlot(placedWaterRestoreSlot);
        } else {
            inv.setSelectedSlot(prev);
        }
        placedWaterPos = null;
        placedRescueIsPowderSnow = false;
        placedWaterRestoreSlot = -1;
    }

    // -------------------------------------------------------------------------
    // Reflex 2: Suffocation Recovery (<1 tick zero-GC)
    // -------------------------------------------------------------------------

    private boolean tickSuffocationRecovery(
            LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm, boolean isCreativeOrSpec
    ) {
        if (!suffocationRescue || isCreativeOrSpec || !player.isInWall()) {
            if (suffocationDigPos != null) {
                gm.stopDestroyBlock();
                suffocationDigPos = null;
                if (suffocationRestoreSlot >= 0 && suffocationRestoreSlot < 9) {
                    player.getInventory().setSelectedSlot(suffocationRestoreSlot);
                }
                suffocationRestoreSlot = -1;
            }
            return false;
        }

        int fx = Mth.floor(player.getX());
        int feetY = Mth.floor(player.getY());
        int eyeY = Mth.floor(player.getEyeY());
        int crouchEyeY = Mth.floor(player.getY() + 1.27);
        int fz = Mth.floor(player.getZ());

        // Check if crouching immediately lowers eye hitbox into clear space (0-tick save!)
        boolean crouchClears = false;
        if (crouchEyeY < eyeY) {
            scratchPos1.set(fx, crouchEyeY, fz);
            if (level.isLoaded(scratchPos1)) {
                BlockState crouchState = level.getBlockState(scratchPos1);
                crouchClears = !crouchState.isSuffocating(level, scratchPos1)
                        && !crouchState.is(BlockTags.CAUSES_SUFFOCATION)
                        && crouchState.getCollisionShape(level, scratchPos1).isEmpty();
            }
        }

        // Check 4 cardinal adjacent cells for an immediate step-out exit
        boolean hasOpenExit = findSuffocationExitInto(level, fx, feetY, fz, scratchTargetPos);

        // Locate breakable suffocating block at head position (or overlapping neighbor)
        boolean headBreakable = findSuffocatingBlockInto(level, fx, eyeY, fz, scratchPos2);

        SuffocationAction action = evaluateSuffocationRecovery(
                true, false, crouchClears, hasOpenExit, headBreakable);
        if (action == SuffocationAction.NONE) {
            return false;
        }

        addActiveReflex("suffocation_recovery");
        switch (action) {
            case CROUCH_ESCAPE -> setMovementOverride(false, false, false, false, false, true, false);
            case STEP_OUT -> {
                double dx = (scratchTargetPos.getX() + 0.5) - player.getX();
                double dz = (scratchTargetPos.getZ() + 0.5) - player.getZ();
                steerYawToward(player, yawToDirectionDeg(dx, dz), 90.0f);
                setMovementOverride(true, false, false, false, false, false, true);
            }
            case BREAK_HEAD_BLOCK -> {
                BlockState targetState = level.getBlockState(scratchPos2);
                int bestTool = findFastestHotbarToolFor(player, targetState);
                Inventory inv = player.getInventory();
                if (bestTool >= 0 && inv.getSelectedSlot() != bestTool) {
                    if (suffocationRestoreSlot < 0) {
                        suffocationRestoreSlot = inv.getSelectedSlot();
                    }
                    inv.setSelectedSlot(bestTool);
                }
                aimInstantCoords(player, scratchPos2.getX() + 0.5, scratchPos2.getY() + 0.5, scratchPos2.getZ() + 0.5);
                BlockPos digTarget = (suffocationDigPos != null && suffocationDigPos.equals(scratchPos2))
                        ? suffocationDigPos
                        : scratchPos2.immutable();
                Direction face = Direction.DOWN;
                if (suffocationDigPos == null || !suffocationDigPos.equals(digTarget)) {
                    suffocationDigPos = digTarget;
                    gm.startDestroyBlock(digTarget, face);
                } else {
                    gm.continueDestroyBlock(digTarget, face);
                }
                SwingAnimation swingAnim = player.getItemInHand(InteractionHand.MAIN_HAND)
                        .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
                player.swing(InteractionHand.MAIN_HAND, swingAnim, false);
            }
            case JUMP_ESCAPE -> setMovementOverride(false, false, false, false, true, false, false);
            default -> {
            }
        }

        if (!isFastThrottled(THROTTLE_SUFFOCATION)) {
            markFastThrottle(THROTTLE_SUFFOCATION);
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("method", action.name().toLowerCase(Locale.ROOT));
            recordReflex("suffocation_recovery", action.name().toLowerCase(Locale.ROOT),
                    "Suffocating inside block — executing " + action.name().toLowerCase(Locale.ROOT),
                    data, "ERROR", false);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Reflex 3: Lava / Fire Emergency
    // -------------------------------------------------------------------------

    private boolean tickLavaFireEmergency(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean isSurvival
    ) {
        if (!lavaFireRescue || !isSurvival) {
            return false;
        }
        boolean inLava = player.isInLava();
        boolean onFire = player.isOnFire() || player.getRemainingFireTicks() > 0;
        if (!inLava && !onFire) {
            return false;
        }

        boolean hasFireRes = player.hasEffect(MobEffects.FIRE_RESISTANCE);
        // Cosmetic burning while Fire Resistance is active needs no emergency override
        if (hasFireRes && !inLava) {
            return false;
        }

        boolean nether = isNetherDimension(level);
        int waterBucketSlot = (!hasFireRes && !nether && !player.isInWater())
                ? findItemSlotPreferHotbar(player, "minecraft:water_bucket", true)
                : -1;
        int fireResPotionSlot = (!hasFireRes && potionReflex)
                ? findBestPotionSlotForRole(player, PotionRole.FIRE_RESISTANCE)
                : -1;

        boolean foundWaterEscape = false;
        boolean foundSolidEscape = false;
        if (waterBucketSlot < 0 && fireResPotionSlot < 0) {
            foundWaterEscape = !hasFireRes && findNearestWaterBlockInto(player, level, 10, 4, scratchTargetPos);
            if (!foundWaterEscape && inLava) {
                foundSolidEscape = findNearestSafeSolidBlockInto(player, level, 10, 4, scratchTargetPos);
            }
        }

        LavaFireAction action = evaluateLavaFireEscape(
                inLava, onFire, player.isInWater(), true, nether, hasFireRes,
                player.getHealth(), player.getMaxHealth(),
                waterBucketSlot >= 0, fireResPotionSlot >= 0,
                foundWaterEscape, foundSolidEscape
        );
        if (action == LavaFireAction.NONE) {
            return false;
        }

        addActiveReflex(inLava ? "lava_emergency" : "fire_emergency");

        // 1. Place water bucket at feet (outside Nether)
        if (action == LavaFireAction.PLACE_WATER && waterBucketSlot >= 0) {
            Inventory inv = player.getInventory();
            int prev = inv.getSelectedSlot();
            int hotbarSlot = waterBucketSlot;
            if (waterBucketSlot >= 9) {
                if (player.containerMenu == player.inventoryMenu && player.inventoryMenu.getCarried().isEmpty()) {
                    hotbarSlot = prev;
                    gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(waterBucketSlot), hotbarSlot, ContainerInput.SWAP, player);
                } else {
                    hotbarSlot = -1;
                }
            }
            if (hotbarSlot >= 0) {
                inv.setSelectedSlot(hotbarSlot);
                player.setXRot(88.0f);
                player.xRotO = 88.0f;
                BlockPos feetPos = player.blockPosition();
                BlockPos floor = feetPos.below();
                BlockHitResult hit = new BlockHitResult(
                        new Vec3(floor.getX() + 0.5, floor.getY() + 1.0, floor.getZ() + 0.5),
                        Direction.UP, floor, false
                );
                InteractionResult r = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                if (!r.consumesAction()) {
                    r = gm.useItem(player, InteractionHand.MAIN_HAND);
                }
                if (r.consumesAction()) {
                    placedWaterPos = feetPos;
                    placedRescueIsPowderSnow = false;
                    placedWaterTicks = 0;
                    placedWaterRestoreSlot = prev;
                    if (!isFastThrottled(THROTTLE_LAVA_WATER)) {
                        markFastThrottle(THROTTLE_LAVA_WATER);
                        JsonObject data = basePlayerMetrics(player);
                        data.addProperty("inLava", inLava);
                        data.addProperty("onFire", onFire);
                        data.addProperty("method", "water_bucket");
                        recordReflex("lava_fire_emergency", "extinguished_with_water",
                                "Placed water bucket at feet to extinguish fire/lava", data, "ERROR", false);
                    }
                    return true;
                }
            }
        }

        // 2. Use Fire Resistance potion (instant splash or drinkable — saves in the Nether!)
        if (action == LavaFireAction.USE_FIRE_RES_POTION && fireResPotionSlot >= 0) {
            if (useEmergencyPotionSlot(mc, player, gm, fireResPotionSlot, PotionRole.FIRE_RESISTANCE)) {
                if (inLava) {
                    setMovementOverride(false, false, false, false, true, false, false);
                }
                if (!isFastThrottled(THROTTLE_LAVA_POTION)) {
                    markFastThrottle(THROTTLE_LAVA_POTION);
                    JsonObject data = basePlayerMetrics(player);
                    data.addProperty("inLava", inLava);
                    data.addProperty("onFire", onFire);
                    data.addProperty("method", "fire_resistance_potion");
                    recordReflex("lava_fire_emergency", "fire_resistance_used",
                            "Used Fire Resistance potion during lava/fire emergency", data, "ERROR", false);
                }
                return true;
            }
        }

        // 3. Steer toward nearest water block, or nearest dry solid escape block (zero-alloc scan)
        if (!foundWaterEscape && !foundSolidEscape) {
            foundWaterEscape = !hasFireRes && findNearestWaterBlockInto(player, level, 10, 4, scratchTargetPos);
            if (!foundWaterEscape && inLava) {
                foundSolidEscape = findNearestSafeSolidBlockInto(player, level, 10, 4, scratchTargetPos);
            }
        }

        boolean hasEscape = foundWaterEscape || foundSolidEscape;
        String escapeKind = foundWaterEscape ? "water" : (foundSolidEscape ? "safe_solid" : "jump_only");
        if (hasEscape) {
            double dx = scratchTargetPos.getX() + 0.5 - player.getX();
            double dz = scratchTargetPos.getZ() + 0.5 - player.getZ();
            float targetYaw = yawToDirectionDeg(dx, dz);
            steerYawToward(player, targetYaw, 35.0f);
            setMovementOverride(true, false, false, false, inLava || player.horizontalCollision, false, true);
        } else if (inLava) {
            // At least jump upward to avoid sinking deeper in lava
            setMovementOverride(true, false, false, false, true, false, false);
        }

        if (!isFastThrottled(THROTTLE_LAVA_EVAC)) {
            markFastThrottle(THROTTLE_LAVA_EVAC);
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("inLava", inLava);
            data.addProperty("onFire", onFire);
            data.addProperty("escape", escapeKind);
            if (hasEscape) {
                data.addProperty("targetX", scratchTargetPos.getX());
                data.addProperty("targetY", scratchTargetPos.getY());
                data.addProperty("targetZ", scratchTargetPos.getZ());
            }
            recordReflex("lava_fire_emergency", "evacuating",
                    inLava ? "Player in lava — steering to " + (hasEscape ? escapeKind : "surface")
                            : "Player on fire — seeking water",
                    data, inLava ? "ERROR" : "WARN", false);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Reflex 4: Drowning Rescue
    // -------------------------------------------------------------------------

    private boolean tickDrowningRescue(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean isCreativeOrSpec
    ) {
        if (!drowningRescue) {
            drowningActive = false;
            clearDrowningDig(gm);
            return false;
        }
        boolean hasWaterBreathing = player.hasEffect(MobEffects.WATER_BREATHING)
                || player.hasEffect(MobEffects.CONDUIT_POWER)
                || player.hasEffect(MobEffects.BREATH_OF_THE_NAUTILUS);
        boolean inWater = player.isInWater() || player.isUnderWater() || player.isEyeInFluid(FluidTags.WATER);
        int air = player.getAirSupply();
        if (isCreativeOrSpec || !inWater || hasWaterBreathing) {
            drowningActive = false;
            clearDrowningDig(gm);
            return false;
        }

        // Check ceiling above head using reusable scratchPos1 (zero alloc)
        int hx = Mth.floor(player.getX());
        int hy = Mth.floor(player.getEyeY() + 1.0);
        int hz = Mth.floor(player.getZ());
        scratchPos1.set(hx, hy, hz);
        boolean blockedAbove = level.isLoaded(scratchPos1)
                && !level.getBlockState(scratchPos1).getCollisionShape(level, scratchPos1).isEmpty();
        boolean hasOpenCol = blockedAbove && findOpenWaterColumnInto(player, level, 5, scratchTargetPos);
        boolean ceilingBreakable = blockedAbove && !hasOpenCol
                && level.getBlockState(scratchPos1).getDestroySpeed(level, scratchPos1) >= 0.0f;
        int wbPotionSlot = (potionReflex && air <= 40)
                ? findBestPotionSlotForRole(player, PotionRole.WATER_BREATHING)
                : -1;

        DrowningAction action = evaluateDrowningRecovery(
                air, player.getMaxAirSupply(), airThreshold, true, false, false,
                drowningActive, blockedAbove, hasOpenCol, wbPotionSlot >= 0, ceilingBreakable
        );
        if (action == DrowningAction.NONE) {
            drowningActive = false;
            clearDrowningDig(gm);
            return false;
        }

        drowningActive = true;
        addActiveReflex("drowning_rescue");

        if (action == DrowningAction.USE_WATER_BREATHING_POTION && wbPotionSlot >= 0) {
            if (useEmergencyPotionSlot(mc, player, gm, wbPotionSlot, PotionRole.WATER_BREATHING)) {
                setMovementOverride(false, false, false, false, true, false, false);
                return true;
            }
        }

        if (action == DrowningAction.BREAK_CEILING) {
            BlockState ceilState = level.getBlockState(scratchPos1);
            int bestTool = findFastestHotbarToolFor(player, ceilState);
            if (bestTool >= 0 && player.getInventory().getSelectedSlot() != bestTool) {
                player.getInventory().setSelectedSlot(bestTool);
            }
            aimInstantCoords(player, hx + 0.5, hy + 0.1, hz + 0.5);
            BlockPos digPos = (drowningDigPos != null && drowningDigPos.equals(scratchPos1))
                    ? drowningDigPos : scratchPos1.immutable();
            if (drowningDigPos == null || !drowningDigPos.equals(digPos)) {
                drowningDigPos = digPos;
                gm.startDestroyBlock(digPos, Direction.DOWN);
            } else {
                gm.continueDestroyBlock(digPos, Direction.DOWN);
            }
            SwingAnimation swingAnim = player.getItemInHand(InteractionHand.MAIN_HAND)
                    .getOrDefault(DataComponents.ATTACK_ANIMATION, SwingAnimation.DEFAULT);
            player.swing(InteractionHand.MAIN_HAND, swingAnim, false);
            setMovementOverride(false, false, false, false, true, false, false);
        } else {
            clearDrowningDig(gm);
            float targetPitch = -65.0f;
            player.setXRot(moveToward(player.getXRot(), targetPitch, 20.0f));
            player.xRotO = player.getXRot();
            boolean moveForward = false;
            if (action == DrowningAction.SEEK_OPEN_COLUMN && hasOpenCol) {
                double dx = scratchTargetPos.getX() + 0.5 - player.getX();
                double dz = scratchTargetPos.getZ() + 0.5 - player.getZ();
                steerYawToward(player, yawToDirectionDeg(dx, dz), 30.0f);
                moveForward = true;
            }
            setMovementOverride(moveForward, false, false, false, true, false, air <= 40);
        }

        if (!isFastThrottled(THROTTLE_DROWNING)) {
            markFastThrottle(THROTTLE_DROWNING);
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("blockedAbove", blockedAbove);
            data.addProperty("method", action.name().toLowerCase(Locale.ROOT));
            recordReflex("drowning_rescue", "swimming_up",
                    "Low air (" + air + ") — " + action.name().toLowerCase(Locale.ROOT), data, "WARN", false);
        }
        return true;
    }

    private void clearDrowningDig(MultiPlayerGameMode gm) {
        if (drowningDigPos != null) {
            gm.stopDestroyBlock();
            drowningDigPos = null;
        }
    }

    // -------------------------------------------------------------------------
    // Reflex 5: Creeper / Hostile / Projectile Reflex
    // -------------------------------------------------------------------------

    private boolean tickCombatReflex(
            Minecraft mc, LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm,
            ThreatInfo threat, boolean isSurvival
    ) {
        if (!isSurvival || threat == null) {
            if (shieldBlocking) {
                stopShieldBlock(mc, player, gm);
            }
            return false;
        }

        boolean retreat = shouldRetreat(player.getHealth(), retreatHpThreshold, true)
                || (threat.type.equals("creeper") && threat.creeperIgnited && threat.distance <= 6.0)
                || (threat.type.equals("tnt") && threat.distance <= 7.0);

        boolean raiseShield = shouldRaiseShield(
                threat.type, threat.distance, shieldThreatDistance, threat.creeperIgnited, threat.incomingProjectile
        );

        // When retreating at low HP from a creeper/tnt or melee mob, sprint away instead of slow-walking with shield
        if (retreat) {
            if (shieldBlocking) {
                stopShieldBlock(mc, player, gm);
            }
            float awayYaw = wrapAngleDeg(threat.bearingWorldYaw + 180.0f);
            steerYawToward(player, awayYaw, 40.0f);
            // Side-strafe slightly for projectiles
            boolean strafeLeft = threat.incomingProjectile && (tickCounter / 10L) % 2L == 0L;
            boolean strafeRight = threat.incomingProjectile && !strafeLeft;
            setMovementOverride(true, false, strafeLeft, strafeRight, player.horizontalCollision, false, true);

            String action = threat.type.equals("creeper") ? "creeper_retreat"
                    : (threat.type.equals("audio_danger") ? "audio_danger_reflex" : "low_hp_retreat");
            addActiveReflex(action);
            if (!isFastThrottled(THROTTLE_COMBAT_RETREAT)) {
                markFastThrottle(THROTTLE_COMBAT_RETREAT);
                JsonObject data = basePlayerMetrics(player);
                data.add("threat", threat.toJson());
                recordReflex(action, "retreating", "Retreating from " + threat.label, data, "WARN", false);
            }
            return true;
        }

        if (raiseShield && ensureShieldReady(player, gm, threat)) {
            steerYawToward(player, threat.bearingWorldYaw, 45.0f);
            if (!shieldBlocking) {
                gm.useItem(player, InteractionHand.OFF_HAND);
                shieldBlocking = true;
                shieldHoldTicks = 12;
            } else {
                shieldHoldTicks = Math.max(shieldHoldTicks, 4);
            }
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(true);
                weHoldKeyUse = true;
            }
            if (threat.type.equals("creeper") && threat.distance < 4.5) {
                setMovementOverride(false, true, false, false, false, false, false);
            }

            String action = threat.incomingProjectile ? "projectile_block"
                    : (threat.type.equals("creeper") ? "creeper_reflex"
                    : (threat.type.equals("audio_danger") ? "audio_danger_reflex" : "shield_block"));
            addActiveReflex(action);
            if (!isFastThrottled(THROTTLE_COMBAT_SHIELD)) {
                markFastThrottle(THROTTLE_COMBAT_SHIELD);
                JsonObject data = basePlayerMetrics(player);
                data.add("threat", threat.toJson());
                recordReflex(action, "shield_raised", "Raised shield vs " + threat.label, data, "WARN", false);
            }
            return true;
        }

        if (shieldBlocking && shieldHoldTicks <= 0) {
            stopShieldBlock(mc, player, gm);
        }
        return false;
    }

    private void stopShieldBlock(Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm) {
        if (!shieldBlocking) {
            return;
        }
        shieldBlocking = false;
        shieldHoldTicks = 0;
        if (weHoldKeyUse && !isEating) {
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(false);
            }
            weHoldKeyUse = false;
        }
        try {
            if (player.isUsingItem() && !isEating) {
                gm.releaseUsingItem(player);
            }
        } catch (Throwable ignored) {
        }
    }

    private ThreatInfo detectBestThreat(LocalPlayer player, ClientLevel level) {
        double bestPriority = -1.0;
        String bestType = null;
        String bestLabel = null;
        Entity bestLabelEntity = null;
        double bestDist = 0.0;
        float bestYaw = 0.0f;
        boolean bestIgnited = false;
        boolean bestIncomingProj = false;
        String bestSource = "world";

        // 1. Single-pass zero-alloc world entity scan (no Vec3 eye alloc, no ThreatInfo alloc in loop)
        double maxScanRange = Math.max(shieldThreatDistance + 4.0, 12.0);
        double maxScanRangeSq = maxScanRange * maxScanRange;
        double shieldDistSq = shieldThreatDistance * shieldThreatDistance;
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();
        double eyeY = player.getEyeY() - 0.3;

        for (Entity entity : level.entitiesForRendering()) {
            if (entity == null || entity == player || !entity.isAlive()) {
                continue;
            }
            double dx = entity.getX() - px;
            double dy = entity.getY() - py;
            double dz = entity.getZ() - pz;
            double distSq = dx * dx + dy * dy + dz * dz;
            if (distSq > maxScanRangeSq) {
                continue;
            }

            if (entity instanceof PrimedTnt && distSq <= 64.0) {
                double dist = Math.sqrt(distSq);
                double prio = 100.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = "tnt";
                    bestLabel = "primed_tnt";
                    bestLabelEntity = null;
                    bestDist = dist;
                    bestYaw = yawToDirectionDeg(dx, dz);
                    bestIgnited = false;
                    bestIncomingProj = false;
                    bestSource = "world";
                }
            } else if (entity instanceof Creeper creeper && distSq <= 49.0) {
                boolean ignited = creeper.isIgnited() || creeper.getSwellDir() > 0 || creeper.getSwelling(1.0f) > 0.1f;
                double dist = Math.sqrt(distSq);
                double prio = (ignited ? 95.0 : 60.0) - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = "creeper";
                    bestLabel = "creeper";
                    bestLabelEntity = null;
                    bestDist = dist;
                    bestYaw = yawToDirectionDeg(dx, dz);
                    bestIgnited = ignited;
                    bestIncomingProj = false;
                    bestSource = "world";
                }
            } else if (entity instanceof EndCrystal && distSq <= 64.0) {
                double dist = Math.sqrt(distSq);
                double prio = 92.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = "tnt";
                    bestLabel = "end_crystal";
                    bestLabelEntity = null;
                    bestDist = dist;
                    bestYaw = yawToDirectionDeg(dx, dz);
                    bestIgnited = false;
                    bestIncomingProj = false;
                    bestSource = "world";
                }
            } else if (entity instanceof Projectile proj && distSq <= 144.0) {
                if (proj.getOwner() == player) {
                    continue;
                }
                Vec3 vel = proj.getDeltaMovement();
                if (isIncomingProjectile(
                        px, eyeY, pz,
                        proj.getX(), proj.getY(), proj.getZ(),
                        vel.x, vel.y, vel.z,
                        1.2
                )) {
                    double dist = Math.sqrt(distSq);
                    double prio = 90.0 - dist;
                    if (prio > bestPriority) {
                        bestPriority = prio;
                        bestType = "projectile";
                        bestLabel = null;
                        bestLabelEntity = entity;
                        bestDist = dist;
                        bestYaw = yawToDirectionDeg(dx, dz);
                        bestIgnited = false;
                        bestIncomingProj = true;
                        bestSource = "world";
                    }
                }
            } else if (entity instanceof AbstractSkeleton && distSq <= shieldDistSq) {
                double dist = Math.sqrt(distSq);
                double prio = 50.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = "skeleton";
                    bestLabel = null;
                    bestLabelEntity = entity;
                    bestDist = dist;
                    bestYaw = yawToDirectionDeg(dx, dz);
                    bestIgnited = false;
                    bestIncomingProj = false;
                    bestSource = "world";
                }
            } else if (distSq <= shieldDistSq && entity instanceof LivingEntity
                    && (entity instanceof Enemy || (entity instanceof Mob mob && mob.isAggressive()))) {
                double dist = Math.sqrt(distSq);
                double prio = 40.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = "hostile";
                    bestLabel = null;
                    bestLabelEntity = entity;
                    bestDist = dist;
                    bestYaw = yawToDirectionDeg(dx, dz);
                    bestIgnited = false;
                    bestIncomingProj = false;
                    bestSource = "world";
                }
            }
        }

        // 2. AudioSenseEngine DANGER signal (e.g. creeper hissing behind the player!)
        AudioDangerSignal audio = lastAudioDanger;
        if (audio != null) {
            long ageMs = System.currentTimeMillis() - audio.timestampMs;
            if (ageMs <= AUDIO_DANGER_TTL_MS && audio.distance <= AUDIO_DANGER_MAX_DIST) {
                float worldYaw = wrapAngleDeg(player.getYRot() + (float) audio.relativeBearingDeg);
                boolean isCreeperAudio = containsIgnoreCase(audio.soundId, "creeper")
                        || containsIgnoreCase(audio.soundId, "hiss");
                double prio = (isCreeperAudio ? 80.0 : 55.0) - Math.min(audio.distance, 12.0);
                if (prio > bestPriority) {
                    bestPriority = prio;
                    bestType = isCreeperAudio ? "creeper" : "audio_danger";
                    bestLabel = audio.soundId;
                    bestLabelEntity = null;
                    bestDist = audio.distance;
                    bestYaw = worldYaw;
                    bestIgnited = isCreeperAudio;
                    bestIncomingProj = false;
                    bestSource = "audio";
                }
            } else {
                lastAudioDanger = null;
            }
        }

        if (bestType == null) {
            return null;
        }
        String label = bestLabel != null ? bestLabel : entityTypeId(bestLabelEntity);
        return new ThreatInfo(bestType, label, bestDist, bestYaw, bestIgnited, bestIncomingProj, bestSource);
    }

    // -------------------------------------------------------------------------
    // Reflex 6: Auto-Armor & Clean Shield / Totem Offhand Management
    // -------------------------------------------------------------------------

    private EquipmentSwapResult equipBestArmor(LocalPlayer player, MultiPlayerGameMode gm, boolean publishAlways) {
        if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
            return EquipmentSwapResult.EMPTY;
        }
        int menuId = player.inventoryMenu.containerId;
        double scoreBefore = 0.0;
        double scoreAfter = 0.0;
        List<JsonObject> swapped = null;
        List<String> lockedItems = null;

        for (int s = 0; s < ARMOR_SLOTS.length; s++) {
            EquipmentSlot eqSlot = ARMOR_SLOTS[s];
            int armorMenuSlot = ARMOR_MENU_SLOTS[s];
            ItemStack current = player.getItemBySlot(eqSlot);
            double curScore = scoreArmorStack(current, eqSlot);
            scoreBefore += curScore;

            // Respect Curse of Binding and OalgoCraft AgeLock on equipped armor
            if (!current.isEmpty() && (hasEnchantmentFlag(current, ENCH_BINDING_CURSE) || isAgeLocked(player, current))) {
                scoreAfter += curScore;
                continue;
            }
            // Don't rip off elytra automatically unless empty or broken
            if (!current.isEmpty() && itemMetaOf(current).elytra && durabilityRatio(current) > 0.05) {
                scoreAfter += curScore;
                continue;
            }

            boolean hadCurrent = !current.isEmpty();
            int bestInvIdx = -1;
            double bestScore = curScore;
            Inventory inv = player.getInventory();
            for (int i = 0; i < 36; i++) {
                ItemStack candidate = inv.getItem(i);
                if (candidate.isEmpty()) continue;
                Equippable eq = candidate.get(DataComponents.EQUIPPABLE);
                if (eq == null || eq.slot() != eqSlot) continue;
                if (isAgeLocked(player, candidate)) {
                    String lockedId = itemIdOf(candidate);
                    if (!lockedId.isEmpty()) {
                        if (lockedItems == null) lockedItems = new ArrayList<>(4);
                        if (!lockedItems.contains(lockedId)) lockedItems.add(lockedId);
                    }
                    continue;
                }
                if (hadCurrent && candidate.getCount() > 1) {
                    continue;
                }
                double candScore = scoreArmorStack(candidate, eqSlot);
                if (candScore > bestScore + 0.01) {
                    bestScore = candScore;
                    bestInvIdx = i;
                }
            }

            if (bestInvIdx >= 0) {
                int srcMenuSlot = toInventoryMenuSlot(bestInvIdx);
                String oldId = current.isEmpty() ? "" : itemIdOf(current);
                String newId = itemIdOf(inv.getItem(bestInvIdx));

                gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
                gm.handleContainerInput(menuId, armorMenuSlot, 0, ContainerInput.PICKUP, player);
                if (hadCurrent || !player.inventoryMenu.getCarried().isEmpty()) {
                    gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
                }
                if (!player.inventoryMenu.getCarried().isEmpty()) {
                    // Never leave an item dangling on cursor if a modded menu or mixin rejected the swap
                    gm.handleContainerInput(menuId, srcMenuSlot, 0, ContainerInput.PICKUP, player);
                }

                ItemStack afterStack = player.getItemBySlot(eqSlot);
                String actualAfterId = itemIdOf(afterStack);
                if (actualAfterId.equals(newId) && player.inventoryMenu.getCarried().isEmpty()) {
                    JsonObject swap = new JsonObject();
                    swap.addProperty("slot", eqSlot.getName());
                    swap.addProperty("from", oldId);
                    swap.addProperty("to", newId);
                    swap.addProperty("scoreBefore", round2(curScore));
                    swap.addProperty("scoreAfter", round2(bestScore));
                    if (swapped == null) swapped = new ArrayList<>(4);
                    swapped.add(swap);
                    scoreAfter += bestScore;

                    recordReflex("auto_armor", "equipped",
                            "Equipped " + newId + " in " + eqSlot.getName(), swap, "INFO", false);
                } else {
                    LOG.debug("[oalgomind.survival] Armor equip did not stick for slot {} (wanted={}, actual={}, carriedEmpty={})",
                            eqSlot.getName(), newId, actualAfterId, player.inventoryMenu.getCarried().isEmpty());
                    scoreAfter += scoreArmorStack(afterStack, eqSlot);
                }
            } else {
                scoreAfter += curScore;
            }
        }

        if (!publishAlways && swapped == null && lockedItems == null) {
            return EquipmentSwapResult.EMPTY;
        }
        return new EquipmentSwapResult(
                swapped != null ? swapped : List.of(),
                scoreBefore,
                scoreAfter,
                lockedItems != null ? lockedItems : List.of());
    }

    private List<JsonObject> optimizeOffhand(
            LocalPlayer player, MultiPlayerGameMode gm, boolean danger, boolean forceEquip
    ) {
        return optimizeOffhand(player, gm, danger, forceEquip, null);
    }

    private List<JsonObject> optimizeOffhand(
            LocalPlayer player, MultiPlayerGameMode gm, boolean danger, boolean forceEquip, List<String> lockedItems
    ) {
        List<JsonObject> swapped = new ArrayList<>();
        boolean hasFireRes = player.hasEffect(MobEffects.FIRE_RESISTANCE);
        optimizeOffhandFast(player, gm, danger, false, lastThreat, player.isInLava() && !hasFireRes,
                false, forceEquip, false, swapped, lockedItems);
        return swapped;
    }

    private void optimizeOffhandFast(
            LocalPlayer player,
            MultiPlayerGameMode gm,
            boolean danger,
            boolean wantShieldBlock,
            ThreatInfo threat,
            boolean inLavaWithoutFireRes,
            boolean fatalFallImminent,
            boolean forceEquip,
            boolean urgentOnly,
            List<JsonObject> swappedOut,
            List<String> lockedItems
    ) {
        if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
            return;
        }
        ItemStack offhand = player.getItemBySlot(EquipmentSlot.OFFHAND);
        if (isAgeLocked(player, offhand)) {
            if (lockedItems != null) {
                String lockedId = itemIdOf(offhand);
                if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) {
                    lockedItems.add(lockedId);
                }
            }
            return;
        }

        boolean holdingTotem = isTotemStack(offhand);
        boolean holdingShield = isShieldStack(offhand);
        // Single-pass 36-slot offhand candidate scan for BOTH totem & shield
        int totemIdx = -1;
        int shieldIdx = -1;
        boolean needTotemScan = !holdingTotem;
        boolean needShieldScan = !holdingShield;
        if (needTotemScan || needShieldScan) {
            Inventory inv = player.getInventory();
            for (int i = 0; i < 36; i++) {
                ItemStack st = inv.getItem(i);
                if (st.isEmpty()) continue;
                if (needTotemScan && totemIdx < 0 && isTotemStack(st)) {
                    if (isAgeLocked(player, st)) {
                        if (lockedItems != null) {
                            String lockedId = itemIdOf(st);
                            if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) lockedItems.add(lockedId);
                        }
                    } else {
                        totemIdx = i;
                        if (!needShieldScan || shieldIdx >= 0) break;
                    }
                } else if (needShieldScan && shieldIdx < 0 && isShieldStack(st)) {
                    if (isAgeLocked(player, st)) {
                        if (lockedItems != null) {
                            String lockedId = itemIdOf(st);
                            if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) lockedItems.add(lockedId);
                        }
                    } else {
                        shieldIdx = i;
                        if (!needTotemScan || totemIdx >= 0) break;
                    }
                }
            }
        }
        boolean hasTotem = holdingTotem || totemIdx >= 0;
        boolean hasShield = holdingShield || shieldIdx >= 0;

        boolean lethalBurst = threat != null && (
                (threat.type.equals("audio_danger") && (containsIgnoreCase(threat.label, "warden")
                        || containsIgnoreCase(threat.label, "sonic_boom")))
                || (threat.type.equals("creeper") && threat.creeperIgnited && threat.distance <= 4.5 && !hasShield)
                || (threat.type.equals("tnt") && threat.distance <= 5.5 && !hasShield)
        );

        OffhandChoice choice = chooseOffhandItem(
                player.getHealth(),
                player.getMaxHealth(),
                totemHpThreshold,
                retreatHpThreshold,
                preferTotem,
                danger,
                wantShieldBlock,
                lethalBurst,
                inLavaWithoutFireRes,
                fatalFallImminent,
                hasTotem,
                hasShield,
                holdingTotem,
                holdingShield,
                offhand.isEmpty(),
                forceEquip
        );

        if (choice == OffhandChoice.KEEP) {
            return;
        }
        boolean isEmergencyTotem = choice == OffhandChoice.TOTEM;
        if (urgentOnly && !isEmergencyTotem && !(choice == OffhandChoice.SHIELD && wantShieldBlock)) {
            return;
        }
        // Prevent Shield<->Totem oscillation with short hysteresis cooldown; lethal Totem always bypasses!
        if (!forceEquip && !isEmergencyTotem && offhandSwapCooldown > 0) {
            return;
        }

        if (choice == OffhandChoice.TOTEM && totemIdx >= 0) {
            swapWithOffhand(player, gm, totemIdx, offhand, "totem_of_undying", swappedOut);
            offhandSwapCooldown = OFFHAND_SWAP_COOLDOWN_TICKS;
        } else if (choice == OffhandChoice.SHIELD && shieldIdx >= 0) {
            swapWithOffhand(player, gm, shieldIdx, offhand, wantShieldBlock ? "shield_reflex" : "shield", swappedOut);
            offhandSwapCooldown = OFFHAND_SWAP_COOLDOWN_TICKS;
        }
    }

    private void swapWithOffhand(
            LocalPlayer player, MultiPlayerGameMode gm, int invIdx,
            ItemStack oldOffhand, String reason, List<JsonObject> swapped
    ) {
        ItemStack candidate = player.getInventory().getItem(invIdx);
        if (candidate.isEmpty() || isAgeLocked(player, candidate) || isAgeLocked(player, oldOffhand)) {
            return;
        }
        int menuId = player.inventoryMenu.containerId;
        int menuSlot = toInventoryMenuSlot(invIdx);
        String oldId = oldOffhand.isEmpty() ? "" : itemIdOf(oldOffhand);
        String newId = itemIdOf(candidate);
        gm.handleContainerInput(menuId, menuSlot, Inventory.SLOT_OFFHAND, ContainerInput.SWAP, player);

        String actualAfterId = itemIdOf(player.getItemBySlot(EquipmentSlot.OFFHAND));
        if (!actualAfterId.equals(newId)) {
            LOG.debug("[oalgomind.survival] Offhand swap did not stick (wanted={}, actual={})", newId, actualAfterId);
            return;
        }

        JsonObject swap = new JsonObject();
        swap.addProperty("slot", "offhand");
        swap.addProperty("from", oldId);
        swap.addProperty("to", newId);
        swap.addProperty("reason", reason);
        if (swapped != null) {
            swapped.add(swap);
        }
        recordReflex("auto_offhand", "equipped", "Placed " + newId + " in offhand (" + reason + ")", swap, "INFO", false);
    }

    private boolean ensureShieldReady(LocalPlayer player, MultiPlayerGameMode gm, ThreatInfo threat) {
        ItemStack offhand = player.getItemBySlot(EquipmentSlot.OFFHAND);
        if (isShieldStack(offhand)) {
            return !isAgeLocked(player, offhand);
        }
        if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
            return false;
        }
        if (isAgeLocked(player, offhand)) {
            return false;
        }
        boolean holdingTotem = isTotemStack(offhand);
        int shieldIdx = findOffhandCandidate(player, false, null);
        if (shieldIdx < 0) {
            return false;
        }
        boolean hasFireRes = player.hasEffect(MobEffects.FIRE_RESISTANCE);
        OffhandChoice choice = chooseOffhandItem(
                player.getHealth(),
                player.getMaxHealth(),
                totemHpThreshold,
                retreatHpThreshold,
                preferTotem,
                true,
                true,
                false,
                player.isInLava() && !hasFireRes,
                false,
                holdingTotem || findOffhandCandidate(player, true, null) >= 0,
                true,
                holdingTotem,
                false,
                offhand.isEmpty(),
                false
        );
        if (choice != OffhandChoice.SHIELD) {
            return false;
        }
        swapWithOffhand(player, gm, shieldIdx, offhand, "shield_reflex", null);
        offhandSwapCooldown = OFFHAND_SWAP_COOLDOWN_TICKS;
        return isShieldStack(player.getItemBySlot(EquipmentSlot.OFFHAND));
    }

    // -------------------------------------------------------------------------
    // Reflex 7: Smart Emergency Potion / Auto-Eat / Auto-Drink
    // -------------------------------------------------------------------------

    private boolean tryUseEmergencyPotion(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm,
            boolean danger, boolean inLavaNoRes, boolean hasFireRes,
            boolean isDrowning, boolean fallingHigh
    ) {
        if (isEating) {
            return false;
        }
        float hp = player.getHealth();
        float maxHp = player.getMaxHealth();
        boolean inLava = player.isInLava();
        boolean onFire = player.isOnFire() || player.getRemainingFireTicks() > 0;
        boolean hasRegen = player.hasEffect(MobEffects.REGENERATION);
        boolean hasWaterBreathing = player.hasEffect(MobEffects.WATER_BREATHING)
                || player.hasEffect(MobEffects.CONDUIT_POWER)
                || player.hasEffect(MobEffects.BREATH_OF_THE_NAUTILUS);
        boolean hasSlowFalling = player.hasEffect(MobEffects.SLOW_FALLING);
        boolean hasPoisonOrWither = player.hasEffect(MobEffects.POISON) || player.hasEffect(MobEffects.WITHER);

        // Fast bail when healthy and no potion-relevant emergency is active (0 alloc, 0 inventory scan!)
        boolean lowHp = hp <= maxHp * 0.50f && (maxHp - hp) >= 4.0f;
        if (!lowHp && !inLavaNoRes && !(onFire && !hasFireRes && hp <= maxHp * 0.65f)
                && !isDrowning && !fallingHigh && !(hasPoisonOrWither && hp <= maxHp * 0.60f)) {
            return false;
        }

        Inventory inv = player.getInventory();
        int bestSlot = -1;
        PotionRole bestRole = PotionRole.NONE;
        double bestScore = 0.0;
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            ItemMeta meta = itemMetaOf(st);
            if (!meta.splashPotion && !meta.drinkPotion && !meta.milkBucket) continue;
            if (isAgeLocked(player, st)) continue;
            PotionRole role = resolveStackPotionRole(st, meta);
            if (role == PotionRole.NONE) continue;
            double score = scoreEmergencyPotion(
                    role, meta.splashPotion, hp, maxHp, danger, inLava, onFire,
                    hasFireRes, hasRegen, isDrowning, hasWaterBreathing,
                    fallingHigh, hasSlowFalling, hasPoisonOrWither);
            if (score <= 0.0) continue;
            if (i < 9) {
                score += 2.0; // slight preference for already-on-hotbar potion
            }
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
                bestRole = role;
            }
        }
        if (bestSlot < 0) {
            return false;
        }
        if (useEmergencyPotionSlot(mc, player, gm, bestSlot, bestRole)) {
            addActiveReflex("emergency_potion");
            if (!isFastThrottled(THROTTLE_POTION_HEAL)) {
                markFastThrottle(THROTTLE_POTION_HEAL);
                JsonObject data = basePlayerMetrics(player);
                data.addProperty("role", bestRole.name().toLowerCase(Locale.ROOT));
                data.addProperty("itemId", itemIdOf(inv.getItem(bestSlot)));
                recordReflex("emergency_potion", "used",
                        "Used emergency " + bestRole.name().toLowerCase(Locale.ROOT), data, "WARN", false);
            }
            return true;
        }
        return false;
    }

    private boolean useEmergencyPotionSlot(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm, int invIdx, PotionRole role
    ) {
        Inventory inv = player.getInventory();
        ItemStack stack = inv.getItem(invIdx);
        if (stack.isEmpty() || isAgeLocked(player, stack)) {
            return false;
        }
        ItemMeta meta = itemMetaOf(stack);
        // Instant <1 tick self-splash for splash potions (aim straight down and throw, restore slot immediately)
        if (meta.splashPotion) {
            int prevSlot = inv.getSelectedSlot();
            int hotbarSlot = invIdx;
            if (invIdx >= 9) {
                if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
                    return false;
                }
                hotbarSlot = prevSlot;
                gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(invIdx), hotbarSlot, ContainerInput.SWAP, player);
            }
            if (inv.getSelectedSlot() != hotbarSlot) {
                inv.setSelectedSlot(hotbarSlot);
            }
            float prevPitch = player.getXRot();
            player.setXRot(85.0f);
            player.xRotO = 85.0f;
            InteractionResult res = gm.useItem(player, InteractionHand.MAIN_HAND);
            player.setXRot(prevPitch);
            player.xRotO = prevPitch;
            if (prevSlot != hotbarSlot) {
                inv.setSelectedSlot(prevSlot);
            }
            eatCooldownRemaining = Math.max(eatCooldownRemaining, 10);
            return res.consumesAction();
        }
        // Drinkable potion or milk bucket uses standard consume hold
        if (isEating) {
            return false;
        }
        beginConsume(mc, player, gm, invIdx, true, player.getFoodData().getFoodLevel(), readToughAsNailsThirst(player));
        return isEating;
    }

    private void tryStartEatingOrDrinking(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm, boolean danger, boolean hasFireRes
    ) {
        int foodLevel = player.getFoodData().getFoodLevel();
        float health = player.getHealth();
        float maxHealth = player.getMaxHealth();
        boolean inLavaOrFire = player.isInLava() || player.isOnFire() || player.getRemainingFireTicks() > 0;
        boolean hasRegen = player.hasEffect(MobEffects.REGENERATION);
        int thirst = readToughAsNailsThirst(player);
        int maxThirst = readToughAsNailsMaxThirst(player);

        boolean forceEat = forceEatRequested;
        boolean forceDrink = forceDrinkRequested;
        forceEatRequested = false;
        forceDrinkRequested = false;

        // 1. Check drink need (Tough As Nails soft reflection or explicit forceDrink)
        boolean thirsty = thirst >= 0 && shouldDrink(thirst, thirstThreshold, true, !forceDrink && eatCooldownRemaining > 0);
        if (forceDrink || (thirsty && (maxThirst <= 0 || thirst < maxThirst))) {
            int drinkSlot = findBestDrinkSlot(player);
            if (drinkSlot >= 0) {
                beginConsume(mc, player, gm, drinkSlot, true, foodLevel, thirst);
                return;
            }
        }

        // 2. Check food need (fast bail when neither forced nor eligible to eat)
        boolean normalEligible = forceEat
                || shouldEat(foodLevel, health, maxHealth, foodThreshold, healthEatRatio, true, eatCooldownRemaining > 0);
        boolean criticalHealEligible = !forceEat && eatCooldownRemaining <= 0
                && !shouldConservePremiumFood("minecraft:golden_apple", health, maxHealth, foodLevel,
                        danger, inLavaOrFire, hasFireRes, hasRegen);
        if (!normalEligible && !criticalHealEligible) {
            return;
        }

        boolean allowHarmfulNow = allowHarmfulFood || (foodLevel <= 4 && health <= 10.0f);
        int foodSlot = findBestFoodSlot(
                player, foodLevel, health, maxHealth, danger, inLavaOrFire, hasFireRes, hasRegen,
                allowHarmfulNow, forceEat);
        boolean hasFood = foodSlot >= 0;

        boolean wantEat = forceEat
                ? (hasFood && (foodLevel < 20 || canAlwaysEat(player.getInventory().getItem(foodSlot))))
                : shouldEat(foodLevel, health, maxHealth, foodThreshold, healthEatRatio, hasFood, eatCooldownRemaining > 0);

        // Allow golden apple emergency heal when foodLevel == 20 ONLY when not conserved (never on minor scrapes)
        if (!wantEat && hasFood && eatCooldownRemaining <= 0 && criticalHealEligible) {
            ItemStack st = player.getInventory().getItem(foodSlot);
            ItemMeta meta = itemMetaOf(st);
            if (canAlwaysEat(st) && !shouldConservePremiumFood(
                    meta.id, health, maxHealth, foodLevel, danger, inLavaOrFire, hasFireRes, hasRegen)) {
                wantEat = true;
            }
        }

        // Never waste a Golden Apple / Enchanted Golden Apple on routine hunger when it is the only food
        if (wantEat && !forceEat && hasFood) {
            ItemStack st = player.getInventory().getItem(foodSlot);
            ItemMeta meta = itemMetaOf(st);
            if ((meta.goldenApple || meta.enchantedGoldenApple)
                    && shouldConservePremiumFood(meta.id, health, maxHealth, foodLevel,
                            danger, inLavaOrFire, hasFireRes, hasRegen)) {
                wantEat = false;
            }
        }

        if (wantEat) {
            beginConsume(mc, player, gm, foodSlot, false, foodLevel, thirst);
        } else if (foodLevel <= 6 && !hasFood && eatCooldownRemaining <= 0 && !isFastThrottled(THROTTLE_STARVING)) {
            markFastThrottle(THROTTLE_STARVING);
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("reason", "no_food_in_inventory");
            recordReflex("auto_eat", "starving_no_food", "Food critical (" + foodLevel + ") and no edible food found",
                    data, "WARN", false);
        }
    }

    private void beginConsume(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm,
            int invIdx, boolean isDrink, int startFood, int startThirst
    ) {
        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        int hotbarSlot = invIdx;
        ItemStack initialStack = inv.getItem(invIdx);
        String expectedItemId = itemIdOf(initialStack);
        if (isAgeLocked(player, initialStack)) {
            return;
        }
        if (invIdx >= 9) {
            if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
                return;
            }
            hotbarSlot = prevSlot;
            gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(invIdx), hotbarSlot, ContainerInput.SWAP, player);
        }
        ItemStack stack = inv.getItem(hotbarSlot);
        String itemId = itemIdOf(stack);
        if (stack.isEmpty() || !itemId.equals(expectedItemId)) {
            return;
        }
        if (inv.getSelectedSlot() != hotbarSlot) {
            inv.setSelectedSlot(hotbarSlot);
        }
        Consumable consumable = stack.get(DataComponents.CONSUMABLE);
        int consumeTicks = consumable != null ? Math.max(12, consumable.consumeTicks()) : 32;

        InteractionResult res = gm.useItem(player, InteractionHand.MAIN_HAND);
        if (res.consumesAction() || player.isUsingItem()) {
            isEating = true;
            eatingDrink = isDrink;
            eatTicksElapsed = 0;
            eatExpectedTicks = Math.min(MAX_EAT_DURATION_TICKS, consumeTicks + 6);
            eatStartFood = startFood;
            eatStartThirst = startThirst;
            eatRestoreSlot = prevSlot;
            eatActiveItemId = itemId;
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(true);
                weHoldKeyUse = true;
            }
            addActiveReflex(isDrink ? "auto_drink" : "auto_eat");

            JsonObject data = basePlayerMetrics(player);
            data.addProperty("itemId", itemId);
            data.addProperty("slot", hotbarSlot);
            data.addProperty("consumeTicks", consumeTicks);
            if (startThirst >= 0) {
                data.addProperty("thirst", startThirst);
            }
            recordReflex(isDrink ? "auto_drink" : "auto_eat", "started",
                    (isDrink ? "Drinking " : "Eating ") + itemId, data, "INFO", false);
        } else if (prevSlot != hotbarSlot) {
            inv.setSelectedSlot(prevSlot);
        }
    }

    private void tickActiveEating(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean interrupted
    ) {
        eatTicksElapsed++;
        int currentFood = player.getFoodData().getFoodLevel();
        int currentThirst = eatingDrink ? readToughAsNailsThirst(player) : -1;

        boolean completed = (!eatingDrink && eatStartFood >= 0 && currentFood > eatStartFood)
                || (eatingDrink && eatStartThirst >= 0 && currentThirst > eatStartThirst)
                || (eatTicksElapsed >= 10 && !player.isUsingItem());
        boolean timedOut = eatTicksElapsed >= eatExpectedTicks || eatTicksElapsed >= MAX_EAT_DURATION_TICKS;

        if (interrupted || completed || timedOut) {
            finishEating(mc, player, gm, completed && !interrupted);
            return;
        }

        addActiveReflex(eatingDrink ? "auto_drink" : "auto_eat");
        if (mc.options != null && mc.options.keyUse != null) {
            mc.options.keyUse.setDown(true);
            weHoldKeyUse = true;
        }
        if (!player.isUsingItem()) {
            gm.useItem(player, InteractionHand.MAIN_HAND);
        }
    }

    private void finishEating(Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm, boolean consumed) {
        String finishedItem = eatActiveItemId;
        boolean wasDrink = eatingDrink;
        int restoreSlot = eatRestoreSlot;
        isEating = false;
        eatingDrink = false;
        eatTicksElapsed = 0;
        eatRestoreSlot = -1;
        eatActiveItemId = "";
        eatCooldownRemaining = consumed ? eatCooldownTicks : Math.max(10, eatCooldownTicks / 2);

        if (weHoldKeyUse && !shieldBlocking) {
            if (mc.options != null && mc.options.keyUse != null) {
                mc.options.keyUse.setDown(false);
            }
            weHoldKeyUse = false;
        }
        try {
            if (player.isUsingItem()) {
                gm.releaseUsingItem(player);
            }
        } catch (Throwable ignored) {
        }
        if (restoreSlot >= 0 && restoreSlot < 9 && player.getInventory().getSelectedSlot() != restoreSlot) {
            player.getInventory().setSelectedSlot(restoreSlot);
        }

        if (consumed) {
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("itemId", finishedItem);
            recordReflex(wasDrink ? "auto_drink" : "auto_eat", "consumed",
                    (wasDrink ? "Finished drinking " : "Finished eating ") + finishedItem, data, "INFO", false);
        }
    }

    // -------------------------------------------------------------------------
    // Reflex 8: Auto-Torch
    // -------------------------------------------------------------------------

    private void tickAutoTorch(LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm) {
        int fx = Mth.floor(player.getX());
        int fy = Mth.floor(player.getY());
        int fz = Mth.floor(player.getZ());
        scratchPos1.set(fx, fy, fz);
        int blockLight = level.getBrightness(LightLayer.BLOCK, scratchPos1);
        if (blockLight != 0) {
            return;
        }
        scratchPos2.set(fx, fy - 1, fz);
        boolean onSolidFloor = player.onGround()
                && !level.getBlockState(scratchPos2).getCollisionShape(level, scratchPos2).isEmpty()
                && level.getBlockState(scratchPos1).canBeReplaced();
        int torchSlot = findTorchSlot(player, false);
        if (!shouldPlaceTorch(blockLight, torchSlot >= 0, onSolidFloor, player.isInWater(), player.isInLava())) {
            return;
        }

        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        int hotbarSlot = torchSlot;
        if (torchSlot >= 9) {
            if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
                return;
            }
            hotbarSlot = prevSlot;
            gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(torchSlot), hotbarSlot, ContainerInput.SWAP, player);
        }
        inv.setSelectedSlot(hotbarSlot);
        float prevPitch = player.getXRot();
        player.setXRot(85.0f);
        player.xRotO = 85.0f;

        BlockPos below = scratchPos2.immutable();
        Vec3 hitVec = new Vec3(below.getX() + 0.5, below.getY() + 1.0, below.getZ() + 0.5);
        BlockHitResult hit = new BlockHitResult(hitVec, Direction.UP, below, false);
        InteractionResult r = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);

        player.setXRot(prevPitch);
        player.xRotO = prevPitch;
        if (prevSlot != hotbarSlot) {
            inv.setSelectedSlot(prevSlot);
        }
        torchCooldownRemaining = torchCooldownTicks;

        if (r.consumesAction()) {
            addActiveReflex("auto_torch");
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("x", fx);
            data.addProperty("y", fy);
            data.addProperty("z", fz);
            data.addProperty("blockLightBefore", blockLight);
            recordReflex("auto_torch", "placed", "Placed torch at " + fx + ", " + fy + ", " + fz, data, "INFO", false);
        }
    }

    // -------------------------------------------------------------------------
    // AudioDanger integration (EventBusStream push + audio.recent RPC fallback)
    // -------------------------------------------------------------------------

    private void ensureAudioSubscription() {
        if (stopped || eventBusSubscription != null) {
            return;
        }
        Optional<EventBusStream> busOpt = MindContext.get().findService(EventBusStream.class);
        if (busOpt.isEmpty()) {
            return;
        }
        synchronized (subLock) {
            if (stopped || eventBusSubscription != null) {
                return;
            }
            try {
                // AudioSenseEngine emits topic "alert" for every CAT_DANGER / CAT_GUNSHOT sound.
                AutoCloseable sub = busOpt.get().subscribe(Set.of("alert"), this::onMindEvent);
                eventBusSubscription = sub;
                if (stopped) {
                    eventBusSubscription = null;
                    sub.close();
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private void onMindEvent(MindEvent ev) {
        if (ev == null || !enabled || !combatReflex) {
            return;
        }
        String topic = ev.topic();
        if (!"alert".equals(topic) && !"audio".equals(topic)) {
            return;
        }
        JsonObject data = ev.data();
        if (data == null) {
            return;
        }
        String soundId = JsonUtil.getString(data, "soundId", "");
        String category = JsonUtil.getString(data, "category", "");
        if (!isDangerAudioSound(soundId, category)) {
            return;
        }
        double dist = JsonUtil.getDouble(data, "distance", 6.0);
        double bearing = JsonUtil.getDouble(data, "relativeBearingDeg", 0.0);
        long ts = JsonUtil.getLong(data, "ts", System.currentTimeMillis());
        lastAudioDanger = new AudioDangerSignal(ts, soundId.toLowerCase(Locale.ROOT), dist, bearing);
    }

    private void pollAudioDangerFallback() {
        if (eventBusSubscription != null || (tickCounter % 5L) != 0L) {
            return;
        }
        Optional<RpcHandler> rpcOpt = MindContext.get().getRpc("audio.recent");
        if (rpcOpt.isEmpty()) {
            return;
        }
        try {
            JsonObject req = new JsonObject();
            req.addProperty("category", "DANGER");
            req.addProperty("limit", 5);
            if (lastAudioPollTs > 0) {
                req.addProperty("since", lastAudioPollTs);
            }
            JsonObject resp = rpcOpt.get().handle(req);
            if (resp == null || !resp.has("events")) {
                return;
            }
            JsonArray arr = resp.getAsJsonArray("events");
            long now = System.currentTimeMillis();
            for (JsonElement el : arr) {
                if (!el.isJsonObject()) continue;
                JsonObject obj = el.getAsJsonObject();
                long ts = JsonUtil.getLong(obj, "ts", 0L);
                if (ts > lastAudioPollTs) {
                    lastAudioPollTs = ts;
                }
                if (now - ts > AUDIO_DANGER_TTL_MS) continue;
                String soundId = JsonUtil.getString(obj, "soundId", "");
                String cat = JsonUtil.getString(obj, "category", "");
                if (isDangerAudioSound(soundId, cat)) {
                    double dist = JsonUtil.getDouble(obj, "distance", 6.0);
                    double bearing = JsonUtil.getDouble(obj, "relativeBearingDeg", 0.0);
                    lastAudioDanger = new AudioDangerSignal(ts, soundId.toLowerCase(Locale.ROOT), dist, bearing);
                }
            }
        } catch (Throwable ignored) {
        }
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject handleStatusRpc(JsonObject params) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("enabled", enabled);
        out.add("config", configToJson());

        JsonArray activeArr = new JsonArray();
        for (String name : activeReflexNames) activeArr.add(name);
        out.add("activeReflexes", activeArr);

        JsonObject counts = new JsonObject();
        reflexCounts.forEach((k, v) -> counts.addProperty(k, v.get()));
        out.add("counts", counts);

        JsonArray recent = new JsonArray();
        synchronized (recentActions) {
            for (JsonObject entry : recentActions) {
                recent.add(entry.deepCopy());
            }
        }
        out.add("recentActions", recent);

        ThreatInfo threatSnap = lastThreat;
        if (threatSnap != null) {
            out.add("activeThreat", threatSnap.toJson());
        }

        Minecraft mc = getMinecraftSafe();
        if (mc != null && mc.player != null) {
            out.add("player", basePlayerMetrics(mc.player));
        }
        return out;
    }

    private JsonObject handleConfigureRpc(JsonObject params) {
        synchronized (configLock) {
            if (params != null) {
                if (params.has("enabled")) setEnabled(JsonUtil.getBool(params, "enabled", enabled));
                if (params.has("autoEat")) autoEat = JsonUtil.getBool(params, "autoEat", autoEat);
                if (params.has("foodThreshold")) foodThreshold = clamp(JsonUtil.getInt(params, "foodThreshold", foodThreshold), 1, 19);
                if (params.has("healthEatRatio")) healthEatRatio = (float) clampDouble(JsonUtil.getDouble(params, "healthEatRatio", healthEatRatio), 0.1, 1.0);
                if (params.has("thirstThreshold")) thirstThreshold = clamp(JsonUtil.getInt(params, "thirstThreshold", thirstThreshold), 1, 19);
                if (params.has("eatCooldownTicks")) eatCooldownTicks = clamp(JsonUtil.getInt(params, "eatCooldownTicks", eatCooldownTicks), 0, 200);
                if (params.has("allowHarmfulFood")) allowHarmfulFood = JsonUtil.getBool(params, "allowHarmfulFood", allowHarmfulFood);
                if (params.has("autoArmor")) autoArmor = JsonUtil.getBool(params, "autoArmor", autoArmor);
                if (params.has("autoOffhand")) autoOffhand = JsonUtil.getBool(params, "autoOffhand", autoOffhand);
                if (params.has("preferTotem")) preferTotem = JsonUtil.getBool(params, "preferTotem", preferTotem);
                if (params.has("totemHpThreshold")) totemHpThreshold = (float) clampDouble(JsonUtil.getDouble(params, "totemHpThreshold", totemHpThreshold), 1.0, 20.0);
                if (params.has("lavaFireRescue")) lavaFireRescue = JsonUtil.getBool(params, "lavaFireRescue", lavaFireRescue);
                if (params.has("fallSaveMlg")) fallSaveMlg = JsonUtil.getBool(params, "fallSaveMlg", fallSaveMlg);
                if (params.has("elytraSave")) elytraSave = JsonUtil.getBool(params, "elytraSave", elytraSave);
                if (params.has("mlgFallDistance")) mlgFallDistance = clampDouble(JsonUtil.getDouble(params, "mlgFallDistance", mlgFallDistance), 2.5, 20.0);
                if (params.has("suffocationRescue")) suffocationRescue = JsonUtil.getBool(params, "suffocationRescue", suffocationRescue);
                if (params.has("drowningRescue")) drowningRescue = JsonUtil.getBool(params, "drowningRescue", drowningRescue);
                if (params.has("airThreshold")) airThreshold = clamp(JsonUtil.getInt(params, "airThreshold", airThreshold), 10, 280);
                if (params.has("potionReflex")) potionReflex = JsonUtil.getBool(params, "potionReflex", potionReflex);
                if (params.has("combatReflex")) combatReflex = JsonUtil.getBool(params, "combatReflex", combatReflex);
                if (params.has("retreatHpThreshold")) retreatHpThreshold = (float) clampDouble(JsonUtil.getDouble(params, "retreatHpThreshold", retreatHpThreshold), 1.0, 20.0);
                if (params.has("shieldThreatDistance")) shieldThreatDistance = clampDouble(JsonUtil.getDouble(params, "shieldThreatDistance", shieldThreatDistance), 2.0, 24.0);
                if (params.has("autoTorch")) autoTorch = JsonUtil.getBool(params, "autoTorch", autoTorch);
                if (params.has("torchCooldownTicks")) torchCooldownTicks = clamp(JsonUtil.getInt(params, "torchCooldownTicks", torchCooldownTicks), 5, 200);
            }
        }
        JsonObject out = JsonUtil.ok();
        out.addProperty("enabled", enabled);
        out.add("config", configToJson());
        return out;
    }

    private JsonObject handleEatNowRpc(JsonObject params) {
        Minecraft mc = getMinecraftSafe();
        if (mc == null || mc.player == null || mc.gameMode == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
        }
        String type = JsonUtil.getString(params, "type", "food").toLowerCase(Locale.ROOT);
        boolean drink = type.equals("drink");
        if (mc.isSameThread()) {
            return executeEatNowOnClientThread(mc, drink);
        }
        try {
            return java.util.concurrent.CompletableFuture.supplyAsync(
                    () -> executeEatNowOnClientThread(mc, drink), mc
            ).get(2, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Failed to schedule eat_now on client thread: " + e.getMessage());
        }
    }

    private JsonObject executeEatNowOnClientThread(Minecraft mc, boolean drink) {
        LocalPlayer player = mc.player;
        MultiPlayerGameMode gm = mc.gameMode;
        if (player == null || gm == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
        }
        if (player.containerMenu != player.inventoryMenu) {
            return JsonUtil.err("CONTAINER_OPEN", "Cannot swap food while another container menu is open");
        }
        if (isEating) {
            JsonObject o = JsonUtil.ok();
            o.addProperty("started", false);
            o.addProperty("reason", "already_eating");
            o.addProperty("itemId", eatActiveItemId);
            return o;
        }
        int foodLevel = player.getFoodData().getFoodLevel();
        int thirst = readToughAsNailsThirst(player);
        int slot = drink
                ? findBestDrinkSlot(player)
                : findBestFoodSlot(
                        player, foodLevel, player.getHealth(), player.getMaxHealth(),
                        false, player.isInLava() || player.isOnFire(),
                        player.hasEffect(MobEffects.FIRE_RESISTANCE),
                        player.hasEffect(MobEffects.REGENERATION),
                        true, true);
        if (slot < 0) {
            return JsonUtil.err("NO_ITEM", drink ? "No drink item found in inventory" : "No food item found in inventory");
        }
        eatCooldownRemaining = 0;
        beginConsume(mc, player, gm, slot, drink, foodLevel, thirst);
        JsonObject o = JsonUtil.ok();
        o.addProperty("started", isEating);
        o.addProperty("itemId", eatActiveItemId.isEmpty() ? itemIdOf(player.getInventory().getItem(slot)) : eatActiveItemId);
        o.addProperty("foodLevel", foodLevel);
        if (thirst >= 0) {
            o.addProperty("thirst", thirst);
        }
        return o;
    }

    private JsonObject handleEquipBestRpc(JsonObject params) {
        Minecraft mc = getMinecraftSafe();
        if (mc == null || mc.player == null || mc.gameMode == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
        }
        if (mc.isSameThread()) {
            return executeEquipBestOnClientThread(mc);
        }
        try {
            return java.util.concurrent.CompletableFuture.supplyAsync(
                    () -> executeEquipBestOnClientThread(mc), mc
            ).get(2, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Exception e) {
            return JsonUtil.err("TIMEOUT", "Failed to schedule equip_best on client thread: " + e.getMessage());
        }
    }

    private JsonObject executeEquipBestOnClientThread(Minecraft mc) {
        LocalPlayer player = mc.player;
        MultiPlayerGameMode gm = mc.gameMode;
        if (player == null || gm == null) {
            return JsonUtil.err("NOT_IN_WORLD", "Player is not in a world");
        }
        if (player.containerMenu != player.inventoryMenu) {
            return JsonUtil.err("CONTAINER_OPEN", "Cannot equip armor while another container menu is open");
        }
        EquipmentSwapResult armorRes = equipBestArmor(player, gm, true);
        List<String> lockedItems = new ArrayList<>(armorRes.lockedItems);
        List<JsonObject> offRes = optimizeOffhand(player, gm, true, true, lockedItems);
        JsonArray swapped = new JsonArray();
        for (JsonObject s : armorRes.swapped) swapped.add(s);
        for (JsonObject s : offRes) swapped.add(s);

        JsonObject out = JsonUtil.ok();
        out.add("swapped", swapped);
        out.addProperty("swappedCount", swapped.size());
        out.addProperty("armorScoreBefore", round2(armorRes.scoreBefore));
        out.addProperty("armorScoreAfter", round2(armorRes.scoreAfter));
        out.addProperty("skippedLocked", lockedItems.size());
        if (!lockedItems.isEmpty()) {
            JsonArray lockedArr = new JsonArray();
            for (String id : lockedItems) lockedArr.add(id);
            out.add("lockedItems", lockedArr);
        }
        return out;
    }

    private JsonObject configToJson() {
        JsonObject c = new JsonObject();
        c.addProperty("enabled", enabled);
        c.addProperty("autoEat", autoEat);
        c.addProperty("foodThreshold", foodThreshold);
        c.addProperty("healthEatRatio", round2(healthEatRatio));
        c.addProperty("thirstThreshold", thirstThreshold);
        c.addProperty("eatCooldownTicks", eatCooldownTicks);
        c.addProperty("allowHarmfulFood", allowHarmfulFood);
        c.addProperty("autoArmor", autoArmor);
        c.addProperty("autoOffhand", autoOffhand);
        c.addProperty("preferTotem", preferTotem);
        c.addProperty("totemHpThreshold", round2(totemHpThreshold));
        c.addProperty("lavaFireRescue", lavaFireRescue);
        c.addProperty("fallSaveMlg", fallSaveMlg);
        c.addProperty("elytraSave", elytraSave);
        c.addProperty("mlgFallDistance", round2(mlgFallDistance));
        c.addProperty("suffocationRescue", suffocationRescue);
        c.addProperty("drowningRescue", drowningRescue);
        c.addProperty("airThreshold", airThreshold);
        c.addProperty("potionReflex", potionReflex);
        c.addProperty("combatReflex", combatReflex);
        c.addProperty("retreatHpThreshold", round2(retreatHpThreshold));
        c.addProperty("shieldThreatDistance", round2(shieldThreatDistance));
        c.addProperty("autoTorch", autoTorch);
        c.addProperty("torchCooldownTicks", torchCooldownTicks);
        return c;
    }

    // -------------------------------------------------------------------------
    // World / Inventory inspection helpers (zero-GC hot paths)
    // -------------------------------------------------------------------------

    private int findBestFoodSlot(
            LocalPlayer player, int foodLevel, float health, float maxHealth,
            boolean danger, boolean inLavaOrFire, boolean hasFireRes, boolean hasRegen,
            boolean allowHarmful, boolean forceEat
    ) {
        Inventory inv = player.getInventory();
        int bestSlot = -1;
        double bestScore = -1e9;
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            FoodProperties food = st.get(DataComponents.FOOD);
            if (food == null) continue;
            if (foodLevel >= 20 && !food.canAlwaysEat()) continue;
            if (isAgeLocked(player, st)) continue;
            ItemMeta meta = itemMetaOf(st);
            if (meta.harmfulFood && !allowHarmful) continue;
            double score = forceEat
                    ? chooseBestFoodScore(meta.id, food.nutrition(), food.saturation(), meta.harmfulFood, health < maxHealth * 0.5f)
                    : chooseBestFoodScore(meta.id, food.nutrition(), food.saturation(), meta.harmfulFood,
                            health, maxHealth, foodLevel, danger, inLavaOrFire, hasFireRes, hasRegen);
            if (i < 9) {
                score += 1.5; // slight preference for already-on-hotbar food
            }
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        return bestSlot;
    }

    private int findBestDrinkSlot(LocalPlayer player) {
        Inventory inv = player.getInventory();
        int bestHotbar = -1;
        int bestMain = -1;
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            ItemMeta meta = itemMetaOf(st);
            boolean isDrink = meta.drinkItem;
            if (!isDrink && meta.drinkPotion) {
                PotionContents pc = st.get(DataComponents.POTION_CONTENTS);
                if (pc != null && pc.potion().isPresent()) {
                    String pName = pc.potion().get().getRegisteredName();
                    isDrink = containsIgnoreCase(pName, "water") && !containsIgnoreCase(pName, "breathing");
                }
            }
            if (!isDrink || isAgeLocked(player, st)) continue;
            if (i < 9) {
                if (bestHotbar < 0) bestHotbar = i;
            } else if (bestMain < 0) {
                bestMain = i;
            }
        }
        return bestHotbar >= 0 ? bestHotbar : bestMain;
    }

    private int findBestPotionSlotForRole(LocalPlayer player, PotionRole wanted) {
        Inventory inv = player.getInventory();
        int bestSplash = -1;
        int bestDrink = -1;
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            ItemMeta meta = itemMetaOf(st);
            if (!meta.splashPotion && !meta.drinkPotion && !meta.milkBucket) continue;
            if (resolveStackPotionRole(st, meta) != wanted) continue;
            if (isAgeLocked(player, st)) continue;
            if (meta.splashPotion) {
                if (bestSplash < 0 || (i < 9 && bestSplash >= 9)) {
                    bestSplash = i;
                }
            } else if (bestDrink < 0 || (i < 9 && bestDrink >= 9)) {
                bestDrink = i;
            }
        }
        return bestSplash >= 0 ? bestSplash : bestDrink;
    }

    private PotionRole resolveStackPotionRole(ItemStack stack, ItemMeta meta) {
        if (meta.milkBucket) {
            return PotionRole.MILK_CURE;
        }
        PotionContents pc = stack.get(DataComponents.POTION_CONTENTS);
        if (pc == null) {
            return PotionRole.NONE;
        }
        if (pc.potion().isPresent()) {
            Holder<Potion> holder = pc.potion().get();
            Potion potion = holder.value();
            PotionRole cached = POTION_ROLE_CACHE.get(potion);
            if (cached == null) {
                cached = classifyPotionRole(meta.id, holder.getRegisteredName());
                if (POTION_ROLE_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
                    POTION_ROLE_CACHE.putIfAbsent(potion, cached);
                }
            }
            if (cached != PotionRole.NONE) {
                return cached;
            }
        }
        List<MobEffectInstance> custom = pc.customEffects();
        if (custom != null && !custom.isEmpty()) {
            for (int i = 0, n = custom.size(); i < n; i++) {
                Holder<MobEffect> eff = custom.get(i).getEffect();
                if (eff == MobEffects.FIRE_RESISTANCE) return PotionRole.FIRE_RESISTANCE;
                if (eff == MobEffects.INSTANT_HEALTH) return PotionRole.INSTANT_HEALTH;
                if (eff == MobEffects.REGENERATION) return PotionRole.REGENERATION;
                if (eff == MobEffects.WATER_BREATHING) return PotionRole.WATER_BREATHING;
                if (eff == MobEffects.SLOW_FALLING) return PotionRole.SLOW_FALLING;
            }
        }
        return PotionRole.NONE;
    }

    private int findFastestHotbarToolFor(LocalPlayer player, BlockState state) {
        Inventory inv = player.getInventory();
        int bestSlot = inv.getSelectedSlot();
        float bestSpeed = -1.0f;
        for (int i = 0; i < 9; i++) {
            ItemStack st = inv.getItem(i);
            if (isAgeLocked(player, st)) continue;
            float speed = st.isEmpty() ? 1.0f : st.getDestroySpeed(state);
            if (speed > bestSpeed) {
                bestSpeed = speed;
                bestSlot = i;
            }
        }
        return bestSlot;
    }

    private int findTorchSlot(LocalPlayer player, boolean hotbarOnly) {
        Inventory inv = player.getInventory();
        int limit = hotbarOnly ? 9 : 36;
        for (int i = 0; i < limit; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && itemMetaOf(st).torchItem && !isAgeLocked(player, st)) {
                return i;
            }
        }
        return -1;
    }

    private int findOffhandCandidate(LocalPlayer player, boolean wantTotem, List<String> lockedItems) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            if (wantTotem ? isTotemStack(st) : isShieldStack(st)) {
                if (isAgeLocked(player, st)) {
                    if (lockedItems != null) {
                        String lockedId = itemIdOf(st);
                        if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) {
                            lockedItems.add(lockedId);
                        }
                    }
                    continue;
                }
                return i;
            }
        }
        return -1;
    }

    private int findItemSlotPreferHotbar(LocalPlayer player, String targetId, boolean checkAgeLock) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) continue;
            if (itemIdOf(st).equals(targetId) && (!checkAgeLock || !isAgeLocked(player, st))) {
                return i;
            }
        }
        return -1;
    }

    private int findHotbarItemById(LocalPlayer player, String targetId) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 9; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && itemIdOf(st).equals(targetId)) {
                return i;
            }
        }
        return -1;
    }

    private double scoreArmorStack(ItemStack stack, EquipmentSlot slot) {
        if (stack == null || stack.isEmpty()) {
            return 0.0;
        }
        double armor = 0.0;
        double toughness = 0.0;
        ItemAttributeModifiers mods = stack.get(DataComponents.ATTRIBUTE_MODIFIERS);
        if (mods != null) {
            armor = mods.compute(Attributes.ARMOR, 0.0, slot);
            toughness = mods.compute(Attributes.ARMOR_TOUGHNESS, 0.0, slot);
        }
        if (armor <= 0.0) {
            armor = estimateArmorFromId(itemIdOf(stack), slot.getName());
        }
        int protLevels = computeProtectionLevels(stack, slot);
        return computeArmorScore(armor, toughness, protLevels, durabilityRatio(stack));
    }

    private int computeProtectionLevels(ItemStack stack, EquipmentSlot slot) {
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return 0;
        }
        int total = 0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            int cls = classifyEnchantment(entry.getKey());
            int lvl = entry.getIntValue();
            if ((cls & ENCH_PROTECTION) != 0) {
                total += lvl * 2;
            } else if ((cls & ENCH_SPECIAL_PROT) != 0) {
                total += lvl;
            } else if (slot == EquipmentSlot.FEET && (cls & ENCH_FEATHER_FALLING) != 0) {
                total += lvl;
            }
        }
        return total;
    }

    private int computeFeatherFallingLevel(LocalPlayer player) {
        ItemStack boots = player.getItemBySlot(EquipmentSlot.FEET);
        if (boots == null || boots.isEmpty()) {
            return 0;
        }
        ItemEnchantments ench = boots.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return 0;
        }
        int maxFf = 0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            if ((classifyEnchantment(entry.getKey()) & ENCH_FEATHER_FALLING) != 0) {
                maxFf = Math.max(maxFf, entry.getIntValue());
            }
        }
        return maxFf;
    }

    private int computeGeneralProtectionLevels(LocalPlayer player) {
        int total = 0;
        for (int s = 0; s < ARMOR_SLOTS.length; s++) {
            ItemStack st = player.getItemBySlot(ARMOR_SLOTS[s]);
            if (st == null || st.isEmpty()) continue;
            ItemEnchantments ench = st.get(DataComponents.ENCHANTMENTS);
            if (ench == null || ench.isEmpty()) continue;
            for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
                if ((classifyEnchantment(entry.getKey()) & ENCH_PROTECTION) != 0) {
                    total += entry.getIntValue();
                }
            }
        }
        return total;
    }

    private boolean hasEnchantmentFlag(ItemStack stack, int flag) {
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null || ench.isEmpty()) {
            return false;
        }
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            if ((classifyEnchantment(entry.getKey()) & flag) != 0) {
                return true;
            }
        }
        return false;
    }

    private static int classifyEnchantment(Holder<Enchantment> holder) {
        Integer cached = ENCHANT_CLASS_CACHE.get(holder);
        if (cached != null) {
            return cached;
        }
        String name = holder.getRegisteredName();
        int mask = 0;
        if (endsWithIgnoreCase(name, ":protection") || equalsIgnoreCaseAscii(name, "minecraft:protection")) {
            mask |= ENCH_PROTECTION;
        }
        if (containsIgnoreCase(name, "blast_protection")
                || containsIgnoreCase(name, "fire_protection")
                || containsIgnoreCase(name, "projectile_protection")) {
            mask |= ENCH_SPECIAL_PROT;
        }
        if (containsIgnoreCase(name, "feather_falling")) {
            mask |= ENCH_FEATHER_FALLING;
        }
        if (containsIgnoreCase(name, "binding_curse")) {
            mask |= ENCH_BINDING_CURSE;
        }
        if (ENCHANT_CLASS_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
            ENCHANT_CLASS_CACHE.putIfAbsent(holder, mask);
        }
        return mask;
    }

    /**
     * Zero-alloc single downward ground probe updating {@code scratchGroundPos},
     * {@code lastProbedGroundDist}, {@code lastProbedLandingMitigation}, and
     * {@code lastProbedGroundValid}.
     */
    private double probeGroundBelow(LocalPlayer player, ClientLevel level, int maxDepth) {
        int bx = Mth.floor(player.getX());
        int by = Mth.floor(player.getY());
        int bz = Mth.floor(player.getZ());
        double feetY = player.getY();
        lastProbedGroundValid = false;
        lastProbedGroundDist = -1.0;
        lastProbedLandingMitigation = 1.0;

        for (int dy = 0; dy <= maxDepth; dy++) {
            int y = by - dy;
            scratchPos1.set(bx, y, bz);
            if (!level.isLoaded(scratchPos1)) {
                return -1.0;
            }
            FluidState fs = level.getFluidState(scratchPos1);
            if (fs.is(FluidTags.WATER)) {
                lastProbedLandingMitigation = 0.0;
                lastProbedGroundDist = Math.max(0.0, feetY - (y + 1.0));
                return lastProbedGroundDist;
            }
            BlockState st = level.getBlockState(scratchPos1);
            double mitigation = landingMitigationOf(st.getBlock());
            if (mitigation == 0.0) {
                lastProbedLandingMitigation = 0.0;
                lastProbedGroundDist = Math.max(0.0, feetY - (y + 1.0));
                return lastProbedGroundDist;
            }
            if (!st.getCollisionShape(level, scratchPos1).isEmpty()) {
                scratchGroundPos.set(bx, y, bz);
                lastProbedGroundValid = true;
                lastProbedLandingMitigation = mitigation;
                lastProbedGroundDist = Math.max(0.0, feetY - (y + 1.0));
                return lastProbedGroundDist;
            }
        }
        return -1.0;
    }

    private boolean findSuffocationExitInto(
            ClientLevel level, int fx, int feetY, int fz, BlockPos.MutableBlockPos out
    ) {
        for (int i = 0; i < 4; i++) {
            int nx = fx + CARDINAL_DX[i];
            int nz = fz + CARDINAL_DZ[i];
            scratchPos1.set(nx, feetY, nz);
            if (!level.isLoaded(scratchPos1)) continue;
            if (!level.getBlockState(scratchPos1).getCollisionShape(level, scratchPos1).isEmpty()) continue;
            if (level.getFluidState(scratchPos1).is(FluidTags.LAVA) || isFireBlock(level, scratchPos1)) continue;
            scratchPos3.set(nx, feetY + 1, nz);
            if (!level.isLoaded(scratchPos3)) continue;
            BlockState headSt = level.getBlockState(scratchPos3);
            if (!headSt.getCollisionShape(level, scratchPos3).isEmpty()) continue;
            if (headSt.isSuffocating(level, scratchPos3) || headSt.is(BlockTags.CAUSES_SUFFOCATION)) continue;
            if (level.getFluidState(scratchPos3).is(FluidTags.LAVA) || isFireBlock(level, scratchPos3)) continue;
            out.set(nx, feetY, nz);
            return true;
        }
        return false;
    }

    private boolean findSuffocatingBlockInto(
            ClientLevel level, int fx, int eyeY, int fz, BlockPos.MutableBlockPos out
    ) {
        out.set(fx, eyeY, fz);
        if (level.isLoaded(out)) {
            BlockState st = level.getBlockState(out);
            if ((st.isSuffocating(level, out) || st.is(BlockTags.CAUSES_SUFFOCATION)
                    || !st.getCollisionShape(level, out).isEmpty())
                    && st.getDestroySpeed(level, out) >= 0.0f) {
                return true;
            }
        }
        for (int i = 0; i < 4; i++) {
            out.set(fx + CARDINAL_DX[i], eyeY, fz + CARDINAL_DZ[i]);
            if (!level.isLoaded(out)) continue;
            BlockState st = level.getBlockState(out);
            if ((st.isSuffocating(level, out) || st.is(BlockTags.CAUSES_SUFFOCATION))
                    && st.getDestroySpeed(level, out) >= 0.0f) {
                return true;
            }
        }
        return false;
    }

    private boolean findNearestWaterBlockInto(
            LocalPlayer player, ClientLevel level, int rx, int ry, BlockPos.MutableBlockPos out
    ) {
        int ox = Mth.floor(player.getX());
        int oy = Mth.floor(player.getY());
        int oz = Mth.floor(player.getZ());
        int bestDistSq = Integer.MAX_VALUE;
        boolean found = false;
        for (int dx = -rx; dx <= rx; dx++) {
            int dxSq = dx * dx;
            if (dxSq >= bestDistSq) continue;
            for (int dz = -rx; dz <= rx; dz++) {
                int horizSq = dxSq + dz * dz;
                if (horizSq >= bestDistSq) continue;
                for (int dy = -ry; dy <= ry; dy++) {
                    int distSq = horizSq + dy * dy;
                    if (distSq >= bestDistSq) continue;
                    scratchPos1.set(ox + dx, oy + dy, oz + dz);
                    if (!level.isLoaded(scratchPos1)) continue;
                    if (!level.getFluidState(scratchPos1).is(FluidTags.WATER)) continue;
                    bestDistSq = distSq;
                    out.set(ox + dx, oy + dy, oz + dz);
                    found = true;
                }
            }
        }
        return found;
    }

    private boolean findNearestSafeSolidBlockInto(
            LocalPlayer player, ClientLevel level, int rx, int ry, BlockPos.MutableBlockPos out
    ) {
        int ox = Mth.floor(player.getX());
        int oy = Mth.floor(player.getY());
        int oz = Mth.floor(player.getZ());
        int bestDistSq = Integer.MAX_VALUE;
        boolean found = false;
        for (int dx = -rx; dx <= rx; dx++) {
            int dxSq = dx * dx;
            if (dxSq >= bestDistSq) continue;
            for (int dz = -rx; dz <= rx; dz++) {
                int horizSq = dxSq + dz * dz;
                if (horizSq >= bestDistSq) continue;
                for (int dy = -1; dy <= ry; dy++) {
                    int feetDy = dy + 1;
                    int distSq = horizSq + feetDy * feetDy;
                    if (distSq >= bestDistSq) continue;
                    int fx = ox + dx;
                    int floorY = oy + dy;
                    int fz = oz + dz;
                    scratchPos1.set(fx, floorY, fz);
                    if (!level.isLoaded(scratchPos1)) continue;
                    if (level.getBlockState(scratchPos1).getCollisionShape(level, scratchPos1).isEmpty()) continue;
                    if (level.getFluidState(scratchPos1).is(FluidTags.LAVA)) continue;
                    scratchPos2.set(fx, floorY + 1, fz);
                    scratchPos3.set(fx, floorY + 2, fz);
                    if (!level.getBlockState(scratchPos2).getCollisionShape(level, scratchPos2).isEmpty()) continue;
                    if (!level.getBlockState(scratchPos3).getCollisionShape(level, scratchPos3).isEmpty()) continue;
                    if (level.getFluidState(scratchPos2).is(FluidTags.LAVA) || level.getFluidState(scratchPos3).is(FluidTags.LAVA)) continue;
                    if (isFireBlock(level, scratchPos2) || isFireBlock(level, scratchPos3)) continue;
                    bestDistSq = distSq;
                    out.set(fx, floorY + 1, fz);
                    found = true;
                }
            }
        }
        return found;
    }

    private boolean findOpenWaterColumnInto(
            LocalPlayer player, ClientLevel level, int radius, BlockPos.MutableBlockPos out
    ) {
        int ox = Mth.floor(player.getX());
        int oy = Mth.floor(player.getY());
        int oz = Mth.floor(player.getZ());
        int bestDistSq = Integer.MAX_VALUE;
        boolean found = false;
        for (int dx = -radius; dx <= radius; dx++) {
            int dxSq = dx * dx;
            if (dxSq >= bestDistSq) continue;
            for (int dz = -radius; dz <= radius; dz++) {
                if (dx == 0 && dz == 0) continue;
                int distSq = dxSq + dz * dz;
                if (distSq >= bestDistSq) continue;
                int cx = ox + dx;
                int cz = oz + dz;
                scratchPos2.set(cx, oy, cz);
                if (!level.isLoaded(scratchPos2)) continue;
                boolean openUp = true;
                for (int up = 1; up <= 4; up++) {
                    scratchPos3.set(cx, oy + up, cz);
                    if (!level.isLoaded(scratchPos3)) {
                        openUp = false;
                        break;
                    }
                    if (!level.getBlockState(scratchPos3).getCollisionShape(level, scratchPos3).isEmpty()) {
                        openUp = false;
                        break;
                    }
                }
                if (openUp) {
                    bestDistSq = distSq;
                    out.set(cx, oy, cz);
                    found = true;
                }
            }
        }
        return found;
    }

    // -------------------------------------------------------------------------
    // Soft reflection via MethodHandle: Tough As Nails thirst & OalgoCraft AgeLock
    // -------------------------------------------------------------------------

    private static int readToughAsNailsThirst(LocalPlayer player) {
        ensureTanReflection();
        MethodHandle getThirst = tanGetThirstHandle;
        if (getThirst == null) {
            return -1;
        }
        try {
            Object thirstObj = getThirst.invokeExact((Player) player);
            if (thirstObj == null) return -1;
            MethodHandle intH = tanThirstValueIntHandle;
            if (intH != null) {
                return (int) intH.invokeExact(thirstObj);
            }
            MethodHandle objH = tanThirstValueObjHandle;
            if (objH != null) {
                Object val = objH.invokeExact(thirstObj);
                return val instanceof Number n ? n.intValue() : -1;
            }
            return -1;
        } catch (Throwable t) {
            return -1;
        }
    }

    private static int readToughAsNailsMaxThirst(LocalPlayer player) {
        ensureTanReflection();
        MethodHandle getThirst = tanGetThirstHandle;
        if (getThirst == null) {
            return 20;
        }
        try {
            Object thirstObj = getThirst.invokeExact((Player) player);
            if (thirstObj == null) return 20;
            MethodHandle intH = tanMaxThirstIntHandle;
            if (intH != null) {
                return (int) intH.invokeExact(thirstObj);
            }
            MethodHandle objH = tanMaxThirstObjHandle;
            if (objH != null) {
                Object val = objH.invokeExact(thirstObj);
                return val instanceof Number n ? n.intValue() : 20;
            }
            return 20;
        } catch (Throwable t) {
            return 20;
        }
    }

    private static boolean isAgeLocked(LocalPlayer player, ItemStack stack) {
        if (player == null || stack == null || stack.isEmpty()) {
            return false;
        }
        ensureAgeLockReflection();
        MethodHandle handle = ageLockIsLockedHandle;
        if (handle == null) {
            return false;
        }
        try {
            return (boolean) handle.invokeExact((Player) player, stack);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void ensureAgeLockReflection() {
        if (ageLockProbed) {
            return;
        }
        ageLockProbed = true;
        try {
            Class<?> cls = Class.forName("com.oalgocraft.core.rules.AgeLock");
            Method m = cls.getMethod("isLocked", Player.class, ItemStack.class);
            ageLockIsLockedHandle = MethodHandles.publicLookup().unreflect(m)
                    .asType(MethodType.methodType(boolean.class, Player.class, ItemStack.class));
            LOG.info("[oalgomind.survival] Hooked OalgoCraft AgeLock API softly via MethodHandle");
        } catch (Throwable ignored) {
            // Mod not present — expected outside OalgoCraft modpack
        }
    }

    private static void ensureTanReflection() {
        if (tanProbed) {
            return;
        }
        tanProbed = true;
        try {
            Class<?> helper = Class.forName("toughasnails.api.thirst.ThirstHelper");
            Method getThirst = helper.getMethod("getThirst", Player.class);
            Class<?> thirstCls = getThirst.getReturnType();
            Method getVal = findNoArgMethod(thirstCls, "getThirst", "getHydration");
            Method getMax = findNoArgMethod(thirstCls, "getMaxThirst");
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            tanGetThirstHandle = lookup.unreflect(getThirst)
                    .asType(MethodType.methodType(Object.class, Player.class));
            if (getVal != null) {
                MethodHandle h = lookup.unreflect(getVal);
                if (getVal.getReturnType() == int.class) {
                    tanThirstValueIntHandle = h.asType(MethodType.methodType(int.class, Object.class));
                } else {
                    tanThirstValueObjHandle = h.asType(MethodType.methodType(Object.class, Object.class));
                }
            }
            if (getMax != null) {
                MethodHandle h = lookup.unreflect(getMax);
                if (getMax.getReturnType() == int.class) {
                    tanMaxThirstIntHandle = h.asType(MethodType.methodType(int.class, Object.class));
                } else {
                    tanMaxThirstObjHandle = h.asType(MethodType.methodType(Object.class, Object.class));
                }
            }
            LOG.info("[oalgomind.survival] Hooked Tough As Nails thirst API softly via MethodHandle");
        } catch (Throwable ignored) {
            // Mod not present — expected when running without TAN
        }
    }

    private static Method findNoArgMethod(Class<?> cls, String... names) {
        for (String name : names) {
            try {
                return cls.getMethod(name);
            } catch (NoSuchMethodException ignored) {
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // Movement, Aim, Cleanup & Event recording helpers
    // -------------------------------------------------------------------------

    private boolean isFastThrottled(int slot) {
        return (tickCounter - fastThrottleTicks[slot]) < EVENT_THROTTLE_TICKS;
    }

    private void markFastThrottle(int slot) {
        fastThrottleTicks[slot] = tickCounter;
    }

    private void setMovementOverride(
            boolean forward, boolean backward, boolean left, boolean right,
            boolean jump, boolean sneak, boolean sprint
    ) {
        this.movementOverrideActive = true;
        this.ovForward = forward;
        this.ovBackward = backward;
        this.ovLeft = left;
        this.ovRight = right;
        this.ovJump = jump;
        this.ovSneak = sneak;
        this.ovSprint = sprint;
    }

    private void clearMovementOverride() {
        this.movementOverrideActive = false;
        this.ovForward = false;
        this.ovBackward = false;
        this.ovLeft = false;
        this.ovRight = false;
        this.ovJump = false;
        this.ovSneak = false;
        this.ovSprint = false;
    }

    private void releaseAllControls(Minecraft mc) {
        clearMovementOverride();
        drowningActive = false;
        elytraRescueActive = false;
        shieldBlocking = false;
        shieldHoldTicks = 0;
        isEating = false;
        eatingDrink = false;
        eatTicksElapsed = 0;
        eatRestoreSlot = -1;
        eatActiveItemId = "";
        if (mc != null && mc.gameMode != null) {
            if (suffocationDigPos != null || drowningDigPos != null) {
                try {
                    mc.gameMode.stopDestroyBlock();
                } catch (Throwable ignored) {
                }
            }
        }
        suffocationDigPos = null;
        suffocationRestoreSlot = -1;
        drowningDigPos = null;
        if (weHoldKeyUse) {
            try {
                if (mc != null && mc.options != null && mc.options.keyUse != null) {
                    mc.options.keyUse.setDown(false);
                }
            } catch (Throwable ignored) {
            }
            weHoldKeyUse = false;
        }
        try {
            if (mc != null && mc.player != null && mc.gameMode != null && mc.player.isUsingItem()) {
                mc.gameMode.releaseUsingItem(mc.player);
            }
        } catch (Throwable ignored) {
        }
    }

    private void recordReflex(
            String reflex, String action, String message, JsonObject extra, String severity, boolean throttle
    ) {
        long nowTick = tickCounter;
        if (throttle) {
            String key = reflex + ":" + action;
            Long prev = lastEventTick.get(key);
            if (prev != null && (nowTick - prev) < EVENT_THROTTLE_TICKS) {
                return;
            }
            lastEventTick.put(key, nowTick);
        }
        reflexCounts.computeIfAbsent(reflex, k -> new AtomicLong()).incrementAndGet();

        JsonObject payload = extra != null ? extra.deepCopy() : new JsonObject();
        payload.addProperty("reflex", reflex);
        payload.addProperty("action", action);
        payload.addProperty("message", message);
        payload.addProperty("ts", System.currentTimeMillis());

        synchronized (recentActions) {
            if (recentActions.size() >= RECENT_ACTIONS_LIMIT) {
                recentActions.removeFirst();
            }
            recentActions.addLast(payload.deepCopy());
        }
        MindContext.get().publish("survival", severity, payload);
    }

    private JsonObject basePlayerMetrics(LocalPlayer player) {
        JsonObject o = new JsonObject();
        o.addProperty("health", round2(player.getHealth()));
        o.addProperty("maxHealth", round2(player.getMaxHealth()));
        o.addProperty("foodLevel", player.getFoodData().getFoodLevel());
        o.addProperty("saturation", round2(player.getFoodData().getSaturationLevel()));
        o.addProperty("airSupply", player.getAirSupply());
        o.addProperty("fallDistance", round2(player.fallDistance));
        o.addProperty("isOnFire", player.isOnFire());
        o.addProperty("isInLava", player.isInLava());
        o.addProperty("isInWater", player.isInWater());
        o.addProperty("x", round2(player.getX()));
        o.addProperty("y", round2(player.getY()));
        o.addProperty("z", round2(player.getZ()));
        int thirst = readToughAsNailsThirst(player);
        if (thirst >= 0) {
            o.addProperty("thirst", thirst);
        }
        return o;
    }

    private JsonObject buildFallJson(double fallDist, double distToGround, String method) {
        JsonObject o = new JsonObject();
        o.addProperty("fallDistance", round2(fallDist));
        o.addProperty("distanceToGround", round2(distToGround));
        o.addProperty("method", method);
        return o;
    }

    private static void steerYawToward(LocalPlayer player, float targetYaw, float maxStepDeg) {
        float diff = wrapAngleDeg(targetYaw - player.getYRot());
        float step = Math.max(-maxStepDeg, Math.min(maxStepDeg, diff));
        float next = player.getYRot() + step;
        player.setYRot(next);
        player.yRotO = next;
    }

    private static void aimInstantCoords(LocalPlayer player, double tx, double ty, double tz) {
        double dx = tx - player.getX();
        double dy = ty - player.getEyeY();
        double dz = tz - player.getZ();
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = yawToDirectionDeg(dx, dz);
        float pitch = (float) (-Math.toDegrees(Math.atan2(dy, Math.max(0.001, horiz))));
        player.setYRot(yaw);
        player.yRotO = yaw;
        float clampedPitch = Math.max(-90.0f, Math.min(90.0f, pitch));
        player.setXRot(clampedPitch);
        player.xRotO = clampedPitch;
    }

    private static float moveToward(float current, float target, float maxStep) {
        float diff = target - current;
        if (Math.abs(diff) <= maxStep) {
            return target;
        }
        return current + Math.copySign(maxStep, diff);
    }

    private static boolean isNetherDimension(ClientLevel level) {
        if (level == null || level.dimension() == null) {
            return false;
        }
        if (level.dimension() == Level.NETHER) {
            return true;
        }
        Identifier id = level.dimension().identifier();
        return "the_nether".equals(id.getPath()) && "minecraft".equals(id.getNamespace());
    }

    private static boolean isFireBlock(ClientLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        if (state.is(BlockTags.FIRE)) {
            return true;
        }
        Block block = state.getBlock();
        Boolean cached = BLOCK_FIRE_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        String id = BuiltInRegistries.BLOCK.getKey(block).toString();
        boolean fire = containsIgnoreCase(id, "fire") && !containsIgnoreCase(id, "campfire");
        if (BLOCK_FIRE_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
            BLOCK_FIRE_CACHE.putIfAbsent(block, fire);
        }
        return fire;
    }

    private static double landingMitigationOf(Block block) {
        Double cached = LANDING_MITIGATION_CACHE.get(block);
        if (cached != null) {
            return cached;
        }
        double factor = landingBlockMitigationFactor(BuiltInRegistries.BLOCK.getKey(block).toString());
        if (LANDING_MITIGATION_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
            LANDING_MITIGATION_CACHE.putIfAbsent(block, factor);
        }
        return factor;
    }

    private static boolean canAlwaysEat(ItemStack stack) {
        FoodProperties fp = stack.get(DataComponents.FOOD);
        return fp != null && fp.canAlwaysEat();
    }

    private static boolean isTotemStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        return stack.get(DataComponents.DEATH_PROTECTION) != null || itemMetaOf(stack).totem;
    }

    private static boolean isShieldStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        return stack.get(DataComponents.BLOCKS_ATTACKS) != null || itemMetaOf(stack).shield;
    }

    private static ItemMeta itemMetaOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ItemMeta.EMPTY;
        }
        Item item = stack.getItem();
        ItemMeta cached = ITEM_META_CACHE.get(item);
        if (cached != null) {
            return cached;
        }
        String id = BuiltInRegistries.ITEM.getKey(item).toString();
        ItemMeta meta = ItemMeta.fromId(id);
        if (ITEM_META_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
            ITEM_META_CACHE.putIfAbsent(item, meta);
        }
        return meta;
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return "";
        return itemMetaOf(stack).id;
    }

    private static String entityTypeId(Entity entity) {
        if (entity == null) return "";
        EntityType<?> type = entity.getType();
        String cached = ENTITY_TYPE_ID_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        String id = BuiltInRegistries.ENTITY_TYPE.getKey(type).toString();
        if (ENTITY_TYPE_ID_CACHE.size() < MAX_REGISTRY_CACHE_ENTRIES) {
            ENTITY_TYPE_ID_CACHE.putIfAbsent(type, id);
        }
        return id;
    }

    private static double durabilityRatio(ItemStack stack) {
        if (stack == null || stack.isEmpty() || !stack.isDamageableItem()) {
            return 1.0;
        }
        int max = stack.getMaxDamage();
        if (max <= 0) return 1.0;
        return Math.max(0.0, (double) (max - stack.getDamageValue()) / (double) max);
    }

    public static int toInventoryMenuSlot(int playerInvIndex) {
        // Player inventory 0..8 (hotbar) maps to InventoryMenu 36..44; 9..35 maps 1:1; 40 (offhand) maps to 45
        if (playerInvIndex == 40) {
            return INVENTORY_OFFHAND_MENU_SLOT;
        }
        return playerInvIndex < 9 ? 36 + playerInvIndex : playerInvIndex;
    }

    public static int armorMenuSlotForName(String slotName) {
        if (slotName == null || slotName.isEmpty()) {
            return -1;
        }
        if (equalsIgnoreCaseAscii(slotName, "head") || equalsIgnoreCaseAscii(slotName, "helmet")) {
            return INVENTORY_ARMOR_MENU_SLOT_HEAD;
        }
        if (equalsIgnoreCaseAscii(slotName, "chest") || equalsIgnoreCaseAscii(slotName, "chestplate")) {
            return INVENTORY_ARMOR_MENU_SLOT_CHEST;
        }
        if (equalsIgnoreCaseAscii(slotName, "legs") || equalsIgnoreCaseAscii(slotName, "leggings")) {
            return INVENTORY_ARMOR_MENU_SLOT_LEGS;
        }
        if (equalsIgnoreCaseAscii(slotName, "feet") || equalsIgnoreCaseAscii(slotName, "boots")) {
            return INVENTORY_ARMOR_MENU_SLOT_FEET;
        }
        if (equalsIgnoreCaseAscii(slotName, "offhand") || equalsIgnoreCaseAscii(slotName, "shield")) {
            return INVENTORY_OFFHAND_MENU_SLOT;
        }
        return -1;
    }

    private static int firstNonNegative(int a, int b, int c, int d, int e) {
        if (a >= 0) return a;
        if (b >= 0) return b;
        if (c >= 0) return c;
        if (d >= 0) return d;
        return e;
    }

    private static MethodHandle resolveMoveVectorSetter() {
        try {
            Field f = ClientInput.class.getDeclaredField("moveVector");
            f.setAccessible(true);
            return MethodHandles.lookup().unreflectSetter(f);
        } catch (Throwable t) {
            return null;
        }
    }

    private static void setMoveVector(ClientInput input, Vec2 vec) {
        MethodHandle setter = MOVE_VECTOR_SETTER;
        if (setter == null) {
            return;
        }
        try {
            setter.invokeExact(input, vec);
        } catch (Throwable ignored) {
        }
    }

    private static Minecraft getMinecraftSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static int clamp(int v, int min, int max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double clampDouble(double v, double min, double max) {
        return Math.max(min, Math.min(max, v));
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    // -------------------------------------------------------------------------
    // Lazy LUT holder & Internal records
    // -------------------------------------------------------------------------

    private static final class InputLutHolder {
        static final Input[] INPUT_LUT = buildInputLut();
        static final Vec2[] MOVE_VEC_LUT = buildMoveVecLut();

        private static Input[] buildInputLut() {
            Input[] lut = new Input[128];
            for (int m = 0; m < 128; m++) {
                lut[m] = new Input(
                        (m & 1) != 0,
                        (m & 2) != 0,
                        (m & 4) != 0,
                        (m & 8) != 0,
                        (m & 16) != 0,
                        (m & 32) != 0,
                        (m & 64) != 0
                );
            }
            return lut;
        }

        private static Vec2[] buildMoveVecLut() {
            Vec2[] lut = new Vec2[9];
            for (int l = -1; l <= 1; l++) {
                for (int f = -1; f <= 1; f++) {
                    lut[(l + 1) * 3 + (f + 1)] = new Vec2((float) l, (float) f).normalized();
                }
            }
            return lut;
        }
    }

    private static final class ItemMeta {
        static final ItemMeta EMPTY = new ItemMeta("", false, false, false, false, false, false, false, false, false, false, false, -1);

        final String id;
        final boolean harmfulFood;
        final boolean drinkItem;
        final boolean torchItem;
        final boolean goldenApple;
        final boolean enchantedGoldenApple;
        final boolean totem;
        final boolean shield;
        final boolean elytra;
        final boolean milkBucket;
        final boolean splashPotion;
        final boolean drinkPotion;
        final int mlgPriority;

        private ItemMeta(
                String id, boolean harmfulFood, boolean drinkItem, boolean torchItem,
                boolean goldenApple, boolean enchantedGoldenApple, boolean totem, boolean shield,
                boolean elytra, boolean milkBucket, boolean splashPotion, boolean drinkPotion,
                int mlgPriority
        ) {
            this.id = id;
            this.harmfulFood = harmfulFood;
            this.drinkItem = drinkItem;
            this.torchItem = torchItem;
            this.goldenApple = goldenApple;
            this.enchantedGoldenApple = enchantedGoldenApple;
            this.totem = totem;
            this.shield = shield;
            this.elytra = elytra;
            this.milkBucket = milkBucket;
            this.splashPotion = splashPotion;
            this.drinkPotion = drinkPotion;
            this.mlgPriority = mlgPriority;
        }

        static ItemMeta fromId(String id) {
            int mlg = -1;
            for (int i = 0; i < MLG_PRIORITY_IDS.size(); i++) {
                if (MLG_PRIORITY_IDS.get(i).equals(id)) {
                    mlg = i;
                    break;
                }
            }
            return new ItemMeta(
                    id,
                    isHarmfulFoodId(id),
                    isDrinkItemId(id),
                    isTorchItemId(id),
                    isGoldenAppleId(id),
                    isEnchantedGoldenAppleId(id),
                    equalsIgnoreCaseAscii(id, "minecraft:totem_of_undying"),
                    containsIgnoreCase(id, "shield"),
                    isElytraId(id),
                    equalsIgnoreCaseAscii(id, "minecraft:milk_bucket") || endsWithIgnoreCase(id, ":milk_bucket"),
                    equalsIgnoreCaseAscii(id, "minecraft:splash_potion") || endsWithIgnoreCase(id, ":splash_potion"),
                    equalsIgnoreCaseAscii(id, "minecraft:potion") || endsWithIgnoreCase(id, ":potion"),
                    mlg
            );
        }
    }

    private record AudioDangerSignal(long timestampMs, String soundId, double distance, double relativeBearingDeg) {
    }

    private record EquipmentSwapResult(
            List<JsonObject> swapped,
            double scoreBefore,
            double scoreAfter,
            List<String> lockedItems
    ) {
        static final EquipmentSwapResult EMPTY = new EquipmentSwapResult(List.of(), 0.0, 0.0, List.of());
    }

    private record ThreatInfo(
            String type,
            String label,
            double distance,
            float bearingWorldYaw,
            boolean creeperIgnited,
            boolean incomingProjectile,
            String source
    ) {
        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("type", type);
            o.addProperty("label", label);
            o.addProperty("distance", round2(distance));
            o.addProperty("bearingWorldYaw", round2(bearingWorldYaw));
            o.addProperty("creeperIgnited", creeperIgnited);
            o.addProperty("incomingProjectile", incomingProjectile);
            o.addProperty("source", source);
            return o;
        }
    }
}
