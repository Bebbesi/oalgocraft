package com.oalgocraft.core.contraption;

import com.mojang.logging.LogUtils;
import dev.ryanhcode.sable.Sable;
import dev.ryanhcode.sable.api.SubLevelHelper;
import dev.ryanhcode.sable.api.physics.PhysicsPipeline;
import dev.ryanhcode.sable.api.sublevel.ServerSubLevelContainer;
import dev.ryanhcode.sable.api.sublevel.SubLevelContainer;
import dev.ryanhcode.sable.api.sublevel.SubLevelObserver;
import dev.ryanhcode.sable.companion.math.BoundingBox3dc;
import dev.ryanhcode.sable.companion.math.BoundingBox3ic;
import dev.ryanhcode.sable.sublevel.ServerSubLevel;
import dev.ryanhcode.sable.sublevel.SubLevel;
import dev.ryanhcode.sable.sublevel.storage.SubLevelRemovalReason;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.WeakHashMap;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.TicketType;
import net.minecraft.util.Mth;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.joml.Quaterniond;
import org.joml.Quaterniondc;
import org.joml.Vector3d;
import org.joml.Vector3dc;
import org.slf4j.Logger;

/** Follows where Sable contraptions stand still and moves them back there. Server thread only. */
final class SableContraptions {
    private static final Logger LOGGER = LogUtils.getLogger();
    /** Room kept free on each side, so a contraption is not put back into the hole that threw it out. */
    private static final double SIDE_ROOM = 0.6;
    private static final double FLOOR_GAP = 0.1;
    /** Above this many blocks to look at, the search for free space skips some of them. */
    private static final double MAX_SCAN = 60_000;
    private static final int LOAD_RADIUS = 3;
    private static final long LOAD_TIMEOUT_MS = 10_000L;

    private record Sample(Vector3d position, Quaterniond turn, int still) {}

    private record Placement(Vector3d position, Quaterniond turn) {}

    private record Candidate(List<ServerSubLevel> chain, ServerSubLevel root, RestPoint rest, boolean lost,
            double distance) {}

    private record Hint(UUID player, UUID contraption) {}

    private record Pending(UUID player, UUID contraption, long deadlineMs) {}

    private static final Map<UUID, Sample> SAMPLES = new HashMap<>();
    private static final Set<SubLevelContainer> OBSERVED = Collections.newSetFromMap(new WeakHashMap<>());
    private static final Map<UUID, Long> PLAYER_USE = new HashMap<>();
    private static final Map<UUID, Long> CONTRAPTION_USE = new HashMap<>();
    private static final Map<UUID, Long> FLUNG_AT = new HashMap<>();
    private static final Map<Hint, Long> LAST_HINT = new HashMap<>();
    private static final List<Pending> PENDING = new ArrayList<>();

    private SableContraptions() {}

    static void onPlayerLogout(UUID playerId) {
        if (playerId == null) {
            return;
        }
        PLAYER_USE.remove(playerId);
        LAST_HINT.keySet().removeIf(hint -> playerId.equals(hint.player()));
        PENDING.removeIf(pending -> playerId.equals(pending.player()));
    }

    static void onLevelUnload(ServerLevel level) {
        if (level != null) {
            ServerSubLevelContainer container = SubLevelContainer.getContainer(level);
            if (container != null) {
                OBSERVED.remove(container);
            }
        }
        pruneExpired(System.currentTimeMillis());
    }

    static void pruneExpired(long nowMs) {
        PLAYER_USE.entrySet().removeIf(entry ->
                ContraptionRules.secondsLeft(entry.getValue(), nowMs, ContraptionRules.PLAYER_COOLDOWN_MS) == 0);
        CONTRAPTION_USE.entrySet().removeIf(entry ->
                ContraptionRules.secondsLeft(entry.getValue(), nowMs, ContraptionRules.CONTRAPTION_COOLDOWN_MS) == 0);
        FLUNG_AT.entrySet().removeIf(entry ->
                ContraptionRules.secondsLeft(entry.getValue(), nowMs, ContraptionRules.FLUNG_GRACE_MS) == 0);
        LAST_HINT.entrySet().removeIf(entry ->
                ContraptionRules.secondsLeft(entry.getValue(), nowMs, ContraptionRules.HINT_INTERVAL_MS) == 0);
    }

    static void clear() {
        SAMPLES.clear();
        OBSERVED.clear();
        PLAYER_USE.clear();
        CONTRAPTION_USE.clear();
        FLUNG_AT.clear();
        LAST_HINT.clear();
        PENDING.clear();
    }

