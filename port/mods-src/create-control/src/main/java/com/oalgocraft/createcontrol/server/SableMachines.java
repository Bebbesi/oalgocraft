package com.oalgocraft.createcontrol.server;

import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.api.SubLevelHelper;
import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import dev.ryanhcode.sable.sublevel.SubLevel;
import dev.ryanhcode.sable.sublevel.system.SubLevelPhysicsSystem;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;
import org.jetbrains.annotations.Nullable;
import org.joml.Vector3d;

/** Ships and other moving machines of Create Aeronautics, which are sub-levels of Sable. Load only when Sable is there. */
final class SableMachines {
    /** Sable carries the players on a ship along, but over the network this takes a moment. */
    private static final int CHECK_AFTER_TICKS = 10;
    private static final double LEFT_BEHIND = 8;
    static final double ON_BOARD = 8;
    /** A ship that hits something on its way down can be thrown off, and then the player falls next to it. */
    static final int REMEMBER_TICKS = 15 * 20;
    private static final List<Passenger> PASSENGERS = new ArrayList<>();
    /** The last ship of every player, by player name. */
    private static final Map<String, LastShip> LAST_SHIPS = new HashMap<>();

    private SableMachines() {
    }

    private static final class Passenger {
        private final ServerPlayer player;
        private final WeakReference<ServerSubLevel> ship;
        /** Where the player stood, in the ship's own coordinates. */
        private final Vec3 onShip;
        private int ticks = CHECK_AFTER_TICKS;

        private Passenger(ServerPlayer player, ServerSubLevel ship, Vec3 onShip) {
            this.player = player;
            this.ship = new WeakReference<>(ship);
            this.onShip = onShip;
        }
    }

    private static final class LastShip {
        private WeakReference<ServerSubLevel> ship;
        private Vec3 onShip;
        private int tick;

        private LastShip(ServerSubLevel ship, Vec3 onShip, int tick) {
            this.ship = new WeakReference<>(ship);
            this.onShip = onShip;
            this.tick = tick;
        }

        @Nullable
        private ServerSubLevel ship() {
            return this.ship.get();
        }

        private void update(ServerSubLevel ship, Vec3 onShip, int tick) {
            if (this.ship.get() != ship) {
                this.ship = new WeakReference<>(ship);
            }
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
        updateLastShip(player.getGameProfile().name(), player.level(), ship,
                ship == null ? null : placeOnShip(ship, worldPos), now);
        return worldPos;
    }

    static void updateLastShip(String name, @Nullable ServerLevel playerLevel, @Nullable ServerSubLevel ship,
                               @Nullable Vec3 onShip, int now) {
        LastShip last = LAST_SHIPS.get(name);
        if (ship != null && onShip != null) {
            if (last != null) {
                last.update(ship, onShip, now);
            } else {
                LAST_SHIPS.put(name, new LastShip(ship, onShip, now));
            }
        } else if (last != null) {
            ServerSubLevel remembered = last.ship();
            if (remembered == null || remembered.isRemoved() || remembered.getLevel() != playerLevel
                    || now - last.tick > REMEMBER_TICKS) {
                LAST_SHIPS.remove(name);
            }
        }
    }

    @Nullable
    static ServerSubLevel rememberedShipForTest(String name) {
        LastShip last = LAST_SHIPS.get(name);
        return last == null ? null : last.ship();
    }

    static boolean hasRememberedEntryForTest(String name) {
        return LAST_SHIPS.containsKey(name);
    }

    static void addPassengerForTest(ServerPlayer player, ServerSubLevel ship, Vec3 onShip) {
        PASSENGERS.add(new Passenger(player, ship, onShip));
    }

    static void forget(ServerPlayer player) {
        forget(player.getGameProfile().name(), player);
    }

    static void forget(String name, @Nullable ServerPlayer player) {
        LAST_SHIPS.remove(name);
        if (!PASSENGERS.isEmpty() && player != null) {
            PASSENGERS.removeIf(passenger -> passenger.player == player);
        }
    }

    static boolean hasRescued() {
        return !PASSENGERS.isEmpty();
    }

    static void clearLastShips() {
        if (!LAST_SHIPS.isEmpty()) {
            LAST_SHIPS.clear();
        }
    }

    static boolean isFinite(@Nullable Vec3 value) {
        return value != null && Double.isFinite(value.x) && Double.isFinite(value.y) && Double.isFinite(value.z);
    }

    static boolean isFinite(@Nullable Vector3d value) {
        return value != null && Double.isFinite(value.x) && Double.isFinite(value.y) && Double.isFinite(value.z);
    }

    static boolean isWithinBoardMargin(BoundingBox3dc box, Vec3 pos, double margin) {
        return isWithinBoardMargin(box.minX(), box.minY(), box.minZ(), box.maxX(), box.maxY(), box.maxZ(),
                pos.x, pos.y, pos.z, margin);
    }

    static boolean isWithinBoardMargin(double minX, double minY, double minZ,
                                       double maxX, double maxY, double maxZ,
                                       double x, double y, double z, double margin) {
        return x >= minX - margin && x < maxX + margin
                && y >= minY - margin && y < maxY + margin
                && z >= minZ - margin && z < maxZ + margin;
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
        if (!Double.isFinite(height)) {
            return false;
        }
        SubLevelPhysicsSystem physics = SubLevelPhysicsSystem.get(player.level());
        Vec3 feet = worldPosition(player);
        if (!isFinite(feet)) {
            return false;
        }
        ServerSubLevel ship = shipOf(player, feet);
        boolean aboard = ship != null;
        Vec3 onShip;
        if (aboard) {
            onShip = placeOnShip(ship, feet);
        } else {
            String name = player.getGameProfile().name();
            LastShip last = LAST_SHIPS.get(name);
            ServerSubLevel remembered = last == null ? null : last.ship();
            if (remembered == null || remembered.isRemoved() || remembered.getLevel() != player.level()) {
                if (last != null) {
                    LAST_SHIPS.remove(name);
                }
                return false;
            }
            ship = remembered;
            onShip = last.onShip;
        }
        if (physics == null || !isFinite(onShip)) {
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
        Vec3 shipWorld = ship.logicalPose().transformPosition(onShip);
        if (!isFinite(shipWorld)) {
            return false;
        }
        Vec3 move = target.subtract(shipWorld);
        if (!isFinite(move)) {
            return false;
        }
        for (SubLevel part : ships) {
            if (part instanceof ServerSubLevel body && !body.isRemoved()) {
                Vector3d dest = new Vector3d(body.logicalPose().position()).add(move.x, move.y, move.z);
                if (isFinite(dest)) {
                    physics.getPipeline().resetVelocity(body);
                    physics.getPipeline().teleport(body, dest, body.logicalPose().orientation());
                }
            }
        }
        if (!aboard) {
            player.stopRiding();
            player.teleportTo(target.x, target.y + 0.1, target.z);
        }
        PASSENGERS.addAll(passengers);
        int rescueHeight = (int) height;
        passengers.forEach(passenger -> VoidRescue.welcomeBack(passenger.player, rescueHeight));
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
            ServerSubLevel ship = passenger.ship.get();
            if (!player.hasDisconnected() && player.isAlive() && ship != null && !ship.isRemoved() && player.level() == ship.getLevel()) {
                Vec3 place = ship.logicalPose().transformPosition(passenger.onShip);
                if (isFinite(place) && worldPosition(player).distanceToSqr(place) > LEFT_BEHIND * LEFT_BEHIND) {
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
                && isWithinBoardMargin(ship.boundingBox(), worldPos, ON_BOARD) ? ship : null;
    }
}
