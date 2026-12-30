package com.oalgocraft.core.commands;

import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.commands.DeathBackTracker.DeathPoint;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.FluidTags;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.common.util.FakePlayer;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Provides {@code /back} (permission level 0) so players can return once to their latest death
 * location / gravestone across dimensions, persisted across server restarts via
 * {@link DeathBackData}, cleared when breaking their gravestone, with a 5s cooldown, solid-floor
 * landing safety, brief 3s Resistance on arrival, and a clickable Italian chat reminder on respawn.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class DeathBackCommand {
    private static final String GRAVESTONE_BLOCK_CLASS = "de.maxhenkel.gravestone.blocks.GraveStoneBlock";
    private static final String GRAVESTONE_BE_CLASS = "de.maxhenkel.gravestone.tileentity.GraveStoneTileEntity";
    private static final int ARRIVAL_RESISTANCE_TICKS = 60;
    private static final int ARRIVAL_RESISTANCE_AMPLIFIER = 3;

    private record GravestoneIdHandles(MethodHandle getDeath, MethodHandle getId) {
    }

    private static volatile boolean gravestoneHandlesResolved;
    private static volatile GravestoneIdHandles gravestoneIdHandles;

    private DeathBackCommand() {}

    @SubscribeEvent
    public static void onRegisterCommands(RegisterCommandsEvent event) {
        event.getDispatcher().register(
                Commands.literal("back")
                        .executes(ctx -> executeBack(ctx.getSource())));
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onLivingDeath(LivingDeathEvent event) {
        if (event.isCanceled()) {
            return;
        }
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer || player.isSpectator()) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        DeathBackData data = DeathBackData.get(server);
        DeathBackTracker.recordDeath(
                data,
                player.getUUID(),
                player.level().dimension(),
                player.blockPosition(),
                player.getYRot(),
                player.getXRot(),
                System.currentTimeMillis());
    }

    /**
     * Called from {@code GraveStoneDeathEventsMixin} right after Gravestone handles player death.
     * Refines the stored {@code /back} coordinates to the exact placed gravestone block when found.
     */
    public static void onGravestoneDeathStored(
            ServerPlayer player, UUID deathId, String dimensionId, BlockPos deathPos) {
        if (player == null || player instanceof FakePlayer || deathPos == null || player.level().isClientSide()) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        ResourceKey<Level> dimension = DeathBackTracker.parseDimension(dimensionId);
        if (dimension == null) {
            dimension = player.level().dimension();
        }
        ServerLevel level = server.getLevel(dimension);
        BlockPos placedGrave = level != null ? findPlacedGravestone(level, deathPos, deathId) : null;
        if (placedGrave == null) {
            return;
        }
        DeathBackData data = DeathBackData.get(server);
        DeathBackTracker.refineWithGravestone(
                data, player.getUUID(), deathId, dimension, placedGrave, System.currentTimeMillis());
    }

    /**
     * Called from {@code GraveStoneBlockMixin} when a player recovers a gravestone. Marks the
     * owner's matching {@code /back} entry consumed so recovered graves cannot be abused as warps.
     */
    public static void onGravestoneBroken(Player breaker, UUID ownerId, UUID deathId) {
        if (!(breaker instanceof ServerPlayer serverPlayer)
                || serverPlayer instanceof FakePlayer
                || serverPlayer.level().isClientSide()) {
            return;
        }
        MinecraftServer server = serverPlayer.level().getServer();
        if (server == null) {
            return;
        }
        DeathBackData data = DeathBackData.get(server);
        DeathBackTracker.markGravestoneBroken(data, serverPlayer.getUUID(), ownerId, deathId);
    }

    @SubscribeEvent
    public static void onPlayerRespawn(PlayerEvent.PlayerRespawnEvent event) {
        if (event.isEndConquered()
                || !(event.getEntity() instanceof ServerPlayer player)
                || player instanceof FakePlayer) {
            return;
        }
        MinecraftServer server = player.level().getServer();
        if (server == null) {
            return;
        }
        DeathBackData data = DeathBackData.get(server);
        Optional<DeathPoint> opt = DeathBackTracker.resolveAvailable(
                data, player.getUUID(), player.getLastDeathLocation(), player.getYRot(), player.getXRot());
        if (opt.isEmpty()) {
            return;
        }
        DeathPoint point = opt.get();
        BlockPos pos = point.pos();
        String dim = point.dimension().identifier().getPath();
        MutableComponent cmdLink = Component.literal("/back")
                .setStyle(Style.EMPTY
                        .withColor(ChatFormatting.AQUA)
                        .withUnderlined(true)
                        .withClickEvent(new ClickEvent.RunCommand("/back")));
        MutableComponent msg = Component.literal("[OalgoCraft] ")
                .withStyle(ChatFormatting.GOLD)
                .append(Component.literal("Sei morto a ")
                        .withStyle(ChatFormatting.GRAY))
                .append(Component.literal(pos.getX() + ", " + pos.getY() + ", " + pos.getZ())
                        .withStyle(ChatFormatting.WHITE))
                .append(Component.literal(" (" + dim + "). Scrivi ")
                        .withStyle(ChatFormatting.GRAY))
                .append(cmdLink)
                .append(Component.literal(" per tornare alla tua tomba.")
                        .withStyle(ChatFormatting.GRAY));
        player.sendSystemMessage(msg);
    }

    @SubscribeEvent
    public static void onPlayerLogout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() != null) {
            DeathBackTracker.pruneExpiredCooldown(event.getEntity().getUUID(), System.currentTimeMillis());
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        DeathBackTracker.clearAll();
    }

    private static int executeBack(CommandSourceStack source) throws CommandSyntaxException {
        ServerPlayer player = source.getPlayerOrException();
        if (!player.isAlive()) {
            source.sendFailure(Component.literal("Devi essere vivo per usare /back."));
            return 0;
        }
        long nowMs = System.currentTimeMillis();
        int cooldownSecs = DeathBackTracker.remainingCooldownSeconds(player.getUUID(), nowMs);
        if (cooldownSecs > 0) {
            source.sendFailure(Component.literal(
                    "Devi attendere " + cooldownSecs + "s prima di usare di nuovo /back."));
            return 0;
        }
        DeathBackData data = DeathBackData.get(source.getServer());
        Optional<DeathPoint> opt = DeathBackTracker.resolveAvailable(
                data, player.getUUID(), player.getLastDeathLocation(), player.getYRot(), player.getXRot());
        if (opt.isEmpty()) {
            source.sendFailure(Component.literal("Nessun punto di morte disponibile per /back."));
            return 0;
        }
        DeathPoint point = opt.get();
        ServerLevel targetLevel = source.getServer().getLevel(point.dimension());
        if (targetLevel == null) {
            source.sendFailure(Component.literal(
                    "Dimensione non disponibile: " + point.dimension().identifier()));
            return 0;
        }

        // Ensure chunk at the grave is loaded before probing safety.
        targetLevel.getChunk(point.pos());
        BlockPos safePos = DeathBackTracker.findSafeDestination(
                point.pos(),
                targetLevel.getMinY(),
                targetLevel.getMaxY(),
                point.gravePlaced(),
                p -> targetLevel.getBlockState(p).getCollisionShape(targetLevel, p).isEmpty(),
                p -> isHazard(targetLevel.getBlockState(p)),
                p -> isSolidFloor(targetLevel, p));

        player.resetFallDistance();
        player.setDeltaMovement(Vec3.ZERO);
        boolean teleported = player.teleportTo(
                targetLevel,
                safePos.getX() + 0.5,
                safePos.getY(),
                safePos.getZ() + 0.5,
                Set.of(),
                point.yRot(),
                point.xRot(),
                true);
        if (!teleported) {
            source.sendFailure(Component.literal("Teletrasporto /back non riuscito."));
            return 0;
        }

        player.addEffect(new MobEffectInstance(
                MobEffects.RESISTANCE, ARRIVAL_RESISTANCE_TICKS, ARRIVAL_RESISTANCE_AMPLIFIER, false, false, true));
        DeathBackTracker.markUsed(data, player.getUUID(), point);
        DeathBackTracker.recordUseTime(player.getUUID(), nowMs);
        String dim = point.dimension().identifier().getPath();
        source.sendSuccess(
                () -> Component.literal("[OalgoCraft] ")
                        .withStyle(ChatFormatting.GOLD)
                        .append(Component.literal("Sei tornato al punto di morte: ")
                                .withStyle(ChatFormatting.GREEN))
                        .append(Component.literal(safePos.getX() + ", " + safePos.getY() + ", " + safePos.getZ()
                                + " (" + dim + ")")
                                .withStyle(ChatFormatting.WHITE)),
                false);
        return 1;
    }

    private static BlockPos findPlacedGravestone(ServerLevel level, BlockPos origin, UUID deathId) {
        BlockPos clamped = level.getWorldBorder().clampToBounds(origin);
        return DeathBackTracker.findPlacedGravestonePos(
                clamped,
                level.getMinY(),
                level.getMaxY(),
                pos -> isGravestoneBlock(level.getBlockState(pos))
                        && matchesGravestoneDeath(level, pos, deathId));
    }

    private static boolean matchesGravestoneDeath(ServerLevel level, BlockPos pos, UUID expectedDeathId) {
        if (expectedDeathId == null) {
            return true;
        }
        BlockEntity be = level.getBlockEntity(pos);
        if (be == null || !GRAVESTONE_BE_CLASS.equals(be.getClass().getName())) {
            return false;
        }
        GravestoneIdHandles h = resolveGravestoneHandles(be.getClass());
        if (h == null) {
            return true;
        }
        try {
            Object death = h.getDeath().invokeExact((Object) be);
            if (death == null) {
                return false;
            }
            Object id = h.getId().invokeExact(death);
            return expectedDeathId.equals(id);
        } catch (Throwable ignored) {
            return true;
        }
    }

    private static GravestoneIdHandles resolveGravestoneHandles(Class<?> beClass) {
        if (!gravestoneHandlesResolved) {
            synchronized (DeathBackCommand.class) {
                if (!gravestoneHandlesResolved) {
                    try {
                        MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                        var getDeathMethod = beClass.getMethod("getDeath");
                        var getIdMethod = getDeathMethod.getReturnType().getMethod("getId");
                        gravestoneIdHandles = new GravestoneIdHandles(
                                lookup.unreflect(getDeathMethod)
                                        .asType(MethodType.methodType(Object.class, Object.class)),
                                lookup.unreflect(getIdMethod)
                                        .asType(MethodType.methodType(Object.class, Object.class)));
                    } catch (Throwable ignored) {
                        gravestoneIdHandles = null;
                    }
                    gravestoneHandlesResolved = true;
                }
            }
        }
        return gravestoneIdHandles;
    }

    private static boolean isGravestoneBlock(BlockState state) {
        return GRAVESTONE_BLOCK_CLASS.equals(state.getBlock().getClass().getName());
    }

    private static boolean isSolidFloor(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        if (isHazard(state)) {
            return false;
        }
        return !state.getCollisionShape(level, pos).isEmpty();
    }

    private static boolean isHazard(BlockState state) {
        if (state.getFluidState().is(FluidTags.LAVA)) {
            return true;
        }
        if (state.is(BlockTags.FIRE) || state.is(BlockTags.CAMPFIRES)) {
            return true;
        }
        return state.is(Blocks.LAVA)
                || state.is(Blocks.FIRE)
                || state.is(Blocks.SOUL_FIRE)
                || state.is(Blocks.MAGMA_BLOCK)
                || state.is(Blocks.CACTUS)
                || state.is(Blocks.SWEET_BERRY_BUSH)
                || state.is(Blocks.WITHER_ROSE)
                || state.is(Blocks.POWDER_SNOW);
    }
}
