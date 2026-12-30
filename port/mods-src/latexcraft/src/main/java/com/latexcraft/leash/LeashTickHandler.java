package com.latexcraft.leash;

import com.latexcraft.ModConfig;
import com.latexcraft.ModDataComponents;
import com.latexcraft.ModSounds;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.TriState;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.EntityTravelToDimensionEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Server-side leash physics tick loop, interaction handlers, and lifecycle safety cleanup
 * (death, logout, cross-dimension transfer, hard snap > 24 blocks, and collar removal).
 * <p>
 * Contains ZERO {@code net.minecraft.client.*} imports.
 */
public final class LeashTickHandler {

    /** Reverse index: holder UUID -> set of leashed entity UUIDs currently held by that holder. */
    private static final Map<UUID, Set<UUID>> HELD_BY_HOLDER = new ConcurrentHashMap<>();

    /** Reverse index: dimension-scoped anchor GlobalPos -> set of leashed entity UUIDs tethered to that block. */
    private static final Map<GlobalPos, Set<UUID>> TETHERED_AT_POS = new ConcurrentHashMap<>();

    /** Tracks entity IDs that have already sent an initial sync packet since being loaded/attached. */
    private static final Set<Integer> SYNCED_ENTITIES = ConcurrentHashMap.newKeySet();

    /** Reusable per-thread elastic pull scratch buffer (zero alloc on entity tick). */
    private static final ThreadLocal<LeashPhysics.PullScratch> PULL_SCRATCH =
            ThreadLocal.withInitial(LeashPhysics.PullScratch::new);

    private LeashTickHandler() {
    }

    // -------------------------------------------------------------------------
    // Public interaction & release operations
    // -------------------------------------------------------------------------

    /**
     * Handles right-clicking a player or living mob with {@link LatexLeashItem}.
     */
    public static InteractionResult handleEntityInteract(
            Player actor,
            Entity rawTarget,
            ItemStack leashStack,
            InteractionHand hand
    ) {
        if (actor == null || rawTarget == null || actor == rawTarget || !LatexLeashItem.isEligibleTarget(rawTarget)) {
            return InteractionResult.PASS;
        }
        LivingEntity target = (LivingEntity) rawTarget;

        if (actor.level().isClientSide()) {
            return InteractionResult.SUCCESS;
        }

        LeashAttachment current = target.getData(LeashRegistry.LEASH_DATA);

        // Clicking an already-leashed target held by actor (or while sneaking) detaches cleanly.
        if (current.isLeashed() && (current.isHeldBy(actor.getUUID()) || actor.isShiftKeyDown())) {
            detachEntity(target, true, true);
            leashStack.remove(ModDataComponents.LEASH_TARGET.get());
            sendOverlay(actor, Component.translatableWithFallback(
                    "message.latexcraft.leash.detached_target",
                    "Detached leash from %s.",
                    target.getDisplayName()
            ).withStyle(ChatFormatting.GRAY));
            return InteractionResult.SUCCESS_SERVER;
        }

        // Player targets require BOTH a worn collar AND explicit opt-in consent!
        if (target instanceof Player targetPlayer) {
            if (!LatexCollarItem.hasCollar(targetPlayer)) {
                sendOverlay(actor, Component.translatableWithFallback(
                        "message.latexcraft.leash.no_collar",
                        "%s must wear a Latex Collar first.",
                        targetPlayer.getDisplayName()
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.FAIL;
            }
            if (!current.canBeLeashedBy(actor.getUUID())) {
                sendOverlay(actor, Component.translatableWithFallback(
                        "message.latexcraft.leash.no_consent",
                        "%s has not opted in (/latexcraft leash allow or trust %s).",
                        targetPlayer.getDisplayName(),
                        actor.getName().getString()
                ).withStyle(ChatFormatting.RED));
                return InteractionResult.FAIL;
            }
        }

        // If target was previously tethered or held by someone else, remove stale index first.
        unindex(target.getUUID(), target.level().dimension(), current);

        double maxLength = LatexCollarItem.resolveMaxLeashLength(target);
        int colorArgb = LatexLeashItem.resolveLeashColor(leashStack, target);
        LeashAttachment attached = current.attachToHolder(actor.getUUID(), maxLength, colorArgb);
        target.setData(LeashRegistry.LEASH_DATA, attached);
        index(target, attached);
        SYNCED_ENTITIES.add(target.getId());

        leashStack.set(ModDataComponents.LEASH_TARGET.get(), target.getName().getString());
        playLeashSound(target.level(), target.position());
        spawnLeashLatchSpark(target.level(), target.getX(), target.getY() + target.getBbHeight() * 0.78, target.getZ(), colorArgb);
        LeashNetwork.syncToTrackers(target, attached);

        sendOverlay(actor, Component.translatableWithFallback(
                "message.latexcraft.leash.attached",
                "Leashed %s (range %s blocks).",
                target.getDisplayName(),
                String.format(Locale.ROOT, "%.1f", maxLength)
        ).withStyle(ChatFormatting.LIGHT_PURPLE));

        if (target instanceof ServerPlayer targetSp) {
            targetSp.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.leash.attached_self",
                    "Leashed by %s (press Shift+K or /latexcraft leash release to break free anytime).",
                    actor.getDisplayName()
            ).withStyle(ChatFormatting.AQUA));
        }

        return InteractionResult.SUCCESS_SERVER;
    }

