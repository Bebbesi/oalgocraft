package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.TaskManager;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Options;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityReference;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.OwnableEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.animal.allay.Allay;
import net.minecraft.world.entity.animal.equine.AbstractHorse;
import net.minecraft.world.entity.animal.golem.IronGolem;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ArrowItem;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ShieldItem;
import net.minecraft.world.item.component.ChargedProjectiles;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Unified melee, vanilla bow/crossbow, and modded firearm (TaCZ, PointBlank, JEG, NTGL)
 * combat controller for MC 26.4 / NeoForge 26.4.
 *
 * <p>Uses soft reflection for all optional firearm mods (zero compile-time mod dependencies)
 * and routes RPC mutations through {@link MindMainThreadExecutor} and {@link TaskManager}
 * when available in {@link MindContext}. Always releases held attack/use/ADS/reload/movement
 * inputs on stop, completion, failure, or cancellation.</p>
 */
public final class CombatWeaponController {
    public static final String TASK_TYPE_ENGAGE = "combat.engage";
    public static final String TASK_TYPE_SHOOT = "combat.shoot";
    public static final String TASK_TYPE_RELOAD = "combat.reload";

    // Zero-alloc line-of-fire result codes
    public static final int LOF_CLEAR = 0;
    public static final int LOF_WALL = 1;
    public static final int LOF_FRIENDLY = 2;

    // Friendly-fire safety corridor & ballistic constants
    public static final double FRIENDLY_FIRE_MARGIN_XZ = 0.55;
    public static final double FRIENDLY_FIRE_MARGIN_Y = 0.30;
    public static final double OVERSHOOT_SAFETY_BLOCKS = 2.5;
    public static final double MAX_FRIENDLY_LEAD_TICKS = 10.0;
    public static final double ARROW_DRAG = 0.99;
    public static final double FIREARM_DRAG = 0.995;
    public static final double TACTICAL_RELOAD_COVER_RATIO = 0.30;
    public static final int IFRAME_DAMAGE_THRESHOLD = 10;

    private static final double BASE_UNARMED_DAMAGE = 1.0;
    private static final double BASE_ATTACK_SPEED = 4.0;
    private static final double DEFAULT_MELEE_REACH = 3.1;
    private static final double DEFAULT_MIN_MELEE_STRENGTH = 0.9;
    private static final double DEFAULT_ENGAGE_SCAN_RADIUS = 48.0;
    private static final double MAX_LEAD_TICKS = 60.0;
    private static final double MAX_TARGET_SPEED = 1.5;
    private static final double GROUNDED_GRAVITY_EPS = -0.10;
    private static final int HOTBAR_SCAN_TTL_TICKS = 10;

    private static final Map<Item, WeaponType> ITEM_WEAPON_TYPE_CACHE = new ConcurrentHashMap<>();
    private static final ClassValue<WeaponType> CLASS_FIREARM_CACHE = new ClassValue<>() {
        @Override
        protected WeaponType computeValue(Class<?> cls) {
            return FirearmReflection.detectByClassOnly(cls);
        }
    };

    private static final Pattern GENERIC_FIREARM_PATH = Pattern.compile(
            "(^|_)(gun|rifle|pistol|revolver|shotgun|sniper|smg|lmg|carbine|blaster|minigun|"
                    + "bazooka|rocket_launcher|machine_gun|assault_rifle|handgun|firearm|dmr|pdw)(_|$)");
    private static final Pattern NON_WEAPON_PATH = Pattern.compile(
            "(^|_)(ammo|bullet|round|shell|cartridge|magazine|mag|casing|clip|box|crate|case|"
                    + "workbench|bench|table|printer|blueprint|pattern|cast|mold|template|shard|"
                    + "ingot|ore|block|attachment|scope|optic|muzzle|silencer|suppressor|stock|"
                    + "grip|barrel|laser|flashlight|skin|paint|dye|core|scrap|head|blade_part|"
                    + "repair|kit|grenade|c4|drone|armor|helmet|chestplate|leggings|boots|vest|"
                    + "harness|backpack|storage)(_|$)");
    private static final Pattern MELEE_PATH = Pattern.compile(
            "(^|_)(sword|katana|greatsword|broadsword|longsword|claymore|rapier|saber|sabre|"
                    + "scimitar|halberd|spear|glaive|lance|scythe|dagger|knife|cleaver|machete|"
                    + "warhammer|hammer|battleaxe|battle_axe|axe|mace|trident|club|flail|whip|"
                    + "gauntlet|claw|blade|swasher|mattock|kama|war_pick|sledge_hammer|"
                    + "vein_hammer|melting_pan|incinerator|meat_shredder|infernal_forge|"
                    + "tidalseeker|tidal_claws|void_forge|soul_render|astrape|ceraunus|"
                    + "annihilator|immolator|wrath_of_the_desert|gauntlet_of_guard|"
                    + "gauntlet_of_bulwark|gauntlet_of_maelstrom)(_|$)");
    private static final Pattern AMMO_ITEM_KEYWORDS = Pattern.compile(
            "(ammo|bullet|round|shell|cartridge|magazine|mag|clip|casing|bolt|arrow|slug|buckshot|cell|fusion)");

    private static final Set<String> TACZ_NAMESPACES = Set.of("tacz");
    private static final Set<String> POINTBLANK_NAMESPACES = Set.of("pointblank");
    private static final Set<String> JEG_NAMESPACES = Set.of("jeg", "jegn");
    private static final Set<String> NTGL_NAMESPACES = Set.of("ntgl", "nukateam");

    private static final AtomicLong TASK_SEQ = new AtomicLong(1);

    private final MindContext context;
    private final Set<KeyMapping> heldKeys = ConcurrentHashMap.newKeySet();
    private final Set<String> activeTaskIds = ConcurrentHashMap.newKeySet();
    private volatile boolean taczAimActive = false;
    private volatile boolean virtualMoveActive = false;

    public CombatWeaponController() {
        this(MindContext.get(), true);
    }

    public CombatWeaponController(MindContext context, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        if (registerInContext) {
            register();
        }
    }

    /** Registers this controller and all {@code combat.*} RPCs in the bound {@link MindContext}. */
    public void register() {
        context.registerService(CombatWeaponController.class, this);
        context.registerRpc("combat.engage", this::rpcEngage);
        context.registerRpc("combat.shoot", this::rpcShoot);
        context.registerRpc("combat.reload", this::rpcReload);
        context.registerRpc("combat.weapon_info", this::rpcWeaponInfo);
        context.registerRpc("combat.stop", this::rpcStop);
    }

    // -------------------------------------------------------------------------
    // Public Weapon Classification & Ballistic/Recoil Math (Pure Static)
    // -------------------------------------------------------------------------

    /** Logical weapon category used by both live combat tasks and pure unit tests. */
    public enum WeaponType {
        MELEE("vanilla"),
        BOW("vanilla"),
        CROSSBOW("vanilla"),
        SHIELD("vanilla"),
        TACZ_FIREARM("tacz"),
        POINTBLANK_FIREARM("pointblank"),
        JEG_FIREARM("jeg"),
        NTGL_FIREARM("ntgl"),
        GENERIC_FIREARM("generic"),
        OTHER("none");

        private final String modHint;

        WeaponType(String modHint) {
            this.modHint = modHint;
        }

        public String modHint() {
            return modHint;
        }

        public boolean isFirearm() {
            return this == TACZ_FIREARM
                    || this == POINTBLANK_FIREARM
                    || this == JEG_FIREARM
                    || this == NTGL_FIREARM
                    || this == GENERIC_FIREARM;
        }

        public boolean isRanged() {
            return isFirearm() || this == BOW || this == CROSSBOW;
        }

        public boolean isMelee() {
            return this == MELEE;
        }
    }

