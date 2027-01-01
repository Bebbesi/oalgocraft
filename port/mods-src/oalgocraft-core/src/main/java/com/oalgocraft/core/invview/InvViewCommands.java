package com.oalgocraft.core.invview;

import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import com.oalgocraft.core.compat.CuriosCompat;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import javax.annotation.Nullable;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.GameProfileArgument;
import net.minecraft.commands.arguments.IntegerArgument;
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
import net.minecraft.world.item.ItemStack;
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
 *   <li>{@code /view backpack <player> [index]} (aliases {@code /view bp}, {@code /bpview}, {@code /backpackview})</li>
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
        register(event.getDispatcher());
    }

    static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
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
                                .executes(ctx -> openCurios(ctx, resolveTarget(ctx)))))
                .then(Commands.literal("backpack")
                        .then(Commands.argument("target", GameProfileArgument.gameProfile())
                                .executes(ctx -> openBackpackCommand(ctx, resolveTarget(ctx), null))
                                .then(Commands.argument("index", IntegerArgument.integer(1))
                                        .executes(ctx -> openBackpackCommand(
                                                ctx, resolveTarget(ctx), IntegerArgument.getInteger(ctx, "index"))))))
                .then(Commands.literal("bp")
                        .then(Commands.argument("target", GameProfileArgument.gameProfile())
                                .executes(ctx -> openBackpackCommand(ctx, resolveTarget(ctx), null))
                                .then(Commands.argument("index", IntegerArgument.integer(1))
                                        .executes(ctx -> openBackpackCommand(
                                                ctx, resolveTarget(ctx), IntegerArgument.getInteger(ctx, "index")))))));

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

        for (String bpAlias : List.of("bpview", "backpackview")) {
            dispatcher.register(Commands.literal(bpAlias)
                    .requires(GAMEMASTER)
                    .then(Commands.argument("target", GameProfileArgument.gameProfile())
                            .executes(ctx -> openBackpackCommand(ctx, resolveTarget(ctx), null))
                            .then(Commands.argument("index", IntegerArgument.integer(1))
                                    .executes(ctx -> openBackpackCommand(
                                            ctx, resolveTarget(ctx), IntegerArgument.getInteger(ctx, "index"))))));
        }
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
        int bpCount = SophisticatedBackpackBridge.isAvailable()
                ? SophisticatedBackpackBridge.discoverBackpacks(server, online, targetId, targetName).size()
                : -1;
        Runnable openBpShortcut = bpCount >= 0
                ? () -> openBackpacksForViewer(
                        viewer, server, targetId, targetName, null,
                        () -> reopenInventoryForViewer(viewer, server, targetId, targetName))
                : null;

        if (online != null) {
            Container live = InvViewInventoryMenu.liveContainerFor(online);
            Component title = Component.literal("Inventory: " + online.getGameProfile().name());
            viewer.openMenu(new SimpleMenuProvider(
                    (syncId, viewerInv, p) -> new InvViewInventoryMenu(
                            syncId, viewerInv, targetId, live, () -> {
                                online.getInventory().setChanged();
                                online.inventoryMenu.broadcastChanges();
                            },
                            bpCount, openBpShortcut),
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
                                server, targetId, offline.rootTag(), offline.container()),
                        bpCount, openBpShortcut),
                title
        ));
        return 1;
    }

    private static void reopenInventoryForViewer(
            ServerPlayer viewer, MinecraftServer server, UUID targetId, String targetName
    ) {
        if (!InventoryLockManager.INSTANCE.tryLock(targetId, InventoryLockManager.ViewKind.INVENTORY, viewer.getUUID())) {
            viewer.sendSystemMessage(Component.literal(targetName + "'s inventory is currently being edited by another admin.")
                    .withStyle(ChatFormatting.RED));
            return;
        }
        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        int bpCount = SophisticatedBackpackBridge.isAvailable()
                ? SophisticatedBackpackBridge.discoverBackpacks(server, online, targetId, targetName).size()
                : -1;
        Runnable openBpShortcut = bpCount >= 0
                ? () -> openBackpacksForViewer(
                        viewer, server, targetId, targetName, null,
                        () -> reopenInventoryForViewer(viewer, server, targetId, targetName))
                : null;
        if (online != null) {
            Container live = InvViewInventoryMenu.liveContainerFor(online);
            Component title = Component.literal("Inventory: " + online.getGameProfile().name());
            viewer.openMenu(new SimpleMenuProvider(
                    (syncId, viewerInv, p) -> new InvViewInventoryMenu(
                            syncId, viewerInv, targetId, live, () -> {
                                online.getInventory().setChanged();
                                online.inventoryMenu.broadcastChanges();
                            },
                            bpCount, openBpShortcut),
                    title
            ));
            return;
        }
        Optional<OfflinePlayerDataBridge.LoadedOfflineInventory> loaded =
                OfflinePlayerDataBridge.loadOfflineInventory(server, targetId);
        if (loaded.isEmpty()) {
            InventoryLockManager.INSTANCE.release(targetId, InventoryLockManager.ViewKind.INVENTORY, viewer.getUUID());
            viewer.sendSystemMessage(Component.literal("No saved playerdata found for offline player " + targetName + ".")
                    .withStyle(ChatFormatting.RED));
            return;
        }
        OfflinePlayerDataBridge.LoadedOfflineInventory offline = loaded.get();
        Component title = Component.literal("Inventory (Offline): " + targetName);
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewInventoryMenu(
                        syncId, viewerInv, targetId, offline.container(),
                        () -> OfflinePlayerDataBridge.saveOfflineInventory(
                                server, targetId, offline.rootTag(), offline.container()),
                        bpCount, openBpShortcut),
                title
        ));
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
        List<CuriosCompat.CurioSlotSnapshot> displayed = new ArrayList<>();
        int idx = 0;
        for (CuriosCompat.CurioSlotSnapshot snap : snapshots) {
            if (idx >= InvViewEnderChestMenu.SLOT_COUNT) {
                break;
            }
            if (!snap.stack().isEmpty()) {
                view.setItem(idx++, snap.stack().copy());
                displayed.add(snap);
            }
        }
        String resolvedName = online.getGameProfile().name();
        Component title = Component.literal("Curios (Read-Only): " + resolvedName);
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewEnderChestMenu(
                        syncId, viewerInv, targetId, view,
                        InventoryLockManager.ViewKind.CURIOS, true, null,
                        (clickingViewer, clickedSlot) -> {
                            if (clickedSlot < 0 || clickedSlot >= displayed.size()) {
                                return;
                            }
                            CuriosCompat.CurioSlotSnapshot clickedSnap = displayed.get(clickedSlot);
                            ItemStack clickedStack = clickedSnap.stack();
                            if (!SophisticatedBackpackBridge.isAvailable()
                                    || !SophisticatedBackpackBridge.isBackpackStack(clickedStack)) {
                                return;
                            }
                            Optional<SophisticatedBackpackBridge.BackpackInventoryHandle> handleOpt =
                                    SophisticatedBackpackBridge.openBackpackInventory(clickedStack);
                            if (handleOpt.isEmpty()) {
                                return;
                            }
                            SophisticatedBackpackBridge.BackpackInventoryHandle h = handleOpt.get();
                            String label = SophisticatedBackpackBridge.formatCuriosLabel(
                                    clickedSnap.slotId(), clickedSnap.slotIndex(), clickedSnap.cosmetic());
                            SophisticatedBackpackBridge.DiscoveredBackpack bp =
                                    new SophisticatedBackpackBridge.DiscoveredBackpack(
                                            1, label, clickedStack, h.getSlotCount(), h.countUsedSlots());
                            openSingleBackpackPage(
                                    clickingViewer, server, targetId, resolvedName, bp, 0, true,
                                    () -> reopenCuriosForViewer(clickingViewer, server, targetId, resolvedName));
                        }),
                title
        ));
        return 1;
    }

    private static void reopenCuriosForViewer(
            ServerPlayer viewer, MinecraftServer server, UUID targetId, String targetName
    ) {
        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        if (online == null) {
            viewer.sendSystemMessage(Component.literal("Curios inspection requires " + targetName + " to be online.")
                    .withStyle(ChatFormatting.RED));
            return;
        }
        List<CuriosCompat.CurioSlotSnapshot> snapshots = CuriosCompat.snapshotEquipped(online);
        if (snapshots.isEmpty()) {
            viewer.sendSystemMessage(Component.literal(targetName + " has no equipped Curios items.")
                    .withStyle(ChatFormatting.YELLOW));
            return;
        }
        SimpleContainer view = new SimpleContainer(InvViewEnderChestMenu.SLOT_COUNT);
        List<CuriosCompat.CurioSlotSnapshot> displayed = new ArrayList<>();
        int idx = 0;
        for (CuriosCompat.CurioSlotSnapshot snap : snapshots) {
            if (idx >= InvViewEnderChestMenu.SLOT_COUNT) {
                break;
            }
            if (!snap.stack().isEmpty()) {
                view.setItem(idx++, snap.stack().copy());
                displayed.add(snap);
            }
        }
        String resolvedName = online.getGameProfile().name();
        Component title = Component.literal("Curios (Read-Only): " + resolvedName);
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewEnderChestMenu(
                        syncId, viewerInv, targetId, view,
                        InventoryLockManager.ViewKind.CURIOS, true, null,
                        (clickingViewer, clickedSlot) -> {
                            if (clickedSlot < 0 || clickedSlot >= displayed.size()) {
                                return;
                            }
                            CuriosCompat.CurioSlotSnapshot clickedSnap = displayed.get(clickedSlot);
                            ItemStack clickedStack = clickedSnap.stack();
                            if (!SophisticatedBackpackBridge.isAvailable()
                                    || !SophisticatedBackpackBridge.isBackpackStack(clickedStack)) {
                                return;
                            }
                            Optional<SophisticatedBackpackBridge.BackpackInventoryHandle> handleOpt =
                                    SophisticatedBackpackBridge.openBackpackInventory(clickedStack);
                            if (handleOpt.isEmpty()) {
                                return;
                            }
                            SophisticatedBackpackBridge.BackpackInventoryHandle h = handleOpt.get();
                            String label = SophisticatedBackpackBridge.formatCuriosLabel(
                                    clickedSnap.slotId(), clickedSnap.slotIndex(), clickedSnap.cosmetic());
                            SophisticatedBackpackBridge.DiscoveredBackpack bp =
                                    new SophisticatedBackpackBridge.DiscoveredBackpack(
                                            1, label, clickedStack, h.getSlotCount(), h.countUsedSlots());
                            openSingleBackpackPage(
                                    clickingViewer, server, targetId, resolvedName, bp, 0, true,
                                    () -> reopenCuriosForViewer(clickingViewer, server, targetId, resolvedName));
                        }),
                title
        ));
    }

    private static int openBackpackCommand(
            CommandContext<CommandSourceStack> ctx,
            NameAndId targetProfile,
            @Nullable Integer oneBasedIndex
    ) throws CommandSyntaxException {
        ServerPlayer viewer = ctx.getSource().getPlayerOrException();
        MinecraftServer server = ctx.getSource().getServer();
        UUID targetId = targetProfile.id();
        String targetName = targetProfile.name();

        if (!SophisticatedBackpackBridge.isAvailable()) {
            ctx.getSource().sendFailure(Component.literal("Sophisticated Backpacks is not loaded on this server.")
                    .withStyle(ChatFormatting.RED));
            return 0;
        }
        return openBackpacksForViewer(viewer, server, targetId, targetName, oneBasedIndex, null) ? 1 : 0;
    }

    static boolean openBackpacksForViewer(
            ServerPlayer viewer,
            MinecraftServer server,
            UUID targetId,
            String targetName,
            @Nullable Integer oneBasedIndex,
            @Nullable Runnable backToParent
    ) {
        if (!SophisticatedBackpackBridge.isAvailable()) {
            viewer.sendSystemMessage(Component.literal("Sophisticated Backpacks is not loaded on this server.")
                    .withStyle(ChatFormatting.RED));
            return false;
        }
        ServerPlayer online = server.getPlayerList().getPlayer(targetId);
        if (online == null && !OfflinePlayerDataBridge.hasOfflineData(server, targetId)) {
            viewer.sendSystemMessage(Component.literal("No saved playerdata found for offline player " + targetName + ".")
                    .withStyle(ChatFormatting.RED));
            return false;
        }
        String resolvedName = online != null ? online.getGameProfile().name() : targetName;
        List<SophisticatedBackpackBridge.DiscoveredBackpack> backpacks =
                SophisticatedBackpackBridge.discoverBackpacks(server, online, targetId, resolvedName);
        if (backpacks.isEmpty()) {
            viewer.sendSystemMessage(Component.literal(resolvedName + " has no Sophisticated Backpacks.")
                    .withStyle(ChatFormatting.YELLOW));
            return false;
        }

        if (oneBasedIndex != null) {
            if (oneBasedIndex < 1 || oneBasedIndex > backpacks.size()) {
                viewer.sendSystemMessage(Component.literal("Invalid backpack index " + oneBasedIndex
                                + " (" + resolvedName + " has " + backpacks.size() + " backpack"
                                + (backpacks.size() == 1 ? "" : "s") + ").")
                        .withStyle(ChatFormatting.RED));
                return false;
            }
            SophisticatedBackpackBridge.DiscoveredBackpack chosen = backpacks.get(oneBasedIndex - 1);
            Runnable backAction = backpacks.size() > 1
                    ? () -> openBackpackPicker(viewer, server, targetId, resolvedName, backpacks, backToParent)
                    : backToParent;
            return openSingleBackpackPage(viewer, server, targetId, resolvedName, chosen, 0, true, backAction);
        }

        if (backpacks.size() == 1) {
            return openSingleBackpackPage(viewer, server, targetId, resolvedName, backpacks.get(0), 0, true, backToParent);
        }

        openBackpackPicker(viewer, server, targetId, resolvedName, backpacks, backToParent);
        return true;
    }

    private static void openBackpackPicker(
            ServerPlayer viewer,
            MinecraftServer server,
            UUID targetId,
            String targetName,
            List<SophisticatedBackpackBridge.DiscoveredBackpack> backpacks,
            @Nullable Runnable backToParent
    ) {
        boolean isOffline = server.getPlayerList().getPlayer(targetId) == null;
        Component title = Component.literal("Backpacks" + (isOffline ? " (Offline): " : ": ")
                + targetName + " (" + backpacks.size() + ")");
        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewBackpackPickerMenu(
                        syncId, viewerInv, backpacks,
                        (clickingViewer, chosen) -> openSingleBackpackPage(
                                clickingViewer, server, targetId, targetName, chosen, 0, true,
                                () -> openBackpacksForViewer(clickingViewer, server, targetId, targetName, null, backToParent))),
                title
        ));
    }

    static boolean openSingleBackpackPage(
            ServerPlayer viewer,
            MinecraftServer server,
            UUID targetId,
            String targetName,
            SophisticatedBackpackBridge.DiscoveredBackpack backpack,
            int pageIndex,
            boolean acquireLock,
            @Nullable Runnable backAction
    ) {
        if (acquireLock
                && !InventoryLockManager.INSTANCE.tryLock(targetId, InventoryLockManager.ViewKind.BACKPACK, viewer.getUUID())) {
            viewer.sendSystemMessage(Component.literal(targetName + "'s backpack is currently being edited by another admin.")
                    .withStyle(ChatFormatting.RED));
            return false;
        }
        Optional<SophisticatedBackpackBridge.BackpackInventoryHandle> handleOpt =
                SophisticatedBackpackBridge.openBackpackInventory(backpack.stack());
        if (handleOpt.isEmpty()) {
            InventoryLockManager.INSTANCE.release(targetId, InventoryLockManager.ViewKind.BACKPACK, viewer.getUUID());
            viewer.sendSystemMessage(Component.literal("Failed to open backpack " + backpack.locationLabel() + " for " + targetName + ".")
                    .withStyle(ChatFormatting.RED));
            return false;
        }
        SophisticatedBackpackBridge.BackpackInventoryHandle handle = handleOpt.get();
        int totalSlots = handle.getSlotCount();
        int totalPages = InvViewBackpackMenu.totalPages(totalSlots);
        int clampedPage = InvViewBackpackMenu.clampPage(pageIndex, totalSlots);
        boolean isOffline = server.getPlayerList().getPlayer(targetId) == null;
        Component title = Component.literal("BP" + (isOffline ? " (Offline)" : "")
                + ": " + targetName + " " + backpack.locationLabel()
                + (totalPages > 1 ? " [" + (clampedPage + 1) + "/" + totalPages + "]" : ""));

        Runnable onPrev = clampedPage > 0
                ? () -> openSingleBackpackPage(
                        viewer, server, targetId, targetName, backpack, clampedPage - 1, false, backAction)
                : null;
        Runnable onNext = clampedPage + 1 < totalPages
                ? () -> openSingleBackpackPage(
                        viewer, server, targetId, targetName, backpack, clampedPage + 1, false, backAction)
                : null;

        viewer.openMenu(new SimpleMenuProvider(
                (syncId, viewerInv, p) -> new InvViewBackpackMenu(
                        syncId, viewerInv, targetId, backpack, handle, clampedPage, onPrev, onNext, backAction),
                title
        ));
        return true;
    }
}