    /**
     * Handles right-clicking a {@code tether_post} or {@code #minecraft:fences} with {@link LatexLeashItem}.
     */
    public static InteractionResult handleTetherBlockInteract(
            Player actor,
            Level level,
            BlockPos pos,
            ItemStack leashStack,
            InteractionHand hand
    ) {
        if (actor == null || level == null || pos == null) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        if (!(level instanceof ServerLevel serverLevel)) {
            return InteractionResult.PASS;
        }

        BlockPos anchorPos = pos.immutable();
        List<Entity> heldEntities = findEntitiesHeldBy(actor.getUUID(), serverLevel);

        // If actor is currently holding leashed target(s), anchor them onto this post/fence.
        if (!heldEntities.isEmpty()) {
            double snapDist = ModConfig.leashSnapDistance();
            double ax = anchorPos.getX() + 0.5;
            double ay = anchorPos.getY() + LeashPhysics.TETHER_ANCHOR_Y_OFFSET;
            double az = anchorPos.getZ() + 0.5;
            int anchoredCount = 0;
            for (Entity entity : heldEntities) {
                LeashAttachment current = entity.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
                if (current == null || !current.isHeldBy(actor.getUUID())) {
                    continue;
                }
                double dist = LeashPhysics.distance(
                        entity.getX(), entity.getY() + entity.getBbHeight() * 0.78, entity.getZ(),
                        ax, ay, az
                );
                if (LeashPhysics.shouldSnap(dist, snapDist)) {
                    continue;
                }
                unindex(entity.getUUID(), serverLevel.dimension(), current);
                LeashAttachment tethered = current.anchorToTether(anchorPos, current.maxLength(), current.colorArgb());
                entity.setData(LeashRegistry.LEASH_DATA, tethered);
                index(entity, tethered);
                SYNCED_ENTITIES.add(entity.getId());
                LeashNetwork.syncToTrackers(entity, tethered);
                anchoredCount++;
            }
            if (anchoredCount > 0) {
                Vec3 postAnchor = LeashPhysics.computeTetherAnchor(anchorPos);
                playLeashSound(serverLevel, postAnchor);
                spawnLeashLatchSpark(serverLevel, postAnchor.x, postAnchor.y, postAnchor.z, ModDataComponents.DEFAULT_LATEX_COLOR);
                sendOverlay(actor, Component.translatableWithFallback(
                        "message.latexcraft.leash.anchored",
                        "Anchored %s leashed target(s) to tether post.",
                        anchoredCount
                ).withStyle(ChatFormatting.LIGHT_PURPLE));
                return InteractionResult.SUCCESS_SERVER;
            }
        }

        // Otherwise, if targets are already anchored to this post/fence, detach them cleanly!
        List<Entity> tetheredEntities = findEntitiesTetheredAt(anchorPos, serverLevel);
        if (!tetheredEntities.isEmpty()) {
            int detachedCount = 0;
            for (Entity entity : tetheredEntities) {
                if (detachEntity(entity, false, false)) {
                    detachedCount++;
                }
            }
            if (detachedCount > 0) {
                playLeashSound(serverLevel, LeashPhysics.computeTetherAnchor(anchorPos));
                sendOverlay(actor, Component.translatableWithFallback(
                        "message.latexcraft.leash.detached_post",
                        "Detached %s target(s) from tether post.",
                        detachedCount
                ).withStyle(ChatFormatting.GRAY));
                return InteractionResult.SUCCESS_SERVER;
            }
        }

        return InteractionResult.PASS;
    }

