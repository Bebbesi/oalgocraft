package com.oalgocraft.createcontrol.server;

import com.oalgocraft.createcontrol.ControlConfig;
import com.oalgocraft.createcontrol.CreateControl;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import com.simibubi.create.content.contraptions.ControlledContraptionEntity;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.OptionalInt;
import java.util.function.BooleanSupplier;
import java.util.function.IntPredicate;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.living.LivingFallEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Brings a player who fell below the bedrock on a machine back to the top of the world, together with the machine.
 * Without it Sable lets an Aeronautics ship fall to Y -10000 and deletes it, and the player dies.
 */
public final class VoidRescue {
    /** The machine may have no power and fall again, now from the top of the world. */
    private static final int NO_FALL_DAMAGE_TICKS = 30 * 20;
    /** A machine that falls from the top of the world can end up inside the ground, with the player. */
    private static final int BURIED_TICKS = 20;
    /** Upper rescue Y cap in roofed dimensions (e.g. Nether bedrock roof sits at Y=127). */
    static final int CEILING_RESCUE_CAP = 112;
    /** Highest feet Y considered when escaping suffocation in roofed dimensions. */
    static final int CEILING_ESCAPE_MAX_Y = 122;
    /** Rescued players by name. */
    private static final Map<String, Protection> PROTECTED = new HashMap<>();
    private static final Predicate<BlockState> IS_BEDROCK = state -> state.is(Blocks.BEDROCK);
    static final boolean SABLE = detectSable();

    private static boolean detectSable() {
        ModList modList = ModList.get();
        return modList != null && modList.isLoaded("sable");
    }

    private VoidRescue() {
    }

    private static final class Protection {
        private int ticksLeft = NO_FALL_DAMAGE_TICKS;
        private int buried;
    }

    /**
     * Clamps the configured rescue Y so players and ships never teleport above build height or above a bedrock roof
     * (such as the Nether ceiling at Y=127).
     */
    static int targetRescueY(int configuredY, int minY, int maxY, boolean hasCeiling) {
        int ceiling = hasCeiling ? Math.min(maxY - 16, CEILING_RESCUE_CAP) : maxY - 4;
        return Math.min(configuredY, Math.max(minY + 1, ceiling));
    }

    /**
     * Finds the nearest 2-block open pocket (feet at y, head at y + 1) inside {@code [minY, maxY]} starting from
     * {@code startY} and searching outward.
     */
    static OptionalInt findSafePocketY(int startY, int minY, int maxY, IntPredicate isOpen) {
        if (minY >= maxY) {
            return OptionalInt.empty();
        }
        int maxFeetY = maxY - 1;
        int center = Math.clamp(startY, minY, maxFeetY);
        int maxOffset = Math.max(center - minY, maxFeetY - center);
        for (int offset = 0; offset <= maxOffset; offset++) {
            int up = center + offset;
            if (up <= maxFeetY && isOpen.test(up) && isOpen.test(up + 1)) {
                return OptionalInt.of(up);
            }
            if (offset > 0) {
                int down = center - offset;
                if (down >= minY && isOpen.test(down) && isOpen.test(down + 1)) {
                    return OptionalInt.of(down);
                }
            }
        }
        return OptionalInt.empty();
    }

    @SubscribeEvent
    public static void onServerTick(ServerTickEvent.Post event) {
        if (SABLE && SableMachines.hasRescued()) {
            SableMachines.checkRescued();
        }
        MinecraftServer server = event.getServer();
        if (!PROTECTED.isEmpty()) {
            tickProtection(server);
        }
        if (!ControlConfig.rescueFromVoid()) {
            if (SABLE) {
                SableMachines.clearLastShips();
            }
            return;
        }
        List<ServerPlayer> players = server.getPlayerList().getPlayers();
        if (players.isEmpty()) {
            return;
        }
        int now = server.getTickCount();
        for (int i = 0, n = players.size(); i < n; i++) {
            ServerPlayer player = players.get(i);
            if (SABLE && SableMachines.isMoving(player)) {
                continue;
            }
            // A player in a seat of a ship can have the coordinates of the place where Sable stores the ship's blocks.
            Vec3 feet = SABLE ? SableMachines.remember(player, now) : player.position();
            ServerLevel level = player.level();
            int minY = level.getMinY();
            if (feet.y < minY && player.isAlive() && !player.isSpectator()) {
                int rescueHeight = targetRescueY(ControlConfig.rescueHeight(), minY, level.getMaxY(), level.dimensionType().hasCeiling());
                if (rescueHeight > minY && hasBedrockFloor(level, feet)) {
                    rescue(player, feet, rescueHeight);
                }
            }
        }
    }

    private static void rescue(ServerPlayer player, Vec3 feet, int height) {
        if (!(SABLE && SableMachines.lift(player, height)) && !liftContraption(player, height - feet.y, height)) {
            return;
        }
        CreateControl.LOGGER.info("{} fell below the bedrock on a machine at {} {} {} in {}: both moved to Y {}", player.getGameProfile().name(),
                (int) feet.x, (int) feet.y, (int) feet.z, player.level().dimension().identifier(), height);
    }

    /** For everybody who was moved, not only the player who fell first. */
    static void welcomeBack(ServerPlayer player, int rescueHeight) {
        player.resetFallDistance();
        PROTECTED.put(player.getGameProfile().name(), new Protection());
        player.sendSystemMessage(Component.translatableWithFallback("create_control.rescued",
                "You fell below the bedrock: you and your machine are back at Y %s.", rescueHeight));
    }