    // ---- following ----

    static void sample(ServerLevel level) {
        ServerSubLevelContainer container = SubLevelContainer.getContainer(level);
        if (container == null) {
            return;
        }
        if (OBSERVED.add(container)) {
            container.addObserver(new Observer(level));
        }
        if (!container.getAllSubLevels().isEmpty()) {
            List<List<ServerSubLevel>> chains = chains(container);
            for (int i = 0, n = chains.size(); i < n; i++) {
                List<ServerSubLevel> chain = chains.get(i);
                RestPoint firstRest = sampleChain(level, chain);
                hintIfLost(level, chain, firstRest);
            }
        }
        finishPending(level, container);
    }

    private static List<List<ServerSubLevel>> chains(ServerSubLevelContainer container) {
        var all = container.getAllSubLevels();
        if (all.isEmpty()) {
            return List.of();
        }
        List<List<ServerSubLevel>> chains = new ArrayList<>();
        Set<SubLevel> seen = new HashSet<>();
        for (ServerSubLevel subLevel : List.copyOf(all)) {
            if (!subLevel.isRemoved() && !seen.contains(subLevel)) {
                List<ServerSubLevel> chain = chainOf(subLevel);
                seen.addAll(chain);
                chains.add(chain);
            }
        }
        return chains;
    }

    private static List<ServerSubLevel> chainOf(ServerSubLevel subLevel) {
        List<ServerSubLevel> chain = new ArrayList<>();
        chain.add(subLevel);
        for (SubLevel other : SubLevelHelper.getConnectedChain(subLevel)) {
            if (other != subLevel && other instanceof ServerSubLevel server && !server.isRemoved()) {
                chain.add(server);
            }
        }
        return chain;
    }

    private static RestPoint sampleChain(ServerLevel level, List<ServerSubLevel> chain) {
        int n = chain.size();
        boolean still = true;
        boolean flungNow = false;
        boolean flung = false;
        long gameTime = level.getGameTime();
        String dimension = null;
        RestPoint[] rests = new RestPoint[n];
        for (int i = 0; i < n; i++) {
            ServerSubLevel subLevel = chain.get(i);
            Vector3d position = new Vector3d(subLevel.logicalPose().position());
            Quaterniond turn = new Quaterniond(subLevel.logicalPose().orientation());
            Sample last = SAMPLES.get(subLevel.getUniqueId());
            int count = 0;
            RestPoint rest = restOf(subLevel);
            if (rest == null && !isOutOfWorld(level, subLevel)) {
                if (dimension == null) {
                    dimension = dimensionOf(level);
                }
                rest = RestPoint.at(subLevel.logicalPose().position(), subLevel.logicalPose().orientation(),
                        dimension, gameTime);
                save(subLevel, rest);
            }
            if (last == null && rest != null
                    && LostContraptions.get(level).contains(subLevel.getUniqueId())) {
                // Sable saved it before the flag was set, so set it again now that it is loaded.
                LostContraptions.get(level).remove(subLevel.getUniqueId());
                rest = rest.withFlung(true);
                save(subLevel, rest);
            }
            rests[i] = rest;
            if (rest != null && rest.flung()) {
                flung = true;
            }
            RestPoint start = last == null ? rest : null;
            if (start != null && gameTime - start.stamp() <= ContraptionRecovery.SAMPLE_TICKS) {
                flungNow |= start.position().distance(position) > ContraptionRules.FLUNG_SPEED;
            }
            if (last != null) {
                flungNow |= last.position().distance(position) > ContraptionRules.FLUNG_SPEED;
                if (ContraptionRules.isStill(last.position(), last.turn(), position, turn)) {
                    count = Math.min(last.still() + 1, ContraptionRules.STILL_SAMPLES);
                }
            }
            SAMPLES.put(subLevel.getUniqueId(), new Sample(position, turn, count));
            still &= count >= ContraptionRules.STILL_SAMPLES;
        }
        if (flungNow) {
            if (!flung) {
                UUID first = chain.getFirst().getUniqueId();
                LAST_HINT.keySet().removeIf(hint -> hint.contraption().equals(first));
            }
            long nowMs = System.currentTimeMillis();
            for (int i = 0; i < n; i++) {
                rests[i] = markFlung(chain.get(i), rests[i], nowMs);
            }
            return rests[0];
        }
        // A contraption that was thrown away keeps its old place until a player reaches the new one. Whoever was
        // aboard is already there, so they get some time to choose.
        if (still && !isOutOfWorld(level, chain)
                && (!flung || (!inGrace(chain) && hasPlayerNear(level, chain.getFirst())))) {
            if (dimension == null) {
                dimension = dimensionOf(level);
            }
            recordRest(level, chain, rests, dimension, gameTime);
        }
        return rests[0];
    }

