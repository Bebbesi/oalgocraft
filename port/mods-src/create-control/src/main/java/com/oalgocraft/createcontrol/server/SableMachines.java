package com.oalgocraft.createcontrol.server;

import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.api.SubLevelHelper;
import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import dev.ryanhcode.sable.sublevel.SubLevel;
import dev.ryanhcode.sable.sublevel.system.SubLevelPhysicsSystem;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector3d;

/** Ships and other moving machines of Create Aeronautics, which are sub-levels of Sable. Load only when Sable is there. */
final class SableMachines {
    /** Sable carries the players on a ship along, but over the network this takes a moment. */
    private static final int CHECK_AFTER_TICKS = 10;
    private static final double LEFT_BEHIND = 8;
    private static final double ON_BOARD = 8;
    /** A ship that hits something on its way down can be thrown off, and then the player falls next to it. */
    private static final int REMEMBER_TICKS = 15 * 20;
    private static final List<Passenger> PASSENGERS = new ArrayList<>();
    /** The last ship of every player, by player name. */
    private static final Map<String, LastShip> LAST_SHIPS = new HashMap<>();

    private SableMachines() {
    }

    private static final class Passenger {
        private final ServerPlayer player;
        private final ServerSubLevel ship;
        /** Where the player stood, in the ship's own coordinates. */
        private final Vec3 onShip;
        private int ticks = CHECK_AFTER_TICKS;

        private Passenger(ServerPlayer player, ServerSubLevel ship, Vec3 onShip) {
            this.player = player;
            this.ship = ship;
            this.onShip = onShip;
        }
    }

    private static final class LastShip {
        private ServerSubLevel ship;
        private Vec3 onShip;
        private int tick;

        private LastShip(ServerSubLevel ship, Vec3 onShip, int tick) {
            this.ship = ship;
            this.onShip = onShip;
            this.tick = tick;
        }
    }

    /**
     * Call every tick for every player. Projects the player into world space once, updates their last ship in place,
     * and returns that world-space position so callers do not project again.
     */
    static Vec3 remember(ServerPlayer player) {
        return remember(player, player.level().getServer().getTickCount());
    }

    static Vec3 remember(ServerPlayer player, int now) {
        Vec3 worldPos = worldPosition(player);
        ServerSubLevel ship = shipOf(player, worldPos);
        String name = player.getGameProfile().name();
        LastShip last = LAST_SHIPS.get(name);
        if (ship != null) {
            Vec3 onShip = placeOnShip(ship, worldPos);
            if (last != null) {
                last.ship = ship;
                last.onShip = onShip;
                last.tick = now;
            } else {
                LAST_SHIPS.put(name, new LastShip(ship, onShip, now));
            }
        } else if (last != null && now - last.tick > REMEMBER_TICKS) {
            LAST_SHIPS.remove(name);
        }
        return worldPos;
    }

    static void forget(ServerPlayer player) {
        LAST_SHIPS.remove(player.getGameProfile().name());
    }

    private static Vec3 placeOnShip(ServerSubLevel ship, Vec3 worldPos) {
        return ship.logicalPose().transformPositionInverse(worldPos);
    }

    static Vec3 worldPosition(ServerPlayer player) {
        return Sable.HELPER.projectOutOfSubLevel(player.level(), player.position());
    }

    /** True from the moment a player's ship is moved until they are checked: their position still is the old one. */
    static boolean isMoving(ServerPlayer player) {
        if (PASSENGERS.isEmpty()) {
            return false;
        }
        for (int i = 0, n = PASSENGERS.size(); i < n; i++) {
            if (PASSENGERS.get(i).player == player) {
                return true;
            }
        }
        return false;
    }

    static void clear() {
        PASSENGERS.clear();
        LAST_SHIPS.clear();
    }

    /** Where a block is in the world. Sable keeps the blocks of ships in a far away corner of the level. */
    static BlockPos worldPosition(Level level, BlockPos pos) {
        Vec3 center = Vec3.atCenterOf(pos);
        Vec3 world = Sable.HELPER.projectOutOfSubLevel(level, center);
        return world.equals(center) ? pos : BlockPos.containing(world);
    }

    /**
     * Moves the ship the player is on, everything connected to it and everybody on board, so that the player stands at
     * the given height. When ship and player got separated on the way down, it brings them together again.
     */
    static boolean lift(ServerPlayer player, double height) {
        SubLevelPhysicsSystem physics = SubLevelPhysicsSystem.get(player.level());
        Vec3 feet = worldPosition(player);
        ServerSubLevel ship = shipOf(player, feet);
        boolean aboard = ship != null;
        Vec3 onShip;
        if (aboard) {
            onShip = placeOnShip(ship, feet);
        } else {
            LastShip last = LAST_SHIPS.get(player.getGameProfile().name());
            if (last == null || last.ship.isRemoved() || last.ship.getLevel() != player.level()) {
                return false;
            }
            ship = last.ship;
            onShip = last.onShip;
        }
        if (physics == null) {
            return false;
        }
        // Propellers, wheels and trailers can be ships of their own, held by a joint.
        Set<SubLevel> ships = new LinkedHashSet<>(SubLevelHelper.getConnectedChain(ship));
        ships.add(ship);
        List<Passenger> passengers = new ArrayList<>();
        for (ServerPlayer other : player.level().players()) {
            Vec3 otherPos = other == player ? feet : worldPosition(other);
            ServerSubLevel otherShip = shipOf(other, otherPos);
            if (otherShip != null && ships.contains(otherShip)) {
                passengers.add(new Passenger(other, otherShip, placeOnShip(otherShip, otherPos)));
            }
        }
        if (!aboard) {
            if (!passengers.isEmpty()) {
                // The player left a ship that others are still flying: do not take it away from them.
                return false;
            }
            passengers.add(new Passenger(player, ship, onShip));
        }

        Vec3 target = new Vec3(feet.x, height, feet.z);
        Vec3 move = target.subtract(ship.logicalPose().transformPosition(onShip));
        for (SubLevel part : ships) {
            if (part instanceof ServerSubLevel body && !body.isRemoved()) {
                physics.getPipeline().resetVelocity(body);
                physics.getPipeline().teleport(body, new Vector3d(body.logicalPose().position()).add(move.x, move.y, move.z),
                        body.logicalPose().orientation());
            }
        }
        if (!aboard) {
            player.teleportTo(target.x, target.y + 0.1, target.z);
        }
        PASSENGERS.addAll(passengers);
        passengers.forEach(passenger -> VoidRescue.welcomeBack(passenger.player));
        return true;
    }

    /** Puts players who did not come along back on their ship. */
    static void checkRescued() {
        if (PASSENGERS.isEmpty()) {
            return;
        }
        PASSENGERS.removeIf(passenger -> {
            if (--passenger.ticks > 0) {
                return false;
            }
            ServerPlayer player = passenger.player;
            if (!player.hasDisconnected() && player.isAlive() && !passenger.ship.isRemoved() && player.level() == passenger.ship.getLevel()) {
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
    private static ServerSubLevel shipOf(ServerPlayer player, Vec3 worldPos) {
        return Sable.HELPER.getTrackingOrVehicleSubLevel(player) instanceof ServerSubLevel ship && !ship.isRemoved()
                && ship.boundingBox().toMojang().inflate(ON_BOARD).contains(worldPos) ? ship : null;
    }
}
