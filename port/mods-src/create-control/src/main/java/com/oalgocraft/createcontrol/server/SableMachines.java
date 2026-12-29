package com.oalgocraft.createcontrol.server;

import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.api.SubLevelHelper;
import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import dev.ryanhcode.sable.sublevel.SubLevel;
import dev.ryanhcode.sable.sublevel.system.SubLevelPhysicsSystem;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector3d;

/** Ships and other moving machines of Create Aeronautics, which are sub-levels of Sable. Load only when Sable is there. */
final class SableMachines {
    /** Sable carries the players on a ship along, but over the network this takes a moment. */
    private static final int CHECK_AFTER_TICKS = 10;
    private static final double LEFT_BEHIND = 8;
    private static final List<Passenger> PASSENGERS = new ArrayList<>();

    private SableMachines() {
    }

    private static final class Passenger {
        private final ServerPlayer player;
        private final ServerSubLevel ship;
        /** Where the player stood, in the ship's own coordinates. */
        private final Vec3 onShip;
        private int ticks = CHECK_AFTER_TICKS;

        private Passenger(ServerPlayer player, ServerSubLevel ship) {
            this.player = player;
            this.ship = ship;
            this.onShip = ship.logicalPose().transformPositionInverse(worldPosition(player));
        }
    }

    static Vec3 worldPosition(ServerPlayer player) {
        return Sable.HELPER.projectOutOfSubLevel(player.level(), player.position());
    }

    /** Moves the ship the player is on, everything connected to it and everybody on board. */
    static boolean lift(ServerPlayer player, double lift) {
        ServerSubLevel ship = shipOf(player);
        SubLevelPhysicsSystem physics = SubLevelPhysicsSystem.get(player.level());
        if (ship == null || physics == null) {
            return false;
        }
        // Propellers, wheels and trailers can be ships of their own, held by a joint.
        Set<SubLevel> ships = new LinkedHashSet<>(SubLevelHelper.getConnectedChain(ship));
        ships.add(ship);
        for (ServerPlayer other : player.level().players()) {
            ServerSubLevel otherShip = shipOf(other);
            if (otherShip != null && ships.contains(otherShip)) {
                PASSENGERS.removeIf(passenger -> passenger.player == other);
                PASSENGERS.add(new Passenger(other, otherShip));
                VoidRescue.protect(other);
            }
        }
        for (SubLevel part : ships) {
            if (part instanceof ServerSubLevel body && !body.isRemoved()) {
                physics.getPipeline().resetVelocity(body);
                physics.getPipeline().teleport(body, new Vector3d(body.logicalPose().position()).add(0, lift, 0), body.logicalPose().orientation());
            }
        }
        return true;
    }

    /** Puts players who did not come along back on their ship. */
    static void checkRescued() {
        PASSENGERS.removeIf(passenger -> {
            if (--passenger.ticks > 0) {
                return false;
            }
            ServerPlayer player = passenger.player;
            if (!player.hasDisconnected() && player.isAlive() && !passenger.ship.isRemoved()) {
                Vec3 place = passenger.ship.logicalPose().transformPosition(passenger.onShip);
                if (worldPosition(player).distanceToSqr(place) > LEFT_BEHIND * LEFT_BEHIND) {
                    player.stopRiding();
                    player.teleportTo(place.x, place.y + 0.1, place.z);
                }
                player.resetFallDistance();
            }
            return true;
        });
    }

    /** The ship under the player's feet or seat, not one the player jumped off and left behind. */
    private static ServerSubLevel shipOf(ServerPlayer player) {
        return Sable.HELPER.getTrackingOrVehicleSubLevel(player) instanceof ServerSubLevel ship && !ship.isRemoved()
                && ship.boundingBox().toMojang().inflate(3).contains(worldPosition(player)) ? ship : null;
    }
}