    private static void recordFirst(ServerLevel level, ServerSubLevel subLevel) {
        if (restOf(subLevel) == null && !isOutOfWorld(level, subLevel)) {
            save(subLevel, RestPoint.at(subLevel.logicalPose().position(), subLevel.logicalPose().orientation(),
                    dimensionOf(level), level.getGameTime()));
        }
    }

    private static void markFlung(ServerSubLevel subLevel) {
        markFlung(subLevel, restOf(subLevel), System.currentTimeMillis());
    }

    private static RestPoint markFlung(ServerSubLevel subLevel, RestPoint rest, long nowMs) {
        if (rest != null) {
            FLUNG_AT.put(subLevel.getUniqueId(), nowMs);
            if (!rest.flung()) {
                RestPoint updated = rest.withFlung(true);
                save(subLevel, updated);
                return updated;
            }
        }
        return rest;
    }

    private static boolean inGrace(List<ServerSubLevel> chain) {
        long now = System.currentTimeMillis();
        for (int i = 0, n = chain.size(); i < n; i++) {
            if (ContraptionRules.secondsLeft(
                    FLUNG_AT.get(chain.get(i).getUniqueId()), now, ContraptionRules.FLUNG_GRACE_MS) > 0) {
                return true;
            }
        }
        return false;
    }

    private static void recordRest(ServerLevel level, List<ServerSubLevel> chain, RestPoint[] rests,
            String dimension, long gameTime) {
        int n = chain.size();
        boolean changed = false;
        long firstStamp = 0L;
        boolean hasStamp = false;
        boolean mixedStamps = false;
        for (int i = 0; i < n; i++) {
            ServerSubLevel subLevel = chain.get(i);
            RestPoint rest = rests[i];
            changed |= rest == null || rest.flung() || !rest.dimension().equals(dimension)
                    || !ContraptionRules.isStill(rest.position(), rest.turn(),
                            subLevel.logicalPose().position(), subLevel.logicalPose().orientation());
            long stamp = rest == null ? -1L : rest.stamp();
            if (!hasStamp) {
                firstStamp = stamp;
                hasStamp = true;
            } else if (stamp != firstStamp) {
                mixedStamps = true;
            }
        }
        if (changed || mixedStamps) {
            for (int i = 0; i < n; i++) {
                ServerSubLevel subLevel = chain.get(i);
                RestPoint updated = RestPoint.at(
                        subLevel.logicalPose().position(), subLevel.logicalPose().orientation(), dimension, gameTime);
                save(subLevel, updated);
                rests[i] = updated;
            }
        }
    }

    /** Tells the players aboard, and those at the place it left from, that a lost contraption can be recovered. */
    private static void hintIfLost(ServerLevel level, List<ServerSubLevel> chain, RestPoint rest) {
        if (level.players().isEmpty()) {
            return;
        }
        if (isOutOfWorld(level, chain) || (rest != null && rest.flung())) {
            hint(level, chain.getFirst().getUniqueId(), rest, playersAboard(level, chain));
        }
    }

    private static void hint(ServerLevel level, UUID contraption, RestPoint rest, List<ServerPlayer> aboard) {
        List<ServerPlayer> players = level.players();
        if (players.isEmpty()) {
            return;
        }
        long now = System.currentTimeMillis();
        String dimension = rest != null ? dimensionOf(level) : null;
        boolean restInDim = rest != null && rest.dimension().equals(dimension);
        boolean hasPending = !PENDING.isEmpty();
        for (int i = 0, pn = players.size(); i < pn; i++) {
            ServerPlayer player = players.get(i);
            boolean atPlace = restInDim && ContraptionRules.isInRange(
                    player.getX(), player.getY(), player.getZ(), rest.position(), false);
            if (!atPlace && (aboard.isEmpty() || !aboard.contains(player))) {
                continue;
            }
            UUID playerId = player.getUUID();
            if (hasPending && isPendingForPlayer(playerId)) {
                continue;
            }
            Hint key = new Hint(playerId, contraption);
            if (ContraptionRules.secondsLeft(
                    LAST_HINT.get(key), now, ContraptionRules.HINT_INTERVAL_MS) == 0) {
                LAST_HINT.put(key, now);
                player.sendOverlayMessage(Component.translatable("message.oalgocraft.unstuck.hint_screen")
                        .withStyle(ChatFormatting.GOLD));
                player.sendSystemMessage(Component.literal("[OalgoCraft] ").withStyle(ChatFormatting.GOLD)
                        .append(Component.translatable("message.oalgocraft.unstuck.hint")
                                .withStyle(ChatFormatting.GRAY))
                        .append(" ")
                        .append(Component.translatable("message.oalgocraft.unstuck.hint_click").withStyle(style -> style
                                .withColor(ChatFormatting.AQUA).withUnderlined(true)
                                .withClickEvent(new ClickEvent.RunCommand("/" + ContraptionRecovery.COMMAND)))));
            }
        }
    }