    /**
     * Immediately frees {@code entity} when triggered by the collared player themselves
     * (via {@code Shift+K} or {@code /latexcraft leash release}).
     */
    public static boolean releaseEntityBySelf(Entity entity) {
        if (entity == null || entity.level().isClientSide()) {
            return false;
        }
        LeashAttachment current = entity.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
        if (current == null || !current.isLeashed()) {
            return false;
        }
        UUID previousHolder = current.holderUuid().orElse(null);
        boolean detached = detachEntity(entity, true, false);
        if (detached) {
            if (entity instanceof ServerPlayer sp) {
                sp.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.leash.broke_free",
                        "Broke free from leash."
                ).withStyle(ChatFormatting.AQUA));
            }
            if (previousHolder != null && entity.level() instanceof ServerLevel sl) {
                Entity holder = sl.getEntity(previousHolder);
                if (holder instanceof ServerPlayer holderSp) {
                    holderSp.sendOverlayMessage(Component.translatableWithFallback(
                            "message.latexcraft.leash.target_released",
                            "%s released the leash.",
                            entity.getDisplayName()
                    ).withStyle(ChatFormatting.GRAY));
                }
            }
        }
        return detached;
    }

    /**
     * Immediately detaches any entities tethered to {@code pos} when a {@code TetherPostBlock} is broken.
     */
    public static void onTetherPostRemoved(LevelAccessor levelAccessor, BlockPos pos) {
        if (pos == null || !(levelAccessor instanceof ServerLevel serverLevel)) {
            return;
        }
        List<Entity> tethered = findEntitiesTetheredAt(pos.immutable(), serverLevel);
        boolean first = true;
        for (Entity entity : tethered) {
            if (detachEntity(entity, first, true)) {
                first = false;
            }
        }
    }

    /**
     * Releases all entities currently held by {@code holder} in the holder's level (or across all server levels).
     */
    public static int releaseAllHeldBy(Entity holder, boolean playSound) {
        if (holder == null || holder.level().isClientSide()) {
            return 0;
        }
        MinecraftServer server = holder.level().getServer();
        return releaseAllHeldBy(holder.getUUID(), server, playSound);
    }

    public static int releaseAllHeldBy(UUID holderUuid, MinecraftServer server, boolean playSound) {
        if (holderUuid == null) {
            return 0;
        }
        Set<UUID> targets = HELD_BY_HOLDER.remove(holderUuid);
        if (targets == null || targets.isEmpty()) {
            return 0;
        }
        int count = 0;
        for (UUID targetUuid : new ArrayList<>(targets)) {
            Entity target = findEntityAcrossServer(server, targetUuid);
            if (target != null) {
                LeashAttachment data = target.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
                if (data != null && data.isHeldBy(holderUuid)) {
                    if (detachEntity(target, playSound && count == 0, true)) {
                        count++;
                    }
                }
            }
        }
        return count;
    }

    /**
     * Called when an attachment is cleared externally (e.g., {@code /latexcraft leash deny} or {@code untrust}).
     */
    static void onExternalDetach(Entity entity, LeashAttachment previous, boolean playSound) {
        unindex(entity.getUUID(), entity.level().dimension(), previous);
        SYNCED_ENTITIES.remove(entity.getId());
        if (playSound) {
            playLeashSound(entity.level(), entity.position());
        }
        LeashNetwork.sendDetach(entity);
    }

    public static boolean detachEntity(Entity entity, boolean playSound, boolean notifyTarget) {
        if (entity == null || entity.level().isClientSide()) {
            return false;
        }
        LeashAttachment current = entity.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
        if (current == null || !current.isLeashed()) {
            return false;
        }
        unindex(entity.getUUID(), entity.level().dimension(), current);
        SYNCED_ENTITIES.remove(entity.getId());
        entity.setData(LeashRegistry.LEASH_DATA, current.release());
        if (playSound) {
            playLeashSound(entity.level(), entity.position());
        }
        LeashNetwork.sendDetach(entity);
        if (notifyTarget && entity instanceof ServerPlayer sp) {
            sp.sendOverlayMessage(Component.translatableWithFallback(
                    "message.latexcraft.leash.detached_self",
                    "Your leash was detached."
            ).withStyle(ChatFormatting.GRAY));
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // NeoForge Event Handlers (Game Bus)
    // -------------------------------------------------------------------------

    static void onEntityTick(EntityTickEvent.Post event) {
        Entity entity = event.getEntity();
        // Fast-path skip for items, XP orbs, arrows, and other non-living entities (never leasable).
        if (!(entity instanceof LivingEntity) || !(entity.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        LeashAttachment data = entity.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
        if (data == null || !data.isLeashed()) {
            return;
        }

        // Re-hydrate index and broadcast initial sync once when entity loads from disk.
        if (SYNCED_ENTITIES.add(entity.getId())) {
            index(entity, data);
            LeashNetwork.syncToTrackers(entity, data);
        }

        // Safety check for collared players: removing collar or revoking consent breaks leash immediately.
        if (entity instanceof Player leashedPlayer) {
            if (!LatexCollarItem.hasCollar(leashedPlayer)) {
                detachEntity(entity, true, true);
                return;
            }
            if (data.isHeldByEntity() && !data.canBeLeashedBy(data.holderUuid().orElseThrow())) {
                detachEntity(entity, true, true);
                return;
            }
            if (data.isTetheredToBlock() && !data.consent().hasAnyConsent()) {
                detachEntity(entity, true, true);
                return;
            }
        }

        // Resolve anchor world coordinates directly (zero Vec3 allocation on tick hot path).
        double ax;
        double ay;
        double az;
        if (data.isHeldByEntity()) {
            UUID holderUuid = data.holderUuid().orElseThrow();
            Entity holder = serverLevel.getEntity(holderUuid);
            // Cross-dimension, unloaded, dead, or logged-out holder -> immediate safe break!
            if (holder == null || !holder.isAlive() || holder.isRemoved()) {
                detachEntity(entity, true, true);
                return;
            }
            ax = holder.getX();
            ay = holder.getY() + holder.getBbHeight() * 0.65;
            az = holder.getZ();
        } else {
            BlockPos tetherPos = data.tetherPos().orElseThrow();
            if (serverLevel.isLoaded(tetherPos)
                    && !LatexLeashItem.isTetherAnchorBlock(serverLevel.getBlockState(tetherPos))) {
                detachEntity(entity, true, true);
                return;
            }
            ax = tetherPos.getX() + 0.5;
            ay = tetherPos.getY() + LeashPhysics.TETHER_ANCHOR_Y_OFFSET;
            az = tetherPos.getZ() + 0.5;
        }

        double tx = entity.getX();
        double ty = entity.getY() + entity.getBbHeight() * 0.78;
        double tz = entity.getZ();
        Vec3 vel = entity.getDeltaMovement();
        double snapDistance = ModConfig.leashSnapDistance();

        LeashPhysics.PullScratch pull = PULL_SCRATCH.get();
        LeashPhysics.computeElasticPullInto(
                tx, ty, tz,
                ax, ay, az,
                vel.x, vel.y, vel.z,
                data.maxLength(),
                snapDistance,
                LeashPhysics.DEFAULT_SPRING_STIFFNESS,
                LeashPhysics.DEFAULT_RADIAL_DAMPING,
                pull
        );

        if (pull.shouldSnap) {
            applySnapWearIfStandardCollar(entity);
            detachEntity(entity, true, false);
            if (entity instanceof ServerPlayer sp) {
                sp.sendOverlayMessage(Component.translatableWithFallback(
                        "message.latexcraft.leash.snapped",
                        "Leash snapped (exceeded %s blocks)!",
                        String.format(Locale.ROOT, "%.0f", snapDistance)
                ).withStyle(ChatFormatting.YELLOW));
            }
            return;
        }

        if (pull.pullApplied) {
            entity.setDeltaMovement(pull.vx, pull.vy, pull.vz);
            entity.syncVelocity = true;
            if (pull.vy > 0.02 && entity.fallDistance > 3.0) {
                entity.fallDistance *= 0.85;
            }
        }
    }

    static void onLivingDeath(LivingDeathEvent event) {
        LivingEntity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        detachEntity(entity, false, false);
        releaseAllHeldBy(entity, true);
    }

    static void onPlayerLoggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        ServerPlayer player = event.getEntity();
        detachEntity(player, false, false);
        releaseAllHeldBy(player, true);
    }

    static void onPlayerChangedDimension(PlayerEvent.PlayerChangedDimensionEvent event) {
        ServerPlayer player = event.getEntity();
        detachEntity(player, true, true);
        releaseAllHeldBy(player, true);
    }

    static void onStartTracking(PlayerEvent.StartTracking event) {
        Entity target = event.getTarget();
        LeashAttachment data = target.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
        if (data != null && data.isLeashed()) {
            LeashNetwork.syncToPlayer(event.getEntity(), target, data);
        }
    }

    static void onEntityInteractEvent(PlayerInteractEvent.EntityInteract event) {
        Player player = event.getEntity();
        ItemStack stack = player.getItemInHand(event.getHand());
        if (!(stack.getItem() instanceof LatexLeashItem)) {
            return;
        }
        // Let the client send ServerboundInteractPacket normally; intercept authoritatively on server
        // so tameable mobs/villagers/players attach cleanly without triggering sit/trade menus or double calls.
        if (event.getLevel().isClientSide()) {
            return;
        }
        InteractionResult result = handleEntityInteract(player, event.getTarget(), stack, event.getHand());
        if (result != InteractionResult.PASS) {
            event.setCancellationResult(result);
            event.setCanceled(true);
        }
    }

    static void onRightClickBlockEvent(PlayerInteractEvent.RightClickBlock event) {
        Player player = event.getEntity();
        ItemStack stack = player.getItemInHand(event.getHand());
        if (!(stack.getItem() instanceof LatexLeashItem)) {
            return;
        }
        if (!LatexLeashItem.isTetherAnchorBlock(event.getLevel().getBlockState(event.getPos()))) {
            return;
        }
        // Suppress block default use without canceling the packet so LatexLeashItem.useOn runs cleanly on both sides.
        event.setUseBlock(TriState.FALSE);
        event.setUseItem(TriState.TRUE);
    }

    static void onRegisterCommands(RegisterCommandsEvent event) {
        LeashCommands.register(event.getDispatcher());
    }

    static void onEntityTravelToDimension(EntityTravelToDimensionEvent event) {
        Entity entity = event.getEntity();
        if (entity.level().isClientSide()) {
            return;
        }
        detachEntity(entity, true, true);
        releaseAllHeldBy(entity, true);
    }

    static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide()) {
            return;
        }
        Entity entity = event.getEntity();
        SYNCED_ENTITIES.remove(entity.getId());
        Entity.RemovalReason reason = entity.getRemovalReason();
        if (reason == Entity.RemovalReason.CHANGED_DIMENSION) {
            detachEntity(entity, false, false);
            releaseAllHeldBy(entity, true);
            return;
        }
        LeashAttachment data = entity.getExistingDataOrNull(LeashRegistry.LEASH_DATA);
        if (data != null && data.isLeashed()) {
            // Always evict transient index entries on unload/removal; onEntityTick re-indexes on chunk reload.
            unindex(entity.getUUID(), event.getLevel().dimension(), data);
        }
        if (reason != null && reason.shouldDestroy()) {
            HELD_BY_HOLDER.remove(entity.getUUID());
        }
    }

    static void onServerStopped(ServerStoppedEvent event) {
        HELD_BY_HOLDER.clear();
        TETHERED_AT_POS.clear();
        SYNCED_ENTITIES.clear();
    }

    // -------------------------------------------------------------------------
    // Internal helpers
    // -------------------------------------------------------------------------

    /**
     * Standard collars take 1 durability wear on hard snap (>24 blocks);
     * reinforced collars resist snap durability loss cleanly.
     *
     * <p>Resolves the active collar via {@link LatexCollarItem#findWornCollar(LivingEntity)} so
     * Curios {@code necklace} priority is honored and an inactive offhand backup collar is never
     * damaged while a reinforced collar is active.
     */
    private static void applySnapWearIfStandardCollar(Entity entity) {
        if (!(entity instanceof LivingEntity living)) {
            return;
        }
        ItemStack activeCollar = LatexCollarItem.findWornCollar(living);
        if (activeCollar.isEmpty()
                || !(activeCollar.getItem() instanceof LatexCollarItem collar)
                || collar.isReinforced()) {
            return;
        }
        if (activeCollar == living.getItemBySlot(EquipmentSlot.HEAD)) {
            activeCollar.hurtAndBreak(1, living, EquipmentSlot.HEAD);
        } else if (activeCollar == living.getOffhandItem()) {
            activeCollar.hurtAndBreak(1, living, EquipmentSlot.OFFHAND);
        } else if (living.level() instanceof ServerLevel serverLevel) {
            activeCollar.hurtAndBreak(1, serverLevel, living, broken -> {});
        }
    }

    private static void index(Entity entity, LeashAttachment data) {
        if (data.isHeldByEntity()) {
            UUID holder = data.holderUuid().orElseThrow();
            HELD_BY_HOLDER.computeIfAbsent(holder, k -> ConcurrentHashMap.newKeySet()).add(entity.getUUID());
        } else if (data.isTetheredToBlock()) {
            GlobalPos key = GlobalPos.of(entity.level().dimension(), data.tetherPos().orElseThrow().immutable());
            TETHERED_AT_POS.computeIfAbsent(key, k -> ConcurrentHashMap.newKeySet()).add(entity.getUUID());
        }
    }

    private static void unindex(UUID entityUuid, ResourceKey<Level> dimension, LeashAttachment data) {
        if (data == null || entityUuid == null) {
            return;
        }
        data.holderUuid().ifPresent(holder -> {
            Set<UUID> set = HELD_BY_HOLDER.get(holder);
            if (set != null) {
                set.remove(entityUuid);
                if (set.isEmpty()) {
                    HELD_BY_HOLDER.remove(holder, set);
                }
            }
        });
        if (dimension != null) {
            data.tetherPos().ifPresent(pos -> {
                GlobalPos key = GlobalPos.of(dimension, pos.immutable());
                Set<UUID> set = TETHERED_AT_POS.get(key);
                if (set != null) {
                    set.remove(entityUuid);
                    if (set.isEmpty()) {
                        TETHERED_AT_POS.remove(key, set);
                    }
                }
            });
        }
    }

    private static List<Entity> findEntitiesHeldBy(UUID holderUuid, ServerLevel level) {
        Set<UUID> uuids = HELD_BY_HOLDER.get(holderUuid);
        if (uuids == null || uuids.isEmpty()) {
            return List.of();
        }
        List<Entity> found = new ArrayList<>();
        for (UUID uuid : new ArrayList<>(uuids)) {
            Entity e = level.getEntity(uuid);
            if (e != null && e.isAlive() && !e.isRemoved()) {
                found.add(e);
            } else {
                uuids.remove(uuid);
            }
        }
        if (uuids.isEmpty()) {
            HELD_BY_HOLDER.remove(holderUuid, uuids);
        }
        return found;
    }

    private static List<Entity> findEntitiesTetheredAt(BlockPos pos, ServerLevel level) {
        GlobalPos key = GlobalPos.of(level.dimension(), pos.immutable());
        Set<UUID> uuids = TETHERED_AT_POS.get(key);
        if (uuids == null || uuids.isEmpty()) {
            return List.of();
        }
        List<Entity> found = new ArrayList<>();
        for (UUID uuid : new ArrayList<>(uuids)) {
            Entity e = level.getEntity(uuid);
            if (e != null && e.isAlive() && !e.isRemoved()) {
                found.add(e);
            } else {
                uuids.remove(uuid);
            }
        }
        if (uuids.isEmpty()) {
            TETHERED_AT_POS.remove(key, uuids);
        }
        return found;
    }

    private static Entity findEntityAcrossServer(MinecraftServer server, UUID uuid) {
        if (server == null || uuid == null) {
            return null;
        }
        for (ServerLevel level : server.getAllLevels()) {
            Entity e = level.getEntity(uuid);
            if (e != null) {
                return e;
            }
        }
        return null;
    }

    private static void spawnLeashLatchSpark(Level level, double x, double y, double z, int colorArgb) {
        if (level instanceof ServerLevel serverLevel) {
            int rgb = colorArgb & 0x00FFFFFF;
            serverLevel.sendParticles(new DustParticleOptions(rgb, 0.55f), x, y, z, 4, 0.14, 0.12, 0.14, 0.015);
        }
    }

    private static void playLeashSound(Level level, Vec3 pos) {
        if (level == null || level.isClientSide()) {
            return;
        }
        level.playSound(
                null,
                pos.x, pos.y, pos.z,
                ModSounds.LEASH_ATTACH.get(),
                SoundSource.PLAYERS,
                0.85f,
                0.95f + level.getRandom().nextFloat() * 0.15f
        );
    }

    private static void sendOverlay(Player player, Component message) {
        if (player instanceof ServerPlayer sp) {
            sp.sendOverlayMessage(message);
        }
    }
}
