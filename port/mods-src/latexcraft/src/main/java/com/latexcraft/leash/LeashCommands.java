package com.latexcraft.leash;

import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.EntityArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/**
 * Registers player-owned opt-in consent and immediate safety-release commands:
 * {@code /latexcraft leash <allow|deny|trust <player>|untrust <player>|release|status>}.
 * <p>
 * Available to all players without operator permissions so every player stays in full control.
 */
public final class LeashCommands {

    private LeashCommands() {
    }

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(
                Commands.literal("latexcraft")
                        .then(Commands.literal("leash")
                                .then(Commands.literal("allow").executes(LeashCommands::executeAllow))
                                .then(Commands.literal("deny").executes(LeashCommands::executeDeny))
                                .then(Commands.literal("trust")
                                        .then(Commands.argument("player", EntityArgument.player())
                                                .executes(LeashCommands::executeTrust)))
                                .then(Commands.literal("untrust")
                                        .then(Commands.argument("player", EntityArgument.player())
                                                .executes(LeashCommands::executeUntrust)))
                                .then(Commands.literal("release").executes(LeashCommands::executeRelease))
                                .then(Commands.literal("status").executes(LeashCommands::executeStatus))
                        )
        );
    }

    private static int executeAllow(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        LeashAttachment current = player.getData(LeashRegistry.LEASH_DATA);
        LeashAttachment updated = current.withConsent(current.consent().allow());
        player.setData(LeashRegistry.LEASH_DATA, updated);

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.allow",
                        "Leash opt-in ENABLED for all players. Use /latexcraft leash release or Shift+K to break free anytime."
                ).withStyle(ChatFormatting.GREEN),
                false
        );
        return 1;
    }

    private static int executeDeny(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        LeashAttachment current = player.getData(LeashRegistry.LEASH_DATA);
        boolean wasLeashed = current.isLeashed();
        LeashAttachment updated = current.withConsent(current.consent().deny()).release();
        player.setData(LeashRegistry.LEASH_DATA, updated);

        if (wasLeashed) {
            LeashTickHandler.onExternalDetach(player, current, true);
        }

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.deny",
                        "Leash opt-in DISABLED and trusted list cleared. Any active leash has been released."
                ).withStyle(ChatFormatting.YELLOW),
                false
        );
        return 1;
    }

    private static int executeTrust(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        ServerPlayer target = EntityArgument.getPlayer(ctx, "player");
        if (player.getUUID().equals(target.getUUID())) {
            ctx.getSource().sendFailure(Component.translatableWithFallback(
                    "command.latexcraft.leash.trust_self",
                    "You cannot trust yourself for leashing."
            ));
            return 0;
        }
        LeashAttachment current = player.getData(LeashRegistry.LEASH_DATA);
        LeashAttachment updated = current.withConsent(current.consent().trust(target.getUUID()));
        player.setData(LeashRegistry.LEASH_DATA, updated);

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.trust",
                        "Trusted %s to leash you when wearing a collar.",
                        target.getDisplayName()
                ).withStyle(ChatFormatting.GREEN),
                false
        );
        return 1;
    }

    private static int executeUntrust(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        ServerPlayer target = EntityArgument.getPlayer(ctx, "player");
        LeashAttachment current = player.getData(LeashRegistry.LEASH_DATA);
        boolean wasLeashedByTarget = current.isHeldBy(target.getUUID());
        LeashAttachment updated = current.withConsent(current.consent().untrust(target.getUUID()));
        player.setData(LeashRegistry.LEASH_DATA, updated);

        if (wasLeashedByTarget && !updated.isLeashed()) {
            LeashTickHandler.onExternalDetach(player, current, true);
        }

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.untrust",
                        "Removed %s from your trusted leash list.",
                        target.getDisplayName()
                ).withStyle(ChatFormatting.YELLOW),
                false
        );
        return 1;
    }

    private static int executeRelease(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        boolean releasedSelf = LeashTickHandler.releaseEntityBySelf(player);
        int releasedHeld = releasedSelf ? 0 : LeashTickHandler.releaseAllHeldBy(player, true);

        if (releasedSelf) {
            ctx.getSource().sendSuccess(
                    () -> Component.translatableWithFallback(
                            "command.latexcraft.leash.released",
                            "You broke free from your leash."
                    ).withStyle(ChatFormatting.AQUA),
                    false
            );
            return 1;
        }
        if (releasedHeld > 0) {
            int count = releasedHeld;
            ctx.getSource().sendSuccess(
                    () -> Component.translatableWithFallback(
                            "command.latexcraft.leash.released_held",
                            "Released %s leashed target(s).",
                            count
                    ).withStyle(ChatFormatting.AQUA),
                    false
            );
            return 1;
        }

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.not_leashed",
                        "You are not currently leashed or holding any leashed targets."
                ).withStyle(ChatFormatting.GRAY),
                false
        );
        return 1;
    }

    private static int executeStatus(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        LeashAttachment data = player.getData(LeashRegistry.LEASH_DATA);
        LeashConsentData consent = data.consent();
        MinecraftServer server = ctx.getSource().getServer();

        String collarState;
        if (LatexCollarItem.isReinforcedCollar(player)) {
            collarState = "Reinforced Collar (" + String.format(Locale.ROOT, "%.1f", LatexCollarItem.resolveMaxLeashLength(player)) + "m)";
        } else if (LatexCollarItem.hasCollar(player)) {
            collarState = "Latex Collar (" + String.format(Locale.ROOT, "%.1f", LatexCollarItem.resolveMaxLeashLength(player)) + "m)";
        } else {
            collarState = "None";
        }

        List<String> trustedNames = new ArrayList<>();
        for (UUID uuid : consent.trustedUuids()) {
            ServerPlayer online = server.getPlayerList().getPlayer(uuid);
            trustedNames.add(online != null ? online.getName().getString() : uuid.toString().substring(0, 8));
        }
        String trustedDisplay = trustedNames.isEmpty() ? "none" : String.join(", ", trustedNames);

        String linkState;
        if (data.isHeldByEntity()) {
            UUID holderUuid = data.holderUuid().orElseThrow();
            Entity holder = player.level().getEntity(holderUuid);
            String holderName = holder != null ? holder.getName().getString() : holderUuid.toString().substring(0, 8);
            linkState = "Leashed by " + holderName;
        } else if (data.isTetheredToBlock()) {
            BlockPos pos = data.tetherPos().orElseThrow();
            linkState = "Tethered at (" + pos.getX() + ", " + pos.getY() + ", " + pos.getZ() + ")";
        } else {
            linkState = "Free";
        }

        String finalCollar = collarState;
        String finalTrusted = trustedDisplay;
        String finalLink = linkState;
        boolean allowAll = consent.allowAll();

        ctx.getSource().sendSuccess(
                () -> Component.translatableWithFallback(
                        "command.latexcraft.leash.status",
                        "Leash Status | Opt-in All: %s | Trusted: %s | Collar: %s | State: %s",
                        allowAll ? "ON" : "OFF",
                        finalTrusted,
                        finalCollar,
                        finalLink
                ).withStyle(ChatFormatting.LIGHT_PURPLE),
                false
        );
        return 1;
    }
}