    private static boolean isPendingForPlayer(UUID playerId) {
        for (int i = 0, n = PENDING.size(); i < n; i++) {
            if (PENDING.get(i).player().equals(playerId)) {
                return true;
            }
        }
        return false;
    }

    private static final class Observer implements SubLevelObserver {
        private final WeakReference<ServerLevel> levelRef;

        private Observer(ServerLevel level) {
            this.levelRef = new WeakReference<>(level);
        }

        /** A contraption can fly off as soon as it is assembled, so the place it was built in counts from the start. */
        @Override
        public void onSubLevelAdded(SubLevel subLevel) {
            ServerLevel level = levelRef.get();
            if (level != null && subLevel instanceof ServerSubLevel server) {
                recordFirst(level, server);
            }
        }

        @Override
        public void onSubLevelRemoved(SubLevel subLevel, SubLevelRemovalReason reason) {
            UUID id = subLevel.getUniqueId();
            Sample last = SAMPLES.remove(id);
            if (reason != SubLevelRemovalReason.UNLOADED || !(subLevel instanceof ServerSubLevel server)) {
                FLUNG_AT.remove(id);
                CONTRAPTION_USE.remove(id);
                LAST_HINT.keySet().removeIf(hint -> id.equals(hint.contraption()));
                return;
            }
            ServerLevel level = levelRef.get();
            if (level == null) {
                return;
            }
            if (last != null && last.position().distance(server.logicalPose().position())
                    > ContraptionRules.FLUNG_SPEED) {
                markFlung(server);
            }
            RestPoint rest = restOf(server);
            if (rest != null && rest.dimension().equals(dimensionOf(level))
                    && (rest.flung() || isOutOfWorld(level, List.of(server)))) {
                Vector3d now = server.logicalPose().position();
                LostContraptions.get(level).put(new LostContraptions.Entry(server.getUniqueId(),
                        rest.position().x, rest.position().y, rest.position().z,
                        SectionPos.blockToSectionCoord(now.x), SectionPos.blockToSectionCoord(now.z)));
                hint(level, server.getUniqueId(), rest, List.of());
            }
        }
    }

    // ---- moving back ----

    static boolean recover(ServerPlayer player) {
        long now = System.currentTimeMillis();
        int wait = ContraptionRules.secondsLeft(
                PLAYER_USE.get(player.getUUID()), now, ContraptionRules.PLAYER_COOLDOWN_MS);
        if (wait > 0) {
            return fail(player, "cooldown_player", wait);
        }
        ServerLevel level = player.level();
        ServerSubLevelContainer container = SubLevelContainer.getContainer(level);
        if (container == null) {
            return fail(player, "none");
        }
        Candidate best = null;
        boolean parkedAway = false;
        for (List<ServerSubLevel> chain : chains(container)) {
            Candidate candidate = candidate(level, player, chain);
            if (candidate == null) {
                continue;
            }
            if (!candidate.lost() && candidate.distance() < 0) {
                parkedAway = true;
            } else if (best == null || (candidate.lost() && !best.lost())
                    || (candidate.lost() == best.lost() && candidate.distance() < best.distance())) {
                best = candidate;
            }
        }
        if (best == null || !best.lost()) {
            LostContraptions.Entry away = unloadedNear(level, container, player);
            if (away != null) {
                level.getChunkSource().addTicketWithRadius(
                        TicketType.PORTAL, new ChunkPos(away.chunkX(), away.chunkZ()), LOAD_RADIUS);
                PENDING.removeIf(pending -> pending.player().equals(player.getUUID()));
                PENDING.add(new Pending(player.getUUID(), away.id(), now + LOAD_TIMEOUT_MS));
                PLAYER_USE.put(player.getUUID(), now);
                tell(player, ChatFormatting.GRAY, "searching");
                return true;
            }
        }
        if (best == null) {
            return fail(player, parkedAway ? "not_lost" : "none");
        }
        return moveBack(level, container, player, best);
    }

