package com.oalgocraft.core.invview;

import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.core.compat.CuriosCompat;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.GameProfileArgument;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.PermissionProviderCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.server.players.NameAndId;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.SimpleMenuProvider;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;

/**
 * Native MC 26.4 / NeoForge port of Inv View:
 * <ul>
 *   <li>{@code /view inv <player>} (aliases {@code /inv}, {@code /invsee}, {@code /invview})</li>
 *   <li>{@code /view echest <player>} (alias {@code /echest})</li>
 *   <li>{@code /view curios <player>} (Curios accessories inspection when Curios is loaded)</li>
 * </ul>
 * Supports both online and offline players with lock protection and atomic offline NBT saves.
 */
@EventBusSubscriber(modid = "oalgocraft")
public final class InvViewCommands {
    private static final PermissionProviderCheck<CommandSourceStack> GAMEMASTER =
            Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER));

    private InvViewCommands() {
    }

    @SubscribeEvent
    public static void onRegisterCommands(RegisterCommandsEvent event) {
        var dispatcher = event.getDispatcher();

        dispatcher.register(Commands.literal("view")
                .requires(GAMEMASTER)
                .then(Commands.literal("inv")
                        .then(Commands.argument("target", GameProfileArgument.gameProfile())
                                .executes(ctx -> openInventory(ctx, resolveTarget(ctx)))))
                .then(Commands.literal("echest")
                        .then(Commands.argument("target", GameProfileArgument.gameProfile())
                                .executes(ctx -> openEnderChest(ctx, resolveTarget(ctx)))))
                .then(Commands.literal("curios")
                        .then(Commands.argument("target", GameProfileArgument.gameProfile())
                                .executes(ctx -> openCurios(ctx, resolveTarget(ctx))))));

        for (String alias : List.of("inv", "invsee", "invview")) {
            dispatcher.register(Commands.literal(alias)
                    .requires(GAMEMASTER)
                    .then(Commands.argument("target", GameProfileArgument.gameProfile())
                            .executes(ctx -> openInventory(ctx, resolveTarget(ctx)))));
        }

        dispatcher.register(Commands.literal("echest")
                .requires(GAMEMASTER)
                .then(Commands.argument("target", GameProfileArgument.gameProfile())
                        .executes(ctx -> openEnderChest(ctx, resolveTarget(ctx)))));
    }

    @SubscribeEvent
    public static void onPlayerLoggedOut(PlayerEvent.PlayerLoggedOutEvent event) {
        if (event.getEntity() instanceof ServerPlayer player) {
            InventoryLockManager.INSTANCE.releaseAllForViewer(player.getUUID());
        }
    }

    private static NameAndId resolveTarget(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        Collection<NameAndId> profiles = GameProfileArgument.getGameProfiles(ctx, "target");
        if (profiles.isEmpty()) {
            throw GameProfileArgument.ERROR_UNKNOWN_PLAYER.create();
        }
        return profiles.iterator().next();
    }

    private static int openInventory(CommandContext<CommandSourceStack> ctx, NameAndId targetProfile)
            throws CommandSyntaxException {
        ServerPlayer viewer = ctx.getSource().getPlayerOrException();
        MinecraftServer server = ctx.getSource().getServer();
        UUID targetId = targetProfile.id();
        String targetName = targetProfile.name();

        if (viewer.getUUID().equals(targetId)) {
            ctx.getSource().sendFailure(Component.literal("Cannot inspect your own inventory with /view inv.")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }
        if (!InventoryLockManager.INSTANCE.tryLock(targetId, InventoryLockManager.ViewKind.INVENTORY, viewer.getUUID())) {
            ctx.getSource().sendFailure(Component.literal(targetName + "'s inventory is currently being edited by another admin.")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }

        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        if (online != null) {
            Container live = InvViewInventoryMenu.liveContainerFor(online);
            Component title = Component.literal("Inventory: " + online.getGameProfile().name());
            viewer.openMenu(new SimpleMenuProvider(
                    (syncId, viewerInv, p) -> new InvViewInventoryMenu(
                            syncId, viewerInv, targetId, live, () -> {
                                online.getInventory().setChanged();
                                online.inventoryMenu.broadcastChanges();
                            }),
                    title
            ));
            return 1;
        }

        Optional<OfflinePlayerDataBridge.LoadedOfflineInventory> loaded =
                OfflinePlayerDataBridge.loadOfflineInventory(server, targetId);
        if (loaded.isEmpty()) {
            InventoryLockManager.INSTANCE.release(targetId, InventoryLockManager.ViewKind.INVENTORY, viewer.getUUID());
            ctx.getSource().sendFailure(Component.literal("No saved playerdata found for offline player " + targetName + ".")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }

        OfflinePlayerDataBridge.LoadedOfflineInventory offline = loaded.get();
        Component title = Component.literal("Inventory (Offline): " + targetName);
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewInventoryMenu(
                        syncId, viewerInv, targetId, offline.container(),
                        () -> OfflinePlayerDataBridge.saveOfflineInventory(
                                server, targetId, offline.rootTag(), offline.container())),
                title
        ));
        return 1;
    }

    private static int openEnderChest(CommandContext<CommandSourceStack> ctx, NameAndId targetProfile)
            throws CommandSyntaxException {
        ServerPlayer viewer = ctx.getSource().getPlayerOrException();
        MinecraftServer server = ctx.getSource().getServer();
        UUID targetId = targetProfile.id();
        String targetName = targetProfile.name();

        if (!InventoryLockManager.INSTANCE.tryLock(targetId, InventoryLockManager.ViewKind.ENDER_CHEST, viewer.getUUID())) {
            ctx.getSource().sendFailure(Component.literal(targetName + "'s Ender Chest is currently being edited by another admin.")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }

        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        if (online != null) {
            Container ec = online.getEnderChestInventory();
            Component title = Component.literal("Ender Chest: " + online.getGameProfile().name());
            viewer.openMenu(new SimpleMenuProvider(
                    (syncId, viewerInv, p) -> new InvViewEnderChestMenu(
                            syncId, viewerInv, targetId, ec,
                            InventoryLockManager.ViewKind.ENDER_CHEST, false, ec::setChanged),
                    title
            ));
            return 1;
        }

        Optional<OfflinePlayerDataBridge.LoadedOfflineInventory> loaded =
                OfflinePlayerDataBridge.loadOfflineEnderChest(server, targetId);
        if (loaded.isEmpty()) {
            InventoryLockManager.INSTANCE.release(targetId, InventoryLockManager.ViewKind.ENDER_CHEST, viewer.getUUID());
            ctx.getSource().sendFailure(Component.literal("No saved playerdata found for offline player " + targetName + ".")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }

        OfflinePlayerDataBridge.LoadedOfflineInventory offline = loaded.get();
        Component title = Component.literal("Ender Chest (Offline): " + targetName);
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewEnderChestMenu(
                        syncId, viewerInv, targetId, offline.container(),
                        InventoryLockManager.ViewKind.ENDER_CHEST, false,
                        () -> OfflinePlayerDataBridge.saveOfflineEnderChest(
                                server, targetId, offline.rootTag(), offline.container())),
                title
        ));
        return 1;
    }

    private static int openCurios(CommandContext<CommandSourceStack> ctx, NameAndId targetProfile)
            throws CommandSyntaxException {
        ServerPlayer viewer = ctx.getSource().getPlayerOrException();
        MinecraftServer server = ctx.getSource().getServer();
        UUID targetId = targetProfile.id();
        String targetName = targetProfile.name();

        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        if (online == null) {
            ctx.getSource().sendFailure(Component.literal("Curios inspection requires " + targetName + " to be online.")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }
        List<CuriosCompat.CurioSlotSnapshot> snapshots = CuriosCompat.snapshotEquipped(online);
        if (snapshots.isEmpty()) {
            ctx.getSource().sendSuccess(() -> Component.literal(targetName + " has no equipped Curios items.")
                    .withStyle(ChatFormatting.YELLOW), false);
            return 1;
        }
        SimpleContainer view = new SimpleContainer(InvViewEnderChestMenu.SLOT_COUNT);
        int idx = 0;
        for (CuriosCompat.CurioSlotSnapshot snap : snapshots) {
            if (idx >= InvViewEnderChestMenu.SLOT_COUNT) {
                break;
            }
            if (!snap.stack().isEmpty()) {
                view.setItem(idx++, snap.stack().copy());
            }
        }
        Component title = Component.literal("Curios (Read-Only): " + online.getGameProfile().name());
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewEnderChestMenu(
                        syncId, viewerInv, targetId, view,
                        InventoryLockManager.ViewKind.CURIOS, true, null),
                title
        ));
        return 1;
    }
}
