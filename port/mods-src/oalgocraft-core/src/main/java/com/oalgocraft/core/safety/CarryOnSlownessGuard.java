package com.oalgocraft.core.safety;

import com.oalgocraft.core.OalgoCraft;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Locale;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;

/**
 * Server-authoritative safety guard that clears stuck invisible Carry On Slowness effects when
 * the player is no longer carrying anything.
 *
 * <p>Carry On applies {@code new MobEffectInstance(MobEffects.SLOWNESS, 100_000_000, level, false, false)}
 * ({@code ambient=false}, {@code visible=false}, {@code showIcon=false}) on pickup. If Carry On's
 * carry state is cleared or lost without removing that effect (for example after a crash, logout,
 * dimension transition, or interrupted interaction), players are left permanently slowed with no
 * HUD icon or particles.
 *
 * <p>Enabled by default on both dedicated servers and integrated singleplayer servers; disable via
 * {@code -Doalgocraft.safety.carryOnSlownessGuard=false} ({@code off} / {@code 0} also disable).
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class CarryOnSlownessGuard {
    public static final String PROP_ENABLED = "oalgocraft.safety.carryOnSlownessGuard";
    public static final int MIN_CARRYON_DURATION_TICKS = 1_000_000;
    static final int TICK_CHECK_MASK = 7;

    private CarryOnSlownessGuard() {}

    public static boolean isEnabled() {
        return parseEnabledProperty(System.getProperty(PROP_ENABLED));
    }

    static boolean parseEnabledProperty(String rawValue) {
        if (rawValue == null) {
            return true;
        }
        String normalized = rawValue.trim().toLowerCase(Locale.ROOT);
        if (normalized.isEmpty()) {
            return true;
        }
        return !("false".equals(normalized) || "off".equals(normalized) || "0".equals(normalized));
    }

    static boolean matchesCarryOnFingerprint(
            boolean infiniteDuration,
            int durationTicks,
            boolean ambient,
            boolean visible,
            boolean showIcon
    ) {
        return !infiniteDuration
                && durationTicks >= MIN_CARRYON_DURATION_TICKS
                && !ambient
                && !visible
                && !showIcon;
    }

    static boolean shouldClearStuckSlowness(
            boolean enabled,
            boolean hasSlowness,
            boolean infiniteDuration,
            int durationTicks,
            boolean ambient,
            boolean visible,
            boolean showIcon,
            Boolean isCarrying
    ) {
        return enabled
                && hasSlowness
                && matchesCarryOnFingerprint(infiniteDuration, durationTicks, ambient, visible, showIcon)
                && Boolean.FALSE.equals(isCarrying);
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onPlayerLoggedIn(PlayerEvent.PlayerLoggedInEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer) {
            return;
        }
        checkAndClear(player);
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onPlayerTick(PlayerTickEvent.Post event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer) {
            return;
        }
        if (((player.tickCount + player.getId()) & TICK_CHECK_MASK) != 0) {
            return;
        }
        checkAndClear(player);
    }

    private static void checkAndClear(ServerPlayer player) {
        MobEffectInstance slowness = player.getEffect(MobEffects.SLOWNESS);
        if (slowness == null) {
            return;
        }
        boolean infiniteDuration = slowness.isInfiniteDuration();
        int durationTicks = slowness.getDuration();
        boolean ambient = slowness.isAmbient();
        boolean visible = slowness.isVisible();
        boolean showIcon = slowness.showIcon();
        if (!matchesCarryOnFingerprint(infiniteDuration, durationTicks, ambient, visible, showIcon)) {
            return;
        }
        if (!isEnabled()) {
            return;
        }
        int carrying = CarryOnBridge.queryTriState(player);
        if (carrying == 0) {
            int amplifier = slowness.getAmplifier();
            if (player.removeEffect(MobEffects.SLOWNESS)) {
                OalgoCraft.LOG.info(
                        "[oalgocraft] Cleared stuck Carry On Slowness (amp={}, dur={}) from {}",
                        amplifier,
                        durationTicks,
                        player.getGameProfile().name()
                );
            }
        }
    }

    /**
     * Lazy, zero-compile-dependency {@link MethodHandle} bridge to Carry On's player carry state.
     *
     * <p>Resolves {@code CarryOnDataManager.getCarryData(Player)} and {@code CarryOnData.isCarrying()}
     * once via {@link MethodHandles#publicLookup()} and caches unavailable state permanently when
     * Carry On is absent.
     */
    static final class CarryOnBridge {
        static final String DATA_MANAGER_CLASS = "tschipp.carryon.common.carry.CarryOnDataManager";
        static final String CARRY_DATA_CLASS = "tschipp.carryon.common.carry.CarryOnData";

        private final MethodHandle getCarryDataHandle;
        private final MethodHandle isCarryingHandle;

        private CarryOnBridge(MethodHandle getCarryDataHandle, MethodHandle isCarryingHandle) {
            this.getCarryDataHandle = getCarryDataHandle;
            this.isCarryingHandle = isCarryingHandle;
        }

        private static final class Holder {
            static final CarryOnBridge INSTANCE = resolve(
                    DATA_MANAGER_CLASS,
                    CARRY_DATA_CLASS,
                    CarryOnBridge.class.getClassLoader()
            );
        }

        static byte queryTriState(Player player) {
            if (player == null) {
                return -1;
            }
            CarryOnBridge bridge = Holder.INSTANCE;
            return bridge != null ? bridge.queryByte(player) : -1;
        }

        static Boolean isCarrying(Player player) {
            byte state = queryTriState(player);
            return state < 0 ? null : (state == 1 ? Boolean.TRUE : Boolean.FALSE);
        }

        static CarryOnBridge resolve(String dataManagerClassName, String carryDataClassName, ClassLoader loader) {
            try {
                Class<?> dataManagerClass = Class.forName(dataManagerClassName, false, loader);
                Class<?> carryDataClass = Class.forName(carryDataClassName, false, loader);
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                MethodHandle getCarryData = lookup.findStatic(
                        dataManagerClass,
                        "getCarryData",
                        MethodType.methodType(carryDataClass, Player.class)
                ).asType(MethodType.methodType(Object.class, Player.class));
                MethodHandle isCarrying = lookup.findVirtual(
                        carryDataClass,
                        "isCarrying",
                        MethodType.methodType(boolean.class)
                ).asType(MethodType.methodType(boolean.class, Object.class));
                return new CarryOnBridge(getCarryData, isCarrying);
            } catch (ClassNotFoundException | NoSuchMethodException | IllegalAccessException | LinkageError e) {
                OalgoCraft.LOG.debug(
                        "[oalgocraft] CarryOnSlownessGuard inactive: Carry On classes unavailable ({})",
                        e.getClass().getSimpleName()
                );
                return null;
            }
        }

        byte queryByte(Player player) {
            try {
                Object carryData = getCarryDataHandle.invokeExact(player);
                if (carryData == null) {
                    return -1;
                }
                return ((boolean) isCarryingHandle.invokeExact(carryData)) ? (byte) 1 : (byte) 0;
            } catch (Throwable t) {
                if (t instanceof Error err) {
                    throw err;
                }
                OalgoCraft.LOG.debug("[oalgocraft] CarryOnSlownessGuard Carry On lookup failed", t);
                return -1;
            }
        }

        Boolean query(Player player) {
            byte state = queryByte(player);
            return state < 0 ? null : (state == 1 ? Boolean.TRUE : Boolean.FALSE);
        }
    }
}
