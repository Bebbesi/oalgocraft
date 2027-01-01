package com.oalgocraft.client.fbx;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Optional;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.HumanoidArm;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.MapItem;
import org.jetbrains.annotations.Nullable;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Coordinates first-person hand rendering between CarryOn, FBX Skins, and optional first-person
 * body renderers (such as BetterCamera) with zero hard runtime dependencies on optional mods.
 */
public final class CarryOnFbxCompat {
    private static final Logger LOGGER = LoggerFactory.getLogger("OalgoCraft/CarryOnFbx");

    /** Natural forearm bend when an FBX avatar holds a CarryOn block, entity, or player. */
    public static final float CARRY_ELBOW_BEND = 0.35f;

    private static volatile boolean brokenBetterCam;
    private static volatile boolean brokenCarryOn;
    private static volatile boolean brokenFbxEnd;

    private CarryOnFbxCompat() {}

    /**
     * Pure decision logic for suppressing {@code FirstPersonHandsAndItemsRenderer#submitArmWithItem}.
     *
     * <ul>
     *   <li>When actively carrying with CarryOn in first person (and no CarryOn script explicitly
     *       requests showing the arm), suppresses 1P hands/items so no duplicate vanilla or FBX
     *       hand draws over the carried object.</li>
     *   <li>When a first-person 3D body renderer is active (e.g. BetterCamera with an FBX skin)
     *       and the hand is not holding a map, suppresses 1P hands at priority 850 (strictly
     *       before FBX Skins' priority-900 {@code FirstPersonHandsMixin}) so no duplicate 1P FBX
     *       hand or Iris solid pre-pass arm draws on top of the 3D body's arms.</li>
     * </ul>
     */
    public static boolean shouldSuppressFirstPersonHandItem(
            boolean firstPersonBodyActive,
            boolean localCarrying,
            boolean firstPersonPerspective,
            boolean isMapItem,
            boolean scriptShowsArm) {
        if (localCarrying && firstPersonPerspective && !scriptShowsArm) {
            return true;
        }
        return firstPersonBodyActive && !isMapItem;
    }

    /**
     * Pure decision logic for third-person CarryOn arm locking on FBX avatars, matching CarryOn's
     * {@code HumanoidModelMixin} conditions.
     */
    public static ArmLock resolveThirdPersonCarryArmLock(
            boolean carrying,
            boolean renderArmsConfig,
            boolean swimming,
            boolean fallFlying,
            boolean renderLeftArm,
            boolean renderRightArm) {
        if (!carrying || !renderArmsConfig || swimming || fallFlying) {
            return ArmLock.NONE;
        }
        if (renderLeftArm && renderRightArm) {
            return ArmLock.BOTH;
        }
        if (renderLeftArm) {
            return ArmLock.LEFT_ONLY;
        }
        if (renderRightArm) {
            return ArmLock.RIGHT_ONLY;
        }
        return ArmLock.NONE;
    }

    /** Which arms of a third-person FBX avatar should be locked to CarryOn's posed angles. */
    public enum ArmLock {
        NONE(false, false),
        LEFT_ONLY(true, false),
        RIGHT_ONLY(false, true),
        BOTH(true, true);

        public final boolean lockLeft;
        public final boolean lockRight;

        ArmLock(boolean lockLeft, boolean lockRight) {
            this.lockLeft = lockLeft;
            this.lockRight = lockRight;
        }
    }

    /**
     * Pure decision logic for canceling a direct {@code AvatarRenderer#submitHand} call when the
     * local player is carrying via CarryOn in first person.
     */
    public static boolean shouldCancelDirectAvatarHand(
            boolean localCarrying, boolean firstPersonPerspective, boolean scriptShowsMainArm) {
        return localCarrying && firstPersonPerspective && !scriptShowsMainArm;
    }

