package com.oalgocraft.core.safety;

import java.util.Arrays;
import java.util.Set;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;

/**
 * Computes server-side {@code ServerGamePacketListenerImpl.handleMoveVehicle} movement thresholds
 * so fast client-controlled aircraft ({@code immersive_aircraft:*}, {@code man_of_many_planes:*},
 * {@code mts:*}, e.g. Biplane) do not trigger vanilla's 100.0 ({@code moved too quickly!}) and
 * 0.0625 ({@code moved wrongly!}) rubberbanding and log storms during boost or brief server tick
 * hiccups, while preserving full vanilla anti-cheat thresholds for all other vehicles and entities.
 *
 * <p>Kill-switch: {@code -Doalgocraft.vehicle.aircraftSpeedFix=false}.
 */
public final class VehicleMovementThresholdHelper {
    /** 100 blocks/tick squared ceiling for allowlisted aircraft (vanilla is 100.0 = 10 b/t sq). */
    public static final double AIRCRAFT_MOVED_TOO_QUICKLY_SQR = 10_000.0D;

    /** 2.0 block squared discrepancy allowance for allowlisted aircraft (vanilla is 0.0625 = 0.25 b sq). */
    public static final double AIRCRAFT_MOVED_WRONGLY_SQR = 4.0D;

    static final Set<String> FAST_AIRCRAFT_NAMESPACES = Set.of("immersive_aircraft", "man_of_many_planes", "mts");

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("oalgocraft.vehicle.aircraftSpeedFix", "true"));
    private static final byte STATE_UNKNOWN = 0;
    private static final byte STATE_NORMAL = 1;
    private static final byte STATE_FAST_AIRCRAFT = 2;
    private static volatile byte[] fastAircraftByTypeId = new byte[0];

    private VehicleMovementThresholdHelper() {}

    public static double movedTooQuicklyThreshold(Entity vehicle, double vanillaThreshold) {
        if (!ENABLED || vehicle == null) {
            return vanillaThreshold;
        }
        return isFastAircraftType(vehicle.getType())
                ? Math.max(vanillaThreshold, AIRCRAFT_MOVED_TOO_QUICKLY_SQR)
                : vanillaThreshold;
    }

    public static double movedWronglyThreshold(Entity vehicle, double vanillaThreshold) {
        if (!ENABLED || vehicle == null) {
            return vanillaThreshold;
        }
        return isFastAircraftType(vehicle.getType())
                ? Math.max(vanillaThreshold, AIRCRAFT_MOVED_WRONGLY_SQR)
                : vanillaThreshold;
    }

    private static boolean isFastAircraftType(EntityType<?> type) {
        if (type == null) {
            return false;
        }
        int id = BuiltInRegistries.ENTITY_TYPE.getId(type);
        if (id < 0) {
            Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
            return key != null && isFastAircraftNamespace(key.getNamespace());
        }
        byte[] table = fastAircraftByTypeId;
        if (id >= table.length) {
            synchronized (VehicleMovementThresholdHelper.class) {
                table = fastAircraftByTypeId;
                if (id >= table.length) {
                    byte[] grown = new byte[Math.max(id + 1, BuiltInRegistries.ENTITY_TYPE.size())];
                    if (table.length > 0) {
                        System.arraycopy(table, 0, grown, 0, table.length);
                    } else {
                        Arrays.fill(grown, STATE_UNKNOWN);
                    }
                    fastAircraftByTypeId = table = grown;
                }
            }
        }
        byte cached = table[id];
        if (cached != STATE_UNKNOWN) {
            return cached == STATE_FAST_AIRCRAFT;
        }
        Identifier key = BuiltInRegistries.ENTITY_TYPE.getKey(type);
        boolean fast = key != null && isFastAircraftNamespace(key.getNamespace());
        table[id] = fast ? STATE_FAST_AIRCRAFT : STATE_NORMAL;
        return fast;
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