    /** Immutable snapshot of firearm inspection results produced via soft reflection. */
    public record GunInspection(
            boolean detected,
            String mod,
            String gunId,
            int ammoInMag,
            int maxAmmo,
            boolean bulletInBarrel,
            String fireMode,
            double rpm,
            boolean reloading,
            boolean aiming,
            int reloadDurationTicks,
            double bulletSpeedBlocksPerTick,
            double bulletGravityPerTickSq,
            float baseRecoilDeg,
            boolean hasInventoryAmmo,
            int inventoryAmmoCount,
            boolean onCooldown,
            String reloadKeyName,
            String aimKeyName,
            String shootKeyName
    ) {
        public static GunInspection empty(String mod) {
            return new GunInspection(false, mod, "", -1, -1, false, "semi",
                    0.0, false, false, 40, 8.0, 0.025, 0.45f, false, -1, false, "", "", "");
        }

        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("detected", detected);
            o.addProperty("mod", mod);
            o.addProperty("gunId", gunId);
            o.addProperty("ammoInMag", ammoInMag);
            o.addProperty("maxAmmo", maxAmmo);
            o.addProperty("bulletInBarrel", bulletInBarrel);
            o.addProperty("fireMode", fireMode);
            o.addProperty("rpm", rpm);
            o.addProperty("reloading", reloading);
            o.addProperty("aiming", aiming);
            o.addProperty("reloadDurationTicks", reloadDurationTicks);
            o.addProperty("bulletSpeedBlocksPerTick", bulletSpeedBlocksPerTick);
            o.addProperty("bulletGravityPerTickSq", bulletGravityPerTickSq);
            o.addProperty("baseRecoilDeg", baseRecoilDeg);
            o.addProperty("hasInventoryAmmo", hasInventoryAmmo);
            o.addProperty("inventoryAmmoCount", inventoryAmmoCount);
            o.addProperty("onCooldown", onCooldown);
            o.addProperty("reloadKey", reloadKeyName);
            o.addProperty("aimKey", aimKeyName);
            o.addProperty("shootKey", shootKeyName);
            return o;
        }
    }

    /**
     * Classifies an item ID (e.g. {@code "minecraft:netherite_sword"}, {@code "tacz:ak47"},
     * {@code "pointblank:m4a1"}, {@code "jeg:assault_rifle"}, {@code "ntgl:minigun"}) into a
     * {@link WeaponType}. Pure and safe for unit testing without Minecraft.
     */
    public static WeaponType detectWeaponType(String itemId) {
        if (itemId == null || itemId.isBlank()) {
            return WeaponType.OTHER;
        }
        String normalized = itemId.trim().toLowerCase(Locale.ROOT);
        int colon = normalized.indexOf(':');
        String ns = colon >= 0 ? normalized.substring(0, colon) : "minecraft";
        String path = colon >= 0 ? normalized.substring(colon + 1) : normalized;
        if (path.isBlank()) {
            return WeaponType.OTHER;
        }

        // Ignore ammo, magazines, workbenches, armor, attachments, parts, and blocks.
        boolean nonWeapon = NON_WEAPON_PATH.matcher(path).find()
                || (path.startsWith("ammo") && !path.contains("gun") && !path.contains("rifle"))
                || (ns.equals("tconstruct") && (path.endsWith("_head") || path.endsWith("_blade")
                || path.endsWith("_handle") || path.endsWith("_binding") || path.endsWith("_guard")
                || path.endsWith("_rod")));
        if (path.endsWith("_gun") || path.endsWith("_rifle") || path.endsWith("_pistol")
                || path.endsWith("_shotgun") || path.endsWith("_smg") || path.equals("modern_kinetic_gun")) {
            nonWeapon = false;
        }
        if (nonWeapon && !path.contains("gun_barrel_none") && !path.contains("crossbow") && !path.equals("bow")) {
            return WeaponType.OTHER;
        }

        // Explicit firearm mod namespaces (OalgoCraft includes TaCZ, PointBlank, JEG, NTGL).
        if (TACZ_NAMESPACES.contains(ns)) {
            if (path.contains("melee") || path.contains("knife") || path.contains("bayonet")) {
                return WeaponType.MELEE;
            }
            return WeaponType.TACZ_FIREARM;
        }
        if (POINTBLANK_NAMESPACES.contains(ns)) {
            if (path.contains("knife") || path.contains("melee")) {
                return WeaponType.MELEE;
            }
            return WeaponType.POINTBLANK_FIREARM;
        }
        if (JEG_NAMESPACES.contains(ns)) {
            if (path.contains("knife") || path.contains("melee")) {
                return WeaponType.MELEE;
            }
            return WeaponType.JEG_FIREARM;
        }
        if (NTGL_NAMESPACES.contains(ns)) {
            if (path.contains("knife") || path.contains("melee") || path.contains("sledge")) {
                return WeaponType.MELEE;
            }
            return WeaponType.NTGL_FIREARM;
        }

        // Shield, bow, and crossbow detection.
        if (path.equals("shield") || path.endsWith("_shield") || path.contains("buckler") || path.contains("bulwark_shield")) {
            return WeaponType.SHIELD;
        }
        if (path.contains("crossbow") && !path.contains("bolt") && !path.contains("arrow")) {
            return WeaponType.CROSSBOW;
        }
        if ((path.equals("bow") || path.endsWith("_bow") || path.contains("longbow")
                || path.contains("shortbow") || path.contains("recurve_bow") || path.contains("compound_bow"))
                && !path.contains("arrow") && !path.contains("string") && !path.contains("limb")
                && !path.contains("bowl") && !path.contains("rainbow")) {
            return WeaponType.BOW;
        }

        // Generic firearm heuristic for other weapon mods.
        if (GENERIC_FIREARM_PATH.matcher(path).find() && !path.contains("crossbow")) {
            return WeaponType.GENERIC_FIREARM;
        }

        // Melee weapon heuristic (vanilla, Tinkers' Construct, Cataclysm, etc.).
        if (MELEE_PATH.matcher(path).find()
                && !path.contains("pickaxe")
                && !path.contains("ore")
                && !path.contains("ingot")
                && !path.contains("block")
                && !path.contains("part")) {
            return WeaponType.MELEE;
        }
        if (ns.equals("tconstruct") && (path.equals("cleaver") || path.equals("broad_axe")
                || path.equals("hand_axe") || path.equals("sword") || path.equals("dagger")
                || path.equals("scythe") || path.equals("swasher") || path.equals("war_pick")
                || path.equals("sledge_hammer") || path.equals("vein_hammer") || path.equals("kama")
                || path.equals("melting_pan"))) {
            return WeaponType.MELEE;
        }
        return WeaponType.OTHER;
    }

    /** Computes nominal melee DPS from total attack damage and attack speed (swings/sec). */
    public static double computeMeleeDps(double attackDamage, double attackSpeed) {
        if (!Double.isFinite(attackDamage) || !Double.isFinite(attackSpeed)) {
            return 0.0;
        }
        return Math.max(0.0, attackDamage) * Math.max(0.1, attackSpeed);
    }

    /** Heuristic fallback DPS when an item lacks readable attribute modifiers. */
    public static double computeHeuristicMeleeDps(String itemId) {
        WeaponType type = detectWeaponType(itemId);
        if (type != WeaponType.MELEE) {
            return 0.0;
        }
        String lower = itemId.toLowerCase(Locale.ROOT);
        double tierBonus = 0.0;
        if (lower.contains("cataclysm:") || lower.contains("netherite") || lower.contains("manyullyn")
                || lower.contains("hepatizon") || lower.contains("queens_slime")) {
            tierBonus = 4.0;
        } else if (lower.contains("diamond") || lower.contains("cobalt") || lower.contains("steel")) {
            tierBonus = 3.0;
        } else if (lower.contains("iron") || lower.contains("amethyst_bronze") || lower.contains("slimesteel")) {
            tierBonus = 2.0;
        } else if (lower.contains("stone") || lower.contains("copper")) {
            tierBonus = 1.0;
        }
        if (lower.contains("cleaver") || lower.contains("greatsword") || lower.contains("warhammer")
                || lower.contains("battleaxe") || lower.contains("incinerator") || lower.contains("annihilator")) {
            return computeMeleeDps(7.0 + tierBonus * 1.4, 1.0);
        }
        if (lower.contains("mace")) {
            return computeMeleeDps(6.0 + tierBonus, 0.6);
        }
        if (lower.contains("axe")) {
            return computeMeleeDps(6.0 + tierBonus, 1.0);
        }
        if (lower.contains("trident")) {
            return computeMeleeDps(9.0, 1.1);
        }
        if (lower.contains("dagger") || lower.contains("knife")) {
            return computeMeleeDps(3.0 + tierBonus * 0.7, 2.2);
        }
        return computeMeleeDps(4.0 + tierBonus, 1.6);
    }

    /**
     * Checks whether a keybinding name/category belongs to the given firearm mod and matches one
     * of the requested action keywords, rejecting cross-mod fuzzy collisions (such as
     * {@code key.pointblack.scope_switch} or {@code key.goety.ceaseFire}) and unrelated actions.
     */
    public static boolean matchesModKeyMapping(
            String keyName, String category, String modHint, String... keywords
    ) {
        if (keyName == null || keyName.isBlank() || keywords == null || keywords.length == 0) {
            return false;
        }
        String name = keyName.toLowerCase(Locale.ROOT);
        String cat = category != null ? category.toLowerCase(Locale.ROOT) : "";
        if (name.contains("narrator") || name.contains("resource")
                || name.contains("scope_switch") || name.contains("ceasefire") || name.contains("cease_fire")
                || name.contains("firemode") || name.contains("fire_mode") || name.contains("fire_select")
                || name.contains("friendly_fire") || name.contains("campfire") || name.contains("firewall")
                || name.contains("firework") || name.contains("reloader") || name.contains("reload_all")) {
            return false;
        }
        String hint = modHint != null ? modHint.toLowerCase(Locale.ROOT) : "";
        if (hint.isEmpty() || "generic".equals(hint) || "none".equals(hint) || "vanilla".equals(hint)) {
            return false;
        }
        boolean belongsToMod = name.contains(hint) || cat.contains(hint);
        if (!belongsToMod && "pointblank".equals(hint)) {
            // PointBlank registers its lang/key names with the upstream typo "key.pointblack.*".
            belongsToMod = name.contains("pointblack") || cat.contains("pointblack");
        } else if (!belongsToMod && "jeg".equals(hint)) {
            belongsToMod = name.contains("jegn") || cat.contains("jegn");
        } else if (!belongsToMod && "ntgl".equals(hint)) {
            belongsToMod = name.contains("nukateam") || cat.contains("nukateam");
        }
        if (!belongsToMod) {
            return false;
        }
        for (String kw : keywords) {
            if (kw != null && !kw.isBlank() && name.contains(kw.toLowerCase(Locale.ROOT))) {
                return true;
            }
        }
        return false;
    }

    /** Normalizes an arbitrary fire mode name into {@code "semi"}, {@code "burst"}, or {@code "auto"}. */
    public static String normalizeFireMode(String raw) {
        if (raw == null || raw.isBlank()) {
            return "semi";
        }
        String u = raw.trim().toUpperCase(Locale.ROOT);
        if (u.contains("AUTO") && !u.contains("SEMI")) {
            return "auto";
        }
        if (u.contains("BURST")) {
            return "burst";
        }
        return "semi";
    }

    /** Converts RPM (rounds per minute) to inter-shot interval in milliseconds. */
    public static long computeShotIntervalMs(double rpm) {
        if (!Double.isFinite(rpm) || rpm <= 0.0) {
            return 250L;
        }
        return Math.max(25L, Math.round(60_000.0 / rpm));
    }

    /** Converts RPM (rounds per minute) to inter-shot interval in Minecraft client ticks (20 TPS). */
    public static int computeShotIntervalTicks(double rpm) {
        if (!Double.isFinite(rpm) || rpm <= 0.0) {
            return 5;
        }
        return Math.max(1, (int) Math.ceil(1200.0 / rpm));
    }

    /** Wraps yaw degrees into {@code [-180, 180]}. */
    public static float wrapDegrees(float deg) {
        float w = deg % 360.0f;
        if (w >= 180.0f) {
            w -= 360.0f;
        }
        if (w < -180.0f) {
            w += 360.0f;
        }
        return w;
    }

    /** Clamps pitch degrees into Minecraft's valid {@code [-90, 90]} range. */
    public static float clampPitch(float pitch) {
        if (!Float.isFinite(pitch)) {
            return 0.0f;
        }
        return Math.max(-90.0f, Math.min(90.0f, pitch));
    }

    /**
     * Computes Minecraft yaw/pitch degrees from eye position {@code (sx, sy, sz)}
     * toward target point {@code (tx, ty, tz)}.
     */
    public static float[] computeAimAngles(double sx, double sy, double sz, double tx, double ty, double tz) {
        double dx = tx - sx;
        double dy = ty - sy;
        double dz = tz - sz;
        double horiz = Math.hypot(dx, dz);
        float yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(dz, dx)) - 90.0f);
        float pitch = clampPitch((float) -Math.toDegrees(Math.atan2(dy, Math.max(1e-9, horiz))));
        return new float[]{yaw, pitch};
    }

    /**
     * Solves exact constant-velocity target lead intercept point using the closed-form quadratic
     * intercept equation (with safe non-diverging fallback for receding targets).
     *
     * @return {@code double[]{leadX, leadY, leadZ, timeOfFlightTicks}}
     */
    public static double[] computeLeadPosition(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double tvx, double tvy, double tvz,
            double projectileSpeed
    ) {
        double[] out = new double[4];
        computeLeadPositionInto(sx, sy, sz, tx, ty, tz, tvx, tvy, tvz, projectileSpeed, out);
        return out;
    }

    /**
     * Zero-allocation variant of {@link #computeLeadPosition} writing
     * {@code {leadX, leadY, leadZ, timeOfFlightTicks}} into {@code out[0..3]}.
     */
    public static void computeLeadPositionInto(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double tvx, double tvy, double tvz,
            double projectileSpeed,
            double[] out
    ) {
        if (out == null || out.length < 4) {
            return;
        }
        if (!Double.isFinite(projectileSpeed) || projectileSpeed <= 1e-4
                || !Double.isFinite(sx) || !Double.isFinite(sy) || !Double.isFinite(sz)
                || !Double.isFinite(tx) || !Double.isFinite(ty) || !Double.isFinite(tz)) {
            out[0] = tx;
            out[1] = ty;
            out[2] = tz;
            out[3] = 0.0;
            return;
        }
        double vx = Double.isFinite(tvx) ? clamp(tvx, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double vy = Double.isFinite(tvy) ? clamp(tvy, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double vz = Double.isFinite(tvz) ? clamp(tvz, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double dx = tx - sx;
        double dy = ty - sy;
        double dz = tz - sz;
        double distSq = dx * dx + dy * dy + dz * dz;
        if (distSq < 1e-8) {
            out[0] = tx;
            out[1] = ty;
            out[2] = tz;
            out[3] = 0.0;
            return;
        }
        double vSq = vx * vx + vy * vy + vz * vz;
        double tof;
        if (vSq < 1e-10) {
            tof = clamp(Math.sqrt(distSq) / projectileSpeed, 0.0, 100.0);
        } else {
            // Exact quadratic: (v_t^2 - s^2) t^2 + 2*(d.v_t) t + d^2 = 0
            double a = vSq - projectileSpeed * projectileSpeed;
            double b = 2.0 * (dx * vx + dy * vy + dz * vz);
            double c = distSq;
            if (Math.abs(a) < 1e-8) {
                tof = b < -1e-8 ? clamp(-c / b, 0.0, 100.0) : clamp(Math.sqrt(distSq) / projectileSpeed, 0.0, 100.0);
            } else {
                double disc = b * b - 4.0 * a * c;
                if (disc < 0.0) {
                    tof = clamp(Math.sqrt(distSq) / projectileSpeed, 0.0, 100.0);
                } else {
                    double sqrtDisc = Math.sqrt(disc);
                    double t1 = (-b - sqrtDisc) / (2.0 * a);
                    double t2 = (-b + sqrtDisc) / (2.0 * a);
                    double best = Double.POSITIVE_INFINITY;
                    if (t1 > 0.0 && t1 < best) best = t1;
                    if (t2 > 0.0 && t2 < best) best = t2;
                    tof = Double.isFinite(best)
                            ? clamp(best, 0.0, 100.0)
                            : clamp(Math.sqrt(distSq) / projectileSpeed, 0.0, 100.0);
                }
            }
        }
        out[0] = tx + vx * tof;
        out[1] = ty + vy * tof;
        out[2] = tz + vz * tof;
        out[3] = tof;
    }

    /**
     * Zero-allocation discrete Minecraft drag + gravity ballistic lead solver for bows, crossbows,
     * tridents, and modded firearms. Solves {@code pos += vel; vel *= drag; vel.y -= gravity}
     * via safeguarded Newton-bisection and writes {@code {yawDeg, pitchDeg}} into {@code outYawPitch}
     * and {@code {leadX, leadY, leadZ, flightTicks}} into {@code outLeadPosTof}.
     *
     * @return {@code true} when target is physically reachable and angles are finite
     */
    public static boolean solveBallisticAim(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double tvx, double tvy, double tvz,
            double projectileSpeed, double gravityPerTickSq, double dragPerTick,
            float[] outYawPitch,
            double[] outLeadPosTof
    ) {
        if (!Double.isFinite(sx) || !Double.isFinite(sy) || !Double.isFinite(sz)
                || !Double.isFinite(tx) || !Double.isFinite(ty) || !Double.isFinite(tz)
                || !Double.isFinite(projectileSpeed) || projectileSpeed <= 0.20) {
            return false;
        }
        double dx0 = tx - sx;
        double dy0 = ty - sy;
        double dz0 = tz - sz;
        double rawDist = Math.sqrt(dx0 * dx0 + dy0 * dy0 + dz0 * dz0);
        if (rawDist < 1e-4) {
            return false;
        }

        double speed = Math.max(0.25, projectileSpeed);
        double g = Double.isFinite(gravityPerTickSq) ? Math.max(0.0, gravityPerTickSq) : 0.0;
        double drag = Double.isFinite(dragPerTick) ? clamp(dragPerTick, 0.20, 1.0) : ARROW_DRAG;
        double vx = Double.isFinite(tvx) ? clamp(tvx, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double vy = Double.isFinite(tvy) ? clamp(tvy, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) * 0.45 : 0.0;
        double vz = Double.isFinite(tvz) ? clamp(tvz, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;

        double oneMinusDrag = 1.0 - drag;
        boolean hasDrag = oneMinusDrag > 1e-7;
        double lnDrag = hasDrag ? Math.log(drag) : 0.0;
        double invOneMinusDrag = hasDrag ? (1.0 / oneMinusDrag) : 0.0;
        double gOverOneMinusDrag = hasDrag ? (g * invOneMinusDrag) : 0.0;

        double t = clamp(rawDist / speed, 0.01, MAX_LEAD_TICKS);
        double tPos = 0.0;
        double tNeg = Double.NaN;
        double solvedT = Double.NaN;

        for (int iter = 0; iter < 12; iter++) {
            double s;
            double dS;
            double gravDrop;
            double dGrav;
            if (hasDrag) {
                double p = Math.exp(t * lnDrag);
                s = (1.0 - p) * invOneMinusDrag;
                dS = (-p * lnDrag) * invOneMinusDrag;
                if (g > 1e-9 && t > 1.0) {
                    gravDrop = Math.max(0.0, gOverOneMinusDrag * (t - s));
                    dGrav = gravDrop > 0.0 ? gOverOneMinusDrag * (1.0 - dS) : 0.0;
                } else {
                    gravDrop = 0.0;
                    dGrav = 0.0;
                }
            } else {
                s = t;
                dS = 1.0;
                if (g > 1e-9 && t > 1.0) {
                    gravDrop = 0.5 * g * t * (t - 1.0);
                    dGrav = g * (t - 0.5);
                } else {
                    gravDrop = 0.0;
                    dGrav = 0.0;
                }
            }
            double rx = dx0 + vx * t;
            double ry = dy0 + vy * t + gravDrop;
            double rz = dz0 + vz * t;
            double reqDist = Math.sqrt(rx * rx + ry * ry + rz * rz);
            double h = reqDist - speed * s;
            if (Math.abs(h) < 1e-5) {
                solvedT = t;
                break;
            }
            double dReq = reqDist > 1e-9 ? (rx * vx + ry * (vy + dGrav) + rz * vz) / reqDist : 0.0;
            double dh = dReq - speed * dS;
            if (h <= 0.0) {
                tNeg = t;
            } else if (dh < -1e-7 && (Double.isNaN(tNeg) || t < tNeg)) {
                tPos = Math.max(tPos, t);
            }
            if (!Double.isNaN(tNeg)) {
                if (tNeg - tPos < 1e-5) {
                    solvedT = 0.5 * (tPos + tNeg);
                    break;
                }
                double newton = Math.abs(dh) > 1e-8 ? (t - h / dh) : Double.NaN;
                t = (Double.isFinite(newton) && newton > tPos + 1e-7 && newton < tNeg - 1e-7)
                        ? newton : 0.5 * (tPos + tNeg);
            } else if (dh < -1e-7) {
                double next = clamp(t + clamp(-h / dh, 0.02, Math.max(1.5, t * 1.5)), 0.01, MAX_LEAD_TICKS);
                if (Math.abs(next - t) < 1e-6) {
                    break;
                }
                t = next;
            } else {
                double probe = 0.5 * (tPos + t);
                if (probe <= tPos + 1e-4 || iter >= 8) {
                    break;
                }
                t = probe;
            }
        }
        if (Double.isNaN(solvedT) && !Double.isNaN(tNeg)) {
            solvedT = 0.5 * (tPos + tNeg);
        }

        boolean reachable = Double.isFinite(solvedT);
        double finalT = reachable ? solvedT : clamp(rawDist / speed, 0.01, MAX_LEAD_TICKS);
        double predX = tx + vx * finalT;
        double predY = ty + vy * finalT;
        double predZ = tz + vz * finalT;
        double dx = predX - sx;
        double dy = predY - sy;
        double dz = predZ - sz;

        float yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(-dx, dz)));
        float pitch;
        if (!reachable) {
            double horiz = Math.hypot(dx, dz);
            pitch = horiz < 1e-4 ? (dy >= 0.0 ? -89.0f : 89.0f) : -45.0f;
        } else {
            double s = hasDrag ? (1.0 - Math.exp(finalT * lnDrag)) * invOneMinusDrag : finalT;
            double gravDrop = (g > 1e-9 && finalT > 1.0)
                    ? (hasDrag ? Math.max(0.0, gOverOneMinusDrag * (finalT - s)) : 0.5 * g * finalT * (finalT - 1.0))
                    : 0.0;
            double invS = 1.0 / Math.max(1e-6, s);
            double vx0 = dx * invS;
            double vy0 = (dy + gravDrop) * invS;
            double vz0 = dz * invS;
            double horizVel = Math.hypot(vx0, vz0);
            pitch = clampPitch((float) -Math.toDegrees(
                    horizVel < 1e-6 ? (vy0 >= 0.0 ? Math.PI * 0.5 : -Math.PI * 0.5) : Math.atan2(vy0, horizVel)));
        }

        if (outYawPitch != null && outYawPitch.length >= 2) {
            outYawPitch[0] = yaw;
            outYawPitch[1] = pitch;
        }
        if (outLeadPosTof != null && outLeadPosTof.length >= 4) {
            outLeadPosTof[0] = predX;
            outLeadPosTof[1] = predY;
            outLeadPosTof[2] = predZ;
            outLeadPosTof[3] = finalT;
        }
        return reachable;
    }

    /**
     * Exact zero-allocation 3D slab intersection test between segment {@code P0 -> P1} and AABB.
     */
    public static boolean segmentIntersectsBox(
            double x0, double y0, double z0,
            double x1, double y1, double z1,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ
    ) {
        double tMin = 0.0;
        double tMax = 1.0;

        double dx = x1 - x0;
        if (Math.abs(dx) < 1e-9) {
            if (x0 < minX || x0 > maxX) return false;
        } else {
            double inv = 1.0 / dx;
            double t1 = (minX - x0) * inv;
            double t2 = (maxX - x0) * inv;
            if (t1 > t2) { double tmp = t1; t1 = t2; t2 = tmp; }
            if (t1 > tMin) tMin = t1;
            if (t2 < tMax) tMax = t2;
            if (tMin > tMax) return false;
        }

        double dy = y1 - y0;
        if (Math.abs(dy) < 1e-9) {
            if (y0 < minY || y0 > maxY) return false;
        } else {
            double inv = 1.0 / dy;
            double t1 = (minY - y0) * inv;
            double t2 = (maxY - y0) * inv;
            if (t1 > t2) { double tmp = t1; t1 = t2; t2 = tmp; }
            if (t1 > tMin) tMin = t1;
            if (t2 < tMax) tMax = t2;
            if (tMin > tMax) return false;
        }

        double dz = z1 - z0;
        if (Math.abs(dz) < 1e-9) {
            if (z0 < minZ || z0 > maxZ) return false;
        } else {
            double inv = 1.0 / dz;
            double t1 = (minZ - z0) * inv;
            double t2 = (maxZ - z0) * inv;
            if (t1 > t2) { double tmp = t1; t1 = t2; t2 = tmp; }
            if (t1 > tMin) tMin = t1;
            if (t2 < tMax) tMax = t2;
            if (tMin > tMax) return false;
        }
        return tMax >= 0.0 && tMin <= 1.0;
    }

    /**
     * Pure-Java moving-friendly corridor check (current + velocity-swept safety-inflated AABB).
     */
    public static boolean isFriendlyInLineOfFire(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double fx, double feetY, double fz,
            double fvx, double fvy, double fvz,
            double halfWidth, double height,
            double projectileSpeed
    ) {
        double r = Math.max(0.3, halfWidth) + FRIENDLY_FIRE_MARGIN_XZ;
        double h = Math.max(0.5, height);
        double minX = fx - r;
        double minY = feetY - FRIENDLY_FIRE_MARGIN_Y;
        double minZ = fz - r;
        double maxX = fx + r;
        double maxY = feetY + h + FRIENDLY_FIRE_MARGIN_Y;
        double maxZ = fz + r;
        if (segmentIntersectsBox(sx, sy, sz, tx, ty, tz, minX, minY, minZ, maxX, maxY, maxZ)) {
            return true;
        }
        double cvx = Double.isFinite(fvx) ? clamp(fvx, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double cvy = Double.isFinite(fvy) ? clamp(fvy, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        double cvz = Double.isFinite(fvz) ? clamp(fvz, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) : 0.0;
        if (cvx * cvx + cvy * cvy + cvz * cvz < 1e-5) {
            return false;
        }
        double safeSpd = Double.isFinite(projectileSpeed) ? Math.max(0.5, projectileSpeed) : 3.0;
        double adx = fx - sx;
        double ady = feetY + h * 0.5 - sy;
        double adz = fz - sz;
        double tCross = clamp(Math.sqrt(adx * adx + ady * ady + adz * adz) / safeSpd, 0.5, MAX_FRIENDLY_LEAD_TICKS);
        double dx = cvx * tCross;
        double dy = cvy * 0.5 * tCross;
        double dz = cvz * tCross;
        if (dx < 0.0) minX += dx; else maxX += dx;
        if (dy < 0.0) minY += dy; else maxY += dy;
        if (dz < 0.0) minZ += dz; else maxZ += dz;
        return segmentIntersectsBox(sx, sy, sz, tx, ty, tz, minX, minY, minZ, maxX, maxY, maxZ);
    }

    /**
     * Pure-Java tactical reload policy: reloads when empty, or opportunistically when cover/LOS
     * blocks firing and magazine is {@code <= 30%}, without interrupting a finishing shot.
     */
    public static boolean shouldTacticalReload(
            int ammoInMag,
            int maxAmmo,
            boolean bulletInBarrel,
            boolean hasReserveAmmo,
            boolean reloading,
            boolean losBlockedOrCover,
            boolean targetLowHp
    ) {
        if (reloading || !hasReserveAmmo) {
            return false;
        }
        if (ammoInMag == 0 && !bulletInBarrel) {
            return true;
        }
        if (ammoInMag < 0 || maxAmmo <= 1 || ammoInMag >= maxAmmo) {
            return false;
        }
        if (losBlockedOrCover && !targetLowHp) {
            int threshold = Math.max(1, (int) Math.floor(maxAmmo * TACTICAL_RELOAD_COVER_RATIO));
            return ammoInMag <= threshold;
        }
        return false;
    }

    /**
     * Pure-Java i-frame conservation guard for full-draw bows &amp; crossbows so arrows do not
     * bounce off a target's active damage-immunity window.
     */
    public static boolean shouldDelayBowReleaseForIframes(int targetInvulnerableTime, double flightTicks) {
        int remaining = targetInvulnerableTime - IFRAME_DAMAGE_THRESHOLD;
        if (remaining <= 1) {
            return false;
        }
        double safeFlight = Double.isFinite(flightTicks) ? Math.max(0.0, flightTicks) : 0.0;
        return remaining > Math.ceil(safeFlight) + 1.0;
    }

    /**
     * Pure-Java burst cadence calculator: preserves base RPM at close range, adds short recoil-reset
     * pauses on burst/auto weapons at medium-to-long ranges ({@code > 18m}) to conserve ammo.
     */
    public static long computeBurstDelayMs(String fireMode, double rpm, int consecutiveShots, double distanceBlocks) {
        long baseMs = computeShotIntervalMs(rpm);
        String mode = normalizeFireMode(fireMode);
        if ("burst".equals(mode) && consecutiveShots > 0 && consecutiveShots % 3 == 0) {
            return Math.max(baseMs, 260L);
        }
        if ("auto".equals(mode) && Double.isFinite(distanceBlocks) && distanceBlocks > 18.0
                && consecutiveShots > 0 && consecutiveShots % 4 == 0) {
            return Math.max(baseMs, distanceBlocks > 30.0 ? 220L : 150L);
        }
        return baseMs;
    }

    /**
     * Zero-allocation smoothed target velocity estimator stripping Minecraft's grounded
     * {@code -0.0784} gravity artifact.
     */
    public static void estimateTargetVelocity(
            boolean onGround,
            double dmX, double dmY, double dmZ,
            boolean hasPosDelta,
            double posVx, double posVy, double posVz,
            boolean hasPrevEma,
            double prevEmaVx, double prevEmaVy, double prevEmaVz,
            double[] outVel
    ) {
        if (outVel == null || outVel.length < 3) {
            return;
        }
        double cx = Double.isFinite(dmX) ? dmX : 0.0;
        double cy = Double.isFinite(dmY) ? dmY : 0.0;
        double cz = Double.isFinite(dmZ) ? dmZ : 0.0;
        if (onGround && cy < 0.0 && cy >= GROUNDED_GRAVITY_EPS) {
            cy = 0.0;
        }
        double rvx = cx;
        double rvy = cy;
        double rvz = cz;
        if (hasPosDelta && Double.isFinite(posVx) && Double.isFinite(posVy) && Double.isFinite(posVz)) {
            double posH2 = posVx * posVx + posVz * posVz;
            if (posH2 <= 3.24 && Math.abs(posVy) <= 1.8) {
                double dmH2 = cx * cx + cz * cz;
                if (dmH2 < 1e-5 && posH2 > 1e-5) {
                    rvx = posVx;
                    rvy = onGround ? 0.0 : posVy;
                    rvz = posVz;
                } else {
                    rvx = posVx * 0.65 + cx * 0.35;
                    rvy = onGround ? 0.0 : (posVy * 0.50 + cy * 0.50);
                    rvz = posVz * 0.65 + cz * 0.35;
                }
            }
        }
        if (hasPrevEma && Double.isFinite(prevEmaVx) && Double.isFinite(prevEmaVy) && Double.isFinite(prevEmaVz)) {
            rvx = prevEmaVx * 0.40 + rvx * 0.60;
            rvy = prevEmaVy * 0.40 + rvy * 0.60;
            rvz = prevEmaVz * 0.40 + rvz * 0.60;
        }
        outVel[0] = clamp(rvx, -MAX_TARGET_SPEED, MAX_TARGET_SPEED);
        outVel[1] = clamp(rvy, -MAX_TARGET_SPEED, MAX_TARGET_SPEED);
        outVel[2] = clamp(rvz, -MAX_TARGET_SPEED, MAX_TARGET_SPEED);
    }

    /** Zero-allocation default projectile speed (blocks/tick) for a weapon type. */
    public static double defaultSpeed(WeaponType type) {
        if (type == null) return 0.0;
        return switch (type) {
            case BOW -> 3.0;
            case CROSSBOW -> 3.15;
            case TACZ_FIREARM -> 12.0;
            case POINTBLANK_FIREARM -> 15.0;
            case JEG_FIREARM -> 8.0;
            case NTGL_FIREARM, GENERIC_FIREARM -> 10.0;
            default -> 0.0;
        };
    }

    /** Zero-allocation default projectile gravity (blocks/tick²) for a weapon type. */
    public static double defaultGravity(WeaponType type) {
        if (type == null) return 0.0;
        return switch (type) {
            case BOW, CROSSBOW -> 0.05;
            case TACZ_FIREARM, NTGL_FIREARM, GENERIC_FIREARM -> 0.025;
            case POINTBLANK_FIREARM -> 0.015;
            case JEG_FIREARM -> 0.03;
            default -> 0.0;
        };
    }

    /** Zero-allocation default per-tick air drag factor for a weapon type. */
    public static double defaultDrag(WeaponType type) {
        if (type == null) return 1.0;
        return switch (type) {
            case BOW, CROSSBOW -> ARROW_DRAG;
            case TACZ_FIREARM, POINTBLANK_FIREARM, JEG_FIREARM, NTGL_FIREARM, GENERIC_FIREARM -> FIREARM_DRAG;
            default -> 1.0;
        };
    }

    private static double clamp(double v, double min, double max) {
        return Math.max(min, Math.min(max, v));
    }

    /**
     * Computes exact ballistic pitch (in Minecraft degrees, negative = aiming up) for a projectile
     * launched at horizontal distance {@code horizDist} and height delta {@code dy} with speed
     * (blocks/tick) and gravity (blocks/tick²). Chooses the lower-arc trajectory when in range.
     */
    public static float computeBallisticArcPitch(double horizDist, double dy, double speed, double gravity) {
        double h = Math.max(1e-6, horizDist);
        if (!Double.isFinite(speed) || speed <= 1e-4 || !Double.isFinite(gravity) || gravity <= 1e-6) {
            return clampPitch((float) -Math.toDegrees(Math.atan2(dy, h)));
        }
        double v2 = speed * speed;
        double v4 = v2 * v2;
        double disc = v4 - gravity * (gravity * h * h + 2.0 * dy * v2);
        if (disc < 0.0) {
            return -45.0f;
        }
        double tanTheta = (v2 - Math.sqrt(disc)) / (gravity * h);
        return clampPitch((float) -Math.toDegrees(Math.atan(tanTheta)));
    }

    /**
     * Combined moving-target lead + gravity-arc pitch solver (pure static for unit tests).
     *
     * @return Minecraft pitch in degrees ({@code -90..+90}, negative = aiming upward)
     */
    public static float computeBallisticLeadPitch(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double tvx, double tvy, double tvz,
            double projectileSpeed, double gravity
    ) {
        double[] lead = computeLeadPosition(sx, sy, sz, tx, ty, tz, tvx, tvy, tvz, projectileSpeed);
        double horiz = Math.hypot(lead[0] - sx, lead[2] - sz);
        double dy = lead[1] - sy;
        return computeBallisticArcPitch(horiz, dy, projectileSpeed, gravity);
    }

    /**
     * Computes subtle downward pitch compensation (positive degrees in Minecraft) to counteract
     * upward firearm recoil during consecutive shots.
     */
    public static float computeRecoilCompensationPitch(
            WeaponType type, int consecutiveShot, boolean ads, float baseRecoilDeg
    ) {
        if (type == null || !type.isFirearm()) {
            return 0.0f;
        }
        float base = Float.isFinite(baseRecoilDeg) && baseRecoilDeg > 0.0f
                ? baseRecoilDeg
                : switch (type) {
                    case TACZ_FIREARM -> 0.45f;
                    case POINTBLANK_FIREARM -> 0.40f;
                    case JEG_FIREARM -> 0.50f;
                    case NTGL_FIREARM -> 0.42f;
                    default -> 0.45f;
                };
        float adsFactor = ads ? 0.65f : 1.0f;
        int shot = Math.max(0, consecutiveShot);
        float decay = 1.0f / (1.0f + 0.08f * Math.min(shot, 10));
        return Math.max(0.0f, Math.min(4.5f, base * adsFactor * decay));
    }

    /** Returns default projectile speed (blocks/tick) and gravity (blocks/tick²) for a weapon type. */
    public static double[] defaultBallistics(WeaponType type) {
        return switch (type) {
            case BOW -> new double[]{3.0, 0.05};
            case CROSSBOW -> new double[]{3.15, 0.05};
            case TACZ_FIREARM -> new double[]{12.0, 0.025};
            case POINTBLANK_FIREARM -> new double[]{15.0, 0.015};
            case JEG_FIREARM -> new double[]{8.0, 0.03};
            case NTGL_FIREARM -> new double[]{10.0, 0.025};
            case GENERIC_FIREARM -> new double[]{10.0, 0.025};
            default -> new double[]{0.0, 0.0};
        };
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcWeaponInfo(JsonObject params) throws Exception {
        return callOnMainThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.player == null) {
                return JsonUtil.err("NO_PLAYER", "Player is not in a world");
            }
            LocalPlayer player = mc.player;
            int requestedSlot = JsonUtil.getInt(params, "slot", -1);
            Inventory inv = player.getInventory();
            ItemStack stack = requestedSlot >= 0 && requestedSlot < inv.getContainerSize()
                    ? inv.getItem(requestedSlot)
                    : player.getMainHandItem();
            int slot = requestedSlot >= 0 ? requestedSlot : inv.getSelectedSlot();
            return buildWeaponInfoJson(mc, player, stack, slot);
        });
    }

    private JsonObject rpcEngage(JsonObject params) throws Exception {
        String weaponMode = JsonUtil.getString(params, "weaponMode", "auto").toLowerCase(Locale.ROOT);
        int maxTicks = Math.max(10, Math.min(2400, JsonUtil.getInt(params, "maxTicks", 300)));
        String uuidStr = firstNonBlank(
                JsonUtil.getString(params, "entityUuid", ""),
                JsonUtil.getString(params, "targetUuid", ""),
                JsonUtil.getString(params, "uuid", ""));
        int entityId = JsonUtil.getInt(params, "entityId", -1);
        double maxRange = Math.max(3.0, Math.min(96.0, JsonUtil.getDouble(params, "maxRange", DEFAULT_ENGAGE_SCAN_RADIUS)));
        boolean jumpCrit = JsonUtil.getBool(params, "jumpCrit", true);
        boolean useShield = JsonUtil.getBool(params, "useShield", true);
        boolean strafe = JsonUtil.getBool(params, "strafe", true);
        boolean ads = JsonUtil.getBool(params, "ads", true);
        String aimPoint = JsonUtil.getString(params, "aimPoint", "head").toLowerCase(Locale.ROOT);
        String fireModeOverride = JsonUtil.getString(params, "fireMode", "");
        boolean reloadIfEmpty = JsonUtil.getBool(params, "reloadIfEmpty", true);
        boolean recoilComp = JsonUtil.getBool(params, "recoilComp", true);
        double minAttackStrength = Math.max(0.5, Math.min(1.0,
                JsonUtil.getDouble(params, "minAttackStrength", DEFAULT_MIN_MELEE_STRENGTH)));

        UUID parsedUuid = parseUuid(uuidStr);

        return callOnMainThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Client player/level/gameMode unavailable");
            }
            LivingEntity target = resolveTargetEntity(mc, mc.player, parsedUuid, entityId, maxRange, true);
            if (target == null) {
                return JsonUtil.err("NO_TARGET", "No matching living target entity found within range " + maxRange);
            }

            EngageTask task = new EngageTask(
                    nextTaskId("engage"), target.getUUID(), weaponMode, maxTicks,
                    jumpCrit, useShield, strafe, ads, aimPoint, fireModeOverride,
                    reloadIfEmpty, recoilComp, minAttackStrength, maxRange);
            String taskId = submitTask(task, true);

            JsonObject out = JsonUtil.ok();
            out.addProperty("taskId", taskId);
            out.addProperty("targetUuid", target.getUUID().toString());
            out.addProperty("targetEntityId", target.getId());
            out.addProperty("targetType", entityTypeId(target));
            out.addProperty("weaponMode", weaponMode);
            out.addProperty("maxTicks", maxTicks);
            out.addProperty("distance", mc.player.distanceTo(target));
            return out;
        });
    }

    private JsonObject rpcShoot(JsonObject params) throws Exception {
        String uuidStr = firstNonBlank(
                JsonUtil.getString(params, "entityUuid", ""),
                JsonUtil.getString(params, "targetUuid", ""),
                JsonUtil.getString(params, "uuid", ""));
        int entityId = JsonUtil.getInt(params, "entityId", -1);
        boolean hasCoords = params != null && params.has("x") && params.has("y") && params.has("z");
        double tx = JsonUtil.getDouble(params, "x", 0.0);
        double ty = JsonUtil.getDouble(params, "y", 0.0);
        double tz = JsonUtil.getDouble(params, "z", 0.0);
        int rounds = Math.max(1, Math.min(200, JsonUtil.getInt(params, "rounds", 1)));
        boolean ads = JsonUtil.getBool(params, "ads", true);
        String fireModeOverride = JsonUtil.getString(params, "fireMode", "");
        String aimPoint = JsonUtil.getString(params, "aimPoint", "head").toLowerCase(Locale.ROOT);
        int maxTicks = Math.max(20, Math.min(1200, JsonUtil.getInt(params, "maxTicks", Math.max(120, rounds * 15))));
        boolean recoilComp = JsonUtil.getBool(params, "recoilComp", true);
        boolean reloadIfEmpty = JsonUtil.getBool(params, "reloadIfEmpty", true);
        double rpmOverride = JsonUtil.getDouble(params, "rpm", 0.0);

        UUID parsedUuid = parseUuid(uuidStr);

        return callOnMainThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Client player/level/gameMode unavailable");
            }
            LivingEntity target = null;
            if (parsedUuid != null || entityId >= 0 || !hasCoords) {
                target = resolveTargetEntity(mc, mc.player, parsedUuid, entityId, 96.0, false);
            }
            if (target == null && !hasCoords) {
                return JsonUtil.err("INVALID_PARAMS", "Provide target entityUuid/entityId or x,y,z coordinates");
            }

            // Auto-select ranged weapon if player is not currently holding one.
            ItemStack main = mc.player.getMainHandItem();
            WeaponType wt = detectWeaponType(mc.player, main);
            if (!wt.isRanged()) {
                int rangedSlot = findBestRangedHotbarSlot(mc.player, "ranged");
                if (rangedSlot >= 0) {
                    selectHotbarSlot(mc.player, rangedSlot);
                    wt = detectWeaponType(mc.player, mc.player.getMainHandItem());
                }
            }
            if (!wt.isRanged()) {
                return JsonUtil.err("NO_RANGED_WEAPON", "No bow, crossbow, or modded firearm found in hotbar");
            }

            ShootTask task = new ShootTask(
                    nextTaskId("shoot"),
                    target != null ? target.getUUID() : null,
                    hasCoords, new Vec3(tx, ty, tz),
                    rounds, ads, fireModeOverride, aimPoint,
                    maxTicks, recoilComp, reloadIfEmpty, rpmOverride);
            String taskId = submitTask(task, true);

            JsonObject out = JsonUtil.ok();
            out.addProperty("taskId", taskId);
            out.addProperty("weaponType", wt.name());
            out.addProperty("mod", wt.modHint());
            out.addProperty("rounds", rounds);
            out.addProperty("ads", ads);
            if (target != null) {
                out.addProperty("targetUuid", target.getUUID().toString());
            } else {
                out.addProperty("x", tx);
                out.addProperty("y", ty);
                out.addProperty("z", tz);
            }
            return out;
        });
    }

    private JsonObject rpcReload(JsonObject params) throws Exception {
        boolean wait = JsonUtil.getBool(params, "wait", false);
        boolean force = JsonUtil.getBool(params, "force", false);
        int timeoutTicks = Math.max(10, Math.min(300, JsonUtil.getInt(params, "timeoutTicks", 100)));

        return callOnMainThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null || mc.player == null || mc.level == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Client player/level unavailable");
            }
            LocalPlayer player = mc.player;
            ItemStack main = player.getMainHandItem();
            WeaponType wt = detectWeaponType(player, main);
            if (!wt.isFirearm()) {
                return JsonUtil.err("NOT_A_FIREARM", "Mainhand item is not a recognized firearm: " + itemIdOf(main));
            }
            GunInspection before = FirearmReflection.inspect(mc, player, main, wt);
            boolean hasAmmo = before.hasInventoryAmmo()
                    || player.isCreative()
                    || hasLikelyAmmoInInventory(player, wt);
            if (!hasAmmo && !force) {
                JsonObject err = JsonUtil.err("NO_AMMO", "No compatible ammo found in inventory");
                err.add("weapon", before.toJson());
                return err;
            }
            if (before.maxAmmo() > 0 && before.ammoInMag() >= before.maxAmmo() && !force) {
                JsonObject out = JsonUtil.ok();
                out.addProperty("triggered", false);
                out.addProperty("reason", "already_full");
                out.add("weapon", before.toJson());
                return out;
            }

            if (wait) {
                ReloadTask task = new ReloadTask(nextTaskId("reload"), Math.max(timeoutTicks, before.reloadDurationTicks() + 20), force);
                String taskId = submitTask(task, true);
                JsonObject out = JsonUtil.ok();
                out.addProperty("taskId", taskId);
                out.addProperty("async", true);
                out.addProperty("weaponType", wt.name());
                out.add("before", before.toJson());
                return out;
            }

            String triggerMethod = triggerReload(mc, player, main, wt);
            JsonObject out = JsonUtil.ok();
            out.addProperty("triggered", !triggerMethod.isEmpty());
            out.addProperty("triggerMethod", triggerMethod);
            out.addProperty("estimatedReloadTicks", before.reloadDurationTicks());
            out.addProperty("hasInventoryAmmo", hasAmmo);
            out.add("before", before.toJson());
            return out;
        });
    }

    private JsonObject rpcStop(JsonObject params) throws Exception {
        int cancelled = cancelCombatTasks();
        Boolean released = callOnMainThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            releaseAllInputs(mc);
            return true;
        });
        JsonObject out = JsonUtil.ok();
        out.addProperty("cancelledTasks", cancelled);
        out.addProperty("inputsReleased", Boolean.TRUE.equals(released));
        return out;
    }

    // -------------------------------------------------------------------------
    // Task Scheduling Helpers
    // -------------------------------------------------------------------------

    private String submitTask(MindTask task, boolean replaceSameType) {
        activeTaskIds.add(task.id());
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isPresent()) {
            if (replaceSameType) {
                cancelCombatTasks();
            }
            return tmOpt.get().submit(task, replaceSameType);
        }
        return task.id();
    }

    private int cancelCombatTasks() {
        int count = 0;
        Optional<TaskManager> tmOpt = context.findService(TaskManager.class);
        if (tmOpt.isPresent()) {
            TaskManager tm = tmOpt.get();
            count += tm.cancelByType(TASK_TYPE_ENGAGE);
            count += tm.cancelByType(TASK_TYPE_SHOOT);
            count += tm.cancelByType(TASK_TYPE_RELOAD);
            for (String id : new ArrayList<>(activeTaskIds)) {
                if (tm.cancel(id)) {
                    count++;
                }
            }
        }
        activeTaskIds.clear();
        return count;
    }

    private <T> T callOnMainThread(Supplier<T> supplier) throws Exception {
        Optional<MindMainThreadExecutor> exec = context.findService(MindMainThreadExecutor.class);
        if (exec.isPresent()) {
            return exec.get().call(supplier::get);
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.isSameThread()) {
            return supplier.get();
        }
        java.util.concurrent.CompletableFuture<T> cf = new java.util.concurrent.CompletableFuture<>();
        mc.execute(() -> {
            try {
                cf.complete(supplier.get());
            } catch (Throwable t) {
                cf.completeExceptionally(t);
            }
        });
        return cf.get(5, java.util.concurrent.TimeUnit.SECONDS);
    }

    private static String nextTaskId(String prefix) {
        return "combat-" + prefix + "-" + TASK_SEQ.getAndIncrement();
    }

    // -------------------------------------------------------------------------
    // Input / Aim Helpers (Clean Release Guaranteed)
    // -------------------------------------------------------------------------

    private void setKeyDown(KeyMapping key, boolean down) {
        if (key == null) {
            return;
        }
        key.setDown(down);
        if (down) {
            heldKeys.add(key);
        } else {
            heldKeys.remove(key);
        }
    }

    private void tapKey(KeyMapping key) {
        if (key == null) {
            return;
        }
        try {
            InputConstants.Key bound = key.getKey();
            if (bound != null) {
                KeyMapping.click(bound);
            }
        } catch (Throwable ignored) {
            // Fall back to setDown only.
        }
    }

    private void releaseAllInputs(Minecraft mc) {
        if (!heldKeys.isEmpty()) {
            for (KeyMapping key : new ArrayList<>(heldKeys)) {
                try {
                    key.setDown(false);
                } catch (Throwable ignored) {
                }
            }
            heldKeys.clear();
        }

        if (mc != null && mc.options != null) {
            try {
                mc.options.keyAttack.setDown(false);
                mc.options.keyUse.setDown(false);
                mc.options.keyUp.setDown(false);
                mc.options.keyDown.setDown(false);
                mc.options.keyLeft.setDown(false);
                mc.options.keyRight.setDown(false);
                mc.options.keyJump.setDown(false);
                mc.options.keySprint.setDown(false);
            } catch (Throwable ignored) {
            }
        }
        if (taczAimActive && mc != null && mc.player != null) {
            FirearmReflection.setTaczAim(mc.player, false);
        }
        taczAimActive = false;
        if (virtualMoveActive) {
            stopVirtualMove();
            virtualMoveActive = false;
        }
        try {
            Optional<RpcHandler> aimStop = context.getRpc("aim.stop");
            if (aimStop.isPresent()) {
                aimStop.get().handle(new JsonObject());
            }
        } catch (Throwable ignored) {
        }
    }

    private void applyMove(Minecraft mc, boolean forward, boolean back, boolean left, boolean right, boolean jump, boolean sprint) {
        Optional<RpcHandler> moveRpc = context.getRpc("input.move");
        if (moveRpc.isPresent()) {
            try {
                JsonObject p = new JsonObject();
                p.addProperty("forward", forward);
                p.addProperty("back", back);
                p.addProperty("left", left);
                p.addProperty("right", right);
                p.addProperty("jump", jump);
                p.addProperty("sneak", false);
                p.addProperty("sprint", sprint);
                p.addProperty("ticks", 2);
                moveRpc.get().handle(p);
                virtualMoveActive = true;
                return;
            } catch (Throwable ignored) {
                // Fall back to direct KeyMappings below.
            }
        }
        if (mc != null && mc.options != null) {
            setKeyDown(mc.options.keyUp, forward);
            setKeyDown(mc.options.keyDown, back);
            setKeyDown(mc.options.keyLeft, left);
            setKeyDown(mc.options.keyRight, right);
            setKeyDown(mc.options.keyJump, jump);
            setKeyDown(mc.options.keySprint, sprint);
        }
    }

    private void stopVirtualMove() {
        Optional<RpcHandler> stopRpc = context.getRpc("input.stop");
        if (stopRpc.isPresent()) {
            try {
                stopRpc.get().handle(new JsonObject());
            } catch (Throwable ignored) {
            }
        }
    }

    /**
     * Smoothly rotates the player camera toward {@code (targetYaw, targetPitch)}.
     * Delegates to {@code AimController} via {@link MindContext} when registered; otherwise
     * performs bounded per-tick interpolation directly on {@link LocalPlayer}.
     */
    private float[] aimSmoothly(LocalPlayer player, float targetYaw, float targetPitch, float maxDegPerTick) {
        float[] err = new float[2];
        aimSmoothlyInto(player, targetYaw, targetPitch, maxDegPerTick, err);
        return err;
    }

    /** Zero-allocation camera aim stepper writing {@code {yawErrDeg, pitchErrDeg}} into {@code outErr[0..1]}. */
    private void aimSmoothlyInto(
            LocalPlayer player, float targetYaw, float targetPitch, float maxDegPerTick, float[] outErr) {
        float clampedTargetPitch = clampPitch(targetPitch);
        float wrappedTargetYaw = wrapDegrees(targetYaw);

        // Try AimController service if registered (zero compile coupling).
        if (tryDelegateAimController(wrappedTargetYaw, clampedTargetPitch, maxDegPerTick)) {
            if (outErr != null && outErr.length >= 2) {
                outErr[0] = Math.abs(wrapDegrees(wrappedTargetYaw - player.getYRot()));
                outErr[1] = Math.abs(clampedTargetPitch - player.getXRot());
            }
            return;
        }

        float curYaw = player.getYRot();
        float curPitch = player.getXRot();
        float dyaw = wrapDegrees(wrappedTargetYaw - curYaw);
        float dpitch = clampedTargetPitch - curPitch;
        float stepYaw = Math.max(-maxDegPerTick, Math.min(maxDegPerTick, dyaw));
        float stepPitch = Math.max(-maxDegPerTick, Math.min(maxDegPerTick, dpitch));
        float nextYaw = wrapDegrees(curYaw + stepYaw);
        player.setYRot(nextYaw);
        player.setYHeadRot(nextYaw);
        player.setXRot(clampPitch(curPitch + stepPitch));
        if (outErr != null && outErr.length >= 2) {
            outErr[0] = Math.abs(dyaw - stepYaw);
            outErr[1] = Math.abs(dpitch - stepPitch);
        }
    }

    private static volatile boolean aimBridgeInit;
    private static Class<?> aimControllerClass;
    private static MethodHandle aimLookDirHandle;
    private static MethodHandle aimBallisticPitchHandle;

    private static void ensureAimBridge() {
        if (aimBridgeInit) {
            return;
        }
        synchronized (CombatWeaponController.class) {
            if (aimBridgeInit) {
                return;
            }
            try {
                Class<?> aimCls = FirearmReflection.load("com.oalgocraft.mind.motor.AimController");
                if (aimCls != null) {
                    aimControllerClass = aimCls;
                    MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                    for (Method m : aimCls.getMethods()) {
                        if (m.getName().equals("lookDir") && m.getParameterCount() == 3) {
                            aimLookDirHandle = lookup.unreflect(m);
                            break;
                        }
                    }
                    try {
                        Method bm = aimCls.getMethod("computeBallisticPitch",
                                double.class, double.class, double.class, double.class, double.class);
                        aimBallisticPitchHandle = lookup.unreflect(bm);
                    } catch (Throwable ignored) {
                    }
                }
            } catch (Throwable ignored) {
            } finally {
                aimBridgeInit = true;
            }
        }
    }

    @SuppressWarnings("unchecked")
    private boolean tryDelegateAimController(float yaw, float pitch, float maxDegPerTick) {
        ensureAimBridge();
        if (aimControllerClass == null || aimLookDirHandle == null) {
            return false;
        }
        try {
            Optional<?> svc = context.findService((Class<Object>) aimControllerClass);
            if (svc.isEmpty()) {
                return false;
            }
            aimLookDirHandle.invoke(svc.get(), yaw, pitch, (double) maxDegPerTick);
            return true;
        } catch (Throwable ignored) {
        }
        return false;
    }

    private float queryAimControllerBallisticPitch(double dx, double dy, double dz, double speed, double gravity) {
        ensureAimBridge();
        if (aimBallisticPitchHandle != null) {
            try {
                Object res = aimBallisticPitchHandle.invoke(dx, dy, dz, speed, gravity);
                if (res instanceof Number n && Double.isFinite(n.doubleValue())) {
                    return clampPitch(n.floatValue());
                }
            } catch (Throwable ignored) {
                // Fall back to internal solver.
            }
        }
        return computeBallisticArcPitch(Math.hypot(dx, dz), dy, speed, gravity);
    }

    private void setAds(Minecraft mc, LocalPlayer player, WeaponType wt, boolean enable) {
        KeyMapping aimKey = FirearmReflection.findAimKey(mc, wt);
        if (wt == WeaponType.TACZ_FIREARM) {
            boolean apiOk = FirearmReflection.setTaczAim(player, enable);
            if (apiOk) {
                taczAimActive = enable;
            }
            if (aimKey != null) {
                setKeyDown(aimKey, enable);
            }
            return;
        }
        if (aimKey != null) {
            setKeyDown(aimKey, enable);
        } else if (mc.options != null) {
            setKeyDown(mc.options.keyUse, enable);
        }
    }

    private String triggerReload(Minecraft mc, LocalPlayer player, ItemStack stack, WeaponType wt) {
        // 1. Mod-specific direct reload API (works even when MC window is unfocused).
        if (wt == WeaponType.TACZ_FIREARM && FirearmReflection.triggerTaczReload(player)) {
            KeyMapping rk = FirearmReflection.findReloadKey(mc, wt);
            if (rk != null) {
                tapKey(rk);
            }
            return "tacz_operator.reload";
        }
        if (wt == WeaponType.POINTBLANK_FIREARM && FirearmReflection.triggerPointBlankReload(player, stack)) {
            return "pointblank_state.tryReload";
        }
        if (wt == WeaponType.NTGL_FIREARM && FirearmReflection.triggerNtglReload()) {
            return "ntgl_handler.startReloading";
        }
        // 2. KeyMapping fallback (works for JEG, TaCZ, PointBlank, NTGL, and generic firearm mods).
        KeyMapping reloadKey = FirearmReflection.findReloadKey(mc, wt);
        if (reloadKey != null) {
            tapKey(reloadKey);
            setKeyDown(reloadKey, true);
            return "key:" + reloadKey.getName();
        }
        return "";
    }

    private boolean fireSingleShot(Minecraft mc, LocalPlayer player, ItemStack stack, WeaponType wt, Entity target) {
        if (wt == WeaponType.TACZ_FIREARM) {
            String res = FirearmReflection.triggerTaczShoot(player);
            if (!res.isEmpty()) {
                return res.equalsIgnoreCase("SUCCESS");
            }
        }
        if (wt == WeaponType.POINTBLANK_FIREARM) {
            if (FirearmReflection.triggerPointBlankFire(player, stack, target)) {
                return true;
            }
        }
        KeyMapping shootKey = FirearmReflection.findShootKey(mc, wt);
        if (shootKey != null) {
            tapKey(shootKey);
            setKeyDown(shootKey, true);
            return true;
        }
        if (mc.options != null) {
            tapKey(mc.options.keyAttack);
            setKeyDown(mc.options.keyAttack, true);
            return true;
        }
        return false;
    }

    private void releaseShootInputs(Minecraft mc, WeaponType wt) {
        KeyMapping shootKey = FirearmReflection.findShootKey(mc, wt);
        if (shootKey != null) {
            setKeyDown(shootKey, false);
        }
        if (mc != null && mc.options != null) {
            setKeyDown(mc.options.keyAttack, false);
        }
    }

    // -------------------------------------------------------------------------
    // Weapon Inspection & Selection Helpers
    // -------------------------------------------------------------------------

    private JsonObject buildWeaponInfoJson(Minecraft mc, LocalPlayer player, ItemStack stack, int slot) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("slot", slot);
        out.addProperty("selectedSlot", player.getInventory().getSelectedSlot());
        if (stack == null || stack.isEmpty()) {
            out.addProperty("empty", true);
            out.addProperty("itemId", "minecraft:air");
            out.addProperty("weaponType", WeaponType.OTHER.name());
            return out;
        }
        String itemId = itemIdOf(stack);
        WeaponType wt = detectWeaponType(player, stack);
        double[] meleeStats = computeItemMeleeStats(stack);

        out.addProperty("empty", false);
        out.addProperty("itemId", itemId);
        out.addProperty("displayName", stack.getHoverName().getString());
        out.addProperty("count", stack.getCount());
        out.addProperty("weaponType", wt.name());
        out.addProperty("mod", wt.modHint());
        out.addProperty("isFirearm", wt.isFirearm());
        out.addProperty("isRanged", wt.isRanged());
        out.addProperty("damageValue", stack.getDamageValue());
        out.addProperty("maxDamage", stack.getMaxDamage());
        out.addProperty("attackDamage", meleeStats[0]);
        out.addProperty("attackSpeed", meleeStats[1]);
        out.addProperty("estimatedDps", meleeStats[2]);
        out.addProperty("attackStrengthScale", player.getAttackStrengthScale(0.5f));
        out.addProperty("offhandShield", isShield(player.getOffhandItem()));

        if (wt == WeaponType.BOW) {
            boolean using = player.isUsingItem() && player.getUseItem() == stack;
            int drawTicks = using ? player.getTicksUsingItem() : 0;
            out.addProperty("drawing", using);
            out.addProperty("drawTicks", drawTicks);
            out.addProperty("drawPower", BowItem.getPowerForTime(drawTicks));
        } else if (wt == WeaponType.CROSSBOW) {
            ChargedProjectiles cp = stack.get(DataComponents.CHARGED_PROJECTILES);
            boolean charged = CrossbowItem.isCharged(stack) || (cp != null && !cp.isEmpty());
            out.addProperty("charged", charged);
            out.addProperty("chargeDuration", CrossbowItem.getChargeDuration(stack, player));
        } else if (wt.isFirearm()) {
            GunInspection gun = FirearmReflection.inspect(mc, player, stack, wt);
            out.add("firearm", gun.toJson());
        }

        // Data component IDs aid debugging modded weapons.
        JsonArray compIds = new JsonArray();
        try {
            DataComponentMap comps = stack.getComponents();
            for (DataComponentType<?> type : comps.keySet()) {
                Identifier id = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(type);
                if (id != null) {
                    compIds.add(id.toString());
                }
            }
        } catch (Throwable ignored) {
        }
        out.add("components", compIds);
        return out;
    }

    /** Runtime weapon classifier combining cached item/class lookups with data-component fallback (0 alloc/tick). */
    public static WeaponType detectWeaponType(LivingEntity entity, ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return WeaponType.OTHER;
        }
        Item item = stack.getItem();
        if (item instanceof ShieldItem) {
            return WeaponType.SHIELD;
        }
        if (item instanceof CrossbowItem) {
            return WeaponType.CROSSBOW;
        }
        if (item instanceof BowItem) {
            return WeaponType.BOW;
        }
        WeaponType byClass = CLASS_FIREARM_CACHE.get(item.getClass());
        if (byClass != WeaponType.OTHER) {
            return byClass;
        }
        WeaponType cached = ITEM_WEAPON_TYPE_CACHE.get(item);
        if (cached != null && cached != WeaponType.OTHER) {
            return cached;
        }
        // Check soft firearm mod stack helpers/components only for uncached or custom-component stacks.
        WeaponType reflected = FirearmReflection.detectByStackHelperOrComponent(stack);
        if (reflected != WeaponType.OTHER) {
            return reflected;
        }
        if (cached != null) {
            return cached;
        }
        WeaponType resolved = detectWeaponType(itemIdOf(stack));
        ITEM_WEAPON_TYPE_CACHE.putIfAbsent(item, resolved);
        return resolved;
    }

    /**
     * Strict client-side friendly-fire guard: protects self, any {@link Player},
     * {@link OalgoCompanionEntity}, tamed {@link TamableAnimal}, tamed {@link AbstractHorse},
     * player/companion-owned {@link OwnableEntity}, player-created {@link IronGolem},
     * {@link Allay}, and same-team allies.
     */
    public static boolean isProtectedFriendlyEntity(LocalPlayer player, Entity candidate) {
        if (player == null || candidate == null) {
            return true;
        }
        if (candidate == player
                || candidate instanceof Player
                || candidate instanceof OalgoCompanionEntity
                || candidate instanceof Allay) {
            return true;
        }
        if (candidate instanceof TamableAnimal tamable && tamable.isTame()) {
            return true;
        }
        if (candidate instanceof AbstractHorse horse && horse.isTamed()) {
            return true;
        }
        if (candidate instanceof IronGolem golem && golem.isPlayerCreated()) {
            return true;
        }
        if (candidate instanceof OwnableEntity ownable) {
            EntityReference<LivingEntity> ownerRef = ownable.getOwnerReference();
            if (ownerRef != null && player.getUUID().equals(ownerRef.getUUID())) {
                return true;
            }
            LivingEntity root = ownable.getRootOwner();
            if (root != null && (root == player || root instanceof Player || root instanceof OalgoCompanionEntity)) {
                return true;
            }
        }
        return player.getTeam() != null && player.isAlliedTo(candidate);
    }

    /**
     * Zero-allocation client line-of-fire verification returning {@link #LOF_CLEAR},
     * {@link #LOF_WALL}, or {@link #LOF_FRIENDLY}. Checks solid wall occlusion, direct firing
     * corridor, moving-ally velocity sweep, and behind-target overshoot safety.
     */
    private static int checkClientLineOfFire(
            ClientLevel level,
            LocalPlayer player,
            Entity target,
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double projectileSpeed
    ) {
        if (level == null || player == null) {
            return LOF_WALL;
        }
        if (target != null && isProtectedFriendlyEntity(player, target)) {
            return LOF_FRIENDLY;
        }
        double dx = tx - sx;
        double dy = ty - sy;
        double dz = tz - sz;
        double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (dist < 1e-4) {
            return LOF_CLEAR;
        }

        Vec3 from = new Vec3(sx, sy, sz);
        Vec3 to = new Vec3(tx, ty, tz);
        BlockHitResult wallHit = level.clip(new ClipContext(
                from, to, ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, player));
        if (wallHit.getType() != HitResult.Type.MISS) {
            double hitDist = wallHit.getLocation().distanceTo(from);
            if (hitDist < Math.max(0.5, dist - 0.85)) {
                return LOF_WALL;
            }
        }

        // Compute behind-target overshoot endpoint clamped to the first solid wall behind target.
        double inv = OVERSHOOT_SAFETY_BLOCKS / dist;
        double overX = tx + dx * inv;
        double overY = ty + dy * inv;
        double overZ = tz + dz * inv;
        BlockHitResult backWall = level.clip(new ClipContext(
                to, new Vec3(overX, overY, overZ), ClipContext.Block.COLLIDER, ClipContext.Fluid.NONE, player));
        if (backWall.getType() != HitResult.Type.MISS) {
            Vec3 loc = backWall.getLocation();
            overX = loc.x;
            overY = loc.y;
            overZ = loc.z;
        }

        double cMinX = Math.min(Math.min(sx, tx), overX) - 2.0;
        double cMinY = Math.min(Math.min(sy, ty), overY) - 1.5;
        double cMinZ = Math.min(Math.min(sz, tz), overZ) - 2.0;
        double cMaxX = Math.max(Math.max(sx, tx), overX) + 2.0;
        double cMaxY = Math.max(Math.max(sy, ty), overY) + 1.5;
        double cMaxZ = Math.max(Math.max(sz, tz), overZ) + 2.0;
        double safeSpd = Math.max(0.5, projectileSpeed);

        for (Entity e : level.entitiesForRendering()) {
            if (e == null || e == player || e == target || !e.isAlive() || e.isRemoved()) {
                continue;
            }
            AABB bb = e.getBoundingBox();
            if (bb.maxX < cMinX || bb.minX > cMaxX || bb.maxY < cMinY || bb.minY > cMaxY
                    || bb.maxZ < cMinZ || bb.minZ > cMaxZ) {
                continue;
            }
            if (!isProtectedFriendlyEntity(player, e)) {
                continue;
            }
            double bMinX = bb.minX - FRIENDLY_FIRE_MARGIN_XZ;
            double bMinY = bb.minY - FRIENDLY_FIRE_MARGIN_Y;
            double bMinZ = bb.minZ - FRIENDLY_FIRE_MARGIN_XZ;
            double bMaxX = bb.maxX + FRIENDLY_FIRE_MARGIN_XZ;
            double bMaxY = bb.maxY + FRIENDLY_FIRE_MARGIN_Y;
            double bMaxZ = bb.maxZ + FRIENDLY_FIRE_MARGIN_XZ;

            Vec3 av = e.getDeltaMovement();
            double avx = av.x;
            double avy = (e.onGround() && av.y < 0.0 && av.y >= GROUNDED_GRAVITY_EPS) ? 0.0 : av.y;
            double avz = av.z;
            if (avx * avx + avy * avy + avz * avz > 1e-5) {
                double adx = e.getX() - sx;
                double ady = e.getY() + e.getBbHeight() * 0.5 - sy;
                double adz = e.getZ() - sz;
                double tCross = clamp(Math.sqrt(adx * adx + ady * ady + adz * adz) / safeSpd,
                        0.5, MAX_FRIENDLY_LEAD_TICKS);
                double swX = clamp(avx, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) * tCross;
                double swY = clamp(avy, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) * 0.5 * tCross;
                double swZ = clamp(avz, -MAX_TARGET_SPEED, MAX_TARGET_SPEED) * tCross;
                if (swX < 0.0) bMinX += swX; else bMaxX += swX;
                if (swY < 0.0) bMinY += swY; else bMaxY += swY;
                if (swZ < 0.0) bMinZ += swZ; else bMaxZ += swZ;
            }

            if (segmentIntersectsBox(sx, sy, sz, tx, ty, tz, bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)
                    || segmentIntersectsBox(tx, ty, tz, overX, overY, overZ,
                    bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ)) {
                return LOF_FRIENDLY;
            }
        }
        return LOF_CLEAR;
    }

    private static boolean hasArrowsForVanillaWeapon(LocalPlayer player, ItemStack weapon, WeaponType wt) {
        if (player.isCreative()) {
            return true;
        }
        if (wt == WeaponType.CROSSBOW && CrossbowItem.isCharged(weapon)) {
            return true;
        }
        Inventory inv = player.getInventory();
        for (int i = 0, n = inv.getContainerSize(); i < n; i++) {
            ItemStack st = inv.getItem(i);
            if (!st.isEmpty() && st.getItem() instanceof ArrowItem) {
                return true;
            }
        }
        return false;
    }

    /** Computes {@code double[]{attackDamage, attackSpeed, dps}} for an {@link ItemStack}. */
    private static double[] computeItemMeleeStats(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return new double[]{BASE_UNARMED_DAMAGE, BASE_ATTACK_SPEED, BASE_UNARMED_DAMAGE * BASE_ATTACK_SPEED};
        }
        final double[] dmgAdd = {0.0};
        final double[] dmgMulBase = {0.0};
        final double[] dmgMulTotal = {1.0};
        final double[] spdAdd = {0.0};
        final double[] spdMulBase = {0.0};
        final double[] spdMulTotal = {1.0};
        final boolean[] sawDamage = {false};

        try {
            stack.forEachModifier(EquipmentSlot.MAINHAND, (Holder<Attribute> attr, AttributeModifier mod) -> {
                if (attr == null || mod == null) {
                    return;
                }
                double amt = mod.amount();
                AttributeModifier.Operation op = mod.operation();
                if (attr.equals(Attributes.ATTACK_DAMAGE)) {
                    sawDamage[0] = true;
                    switch (op) {
                        case ADD_VALUE -> dmgAdd[0] += amt;
                        case ADD_MULTIPLIED_BASE -> dmgMulBase[0] += amt;
                        case ADD_MULTIPLIED_TOTAL -> dmgMulTotal[0] *= (1.0 + amt);
                    }
                } else if (attr.equals(Attributes.ATTACK_SPEED)) {
                    switch (op) {
                        case ADD_VALUE -> spdAdd[0] += amt;
                        case ADD_MULTIPLIED_BASE -> spdMulBase[0] += amt;
                        case ADD_MULTIPLIED_TOTAL -> spdMulTotal[0] *= (1.0 + amt);
                    }
                }
            });
        } catch (Throwable ignored) {
        }

        double totalDmg = (BASE_UNARMED_DAMAGE + dmgAdd[0]) * (1.0 + dmgMulBase[0]) * dmgMulTotal[0];
        double totalSpd = (BASE_ATTACK_SPEED + spdAdd[0]) * (1.0 + spdMulBase[0]) * spdMulTotal[0];
        double dps = computeMeleeDps(totalDmg, totalSpd);

        if (!sawDamage[0]) {
            double heuristic = computeHeuristicMeleeDps(itemIdOf(stack));
            if (heuristic > dps) {
                dps = heuristic;
                totalDmg = Math.max(totalDmg, heuristic / Math.max(0.5, totalSpd));
            }
        }
        return new double[]{totalDmg, totalSpd, dps};
    }

    private static int findBestMeleeHotbarSlot(LocalPlayer player) {
        Inventory inv = player.getInventory();
        int bestSlot = inv.getSelectedSlot();
        double bestDps = -1.0;
        for (int i = 0; i < 9; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) {
                continue;
            }
            WeaponType wt = detectWeaponType(player, st);
            if (wt.isFirearm() || wt == WeaponType.BOW || wt == WeaponType.CROSSBOW || wt == WeaponType.SHIELD) {
                continue;
            }
            double dps = computeItemMeleeStats(st)[2];
            if (wt == WeaponType.MELEE) {
                dps += 0.25; // slight tie-break preference for proper melee weapons
            }
            if (dps > bestDps) {
                bestDps = dps;
                bestSlot = i;
            }
        }
        return bestSlot;
    }

    private static int findBestRangedHotbarSlot(LocalPlayer player, String preference) {
        Inventory inv = player.getInventory();
        int bestSlot = -1;
        int bestScore = -1;
        for (int i = 0; i < 9; i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) {
                continue;
            }
            WeaponType wt = detectWeaponType(player, st);
            if (!wt.isRanged()) {
                continue;
            }
            int score = 0;
            if (preference.equals("bow")) {
                if (wt == WeaponType.BOW) score = 30;
                else if (wt == WeaponType.CROSSBOW) score = 25;
                else continue;
            } else if (preference.equals("firearm")) {
                if (wt.isFirearm()) score = 40;
                else continue;
            } else {
                if (wt.isFirearm()) score = 40;
                else if (wt == WeaponType.CROSSBOW) score = 25;
                else if (wt == WeaponType.BOW) score = 20;
            }
            if (wt == WeaponType.TACZ_FIREARM) score += 4;
            else if (wt == WeaponType.POINTBLANK_FIREARM) score += 3;
            else if (wt == WeaponType.NTGL_FIREARM) score += 2;
            else if (wt == WeaponType.JEG_FIREARM) score += 1;
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        return bestSlot;
    }

    private static void selectHotbarSlot(LocalPlayer player, int slot) {
        if (slot >= 0 && slot < 9 && player.getInventory().getSelectedSlot() != slot) {
            player.getInventory().setSelectedSlot(slot);
        }
    }

    private static boolean isShield(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        return stack.getItem() instanceof ShieldItem || detectWeaponType(itemIdOf(stack)) == WeaponType.SHIELD;
    }

    private static boolean hasLikelyAmmoInInventory(LocalPlayer player, WeaponType wt) {
        Inventory inv = player.getInventory();
        for (int i = 0; i < inv.getContainerSize(); i++) {
            ItemStack st = inv.getItem(i);
            if (st.isEmpty()) {
                continue;
            }
            String id = itemIdOf(st).toLowerCase(Locale.ROOT);
            if (wt == WeaponType.BOW || wt == WeaponType.CROSSBOW) {
                if (id.contains("arrow") || id.contains("firework_rocket")) {
                    return true;
                }
            } else if (AMMO_ITEM_KEYWORDS.matcher(id).find()) {
                return true;
            }
        }
        return false;
    }

    private static LivingEntity resolveTargetEntity(
            Minecraft mc, LocalPlayer player, UUID uuid, int entityId, double maxRange, boolean allowNearestHostile
    ) {
        ClientLevel level = mc.level;
        if (level == null) {
            return null;
        }
        if (entityId >= 0) {
            Entity e = level.getEntity(entityId);
            if (e instanceof LivingEntity le && le != player && le.isAlive() && !le.isRemoved()) {
                return le;
            }
        }
        double maxDistSqr = maxRange * maxRange;
        LivingEntity bestHostile = null;
        double bestDistSqr = maxDistSqr;

        for (Entity e : level.entitiesForRendering()) {
            if (!(e instanceof LivingEntity le) || le == player || !le.isAlive() || le.isRemoved()) {
                continue;
            }
            if (uuid != null && uuid.equals(le.getUUID())) {
                return le;
            }
            if (allowNearestHostile && uuid == null && entityId < 0
                    && le instanceof Enemy && !isProtectedFriendlyEntity(player, le)) {
                double d2 = player.distanceToSqr(le);
                if (d2 <= bestDistSqr) {
                    bestDistSqr = d2;
                    bestHostile = le;
                }
            }
        }
        return allowNearestHostile ? bestHostile : null;
    }

    private static boolean hasNearbyHostile(ClientLevel level, LocalPlayer player, double radius) {
        double r2 = radius * radius;
        for (Entity e : level.entitiesForRendering()) {
            if (e instanceof LivingEntity le && le != player && le.isAlive() && le instanceof Enemy) {
                if (player.distanceToSqr(le) <= r2) {
                    return true;
                }
            }
        }
        return false;
    }

    private static Vec3 targetAimPoint(LivingEntity target, String aimPoint) {
        double yFrac = "center".equals(aimPoint) ? 0.55 : 0.85;
        return new Vec3(target.position().x, target.position().y + target.getBbHeight() * yFrac, target.position().z);
    }

    private static String itemIdOf(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "minecraft:air";
        }
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return id != null ? id.toString() : "minecraft:air";
    }

    private static String entityTypeId(Entity entity) {
        try {
            Identifier id = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType());
            return id != null ? id.toString() : entity.getClass().getSimpleName();
        } catch (Throwable ignored) {
            return entity.getClass().getSimpleName();
        }
    }

    private static UUID parseUuid(String s) {
        if (s == null || s.isBlank()) {
            return null;
        }
        try {
            return UUID.fromString(s.trim());
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    private static String firstNonBlank(String... values) {
        for (String v : values) {
            if (v != null && !v.isBlank()) {
                return v;
            }
        }
        return "";
    }

    // -------------------------------------------------------------------------
    // Tick-Driven Combat Tasks
    // -------------------------------------------------------------------------

    private final class EngageTask implements MindTask {
        private final String id;
        private final UUID targetUuid;
        private final String requestedMode;
        private final int maxTicks;
        private final boolean jumpCrit;
        private final boolean useShield;
        private final boolean strafe;
        private final boolean ads;
        private final String aimPoint;
        private final String fireModeOverride;
        private final boolean reloadIfEmpty;
        private final boolean recoilComp;
        private final double minAttackStrength;
        private final double maxRange;

        private Status status = Status.RUNNING;
        private String error = "";
        private int ticks = 0;
        private int swings = 0;
        private int shotsFired = 0;
        private int reloadsTriggered = 0;
        private int consecutiveShots = 0;
        private long nextShotAtMs = 0L;
        private int reloadWaitTicks = 0;
        private int reloadKeyHoldTicks = 0;
        private int shootKeyReleaseTicks = 0;
        private int strafeFlipTicks = 0;
        private boolean strafeLeft = true;
        private boolean shieldRaised = false;
        private boolean bowCharging = false;
        private int bowChargeTicks = 0;
        private WeaponType lastWeaponType = WeaponType.OTHER;
        private String outcome = "active";

        // Zero-alloc per-tick scratch buffers, hotbar cache & smoothed target velocity tracker
        private final float[] aimScratch = new float[2];
        private final float[] errScratch = new float[2];
        private final double[] leadScratch = new double[4];
        private final double[] velScratch = new double[3];
        private int cachedMeleeSlot = -1;
        private int cachedRangedSlot = -1;
        private int hotbarCacheTicks = 0;
        private Item lastMainHandItem = null;
        private int trackedTargetId = -1;
        private double lastTargetX = 0.0;
        private double lastTargetY = 0.0;
        private double lastTargetZ = 0.0;
        private double emaVx = 0.0;
        private double emaVy = 0.0;
        private double emaVz = 0.0;
        private boolean hasVelSample = false;

        EngageTask(
                String id, UUID targetUuid, String requestedMode, int maxTicks,
                boolean jumpCrit, boolean useShield, boolean strafe, boolean ads,
                String aimPoint, String fireModeOverride, boolean reloadIfEmpty,
                boolean recoilComp, double minAttackStrength, double maxRange) {
            this.id = id;
            this.targetUuid = targetUuid;
            this.requestedMode = requestedMode;
            this.maxTicks = maxTicks;
            this.jumpCrit = jumpCrit;
            this.useShield = useShield;
            this.strafe = strafe;
            this.ads = ads;
            this.aimPoint = aimPoint;
            this.fireModeOverride = fireModeOverride;
            this.reloadIfEmpty = reloadIfEmpty;
            this.recoilComp = recoilComp;
            this.minAttackStrength = minAttackStrength;
            this.maxRange = maxRange;
        }

        @Override public String id() { return id; }
        @Override public String type() { return TASK_TYPE_ENGAGE; }
        @Override public Status status() { return status; }
        @Override public double progress() { return Math.min(1.0, ticks / (double) Math.max(1, maxTicks)); }
        @Override public String errorMessage() { return error; }

        @Override
        public void cancel() {
            if (!isDone()) {
                status = Status.CANCELLED;
                outcome = "cancelled";
            }
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("outcome", outcome);
            o.addProperty("targetUuid", targetUuid.toString());
            o.addProperty("weaponType", lastWeaponType.name());
            o.addProperty("ticks", ticks);
            o.addProperty("swings", swings);
            o.addProperty("shotsFired", shotsFired);
            o.addProperty("reloadsTriggered", reloadsTriggered);
            return o;
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                finish(Status.FAILED, "client_unavailable", "Client player/level/gameMode became null");
                return;
            }
            ticks++;
            if (ticks > maxTicks) {
                finish(Status.SUCCEEDED, "timeout", "");
                return;
            }
            LocalPlayer player = mc.player;
            LivingEntity target = resolveTargetEntity(mc, player, targetUuid, -1, maxRange * 1.5, false);
            if (target == null || !target.isAlive()) {
                finish(Status.SUCCEEDED, "target_defeated_or_lost", "");
                return;
            }

            if (reloadKeyHoldTicks > 0) {
                reloadKeyHoldTicks--;
                if (reloadKeyHoldTicks == 0) {
                    KeyMapping rk = FirearmReflection.findReloadKey(mc, lastWeaponType);
                    if (rk != null) setKeyDown(rk, false);
                }
            }
            if (shootKeyReleaseTicks > 0) {
                shootKeyReleaseTicks--;
                if (shootKeyReleaseTicks == 0) {
                    releaseShootInputs(mc, lastWeaponType);
                }
            }

            double dist = player.distanceTo(target);
            boolean useRanged = chooseRangedMode(player, dist);
            if (useRanged) {
                tickRanged(mc, player, target, dist);
            } else {
                tickMelee(mc, player, target, dist);
            }
        }

        private void refreshHotbarCacheIfNeeded(LocalPlayer player) {
            Item curMain = player.getMainHandItem().isEmpty() ? null : player.getMainHandItem().getItem();
            if (hotbarCacheTicks > 0 && curMain == lastMainHandItem) {
                hotbarCacheTicks--;
                return;
            }
            cachedMeleeSlot = findBestMeleeHotbarSlot(player);
            String rangedPref = "bow".equals(requestedMode) ? "bow"
                    : ("firearm".equals(requestedMode) ? "firearm" : "ranged");
            cachedRangedSlot = findBestRangedHotbarSlot(player, rangedPref);
            lastMainHandItem = curMain;
            hotbarCacheTicks = HOTBAR_SCAN_TTL_TICKS;
        }

        private void updateTargetVelocity(LivingEntity target, double aimX, double aimY, double aimZ) {
            Vec3 dm = target.getDeltaMovement();
            int tid = target.getId();
            boolean hasDelta = (trackedTargetId == tid);
            double pvx = hasDelta ? (aimX - lastTargetX) : 0.0;
            double pvy = hasDelta ? (aimY - lastTargetY) : 0.0;
            double pvz = hasDelta ? (aimZ - lastTargetZ) : 0.0;
            if (!hasDelta) {
                hasVelSample = false;
            }
            estimateTargetVelocity(
                    target.onGround(), dm.x, dm.y, dm.z,
                    hasDelta, pvx, pvy, pvz,
                    hasVelSample, emaVx, emaVy, emaVz,
                    velScratch);
            trackedTargetId = tid;
            lastTargetX = aimX;
            lastTargetY = aimY;
            lastTargetZ = aimZ;
            emaVx = velScratch[0];
            emaVy = velScratch[1];
            emaVz = velScratch[2];
            hasVelSample = true;
        }

        private boolean chooseRangedMode(LocalPlayer player, double dist) {
            if ("melee".equals(requestedMode)) return false;
            if ("ranged".equals(requestedMode) || "firearm".equals(requestedMode) || "bow".equals(requestedMode)) {
                return true;
            }
            refreshHotbarCacheIfNeeded(player);
            return cachedRangedSlot >= 0 && dist > 4.5;
        }

        private void tickMelee(Minecraft mc, LocalPlayer player, LivingEntity target, double dist) {
            if (bowCharging) {
                releaseBow(mc, player);
            }
            setAds(mc, player, lastWeaponType, false);
            refreshHotbarCacheIfNeeded(player);
            int bestSlot = cachedMeleeSlot >= 0 ? cachedMeleeSlot : findBestMeleeHotbarSlot(player);
            selectHotbarSlot(player, bestSlot);
            lastWeaponType = detectWeaponType(player, player.getMainHandItem());

            double eyeX = player.getX();
            double eyeY = player.getEyeY();
            double eyeZ = player.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.55;
            double tz = target.getZ();
            double dx = tx - eyeX;
            double dy = ty - eyeY;
            double dz = tz - eyeZ;
            float yaw = wrapDegrees((float) Math.toDegrees(Math.atan2(dz, dx)) - 90.0f);
            float pitch = clampPitch((float) -Math.toDegrees(Math.atan2(dy, Math.max(1e-9, Math.hypot(dx, dz)))));
            aimSmoothlyInto(player, yaw, pitch, 32.0f, errScratch);

            // Strafe + close distance.
            strafeFlipTicks++;
            if (strafeFlipTicks >= 24) {
                strafeFlipTicks = 0;
                strafeLeft = !strafeLeft;
            }
            boolean closeIn = dist > 2.6;
            boolean doJump = false;
            float strength = player.getAttackStrengthScale(0.5f);
            boolean inReach = dist <= DEFAULT_MELEE_REACH + 0.35;

            if (jumpCrit && inReach && player.onGround() && strength >= 0.78f && !player.isInWater()) {
                doJump = true;
            }
            boolean strafeL = strafe && dist < 5.0 && strafeLeft;
            boolean strafeR = strafe && dist < 5.0 && !strafeLeft;
            applyMove(mc, closeIn, false, strafeL, strafeR, doJump, closeIn && dist > 4.5);

            // Shield between swings if hostile nearby.
            boolean canShield = useShield && isShield(player.getOffhandItem())
                    && hasNearbyHostile(mc.level, player, 7.0);
            if (inReach && strength >= minAttackStrength) {
                boolean waitCritFall = jumpCrit && !player.onGround() && player.getDeltaMovement().y > 0.05 && dist < 2.9;
                if (!waitCritFall) {
                    if (shieldRaised) {
                        setKeyDown(mc.options.keyUse, false);
                        shieldRaised = false;
                    }
                    mc.gameMode.attack(player, target);
                    player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, true);
                    swings++;
                    return;
                }
            }
            if (canShield && strength < Math.max(0.5, minAttackStrength - 0.1)) {
                setKeyDown(mc.options.keyUse, true);
                shieldRaised = true;
            } else if (shieldRaised) {
                setKeyDown(mc.options.keyUse, false);
                shieldRaised = false;
            }
        }

        private void tickRanged(Minecraft mc, LocalPlayer player, LivingEntity target, double dist) {
            if (shieldRaised) {
                setKeyDown(mc.options.keyUse, false);
                shieldRaised = false;
            }
            refreshHotbarCacheIfNeeded(player);
            if (cachedRangedSlot >= 0) {
                selectHotbarSlot(player, cachedRangedSlot);
            }
            ItemStack main = player.getMainHandItem();
            WeaponType wt = detectWeaponType(player, main);
            lastWeaponType = wt;
            if (!wt.isRanged()) {
                hotbarCacheTicks = 0;
                tickMelee(mc, player, target, dist);
                return;
            }

            // Strafe gently during ranged combat.
            strafeFlipTicks++;
            if (strafeFlipTicks >= 30) {
                strafeFlipTicks = 0;
                strafeLeft = !strafeLeft;
            }
            boolean backUp = dist < 4.5 && wt.isFirearm();
            applyMove(mc, false, backUp, strafe && strafeLeft, strafe && !strafeLeft, false, false);

            if (wt == WeaponType.BOW || wt == WeaponType.CROSSBOW) {
                tickBowOrCrossbow(mc, player, target, main, wt, dist);
                return;
            }

            // Modded firearm branch.
            GunInspection gun = FirearmReflection.inspect(mc, player, main, wt);
            if (reloadWaitTicks > 0) {
                reloadWaitTicks--;
                if (!gun.reloading() && gun.ammoInMag() > 0) {
                    reloadWaitTicks = 0;
                } else {
                    return;
                }
            }
            if (gun.reloading()) {
                return;
            }
            boolean hasReserve = player.isCreative() || gun.hasInventoryAmmo() || hasLikelyAmmoInInventory(player, wt);
            if (reloadIfEmpty && gun.ammoInMag() == 0 && !gun.bulletInBarrel()) {
                if (hasReserve) {
                    String trig = triggerReload(mc, player, main, wt);
                    if (!trig.isEmpty()) {
                        reloadsTriggered++;
                        reloadWaitTicks = Math.max(15, gun.reloadDurationTicks() + 10);
                        reloadKeyHoldTicks = 2;
                        consecutiveShots = 0;
                    }
                    return;
                }
            }

            if (ads) {
                setAds(mc, player, wt, true);
            }

            double speed = gun.bulletSpeedBlocksPerTick() > 0.5 ? gun.bulletSpeedBlocksPerTick() : defaultSpeed(wt);
            double grav = gun.bulletGravityPerTickSq() >= 0.0 ? gun.bulletGravityPerTickSq() : defaultGravity(wt);
            double drag = defaultDrag(wt);
            double yFrac = "center".equals(aimPoint) ? 0.55 : 0.85;
            double eyeX = player.getX();
            double eyeY = player.getEyeY();
            double eyeZ = player.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * yFrac;
            double tz = target.getZ();
            updateTargetVelocity(target, tx, ty, tz);

            solveBallisticAim(eyeX, eyeY, eyeZ, tx, ty, tz,
                    velScratch[0], velScratch[1], velScratch[2],
                    speed, grav, drag, aimScratch, leadScratch);
            aimSmoothlyInto(player, aimScratch[0], aimScratch[1], 35.0f, errScratch);

            // Strict friendly-fire & wall LOS guard before firing a single round!
            int lof = checkClientLineOfFire(mc.level, player, target,
                    eyeX, eyeY, eyeZ, leadScratch[0], leadScratch[1], leadScratch[2], speed);
            if (lof != LOF_CLEAR) {
                releaseShootInputs(mc, wt);
                // Opportunistic tactical reload during cover / friendly-lane wait!
                if (reloadIfEmpty && shouldTacticalReload(gun.ammoInMag(), gun.maxAmmo(), gun.bulletInBarrel(),
                        hasReserve, gun.reloading(), true, target.getHealth() <= 6.0f)) {
                    String trig = triggerReload(mc, player, main, wt);
                    if (!trig.isEmpty()) {
                        reloadsTriggered++;
                        reloadWaitTicks = Math.max(15, gun.reloadDurationTicks() + 10);
                        reloadKeyHoldTicks = 2;
                        consecutiveShots = 0;
                    }
                }
                return;
            }

            if (errScratch[0] > 4.0f || errScratch[1] > 4.0f) {
                return;
            }
            long now = System.currentTimeMillis();
            if (now < nextShotAtMs || gun.onCooldown()) {
                return;
            }

            String mode = !fireModeOverride.isBlank() ? normalizeFireMode(fireModeOverride) : normalizeFireMode(gun.fireMode());
            double rpm = gun.rpm() > 0.0 ? gun.rpm() : 300.0;
            long intervalMs = computeBurstDelayMs(mode, rpm, consecutiveShots, dist);

            if (fireSingleShot(mc, player, main, wt, target)) {
                shotsFired++;
                consecutiveShots++;
                nextShotAtMs = now + intervalMs;
                if (!"auto".equals(mode)) {
                    shootKeyReleaseTicks = 1;
                }
                if (recoilComp) {
                    float comp = computeRecoilCompensationPitch(wt, consecutiveShots, ads, gun.baseRecoilDeg());
                    player.setXRot(clampPitch(player.getXRot() + comp));
                }
            }
        }

        private void tickBowOrCrossbow(
                Minecraft mc, LocalPlayer player, LivingEntity target, ItemStack stack, WeaponType wt, double dist) {
            if (!hasArrowsForVanillaWeapon(player, stack, wt)) {
                if (bowCharging) {
                    releaseBow(mc, player);
                }
                if (!"bow".equals(requestedMode) && !"ranged".equals(requestedMode)) {
                    tickMelee(mc, player, target, dist);
                }
                return;
            }
            double speed = defaultSpeed(wt);
            double grav = defaultGravity(wt);
            double drag = defaultDrag(wt);
            double yFrac = "center".equals(aimPoint) ? 0.55 : 0.85;
            double eyeX = player.getX();
            double eyeY = player.getEyeY();
            double eyeZ = player.getZ();
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * yFrac;
            double tz = target.getZ();
            updateTargetVelocity(target, tx, ty, tz);

            solveBallisticAim(eyeX, eyeY, eyeZ, tx, ty, tz,
                    velScratch[0], velScratch[1], velScratch[2],
                    speed, grav, drag, aimScratch, leadScratch);
            aimSmoothlyInto(player, aimScratch[0], aimScratch[1], 30.0f, errScratch);

            int lof = checkClientLineOfFire(mc.level, player, target,
                    eyeX, eyeY, eyeZ, leadScratch[0], leadScratch[1], leadScratch[2], speed);

            if (wt == WeaponType.CROSSBOW && CrossbowItem.isCharged(stack)) {
                if (lof == LOF_CLEAR && errScratch[0] <= 3.5f && errScratch[1] <= 3.5f
                        && !shouldDelayBowReleaseForIframes(target.getInvulnerableTime(), leadScratch[3])) {
                    mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
                    shotsFired++;
                }
                return;
            }

            if (!bowCharging) {
                setKeyDown(mc.options.keyUse, true);
                mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
                bowCharging = true;
                bowChargeTicks = 0;
                return;
            }
            bowChargeTicks++;
            int releaseAt = wt == WeaponType.CROSSBOW
                    ? CrossbowItem.getChargeDuration(stack, player) + 1
                    : 21;
            if (bowChargeTicks >= releaseAt && lof == LOF_CLEAR
                    && errScratch[0] <= 4.0f && errScratch[1] <= 4.0f
                    && !shouldDelayBowReleaseForIframes(target.getInvulnerableTime(), leadScratch[3])) {
                releaseBow(mc, player);
                shotsFired++;
            }
        }

        private void releaseBow(Minecraft mc, LocalPlayer player) {
            mc.gameMode.releaseUsingItem(player);
            setKeyDown(mc.options.keyUse, false);
            bowCharging = false;
            bowChargeTicks = 0;
        }

        private void finish(Status finalStatus, String outcomeLabel, String err) {
            this.status = finalStatus;
            this.outcome = outcomeLabel;
            this.error = err != null ? err : "";
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }
    }

    private final class ShootTask implements MindTask {
        private final String id;
        private final UUID targetUuid;
        private final boolean hasCoords;
        private final Vec3 fixedCoords;
        private final int targetRounds;
        private final boolean ads;
        private final String fireModeOverride;
        private final String aimPoint;
        private final int maxTicks;
        private final boolean recoilComp;
        private final boolean reloadIfEmpty;
        private final double rpmOverride;

        private Status status = Status.RUNNING;
        private String error = "";
        private int ticks = 0;
        private int shotsFired = 0;
        private int consecutiveShots = 0;
        private int reloadsTriggered = 0;
        private long nextShotAtMs = 0L;
        private int reloadWaitTicks = 0;
        private int reloadKeyHoldTicks = 0;
        private int shootKeyReleaseTicks = 0;
        private int bowChargeTicks = 0;
        private boolean bowCharging = false;
        private WeaponType lastWeaponType = WeaponType.OTHER;
        private String outcome = "active";

        // Zero-alloc per-tick scratch buffers & smoothed target velocity tracker
        private final float[] aimScratch = new float[2];
        private final float[] errScratch = new float[2];
        private final double[] leadScratch = new double[4];
        private final double[] velScratch = new double[3];
        private int trackedTargetId = -1;
        private double lastTargetX = 0.0;
        private double lastTargetY = 0.0;
        private double lastTargetZ = 0.0;
        private double emaVx = 0.0;
        private double emaVy = 0.0;
        private double emaVz = 0.0;
        private boolean hasVelSample = false;

        ShootTask(
                String id, UUID targetUuid, boolean hasCoords, Vec3 fixedCoords,
                int targetRounds, boolean ads, String fireModeOverride, String aimPoint,
                int maxTicks, boolean recoilComp, boolean reloadIfEmpty, double rpmOverride) {
            this.id = id;
            this.targetUuid = targetUuid;
            this.hasCoords = hasCoords;
            this.fixedCoords = fixedCoords;
            this.targetRounds = targetRounds;
            this.ads = ads;
            this.fireModeOverride = fireModeOverride;
            this.aimPoint = aimPoint;
            this.maxTicks = maxTicks;
            this.recoilComp = recoilComp;
            this.reloadIfEmpty = reloadIfEmpty;
            this.rpmOverride = rpmOverride;
        }

        @Override public String id() { return id; }
        @Override public String type() { return TASK_TYPE_SHOOT; }
        @Override public Status status() { return status; }
        @Override public double progress() { return Math.min(1.0, shotsFired / (double) Math.max(1, targetRounds)); }
        @Override public String errorMessage() { return error; }

        @Override
        public void cancel() {
            if (!isDone()) {
                status = Status.CANCELLED;
                outcome = "cancelled";
            }
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("outcome", outcome);
            o.addProperty("weaponType", lastWeaponType.name());
            o.addProperty("shotsFired", shotsFired);
            o.addProperty("targetRounds", targetRounds);
            o.addProperty("reloadsTriggered", reloadsTriggered);
            o.addProperty("ticks", ticks);
            return o;
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null || mc.level == null || mc.gameMode == null) {
                finish(Status.FAILED, "client_unavailable", "Client player/level/gameMode unavailable");
                return;
            }
            ticks++;
            if (shotsFired >= targetRounds) {
                finish(Status.SUCCEEDED, "rounds_completed", "");
                return;
            }
            if (ticks > maxTicks) {
                finish(Status.SUCCEEDED, "timeout", "");
                return;
            }

            LocalPlayer player = mc.player;
            ItemStack main = player.getMainHandItem();
            WeaponType wt = detectWeaponType(player, main);
            lastWeaponType = wt;
            if (!wt.isRanged()) {
                finish(Status.FAILED, "no_ranged_weapon", "Mainhand is no longer a ranged weapon: " + itemIdOf(main));
                return;
            }

            if (reloadKeyHoldTicks > 0) {
                reloadKeyHoldTicks--;
                if (reloadKeyHoldTicks == 0) {
                    KeyMapping rk = FirearmReflection.findReloadKey(mc, wt);
                    if (rk != null) setKeyDown(rk, false);
                }
            }
            if (shootKeyReleaseTicks > 0) {
                shootKeyReleaseTicks--;
                if (shootKeyReleaseTicks == 0) {
                    releaseShootInputs(mc, wt);
                }
            }

            LivingEntity targetEntity = targetUuid != null
                    ? resolveTargetEntity(mc, player, targetUuid, -1, 128.0, false)
                    : null;
            if (targetUuid != null && targetEntity == null && !hasCoords) {
                finish(Status.SUCCEEDED, "target_lost", "");
                return;
            }

            double eyeX = player.getX();
            double eyeY = player.getEyeY();
            double eyeZ = player.getZ();
            double yFrac = "center".equals(aimPoint) ? 0.55 : 0.85;
            double tx;
            double ty;
            double tz;
            if (targetEntity != null) {
                if (isProtectedFriendlyEntity(player, targetEntity)) {
                    finish(Status.SUCCEEDED, "protected_target", "");
                    return;
                }
                tx = targetEntity.getX();
                ty = targetEntity.getY() + targetEntity.getBbHeight() * yFrac;
                tz = targetEntity.getZ();
                Vec3 dm = targetEntity.getDeltaMovement();
                int tid = targetEntity.getId();
                boolean hasDelta = (trackedTargetId == tid);
                double pvx = hasDelta ? (tx - lastTargetX) : 0.0;
                double pvy = hasDelta ? (ty - lastTargetY) : 0.0;
                double pvz = hasDelta ? (tz - lastTargetZ) : 0.0;
                if (!hasDelta) {
                    hasVelSample = false;
                }
                estimateTargetVelocity(targetEntity.onGround(), dm.x, dm.y, dm.z,
                        hasDelta, pvx, pvy, pvz, hasVelSample, emaVx, emaVy, emaVz, velScratch);
                trackedTargetId = tid;
                lastTargetX = tx;
                lastTargetY = ty;
                lastTargetZ = tz;
                emaVx = velScratch[0];
                emaVy = velScratch[1];
                emaVz = velScratch[2];
                hasVelSample = true;
            } else {
                tx = fixedCoords.x;
                ty = fixedCoords.y;
                tz = fixedCoords.z;
                velScratch[0] = 0.0;
                velScratch[1] = 0.0;
                velScratch[2] = 0.0;
            }

            if (wt == WeaponType.BOW || wt == WeaponType.CROSSBOW) {
                if (!hasArrowsForVanillaWeapon(player, main, wt)) {
                    finish(Status.SUCCEEDED, "out_of_ammo", "");
                    return;
                }
                double speed = defaultSpeed(wt);
                double grav = defaultGravity(wt);
                double drag = defaultDrag(wt);
                solveBallisticAim(eyeX, eyeY, eyeZ, tx, ty, tz,
                        velScratch[0], velScratch[1], velScratch[2],
                        speed, grav, drag, aimScratch, leadScratch);
                aimSmoothlyInto(player, aimScratch[0], aimScratch[1], 40.0f, errScratch);

                int lof = checkClientLineOfFire(mc.level, player, targetEntity,
                        eyeX, eyeY, eyeZ, leadScratch[0], leadScratch[1], leadScratch[2], speed);
                if (lof == LOF_FRIENDLY) {
                    return;
                }
                if (wt == WeaponType.CROSSBOW && CrossbowItem.isCharged(main)) {
                    if (lof == LOF_CLEAR && errScratch[0] <= 2.5f && errScratch[1] <= 2.5f) {
                        mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
                        shotsFired++;
                    }
                    return;
                }
                if (!bowCharging) {
                    setKeyDown(mc.options.keyUse, true);
                    mc.gameMode.useItem(player, InteractionHand.MAIN_HAND);
                    bowCharging = true;
                    bowChargeTicks = 0;
                    return;
                }
                bowChargeTicks++;
                int releaseAt = wt == WeaponType.CROSSBOW
                        ? CrossbowItem.getChargeDuration(main, player) + 1
                        : 21;
                if (bowChargeTicks >= releaseAt && lof == LOF_CLEAR
                        && errScratch[0] <= 3.0f && errScratch[1] <= 3.0f) {
                    mc.gameMode.releaseUsingItem(player);
                    setKeyDown(mc.options.keyUse, false);
                    bowCharging = false;
                    bowChargeTicks = 0;
                    shotsFired++;
                }
                return;
            }

            // Firearm shoot branch.
            GunInspection gun = FirearmReflection.inspect(mc, player, main, wt);
            if (reloadWaitTicks > 0) {
                reloadWaitTicks--;
                if (!gun.reloading() && gun.ammoInMag() > 0) {
                    reloadWaitTicks = 0;
                } else {
                    return;
                }
            }
            if (gun.reloading()) {
                return;
            }
            if (gun.ammoInMag() == 0 && !gun.bulletInBarrel()) {
                if (reloadIfEmpty && (player.isCreative() || gun.hasInventoryAmmo() || hasLikelyAmmoInInventory(player, wt))) {
                    String trig = triggerReload(mc, player, main, wt);
                    if (!trig.isEmpty()) {
                        reloadsTriggered++;
                        reloadWaitTicks = Math.max(15, gun.reloadDurationTicks() + 10);
                        reloadKeyHoldTicks = 2;
                        consecutiveShots = 0;
                        return;
                    }
                }
                finish(Status.SUCCEEDED, "out_of_ammo", "");
                return;
            }

            if (ads) {
                setAds(mc, player, wt, true);
            }

            double speed = gun.bulletSpeedBlocksPerTick() > 0.5 ? gun.bulletSpeedBlocksPerTick() : defaultSpeed(wt);
            double grav = gun.bulletGravityPerTickSq() >= 0.0 ? gun.bulletGravityPerTickSq() : defaultGravity(wt);
            double drag = defaultDrag(wt);
            solveBallisticAim(eyeX, eyeY, eyeZ, tx, ty, tz,
                    velScratch[0], velScratch[1], velScratch[2],
                    speed, grav, drag, aimScratch, leadScratch);
            aimSmoothlyInto(player, aimScratch[0], aimScratch[1], 45.0f, errScratch);

            // Strict friendly-fire guard (never fire into owner/allies/pets or solid walls).
            int lof = checkClientLineOfFire(mc.level, player, targetEntity,
                    eyeX, eyeY, eyeZ, leadScratch[0], leadScratch[1], leadScratch[2], speed);
            if (lof != LOF_CLEAR) {
                releaseShootInputs(mc, wt);
                return;
            }

            if (errScratch[0] > 3.0f || errScratch[1] > 3.0f) {
                return;
            }

            long now = System.currentTimeMillis();
            if (now < nextShotAtMs || gun.onCooldown()) {
                return;
            }

            String mode = !fireModeOverride.isBlank() ? normalizeFireMode(fireModeOverride) : normalizeFireMode(gun.fireMode());
            double rpm = rpmOverride > 0.0 ? rpmOverride : (gun.rpm() > 0.0 ? gun.rpm() : 300.0);
            double dist = Math.sqrt((tx - eyeX) * (tx - eyeX) + (ty - eyeY) * (ty - eyeY) + (tz - eyeZ) * (tz - eyeZ));
            long intervalMs = computeBurstDelayMs(mode, rpm, consecutiveShots, dist);

            if (fireSingleShot(mc, player, main, wt, targetEntity)) {
                shotsFired++;
                consecutiveShots++;
                nextShotAtMs = now + intervalMs;
                if (!"auto".equals(mode) || shotsFired >= targetRounds) {
                    shootKeyReleaseTicks = 1;
                }
                if (recoilComp) {
                    float comp = computeRecoilCompensationPitch(wt, consecutiveShots, ads, gun.baseRecoilDeg());
                    player.setXRot(clampPitch(player.getXRot() + comp));
                }
            }
        }

        private void finish(Status finalStatus, String outcomeLabel, String err) {
            this.status = finalStatus;
            this.outcome = outcomeLabel;
            this.error = err != null ? err : "";
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }
    }

    private final class ReloadTask implements MindTask {
        private final String id;
        private final int timeoutTicks;
        private final boolean force;

        private Status status = Status.RUNNING;
        private String error = "";
        private int ticks = 0;
        private int ammoBefore = -1;
        private int ammoAfter = -1;
        private boolean sawReloading = false;
        private String triggerMethod = "";
        private WeaponType weaponType = WeaponType.OTHER;
        private String outcome = "active";

        ReloadTask(String id, int timeoutTicks, boolean force) {
            this.id = id;
            this.timeoutTicks = timeoutTicks;
            this.force = force;
        }

        @Override public String id() { return id; }
        @Override public String type() { return TASK_TYPE_RELOAD; }
        @Override public Status status() { return status; }
        @Override public double progress() { return Math.min(1.0, ticks / (double) Math.max(1, timeoutTicks)); }
        @Override public String errorMessage() { return error; }

        @Override
        public void cancel() {
            if (!isDone()) {
                status = Status.CANCELLED;
                outcome = "cancelled";
            }
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }

        @Override
        public JsonObject resultJson() {
            JsonObject o = new JsonObject();
            o.addProperty("outcome", outcome);
            o.addProperty("weaponType", weaponType.name());
            o.addProperty("triggerMethod", triggerMethod);
            o.addProperty("ammoBefore", ammoBefore);
            o.addProperty("ammoAfter", ammoAfter);
            o.addProperty("ticks", ticks);
            return o;
        }

        @Override
        public void tick(Minecraft mc) {
            if (isDone()) {
                return;
            }
            if (mc == null || mc.player == null) {
                finish(Status.FAILED, "no_player", "Player unavailable");
                return;
            }
            LocalPlayer player = mc.player;
            ItemStack main = player.getMainHandItem();
            weaponType = detectWeaponType(player, main);
            if (!weaponType.isFirearm()) {
                finish(Status.FAILED, "not_a_firearm", "Mainhand item is not a firearm");
                return;
            }
            GunInspection gun = FirearmReflection.inspect(mc, player, main, weaponType);
            if (ticks == 0) {
                ammoBefore = gun.ammoInMag();
                if (!force && !player.isCreative() && !gun.hasInventoryAmmo() && !hasLikelyAmmoInInventory(player, weaponType)) {
                    finish(Status.FAILED, "no_ammo", "No compatible ammo in inventory");
                    return;
                }
                triggerMethod = triggerReload(mc, player, main, weaponType);
                ticks = 1;
                return;
            }
            ticks++;
            if (ticks == 3) {
                KeyMapping rk = FirearmReflection.findReloadKey(mc, weaponType);
                if (rk != null) setKeyDown(rk, false);
            }
            if (gun.reloading()) {
                sawReloading = true;
            }
            ammoAfter = gun.ammoInMag();
            boolean ammoIncreased = ammoBefore >= 0 && ammoAfter > ammoBefore;
            boolean finishedAfterStart = sawReloading && !gun.reloading();
            if (ammoIncreased || finishedAfterStart) {
                finish(Status.SUCCEEDED, "reloaded", "");
                return;
            }
            if (ticks >= timeoutTicks) {
                finish(Status.SUCCEEDED, "timeout", "");
            }
        }

        private void finish(Status finalStatus, String outcomeLabel, String err) {
            this.status = finalStatus;
            this.outcome = outcomeLabel;
            this.error = err != null ? err : "";
            activeTaskIds.remove(id);
            releaseAllInputs(Minecraft.getInstance());
        }
    }

    // -------------------------------------------------------------------------
    // Soft-Reflection Adapters for TaCZ, PointBlank, JEG, and NTGL
    // (All class/method names verified via javap against MC 26.4 mod jars;
    //  all MethodHandles and KeyMappings are resolved ONCE and cached!)
    // -------------------------------------------------------------------------

    private static final class FirearmReflection {
        private static final Map<String, Class<?>> CLASS_CACHE = new ConcurrentHashMap<>();
        private static final Class<?> MISSING = Void.class;

        private static final int WEAPON_TYPE_COUNT = WeaponType.values().length;
        private static volatile Options cachedOptionsRef;
        private static volatile KeyMapping[] cachedReloadKeys = new KeyMapping[WEAPON_TYPE_COUNT];
        private static volatile boolean[] reloadKeyResolved = new boolean[WEAPON_TYPE_COUNT];
        private static volatile KeyMapping[] cachedAimKeys = new KeyMapping[WEAPON_TYPE_COUNT];
        private static volatile boolean[] aimKeyResolved = new boolean[WEAPON_TYPE_COUNT];
        private static volatile KeyMapping[] cachedShootKeys = new KeyMapping[WEAPON_TYPE_COUNT];
        private static volatile boolean[] shootKeyResolved = new boolean[WEAPON_TYPE_COUNT];

        private static volatile TaczClientHandles taczHandles;
        private static volatile PointBlankHandles pointBlankHandles;
        private static volatile JegHandles jegHandles;
        private static volatile NtglHandles ntglHandles;

        private static Class<?> load(String fqcn) {
            Class<?> c = CLASS_CACHE.computeIfAbsent(fqcn, name -> {
                try {
                    return Class.forName(name);
                } catch (Throwable ignored) {
                    return MISSING;
                }
            });
            return c == MISSING ? null : c;
        }

        private static MethodHandle unreflectPublic(Class<?> owner, String name, Class<?>... params) {
            if (owner == null) {
                return null;
            }
            try {
                Method m = owner.getMethod(name, params);
                return MethodHandles.publicLookup().unreflect(m);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle unreflectCtor(Class<?> owner, Class<?>... params) {
            if (owner == null) {
                return null;
            }
            try {
                Constructor<?> c = owner.getConstructor(params);
                return MethodHandles.publicLookup().unreflectConstructor(c);
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static final class TaczClientHandles {
            final Class<?> iGunCls;
            final MethodHandle iGunGetOrNull;
            final MethodHandle iGunGetGunId;
            final MethodHandle iGunGetCurrentAmmoCount;
            final MethodHandle iGunHasBulletInBarrel;
            final MethodHandle iGunGetFireMode;
            final MethodHandle iGunUseDummyAmmo;
            final MethodHandle iGunGetDummyAmmoAmount;
            final MethodHandle iGunGetMaxDummyAmmoAmount;
            final MethodHandle iGunHasInventoryAmmo;
            final MethodHandle timelessGetClientGunIndex;
            final MethodHandle clientOpFromLocalPlayer;
            final MethodHandle clientOpIsAim;
            final MethodHandle clientOpGetShootCoolDown;
            final MethodHandle clientOpAim;
            final MethodHandle clientOpShoot;
            final MethodHandle clientOpReload;
            final MethodHandle gunOpFromLiving;
            final MethodHandle gunOpGetSynReloadState;
            final MethodHandle gunOpGetSynIsAiming;

            // Lazily bound once on first live gunData/bullet/reloadState class observation.
            volatile MethodHandle idxGetGunData;
            volatile MethodHandle gunDataGetAmmoAmount;
            volatile MethodHandle gunDataGetRoundsPerMinute;
            volatile MethodHandle gunDataGetBulletData;
            volatile MethodHandle gunDataGetReloadData;
            volatile MethodHandle bulletGetSpeed;
            volatile MethodHandle bulletGetGravity;
            volatile MethodHandle reloadDataGetFeed;
            volatile MethodHandle feedGetEmptyTime;
            volatile MethodHandle reloadStateGetType;
            volatile MethodHandle reloadTypeIsReloading;
            volatile boolean dataHandlesBound;
            volatile boolean reloadHandlesBound;

            TaczClientHandles() {
                iGunCls = load("com.tacz.guns.api.item.IGun");
                iGunGetOrNull = unreflectPublic(iGunCls, "getIGunOrNull", ItemStack.class);
                iGunGetGunId = unreflectPublic(iGunCls, "getGunId", ItemStack.class);
                iGunGetCurrentAmmoCount = unreflectPublic(iGunCls, "getCurrentAmmoCount", ItemStack.class);
                iGunHasBulletInBarrel = unreflectPublic(iGunCls, "hasBulletInBarrel", ItemStack.class);
                iGunGetFireMode = unreflectPublic(iGunCls, "getFireMode", ItemStack.class);
                iGunUseDummyAmmo = unreflectPublic(iGunCls, "useDummyAmmo", ItemStack.class);
                iGunGetDummyAmmoAmount = unreflectPublic(iGunCls, "getDummyAmmoAmount", ItemStack.class);
                iGunGetMaxDummyAmmoAmount = unreflectPublic(iGunCls, "getMaxDummyAmmoAmount", ItemStack.class);
                iGunHasInventoryAmmo = unreflectPublic(iGunCls, "hasInventoryAmmo",
                        LivingEntity.class, ItemStack.class, boolean.class);

                Class<?> apiCls = load("com.tacz.guns.api.TimelessAPI");
                timelessGetClientGunIndex = unreflectPublic(apiCls, "getClientGunIndex", Identifier.class);

                Class<?> clientOpCls = load("com.tacz.guns.api.client.gameplay.IClientPlayerGunOperator");
                clientOpFromLocalPlayer = unreflectPublic(clientOpCls, "fromLocalPlayer", LocalPlayer.class);
                clientOpIsAim = unreflectPublic(clientOpCls, "isAim");
                clientOpGetShootCoolDown = unreflectPublic(clientOpCls, "getClientShootCoolDown");
                clientOpAim = unreflectPublic(clientOpCls, "aim", boolean.class);
                clientOpShoot = unreflectPublic(clientOpCls, "shoot");
                clientOpReload = unreflectPublic(clientOpCls, "reload");

                Class<?> opCls = load("com.tacz.guns.api.entity.IGunOperator");
                gunOpFromLiving = unreflectPublic(opCls, "fromLivingEntity", LivingEntity.class);
                gunOpGetSynReloadState = unreflectPublic(opCls, "getSynReloadState");
                gunOpGetSynIsAiming = unreflectPublic(opCls, "getSynIsAiming");
            }

            void ensureDataHandles(Object idx) {
                if (dataHandlesBound || idx == null) {
                    return;
                }
                synchronized (this) {
                    if (dataHandlesBound) return;
                    idxGetGunData = unreflectPublic(idx.getClass(), "getGunData");
                    try {
                        Object gunData = idxGetGunData != null ? idxGetGunData.invoke(idx) : null;
                        if (gunData != null) {
                            Class<?> gdc = gunData.getClass();
                            gunDataGetAmmoAmount = unreflectPublic(gdc, "getAmmoAmount");
                            gunDataGetRoundsPerMinute = unreflectPublic(gdc, "getRoundsPerMinute");
                            gunDataGetBulletData = unreflectPublic(gdc, "getBulletData");
                            gunDataGetReloadData = unreflectPublic(gdc, "getReloadData");
                            Object bullet = gunDataGetBulletData != null ? gunDataGetBulletData.invoke(gunData) : null;
                            if (bullet != null) {
                                bulletGetSpeed = unreflectPublic(bullet.getClass(), "getSpeed");
                                bulletGetGravity = unreflectPublic(bullet.getClass(), "getGravity");
                            }
                            Object rData = gunDataGetReloadData != null ? gunDataGetReloadData.invoke(gunData) : null;
                            if (rData != null) {
                                reloadDataGetFeed = unreflectPublic(rData.getClass(), "getFeed");
                                Object feed = reloadDataGetFeed != null ? reloadDataGetFeed.invoke(rData) : null;
                                if (feed != null) {
                                    feedGetEmptyTime = unreflectPublic(feed.getClass(), "getEmptyTime");
                                }
                            }
                        }
                    } catch (Throwable ignored) {
                    }
                    dataHandlesBound = true;
                }
            }

            void ensureReloadStateHandles(Object reloadState) {
                if (reloadHandlesBound || reloadState == null) {
                    return;
                }
                synchronized (this) {
                    if (reloadHandlesBound) return;
                    reloadStateGetType = unreflectPublic(reloadState.getClass(), "getStateType");
                    try {
                        Object st = reloadStateGetType != null ? reloadStateGetType.invoke(reloadState) : null;
                        if (st != null) {
                            reloadTypeIsReloading = unreflectPublic(st.getClass(), "isReloading");
                        }
                    } catch (Throwable ignored) {
                    }
                    reloadHandlesBound = true;
                }
            }
        }

        private static final class PointBlankHandles {
            final Class<?> gunCls;
            final Class<?> fmiCls;
            final MethodHandle getFireModeInstance;
            final MethodHandle getAmmo;
            final MethodHandle getMaxAmmoCapacity;
            final MethodHandle fmiGetType;
            final MethodHandle getSelectedFireModeType;
            final MethodHandle getRpm;
            final MethodHandle isAiming;
            final MethodHandle canReloadGun;
            final MethodHandle stateGetMainHeldState;
            final MethodHandle stateIsReloading;
            final MethodHandle stateIsAiming;
            final MethodHandle stateIsPreparingFiring;
            final MethodHandle stateGetAmmoCount;
            final MethodHandle stateTryReload;
            final MethodHandle stateTryFire;

            PointBlankHandles() {
                gunCls = load("com.vicmatskiv.pointblank.item.GunItem");
                fmiCls = load("com.vicmatskiv.pointblank.item.FireModeInstance");
                getFireModeInstance = unreflectPublic(gunCls, "getFireModeInstance", ItemStack.class);
                getAmmo = fmiCls != null ? unreflectPublic(gunCls, "getAmmo", ItemStack.class, fmiCls) : null;
                getMaxAmmoCapacity = fmiCls != null ? unreflectPublic(gunCls, "getMaxAmmoCapacity", ItemStack.class, fmiCls) : null;
                fmiGetType = unreflectPublic(fmiCls, "getType");
                getSelectedFireModeType = unreflectPublic(gunCls, "getSelectedFireModeType", ItemStack.class);
                getRpm = unreflectPublic(gunCls, "getRpm");
                isAiming = unreflectPublic(gunCls, "isAiming", ItemStack.class);
                canReloadGun = fmiCls != null ? unreflectPublic(gunCls, "canReloadGun", ItemStack.class, Player.class, fmiCls) : null;

                Class<?> stateCls = load("com.vicmatskiv.pointblank.client.GunClientState");
                stateGetMainHeldState = unreflectPublic(stateCls, "getMainHeldState", Player.class);
                stateIsReloading = unreflectPublic(stateCls, "isReloading");
                stateIsAiming = unreflectPublic(stateCls, "isAiming");
                stateIsPreparingFiring = unreflectPublic(stateCls, "isPreparingFiring");
                stateGetAmmoCount = fmiCls != null ? unreflectPublic(stateCls, "getAmmoCount", fmiCls) : null;
                stateTryReload = unreflectPublic(stateCls, "tryReload", LivingEntity.class, ItemStack.class);
                stateTryFire = unreflectPublic(stateCls, "tryFire", LivingEntity.class, ItemStack.class, Entity.class);
            }
        }

        private static final class JegHandles {
            final Class<?> gunCls;
            final MethodHandle isInventoryFedGun;
            final MethodHandle getMagazineAmmo;
            final MethodHandle isAutomatic;
            final MethodHandle isReloading;
            final MethodHandle countInventoryAmmo;
            final MethodHandle getStats;
            final MethodHandle aimGet;
            final MethodHandle aimIsAiming;

            volatile MethodHandle statsMagazineSize;
            volatile MethodHandle statsFireDelay;
            volatile MethodHandle statsTotalReloadTime;
            volatile MethodHandle statsProjectileSpeed;
            volatile MethodHandle statsGravity;
            volatile MethodHandle statsRecoilKick;
            volatile boolean statsBound;

            JegHandles() {
                gunCls = load("ttv.migami.jeg.item.GunItem");
                isInventoryFedGun = unreflectPublic(gunCls, "isInventoryFedGun");
                getMagazineAmmo = unreflectPublic(gunCls, "getMagazineAmmo", ItemStack.class);
                isAutomatic = unreflectPublic(gunCls, "isAutomatic");
                isReloading = unreflectPublic(gunCls, "isReloading", ItemStack.class);
                countInventoryAmmo = unreflectPublic(gunCls, "countInventoryAmmo", Player.class);
                getStats = unreflectPublic(gunCls, "getStats");

                Class<?> aimCls = load("ttv.migami.jeg.client.handler.AimingHandler");
                aimGet = unreflectPublic(aimCls, "get");
                aimIsAiming = unreflectPublic(aimCls, "isAiming");
            }

            void ensureStatsHandles(Object stats) {
                if (statsBound || stats == null) {
                    return;
                }
                synchronized (this) {
                    if (statsBound) return;
                    Class<?> sc = stats.getClass();
                    statsMagazineSize = unreflectPublic(sc, "magazineSize");
                    statsFireDelay = unreflectPublic(sc, "fireDelay");
                    statsTotalReloadTime = unreflectPublic(sc, "totalReloadTime");
                    statsProjectileSpeed = unreflectPublic(sc, "projectileSpeed");
                    statsGravity = unreflectPublic(sc, "gravity");
                    statsRecoilKick = unreflectPublic(sc, "recoilKick");
                    statsBound = true;
                }
            }
        }

        private static final class NtglHandles {
            final MethodHandle isGun;
            final MethodHandle wdCtor;
            final MethodHandle getAmmoCount;
            final MethodHandle hasAmmo;
            final MethodHandle getFireMode;
            final MethodHandle isAuto;
            final MethodHandle getMaxAmmo;
            final MethodHandle getRate;
            final MethodHandle getReloadStart;
            final MethodHandle getReloadTime;
            final MethodHandle getReloadEnd;
            final MethodHandle getProjectileSpeed;
            final MethodHandle getProjectileGravity;
            final MethodHandle getRecoilAngle;
            final MethodHandle relGet;
            final MethodHandle relIsReloading;
            final MethodHandle relStartReloading;
            final Object primaryWeaponMode;
            final MethodHandle aimGet;
            final MethodHandle aimIsAiming;
            final MethodHandle shootGet;
            final MethodHandle shootIsOnCooldown;

            NtglHandles() {
                Class<?> modHelper = load("com.nukateam.ntgl.common.util.util.WeaponModifierHelper");
                Class<?> stateHelper = load("com.nukateam.ntgl.common.util.util.WeaponStateHelper");
                Class<?> wdCls = load("com.nukateam.ntgl.common.data.WeaponData");
                isGun = unreflectPublic(modHelper, "isGun", ItemStack.class);
                wdCtor = unreflectCtor(wdCls, ItemStack.class, LivingEntity.class);
                getAmmoCount = wdCls != null ? unreflectPublic(stateHelper, "getAmmoCount", wdCls) : null;
                hasAmmo = wdCls != null ? unreflectPublic(stateHelper, "hasAmmo", wdCls) : null;
                getFireMode = wdCls != null ? unreflectPublic(stateHelper, "getFireMode", wdCls) : null;
                isAuto = wdCls != null ? unreflectPublic(modHelper, "isAuto", wdCls) : null;
                getMaxAmmo = wdCls != null ? unreflectPublic(modHelper, "getMaxAmmo", wdCls) : null;
                getRate = wdCls != null ? unreflectPublic(modHelper, "getRate", wdCls) : null;
                getReloadStart = wdCls != null ? unreflectPublic(modHelper, "getReloadStart", wdCls) : null;
                getReloadTime = wdCls != null ? unreflectPublic(modHelper, "getReloadTime", wdCls) : null;
                getReloadEnd = wdCls != null ? unreflectPublic(modHelper, "getReloadEnd", wdCls) : null;
                getProjectileSpeed = wdCls != null ? unreflectPublic(modHelper, "getProjectileSpeed", wdCls, int.class) : null;
                getProjectileGravity = wdCls != null ? unreflectPublic(modHelper, "getProjectileGravity", wdCls, double.class) : null;
                getRecoilAngle = wdCls != null ? unreflectPublic(modHelper, "getRecoilAngle", wdCls) : null;

                Class<?> relCls = load("com.nukateam.ntgl.client.util.handler.ClientReloadHandler");
                Class<?> modeCls = load("com.nukateam.ntgl.common.data.holders.WeaponMode");
                relGet = unreflectPublic(relCls, "get");
                relIsReloading = unreflectPublic(relCls, "isReloading", LivingEntity.class, InteractionHand.class);
                relStartReloading = modeCls != null ? unreflectPublic(relCls, "startReloading", modeCls) : null;
                Object primary = null;
                if (modeCls != null) {
                    try {
                        primary = modeCls.getField("PRIMARY").get(null);
                    } catch (Throwable ignored) {
                    }
                    if (primary == null) {
                        Object[] vals = modeCls.getEnumConstants();
                        if (vals != null && vals.length > 0) primary = vals[0];
                    }
                }
                primaryWeaponMode = primary;

                Class<?> aimCls = load("com.nukateam.ntgl.client.util.handler.AimingHandler");
                aimGet = unreflectPublic(aimCls, "get");
                aimIsAiming = unreflectPublic(aimCls, "isAiming");

                Class<?> shootCls = load("com.nukateam.ntgl.client.util.handler.ClientShootingHandler");
                shootGet = unreflectPublic(shootCls, "get");
                shootIsOnCooldown = unreflectPublic(shootCls, "isOnCooldown", LivingEntity.class, InteractionHand.class);
            }
        }

        private static TaczClientHandles tacz() {
            TaczClientHandles h = taczHandles;
            if (h == null) {
                h = new TaczClientHandles();
                taczHandles = h;
            }
            return h;
        }

        private static PointBlankHandles pointBlank() {
            PointBlankHandles h = pointBlankHandles;
            if (h == null) {
                h = new PointBlankHandles();
                pointBlankHandles = h;
            }
            return h;
        }

        private static JegHandles jeg() {
            JegHandles h = jegHandles;
            if (h == null) {
                h = new JegHandles();
                jegHandles = h;
            }
            return h;
        }

        private static NtglHandles ntgl() {
            NtglHandles h = ntglHandles;
            if (h == null) {
                h = new NtglHandles();
                ntglHandles = h;
            }
            return h;
        }

        /** Computed once per Item class via {@link ClassValue} (zero per-tick overhead). */
        static WeaponType detectByClassOnly(Class<?> cls) {
            if (cls == null) {
                return WeaponType.OTHER;
            }
            String clsName = cls.getName().toLowerCase(Locale.ROOT);
            if (clsName.contains("com.tacz.guns") && clsName.contains("gun")) {
                return WeaponType.TACZ_FIREARM;
            }
            if (clsName.contains("com.vicmatskiv.pointblank") && clsName.contains("gun")) {
                return WeaponType.POINTBLANK_FIREARM;
            }
            if (clsName.contains("ttv.migami.jeg") && clsName.contains("gun")) {
                return WeaponType.JEG_FIREARM;
            }
            if (clsName.contains("com.nukateam.ntgl") && (clsName.contains("gun") || clsName.contains("weapon"))) {
                return WeaponType.NTGL_FIREARM;
            }
            PointBlankHandles pb = pointBlank();
            if (pb.gunCls != null && pb.gunCls.isAssignableFrom(cls)) {
                return WeaponType.POINTBLANK_FIREARM;
            }
            JegHandles jg = jeg();
            if (jg.gunCls != null && jg.gunCls.isAssignableFrom(cls)) {
                return WeaponType.JEG_FIREARM;
            }
            return WeaponType.OTHER;
        }

        /** Stack-level fallback only consulted when Item class wasn't directly classified. */
        static WeaponType detectByStackHelperOrComponent(ItemStack stack) {
            try {
                TaczClientHandles th = tacz();
                if (th.iGunGetOrNull != null && th.iGunGetOrNull.invoke(stack) != null) {
                    return WeaponType.TACZ_FIREARM;
                }
            } catch (Throwable ignored) {
            }
            try {
                NtglHandles nh = ntgl();
                if (nh.isGun != null && asBool(nh.isGun.invoke(stack))) {
                    return WeaponType.NTGL_FIREARM;
                }
            } catch (Throwable ignored) {
            }
            try {
                DataComponentMap comps = stack.getComponents();
                for (DataComponentType<?> type : comps.keySet()) {
                    Identifier id = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(type);
                    if (id == null) continue;
                    String ns = id.getNamespace();
                    String path = id.getPath();
                    if ("tacz".equals(ns) && ("gun_id".equals(path) || "gun_current_ammo_count".equals(path))) {
                        return WeaponType.TACZ_FIREARM;
                    }
                    if (("jeg".equals(ns) || "jegn".equals(ns)) && "gun_ammo".equals(path)) {
                        return WeaponType.JEG_FIREARM;
                    }
                    if ("pointblank".equals(ns) && path.contains("ammo")) {
                        return WeaponType.POINTBLANK_FIREARM;
                    }
                    if ("ntgl".equals(ns) && path.contains("ammo")) {
                        return WeaponType.NTGL_FIREARM;
                    }
                }
            } catch (Throwable ignored) {
            }
            return WeaponType.OTHER;
        }

        static GunInspection inspect(Minecraft mc, LocalPlayer player, ItemStack stack, WeaponType wt) {
            String reloadKey = keyName(findReloadKey(mc, wt));
            String aimKey = keyName(findAimKey(mc, wt));
            String shootKey = keyName(findShootKey(mc, wt));
            return switch (wt) {
                case TACZ_FIREARM -> inspectTacz(player, stack, reloadKey, aimKey, shootKey);
                case POINTBLANK_FIREARM -> inspectPointBlank(player, stack, reloadKey, aimKey, shootKey);
                case JEG_FIREARM -> inspectJeg(player, stack, reloadKey, aimKey, shootKey);
                case NTGL_FIREARM -> inspectNtgl(player, stack, reloadKey, aimKey, shootKey);
                default -> inspectGeneric(wt, reloadKey, aimKey, shootKey);
            };
        }

        private static GunInspection inspectTacz(
                LocalPlayer player, ItemStack stack, String reloadKey, String aimKey, String shootKey) {
            TaczClientHandles h = tacz();
            boolean detected = false;
            String gunId = "";
            int ammo = -1;
            int maxAmmo = -1;
            boolean barrel = false;
            String fireMode = "semi";
            double rpm = 300.0;
            boolean reloading = false;
            boolean aiming = false;
            int reloadTicks = 45;
            double speed = 12.0;
            double gravity = 0.025;
            boolean hasInvAmmo = false;
            boolean onCooldown = false;

            try {
                Object iGun = h.iGunGetOrNull != null ? h.iGunGetOrNull.invoke(stack) : null;
                if (iGun != null) {
                    detected = true;
                    Object idObj = h.iGunGetGunId != null ? h.iGunGetGunId.invoke(iGun, stack) : null;
                    if (idObj != null) gunId = idObj.toString();
                    if (h.iGunGetCurrentAmmoCount != null) {
                        ammo = asInt(h.iGunGetCurrentAmmoCount.invoke(iGun, stack), -1);
                    }
                    if (h.iGunHasBulletInBarrel != null) {
                        barrel = asBool(h.iGunHasBulletInBarrel.invoke(iGun, stack));
                    }
                    Object fm = h.iGunGetFireMode != null ? h.iGunGetFireMode.invoke(iGun, stack) : null;
                    if (fm != null) fireMode = normalizeFireMode(fm.toString());
                    boolean useDummy = h.iGunUseDummyAmmo != null && asBool(h.iGunUseDummyAmmo.invoke(iGun, stack));
                    if (useDummy) {
                        if (h.iGunGetDummyAmmoAmount != null) {
                            ammo = asInt(h.iGunGetDummyAmmoAmount.invoke(iGun, stack), ammo);
                        }
                        if (h.iGunGetMaxDummyAmmoAmount != null) {
                            maxAmmo = asInt(h.iGunGetMaxDummyAmmoAmount.invoke(iGun, stack), maxAmmo);
                        }
                    }
                    if (h.iGunHasInventoryAmmo != null) {
                        hasInvAmmo = asBool(h.iGunHasInventoryAmmo.invoke(iGun, (LivingEntity) player, stack, false));
                    }
                    if (idObj instanceof Identifier ident && h.timelessGetClientGunIndex != null) {
                        Object optIdx = h.timelessGetClientGunIndex.invoke(ident);
                        if (optIdx instanceof Optional<?> opt && opt.isPresent()) {
                            Object idx = opt.get();
                            h.ensureDataHandles(idx);
                            Object gunData = h.idxGetGunData != null ? h.idxGetGunData.invoke(idx) : null;
                            if (gunData != null) {
                                if (maxAmmo < 0 && h.gunDataGetAmmoAmount != null) {
                                    maxAmmo = asInt(h.gunDataGetAmmoAmount.invoke(gunData), -1);
                                }
                                if (h.gunDataGetRoundsPerMinute != null) {
                                    int dataRpm = asInt(h.gunDataGetRoundsPerMinute.invoke(gunData), 0);
                                    if (dataRpm > 0) rpm = dataRpm;
                                }
                                Object bullet = h.gunDataGetBulletData != null ? h.gunDataGetBulletData.invoke(gunData) : null;
                                if (bullet != null) {
                                    if (h.bulletGetSpeed != null) {
                                        double sp = asDouble(h.bulletGetSpeed.invoke(bullet), 0.0);
                                        if (sp > 0.0) speed = sp / 20.0;
                                    }
                                    if (h.bulletGetGravity != null) {
                                        double gv = asDouble(h.bulletGetGravity.invoke(bullet), -1.0);
                                        if (gv >= 0.0) gravity = gv;
                                    }
                                }
                                Object rData = h.gunDataGetReloadData != null ? h.gunDataGetReloadData.invoke(gunData) : null;
                                Object feed = (rData != null && h.reloadDataGetFeed != null)
                                        ? h.reloadDataGetFeed.invoke(rData) : null;
                                if (feed != null && h.feedGetEmptyTime != null) {
                                    double emptySec = asDouble(h.feedGetEmptyTime.invoke(feed), 2.0);
                                    reloadTicks = Math.max(15, (int) Math.ceil(emptySec * 20.0) + 10);
                                }
                            }
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            try {
                if (h.clientOpFromLocalPlayer != null) {
                    Object op = h.clientOpFromLocalPlayer.invoke(player);
                    if (op != null) {
                        if (h.clientOpIsAim != null) aiming = asBool(h.clientOpIsAim.invoke(op));
                        if (h.clientOpGetShootCoolDown != null) {
                            onCooldown = asLong(h.clientOpGetShootCoolDown.invoke(op), 0L) > 0L;
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            try {
                if (h.gunOpFromLiving != null) {
                    Object op = h.gunOpFromLiving.invoke((LivingEntity) player);
                    if (op != null) {
                        Object rs = h.gunOpGetSynReloadState != null ? h.gunOpGetSynReloadState.invoke(op) : null;
                        if (rs != null) {
                            h.ensureReloadStateHandles(rs);
                            Object st = h.reloadStateGetType != null ? h.reloadStateGetType.invoke(rs) : null;
                            if (st != null && h.reloadTypeIsReloading != null) {
                                reloading = asBool(h.reloadTypeIsReloading.invoke(st));
                            }
                        }
                        if (!aiming && h.gunOpGetSynIsAiming != null) {
                            aiming = asBool(h.gunOpGetSynIsAiming.invoke(op));
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "tacz", gunId, ammo, maxAmmo, barrel, fireMode, rpm,
                    reloading, aiming, reloadTicks, speed, gravity, 0.45f, hasInvAmmo, -1,
                    onCooldown, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectPointBlank(
                LocalPlayer player, ItemStack stack, String reloadKey, String aimKey, String shootKey) {
            PointBlankHandles h = pointBlank();
            boolean detected = false;
            String gunId = itemIdOf(stack);
            int ammo = -1;
            int maxAmmo = -1;
            String fireMode = "semi";
            double rpm = 400.0;
            boolean reloading = false;
            boolean aiming = false;
            int reloadTicks = 45;
            boolean hasInvAmmo = false;
            boolean onCooldown = false;

            try {
                if (h.gunCls != null && h.gunCls.isInstance(stack.getItem()) && h.fmiCls != null) {
                    detected = true;
                    Object gunItem = stack.getItem();
                    Object fmi = h.getFireModeInstance != null ? h.getFireModeInstance.invoke(stack) : null;
                    if (fmi != null) {
                        if (h.getAmmo != null) ammo = asInt(h.getAmmo.invoke(stack, fmi), -1);
                        if (h.getMaxAmmoCapacity != null) {
                            maxAmmo = asInt(h.getMaxAmmoCapacity.invoke(gunItem, stack, fmi), -1);
                        }
                        Object fmType = h.fmiGetType != null ? h.fmiGetType.invoke(fmi) : null;
                        if (fmType != null) fireMode = normalizeFireMode(fmType.toString());
                    } else if (h.getSelectedFireModeType != null) {
                        Object fmType = h.getSelectedFireModeType.invoke(stack);
                        if (fmType != null) fireMode = normalizeFireMode(fmType.toString());
                    }
                    if (h.getRpm != null) {
                        int r = asInt(h.getRpm.invoke(gunItem), 0);
                        if (r > 0) rpm = r;
                    }
                    if (h.isAiming != null) aiming = asBool(h.isAiming.invoke(stack));
                    if (fmi != null && h.canReloadGun != null) {
                        hasInvAmmo = asInt(h.canReloadGun.invoke(gunItem, stack, (Player) player, fmi), 0) > 0;
                    }
                    Object state = h.stateGetMainHeldState != null ? h.stateGetMainHeldState.invoke((Player) player) : null;
                    if (state != null) {
                        if (h.stateIsReloading != null) reloading = asBool(h.stateIsReloading.invoke(state));
                        if (!aiming && h.stateIsAiming != null) aiming = asBool(h.stateIsAiming.invoke(state));
                        if (h.stateIsPreparingFiring != null) onCooldown = asBool(h.stateIsPreparingFiring.invoke(state));
                        if (fmi != null && ammo < 0 && h.stateGetAmmoCount != null) {
                            ammo = asInt(h.stateGetAmmoCount.invoke(state, fmi), ammo);
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "pointblank", gunId, ammo, maxAmmo, false, fireMode, rpm,
                    reloading, aiming, reloadTicks, 15.0, 0.015, 0.40f, hasInvAmmo, -1,
                    onCooldown, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectJeg(
                LocalPlayer player, ItemStack stack, String reloadKey, String aimKey, String shootKey) {
            JegHandles h = jeg();
            boolean detected = false;
            String gunId = itemIdOf(stack);
            int ammo = -1;
            int maxAmmo = -1;
            String fireMode = "semi";
            double rpm = 300.0;
            boolean reloading = false;
            boolean aiming = false;
            int reloadTicks = 40;
            double speed = 8.0;
            double gravity = 0.03;
            float recoil = 0.50f;
            int invAmmoCount = -1;
            boolean hasInvAmmo = false;

            try {
                if (h.gunCls != null && h.gunCls.isInstance(stack.getItem())) {
                    detected = true;
                    Object gunItem = stack.getItem();
                    boolean inventoryFed = h.isInventoryFedGun != null && asBool(h.isInventoryFedGun.invoke(gunItem));
                    if (h.getMagazineAmmo != null) ammo = asInt(h.getMagazineAmmo.invoke(gunItem, stack), -1);
                    if (h.isAutomatic != null) fireMode = asBool(h.isAutomatic.invoke(gunItem)) ? "auto" : "semi";
                    if (h.isReloading != null) reloading = asBool(h.isReloading.invoke(stack));
                    if (h.countInventoryAmmo != null) {
                        invAmmoCount = asInt(h.countInventoryAmmo.invoke(gunItem, (Player) player), -1);
                    }
                    hasInvAmmo = invAmmoCount > 0;
                    Object stats = h.getStats != null ? h.getStats.invoke(gunItem) : null;
                    if (stats != null) {
                        h.ensureStatsHandles(stats);
                        if (h.statsMagazineSize != null) maxAmmo = asInt(h.statsMagazineSize.invoke(stats), maxAmmo);
                        if (h.statsFireDelay != null) {
                            int delay = asInt(h.statsFireDelay.invoke(stats), 0);
                            if (delay > 0) rpm = 1200.0 / delay;
                        }
                        if (h.statsTotalReloadTime != null) {
                            int rt = asInt(h.statsTotalReloadTime.invoke(stats), 0);
                            if (rt > 0) reloadTicks = rt + 5;
                        }
                        if (h.statsProjectileSpeed != null) {
                            double sp = asDouble(h.statsProjectileSpeed.invoke(stats), 0.0);
                            if (sp > 0.0) speed = sp;
                        }
                        if (h.statsGravity != null) {
                            gravity = asBool(h.statsGravity.invoke(stats)) ? 0.03 : 0.0;
                        }
                        if (h.statsRecoilKick != null) {
                            float rk = (float) asDouble(h.statsRecoilKick.invoke(stats), 0.50);
                            if (rk > 0.0f) recoil = Math.min(2.5f, rk);
                        }
                    }
                    if (inventoryFed) {
                        ammo = invAmmoCount >= 0 ? invAmmoCount : -1;
                        maxAmmo = -1;
                    }
                }
                Object aimHandler = h.aimGet != null ? h.aimGet.invoke() : null;
                if (aimHandler != null && h.aimIsAiming != null) {
                    aiming = asBool(h.aimIsAiming.invoke(aimHandler));
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "jeg", gunId, ammo, maxAmmo, false, fireMode, rpm,
                    reloading, aiming, reloadTicks, speed, gravity, recoil, hasInvAmmo, invAmmoCount,
                    false, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectNtgl(
                LocalPlayer player, ItemStack stack, String reloadKey, String aimKey, String shootKey) {
            NtglHandles h = ntgl();
            boolean detected = false;
            String gunId = itemIdOf(stack);
            int ammo = -1;
            int maxAmmo = -1;
            String fireMode = "semi";
            double rpm = 300.0;
            boolean reloading = false;
            boolean aiming = false;
            int reloadTicks = 40;
            double speed = 10.0;
            double gravity = 0.025;
            float recoil = 0.42f;
            boolean hasInvAmmo = false;
            boolean onCooldown = false;

            try {
                if (h.isGun != null && h.wdCtor != null && asBool(h.isGun.invoke(stack))) {
                    detected = true;
                    Object wd = h.wdCtor.invoke(stack, (LivingEntity) player);
                    if (h.getAmmoCount != null) ammo = asInt(h.getAmmoCount.invoke(wd), -1);
                    if (h.hasAmmo != null) hasInvAmmo = asBool(h.hasAmmo.invoke(wd));
                    Object fm = h.getFireMode != null ? h.getFireMode.invoke(wd) : null;
                    if (fm != null) fireMode = normalizeFireMode(fm.toString());
                    if (h.isAuto != null && asBool(h.isAuto.invoke(wd))) fireMode = "auto";
                    if (h.getMaxAmmo != null) maxAmmo = asInt(h.getMaxAmmo.invoke(wd), -1);
                    if (h.getRate != null) {
                        int rate = asInt(h.getRate.invoke(wd), 0);
                        if (rate > 0) rpm = 1200.0 / rate;
                    }
                    int rs = h.getReloadStart != null ? asInt(h.getReloadStart.invoke(wd), 0) : 0;
                    int rt = h.getReloadTime != null ? asInt(h.getReloadTime.invoke(wd), 20) : 20;
                    int re = h.getReloadEnd != null ? asInt(h.getReloadEnd.invoke(wd), 0) : 0;
                    reloadTicks = Math.max(15, rs + rt + re + 5);
                    if (h.getProjectileSpeed != null) {
                        double sp = asDouble(h.getProjectileSpeed.invoke(wd, 10), 10.0);
                        if (sp > 0.0) speed = sp;
                    }
                    if (h.getProjectileGravity != null) {
                        gravity = asDouble(h.getProjectileGravity.invoke(wd, 0.025), 0.025);
                    }
                    if (h.getRecoilAngle != null) {
                        float ra = (float) asDouble(h.getRecoilAngle.invoke(wd), 0.42);
                        if (ra > 0.0f) recoil = Math.min(2.5f, ra);
                    }
                }
                Object relHandler = h.relGet != null ? h.relGet.invoke() : null;
                if (relHandler != null && h.relIsReloading != null) {
                    reloading = asBool(h.relIsReloading.invoke(relHandler, (LivingEntity) player, InteractionHand.MAIN_HAND));
                }
                Object aimHandler = h.aimGet != null ? h.aimGet.invoke() : null;
                if (aimHandler != null && h.aimIsAiming != null) {
                    aiming = asBool(h.aimIsAiming.invoke(aimHandler));
                }
                Object shootHandler = h.shootGet != null ? h.shootGet.invoke() : null;
                if (shootHandler != null && h.shootIsOnCooldown != null) {
                    onCooldown = asBool(h.shootIsOnCooldown.invoke(shootHandler, (LivingEntity) player, InteractionHand.MAIN_HAND));
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "ntgl", gunId, ammo, maxAmmo, false, fireMode, rpm,
                    reloading, aiming, reloadTicks, speed, gravity, recoil, hasInvAmmo, -1,
                    onCooldown, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectGeneric(WeaponType wt, String reloadKey, String aimKey, String shootKey) {
            return new GunInspection(false, wt.modHint(), "", -1, -1, false, "semi", 300.0,
                    false, false, 40, defaultSpeed(wt), defaultGravity(wt), 0.45f, false, -1, false,
                    reloadKey, aimKey, shootKey);
        }

        static boolean setTaczAim(LocalPlayer player, boolean aim) {
            try {
                TaczClientHandles h = tacz();
                if (h.clientOpFromLocalPlayer == null || h.clientOpAim == null) return false;
                Object op = h.clientOpFromLocalPlayer.invoke(player);
                if (op == null) return false;
                h.clientOpAim.invoke(op, aim);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        static String triggerTaczShoot(LocalPlayer player) {
            try {
                TaczClientHandles h = tacz();
                if (h.clientOpFromLocalPlayer == null || h.clientOpShoot == null) return "";
                Object op = h.clientOpFromLocalPlayer.invoke(player);
                if (op == null) return "";
                Object res = h.clientOpShoot.invoke(op);
                return res != null ? res.toString() : "";
            } catch (Throwable ignored) {
                return "";
            }
        }

        static boolean triggerTaczReload(LocalPlayer player) {
            try {
                TaczClientHandles h = tacz();
                if (h.clientOpFromLocalPlayer == null || h.clientOpReload == null) return false;
                Object op = h.clientOpFromLocalPlayer.invoke(player);
                if (op == null) return false;
                h.clientOpReload.invoke(op);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerPointBlankReload(LocalPlayer player, ItemStack stack) {
            try {
                PointBlankHandles h = pointBlank();
                if (h.stateGetMainHeldState == null || h.stateTryReload == null) return false;
                Object state = h.stateGetMainHeldState.invoke((Player) player);
                if (state == null) return false;
                return asBool(h.stateTryReload.invoke(state, (LivingEntity) player, stack));
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerPointBlankFire(LocalPlayer player, ItemStack stack, Entity target) {
            try {
                PointBlankHandles h = pointBlank();
                if (h.stateGetMainHeldState == null || h.stateTryFire == null) return false;
                Object state = h.stateGetMainHeldState.invoke((Player) player);
                if (state == null) return false;
                return asBool(h.stateTryFire.invoke(state, (LivingEntity) player, stack, target));
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerNtglReload() {
            try {
                NtglHandles h = ntgl();
                if (h.relGet == null || h.relStartReloading == null || h.primaryWeaponMode == null) return false;
                Object handler = h.relGet.invoke();
                if (handler == null) return false;
                h.relStartReloading.invoke(handler, h.primaryWeaponMode);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        private static void ensureKeyCacheFor(Minecraft mc) {
            Options opts = mc != null ? mc.options : null;
            if (opts != cachedOptionsRef) {
                synchronized (FirearmReflection.class) {
                    if (opts != cachedOptionsRef) {
                        cachedReloadKeys = new KeyMapping[WEAPON_TYPE_COUNT];
                        reloadKeyResolved = new boolean[WEAPON_TYPE_COUNT];
                        cachedAimKeys = new KeyMapping[WEAPON_TYPE_COUNT];
                        aimKeyResolved = new boolean[WEAPON_TYPE_COUNT];
                        cachedShootKeys = new KeyMapping[WEAPON_TYPE_COUNT];
                        shootKeyResolved = new boolean[WEAPON_TYPE_COUNT];
                        cachedOptionsRef = opts;
                    }
                }
            }
        }

        static KeyMapping findReloadKey(Minecraft mc, WeaponType wt) {
            if (wt == null) return null;
            ensureKeyCacheFor(mc);
            int idx = wt.ordinal();
            if (reloadKeyResolved[idx]) {
                return cachedReloadKeys[idx];
            }
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.ReloadKey", "RELOAD_KEY");
                case POINTBLANK_FIREARM -> staticKeySupplierField("com.vicmatskiv.pointblank.client.ClientEventHandler", "RELOAD_KEY");
                case JEG_FIREARM -> staticKeyField("ttv.migami.jeg.client.KeyBindings", "RELOAD");
                case NTGL_FIREARM -> staticKeyField("com.nukateam.ntgl.client.input.NtglKeyBinds", "KEY_RELOAD");
                default -> null;
            };
            KeyMapping resolved = direct != null ? direct : scanKeyMappings(mc, wt.modHint(), "reload");
            cachedReloadKeys[idx] = resolved;
            reloadKeyResolved[idx] = true;
            return resolved;
        }

        static KeyMapping findAimKey(Minecraft mc, WeaponType wt) {
            if (wt == null) return mc != null && mc.options != null ? mc.options.keyUse : null;
            if (wt == WeaponType.POINTBLANK_FIREARM || wt == WeaponType.JEG_FIREARM) {
                return mc != null && mc.options != null ? mc.options.keyUse : null;
            }
            ensureKeyCacheFor(mc);
            int idx = wt.ordinal();
            if (aimKeyResolved[idx]) {
                return cachedAimKeys[idx];
            }
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.AimKey", "AIM_KEY");
                case NTGL_FIREARM -> staticKeyMethod("com.nukateam.ntgl.client.input.NtglKeyBinds", "getAimMapping");
                default -> null;
            };
            KeyMapping resolved = direct != null ? direct : scanKeyMappings(mc, wt.modHint(), "aim", "ads", "scope");
            if (resolved == null && mc != null && mc.options != null) {
                resolved = mc.options.keyUse;
            }
            cachedAimKeys[idx] = resolved;
            aimKeyResolved[idx] = true;
            return resolved;
        }

        static KeyMapping findShootKey(Minecraft mc, WeaponType wt) {
            if (wt == null) return mc != null && mc.options != null ? mc.options.keyAttack : null;
            if (wt == WeaponType.POINTBLANK_FIREARM || wt == WeaponType.JEG_FIREARM) {
                return mc != null && mc.options != null ? mc.options.keyAttack : null;
            }
            ensureKeyCacheFor(mc);
            int idx = wt.ordinal();
            if (shootKeyResolved[idx]) {
                return cachedShootKeys[idx];
            }
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.ShootKey", "SHOOT_KEY");
                case NTGL_FIREARM -> staticKeyMethod("com.nukateam.ntgl.client.input.NtglKeyBinds", "getShootMapping");
                default -> null;
            };
            KeyMapping resolved = direct != null ? direct : scanKeyMappings(mc, wt.modHint(), "shoot", "fire");
            if (resolved == null && mc != null && mc.options != null) {
                resolved = mc.options.keyAttack;
            }
            cachedShootKeys[idx] = resolved;
            shootKeyResolved[idx] = true;
            return resolved;
        }

        private static KeyMapping staticKeyField(String fqcn, String fieldName) {
            try {
                Class<?> cls = load(fqcn);
                if (cls == null) return null;
                Field f = cls.getField(fieldName);
                Object v = f.get(null);
                return v instanceof KeyMapping km ? km : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static KeyMapping staticKeySupplierField(String fqcn, String fieldName) {
            try {
                Class<?> cls = load(fqcn);
                if (cls == null) return null;
                Field f = cls.getField(fieldName);
                Object v = f.get(null);
                if (v instanceof Supplier<?> sup) {
                    Object res = sup.get();
                    return res instanceof KeyMapping km ? km : null;
                }
                return v instanceof KeyMapping km ? km : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static KeyMapping staticKeyMethod(String fqcn, String methodName) {
            try {
                Class<?> cls = load(fqcn);
                if (cls == null) return null;
                Object v = cls.getMethod(methodName).invoke(null);
                return v instanceof KeyMapping km ? km : null;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static KeyMapping scanKeyMappings(Minecraft mc, String modHint, String... keywords) {
            if (mc == null || mc.options == null || mc.options.keyMappings == null) {
                return null;
            }
            for (KeyMapping km : mc.options.keyMappings) {
                if (km == null) continue;
                String name = km.getName();
                String cat = km.getCategory() != null ? km.getCategory().toString() : "";
                if (matchesModKeyMapping(name, cat, modHint, keywords)) {
                    return km;
                }
            }
            return null;
        }

        private static String keyName(KeyMapping km) {
            return km != null ? km.getName() : "";
        }

        private static int asInt(Object o, int fallback) {
            return o instanceof Number n ? n.intValue() : fallback;
        }

        private static long asLong(Object o, long fallback) {
            return o instanceof Number n ? n.longValue() : fallback;
        }

        private static double asDouble(Object o, double fallback) {
            return o instanceof Number n ? n.doubleValue() : fallback;
        }

        private static boolean asBool(Object o) {
            return o instanceof Boolean b && b;
        }
    }
}
