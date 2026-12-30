package com.oalgocraft.mind.autonomy;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.api.RpcHandler;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import com.oalgocraft.mind.core.TaskManager;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ShieldItem;
import net.minecraft.world.item.component.ChargedProjectiles;
import net.minecraft.world.item.component.SwingAnimation;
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

    private static final double BASE_UNARMED_DAMAGE = 1.0;
    private static final double BASE_ATTACK_SPEED = 4.0;
    private static final double DEFAULT_MELEE_REACH = 3.1;
    private static final double DEFAULT_MIN_MELEE_STRENGTH = 0.9;
    private static final double DEFAULT_ENGAGE_SCAN_RADIUS = 48.0;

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
     * Iteratively solves target lead intercept point for constant target velocity.
     *
     * @return {@code double[]{leadX, leadY, leadZ, timeOfFlightTicks}}
     */
    public static double[] computeLeadPosition(
            double sx, double sy, double sz,
            double tx, double ty, double tz,
            double tvx, double tvy, double tvz,
            double projectileSpeed
    ) {
        if (!Double.isFinite(projectileSpeed) || projectileSpeed <= 1e-4) {
            return new double[]{tx, ty, tz, 0.0};
        }
        double tof = 0.0;
        double px = tx;
        double py = ty;
        double pz = tz;
        for (int i = 0; i < 6; i++) {
            px = tx + tvx * tof;
            py = ty + tvy * tof;
            pz = tz + tvz * tof;
            double dx = px - sx;
            double dy = py - sy;
            double dz = pz - sz;
            double dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
            tof = Math.max(0.0, Math.min(100.0, dist / projectileSpeed));
        }
        return new double[]{px, py, pz, tof};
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
        for (KeyMapping key : new ArrayList<>(heldKeys)) {
            try {
                key.setDown(false);
            } catch (Throwable ignored) {
            }
        }
        heldKeys.clear();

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
        float clampedTargetPitch = clampPitch(targetPitch);
        float wrappedTargetYaw = wrapDegrees(targetYaw);

        // Try AimController service if registered (zero compile coupling).
        if (tryDelegateAimController(wrappedTargetYaw, clampedTargetPitch, maxDegPerTick)) {
            return new float[]{
                    Math.abs(wrapDegrees(wrappedTargetYaw - player.getYRot())),
                    Math.abs(clampedTargetPitch - player.getXRot())
            };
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
        return new float[]{Math.abs(dyaw - stepYaw), Math.abs(dpitch - stepPitch)};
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

    /** Runtime weapon classifier combining pure ID heuristics with class & data-component checks. */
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
        // Check soft firearm mod interfaces/classes first (catches guns with custom namespaces).
        WeaponType reflected = FirearmReflection.detectByClassOrComponent(stack);
        if (reflected != WeaponType.OTHER) {
            return reflected;
        }
        return detectWeaponType(itemIdOf(stack));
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
            if (allowNearestHostile && uuid == null && entityId < 0 && le instanceof Enemy) {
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

        private boolean chooseRangedMode(LocalPlayer player, double dist) {
            if ("melee".equals(requestedMode)) return false;
            if ("ranged".equals(requestedMode) || "firearm".equals(requestedMode) || "bow".equals(requestedMode)) {
                return true;
            }
            // auto: prefer ranged when target is beyond melee reach and a ranged weapon is in hotbar.
            int rangedSlot = findBestRangedHotbarSlot(player, "ranged");
            return rangedSlot >= 0 && dist > 4.5;
        }

        private void tickMelee(Minecraft mc, LocalPlayer player, LivingEntity target, double dist) {
            if (bowCharging) {
                releaseBow(mc, player);
            }
            setAds(mc, player, lastWeaponType, false);
            int bestSlot = findBestMeleeHotbarSlot(player);
            selectHotbarSlot(player, bestSlot);
            lastWeaponType = detectWeaponType(player, player.getMainHandItem());

            Vec3 aimPos = targetAimPoint(target, "center");
            Vec3 eye = player.getEyePosition();
            float[] angles = computeAimAngles(eye.x, eye.y, eye.z, aimPos.x, aimPos.y, aimPos.z);
            aimSmoothly(player, angles[0], angles[1], 32.0f);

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
            int rangedSlot = findBestRangedHotbarSlot(player,
                    "bow".equals(requestedMode) ? "bow" : ("firearm".equals(requestedMode) ? "firearm" : "ranged"));
            if (rangedSlot >= 0) {
                selectHotbarSlot(player, rangedSlot);
            }
            ItemStack main = player.getMainHandItem();
            WeaponType wt = detectWeaponType(player, main);
            lastWeaponType = wt;
            if (!wt.isRanged()) {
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
                tickBowOrCrossbow(mc, player, target, main, wt);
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
            if (reloadIfEmpty && gun.ammoInMag() == 0 && !gun.bulletInBarrel()) {
                if (player.isCreative() || gun.hasInventoryAmmo() || hasLikelyAmmoInInventory(player, wt)) {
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

            double[] ballistics = defaultBallistics(wt);
            double speed = gun.bulletSpeedBlocksPerTick() > 0.5 ? gun.bulletSpeedBlocksPerTick() : ballistics[0];
            double grav = gun.bulletGravityPerTickSq() >= 0.0 ? gun.bulletGravityPerTickSq() : ballistics[1];
            Vec3 aimPos = targetAimPoint(target, aimPoint);
            Vec3 vel = target.getDeltaMovement();
            Vec3 eye = player.getEyePosition();
            double[] lead = computeLeadPosition(eye.x, eye.y, eye.z,
                    aimPos.x, aimPos.y, aimPos.z, vel.x, vel.y, vel.z, speed);
            float[] angles = computeAimAngles(eye.x, eye.y, eye.z, lead[0], lead[1], lead[2]);
            float leadPitch = queryAimControllerBallisticPitch(
                    lead[0] - eye.x, lead[1] - eye.y, lead[2] - eye.z, speed, grav);
            float[] err = aimSmoothly(player, angles[0], leadPitch, 35.0f);

            if (err[0] > 4.0f || err[1] > 4.0f) {
                return;
            }
            long now = System.currentTimeMillis();
            if (now < nextShotAtMs || gun.onCooldown()) {
                return;
            }

            String mode = !fireModeOverride.isBlank() ? normalizeFireMode(fireModeOverride) : normalizeFireMode(gun.fireMode());
            double rpm = gun.rpm() > 0.0 ? gun.rpm() : 300.0;
            long intervalMs = computeShotIntervalMs(rpm);
            if ("burst".equals(mode) && consecutiveShots > 0 && consecutiveShots % 3 == 0) {
                intervalMs = Math.max(intervalMs, 260L);
            }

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

        private void tickBowOrCrossbow(Minecraft mc, LocalPlayer player, LivingEntity target, ItemStack stack, WeaponType wt) {
            double[] b = defaultBallistics(wt);
            Vec3 eye = player.getEyePosition();
            Vec3 aimPos = targetAimPoint(target, aimPoint);
            Vec3 vel = target.getDeltaMovement();
            double[] lead = computeLeadPosition(eye.x, eye.y, eye.z,
                    aimPos.x, aimPos.y, aimPos.z, vel.x, vel.y, vel.z, b[0]);
            float[] angles = computeAimAngles(eye.x, eye.y, eye.z, lead[0], lead[1], lead[2]);
            float leadPitch = queryAimControllerBallisticPitch(
                    lead[0] - eye.x, lead[1] - eye.y, lead[2] - eye.z, b[0], b[1]);
            float[] err = aimSmoothly(player, angles[0], leadPitch, 30.0f);

            if (wt == WeaponType.CROSSBOW && CrossbowItem.isCharged(stack)) {
                if (err[0] <= 3.5f && err[1] <= 3.5f) {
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
            if (bowChargeTicks >= releaseAt && err[0] <= 4.0f && err[1] <= 4.0f) {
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

            Vec3 eye = player.getEyePosition();
            Vec3 baseAim = targetEntity != null ? targetAimPoint(targetEntity, aimPoint) : fixedCoords;
            Vec3 vel = targetEntity != null ? targetEntity.getDeltaMovement() : Vec3.ZERO;

            if (wt == WeaponType.BOW || wt == WeaponType.CROSSBOW) {
                double[] b = defaultBallistics(wt);
                double[] lead = computeLeadPosition(eye.x, eye.y, eye.z,
                        baseAim.x, baseAim.y, baseAim.z, vel.x, vel.y, vel.z, b[0]);
                float[] angles = computeAimAngles(eye.x, eye.y, eye.z, lead[0], lead[1], lead[2]);
                float pitch = queryAimControllerBallisticPitch(
                        lead[0] - eye.x, lead[1] - eye.y, lead[2] - eye.z, b[0], b[1]);
                float[] err = aimSmoothly(player, angles[0], pitch, 40.0f);

                if (wt == WeaponType.CROSSBOW && CrossbowItem.isCharged(main)) {
                    if (err[0] <= 2.5f && err[1] <= 2.5f) {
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
                if (bowChargeTicks >= releaseAt && err[0] <= 3.0f && err[1] <= 3.0f) {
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

            double[] ballistics = defaultBallistics(wt);
            double speed = gun.bulletSpeedBlocksPerTick() > 0.5 ? gun.bulletSpeedBlocksPerTick() : ballistics[0];
            double grav = gun.bulletGravityPerTickSq() >= 0.0 ? gun.bulletGravityPerTickSq() : ballistics[1];
            double[] lead = computeLeadPosition(eye.x, eye.y, eye.z,
                    baseAim.x, baseAim.y, baseAim.z, vel.x, vel.y, vel.z, speed);
            float[] angles = computeAimAngles(eye.x, eye.y, eye.z, lead[0], lead[1], lead[2]);
            float pitch = queryAimControllerBallisticPitch(
                    lead[0] - eye.x, lead[1] - eye.y, lead[2] - eye.z, speed, grav);
            float[] err = aimSmoothly(player, angles[0], pitch, 45.0f);

            if (err[0] > 3.0f || err[1] > 3.0f) {
                return;
            }

            long now = System.currentTimeMillis();
            if (now < nextShotAtMs || gun.onCooldown()) {
                return;
            }

            String mode = !fireModeOverride.isBlank() ? normalizeFireMode(fireModeOverride) : normalizeFireMode(gun.fireMode());
            double rpm = rpmOverride > 0.0 ? rpmOverride : (gun.rpm() > 0.0 ? gun.rpm() : 300.0);
            long intervalMs = computeShotIntervalMs(rpm);
            if ("burst".equals(mode) && consecutiveShots > 0 && consecutiveShots % 3 == 0) {
                intervalMs = Math.max(intervalMs, 260L);
            }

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
    // (All class/method names verified via javap against MC 26.4 mod jars!)
    // -------------------------------------------------------------------------

    private static final class FirearmReflection {
        private record MethodKey(Class<?> owner, String name, List<Class<?>> params) { }

        private static final Map<String, Class<?>> CLASS_CACHE = new ConcurrentHashMap<>();
        private static final Map<MethodKey, Optional<MethodHandle>> HANDLE_CACHE = new ConcurrentHashMap<>();
        private static final Map<Class<?>, Optional<MethodHandle>> CTOR_CACHE = new ConcurrentHashMap<>();
        private static final Class<?> MISSING = Void.class;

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

        private static MethodHandle mh(Class<?> owner, String name, Class<?>... params) {
            if (owner == null) {
                return null;
            }
            MethodKey key = new MethodKey(owner, name, params.length == 0 ? List.of() : Arrays.asList(params));
            return HANDLE_CACHE.computeIfAbsent(key, k -> {
                try {
                    Method m = k.owner().getMethod(k.name(), params);
                    return Optional.of(MethodHandles.publicLookup().unreflect(m));
                } catch (Throwable ignored) {
                    return Optional.empty();
                }
            }).orElse(null);
        }

        private static Object invokeStatic(Class<?> owner, String name, Class<?>[] params, Object... args) throws Throwable {
            MethodHandle h = mh(owner, name, params);
            return h != null ? h.invokeWithArguments(args) : null;
        }

        private static Object invokeInst(Class<?> owner, Object target, String name, Class<?>[] params, Object... args) throws Throwable {
            MethodHandle h = mh(owner, name, params);
            if (h == null || target == null) {
                return null;
            }
            if (args.length == 0) {
                return h.invoke(target);
            }
            Object[] full = new Object[args.length + 1];
            full[0] = target;
            System.arraycopy(args, 0, full, 1, args.length);
            return h.invokeWithArguments(full);
        }

        private static MethodHandle weaponDataCtor(Class<?> wdCls) {
            return CTOR_CACHE.computeIfAbsent(wdCls, cls -> {
                try {
                    Constructor<?> ctor = cls.getConstructor(ItemStack.class, LivingEntity.class);
                    return Optional.of(MethodHandles.publicLookup().unreflectConstructor(ctor));
                } catch (Throwable ignored) {
                    return Optional.empty();
                }
            }).orElse(null);
        }

        static WeaponType detectByClassOrComponent(ItemStack stack) {
            Item item = stack.getItem();
            Class<?> cls = item.getClass();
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

            // Interface/helper checks.
            try {
                Class<?> iGun = load("com.tacz.guns.api.item.IGun");
                if (iGun != null && invokeStatic(iGun, "getIGunOrNull", new Class<?>[]{ItemStack.class}, stack) != null) {
                    return WeaponType.TACZ_FIREARM;
                }
            } catch (Throwable ignored) {
            }
            try {
                Class<?> pbGun = load("com.vicmatskiv.pointblank.item.GunItem");
                if (pbGun != null && pbGun.isInstance(item)) {
                    return WeaponType.POINTBLANK_FIREARM;
                }
            } catch (Throwable ignored) {
            }
            try {
                Class<?> jegGun = load("ttv.migami.jeg.item.GunItem");
                if (jegGun != null && jegGun.isInstance(item)) {
                    return WeaponType.JEG_FIREARM;
                }
            } catch (Throwable ignored) {
            }
            try {
                Class<?> helper = load("com.nukateam.ntgl.common.util.util.WeaponModifierHelper");
                if (helper != null && Boolean.TRUE.equals(invokeStatic(helper, "isGun", new Class<?>[]{ItemStack.class}, stack))) {
                    return WeaponType.NTGL_FIREARM;
                }
            } catch (Throwable ignored) {
            }

            // DataComponent fallback hint.
            try {
                for (DataComponentType<?> type : stack.getComponents().keySet()) {
                    Identifier id = BuiltInRegistries.DATA_COMPONENT_TYPE.getKey(type);
                    if (id == null) continue;
                    String s = id.toString().toLowerCase(Locale.ROOT);
                    if (s.equals("tacz:gun_id") || s.equals("tacz:gun_current_ammo_count")) return WeaponType.TACZ_FIREARM;
                    if (s.equals("jeg:gun_ammo") || s.equals("jegn:gun_ammo")) return WeaponType.JEG_FIREARM;
                    if (s.startsWith("pointblank:") && s.contains("ammo")) return WeaponType.POINTBLANK_FIREARM;
                    if (s.startsWith("ntgl:") && s.contains("ammo")) return WeaponType.NTGL_FIREARM;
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
                Class<?> iGunCls = load("com.tacz.guns.api.item.IGun");
                if (iGunCls != null) {
                    Object iGun = invokeStatic(iGunCls, "getIGunOrNull", new Class<?>[]{ItemStack.class}, stack);
                    if (iGun != null) {
                        detected = true;
                        Object idObj = invokeInst(iGunCls, iGun, "getGunId", new Class<?>[]{ItemStack.class}, stack);
                        if (idObj != null) gunId = idObj.toString();
                        ammo = asInt(invokeInst(iGunCls, iGun, "getCurrentAmmoCount", new Class<?>[]{ItemStack.class}, stack), -1);
                        barrel = asBool(invokeInst(iGunCls, iGun, "hasBulletInBarrel", new Class<?>[]{ItemStack.class}, stack));
                        Object fm = invokeInst(iGunCls, iGun, "getFireMode", new Class<?>[]{ItemStack.class}, stack);
                        if (fm != null) fireMode = normalizeFireMode(fm.toString());
                        boolean useDummy = asBool(invokeInst(iGunCls, iGun, "useDummyAmmo", new Class<?>[]{ItemStack.class}, stack));
                        if (useDummy) {
                            ammo = asInt(invokeInst(iGunCls, iGun, "getDummyAmmoAmount", new Class<?>[]{ItemStack.class}, stack), ammo);
                            maxAmmo = asInt(invokeInst(iGunCls, iGun, "getMaxDummyAmmoAmount", new Class<?>[]{ItemStack.class}, stack), maxAmmo);
                        }
                        hasInvAmmo = asBool(invokeInst(iGunCls, iGun, "hasInventoryAmmo",
                                new Class<?>[]{LivingEntity.class, ItemStack.class, boolean.class}, player, stack, false));

                        // Query TimelessAPI.getClientGunIndex(gunId) for maxAmmo, RPM, speed, gravity, reload time.
                        if (idObj instanceof Identifier ident) {
                            Class<?> apiCls = load("com.tacz.guns.api.TimelessAPI");
                            if (apiCls != null) {
                                Object optIdx = invokeStatic(apiCls, "getClientGunIndex", new Class<?>[]{Identifier.class}, ident);
                                if (optIdx instanceof Optional<?> opt && opt.isPresent()) {
                                    Object idx = opt.get();
                                    Object gunData = invokeInst(idx.getClass(), idx, "getGunData", new Class<?>[0]);
                                    if (gunData != null) {
                                        if (maxAmmo < 0) {
                                            maxAmmo = asInt(invokeInst(gunData.getClass(), gunData, "getAmmoAmount", new Class<?>[0]), -1);
                                        }
                                        int dataRpm = asInt(invokeInst(gunData.getClass(), gunData, "getRoundsPerMinute", new Class<?>[0]), 0);
                                        if (dataRpm > 0) rpm = dataRpm;
                                        Object bullet = invokeInst(gunData.getClass(), gunData, "getBulletData", new Class<?>[0]);
                                        if (bullet != null) {
                                            double sp = asDouble(invokeInst(bullet.getClass(), bullet, "getSpeed", new Class<?>[0]), 0.0);
                                            if (sp > 0.0) speed = sp / 20.0; // TaCZ speed is m/s -> blocks/tick
                                            double gv = asDouble(invokeInst(bullet.getClass(), bullet, "getGravity", new Class<?>[0]), -1.0);
                                            if (gv >= 0.0) gravity = gv;
                                        }
                                        Object rData = invokeInst(gunData.getClass(), gunData, "getReloadData", new Class<?>[0]);
                                        if (rData != null) {
                                            Object feed = invokeInst(rData.getClass(), rData, "getFeed", new Class<?>[0]);
                                            if (feed != null) {
                                                double emptySec = asDouble(invokeInst(feed.getClass(), feed, "getEmptyTime", new Class<?>[0]), 2.0);
                                                reloadTicks = Math.max(15, (int) Math.ceil(emptySec * 20.0) + 10);
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } catch (Throwable ignored) {
            }

            try {
                Class<?> clientOpCls = load("com.tacz.guns.api.client.gameplay.IClientPlayerGunOperator");
                if (clientOpCls != null) {
                    Object op = invokeStatic(clientOpCls, "fromLocalPlayer", new Class<?>[]{LocalPlayer.class}, player);
                    if (op != null) {
                        aiming = asBool(invokeInst(clientOpCls, op, "isAim", new Class<?>[0]));
                        long cd = asLong(invokeInst(clientOpCls, op, "getClientShootCoolDown", new Class<?>[0]), 0L);
                        onCooldown = cd > 0L;
                    }
                }
            } catch (Throwable ignored) {
            }

            try {
                Class<?> opCls = load("com.tacz.guns.api.entity.IGunOperator");
                if (opCls != null) {
                    Object op = invokeStatic(opCls, "fromLivingEntity", new Class<?>[]{LivingEntity.class}, player);
                    if (op != null) {
                        Object rs = invokeInst(opCls, op, "getSynReloadState", new Class<?>[0]);
                        if (rs != null) {
                            Object st = invokeInst(rs.getClass(), rs, "getStateType", new Class<?>[0]);
                            if (st != null) {
                                reloading = asBool(invokeInst(st.getClass(), st, "isReloading", new Class<?>[0]));
                            }
                        }
                        if (!aiming) {
                            aiming = asBool(invokeInst(opCls, op, "getSynIsAiming", new Class<?>[0]));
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
                Class<?> gunCls = load("com.vicmatskiv.pointblank.item.GunItem");
                Class<?> fmiCls = load("com.vicmatskiv.pointblank.item.FireModeInstance");
                if (gunCls != null && gunCls.isInstance(stack.getItem()) && fmiCls != null) {
                    detected = true;
                    Object gunItem = stack.getItem();
                    Object fmi = invokeStatic(gunCls, "getFireModeInstance", new Class<?>[]{ItemStack.class}, stack);
                    if (fmi != null) {
                        ammo = asInt(invokeStatic(gunCls, "getAmmo", new Class<?>[]{ItemStack.class, fmiCls}, stack, fmi), -1);
                        maxAmmo = asInt(invokeInst(gunCls, gunItem, "getMaxAmmoCapacity", new Class<?>[]{ItemStack.class, fmiCls}, stack, fmi), -1);
                        Object fmType = invokeInst(fmiCls, fmi, "getType", new Class<?>[0]);
                        if (fmType != null) fireMode = normalizeFireMode(fmType.toString());
                    } else {
                        Object fmType = invokeStatic(gunCls, "getSelectedFireModeType", new Class<?>[]{ItemStack.class}, stack);
                        if (fmType != null) fireMode = normalizeFireMode(fmType.toString());
                    }
                    int r = asInt(invokeInst(gunCls, gunItem, "getRpm", new Class<?>[0]), 0);
                    if (r > 0) rpm = r;
                    aiming = asBool(invokeStatic(gunCls, "isAiming", new Class<?>[]{ItemStack.class}, stack));
                    if (fmi != null) {
                        int canReload = asInt(invokeInst(gunCls, gunItem, "canReloadGun",
                                new Class<?>[]{ItemStack.class, net.minecraft.world.entity.player.Player.class, fmiCls},
                                stack, player, fmi), 0);
                        hasInvAmmo = canReload > 0;
                    }
                    Class<?> stateCls = load("com.vicmatskiv.pointblank.client.GunClientState");
                    if (stateCls != null) {
                        Object state = invokeStatic(stateCls, "getMainHeldState",
                                new Class<?>[]{net.minecraft.world.entity.player.Player.class}, player);
                        if (state != null) {
                            reloading = asBool(invokeInst(stateCls, state, "isReloading", new Class<?>[0]));
                            if (!aiming) aiming = asBool(invokeInst(stateCls, state, "isAiming", new Class<?>[0]));
                            onCooldown = asBool(invokeInst(stateCls, state, "isPreparingFiring", new Class<?>[0]));
                            if (fmi != null && ammo < 0) {
                                ammo = asInt(invokeInst(stateCls, state, "getAmmoCount", new Class<?>[]{fmiCls}, fmi), ammo);
                            }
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
                Class<?> gunCls = load("ttv.migami.jeg.item.GunItem");
                if (gunCls != null && gunCls.isInstance(stack.getItem())) {
                    detected = true;
                    Object gunItem = stack.getItem();
                    boolean inventoryFed = false;
                    try {
                        inventoryFed = asBool(invokeInst(gunCls, gunItem, "isInventoryFedGun", new Class<?>[0]));
                    } catch (Throwable ignored) {
                    }
                    ammo = asInt(invokeInst(gunCls, gunItem, "getMagazineAmmo", new Class<?>[]{ItemStack.class}, stack), -1);
                    fireMode = asBool(invokeInst(gunCls, gunItem, "isAutomatic", new Class<?>[0])) ? "auto" : "semi";
                    reloading = asBool(invokeStatic(gunCls, "isReloading", new Class<?>[]{ItemStack.class}, stack));
                    invAmmoCount = asInt(invokeInst(gunCls, gunItem, "countInventoryAmmo",
                            new Class<?>[]{net.minecraft.world.entity.player.Player.class}, player), -1);
                    hasInvAmmo = invAmmoCount > 0;
                    Object stats = invokeInst(gunCls, gunItem, "getStats", new Class<?>[0]);
                    if (stats != null) {
                        Class<?> sc = stats.getClass();
                        maxAmmo = asInt(invokeInst(sc, stats, "magazineSize", new Class<?>[0]), maxAmmo);
                        int delay = asInt(invokeInst(sc, stats, "fireDelay", new Class<?>[0]), 0);
                        if (delay > 0) rpm = 1200.0 / delay;
                        int rt = asInt(invokeInst(sc, stats, "totalReloadTime", new Class<?>[0]), 0);
                        if (rt > 0) reloadTicks = rt + 5;
                        double sp = asDouble(invokeInst(sc, stats, "projectileSpeed", new Class<?>[0]), 0.0);
                        if (sp > 0.0) speed = sp;
                        boolean hasGrav = asBool(invokeInst(sc, stats, "gravity", new Class<?>[0]));
                        gravity = hasGrav ? 0.03 : 0.0;
                        float rk = (float) asDouble(invokeInst(sc, stats, "recoilKick", new Class<?>[0]), 0.50);
                        if (rk > 0.0f) recoil = Math.min(2.5f, rk);
                    }
                    // Inventory-fed JEG guns (e.g. jeg:minigun, jeg:repeating_shotgun) draw directly
                    // from inventory; their magazine count is always 0 with sentinel magazineSize=1.
                    if (inventoryFed) {
                        ammo = invAmmoCount >= 0 ? invAmmoCount : -1;
                        maxAmmo = -1;
                    }
                }
                Class<?> aimCls = load("ttv.migami.jeg.client.handler.AimingHandler");
                if (aimCls != null) {
                    Object handler = invokeStatic(aimCls, "get", new Class<?>[0]);
                    if (handler != null) {
                        aiming = asBool(invokeInst(aimCls, handler, "isAiming", new Class<?>[0]));
                    }
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "jeg", gunId, ammo, maxAmmo, false, fireMode, rpm,
                    reloading, aiming, reloadTicks, speed, gravity, recoil, hasInvAmmo, invAmmoCount,
                    false, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectNtgl(
                LocalPlayer player, ItemStack stack, String reloadKey, String aimKey, String shootKey) {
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
                Class<?> modHelper = load("com.nukateam.ntgl.common.util.util.WeaponModifierHelper");
                Class<?> stateHelper = load("com.nukateam.ntgl.common.util.util.WeaponStateHelper");
                Class<?> wdCls = load("com.nukateam.ntgl.common.data.WeaponData");
                if (modHelper != null && stateHelper != null && wdCls != null
                        && asBool(invokeStatic(modHelper, "isGun", new Class<?>[]{ItemStack.class}, stack))) {
                    MethodHandle ctor = weaponDataCtor(wdCls);
                    if (ctor != null) {
                        detected = true;
                        Object wd = ctor.invoke(stack, player);
                        ammo = asInt(invokeStatic(stateHelper, "getAmmoCount", new Class<?>[]{wdCls}, wd), -1);
                        hasInvAmmo = asBool(invokeStatic(stateHelper, "hasAmmo", new Class<?>[]{wdCls}, wd));
                        Object fm = invokeStatic(stateHelper, "getFireMode", new Class<?>[]{wdCls}, wd);
                        if (fm != null) fireMode = normalizeFireMode(fm.toString());
                        if (asBool(invokeStatic(modHelper, "isAuto", new Class<?>[]{wdCls}, wd))) {
                            fireMode = "auto";
                        }
                        maxAmmo = asInt(invokeStatic(modHelper, "getMaxAmmo", new Class<?>[]{wdCls}, wd), -1);
                        int rate = asInt(invokeStatic(modHelper, "getRate", new Class<?>[]{wdCls}, wd), 0);
                        if (rate > 0) rpm = 1200.0 / rate;
                        int rs = asInt(invokeStatic(modHelper, "getReloadStart", new Class<?>[]{wdCls}, wd), 0);
                        int rt = asInt(invokeStatic(modHelper, "getReloadTime", new Class<?>[]{wdCls}, wd), 20);
                        int re = asInt(invokeStatic(modHelper, "getReloadEnd", new Class<?>[]{wdCls}, wd), 0);
                        reloadTicks = Math.max(15, rs + rt + re + 5);
                        double sp = asDouble(invokeStatic(modHelper, "getProjectileSpeed", new Class<?>[]{wdCls, int.class}, wd, 10), 10.0);
                        if (sp > 0.0) speed = sp;
                        gravity = asDouble(invokeStatic(modHelper, "getProjectileGravity", new Class<?>[]{wdCls, double.class}, wd, 0.025), 0.025);
                        float ra = (float) asDouble(invokeStatic(modHelper, "getRecoilAngle", new Class<?>[]{wdCls}, wd), 0.42);
                        if (ra > 0.0f) recoil = Math.min(2.5f, ra);
                    }
                }
                Class<?> relCls = load("com.nukateam.ntgl.client.util.handler.ClientReloadHandler");
                if (relCls != null) {
                    Object handler = invokeStatic(relCls, "get", new Class<?>[0]);
                    if (handler != null) {
                        reloading = asBool(invokeInst(relCls, handler, "isReloading",
                                new Class<?>[]{LivingEntity.class, InteractionHand.class}, player, InteractionHand.MAIN_HAND));
                    }
                }
                Class<?> aimCls = load("com.nukateam.ntgl.client.util.handler.AimingHandler");
                if (aimCls != null) {
                    Object handler = invokeStatic(aimCls, "get", new Class<?>[0]);
                    if (handler != null) {
                        aiming = asBool(invokeInst(aimCls, handler, "isAiming", new Class<?>[0]));
                    }
                }
                Class<?> shootCls = load("com.nukateam.ntgl.client.util.handler.ClientShootingHandler");
                if (shootCls != null) {
                    Object handler = invokeStatic(shootCls, "get", new Class<?>[0]);
                    if (handler != null) {
                        onCooldown = asBool(invokeInst(shootCls, handler, "isOnCooldown",
                                new Class<?>[]{LivingEntity.class, InteractionHand.class}, player, InteractionHand.MAIN_HAND));
                    }
                }
            } catch (Throwable ignored) {
            }

            return new GunInspection(detected, "ntgl", gunId, ammo, maxAmmo, false, fireMode, rpm,
                    reloading, aiming, reloadTicks, speed, gravity, recoil, hasInvAmmo, -1,
                    onCooldown, reloadKey, aimKey, shootKey);
        }

        private static GunInspection inspectGeneric(WeaponType wt, String reloadKey, String aimKey, String shootKey) {
            double[] b = defaultBallistics(wt);
            return new GunInspection(false, wt.modHint(), "", -1, -1, false, "semi", 300.0,
                    false, false, 40, b[0], b[1], 0.45f, false, -1, false, reloadKey, aimKey, shootKey);
        }

        static boolean setTaczAim(LocalPlayer player, boolean aim) {
            try {
                Class<?> cls = load("com.tacz.guns.api.client.gameplay.IClientPlayerGunOperator");
                if (cls == null) return false;
                Object op = invokeStatic(cls, "fromLocalPlayer", new Class<?>[]{LocalPlayer.class}, player);
                if (op == null) return false;
                invokeInst(cls, op, "aim", new Class<?>[]{boolean.class}, aim);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        static String triggerTaczShoot(LocalPlayer player) {
            try {
                Class<?> cls = load("com.tacz.guns.api.client.gameplay.IClientPlayerGunOperator");
                if (cls == null) return "";
                Object op = invokeStatic(cls, "fromLocalPlayer", new Class<?>[]{LocalPlayer.class}, player);
                if (op == null) return "";
                Object res = invokeInst(cls, op, "shoot", new Class<?>[0]);
                return res != null ? res.toString() : "";
            } catch (Throwable ignored) {
                return "";
            }
        }

        static boolean triggerTaczReload(LocalPlayer player) {
            try {
                Class<?> cls = load("com.tacz.guns.api.client.gameplay.IClientPlayerGunOperator");
                if (cls == null) return false;
                Object op = invokeStatic(cls, "fromLocalPlayer", new Class<?>[]{LocalPlayer.class}, player);
                if (op == null) return false;
                invokeInst(cls, op, "reload", new Class<?>[0]);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerPointBlankReload(LocalPlayer player, ItemStack stack) {
            try {
                Class<?> stateCls = load("com.vicmatskiv.pointblank.client.GunClientState");
                if (stateCls == null) return false;
                Object state = invokeStatic(stateCls, "getMainHeldState",
                        new Class<?>[]{net.minecraft.world.entity.player.Player.class}, player);
                if (state == null) return false;
                return asBool(invokeInst(stateCls, state, "tryReload",
                        new Class<?>[]{LivingEntity.class, ItemStack.class}, player, stack));
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerPointBlankFire(LocalPlayer player, ItemStack stack, Entity target) {
            try {
                Class<?> stateCls = load("com.vicmatskiv.pointblank.client.GunClientState");
                if (stateCls == null) return false;
                Object state = invokeStatic(stateCls, "getMainHeldState",
                        new Class<?>[]{net.minecraft.world.entity.player.Player.class}, player);
                if (state == null) return false;
                return asBool(invokeInst(stateCls, state, "tryFire",
                        new Class<?>[]{LivingEntity.class, ItemStack.class, Entity.class}, player, stack, target));
            } catch (Throwable ignored) {
                return false;
            }
        }

        static boolean triggerNtglReload() {
            try {
                Class<?> relCls = load("com.nukateam.ntgl.client.util.handler.ClientReloadHandler");
                Class<?> modeCls = load("com.nukateam.ntgl.common.data.holders.WeaponMode");
                if (relCls == null || modeCls == null) return false;
                Object handler = invokeStatic(relCls, "get", new Class<?>[0]);
                if (handler == null) return false;
                Object primary = null;
                try {
                    primary = modeCls.getField("PRIMARY").get(null);
                } catch (Throwable ignored) {
                }
                if (primary == null) {
                    Object[] vals = modeCls.getEnumConstants();
                    if (vals != null && vals.length > 0) primary = vals[0];
                }
                if (primary == null) return false;
                invokeInst(relCls, handler, "startReloading", new Class<?>[]{modeCls}, primary);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }

        static KeyMapping findReloadKey(Minecraft mc, WeaponType wt) {
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.ReloadKey", "RELOAD_KEY");
                case POINTBLANK_FIREARM -> staticKeySupplierField("com.vicmatskiv.pointblank.client.ClientEventHandler", "RELOAD_KEY");
                case JEG_FIREARM -> staticKeyField("ttv.migami.jeg.client.KeyBindings", "RELOAD");
                case NTGL_FIREARM -> staticKeyField("com.nukateam.ntgl.client.input.NtglKeyBinds", "KEY_RELOAD");
                default -> null;
            };
            if (direct != null) {
                return direct;
            }
            return scanKeyMappings(mc, wt.modHint(), "reload");
        }

        static KeyMapping findAimKey(Minecraft mc, WeaponType wt) {
            if (wt == WeaponType.POINTBLANK_FIREARM || wt == WeaponType.JEG_FIREARM) {
                // PointBlank (ClientEventHandler) and JEG (AimingHandler) both bind ADS to vanilla keyUse.
                return mc != null && mc.options != null ? mc.options.keyUse : null;
            }
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.AimKey", "AIM_KEY");
                case NTGL_FIREARM -> staticKeyMethod("com.nukateam.ntgl.client.input.NtglKeyBinds", "getAimMapping");
                default -> null;
            };
            if (direct != null) {
                return direct;
            }
            KeyMapping scanned = scanKeyMappings(mc, wt.modHint(), "aim", "ads", "scope");
            if (scanned != null) {
                return scanned;
            }
            return mc != null && mc.options != null ? mc.options.keyUse : null;
        }

        static KeyMapping findShootKey(Minecraft mc, WeaponType wt) {
            if (wt == WeaponType.POINTBLANK_FIREARM || wt == WeaponType.JEG_FIREARM) {
                // PointBlank (ClientEventHandler) and JEG (GunClientEvents) both bind firing to vanilla keyAttack.
                return mc != null && mc.options != null ? mc.options.keyAttack : null;
            }
            KeyMapping direct = switch (wt) {
                case TACZ_FIREARM -> staticKeyField("com.tacz.guns.client.input.ShootKey", "SHOOT_KEY");
                case NTGL_FIREARM -> staticKeyMethod("com.nukateam.ntgl.client.input.NtglKeyBinds", "getShootMapping");
                default -> null;
            };
            if (direct != null) {
                return direct;
            }
            KeyMapping scanned = scanKeyMappings(mc, wt.modHint(), "shoot", "fire");
            if (scanned != null) {
                return scanned;
            }
            return mc != null && mc.options != null ? mc.options.keyAttack : null;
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