    /** Returns null if the contraption is out of reach; a negative distance means it is fine, just far away. */
    private static Candidate candidate(ServerLevel level, ServerPlayer player, List<ServerSubLevel> chain) {
        ServerSubLevel root = chain.getFirst();
        RestPoint rest = null;
        double nearest = Double.MAX_VALUE;
        for (ServerSubLevel subLevel : chain) {
            RestPoint own = restOf(subLevel);
            if (own != null && own.dimension().equals(dimensionOf(level))) {
                double distance = own.position().distance(player.getX(), player.getY(), player.getZ());
                if (distance < nearest) {
                    nearest = distance;
                    root = subLevel;
                    rest = own;
                }
            }
        }
        boolean lost = isOutOfWorld(level, chain) || (rest != null && rest.flung());
        Vector3d now = root.logicalPose().position();
        Vector3dc place = rest != null ? rest.position() : now;
        if (lost && playersAboard(level, chain).contains(player)) {
            return new Candidate(chain, root, rest, true, 0);
        }
        if (!ContraptionRules.isInRange(player.getX(), player.getY(), player.getZ(), place, lost && rest == null)) {
            return null;
        }
        if (lost) {
            return new Candidate(chain, root, rest, true, nearest);
        }
        boolean here = rest == null || now.distance(rest.position()) <= ContraptionRules.STUCK_RANGE;
        return new Candidate(chain, root, rest, false,
                here ? distanceTo(player, root.boundingBox()) : -1);
    }

    private static boolean moveBack(ServerLevel level, ServerSubLevelContainer container, ServerPlayer player,
            Candidate candidate) {
        long now = System.currentTimeMillis();
        List<ServerSubLevel> chain = candidate.chain();
        for (ServerSubLevel subLevel : chain) {
            int wait = ContraptionRules.secondsLeft(CONTRAPTION_USE.get(subLevel.getUniqueId()), now,
                    ContraptionRules.CONTRAPTION_COOLDOWN_MS);
            if (wait > 0) {
                return fail(player, "cooldown_contraption", wait);
            }
        }
        List<Placement> places = places(level, candidate);
        loadChunks(level, boxOf(chain, places));
        Vector3d shift = landing(level, container, chain, places);
        if (shift == null) {
            return fail(player, "no_room");
        }
        ServerSubLevel root = candidate.root();
        Placement rootPlace = places.get(chain.indexOf(root));
        places.forEach(place -> place.position().add(shift));
        boolean samePlace = ContraptionRules.isStill(root.logicalPose().position(), root.logicalPose().orientation(),
                rootPlace.position(), rootPlace.turn());
        if (!candidate.lost() && samePlace) {
            return fail(player, "free");
        }

        // Seated players move with their seat; the ones standing on it have to be taken along.
        List<ServerPlayer> aboard = playersAboard(level, chain);
        List<ServerPlayer> standing = null;
        for (int i = 0, an = aboard.size(); i < an; i++) {
            ServerPlayer p = aboard.get(i);
            if (!p.isPassenger()) {
                if (standing == null) {
                    standing = new ArrayList<>(an);
                }
                standing.add(p);
            }
        }
        PhysicsPipeline pipeline = container.physicsSystem().getPipeline();
        long stamp = level.getGameTime();
        String dimension = dimensionOf(level);
        for (int i = 0; i < chain.size(); i++) {
            ServerSubLevel subLevel = chain.get(i);
            Placement place = places.get(i);
            pipeline.resetVelocity(subLevel);
            pipeline.teleport(subLevel, place.position(), place.turn());
            pipeline.wakeUp(subLevel);
            save(subLevel, RestPoint.at(place.position(), place.turn(), dimension, stamp));
            SAMPLES.remove(subLevel.getUniqueId());
            FLUNG_AT.remove(subLevel.getUniqueId());
            CONTRAPTION_USE.put(subLevel.getUniqueId(), now);
            LostContraptions.get(level).remove(subLevel.getUniqueId());
        }
        if (standing != null) {
            AABB box = boxOf(chain, places);
            for (int i = 0, sn = standing.size(); i < sn; i++) {
                ServerPlayer passenger = standing.get(i);
                passenger.teleportTo(rootPlace.position().x, box.maxY + 0.5, rootPlace.position().z);
                passenger.setDeltaMovement(Vec3.ZERO);
                passenger.resetFallDistance();
            }
        }
        for (int i = 0, an = aboard.size(); i < an; i++) {
            aboard.get(i).resetFallDistance();
        }
        PLAYER_USE.put(player.getUUID(), now);
        BlockPos target = BlockPos.containing(
                rootPlace.position().x, rootPlace.position().y, rootPlace.position().z);
        LOGGER.info("{} moved contraption {} back to {}",
                player.getScoreboardName(), root.getUniqueId(), target.toShortString());
        tell(player, ChatFormatting.GREEN, "done", target.toShortString());
        return true;
    }

