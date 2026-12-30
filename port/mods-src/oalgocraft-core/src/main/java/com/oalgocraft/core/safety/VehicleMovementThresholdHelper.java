package com.oalgocraft.core.safety;

import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;

/**
 * Computes server-side {@code ServerGamePacketListenerImpl.handleMoveVehicle} movement thresholds
 * so fast client-controlled aircraft ({@code immersive_aircraft:*}, e.g. Biplane) do not trigger
 * vanilla's 100.0 ({@code moved too quickly!}) and 0.0625 ({@code moved wrongly!}) rubberbanding
 * and log storms during boost or brief server tick hiccups, while preserving full vanilla
 * anti-cheat thresholds for all other vehicles and entities.
 *
 * <p>Kill-switch: {@code -Doalgocraft.vehicle.aircraftSpeedFix=false}.
 */
public final class VehicleMovementThresholdHelper {
    /** 30 blocks/tick squared ceiling for allowlisted aircraft (vanilla is 100.0 = 10 b/t sq). */
    public static final double AIRCRAFT_MOVED_TOO_QUICKLY_SQR = 900.0D;

    /** 1.0 block squared discrepancy allowance for allowlisted aircraft (vanilla is 0.0625 = 0.25 b sq). */
    public static final double AIRCRAFT_MOVED_WRONGLY_SQR = 1.0D;

    static final Set<String> FAST_AIRCRAFT_NAMESPACES = Set.of("immersive_aircraft");

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.vehicle.aircraftSpeedFix", "true"));

    private VehicleMovementThresholdHelper() {}

    public static double movedTooQuicklyThreshold(Entity vehicle, double vanillaThreshold) {
        if (!ENABLED || vehicle == null) {
            return vanillaThreshold;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(vehicle.getType());
        return movedTooQuicklyThreshold(key == null ? null : key.getNamespace(), vanillaThreshold, true);
    }

    public static double movedWronglyThreshold(Entity vehicle, double vanillaThreshold) {
        if (!ENABLED || vehicle == null) {
            return vanillaThreshold;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(vehicle.getType());
        return movedWronglyThreshold(key == null ? null : key.getNamespace(), vanillaThreshold, true);
    }

    static double movedTooQuicklyThreshold(String namespace, double vanillaThreshold, boolean enabled) {
        if (enabled && isFastAircraftNamespace(namespace)) {
            return Math.max(vanillaThreshold, AIRCRAFT_MOVED_TOO_QUICKLY_SQR);
        }
        return vanillaThreshold;
    }

    static double movedWronglyThreshold(String namespace, double vanillaThreshold, boolean enabled) {
        if (enabled && isFastAircraftNamespace(namespace)) {
            return Math.max(vanillaThreshold, AIRCRAFT_MOVED_WRONGLY_SQR);
        }
        return vanillaThreshold;
    }

    static boolean isFastAircraftNamespace(String namespace) {
        return namespace != null && FAST_AIRCRAFT_NAMESPACES.contains(namespace);
    }
}