    /** Live query for {@code FirstPersonHandsAndItemsRenderer#submitArmWithItem} at priority 850. */
    public static boolean shouldSuppressFirstPersonHandItem(
            @Nullable InteractionHand hand, @Nullable ItemStack itemStack) {
        boolean bodyActive = isFirstPersonBodyActive();
        boolean firstPerson = isFirstPersonPerspective();
        boolean carrying = false;
        boolean scriptShowsArm = false;
        if (firstPerson) {
            CarryQuery q = queryLocalCarry(hand);
            carrying = q.carrying;
            scriptShowsArm = q.scriptShowsArm;
        }
        boolean isMap = itemStack != null && !itemStack.isEmpty() && itemStack.getItem() instanceof MapItem;
        return shouldSuppressFirstPersonHandItem(bodyActive, carrying, firstPerson, isMap, scriptShowsArm);
    }

    /** Live query for {@code AvatarRenderer#submitHand}. */
    public static boolean shouldCancelDirectAvatarHand() {
        if (!isFirstPersonPerspective()) {
            return false;
        }
        CarryQuery q = queryLocalCarry(InteractionHand.MAIN_HAND);
        return shouldCancelDirectAvatarHand(q.carrying, true, q.scriptShowsArm);
    }

    /** Returns true when BetterCamera's first-person 3D FBX body view is currently active. */
    public static boolean isFirstPersonBodyActive() {
        MethodHandle mh = BetterCamBridge.IS_ACTIVE;
        if (mh == null || brokenBetterCam) {
            return false;
        }
        try {
            return (boolean) mh.invokeExact();
        } catch (Throwable t) {
            brokenBetterCam = true;
            LOGGER.warn("Disabling BetterCamera first-person body probe after error", t);
            return false;
        }
    }

    /** Returns true when the local player is currently carrying anything with CarryOn. */
    public static boolean isLocalPlayerCarrying() {
        return queryLocalCarry(InteractionHand.MAIN_HAND).carrying;
    }

    /** Resets FBX Skins' first-person drawing flag when we cancel {@code submitArmWithItem}. */
    public static void endFbxFirstPerson() {
        MethodHandle mh = FbxEndBridge.END;
        if (mh == null || brokenFbxEnd) {
            return;
        }
        try {
            mh.invokeExact();
        } catch (Throwable t) {
            brokenFbxEnd = true;
            LOGGER.warn("Disabling FBX Skins FirstPerson.end bridge after error", t);
        }
    }