    /** Where each part of the chain goes, before it is lifted out of the blocks. */
    private static List<Placement> places(ServerLevel level, Candidate candidate) {
        List<ServerSubLevel> chain = candidate.chain();
        RestPoint rest = candidate.rest();
        int n = chain.size();
        RestPoint[] chainRests = new RestPoint[n];
        boolean together = rest != null;
        if (together) {
            long stamp = rest.stamp();
            for (int i = 0; i < n; i++) {
                RestPoint other = restOf(chain.get(i));
                chainRests[i] = other;
                if (other == null || other.stamp() != stamp) {
                    together = false;
                    break;
                }
            }
        }
        List<Placement> from = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            ServerSubLevel subLevel = chain.get(i);
            RestPoint own = together ? chainRests[i] : null;
            from.add(own != null
                    ? new Placement(own.position(), own.turn())
                    : new Placement(new Vector3d(subLevel.logicalPose().position()),
                            new Quaterniond(subLevel.logicalPose().orientation())));
        }
        Placement rootFrom = from.get(chain.indexOf(candidate.root()));
        Vector3d rootTo = new Vector3d(rest != null ? rest.position() : rootFrom.position());
        Quaterniond rootTurn = ContraptionRules.levelled(rest != null ? rest.turn() : rootFrom.turn());
        Quaterniond turnBy = new Quaterniond(rootTurn).mul(new Quaterniond(rootFrom.turn()).conjugate());

