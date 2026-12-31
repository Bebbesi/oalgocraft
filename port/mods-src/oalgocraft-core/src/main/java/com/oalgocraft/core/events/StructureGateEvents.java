package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.rules.RulesManager;
import com.oalgocraft.core.rules.StructureGate;
import com.oalgocraft.core.rules.StructureRules;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.event.entity.player.AttackEntityEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.event.level.BlockEvent;
import net.neoforged.neoforge.event.level.block.BreakBlockEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.PlayerTickEvent;

import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

/**
 * Per-player structure Age gate (ages.json "structures"). Structures generate for the whole world; a player whose Age
 * is below a structure's Age:
 * <ul>
 *   <li>is moved back out when found inside one of its pieces (checked every 10 ticks; "block_entry"),</li>
 *   <li>can't use, break or place blocks or use entities (chests, Lootr chests and minecarts, barrels, suspicious sand,
 *       spawners, item frames) inside its pieces ("block_interaction"),</li>
 *   <li>can't find it with /locate, eyes of ender, explorer maps or Explorer's Compass ("block_locate", see
 *       ChunkGeneratorLocateMixin and the Explorer's Compass mixins).</li>
 * </ul>
 * Piece bounding boxes are used, not the structure's whole box: a big jigsaw village or a ship's surroundings stay open.
 * Lootr gives every player their own loot, so a chest left alone until its Age is reached still has its loot.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class StructureGateEvents {
    private static final int CHECK_INTERVAL = 10;
    private static final double SAFE_REUSE_SQ = 96.0 * 96.0;
    static final long STRUCTURE_NOTICE_COOLDOWN_NS = TimeUnit.MILLISECONDS.toNanos(2_000L);

    private static final class PlayerGateState {
        boolean hasLast;
        ResourceKey<Level> lastDimension;
        int lastX, lastY, lastZ;
        int lastAge;
        StructureRules lastRules;

        boolean hasSafe;
        ResourceKey<Level> safeDimension;
        double safeX, safeY, safeZ;

        boolean matchesStationary(ResourceKey<Level> dim, int x, int y, int z, int age, StructureRules rules) {
            return hasLast && lastDimension == dim && lastX == x && lastY == y && lastZ == z
                    && lastAge == age && lastRules == rules;
        }

        void recordSafe(ResourceKey<Level> dim, int bx, int by, int bz, int age, StructureRules rules, Vec3 pos) {
            hasLast = true;
            lastDimension = dim;
            lastX = bx;
            lastY = by;
            lastZ = bz;
            lastAge = age;
            lastRules = rules;
            if (!hasSafe || safeDimension != dim
                    || distSq(safeX, safeY, safeZ, pos.x, pos.y, pos.z) >= 1.0) {
                hasSafe = true;
                safeDimension = dim;
                safeX = pos.x;
                safeY = pos.y;
                safeZ = pos.z;
            }
        }

        void invalidateLast() {
            hasLast = false;
        }
    }

    private static double distSq(double x1, double y1, double z1, double x2, double y2, double z2) {
        double dx = x1 - x2;
        double dy = y1 - y2;
        double dz = z1 - z2;
        return dx * dx + dy * dy + dz * dz;
    }

    /** Per-player stationary check cache and last safe spot outside locked structures (same dimension only). */
    private static final Map<UUID, PlayerGateState> PLAYERS = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<UUID, Long> LAST_NOTICE_NS = new ConcurrentHashMap<>();

    private StructureGateEvents() {
    }

    @SubscribeEvent
    public static void onPlayerTick(PlayerTickEvent.Post event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer) return;
        if ((player.tickCount + player.getId()) % CHECK_INTERVAL != 0) return;
        StructureRules rules = StructureGate.rules();
        if (!rules.blockEntry()) return;
        int age = StructureGate.gateAge(player);
        if (!StructureGate.anyLockedFor(age)) return;
        ServerLevel level = player.level();
        ResourceKey<Level> dimension = level.dimension();
        BlockPos blockPos = player.blockPosition();
        int bx = blockPos.getX(), by = blockPos.getY(), bz = blockPos.getZ();
        UUID uuid = player.getUUID();
        PlayerGateState state = PLAYERS.computeIfAbsent(uuid, ignored -> new PlayerGateState());
        if (state.matchesStationary(dimension, bx, by, bz, age, rules)) {
            return;
        }
        StructureGate.Locked locked = StructureGate.lockedAt(level, blockPos, age);
        if (locked == null) {
            state.recordSafe(dimension, bx, by, bz, age, rules, player.position());
            return;
        }
        state.invalidateLast();
        pushOut(player, level, locked, age, state);
    }

    @SubscribeEvent
    public static void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        UUID uuid = event.getEntity().getUUID();
        PLAYERS.remove(uuid);
        clearNoticeState(uuid);
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        PLAYERS.clear();
        clearAllNoticeState();
        StructureGate.clearCache();
    }

    @SubscribeEvent
    public static void onTagsUpdated(net.neoforged.neoforge.event.TagsUpdatedEvent event) {
        if (event.shouldUpdateStaticData()) {
            RulesManager.clearCaches(false);
            StructureGate.clearCache();
        }
        RulesManager.clearCaches(true);
    }

    // ------------------------------------------------------------------ interaction

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onRightClickBlock(PlayerInteractEvent.RightClickBlock event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        StructureGate.Locked locked = interactionLock(player, event.getPos());
        if (locked == null) return;
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.FAIL);
        notifyLocked(resolveNoticeTarget(player), locked, false);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onBreak(BreakBlockEvent event) {
        if (!(event.getPlayer() instanceof ServerPlayer player)) return;
        StructureGate.Locked locked = interactionLock(player, event.getPos());
        if (locked == null) return;
        event.setCanceled(true);
        notifyLocked(resolveNoticeTarget(player), locked, false);
    }

    /** Placing blocks inside (a hopper under a chest, a ladder through a wall) is refused too. */
    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onPlace(BlockEvent.EntityPlaceEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        StructureGate.Locked locked = interactionLock(player, event.getPos());
        if (locked == null) return;
        event.setCanceled(true);
        notifyLocked(resolveNoticeTarget(player), locked, false);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onEntityInteract(PlayerInteractEvent.EntityInteract event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        StructureGate.Locked locked = interactionLock(player, event.getTarget().blockPosition());
        if (locked == null) return;
        event.setCanceled(true);
        event.setCancellationResult(InteractionResult.FAIL);
        notifyLocked(resolveNoticeTarget(player), locked, false);
    }

    /** Breaking chest minecarts, item frames or armor stands inside; fighting mobs (that wander out) stays allowed. */
    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void onAttack(AttackEntityEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)) return;
        Entity target = event.getTarget();
        if (target instanceof Mob || target instanceof net.minecraft.world.entity.player.Player) return;
        StructureGate.Locked locked = interactionLock(player, target.blockPosition());
        if (locked == null) return;
        event.setCanceled(true);
        notifyLocked(resolveNoticeTarget(player), locked, false);
    }

    /**
     * Resolves the effective Age to enforce for a structure interaction.
     * Real players use their own Age; FakePlayers (e.g. Ars Nouveau Break/Place/Interact or Create Deployers)
     * inherit their online owner's Age when carrying a real player's UUID, or otherwise defer to the nearest real
     * player within locator range (exempting unattended chunkloaded automation when no player is nearby).
     */
    static int resolveActorAge(boolean isFakePlayer, int directAge, Integer onlineOwnerGateAge, int nearbyPlayerGateAge) {
        if (!isFakePlayer) {
            return directAge;
        }
        if (onlineOwnerGateAge != null) {
            return onlineOwnerGateAge;
        }
        return nearbyPlayerGateAge < 0 ? Integer.MAX_VALUE : nearbyPlayerGateAge;
    }

    private static ServerPlayer resolveOnlineOwner(ServerPlayer player) {
        if (!(player instanceof FakePlayer)) {
            return player;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null || server.getPlayerList() == null) {
            return null;
        }
        ServerPlayer owner = server.getPlayerList().getPlayer(player.getUUID());
        return (owner != null && !(owner instanceof FakePlayer)) ? owner : null;
    }

    private static ServerPlayer resolveNoticeTarget(ServerPlayer player) {
        return player instanceof FakePlayer ? resolveOnlineOwner(player) : player;
    }

    private static StructureGate.Locked interactionLock(ServerPlayer player, BlockPos pos) {
        if (!StructureGate.rules().blockInteraction()) return null;
        int age;
        if (player instanceof FakePlayer) {
            ServerPlayer owner = resolveOnlineOwner(player);
            Integer ownerAge = owner != null ? StructureGate.gateAge(owner) : null;
            int nearbyAge = ownerAge != null ? -1 : StructureGate.locatorAge(player.level(), pos);
            age = resolveActorAge(true, com.oalgocraft.core.progression.AgeState.MIN_AGE, ownerAge, nearbyAge);
        } else {
            age = StructureGate.gateAge(player);
        }
        if (!StructureGate.anyLockedFor(age)) return null;
        return StructureGate.lockedAt(player.level(), pos, age);
    }

    // ------------------------------------------------------------------ entry

    private static void pushOut(
            ServerPlayer player, ServerLevel level, StructureGate.Locked locked, int age, PlayerGateState state) {
        Vec3 target = null;
        if (state != null && state.hasSafe && state.safeDimension == level.dimension()
                && distSq(state.safeX, state.safeY, state.safeZ, player.getX(), player.getY(), player.getZ()) < SAFE_REUSE_SQ
                && StructureGate.lockedAt(level, BlockPos.containing(state.safeX, state.safeY, state.safeZ), age) == null) {
            target = new Vec3(state.safeX, state.safeY, state.safeZ);
        }
        if (target == null) target = outside(level, locked.start().getBoundingBox(), player.position());
        Entity mover = player.getRootVehicle();
        if (mover != player) {
            mover.teleportTo(target.x, target.y, target.z);
            mover.setDeltaMovement(Vec3.ZERO);
        } else {
            player.teleportTo(level, target.x, target.y, target.z, java.util.Set.of(), player.getYRot(), player.getXRot(), false);
        }
        player.setDeltaMovement(Vec3.ZERO);
        player.needsSync = true;
        player.resetFallDistance();
        notifyLocked(player, locked, true);
        OalgoCraft.LOG.debug("[oalgocraft] moved {} out of {} (Age {} > {})", player.getGameProfile().name(), locked.id(), locked.age(), age);
    }

    /** Nearest point two blocks outside the structure's box, horizontally, standing on the surface. */
    private static Vec3 outside(ServerLevel level, BoundingBox box, Vec3 from) {
        double cz = clamp(from.z, box.minZ(), box.maxZ());
        double cx = clamp(from.x, box.minX(), box.maxX());
        double bestX = box.minX() - 2.5;
        double bestZ = cz;
        double bestD = (bestX - from.x) * (bestX - from.x) + (bestZ - from.z) * (bestZ - from.z);

        double c1x = box.maxX() + 3.5;
        double d1 = (c1x - from.x) * (c1x - from.x) + (cz - from.z) * (cz - from.z);
        if (d1 < bestD) { bestD = d1; bestX = c1x; bestZ = cz; }

        double c2z = box.minZ() - 2.5;
        double d2 = (cx - from.x) * (cx - from.x) + (c2z - from.z) * (c2z - from.z);
        if (d2 < bestD) { bestD = d2; bestX = cx; bestZ = c2z; }

        double c3z = box.maxZ() + 3.5;
        double d3 = (cx - from.x) * (cx - from.x) + (c3z - from.z) * (c3z - from.z);
        if (d3 < bestD) { bestX = cx; bestZ = c3z; }

        int bx = (int) Math.floor(bestX), bz = (int) Math.floor(bestZ);
        level.getChunk(bx >> 4, bz >> 4);
        int y;
        if (level.dimensionType().hasCeiling()) {
            // Avoid placing players on top of the Nether bedrock roof: scan near from.y for solid floor + 2-high gap.
            int minY = level.getMinY() + 1;
            int maxY = Math.max(minY, level.getMinY() + level.dimensionType().logicalHeight() - 3);
            int startY = Math.max(minY, Math.min(maxY, (int) Math.floor(from.y)));
            int found = -1;
            BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos(bx, startY, bz);
            for (int delta = 0; delta <= (maxY - minY); delta++) {
                int up = startY + delta;
                if (up <= maxY && isStandable(level, probe.set(bx, up, bz))) { found = up; break; }
                int down = startY - delta;
                if (delta > 0 && down >= minY && isStandable(level, probe.set(bx, down, bz))) { found = down; break; }
            }
            y = found >= 0 ? found : startY;
        } else {
            y = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, bx, bz);
            if (y <= level.getMinY() + 1) y = (int) Math.floor(from.y); // void below (End islands): keep the height
        }
        return new Vec3(bestX, y, bestZ);
    }

    private static boolean isStandable(ServerLevel level, BlockPos.MutableBlockPos pos) {
        if (!com.oalgocraft.core.progression.AttunementSpawnSafety.isSafeHeadroom(level, pos, level.getBlockState(pos))) {
            return false;
        }
        int x = pos.getX(), y = pos.getY(), z = pos.getZ();
        if (!com.oalgocraft.core.progression.AttunementSpawnSafety.isSafeHeadroom(
                level, pos.set(x, y + 1, z), level.getBlockState(pos))) {
            return false;
        }
        var floor = level.getBlockState(pos.set(x, y - 1, z));
        return !floor.getCollisionShape(level, pos).isEmpty()
                && !com.oalgocraft.core.progression.AttunementSpawnSafety.isHazardousFloor(floor);
    }

    private static double clamp(double v, int min, int max) {
        return Math.max(min + 0.5, Math.min(max + 0.5, v));
    }

    private static void notifyLocked(ServerPlayer player, StructureGate.Locked locked, boolean entry) {
        if (player == null || player instanceof FakePlayer) return;
        if (!shouldSendStructureNotice(player.getUUID(), System.nanoTime())) return;
        String ageName = RulesManager.server().rules().ageName(locked.age());
        player.sendSystemMessage(Component.literal(entry
                ? "This place is sealed until the " + ageName + ". You cannot enter it yet."
                : "This place is sealed until the " + ageName + ". You cannot disturb it yet."));
    }

    static boolean shouldSendStructureNotice(UUID playerId, long nowNanos) {
        if (playerId == null) {
            return false;
        }
        while (true) {
            Long previous = LAST_NOTICE_NS.get(playerId);
            if (previous == null) {
                if (LAST_NOTICE_NS.putIfAbsent(playerId, nowNanos) == null) {
                    return true;
                }
                continue;
            }
            if (nowNanos - previous < STRUCTURE_NOTICE_COOLDOWN_NS) {
                return false;
            }
            if (LAST_NOTICE_NS.replace(playerId, previous, nowNanos)) {
                return true;
            }
        }
    }

    static void clearNoticeState(UUID playerId) {
        if (playerId != null) {
            LAST_NOTICE_NS.remove(playerId);
        }
    }

    static void clearAllNoticeState() {
        LAST_NOTICE_NS.clear();
    }
}