    private static boolean isFirstPersonPerspective() {
        try {
            Minecraft mc = Minecraft.getInstance();
            return mc != null && mc.options != null && mc.options.getCameraType() == CameraType.FIRST_PERSON;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static CarryQuery queryLocalCarry(@Nullable InteractionHand hand) {
        if (CarryOnBridge.GET_CARRY_DATA == null || CarryOnBridge.IS_CARRYING == null || brokenCarryOn) {
            return CarryQuery.NONE;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                return CarryQuery.NONE;
            }
            LocalPlayer player = mc.player;
            if (player == null) {
                return CarryQuery.NONE;
            }
            Object data = CarryOnBridge.GET_CARRY_DATA.invoke((Player) player);
            if (data == null || !(boolean) CarryOnBridge.IS_CARRYING.invoke(data)) {
                return CarryQuery.NONE;
            }
            boolean scriptShowsArm = false;
            if (CarryOnBridge.GET_ACTIVE_SCRIPT != null
                    && CarryOnBridge.SCRIPT_RENDER != null
                    && CarryOnBridge.RENDER_LEFT_ARM != null
                    && CarryOnBridge.RENDER_RIGHT_ARM != null) {
                Optional<?> opt = (Optional<?>) CarryOnBridge.GET_ACTIVE_SCRIPT.invoke(data);
                if (opt != null && opt.isPresent()) {
                    Object render = CarryOnBridge.SCRIPT_RENDER.invoke(opt.get());
                    if (render != null) {
                        HumanoidArm arm = (hand == InteractionHand.OFF_HAND)
                                ? player.getMainArm().getOpposite()
                                : player.getMainArm();
                        boolean renderCarryArm = (arm == HumanoidArm.LEFT)
                                ? (boolean) CarryOnBridge.RENDER_LEFT_ARM.invoke(render)
                                : (boolean) CarryOnBridge.RENDER_RIGHT_ARM.invoke(render);
                        scriptShowsArm = !renderCarryArm;
                    }
                }
            }
            return scriptShowsArm ? CarryQuery.CARRYING_SCRIPT_SHOWS_ARM : CarryQuery.CARRYING;
        } catch (Throwable t) {
            brokenCarryOn = true;
            LOGGER.warn("Disabling CarryOn status probe after error", t);
            return CarryQuery.NONE;
        }
    }

    private enum CarryQuery {
        NONE(false, false),
        CARRYING(true, false),
        CARRYING_SCRIPT_SHOWS_ARM(true, true);

        final boolean carrying;
        final boolean scriptShowsArm;

        CarryQuery(boolean carrying, boolean scriptShowsArm) {
            this.carrying = carrying;
            this.scriptShowsArm = scriptShowsArm;
        }
    }

    private static final class BetterCamBridge {
        static final MethodHandle IS_ACTIVE = find();

        private static MethodHandle find() {
            try {
                Class<?> cls = Class.forName(
                        "nrz.bettercam.client.FirstPersonBodyState", false, CarryOnFbxCompat.class.getClassLoader());
                return MethodHandles.publicLookup().findStatic(cls, "isActive", MethodType.methodType(boolean.class));
            } catch (ReflectiveOperationException | LinkageError absent) {
                return null;
            }
        }
    }

    private static final class FbxEndBridge {
        static final MethodHandle END = find();

        private static MethodHandle find() {
            try {
                Class<?> cls = Class.forName(
                        "dev.fbxskins.client.FirstPerson", false, CarryOnFbxCompat.class.getClassLoader());
                return MethodHandles.publicLookup().findStatic(cls, "end", MethodType.methodType(void.class));
            } catch (ReflectiveOperationException | LinkageError absent) {
                return null;
            }
        }
    }

    private static final class CarryOnBridge {
        static final MethodHandle GET_CARRY_DATA;
        static final MethodHandle IS_CARRYING;
        static final MethodHandle GET_ACTIVE_SCRIPT;
        static final MethodHandle SCRIPT_RENDER;
        static final MethodHandle RENDER_LEFT_ARM;
        static final MethodHandle RENDER_RIGHT_ARM;

        static {
            MethodHandle getCarryData = null;
            MethodHandle isCarrying = null;
            MethodHandle getActiveScript = null;
            MethodHandle scriptRender = null;
            MethodHandle renderLeft = null;
            MethodHandle renderRight = null;
            try {
                ClassLoader cl = CarryOnFbxCompat.class.getClassLoader();
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                Class<?> mgr = Class.forName("tschipp.carryon.common.carry.CarryOnDataManager", false, cl);
                Class<?> dataCls = Class.forName("tschipp.carryon.common.carry.CarryOnData", false, cl);
                getCarryData = lookup.findStatic(mgr, "getCarryData", MethodType.methodType(dataCls, Player.class));
                isCarrying = lookup.findVirtual(dataCls, "isCarrying", MethodType.methodType(boolean.class));
                try {
                    Class<?> scriptCls = Class.forName("tschipp.carryon.common.scripting.CarryOnScript", false, cl);
                    Class<?> renderCls =
                            Class.forName("tschipp.carryon.common.scripting.CarryOnScript$ScriptRender", false, cl);
                    getActiveScript =
                            lookup.findVirtual(dataCls, "getActiveScript", MethodType.methodType(Optional.class));
                    scriptRender = lookup.findVirtual(scriptCls, "scriptRender", MethodType.methodType(renderCls));
                    renderLeft = lookup.findVirtual(renderCls, "renderLeftArm", MethodType.methodType(boolean.class));
                    renderRight = lookup.findVirtual(renderCls, "renderRightArm", MethodType.methodType(boolean.class));
                } catch (ReflectiveOperationException | LinkageError ignored) {
                    // Optional script API absent; basic carrying check still functions.
                }
            } catch (ReflectiveOperationException | LinkageError absent) {
                getCarryData = null;
                isCarrying = null;
            }
            GET_CARRY_DATA = getCarryData;
            IS_CARRYING = isCarrying;
            GET_ACTIVE_SCRIPT = getActiveScript;
            SCRIPT_RENDER = scriptRender;
            RENDER_LEFT_ARM = renderLeft;
            RENDER_RIGHT_ARM = renderRight;
        }
    }
}
