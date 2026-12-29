package com.oalgocraft.core.commands;

import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.commands.DeathBackTracker.DeathPoint;
import java.util.Optional;
import java.util.Set;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.ClickEvent;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Provides {@code /back} so players can return once to their latest death location / gravestone
 * across dimensions, plus a clickable chat reminder on respawn.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class DeathBackCommand {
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
        if (!(event.getEntity() instanceof ServerPlayer player) || player.isSpectator()) {
            return;
        }
        DeathBackTracker.recordDeath(
                player.getUUID(),
                player.level().dimension(),
                player.blockPosition(),
                player.getYRot(),
                player.getXRot());
    }

    @SubscribeEvent
    public static void onPlayerRespawn(PlayerEvent.PlayerRespawnEvent event) {
        if (event.isEndConquered() || !(event.getEntity() instanceof ServerPlayer player)) {
            return;
        }
        Optional<DeathPoint> opt = DeathBackTracker.resolveAvailable(
                player.getUUID(), player.getLastDeathLocation(), player.getYRot(), player.getXRot());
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
    public static void onServerStopped(ServerStoppedEvent event) {
        DeathBackTracker.clearAll();
    }

    private static int executeBack(CommandSourceStack source) throws CommandSyntaxException {
        ServerPlayer player = source.getPlayerOrException();
        if (!player.isAlive()) {
            source.sendFailure(Component.literal("Devi essere vivo per usare /back."));
            return 0;
        }
        Optional<DeathPoint> opt = DeathBackTracker.resolveAvailable(
                player.getUUID(), player.getLastDeathLocation(), player.getYRot(), player.getXRot());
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
                p -> targetLevel.getBlockState(p).getCollisionShape(targetLevel, p).isEmpty(),
                p -> isHazard(targetLevel.getBlockState(p)));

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

        DeathBackTracker.markUsed(player.getUUID(), point);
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

    private static boolean isHazard(BlockState state) {
        if (state.getFluidState().is(Fluids.LAVA)) {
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