    @SubscribeEvent
    public static void onFall(LivingFallEvent event) {
        if (!PROTECTED.isEmpty() && event.getEntity() instanceof ServerPlayer player
                && PROTECTED.containsKey(player.getGameProfile().name())) {
            event.setDamageMultiplier(0);
        }
    }

    static void tickProtection(MinecraftServer server) {
        if (PROTECTED.isEmpty()) {
            return;
        }
        PROTECTED.entrySet().removeIf(entry -> {
            Protection protection = entry.getValue();
            ServerPlayer player = server.getPlayerList().getPlayerByName(entry.getKey());
            if (player == null || --protection.ticksLeft <= 0) {
                return true;
            }
            BlockPos eyes = BlockPos.containing(player.getEyePosition());
            protection.buried = !player.isSpectator() && player.level().getBlockState(eyes).isSuffocating(player.level(), eyes) ? protection.buried + 1 : 0;
            if (protection.buried >= BURIED_TICKS) {
                protection.buried = 0;
                player.stopRiding();
                player.teleportTo(player.getX(), escapeBuriedY(player.level(), eyes), player.getZ());
            }
            return false;
        });
    }

    private static double escapeBuriedY(ServerLevel level, BlockPos eyes) {
        if (!level.dimensionType().hasCeiling()) {
            return Math.min(level.getHeight(Heightmap.Types.MOTION_BLOCKING, eyes.getX(), eyes.getZ()), level.getMaxY() - 1);
        }
        int minY = level.getMinY() + 2;
        int maxY = Math.min(level.getMaxY() - 2, CEILING_ESCAPE_MAX_Y);
        BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();
        OptionalInt dryPocket = findSafePocketY(eyes.getY(), minY, maxY, y -> {
            probe.set(eyes.getX(), y, eyes.getZ());
            return level.isLoaded(probe)
                    && !level.getBlockState(probe).isSuffocating(level, probe)
                    && level.getFluidState(probe).isEmpty();
        });
        if (dryPocket.isPresent()) {
            return dryPocket.getAsInt();
        }
        OptionalInt openPocket = findSafePocketY(eyes.getY(), minY, maxY, y -> {
            probe.set(eyes.getX(), y, eyes.getZ());
            return level.isLoaded(probe) && !level.getBlockState(probe).isSuffocating(level, probe);
        });
        return openPocket.orElse(Math.clamp(eyes.getY(), minY, Math.max(minY, maxY - 1)));
    }

    /** A player who dies or leaves must not pull the old ship along later. */
    @SubscribeEvent
    public static void onDeath(LivingDeathEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) {
            forget(player);
        }
    }

    @SubscribeEvent
    public static void onLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) {
            forget(player);
        }
    }

    private static void forget(ServerPlayer player) {
        PROTECTED.remove(player.getGameProfile().name());
        if (SABLE) {
            SableMachines.forget(player);
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        PROTECTED.clear();
        if (SABLE) {
            SableMachines.clear();
        }
    }

    /** Create's own contraptions, for example on a minecart. A bearing or pulley holds its contraption, so those stay. */
    private static boolean liftContraption(ServerPlayer player, double lift, int rescueHeight) {
        for (AbstractContraptionEntity contraption : player.level().getEntitiesOfClass(AbstractContraptionEntity.class,
                player.getBoundingBox().inflate(1), contraption -> !(contraption instanceof ControlledContraptionEntity))) {
            Entity root = contraption.getRootVehicle();
            boolean riding = player.getRootVehicle() == root;
            root.setDeltaMovement(Vec3.ZERO);
            root.teleportTo(root.getX(), root.getY() + lift, root.getZ());
            if (!riding) {
                player.teleportTo(player.getX(), player.getY() + lift, player.getZ());
                welcomeBack(player, rescueHeight);
            }
            root.getIndirectPassengers().forEach(passenger -> {
                if (passenger instanceof ServerPlayer other) {
                    welcomeBack(other, rescueHeight);
                }
            });
            return true;
        }
        return false;
    }

    static boolean shouldScanFloorSection(boolean hasOnlyAir, BooleanSupplier maybeHasBedrock) {
        return !hasOnlyAir && maybeHasBedrock.getAsBoolean();
    }

    /** Some dimensions have a void on purpose, and falling into it leads somewhere else: leave those alone. */
    private static boolean hasBedrockFloor(ServerLevel level, Vec3 feet) {
        if (level.dimension() == Level.OVERWORLD || level.dimension() == Level.NETHER) {
            return true;
        }
        LevelChunk chunk = level.getChunkSource().getChunkNow(((int) Math.floor(feet.x)) >> 4, ((int) Math.floor(feet.z)) >> 4);
        if (chunk == null) {
            return false;
        }
        int minY = level.getMinY();
        int sectionIndex = chunk.getSectionIndex(minY);
        if (sectionIndex < 0 || sectionIndex >= chunk.getSectionsCount()) {
            return false;
        }
        LevelChunkSection section = chunk.getSection(sectionIndex);
        if (!shouldScanFloorSection(section.hasOnlyAir(), () -> section.maybeHas(IS_BEDROCK))) {
            return false;
        }
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        for (int i = 0; i < 256; i++) {
            if (chunk.getBlockState(pos.set(i & 15, minY, i >> 4)).is(Blocks.BEDROCK)) {
                return true;
            }
        }
        return false;
    }
}
