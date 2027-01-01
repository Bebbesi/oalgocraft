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
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.EnumMap;
import java.util.LinkedHashMap;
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
import net.minecraft.tags.FluidTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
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
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.food.FoodProperties;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.InventoryMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.alchemy.PotionContents;
import net.minecraft.world.item.component.Consumable;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.ItemEnchantments;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LightLayer;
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
 *   <li><b>Fall Save / MLG:</b> survival water bucket, slime, hay bale, cobweb, powder snow, or
 *       flight rescue when {@code fallDistance > mlgFallDistance} and ground approaches.</li>
 *   <li><b>Lava / Fire Emergency:</b> places water bucket at feet (outside the Nether) and steers
 *       toward nearest water or dry solid block.</li>
 *   <li><b>Drowning Rescue:</b> holds jump and aims upward when {@code airSupply < airThreshold}.</li>
 *   <li><b>Creeper / Hostile / Projectile Reflex:</b> reacts to {@code AudioSenseEngine} DANGER
 *       alerts and {@code EntityRadar} / world threats with shield blocking and low-HP retreat.</li>
 *   <li><b>Auto-Armor &amp; Offhand:</b> equips strictly higher-protection armor and keeps Totem of
 *       Undying or Shield in offhand during danger.</li>
 *   <li><b>Auto-Eat / Auto-Drink:</b> eats highest-scoring edible food when hungry or healing,
 *       with soft-reflection Tough As Nails thirst support.</li>
 *   <li><b>Auto-Torch:</b> optional toggle placing torches when {@code blockLight == 0}.</li>
 * </ol>
 *
 * <p>Pure policy helpers ({@link #shouldEat}, {@link #shouldWaterMlg}, {@link #chooseBestFoodScore},
 * {@link #computeArmorScore}, etc.) have zero Minecraft dependencies and can be tested directly
 * with JUnit 5 without booting Minecraft.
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
    private static final int RECENT_ACTIONS_LIMIT = 40;
    private static final long AUDIO_DANGER_TTL_MS = 2000L;
    private static final double AUDIO_DANGER_MAX_DIST = 12.0;
    private static final long EVENT_THROTTLE_TICKS = 20L;
    private static final int MAX_EAT_DURATION_TICKS = 52;
    private static final int WATER_PICKUP_DELAY_TICKS = 10;
    private static final int WATER_PICKUP_MAX_WAIT_TICKS = 100;

    private static final Set<String> HARMFUL_FOOD_IDS = Set.of(
            "minecraft:rotten_flesh",
            "minecraft:poisonous_potato",
            "minecraft:spider_eye",
            "minecraft:pufferfish",
            "minecraft:suspicious_stew",
            "minecraft:chorus_fruit"
    );

    private static final List<String> MLG_PRIORITY_IDS = List.of(
            "minecraft:water_bucket",
            "minecraft:slime_block",
            "minecraft:hay_block",
            "minecraft:cobweb",
            "minecraft:powder_snow_bucket"
    );

    private static final Field MOVE_VECTOR_FIELD = resolveMoveVectorField();

    // Tough As Nails soft-reflection handles (zero compile-time dependency)
    private static volatile boolean tanProbed = false;
    private static volatile Method tanGetThirstMethod = null;
    private static volatile Method tanThirstValueMethod = null;
    private static volatile Method tanMaxThirstMethod = null;

    // OalgoCraft AgeLock soft-reflection handles (zero compile-time dependency)
    private static volatile boolean ageLockProbed = false;
    private static volatile Method ageLockIsLockedMethod = null;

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
    private volatile double mlgFallDistance = DEFAULT_MLG_FALL_DISTANCE;
    private volatile boolean drowningRescue = true;
    private volatile int airThreshold = DEFAULT_AIR_THRESHOLD;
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
    private final Deque<JsonObject> recentActions = new ArrayDeque<>(RECENT_ACTIONS_LIMIT);
    private volatile List<String> activeReflexNames = List.of();
    private volatile ThreatInfo lastThreat = null;

    // Active reflex control flags
    private boolean movementOverrideActive = false;
    private boolean ovForward = false;
    private boolean ovBackward = false;
    private boolean ovLeft = false;
    private boolean ovRight = false;
    private boolean ovJump = false;
    private boolean ovSneak = false;
    private boolean ovSprint = false;

    // Eating / drinking state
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

    // Shield state
    private boolean shieldBlocking = false;
    private int shieldHoldTicks = 0;

    // Armor & torch timers
    private int armorCheckCooldown = 0;
    private int torchCooldownRemaining = 0;

    // Water rescue / MLG tracking
    private BlockPos placedWaterPos = null;
    private int placedWaterTicks = 0;
    private int placedWaterRestoreSlot = -1;
    private boolean mlgTriggeredInAir = false;
    private boolean drowningActive = false;
    private boolean flightRescueActive = false;

    public SurvivalReflexEngine() {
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
     * Scores an edible food item for selection (higher is better). Harmful foods receive a
     * strongly negative score so safe food is always preferred.
     */
    public static double chooseBestFoodScore(String itemId, int nutrition, float saturation, boolean isHarmful) {
        return chooseBestFoodScore(itemId, nutrition, saturation, isHarmful, false);
    }

    /**
     * Scores an edible food item, boosting healing foods such as Golden Apple when HP is low.
     */
    public static double chooseBestFoodScore(
            String itemId,
            int nutrition,
            float saturation,
            boolean isHarmful,
            boolean lowHealth
    ) {
        String id = itemId == null ? "" : itemId.toLowerCase(Locale.ROOT);
        boolean harmful = isHarmful || isHarmfulFoodId(id);
        double base = nutrition * 2.0 + saturation * 3.0;
        if (harmful) {
            return base - 100.0;
        }
        if (id.contains("enchanted_golden_apple")) {
            return lowHealth ? base + 80.0 : base - 25.0; // conserve unless low HP
        }
        if (id.contains("golden_apple")) {
            return lowHealth ? base + 45.0 : base - 10.0; // conserve unless low HP
        }
        if (id.contains("golden_carrot")) {
            return base + 8.0;
        }
        if (id.contains("cooked_beef") || id.contains("steak") || id.contains("cooked_porkchop")) {
            return base + 4.0;
        }
        if (id.contains("suspicious_stew")) {
            return base - 50.0;
        }
        return base;
    }

    /**
     * Returns true for vanilla foods that inflict Hunger, Poison, Nausea, or unwanted teleports.
     */
    public static boolean isHarmfulFoodId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        String id = itemId.toLowerCase(Locale.ROOT);
        if (HARMFUL_FOOD_IDS.contains(id)) {
            return true;
        }
        return id.contains("rotten_flesh")
                || id.contains("poisonous_potato")
                || id.contains("spider_eye")
                || id.contains("pufferfish")
                || id.contains("chorus_fruit");
    }

    /**
     * Returns true for drinkable items compatible with Tough As Nails thirst or water bottles.
     */
    public static boolean isDrinkItemId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        String id = itemId.toLowerCase(Locale.ROOT);
        if (id.startsWith("toughasnails:")) {
            return id.contains("water") || id.contains("juice") || id.contains("canteen") || id.contains("drink");
        }
        return id.equals("minecraft:water_bottle")
                || id.endsWith("_juice")
                || id.contains("purified_water")
                || id.contains("canteen");
    }

    /**
     * Returns true for standard placeable light torches (excluding redstone torches).
     */
    public static boolean isTorchItemId(String itemId) {
        if (itemId == null || itemId.isEmpty()) {
            return false;
        }
        String id = itemId.toLowerCase(Locale.ROOT);
        if (id.contains("redstone_torch")) {
            return false;
        }
        return id.equals("minecraft:torch")
                || id.equals("minecraft:soul_torch")
                || id.endsWith(":torch")
                || id.endsWith("_torch");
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
     */
    public static double estimateArmorFromId(String itemId, String slotName) {
        if (itemId == null || itemId.isEmpty()) {
            return 0.0;
        }
        String id = itemId.toLowerCase(Locale.ROOT);
        if (id.contains("elytra")) {
            return 0.0; // never auto-replace elytra with random armor heuristically
        }
        double tier = 0.0;
        if (id.contains("mekasuit") || id.contains("draconic") || id.contains("infinity")) tier = 30.0;
        else if (id.contains("netherite")) tier = 12.0;
        else if (id.contains("diamond") || id.contains("refined_obsidian")) tier = 10.0;
        else if (id.contains("iron") || id.contains("steel") || id.contains("osmium")) tier = 6.0;
        else if (id.contains("chainmail") || id.contains("copper") || id.contains("bronze")) tier = 5.0;
        else if (id.contains("gold")) tier = 4.0;
        else if (id.contains("leather")) tier = 2.0;
        else return 0.0;

        double slotMult = switch (slotName == null ? "" : slotName.toLowerCase(Locale.ROOT)) {
            case "chest" -> 1.3;
            case "legs" -> 1.15;
            case "head", "feet" -> 0.85;
            default -> 1.0;
        };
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
     * Returns true when the player should raise a shield against a detected threat.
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
        String type = threatType == null ? "" : threatType.toLowerCase(Locale.ROOT);
        if (type.contains("creeper") && (creeperIgnited || distance <= 6.5)) {
            return true;
        }
        if (type.contains("tnt") && distance <= 8.0) {
            return true;
        }
        if ((type.contains("skeleton") || type.contains("stray") || type.contains("bogged") || type.contains("pillager"))
                && distance <= maxDistance) {
            return true;
        }
        return type.contains("hostile") && distance <= Math.min(maxDistance, 4.5);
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
     * Returns true for audio alerts that should trigger defensive survival reflexes.
     */
    public static boolean isDangerAudioSound(String soundId, String category) {
        if (category == null || !category.equalsIgnoreCase("DANGER")) {
            return false;
        }
        String s = soundId == null ? "" : soundId.toLowerCase(Locale.ROOT);
        return s.contains("creeper")
                || s.contains("hiss")
                || s.contains("primed")
                || s.contains("tnt")
                || s.contains("explosion")
                || s.contains("explode")
                || s.contains("ghast")
                || s.contains("warden")
                || s.contains("sonic_boom");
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
            placedWaterPos = null;
            lastThreat = null;
            activeReflexNames = List.of();
            return;
        }
        if (mc.isPaused() || !mc.player.isAlive()) {
            releaseAllControls(mc);
            activeReflexNames = List.of();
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

        // Reset per-tick movement override; active reflexes re-assert it below (lazy list avoids idle-tick alloc).
        clearMovementOverride();
        List<String> active = new ArrayList<>(0);
        // Wrap with helper so List.copyOf returns List.of() cleanly without per-tick backing array alloc.
        try {
            // Reset MLG latch once landed / in water
            if (player.onGround() || player.isInWater()) {
                mlgTriggeredInAir = false;
                if (flightRescueActive && player.onGround()) {
                    flightRescueActive = false;
                }
            }

            // Pick up previously placed rescue water once safely grounded and not burning
            if (placedWaterPos != null) {
                tickRescueWaterPickup(mc, player, level, gm);
            }

            // 1. Fall Save / MLG (highest priority!)
            boolean mlgBusy = tickFallSaveMlg(mc, player, level, gm, isSurvival, active);

            // 2. Lava / Fire Emergency
            boolean lavaBusy = !mlgBusy && tickLavaFireEmergency(mc, player, level, gm, isSurvival, active);

            // 3. Drowning Rescue
            boolean drownBusy = !mlgBusy && !lavaBusy && tickDrowningRescue(player, level, isCreativeOrSpec, active);

            // 4. Creeper / Hostile / Projectile Reflex (works alongside drowning release check)
            ThreatInfo threat = detectBestThreat(player, level);
            lastThreat = threat;
            boolean combatBusy = false;
            if (!mlgBusy && !lavaBusy && combatReflex) {
                combatBusy = tickCombatReflex(mc, player, level, gm, threat, isSurvival, active);
            } else if (shieldBlocking) {
                stopShieldBlock(mc, player, gm);
            }

            // 5. Auto-Armor & Offhand (safe only when player's own inventory menu is open/active)
            if (player.containerMenu == player.inventoryMenu && (autoArmor || autoOffhand) && armorCheckCooldown <= 0) {
                armorCheckCooldown = ARMOR_CHECK_INTERVAL_TICKS;
                boolean danger = threat != null || player.isOnFire() || player.isInLava() || mlgBusy;
                if (autoArmor) {
                    equipBestArmor(player, gm, false);
                }
                if (autoOffhand) {
                    optimizeOffhand(player, gm, danger, false);
                }
            }

            // 6. Auto-Eat / Auto-Drink (deferred during emergency MLG/lava/shield)
            boolean canStartEat = !mlgBusy && !lavaBusy && !shieldBlocking && mc.gui.screen() == null
                    && player.containerMenu == player.inventoryMenu;
            if (isEating) {
                tickActiveEating(mc, player, level, gm, mlgBusy || lavaBusy || shieldBlocking, active);
            } else if (canStartEat && (autoEat || forceEatRequested || forceDrinkRequested)) {
                tryStartEatingOrDrinking(mc, player, gm, active);
            }

            // 7. Auto-Torch (optional toggle, lowest priority)
            if (autoTorch && !mlgBusy && !lavaBusy && !drownBusy && !combatBusy && !isEating
                    && mc.gui.screen() == null && player.containerMenu == player.inventoryMenu
                    && torchCooldownRemaining <= 0 && isSurvival) {
                tickAutoTorch(player, level, gm, active);
            }
        } catch (Throwable t) {
            LOG.warn("[oalgomind.survival] Tick error caught safely: {}", t.toString());
            releaseAllControls(mc);
        }

        if (active.isEmpty()) {
            if (!activeReflexNames.isEmpty()) {
                activeReflexNames = List.of();
            }
        } else {
            activeReflexNames = List.copyOf(active);
        }
    }

    private void onMovementInputUpdate(MovementInputUpdateEvent event) {
        if (!enabled || !movementOverrideActive || event == null) {
            return;
        }
        LocalPlayer mcPlayer = getMinecraftSafe() != null ? getMinecraftSafe().player : null;
        if (mcPlayer == null || event.getEntity() != mcPlayer) {
            return;
        }
        ClientInput input = event.getInput();
        if (input == null) {
            return;
        }
        input.keyPresses = new Input(ovForward, ovBackward, ovLeft, ovRight, ovJump, ovSneak, ovSprint);
        float fwd = (ovForward ? 1.0f : 0.0f) - (ovBackward ? 1.0f : 0.0f);
        float left = (ovLeft ? 1.0f : 0.0f) - (ovRight ? 1.0f : 0.0f);
        // Keep moveVector unscaled: LocalPlayer.modifyInput() applies sneak/use speed scaling in MC 26.4
        Vec2 vec = new Vec2(left, fwd).normalized();
        setMoveVector(input, vec.x, vec.y);
    }

    // -------------------------------------------------------------------------
    // Reflex 1: Fall Save / MLG
    // -------------------------------------------------------------------------

    private boolean tickFallSaveMlg(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean isSurvival, List<String> active
    ) {
        if (!fallSaveMlg || player.onGround() || player.isInWater() || player.isInLava() || player.isFallFlying()) {
            return false;
        }
        double fallDist = player.fallDistance;
        if (fallDist <= mlgFallDistance || player.getDeltaMovement().y >= -0.15) {
            return false;
        }

        // Creative / flight-enabled rescue
        if (player.getAbilities().mayfly && !player.getAbilities().flying) {
            double distToGround = measureDistanceToGround(player, level, 8);
            if (distToGround >= 0.0 && distToGround <= 6.0) {
                player.getAbilities().flying = true;
                player.onUpdateAbilities();
                flightRescueActive = true;
                active.add("fall_flight_rescue");
                recordReflex("fall_save_mlg", "flight_enabled", "Activated flight to cancel fall",
                        buildFallJson(fallDist, distToGround, "flight"), "WARN", true);
                return true;
            }
            return false;
        }

        if (!isSurvival) {
            return false;
        }

        double distToGround = measureDistanceToGround(player, level, 8);
        int rescueSlot = findMlgRescueSlot(player, level, distToGround > 2.5);
        boolean hasRescue = rescueSlot >= 0;
        if (!shouldWaterMlg(fallDist, distToGround, player.isInWater(), player.onGround(), true, hasRescue, mlgFallDistance)) {
            return false;
        }
        if (mlgTriggeredInAir && distToGround > 2.2) {
            return true;
        }

        // Swap rescue item into hotbar if it lives in main inventory
        Inventory inv = player.getInventory();
        int hotbarSlot = rescueSlot;
        int prevSlot = inv.getSelectedSlot();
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

        ItemStack stack = inv.getItem(hotbarSlot);
        String itemId = itemIdOf(stack);
        // Aim straight down toward the ground below
        player.setXRot(88.0f);
        player.xRotO = 88.0f;

        BlockPos targetSolid = findGroundBlockBelow(player, level, 6);
        boolean used = false;
        if (targetSolid != null) {
            if (itemId.equals("minecraft:water_bucket") || itemId.equals("minecraft:powder_snow_bucket")) {
                Vec3 hitPos = new Vec3(targetSolid.getX() + 0.5, targetSolid.getY() + 1.0, targetSolid.getZ() + 0.5);
                BlockHitResult hit = new BlockHitResult(hitPos, Direction.UP, targetSolid, false);
                InteractionResult r = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                used = r.consumesAction();
                if (!used) {
                    used = gm.useItem(player, InteractionHand.MAIN_HAND).consumesAction();
                }
                if (used && itemId.equals("minecraft:water_bucket")) {
                    placedWaterPos = targetSolid.above();
                    placedWaterTicks = 0;
                    placedWaterRestoreSlot = prevSlot;
                }
            } else {
                Vec3 hitPos = new Vec3(targetSolid.getX() + 0.5, targetSolid.getY() + 1.0, targetSolid.getZ() + 0.5);
                BlockHitResult hit = new BlockHitResult(hitPos, Direction.UP, targetSolid, false);
                used = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit).consumesAction();
            }
        }

        mlgTriggeredInAir = used || mlgTriggeredInAir;
        active.add("fall_save_mlg");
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
            }
            return;
        }
        if (!player.onGround() && !player.isInWater()) {
            return;
        }
        if (player.getEyePosition().distanceToSqr(Vec3.atCenterOf(placedWaterPos)) > 20.25) {
            placedWaterPos = null;
            return;
        }
        FluidState fs = level.getFluidState(placedWaterPos);
        if (!fs.is(FluidTags.WATER) || !fs.isSource()) {
            placedWaterPos = null;
            return;
        }
        int emptyBucketSlot = findHotbarItemById(player, "minecraft:bucket");
        if (emptyBucketSlot < 0) {
            placedWaterPos = null;
            return;
        }
        Inventory inv = player.getInventory();
        int prev = inv.getSelectedSlot();
        inv.setSelectedSlot(emptyBucketSlot);
        Vec3 target = Vec3.atCenterOf(placedWaterPos);
        aimInstant(player, target);
        gm.useItem(player, InteractionHand.MAIN_HAND);
        if (placedWaterRestoreSlot >= 0 && placedWaterRestoreSlot < 9) {
            inv.setSelectedSlot(placedWaterRestoreSlot);
        } else {
            inv.setSelectedSlot(prev);
        }
        placedWaterPos = null;
        placedWaterRestoreSlot = -1;
    }

    // -------------------------------------------------------------------------
    // Reflex 2: Lava / Fire Emergency
    // -------------------------------------------------------------------------

    private boolean tickLavaFireEmergency(
            Minecraft mc, LocalPlayer player, ClientLevel level,
            MultiPlayerGameMode gm, boolean isSurvival, List<String> active
    ) {
        if (!lavaFireRescue || !isSurvival) {
            return false;
        }
        boolean inLava = player.isInLava();
        boolean onFire = player.isOnFire() || player.getRemainingFireTicks() > 0;
        if (!inLava && !onFire) {
            return false;
        }

        active.add(inLava ? "lava_emergency" : "fire_emergency");

        // Try extinguishing with water bucket at feet (skip Nether where water evaporates)
        if (!isNetherDimension(level) && !player.isInWater()) {
            int bucketSlot = findHotbarItemById(player, "minecraft:water_bucket");
            if (bucketSlot < 0 && player.containerMenu == player.inventoryMenu && player.inventoryMenu.getCarried().isEmpty()) {
                int invBucket = findInventoryItemById(player, "minecraft:water_bucket");
                if (invBucket >= 9 && !isAgeLocked(player, player.getInventory().getItem(invBucket))) {
                    bucketSlot = player.getInventory().getSelectedSlot();
                    gm.handleContainerInput(player.inventoryMenu.containerId, toInventoryMenuSlot(invBucket), bucketSlot, ContainerInput.SWAP, player);
                }
            }
            if (bucketSlot >= 0) {
                Inventory inv = player.getInventory();
                int prev = inv.getSelectedSlot();
                inv.setSelectedSlot(bucketSlot);
                player.setXRot(88.0f);
                player.xRotO = 88.0f;
                BlockPos floor = player.blockPosition().below();
                BlockHitResult hit = new BlockHitResult(
                        new Vec3(floor.getX() + 0.5, floor.getY() + 1.0, floor.getZ() + 0.5),
                        Direction.UP, floor, false
                );
                InteractionResult r = gm.useItemOn(player, InteractionHand.MAIN_HAND, hit);
                if (!r.consumesAction()) {
                    r = gm.useItem(player, InteractionHand.MAIN_HAND);
                }
                if (r.consumesAction()) {
                    placedWaterPos = player.blockPosition();
                    placedWaterTicks = 0;
                    placedWaterRestoreSlot = prev;
                    JsonObject data = basePlayerMetrics(player);
                    data.addProperty("inLava", inLava);
                    data.addProperty("onFire", onFire);
                    data.addProperty("method", "water_bucket");
                    recordReflex("lava_fire_emergency", "extinguished_with_water",
                            "Placed water bucket at feet to extinguish fire/lava", data, "ERROR", true);
                    return true;
                }
            }
        }

        // Otherwise steer toward nearest water block, or nearest dry solid escape block
        BlockPos escapeTarget = findNearestWaterBlock(player, level, 10, 4);
        String escapeKind = "water";
        if (escapeTarget == null && inLava) {
            escapeTarget = findNearestSafeSolidBlock(player, level, 10, 4);
            escapeKind = "safe_solid";
        }
        if (escapeTarget != null) {
            double dx = escapeTarget.getX() + 0.5 - player.getX();
            double dz = escapeTarget.getZ() + 0.5 - player.getZ();
            float targetYaw = yawToDirectionDeg(dx, dz);
            steerYawToward(player, targetYaw, 35.0f);
            setMovementOverride(true, false, false, false, inLava || player.horizontalCollision, false, true);
        } else if (inLava) {
            // At least jump upward to avoid sinking deeper in lava
            setMovementOverride(true, false, false, false, true, false, false);
        }

        JsonObject data = basePlayerMetrics(player);
        data.addProperty("inLava", inLava);
        data.addProperty("onFire", onFire);
        data.addProperty("escape", escapeTarget != null ? escapeKind : "jump_only");
        if (escapeTarget != null) {
            data.addProperty("targetX", escapeTarget.getX());
            data.addProperty("targetY", escapeTarget.getY());
            data.addProperty("targetZ", escapeTarget.getZ());
        }
        recordReflex("lava_fire_emergency", "evacuating",
                inLava ? "Player in lava — steering to " + (escapeTarget != null ? escapeKind : "surface")
                        : "Player on fire — seeking water",
                data, inLava ? "ERROR" : "WARN", true);
        return true;
    }

    // -------------------------------------------------------------------------
    // Reflex 3: Drowning Rescue
    // -------------------------------------------------------------------------

    private boolean tickDrowningRescue(
            LocalPlayer player, ClientLevel level, boolean isCreativeOrSpec, List<String> active
    ) {
        if (!drowningRescue) {
            drowningActive = false;
            return false;
        }
        boolean inWater = player.isInWater() || player.isUnderWater() || player.isEyeInFluid(FluidTags.WATER);
        int air = player.getAirSupply();
        int recoverTarget = Math.min(player.getMaxAirSupply() - 20, airThreshold + 60);

        boolean trigger = drowningActive
                ? (inWater && !isCreativeOrSpec && air < recoverTarget)
                : shouldRescueDrowning(air, airThreshold, inWater, isCreativeOrSpec);
        if (!trigger) {
            drowningActive = false;
            return false;
        }

        drowningActive = true;
        active.add("drowning_rescue");

        // Pitch upward toward surface
        float targetPitch = -65.0f;
        player.setXRot(moveToward(player.getXRot(), targetPitch, 20.0f));
        player.xRotO = player.getXRot();

        // Check if ceiling directly above head blocks surfacing
        BlockPos headAbove = BlockPos.containing(player.getX(), player.getEyePosition().y + 1.0, player.getZ());
        boolean blockedAbove = !level.getBlockState(headAbove).getCollisionShape(level, headAbove).isEmpty();
        boolean moveForward = false;
        if (blockedAbove) {
            BlockPos openCol = findOpenWaterColumn(player, level, 5);
            if (openCol != null) {
                double dx = openCol.getX() + 0.5 - player.getX();
                double dz = openCol.getZ() + 0.5 - player.getZ();
                steerYawToward(player, yawToDirectionDeg(dx, dz), 30.0f);
                moveForward = true;
            }
        }
        setMovementOverride(moveForward, false, false, false, true, false, false);

        JsonObject data = basePlayerMetrics(player);
        data.addProperty("blockedAbove", blockedAbove);
        recordReflex("drowning_rescue", "swimming_up",
                "Low air (" + air + ") — swimming upward to surface", data, "WARN", true);
        return true;
    }

    // -------------------------------------------------------------------------
    // Reflex 4: Creeper / Hostile / Projectile Reflex
    // -------------------------------------------------------------------------

    private boolean tickCombatReflex(
            Minecraft mc, LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm,
            ThreatInfo threat, boolean isSurvival, List<String> active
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
            active.add(action);
            JsonObject data = basePlayerMetrics(player);
            data.add("threat", threat.toJson());
            recordReflex(action, "retreating", "Retreating from " + threat.label, data, "WARN", true);
            return true;
        }

        if (raiseShield && ensureShieldReady(player, gm)) {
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
            active.add(action);
            JsonObject data = basePlayerMetrics(player);
            data.add("threat", threat.toJson());
            recordReflex(action, "shield_raised", "Raised shield vs " + threat.label, data, "WARN", true);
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
        ThreatInfo best = null;
        double bestPriority = -1.0;

        // 1. Single-pass world entity scan (distanceToSqr prefilter avoids redundant EntityRadar RPC,
        //    passive-entity LOS raycasts, and per-tick JsonObject allocations).
        double maxScanRange = Math.max(shieldThreatDistance + 4.0, 12.0);
        double maxScanRangeSq = maxScanRange * maxScanRange;
        double shieldDistSq = shieldThreatDistance * shieldThreatDistance;
        Vec3 playerPos = player.getEyePosition();
        double px = player.getX();
        double py = player.getY();
        double pz = player.getZ();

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
                    best = new ThreatInfo("tnt", "primed_tnt", dist, yawToDirectionDeg(dx, dz), false, false, "world");
                }
            } else if (entity instanceof Creeper creeper && distSq <= 49.0) {
                boolean ignited = creeper.isIgnited() || creeper.getSwellDir() > 0 || creeper.getSwelling(1.0f) > 0.1f;
                double dist = Math.sqrt(distSq);
                double prio = (ignited ? 95.0 : 60.0) - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    best = new ThreatInfo("creeper", "creeper", dist, yawToDirectionDeg(dx, dz), ignited, false, "world");
                }
            } else if (entity instanceof EndCrystal && distSq <= 64.0) {
                double dist = Math.sqrt(distSq);
                double prio = 92.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    best = new ThreatInfo("tnt", "end_crystal", dist, yawToDirectionDeg(dx, dz), false, false, "world");
                }
            } else if (entity instanceof Projectile proj && distSq <= 144.0) {
                if (proj.getOwner() == player) {
                    continue;
                }
                Vec3 vel = proj.getDeltaMovement();
                if (isIncomingProjectile(
                        playerPos.x, playerPos.y - 0.3, playerPos.z,
                        proj.getX(), proj.getY(), proj.getZ(),
                        vel.x, vel.y, vel.z,
                        1.2
                )) {
                    double dist = Math.sqrt(distSq);
                    double prio = 90.0 - dist;
                    if (prio > bestPriority) {
                        bestPriority = prio;
                        best = new ThreatInfo("projectile", entityTypeId(entity), dist, yawToDirectionDeg(dx, dz), false, true, "world");
                    }
                }
            } else if (entity instanceof AbstractSkeleton && distSq <= shieldDistSq) {
                double dist = Math.sqrt(distSq);
                double prio = 50.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    best = new ThreatInfo("skeleton", entityTypeId(entity), dist, yawToDirectionDeg(dx, dz), false, false, "world");
                }
            } else if (distSq <= shieldDistSq && entity instanceof LivingEntity
                    && (entity instanceof Enemy || (entity instanceof Mob mob && mob.isAggressive()))) {
                double dist = Math.sqrt(distSq);
                double prio = 40.0 - dist;
                if (prio > bestPriority) {
                    bestPriority = prio;
                    best = new ThreatInfo("hostile", entityTypeId(entity), dist, yawToDirectionDeg(dx, dz), false, false, "world");
                }
            }
        }

        // 2. AudioSenseEngine DANGER signal (e.g. creeper hissing behind the player!)
        AudioDangerSignal audio = lastAudioDanger;
        if (audio != null) {
            long ageMs = System.currentTimeMillis() - audio.timestampMs;
            if (ageMs <= AUDIO_DANGER_TTL_MS && audio.distance <= AUDIO_DANGER_MAX_DIST) {
                float worldYaw = wrapAngleDeg(player.getYRot() + (float) audio.relativeBearingDeg);
                boolean isCreeperAudio = audio.soundId.contains("creeper") || audio.soundId.contains("hiss");
                double prio = (isCreeperAudio ? 80.0 : 55.0) - Math.min(audio.distance, 12.0);
                if (prio > bestPriority) {
                    best = new ThreatInfo(
                            isCreeperAudio ? "creeper" : "audio_danger",
                            audio.soundId,
                            audio.distance,
                            worldYaw,
                            isCreeperAudio,
                            false,
                            "audio"
                    );
                }
            } else {
                lastAudioDanger = null;
            }
        }

        return best;
    }

    // -------------------------------------------------------------------------
    // Reflex 5: Auto-Armor & Offhand
    // -------------------------------------------------------------------------

    private EquipmentSwapResult equipBestArmor(LocalPlayer player, MultiPlayerGameMode gm, boolean publishAlways) {
        if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
            return new EquipmentSwapResult(List.of(), 0.0, 0.0, List.of());
        }
        int menuId = player.inventoryMenu.containerId;
        double scoreBefore = 0.0;
        double scoreAfter = 0.0;
        List<JsonObject> swapped = new ArrayList<>();
        List<String> lockedItems = new ArrayList<>();

        EquipmentSlot[] slots = {EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET};
        int[] armorMenuSlots = {
                INVENTORY_ARMOR_MENU_SLOT_HEAD,
                INVENTORY_ARMOR_MENU_SLOT_CHEST,
                INVENTORY_ARMOR_MENU_SLOT_LEGS,
                INVENTORY_ARMOR_MENU_SLOT_FEET
        };

        for (int s = 0; s < slots.length; s++) {
            EquipmentSlot eqSlot = slots[s];
            int armorMenuSlot = armorMenuSlots[s];
            ItemStack current = player.getItemBySlot(eqSlot);
            double curScore = scoreArmorStack(current, eqSlot);
            scoreBefore += curScore;

            // Respect Curse of Binding and OalgoCraft AgeLock on equipped armor
            if (!current.isEmpty() && (hasEnchantmentToken(current, "binding_curse") || isAgeLocked(player, current))) {
                scoreAfter += curScore;
                continue;
            }
            // Don't rip off elytra automatically unless empty or broken
            if (!current.isEmpty() && itemIdOf(current).contains("elytra") && durabilityRatio(current) > 0.05) {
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
                    if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) {
                        lockedItems.add(lockedId);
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

        if (publishAlways && swapped.isEmpty()) {
            // No-op status stays quiet unless called from RPC
        }
        return new EquipmentSwapResult(swapped, scoreBefore, scoreAfter, lockedItems);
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
        if (player.containerMenu != player.inventoryMenu || !player.inventoryMenu.getCarried().isEmpty()) {
            return swapped;
        }
        ItemStack offhand = player.getItemBySlot(EquipmentSlot.OFFHAND);
        if (isAgeLocked(player, offhand)) {
            if (lockedItems != null) {
                String lockedId = itemIdOf(offhand);
                if (!lockedId.isEmpty() && !lockedItems.contains(lockedId)) {
                    lockedItems.add(lockedId);
                }
            }
            return swapped;
        }
        boolean hasTotemInOff = isTotemStack(offhand);
        boolean hasShieldInOff = isShieldStack(offhand);

        boolean wantTotem = (preferTotem && (player.getHealth() <= totemHpThreshold || danger))
                || player.getHealth() <= retreatHpThreshold;
        int totemIdx = wantTotem ? findOffhandCandidate(player, true, lockedItems) : -1;
        int shieldIdx = findOffhandCandidate(player, false, lockedItems);

        if (wantTotem && !hasTotemInOff && totemIdx >= 0) {
            swapWithOffhand(player, gm, totemIdx, offhand, "totem_of_undying", swapped);
        } else if (!hasTotemInOff && !hasShieldInOff && (danger || forceEquip || offhand.isEmpty()) && shieldIdx >= 0) {
            swapWithOffhand(player, gm, shieldIdx, offhand, "shield", swapped);
        }
        return swapped;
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
        swapped.add(swap);
        recordReflex("auto_offhand", "equipped", "Placed " + newId + " in offhand (" + reason + ")", swap, "INFO", false);
    }

    private boolean ensureShieldReady(LocalPlayer player, MultiPlayerGameMode gm) {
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
        int shieldIdx = findOffhandCandidate(player, false, null);
        if (shieldIdx < 0) {
            return false;
        }
        // Keep totem equipped if critically low HP and totem is already in offhand
        if (isTotemStack(offhand) && player.getHealth() <= retreatHpThreshold) {
            return false;
        }
        swapWithOffhand(player, gm, shieldIdx, offhand, "shield_reflex", new ArrayList<>());
        return isShieldStack(player.getItemBySlot(EquipmentSlot.OFFHAND));
    }

    // -------------------------------------------------------------------------
    // Reflex 6: Auto-Eat / Auto-Drink
    // -------------------------------------------------------------------------

    private void tryStartEatingOrDrinking(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm, List<String> active
    ) {
        int foodLevel = player.getFoodData().getFoodLevel();
        float health = player.getHealth();
        float maxHealth = player.getMaxHealth();
        boolean lowHealth = health < maxHealth * 0.5f;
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
                beginConsume(mc, player, gm, drinkSlot, true, foodLevel, thirst, active);
                return;
            }
        }

        // 2. Check food need
        boolean allowHarmfulNow = allowHarmfulFood || (foodLevel <= 4 && health <= 10.0f);
        int foodSlot = findBestFoodSlot(player, foodLevel, lowHealth, allowHarmfulNow, forceEat);
        boolean hasFood = foodSlot >= 0;

        // Update food/drink completion checks
        boolean wantEat = forceEat
                ? (hasFood && (foodLevel < 20 || canAlwaysEat(player.getInventory().getItem(foodSlot))))
                : shouldEat(foodLevel, health, maxHealth, foodThreshold, healthEatRatio, hasFood, eatCooldownRemaining > 0);

        // Allow golden apple emergency heal even when foodLevel == 20
        if (!wantEat && hasFood && eatCooldownRemaining <= 0 && health < maxHealth * 0.45f) {
            ItemStack st = player.getInventory().getItem(foodSlot);
            if (canAlwaysEat(st)) {
                wantEat = true;
            }
        }

        if (wantEat) {
            beginConsume(mc, player, gm, foodSlot, false, foodLevel, thirst, active);
        } else if (foodLevel <= 6 && !hasFood && eatCooldownRemaining <= 0) {
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("reason", "no_food_in_inventory");
            recordReflex("auto_eat", "starving_no_food", "Food critical (" + foodLevel + ") and no edible food found",
                    data, "WARN", true);
        }
    }

    private void beginConsume(
            Minecraft mc, LocalPlayer player, MultiPlayerGameMode gm,
            int invIdx, boolean isDrink, int startFood, int startThirst, List<String> active
    ) {
        Inventory inv = player.getInventory();
        int prevSlot = inv.getSelectedSlot();
        int hotbarSlot = invIdx;
        String expectedItemId = itemIdOf(inv.getItem(invIdx));
        if (isAgeLocked(player, inv.getItem(invIdx))) {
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
            active.add(isDrink ? "auto_drink" : "auto_eat");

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
            MultiPlayerGameMode gm, boolean interrupted, List<String> active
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

        active.add(eatingDrink ? "auto_drink" : "auto_eat");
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
    // Reflex 7: Auto-Torch
    // -------------------------------------------------------------------------

    private void tickAutoTorch(LocalPlayer player, ClientLevel level, MultiPlayerGameMode gm, List<String> active) {
        BlockPos feet = player.blockPosition();
        int blockLight = level.getBrightness(LightLayer.BLOCK, feet);
        BlockPos below = feet.below();
        boolean onSolidFloor = player.onGround()
                && !level.getBlockState(below).getCollisionShape(level, below).isEmpty()
                && level.getBlockState(feet).canBeReplaced();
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
            active.add("auto_torch");
            JsonObject data = basePlayerMetrics(player);
            data.addProperty("x", feet.getX());
            data.addProperty("y", feet.getY());
            data.addProperty("z", feet.getZ());
            data.addProperty("blockLightBefore", blockLight);
            recordReflex("auto_torch", "placed", "Placed torch at " + feet.toShortString(), data, "INFO", false);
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
                if (params.has("mlgFallDistance")) mlgFallDistance = clampDouble(JsonUtil.getDouble(params, "mlgFallDistance", mlgFallDistance), 2.5, 20.0);
                if (params.has("drowningRescue")) drowningRescue = JsonUtil.getBool(params, "drowningRescue", drowningRescue);
                if (params.has("airThreshold")) airThreshold = clamp(JsonUtil.getInt(params, "airThreshold", airThreshold), 10, 280);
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
                : findBestFoodSlot(player, foodLevel, player.getHealth() < player.getMaxHealth() * 0.5f, true, true);
        if (slot < 0) {
            return JsonUtil.err("NO_ITEM", drink ? "No drink item found in inventory" : "No food item found in inventory");
        }
        List<String> active = new ArrayList<>();
        eatCooldownRemaining = 0;
        beginConsume(mc, player, gm, slot, drink, foodLevel, thirst, active);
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
        c.addProperty("mlgFallDistance", round2(mlgFallDistance));
        c.addProperty("drowningRescue", drowningRescue);
        c.addProperty("airThreshold", airThreshold);
        c.addProperty("combatReflex", combatReflex);
        c.addProperty("retreatHpThreshold", round2(retreatHpThreshold));
        c.addProperty("shieldThreatDistance", round2(shieldThreatDistance));
        c.addProperty("autoTorch", autoTorch);
        c.addProperty("torchCooldownTicks", torchCooldownTicks);
        return c;
    }

    // -------------------------------------------------------------------------
    // World / Inventory inspection helpers
    // -------------------------------------------------------------------------

    private int findBestFoodSlot(
            LocalPlayer player, int foodLevel, boolean lowHealth, boolean allowHarmful, boolean includeHotbarOnlyFalse
    ) {
        Inventory inv = player.getInventory();
        int bestSlot = -1;
        double bestScore = -1e9;
        for (int i = 0; i < 36; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty() || isAgeLocked(player, st)) continue;
            FoodProperties food = st.get(DataComponents.FOOD);
            if (food == null) continue;
            if (foodLevel >= 20 && !food.canAlwaysEat()) continue;
            String id = itemIdOf(st);
            boolean harmful = isHarmfulFoodId(id);
            if (harmful && !allowHarmful) continue;
            double score = chooseBestFoodScore(id, food.nutrition(), food.saturation(), harmful, lowHealth);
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
            if (st.isEmpty() || isAgeLocked(player, st)) continue;
            String id = itemIdOf(st);
            boolean isDrink = isDrinkItemId(id);
            if (!isDrink && id.equals("minecraft:potion")) {
                PotionContents pc = st.get(DataComponents.POTION_CONTENTS);
                if (pc != null && pc.potion().isPresent()) {
                    String pName = pc.potion().get().getRegisteredName();
                    isDrink = pName.contains("water");
                }
            }
            if (!isDrink) continue;
            if (i < 9) {
                if (bestHotbar < 0) bestHotbar = i;
            } else if (bestMain < 0) {
                bestMain = i;
            }
        }
        return bestHotbar >= 0 ? bestHotbar : bestMain;
    }

    private int findMlgRescueSlot(LocalPlayer player, ClientLevel level, boolean allowMainInv) {
        boolean nether = isNetherDimension(level);
        int limit = allowMainInv ? 36 : 9;
        Inventory inv = player.getInventory();
        for (String targetId : MLG_PRIORITY_IDS) {
            if (nether && targetId.equals("minecraft:water_bucket")) {
                continue;
            }
            for (int i = 0; i < limit; i++) {
                ItemStack st = inv.getItem(i);
                if (!st.isEmpty() && !isAgeLocked(player, st) && itemIdOf(st).equals(targetId)) {
                    return i;
                }
            }
        }
        return -1;
    }

    private int findTorchSlot(LocalPlayer player, boolean hotbarOnly) {
        Inventory inv = player.getInventory();
        int limit = hotbarOnly ? 9 : 36;
        for (int i = 0; i < limit; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && !isAgeLocked(player, st) && isTorchItemId(itemIdOf(st))) {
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

    private int findInventoryItemById(LocalPlayer player, String targetId) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < 36; i++) {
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
        if (ench == null) {
            return 0;
        }
        int total = 0;
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            String key = entry.getKey().getRegisteredName().toLowerCase(Locale.ROOT);
            int lvl = entry.getIntValue();
            if (key.endsWith(":protection") || key.equals("minecraft:protection")) {
                total += lvl * 2;
            } else if (key.contains("blast_protection") || key.contains("fire_protection") || key.contains("projectile_protection")) {
                total += lvl;
            } else if (slot == EquipmentSlot.FEET && key.contains("feather_falling")) {
                total += lvl;
            }
        }
        return total;
    }

    private boolean hasEnchantmentToken(ItemStack stack, String token) {
        ItemEnchantments ench = stack.get(DataComponents.ENCHANTMENTS);
        if (ench == null) {
            return false;
        }
        for (Object2IntMap.Entry<Holder<Enchantment>> entry : ench.entrySet()) {
            if (entry.getKey().getRegisteredName().toLowerCase(Locale.ROOT).contains(token)) {
                return true;
            }
        }
        return false;
    }

    private double measureDistanceToGround(LocalPlayer player, ClientLevel level, int maxDepth) {
        BlockPos base = player.blockPosition();
        double feetY = player.getY();
        for (int dy = 0; dy <= maxDepth; dy++) {
            BlockPos p = base.below(dy);
            if (!level.isLoaded(p)) {
                return -1.0;
            }
            FluidState fs = level.getFluidState(p);
            if (fs.is(FluidTags.WATER)) {
                // Already landing in water — no MLG needed
                return -1.0;
            }
            BlockState st = level.getBlockState(p);
            if (!st.getCollisionShape(level, p).isEmpty()) {
                return Math.max(0.0, feetY - (p.getY() + 1.0));
            }
        }
        return -1.0;
    }

    private BlockPos findGroundBlockBelow(LocalPlayer player, ClientLevel level, int maxDepth) {
        BlockPos base = player.blockPosition();
        for (int dy = 0; dy <= maxDepth; dy++) {
            BlockPos p = base.below(dy);
            if (!level.isLoaded(p)) {
                return null;
            }
            BlockState st = level.getBlockState(p);
            if (!st.getCollisionShape(level, p).isEmpty()) {
                return p;
            }
        }
        return null;
    }

    private BlockPos findNearestWaterBlock(LocalPlayer player, ClientLevel level, int rx, int ry) {
        BlockPos origin = player.blockPosition();
        BlockPos best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int dx = -rx; dx <= rx; dx++) {
            for (int dz = -rx; dz <= rx; dz++) {
                for (int dy = -ry; dy <= ry; dy++) {
                    BlockPos p = origin.offset(dx, dy, dz);
                    if (!level.isLoaded(p)) continue;
                    if (!level.getFluidState(p).is(FluidTags.WATER)) continue;
                    double d = origin.distSqr(p);
                    if (d < bestDistSq) {
                        bestDistSq = d;
                        best = p;
                    }
                }
            }
        }
        return best;
    }

    private BlockPos findNearestSafeSolidBlock(LocalPlayer player, ClientLevel level, int rx, int ry) {
        BlockPos origin = player.blockPosition();
        BlockPos best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int dx = -rx; dx <= rx; dx++) {
            for (int dz = -rx; dz <= rx; dz++) {
                for (int dy = -1; dy <= ry; dy++) {
                    BlockPos floor = origin.offset(dx, dy, dz);
                    if (!level.isLoaded(floor)) continue;
                    if (level.getBlockState(floor).getCollisionShape(level, floor).isEmpty()) continue;
                    if (level.getFluidState(floor).is(FluidTags.LAVA)) continue;
                    BlockPos feet = floor.above();
                    BlockPos head = feet.above();
                    if (!level.getBlockState(feet).getCollisionShape(level, feet).isEmpty()) continue;
                    if (!level.getBlockState(head).getCollisionShape(level, head).isEmpty()) continue;
                    if (level.getFluidState(feet).is(FluidTags.LAVA) || level.getFluidState(head).is(FluidTags.LAVA)) continue;
                    if (isFireBlock(level, feet) || isFireBlock(level, head)) continue;
                    double d = origin.distSqr(feet);
                    if (d < bestDistSq) {
                        bestDistSq = d;
                        best = feet;
                    }
                }
            }
        }
        return best;
    }

    private BlockPos findOpenWaterColumn(LocalPlayer player, ClientLevel level, int radius) {
        BlockPos origin = player.blockPosition();
        BlockPos best = null;
        double bestDistSq = Double.MAX_VALUE;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                if (dx == 0 && dz == 0) continue;
                BlockPos p = origin.offset(dx, 0, dz);
                if (!level.isLoaded(p)) continue;
                if (!level.getBlockState(p.above()).getCollisionShape(level, p.above()).isEmpty()) continue;
                boolean openUp = true;
                for (int up = 1; up <= 3; up++) {
                    BlockPos c = p.above(up);
                    if (!level.isLoaded(c)) {
                        openUp = false;
                        break;
                    }
                    if (!level.getBlockState(c).getCollisionShape(level, c).isEmpty()) {
                        openUp = false;
                        break;
                    }
                }
                if (openUp) {
                    double d = origin.distSqr(p);
                    if (d < bestDistSq) {
                        bestDistSq = d;
                        best = p;
                    }
                }
            }
        }
        return best;
    }

    // -------------------------------------------------------------------------
    // Soft reflection: Tough As Nails thirst
    // -------------------------------------------------------------------------

    private static int readToughAsNailsThirst(LocalPlayer player) {
        ensureTanReflection();
        if (tanGetThirstMethod == null || tanThirstValueMethod == null) {
            return -1;
        }
        try {
            Object thirstObj = tanGetThirstMethod.invoke(null, player);
            if (thirstObj == null) return -1;
            Object val = tanThirstValueMethod.invoke(thirstObj);
            return val instanceof Number n ? n.intValue() : -1;
        } catch (Throwable t) {
            return -1;
        }
    }

    private static int readToughAsNailsMaxThirst(LocalPlayer player) {
        ensureTanReflection();
        if (tanGetThirstMethod == null || tanMaxThirstMethod == null) {
            return 20;
        }
        try {
            Object thirstObj = tanGetThirstMethod.invoke(null, player);
            if (thirstObj == null) return 20;
            Object val = tanMaxThirstMethod.invoke(thirstObj);
            return val instanceof Number n ? n.intValue() : 20;
        } catch (Throwable t) {
            return 20;
        }
    }

    private static boolean isAgeLocked(LocalPlayer player, ItemStack stack) {
        if (player == null || stack == null || stack.isEmpty()) {
            return false;
        }
        ensureAgeLockReflection();
        Method method = ageLockIsLockedMethod;
        if (method == null) {
            return false;
        }
        try {
            return Boolean.TRUE.equals(method.invoke(null, player, stack));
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
            ageLockIsLockedMethod = cls.getMethod(
                    "isLocked", net.minecraft.world.entity.player.Player.class, ItemStack.class
            );
            LOG.info("[oalgomind.survival] Hooked OalgoCraft AgeLock API softly");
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
            Method getThirst = helper.getMethod("getThirst", net.minecraft.world.entity.player.Player.class);
            Class<?> thirstCls = getThirst.getReturnType();
            Method getVal = findNoArgMethod(thirstCls, "getThirst", "getHydration");
            Method getMax = findNoArgMethod(thirstCls, "getMaxThirst");
            tanGetThirstMethod = getThirst;
            tanThirstValueMethod = getVal;
            tanMaxThirstMethod = getMax;
            LOG.info("[oalgomind.survival] Hooked Tough As Nails thirst API softly");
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
        shieldBlocking = false;
        shieldHoldTicks = 0;
        isEating = false;
        eatingDrink = false;
        eatTicksElapsed = 0;
        eatRestoreSlot = -1;
        eatActiveItemId = "";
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
            Long prev = lastEventTick.get(reflex + ":" + action);
            if (prev != null && (nowTick - prev) < EVENT_THROTTLE_TICKS) {
                return;
            }
        }
        lastEventTick.put(reflex + ":" + action, nowTick);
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

    private static void aimInstant(LocalPlayer player, Vec3 target) {
        Vec3 eye = player.getEyePosition();
        double dx = target.x - eye.x;
        double dy = target.y - eye.y;
        double dz = target.z - eye.z;
        double horiz = Math.sqrt(dx * dx + dz * dz);
        float yaw = yawToDirectionDeg(dx, dz);
        float pitch = (float) (-Math.toDegrees(Math.atan2(dy, Math.max(0.001, horiz))));
        player.setYRot(yaw);
        player.yRotO = yaw;
        player.setXRot(Math.max(-90.0f, Math.min(90.0f, pitch)));
        player.xRotO = player.getXRot();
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
        return level.dimension().identifier().toString().equals("minecraft:the_nether");
    }

    private static boolean isFireBlock(ClientLevel level, BlockPos pos) {
        String id = BuiltInRegistries.BLOCK.getKey(level.getBlockState(pos).getBlock()).toString();
        return id.contains("fire") && !id.contains("campfire");
    }

    private static boolean canAlwaysEat(ItemStack stack) {
        FoodProperties fp = stack.get(DataComponents.FOOD);
        return fp != null && fp.canAlwaysEat();
    }

    private static boolean isTotemStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        return stack.get(DataComponents.DEATH_PROTECTION) != null
                || itemIdOf(stack).equals("minecraft:totem_of_undying");
    }

    private static boolean isShieldStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        if (stack.get(DataComponents.BLOCKS_ATTACKS) != null) return true;
        return itemIdOf(stack).contains("shield");
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return "";
        return BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
    }

    private static String entityTypeId(Entity entity) {
        if (entity == null) return "";
        return BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).toString();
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
        if (slotName == null) {
            return -1;
        }
        return switch (slotName.toLowerCase(Locale.ROOT)) {
            case "head", "helmet" -> INVENTORY_ARMOR_MENU_SLOT_HEAD;
            case "chest", "chestplate" -> INVENTORY_ARMOR_MENU_SLOT_CHEST;
            case "legs", "leggings" -> INVENTORY_ARMOR_MENU_SLOT_LEGS;
            case "feet", "boots" -> INVENTORY_ARMOR_MENU_SLOT_FEET;
            case "offhand", "shield" -> INVENTORY_OFFHAND_MENU_SLOT;
            default -> -1;
        };
    }

    private static Field resolveMoveVectorField() {
        try {
            Field f = ClientInput.class.getDeclaredField("moveVector");
            f.setAccessible(true);
            return f;
        } catch (Throwable t) {
            return null;
        }
    }

    private static void setMoveVector(ClientInput input, float left, float forward) {
        if (MOVE_VECTOR_FIELD == null) {
            return;
        }
        try {
            MOVE_VECTOR_FIELD.set(input, new Vec2(left, forward));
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
    // Internal records
    // -------------------------------------------------------------------------

    private record AudioDangerSignal(long timestampMs, String soundId, double distance, double relativeBearingDeg) {
    }

    private record EquipmentSwapResult(
            List<JsonObject> swapped,
            double scoreBefore,
            double scoreAfter,
            List<String> lockedItems
    ) {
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