        List<Placement> to = new ArrayList<>();
        for (Placement place : from) {
            Vector3d offset = new Vector3d(place.position()).sub(rootFrom.position());
            to.add(new Placement(turnBy.transform(offset).add(rootTo),
                    new Quaterniond(turnBy).mul(place.turn()).normalize()));
        }
        if (rest == null && candidate.lost()) {
            // It never stood still since this feature exists: put it on the ground below.
            level.getChunk(BlockPos.containing(rootTo.x, 0, rootTo.z));
            int ground = level.getHeight(Heightmap.Types.MOTION_BLOCKING, Mth.floor(rootTo.x), Mth.floor(rootTo.z));
            double down = ground - boxOf(chain, to).minY;
            to.forEach(place -> place.position().y += down);
        }
        return to;
    }

    // ---- free space ----

    /**
     * How far the chain has to be moved to be clear of blocks and other contraptions. If it has to be lifted out of a
     * hole, a place next to it with ground below is preferred, or it would fall back in. Null if there is no room.
     */
    private static Vector3d landing(ServerLevel level, ServerSubLevelContainer container, List<ServerSubLevel> chain,
            List<Placement> places) {
        AABB box = boxOf(chain, places);
        AABB roomy = box.inflate(SIDE_ROOM, 0, SIDE_ROOM);
        double up = freeLift(level, container, chain, roomy);
        if (up == 0) {
            return new Vector3d();
        }
        double width = Math.max(box.getXsize(), box.getZsize());
        double step = Math.max(1, Math.floor(width / 4));
        for (double away = 0; away <= width + ContraptionRules.LANDING_RANGE; away += step) {
            int directions = away == 0 ? 1 : 8;
            for (int i = 0; i < directions; i++) {
                double angle = i * Math.PI / 4;
                double x = Math.rint(Math.sin(angle) * away);
                double z = Math.rint(Math.cos(angle) * away);
                double lift = freeLift(level, container, chain, roomy.move(x, 0, z));
                if (!Double.isNaN(lift) && hasGround(level, box.move(x, lift, z))) {
                    return new Vector3d(x, lift, z);
                }
            }
        }
        if (Double.isNaN(up)) {
            // Next to a wall or under a roof there may be no such room, but the place itself can still be free.
            up = freeLift(level, container, chain, box.deflate(FLOOR_GAP, 0, FLOOR_GAP));
        }
        return Double.isNaN(up) ? null : new Vector3d(0, up, 0);
    }

    private static boolean hasGround(ServerLevel level, AABB box) {
        int below = Mth.floor(box.minY - 0.5);
        int solid = 0;
        for (int i = 0; i < 5; i++) {
            double x = i == 4 ? box.getCenter().x : (i & 1) == 0 ? box.minX + 0.3 : box.maxX - 0.3;
            double z = i == 4 ? box.getCenter().z : (i & 2) == 0 ? box.minZ + 0.3 : box.maxZ - 0.3;
            BlockPos pos = BlockPos.containing(x, below, z);
            if (level.isLoaded(pos) && !level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) {
                solid++;
            }
        }
        return solid >= 4;
    }

    private static double freeLift(ServerLevel level, ServerSubLevelContainer container, List<ServerSubLevel> chain,
            AABB box) {
        double lift = 0;
        while (lift <= ContraptionRules.MAX_LIFT) {
            double top = highestObstacle(level, container, chain, box.move(0, lift, 0));
            if (Double.isNaN(top)) {
                return lift;
            }
            lift = top - box.minY + FLOOR_GAP / 2;
        }
        return Double.NaN;
    }

    private static double highestObstacle(ServerLevel level, ServerSubLevelContainer container,
            List<ServerSubLevel> chain, AABB box) {
        AABB inner = new AABB(box.minX, box.minY + FLOOR_GAP, box.minZ, box.maxX, box.maxY, box.maxZ);
        double top = Double.NaN;
        for (ServerSubLevel other : container.getAllSubLevels()) {
            BoundingBox3dc bounds = other.boundingBox();
            if (!other.isRemoved() && !chain.contains(other) && inner.intersects(bounds.minX(), bounds.minY(),
                    bounds.minZ(), bounds.maxX(), bounds.maxY(), bounds.maxZ())) {
                top = Double.isNaN(top) ? bounds.maxY() : Math.max(top, bounds.maxY());
            }
        }
        double volume = (inner.getXsize() + 1) * (inner.getYsize() + 1) * (inner.getZsize() + 1);
        int step = Math.max(1, Mth.ceil(Math.sqrt(volume / MAX_SCAN)));
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        int highest = Math.min(Mth.floor(inner.maxY), level.getMaxY());
        int lowest = Math.max(Mth.floor(inner.minY), level.getMinY());
        for (int y = highest; y >= lowest && !(top >= y + 1); y--) {
            for (int x = Mth.floor(inner.minX); x <= Mth.floor(inner.maxX); x += step) {
                for (int z = Mth.floor(inner.minZ); z <= Mth.floor(inner.maxZ); z += step) {
                    pos.set(x, y, z);
                    if (level.isLoaded(pos) && !level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) {
                        return y + 1.0;
                    }
                }
            }
        }
        return top;
    }

    /** Somebody in orbit is far from the place below, so its blocks have to be loaded before they are looked at. */
    private static void loadChunks(ServerLevel level, AABB box) {
        ChunkPos center = ChunkPos.containing(BlockPos.containing(box.getCenter()));
        level.getChunkSource().addTicketWithRadius(TicketType.PORTAL, center, LOAD_RADIUS);
        for (int x = -1; x <= 1; x++) {
            for (int z = -1; z <= 1; z++) {
                level.getChunk(center.x() + x, center.z() + z);
            }
        }
    }

    private static AABB boxOf(List<ServerSubLevel> chain, List<Placement> places) {
        double minX = Double.POSITIVE_INFINITY, minY = Double.POSITIVE_INFINITY, minZ = Double.POSITIVE_INFINITY;
        double maxX = Double.NEGATIVE_INFINITY, maxY = Double.NEGATIVE_INFINITY, maxZ = Double.NEGATIVE_INFINITY;
        Vector3d point = new Vector3d();
        for (int i = 0, n = chain.size(); i < n; i++) {
            ServerSubLevel subLevel = chain.get(i);
            BoundingBox3ic blocks = subLevel.getPlot().getBoundingBox();
            Vector3dc pivot = subLevel.logicalPose().rotationPoint();
            Placement place = places.get(i);
            Quaterniond turn = place.turn();
            Vector3d pos = place.position();
            for (int corner = 0; corner < 8; corner++) {
                point.set(
                        (corner & 1) == 0 ? blocks.minX() : blocks.maxX() + 1,
                        (corner & 2) == 0 ? blocks.minY() : blocks.maxY() + 1,
                        (corner & 4) == 0 ? blocks.minZ() : blocks.maxZ() + 1).sub(pivot);
                turn.transform(point).add(pos);
                if (point.x < minX) minX = point.x;
                if (point.y < minY) minY = point.y;
                if (point.z < minZ) minZ = point.z;
                if (point.x > maxX) maxX = point.x;
                if (point.y > maxY) maxY = point.y;
                if (point.z > maxZ) maxZ = point.z;
            }
        }
        return new AABB(minX, minY, minZ, maxX, maxY, maxZ);
    }

    // ---- contraptions outside the loaded chunks ----

    private static LostContraptions.Entry unloadedNear(ServerLevel level, ServerSubLevelContainer container,
            ServerPlayer player) {
        for (LostContraptions.Entry entry : LostContraptions.get(level).entries()) {
            if (container.getSubLevel(entry.id()) == null
                    && ContraptionRules.isInRange(player.getX(), player.getY(), player.getZ(),
                    new Vector3d(entry.restX(), entry.restY(), entry.restZ()), false)) {
                return entry;
            }
        }
        return null;
    }

    private static void finishPending(ServerLevel level, ServerSubLevelContainer container) {
        if (PENDING.isEmpty()) {
            return;
        }
        for (Pending pending : List.copyOf(PENDING)) {
            ServerPlayer player = level.getServer().getPlayerList().getPlayer(pending.player());
            if (player == null) {
                PENDING.remove(pending);
            } else if (player.level() == level) {
                if (container.getSubLevel(pending.contraption()) instanceof ServerSubLevel found) {
                    PENDING.remove(pending);
                    Candidate candidate = candidate(level, player, chainOf(found));
                    if (candidate == null || !candidate.lost()) {
                        fail(player, "not_lost");
                    } else {
                        moveBack(level, container, player, candidate);
                    }
                } else if (System.currentTimeMillis() > pending.deadlineMs()) {
                    PENDING.remove(pending);
                    fail(player, "not_found");
                }
            }
        }
    }

    // ---- small helpers ----

    private static RestPoint restOf(ServerSubLevel subLevel) {
        return RestPoint.read(subLevel.getUserDataTag());
    }

    private static void save(ServerSubLevel subLevel, RestPoint rest) {
        subLevel.setUserDataTag(rest.writeTo(subLevel.getUserDataTag()));
    }

    private static String dimensionOf(ServerLevel level) {
        return level.dimension().identifier().toString();
    }

    private static boolean isOutOfWorld(ServerLevel level, ServerSubLevel subLevel) {
        return ContraptionRules.isOutOfWorld(
                subLevel.logicalPose().position().y, level.getMinY(), level.getMaxY());
    }

    private static boolean isOutOfWorld(ServerLevel level, List<ServerSubLevel> chain) {
        int minY = level.getMinY();
        int maxY = level.getMaxY();
        for (int i = 0, n = chain.size(); i < n; i++) {
            if (ContraptionRules.isOutOfWorld(chain.get(i).logicalPose().position().y, minY, maxY)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasPlayerNear(ServerLevel level, ServerSubLevel subLevel) {
        List<ServerPlayer> players = level.players();
        BoundingBox3dc box = subLevel.boundingBox();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer player = players.get(i);
            if (!player.isSpectator() && distanceTo(player, box) <= ContraptionRules.PLAYER_RANGE) {
                return true;
            }
        }
        return false;
    }

    private static List<ServerPlayer> playersAboard(ServerLevel level, List<ServerSubLevel> chain) {
        List<ServerPlayer> players = level.players();
        if (players.isEmpty()) {
            return List.of();
        }
        List<ServerPlayer> aboardPlayers = null;
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer player = players.get(i);
            SubLevel aboard = Sable.HELPER.getTrackingOrVehicleSubLevel(player);
            if (aboard instanceof ServerSubLevel server && chain.contains(server)) {
                if (aboardPlayers == null) {
                    aboardPlayers = new ArrayList<>(2);
                }
                aboardPlayers.add(player);
            }
        }
        return aboardPlayers == null ? List.of() : aboardPlayers;
    }

    private static double distanceTo(ServerPlayer player, BoundingBox3dc box) {
        double x = Math.clamp(player.getX(), box.minX(), box.maxX()) - player.getX();
        double y = Math.clamp(player.getY(), box.minY(), box.maxY()) - player.getY();
        double z = Math.clamp(player.getZ(), box.minZ(), box.maxZ()) - player.getZ();
        return Math.sqrt(x * x + y * y + z * z);
    }

    private static boolean fail(ServerPlayer player, String message, Object... args) {
        tell(player, ChatFormatting.RED, message, args);
        return false;
    }

    private static void tell(ServerPlayer player, ChatFormatting color, String message, Object... args) {
        player.sendSystemMessage(Component.literal("[OalgoCraft] ").withStyle(ChatFormatting.GOLD)
                .append(Component.translatable("message.oalgocraft.unstuck." + message, args).withStyle(color)));
    }
}
