package com.oalgocraft.mind.companion.command;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.context.CommandContext;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionPathNavigator;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.ai.FbxModelCatalogReader;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.debug.CompanionDebugEngine;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.CompanionVoiceProsody;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.StringArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.RegisterCommandsEvent;

/**
 * Brigadier {@code /mind} (and {@code /ai} alias) command tree for AI companions,
 * optional Simple Voice Chat controls, FBX Outfit/GoGoLoco/Emote/FavOutfit/Radial controls,
 * and live co-op mod diagnostics.
 *
 * <p>Strictly MC 26.4 clean: uses {@link StringArgument} and permission checks without raw
 * requirement lambdas (verified by {@code SuggestionBox.fromFullTree}), and zero client-side
 * or optional mod imports.
 */
public final class CompanionCommands {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private CompanionCommands() {
    }

    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(CompanionCommands::onRegisterCommands);
        }
    }

    public static void onRegisterCommands(RegisterCommandsEvent event) {
        CommandDispatcher<CommandSourceStack> dispatcher = event.getDispatcher();
        dispatcher.register(buildRoot("mind"));
        dispatcher.register(buildRoot("ai"));
    }

    private static LiteralArgumentBuilder<CommandSourceStack> buildRoot(String rootName) {
        return Commands.literal(rootName)
                .then(Commands.literal("spawn")
                        .executes(ctx -> cmdSpawn(ctx, "Antigravity"))
                        .then(Commands.argument("preset", StringArgument.word())
                                .executes(ctx -> cmdSpawn(ctx, StringArgument.getString(ctx, "preset")))))
                .then(Commands.literal("dismiss")
                        .executes(ctx -> cmdDismiss(ctx, "all"))
                        .then(Commands.argument("target", StringArgument.greedyString())
                                .executes(ctx -> cmdDismiss(ctx, StringArgument.getString(ctx, "target")))))
                .then(Commands.literal("recover")
                        .executes(ctx -> cmdRecover(ctx, ""))
                        .then(Commands.argument("name", StringArgument.greedyString())
                                .executes(ctx -> cmdRecover(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("list").executes(CompanionCommands::cmdList))
                .then(Commands.literal("tp")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdTp(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("follow")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdFollow(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("stay")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdStay(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("guard")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdGuard(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("order")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("text", StringArgument.greedyString())
                                        .executes(ctx -> cmdOrder(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "text")
                                        )))))
                .then(Commands.literal("mode")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("aiMode", StringArgument.word())
                                        .executes(ctx -> cmdMode(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "aiMode")
                                        )))))
                .then(Commands.literal("say")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("text", StringArgument.greedyString())
                                        .executes(ctx -> cmdSay(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "text")
                                        )))))
                .then(Commands.literal("avatar")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("model", StringArgument.greedyString())
                                        .executes(ctx -> cmdAvatar(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "model")
                                        )))))
                .then(Commands.literal("outfit")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("args", StringArgument.greedyString())
                                        .executes(ctx -> cmdOutfit(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "args")
                                        )))))
                .then(Commands.literal("outfitset")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("preset", StringArgument.greedyString())
                                        .executes(ctx -> cmdOutfitSet(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "preset")
                                        )))))
                .then(Commands.literal("toggles")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdToggles(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("resetoutfit")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdResetOutfit(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("pose")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("pose", StringArgument.word())
                                        .executes(ctx -> cmdPose(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "pose")
                                        )))))
                .then(Commands.literal("gogoloco")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("pose", StringArgument.word())
                                        .executes(ctx -> cmdGoGoLoco(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "pose"),
                                                null,
                                                null,
                                                null
                                        ))
                                        .then(Commands.argument("height", StringArgument.word())
                                                .executes(ctx -> cmdGoGoLoco(
                                                        ctx,
                                                        StringArgument.getString(ctx, "name"),
                                                        StringArgument.getString(ctx, "pose"),
                                                        StringArgument.getString(ctx, "height"),
                                                        null,
                                                        null
                                                ))
                                                .then(Commands.argument("lock", StringArgument.word())
                                                        .executes(ctx -> cmdGoGoLoco(
                                                                ctx,
                                                                StringArgument.getString(ctx, "name"),
                                                                StringArgument.getString(ctx, "pose"),
                                                                StringArgument.getString(ctx, "height"),
                                                                StringArgument.getString(ctx, "lock"),
                                                                null
                                                        ))
                                                        .then(Commands.argument("autoStand", StringArgument.word())
                                                                .executes(ctx -> cmdGoGoLoco(
                                                                        ctx,
                                                                        StringArgument.getString(ctx, "name"),
                                                                        StringArgument.getString(ctx, "pose"),
                                                                        StringArgument.getString(ctx, "height"),
                                                                        StringArgument.getString(ctx, "lock"),
                                                                        StringArgument.getString(ctx, "autoStand")
                                                                ))))))))
                .then(Commands.literal("emote")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("expression", StringArgument.greedyString())
                                        .executes(ctx -> cmdEmote(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "expression")
                                        )))))
                .then(Commands.literal("autoemote")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("state", StringArgument.word())
                                        .executes(ctx -> cmdAutoEmote(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "state"),
                                                null
                                        ))
                                        .then(Commands.argument("idleState", StringArgument.word())
                                                .executes(ctx -> cmdAutoEmote(
                                                        ctx,
                                                        StringArgument.getString(ctx, "name"),
                                                        StringArgument.getString(ctx, "state"),
                                                        StringArgument.getString(ctx, "idleState")
                                                ))))))
                .then(Commands.literal("favoutfit")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("action", StringArgument.word())
                                        .executes(ctx -> cmdFavOutfit(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "action"),
                                                null
                                        ))
                                        .then(Commands.argument("slot", StringArgument.word())
                                                .executes(ctx -> cmdFavOutfit(
                                                        ctx,
                                                        StringArgument.getString(ctx, "name"),
                                                        StringArgument.getString(ctx, "action"),
                                                        StringArgument.getString(ctx, "slot")
                                                ))))))
                .then(Commands.literal("radial")
                        .then(Commands.argument("name", StringArgument.word())
                                .executes(ctx -> cmdRadial(ctx, StringArgument.getString(ctx, "name")))))
                .then(Commands.literal("voice")
                        .then(Commands.literal("status").executes(CompanionCommands::cmdVoiceStatus))
                        .then(Commands.literal("listen")
                                .then(Commands.argument("state", StringArgument.word())
                                        .executes(ctx -> cmdVoiceListen(ctx, StringArgument.getString(ctx, "state")))))
                        .then(Commands.literal("mute").executes(ctx -> cmdVoiceMute(ctx, true)))
                        .then(Commands.literal("unmute").executes(ctx -> cmdVoiceMute(ctx, false)))
                        .then(Commands.literal("stop").executes(CompanionCommands::cmdVoiceStop))
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.literal("status")
                                        .executes(ctx -> cmdVoiceCompanionStatus(ctx, StringArgument.getString(ctx, "name"))))
                                .then(Commands.literal("test")
                                        .executes(ctx -> cmdVoiceCompanionTest(ctx, StringArgument.getString(ctx, "name"), CompanionVoiceProsody.EMOTION_NEUTRAL))
                                        .then(Commands.argument("emotion", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionTest(
                                                        ctx,
                                                        StringArgument.getString(ctx, "name"),
                                                        StringArgument.getString(ctx, "emotion")
                                                ))))
                                .then(Commands.literal("stop")
                                        .executes(ctx -> cmdVoiceCompanionStop(ctx, StringArgument.getString(ctx, "name"))))
                                .then(Commands.literal("lang")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "lang", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("speed")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "speed", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("pitch")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "pitch", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("volume")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "volume", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("style")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "style", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("id")
                                        .then(Commands.argument("value", StringArgument.greedyString())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "id", StringArgument.getString(ctx, "value")))))
                                .then(Commands.literal("bargein")
                                        .then(Commands.argument("value", StringArgument.word())
                                                .executes(ctx -> cmdVoiceCompanionField(ctx, StringArgument.getString(ctx, "name"), "bargein", StringArgument.getString(ctx, "value")))))))
                .then(Commands.literal("debug")
                        .then(Commands.literal("inspect").executes(CompanionCommands::cmdDebugInspect))
                        .then(Commands.literal("area").executes(CompanionCommands::cmdDebugArea))
                        .then(Commands.literal("perf").executes(CompanionCommands::cmdDebugPerf))
                        .then(Commands.literal("test_block")
                                .then(Commands.argument("blockId", StringArgument.greedyString())
                                        .executes(ctx -> cmdDebugTestBlock(ctx, StringArgument.getString(ctx, "blockId")))))
                        .then(Commands.literal("test_item")
                                .then(Commands.argument("itemId", StringArgument.greedyString())
                                        .executes(ctx -> cmdDebugTestItem(ctx, StringArgument.getString(ctx, "itemId")))))
                        .then(Commands.literal("test_recipe")
                                .then(Commands.argument("output", StringArgument.greedyString())
                                        .executes(ctx -> cmdDebugTestRecipe(ctx, StringArgument.getString(ctx, "output")))))
                        .then(Commands.literal("test_entity")
                                .then(Commands.argument("entityTypeId", StringArgument.greedyString())
                                        .executes(ctx -> cmdDebugTestEntity(ctx, StringArgument.getString(ctx, "entityTypeId")))))
                        .then(Commands.literal("audit_mod")
                                .then(Commands.argument("modId", StringArgument.word())
                                        .executes(ctx -> cmdDebugAuditMod(ctx, StringArgument.getString(ctx, "modId"))))))
                .then(Commands.literal("hub").executes(CompanionCommands::cmdHub));
    }

    private static boolean requireAuthorized(CommandSourceStack src) {
        ServerPlayer player = src.getPlayer();
        if (player == null || CompanionManager.isAuthorizedForAi(player)) {
            return true;
        }
        src.sendFailure(Component.literal("[AI] Only server OPs can use OalgoMind."));
        return false;
    }

    private static boolean isOpOrSingleplayer(CommandSourceStack src) {
        MinecraftServer server = src.getServer();
        if (server != null && server.isSingleplayer()) {
            return true;
        }
        return src.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
    }

    private static int cmdSpawn(CommandContext<CommandSourceStack> ctx, String presetArg) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[OalgoMind] /mind spawn requires a player"));
            return 0;
        }
        MinecraftServer server = src.getServer();
        CompanionManager manager = CompanionManager.get(server);
        CompanionProfile base = CompanionProfile.findPreset(presetArg)
                .orElseGet(() -> CompanionProfile.defaultPreset().withName(presetArg));
        CompanionProfile profile = base.withOwner(player.getUUID(), player.getName().getString());
        Vec3 pos = player.position().add(player.getLookAngle().normalize().scale(2.0));
        try {
            OalgoCompanionEntity spawned = manager.spawn((ServerLevel) player.level(), player, profile, pos);
            CompanionNetworking.markRosterDirty();
            CompanionNetworking.pushRosterToPlayer(player);
            src.sendSuccess(() -> Component.literal("[AI] Summoned " + spawned.getCompanionName()
                    + " (" + spawned.getRole() + ", mode=" + spawned.getAiMode() + ")"), false);
            return 1;
        } catch (Throwable t) {
            src.sendFailure(Component.literal("[AI] Spawn failed: " + t.getMessage()));
            return 0;
        }
    }

    private static int cmdDismiss(CommandContext<CommandSourceStack> ctx, String target) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        CompanionManager manager = CompanionManager.get(src.getServer());
        int count = manager.dismissByName(player, target);
        if (player != null) {
            CompanionNetworking.pushRosterToPlayer(player);
        }
        int finalCount = count;
        src.sendSuccess(() -> Component.literal("[AI] Dismissed " + finalCount + " companion(s)."), false);
        return finalCount > 0 ? 1 : 0;
    }

    private static int cmdList(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        boolean all = player == null || CompanionManager.isOp(player);
        List<OalgoCompanionEntity> list = CompanionManager.get(src.getServer()).list(player, all);
        if (list.isEmpty()) {
            src.sendSuccess(() -> Component.literal("[AI] No active companions."), false);
            return 1;
        }
        StringBuilder sb = new StringBuilder("[AI] Companions (" + list.size() + "): ");
        for (int i = 0; i < list.size(); i++) {
            OalgoCompanionEntity c = list.get(i);
            if (i > 0) {
                sb.append(" | ");
            }
            sb.append(c.getCompanionName())
                    .append(" [").append(c.getRole()).append(", ").append(c.getAiMode())
                    .append(", HP=").append(Math.round(c.getHealth()))
                    .append(", ").append(c.getActiveTask()).append("]");
        }
        String text = sb.toString();
        src.sendSuccess(() -> Component.literal(text), false);
        return 1;
    }

    private static Optional<OalgoCompanionEntity> resolveOwned(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        ServerPlayer player = src.getPlayer();
        Optional<OalgoCompanionEntity> opt = CompanionManager.get(src.getServer()).find(player, name);
        if (opt.isEmpty()) {
            src.sendFailure(Component.literal("[AI] Companion not found or not owned: " + name));
        }
        return opt;
    }

    private static int cmdRecover(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        ServerLevel targetLevel = player != null && player.level() instanceof ServerLevel sl ? sl : null;
        Vec3 targetPos = (player != null && targetLevel != null)
                ? CompanionPathNavigator.findSafeLandingPos(targetLevel, player.blockPosition())
                : null;
        Optional<OalgoCompanionEntity> recovered = CompanionManager.get(src.getServer())
                .recallOrRestore(src.getServer(), player, name, targetLevel, targetPos);
        if (recovered.isEmpty()) {
            src.sendFailure(Component.literal(
                    "[AI] Unable to recover companion (not found, chunk entities still loading, or currently carried)"));
            return 0;
        }
        OalgoCompanionEntity c = recovered.get();
        if (player != null) {
            CompanionNetworking.pushRosterToPlayer(player);
        } else {
            CompanionNetworking.markRosterDirty();
        }
        src.sendSuccess(() -> Component.literal("[AI] Recovered " + c.getCompanionName()
                + " (" + c.getInventory().totalNonEmptySlotCount() + " inventory slots)"), false);
        return 1;
    }

    private static int cmdTp(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[AI] /mind tp requires a player"));
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        boolean ok = CompanionManager.get(src.getServer()).teleport(c, (ServerLevel) player.level(), player.position());
        CompanionNetworking.pushRosterToPlayer(player);
        src.sendSuccess(() -> Component.literal("[AI] Teleported " + c.getCompanionName() + ": " + ok), false);
        return ok ? 1 : 0;
    }

    private static int cmdFollow(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[AI] /mind follow requires a player"));
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        JsonObject res = CompanionActionExecutor.follow(opt.get(), player, 2.5, 6.0);
        CompanionNetworking.pushRosterToPlayer(player);
        return replyJsonResult(src, res);
    }

    private static int cmdStay(CommandContext<CommandSourceStack> ctx, String name) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        JsonObject res = CompanionActionExecutor.stay(opt.get());
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        return replyJsonResult(ctx.getSource(), res);
    }

    private static int cmdGuard(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[AI] /mind guard requires a player"));
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        JsonObject res = CompanionActionExecutor.guard(opt.get(), player, 12.0);
        CompanionNetworking.pushRosterToPlayer(player);
        return replyJsonResult(src, res);
    }

    private static int cmdOrder(CommandContext<CommandSourceStack> ctx, String name, String text) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        JsonObject res = CompanionChatRouter.handleOrder(opt.get(), player, text);
        if (player != null) {
            CompanionNetworking.pushRosterToPlayer(player);
        }
        return replyJsonResult(src, res);
    }

    private static int cmdMode(CommandContext<CommandSourceStack> ctx, String name, String aiMode) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        String norm = CompanionProfile.normalizeAiMode(aiMode);
        OalgoCompanionEntity c = opt.get();
        c.setAiMode(norm);
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        ctx.getSource().sendSuccess(() -> Component.literal(
                "[AI] " + c.getCompanionName() + " mode -> " + norm), false);
        return 1;
    }

    private static int cmdSay(CommandContext<CommandSourceStack> ctx, String name, String text) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        CompanionChatRouter.notifyExternalReply(c.getUUID());
        c.sayToNearby(text);
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        return 1;
    }

    // -------------------------------------------------------------------------
    // Pure-Java Command Argument Parsers (unit-testable without MC bootstrap)
    // -------------------------------------------------------------------------

    /** Parsed representation of {@code /mind outfit <name> <togglePath> <on|off|value>} or {@code reset}. */
    public record OutfitCommandArgs(boolean reset, String togglePath, float value) {
    }

    /**
     * Pure-Java parser for {@code /mind outfit <name> <togglePath> <on|off|value>} arguments.
     * Supports unquoted paths with slashes ({@code Outfit/Suit on}), quoted paths with spaces
     * ({@code "Outfit/Head Mask" off}), numeric slider values ({@code Hair/Length 0.75}), and
     * {@code reset}/{@code clear}.
     */
    public static Optional<OutfitCommandArgs> parseOutfitCommandArgs(String raw) {
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        String trimmed = raw.trim();
        if ("reset".equalsIgnoreCase(trimmed) || "clear".equalsIgnoreCase(trimmed)) {
            return Optional.of(new OutfitCommandArgs(true, "", 0.0f));
        }
        int lastSpace = trimmed.lastIndexOf(' ');
        if (lastSpace <= 0 || lastSpace >= trimmed.length() - 1) {
            return Optional.empty();
        }
        String pathPart = trimmed.substring(0, lastSpace).trim();
        String valPart = trimmed.substring(lastSpace + 1).trim();
        if (pathPart.length() >= 2
                && ((pathPart.startsWith("\"") && pathPart.endsWith("\""))
                || (pathPart.startsWith("'") && pathPart.endsWith("'")))) {
            pathPart = pathPart.substring(1, pathPart.length() - 1).trim();
        }
        String safePath = CompanionProfile.sanitizeMenuPath(pathPart);
        Optional<Float> parsedVal = CompanionProfile.parseOutfitValue(valPart);
        if (safePath.isEmpty() || parsedVal.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(new OutfitCommandArgs(false, safePath, parsedVal.get()));
    }

    /**
     * Parsed representation of {@code /mind gogoloco <name> <pose> [height] [lock] [autoStand]}.
     */
    public record GoGoLocoCommandArgs(
            boolean reset,
            boolean status,
            String pose,
            Float heightOffset,
            Boolean poseLock,
            Boolean autoStand
    ) {
    }

    /**
     * Pure-Java parser for {@code /mind gogoloco <name> <pose> [height] [lock] [autoStand]}.
     */
    public static Optional<GoGoLocoCommandArgs> parseGoGoLocoCommandArgs(
            String poseArg,
            String heightArg,
            String lockArg,
            String autoStandArg
    ) {
        if (poseArg == null || poseArg.isBlank()) {
            return Optional.empty();
        }
        String poseTrim = poseArg.trim();
        String poseLower = poseTrim.toLowerCase(Locale.ROOT);
        if ("status".equals(poseLower) && heightArg == null && lockArg == null && autoStandArg == null) {
            return Optional.of(new GoGoLocoCommandArgs(false, true, "", null, null, null));
        }
        if ("reset".equals(poseLower) && heightArg == null && lockArg == null && autoStandArg == null) {
            return Optional.of(new GoGoLocoCommandArgs(
                    true,
                    false,
                    "",
                    CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET,
                    CompanionProfile.DEFAULT_GOGOLOCO_POSE_LOCK,
                    CompanionProfile.DEFAULT_GOGOLOCO_AUTO_STAND
            ));
        }

        String normPose = "keep".equals(poseLower) || "_".equals(poseLower)
                ? null
                : CompanionProfile.normalizeFbxPose(poseTrim);

        Float height = null;
        if (heightArg != null && !heightArg.isBlank() && !"_".equals(heightArg.trim())
                && !"keep".equalsIgnoreCase(heightArg.trim())) {
            try {
                float parsed = Float.parseFloat(heightArg.trim());
                if (!Float.isFinite(parsed)) {
                    return Optional.empty();
                }
                height = CompanionProfile.clampGoGoLocoHeightOffset(parsed);
            } catch (NumberFormatException ignored) {
                return Optional.empty();
            }
        }

        Boolean lock = null;
        if (lockArg != null && !lockArg.isBlank() && !"_".equals(lockArg.trim())
                && !"keep".equalsIgnoreCase(lockArg.trim())) {
            Optional<Boolean> parsedLock = parseBoolToken(lockArg);
            if (parsedLock.isEmpty()) {
                return Optional.empty();
            }
            lock = parsedLock.get();
        }

        Boolean autoStand = null;
        if (autoStandArg != null && !autoStandArg.isBlank() && !"_".equals(autoStandArg.trim())
                && !"keep".equalsIgnoreCase(autoStandArg.trim())) {
            Optional<Boolean> parsedAuto = parseBoolToken(autoStandArg);
            if (parsedAuto.isEmpty()) {
                return Optional.empty();
            }
            autoStand = parsedAuto.get();
        }

        return Optional.of(new GoGoLocoCommandArgs(false, false, normPose, height, lock, autoStand));
    }

    /** Parsed representation of {@code /mind emote <name> <expression|clear>}. */
    public record EmoteCommandArgs(boolean clear, String expressionQuery) {
    }

    /**
     * Pure-Java parser for {@code /mind emote <name> <expression|clear>}.
     */
    public static Optional<EmoteCommandArgs> parseEmoteCommandArgs(String raw) {
        String clean = stripQuotes(raw);
        if (clean.isBlank()) {
            return Optional.empty();
        }
        String lower = clean.toLowerCase(Locale.ROOT);
        if ("clear".equals(lower) || "none".equals(lower) || "off".equals(lower)
                || "reset".equals(lower) || "neutral".equals(lower)) {
            return Optional.of(new EmoteCommandArgs(true, ""));
        }
        return Optional.of(new EmoteCommandArgs(false, clean));
    }

    /** Parsed representation of {@code /mind autoemote <name> <on|off|status> [idleOn|idleOff]}. */
    public record AutoEmoteCommandArgs(boolean status, Boolean autoEmotes, Boolean autoIdlePose) {
    }

    /**
     * Pure-Java parser for {@code /mind autoemote <name> <on|off|status> [idleOn|idleOff]}.
     */
    public static Optional<AutoEmoteCommandArgs> parseAutoEmoteCommandArgs(String stateArg, String idleArg) {
        if (stateArg == null || stateArg.isBlank()) {
            return Optional.empty();
        }
        String stateTrim = stateArg.trim().toLowerCase(Locale.ROOT);
        if ("status".equals(stateTrim) && (idleArg == null || idleArg.isBlank())) {
            return Optional.of(new AutoEmoteCommandArgs(true, null, null));
        }

        Boolean autoEmotes;
        if ("keep".equals(stateTrim) || "_".equals(stateTrim)) {
            autoEmotes = null;
        } else {
            Optional<Boolean> parsedState = parseBoolToken(stateTrim);
            if (parsedState.isEmpty()) {
                return Optional.empty();
            }
            autoEmotes = parsedState.get();
        }

        Boolean autoIdlePose = null;
        if (idleArg != null && !idleArg.isBlank() && !"_".equals(idleArg.trim())
                && !"keep".equalsIgnoreCase(idleArg.trim())) {
            Optional<Boolean> parsedIdle = parseIdleToggleToken(idleArg);
            if (parsedIdle.isEmpty()) {
                return Optional.empty();
            }
            autoIdlePose = parsedIdle.get();
        }

        if (autoEmotes == null && autoIdlePose == null) {
            return Optional.empty();
        }
        return Optional.of(new AutoEmoteCommandArgs(false, autoEmotes, autoIdlePose));
    }

    /** Parsed representation of {@code /mind favoutfit <name> save|apply|list|delete [slot]}. */
    public record FavOutfitCommandArgs(String action, String slot) {
    }

    /**
     * Pure-Java parser for {@code /mind favoutfit <name> save|apply|list [slot]}.
     */
    public static Optional<FavOutfitCommandArgs> parseFavOutfitCommandArgs(String actionArg, String slotArg) {
        if (actionArg == null || actionArg.isBlank()) {
            return Optional.empty();
        }
        String act = actionArg.trim().toLowerCase(Locale.ROOT);
        String canonicalAction = switch (act) {
            case "save", "store" -> "save";
            case "apply", "wear", "load" -> "apply";
            case "list", "ls" -> "list";
            case "delete", "remove", "rm", "del" -> "delete";
            default -> "";
        };
        if (canonicalAction.isEmpty()) {
            return Optional.empty();
        }
        if ("list".equals(canonicalAction)) {
            return Optional.of(new FavOutfitCommandArgs("list", ""));
        }
        if (slotArg == null || slotArg.isBlank()) {
            return Optional.of(new FavOutfitCommandArgs(canonicalAction, CompanionProfile.DEFAULT_FAVORITE_SLOT));
        }
        String normSlot = CompanionProfile.normalizeFavoriteSlot(slotArg);
        if (normSlot.isEmpty()) {
            return Optional.empty();
        }
        return Optional.of(new FavOutfitCommandArgs(canonicalAction, normSlot));
    }

    /**
     * Pure-Java parser for {@code /mind voice <name> lang|speed|pitch|volume|style|id|bargein <value>}.
     * Returns {@link Optional#empty()} when the field name or value token is invalid.
     */
    public static Optional<CompanionProfile.VoiceProfile> parseVoiceProfileFieldUpdate(
            CompanionProfile.VoiceProfile current,
            String field,
            String rawValue
    ) {
        if (field == null || field.isBlank() || rawValue == null || rawValue.isBlank()) {
            return Optional.empty();
        }
        CompanionProfile.VoiceProfile base = current != null ? current : CompanionProfile.VoiceProfile.DEFAULT;
        String key = field.trim().toLowerCase(Locale.ROOT);
        String val = stripQuotes(rawValue);
        if (val.isEmpty()) {
            return Optional.empty();
        }
        return switch (key) {
            case "lang", "language" -> Optional.of(base.withVoiceLang(val));
            case "speed", "rate" -> parseFiniteFloat(val).map(base::withVoiceSpeed);
            case "pitch" -> parseFiniteFloat(val).map(base::withVoicePitch);
            case "volume", "vol" -> parseFiniteFloat(val).map(base::withVoiceVolume);
            case "style" -> Optional.of(base.withVoiceStyle(val));
            case "id", "voiceid", "voice" -> Optional.of(base.withVoiceId(val));
            case "bargein", "barge_in", "barge-in" -> parseBoolToken(val).map(base::withBargeInEnabled);
            default -> Optional.empty();
        };
    }

    private static Optional<Float> parseFiniteFloat(String raw) {
        try {
            float parsed = Float.parseFloat(raw.trim());
            return Float.isFinite(parsed) ? Optional.of(parsed) : Optional.empty();
        } catch (NumberFormatException ignored) {
            return Optional.empty();
        }
    }

    private static Optional<Boolean> parseIdleToggleToken(String raw) {
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if ("idleon".equals(lower) || "idle_on".equals(lower) || "idle-on".equals(lower)) {
            return Optional.of(true);
        }
        if ("idleoff".equals(lower) || "idle_off".equals(lower) || "idle-off".equals(lower)) {
            return Optional.of(false);
        }
        return parseBoolToken(lower);
    }

    private static Optional<Boolean> parseBoolToken(String raw) {
        if (raw == null || raw.isBlank()) {
            return Optional.empty();
        }
        String lower = raw.trim().toLowerCase(Locale.ROOT);
        if ("true".equals(lower) || "on".equals(lower) || "yes".equals(lower)
                || "1".equals(lower) || "lock".equals(lower) || "locked".equals(lower)) {
            return Optional.of(true);
        }
        if ("false".equals(lower) || "off".equals(lower) || "no".equals(lower)
                || "0".equals(lower) || "unlock".equals(lower) || "unlocked".equals(lower)) {
            return Optional.of(false);
        }
        return Optional.empty();
    }

    private static String stripQuotes(String raw) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if (trimmed.length() >= 2
                && ((trimmed.startsWith("\"") && trimmed.endsWith("\""))
                || (trimmed.startsWith("'") && trimmed.endsWith("'")))) {
            return trimmed.substring(1, trimmed.length() - 1).trim();
        }
        return trimmed;
    }

    // -------------------------------------------------------------------------
    // Avatar, Outfit, GoGoLoco, Emote, Auto-Emote, Favorite Outfit & Radial Handlers
    // -------------------------------------------------------------------------

    private static int cmdAvatar(CommandContext<CommandSourceStack> ctx, String name, String modelArg) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        String raw = stripQuotes(modelArg);
        String norm = CompanionProfile.normalizeFbxModel(raw);
        OalgoCompanionEntity c = opt.get();
        c.setFbxModel(norm);
        CompanionNetworking.markRosterDirty();
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        String display = (norm.isEmpty() || CompanionProfile.FBX_MODEL_NONE.equals(norm)) ? "none (PNG)" : norm;
        ctx.getSource().sendSuccess(() -> Component.literal(
                "[AI] " + c.getCompanionName() + " avatar -> " + display), false);
        return 1;
    }

    private static int cmdOutfit(CommandContext<CommandSourceStack> ctx, String name, String rawArgs) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        Optional<OutfitCommandArgs> parsedOpt = parseOutfitCommandArgs(rawArgs);
        if (parsedOpt.isEmpty()) {
            ctx.getSource().sendFailure(Component.literal(
                    "[AI] Usage: /mind outfit <name> <togglePath> <on|off|0..1> (or reset)"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        OutfitCommandArgs parsed = parsedOpt.get();
        if (parsed.reset()) {
            return dispatchResetOutfit(ctx.getSource(), c);
        }
        c.setFbxMenuValue(parsed.togglePath(), parsed.value());
        CompanionNetworking.markRosterDirty();
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        String msg = "[AI] " + c.getCompanionName() + " outfit " + parsed.togglePath() + " -> " + parsed.value();
        ctx.getSource().sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdOutfitSet(CommandContext<CommandSourceStack> ctx, String name, String presetArg) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        String cleanPreset = stripQuotes(presetArg);
        if (cleanPreset.isBlank()) {
            src.sendFailure(Component.literal("[AI] Usage: /mind outfitset <name> <preset>"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        JsonObject req = new JsonObject();
        req.addProperty("action", "companion.apply_outfit_set");
        req.addProperty("name", c.getCompanionName());
        req.addProperty("uuid", c.getStringUUID());
        req.addProperty("preset", cleanPreset);

        ServerPlayer player = src.getPlayer();
        JsonObject res = player != null
                ? CompanionRpcHandler.handleServerAction(player, req)
                : CompanionRpcHandler.dispatchRpc("companion.apply_outfit_set", req);
        CompanionNetworking.markRosterDirty();
        if (player != null) {
            CompanionNetworking.pushRosterToPlayer(player);
        }
        return replyJsonResult(src, res);
    }

    private static int cmdToggles(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        Map<String, Float> overrides = c.getFbxMenuOverrides();
        CompanionProfile.GoGoLocoState gogo = c.getFbxGoGoLocoState();
        String model = c.getFbxModel().isEmpty() ? "(default)" : c.getFbxModel();
        String pose = c.getFbxPose().isEmpty() ? "stand" : c.getFbxPose();

        StringBuilder sb = new StringBuilder();
        sb.append("[AI] ").append(c.getCompanionName())
                .append(" | model=").append(model)
                .append(" | pose=").append(pose)
                .append(String.format(Locale.ROOT, " | H=%+.2f lock=%s autoStand=%s",
                        gogo.heightOffset(), gogo.poseLock(), gogo.autoStand()));
        if (overrides.isEmpty()) {
            sb.append(" | overrides=(none/defaults)");
        } else {
            sb.append(" | overrides(").append(overrides.size()).append("): ");
            int shown = 0;
            for (Map.Entry<String, Float> entry : overrides.entrySet()) {
                if (shown > 0) {
                    sb.append(", ");
                }
                if (shown >= 12) {
                    sb.append("...(+").append(overrides.size() - shown).append(" more)");
                    break;
                }
                sb.append(entry.getKey()).append("=").append(entry.getValue());
                shown++;
            }
        }
        String text = sb.toString();
        src.sendSuccess(() -> Component.literal(text), false);
        return 1;
    }

    private static int cmdResetOutfit(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        return dispatchResetOutfit(src, opt.get());
    }

    private static int dispatchResetOutfit(CommandSourceStack src, OalgoCompanionEntity c) {
        JsonObject req = new JsonObject();
        req.addProperty("action", "companion.reset_outfit");
        req.addProperty("name", c.getCompanionName());
        req.addProperty("uuid", c.getStringUUID());
        ServerPlayer player = src.getPlayer();
        JsonObject res = player != null
                ? CompanionRpcHandler.handleServerAction(player, req)
                : CompanionRpcHandler.dispatchRpc("companion.reset_outfit", req);
        CompanionNetworking.markRosterDirty();
        if (player != null) {
            CompanionNetworking.pushRosterToPlayer(player);
        }
        return replyJsonResult(src, res);
    }

    private static int cmdPose(CommandContext<CommandSourceStack> ctx, String name, String poseArg) {
        if (!requireAuthorized(ctx.getSource())) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        String norm = CompanionProfile.normalizeFbxPose(poseArg);
        OalgoCompanionEntity c = opt.get();
        c.setFbxPose(norm);
        CompanionNetworking.markRosterDirty();
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        String display = norm.isEmpty() ? "stand (none)" : norm;
        ctx.getSource().sendSuccess(() -> Component.literal(
                "[AI] " + c.getCompanionName() + " pose -> " + display), false);
        return 1;
    }

    private static int cmdGoGoLoco(
            CommandContext<CommandSourceStack> ctx,
            String name,
            String poseArg,
            String heightArg,
            String lockArg,
            String autoStandArg
    ) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        Optional<GoGoLocoCommandArgs> parsedOpt = parseGoGoLocoCommandArgs(poseArg, heightArg, lockArg, autoStandArg);
        if (parsedOpt.isEmpty()) {
            src.sendFailure(Component.literal(
                    "[AI] Usage: /mind gogoloco <name> <pose|reset|status> [height -1.0..1.5] [lock true|false] [autoStand true|false]"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        GoGoLocoCommandArgs parsed = parsedOpt.get();
        if (parsed.status()) {
            CompanionProfile.GoGoLocoState cur = c.getFbxGoGoLocoState();
            String poseLabel = c.getFbxPose().isEmpty() ? "stand" : c.getFbxPose();
            String statusMsg = String.format(
                    Locale.ROOT,
                    "[AI] %s GoGoLoco: pose=%s, height=%+.2f, lock=%s, autoStand=%s",
                    c.getCompanionName(), poseLabel, cur.heightOffset(), cur.poseLock(), cur.autoStand()
            );
            src.sendSuccess(() -> Component.literal(statusMsg), false);
            return 1;
        }

        if (parsed.reset()) {
            c.setFbxGoGoLoco("", CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET,
                    CompanionProfile.DEFAULT_GOGOLOCO_POSE_LOCK, CompanionProfile.DEFAULT_GOGOLOCO_AUTO_STAND);
        } else {
            c.setFbxGoGoLoco(parsed.pose(), parsed.heightOffset(), parsed.poseLock(), parsed.autoStand());
        }
        CompanionNetworking.markRosterDirty();
        if (src.getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(src.getPlayer());
        }
        CompanionProfile.GoGoLocoState updated = c.getFbxGoGoLocoState();
        String poseLabel = c.getFbxPose().isEmpty() ? "stand" : c.getFbxPose();
        String msg = String.format(
                Locale.ROOT,
                "[AI] %s GoGoLoco -> pose=%s, height=%+.2f, lock=%s, autoStand=%s",
                c.getCompanionName(), poseLabel, updated.heightOffset(), updated.poseLock(), updated.autoStand()
        );
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdEmote(CommandContext<CommandSourceStack> ctx, String name, String expressionArg) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        Optional<EmoteCommandArgs> parsedOpt = parseEmoteCommandArgs(expressionArg);
        if (parsedOpt.isEmpty()) {
            src.sendFailure(Component.literal("[AI] Usage: /mind emote <name> <expression|clear>"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        EmoteCommandArgs parsed = parsedOpt.get();
        if (parsed.clear()) {
            // Clear all active expression toggles from catalog (and notify auto-emote controller via setExpression).
            String modelKey = CompanionAvatarBrainExecutor.resolveEffectiveModel(c);
            if (!modelKey.isEmpty()) {
                FbxModelCatalogReader.ModelCatalog catalog = FbxModelCatalogReader.loadCatalog(modelKey);
                Map<String, Float> clears = new LinkedHashMap<>();
                for (FbxModelCatalogReader.CatalogItem expr : catalog.expressions()) {
                    clears.put(expr.path(), 0.0f);
                }
                if (!clears.isEmpty()) {
                    c.setFbxMenuOverridesBatch(clears);
                }
            }
            // Delegate clear notification to CompanionAvatarBrainExecutor (which notifies CompanionAutoEmoteController).
            CompanionAvatarBrainExecutor.setExpression(c, "clear", false);
            CompanionNetworking.markRosterDirty();
            if (src.getPlayer() != null) {
                CompanionNetworking.pushRosterToPlayer(src.getPlayer());
            }
            src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.emote.cleared",
                    c.getCompanionName()), false);
            return 1;
        }

        JsonObject res = CompanionAvatarBrainExecutor.setExpression(c, parsed.expressionQuery(), true);
        CompanionNetworking.markRosterDirty();
        if (src.getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(src.getPlayer());
        }
        return replyJsonResult(src, res);
    }

    private static int cmdAutoEmote(
            CommandContext<CommandSourceStack> ctx,
            String name,
            String stateArg,
            String idleArg
    ) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        Optional<AutoEmoteCommandArgs> parsedOpt = parseAutoEmoteCommandArgs(stateArg, idleArg);
        if (parsedOpt.isEmpty()) {
            src.sendFailure(Component.literal(
                    "[AI] Usage: /mind autoemote <name> <on|off|status> [idleOn|idleOff]"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        AutoEmoteCommandArgs parsed = parsedOpt.get();
        if (parsed.status()) {
            src.sendSuccess(() -> Component.translatable(
                    "msg.oalgomind.cmd.autoemote.status",
                    c.getCompanionName(),
                    c.isAutoEmotes() ? "ON" : "OFF",
                    c.isAutoIdlePose() ? "ON" : "OFF",
                    String.valueOf(c.getIdleDelaySec())
            ), false);
            return 1;
        }
        if (parsed.autoEmotes() != null) {
            c.setAutoEmotes(parsed.autoEmotes());
        }
        if (parsed.autoIdlePose() != null) {
            c.setAutoIdlePose(parsed.autoIdlePose());
        }
        CompanionNetworking.markRosterDirty();
        if (src.getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(src.getPlayer());
        }
        src.sendSuccess(() -> Component.translatable(
                "msg.oalgomind.cmd.autoemote.updated",
                c.getCompanionName(),
                c.isAutoEmotes() ? "ON" : "OFF",
                c.isAutoIdlePose() ? "ON" : "OFF"
        ), false);
        return 1;
    }

    private static int cmdFavOutfit(
            CommandContext<CommandSourceStack> ctx,
            String name,
            String actionArg,
            String slotArg
    ) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        Optional<FavOutfitCommandArgs> parsedOpt = parseFavOutfitCommandArgs(actionArg, slotArg);
        if (parsedOpt.isEmpty()) {
            src.sendFailure(Component.literal(
                    "[AI] Usage: /mind favoutfit <name> save|apply|list|delete [slot]"));
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        FavOutfitCommandArgs parsed = parsedOpt.get();
        switch (parsed.action()) {
            case "list" -> {
                Map<String, String> favs = c.getFavoriteOutfits();
                if (favs.isEmpty()) {
                    src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.favoutfit.empty",
                            c.getCompanionName()), false);
                    return 1;
                }
                String slots = String.join(", ", favs.keySet());
                src.sendSuccess(() -> Component.literal(
                        "[AI] " + c.getCompanionName() + " favorite outfits (" + favs.size() + "): " + slots), false);
                return 1;
            }
            case "save" -> {
                String modelKey = CompanionAvatarBrainExecutor.resolveEffectiveModel(c);
                String activeSet = "";
                if (!modelKey.isEmpty()) {
                    activeSet = FbxModelCatalogReader.loadCatalog(modelKey)
                            .detectActiveOutfitSet(c.getFbxMenuOverrides())
                            .orElse("");
                }
                String snapJson = c.buildCurrentFavoriteOutfitSnapshotJson(activeSet);
                if (!c.putFavoriteOutfit(parsed.slot(), snapJson)) {
                    src.sendFailure(Component.literal(
                            "[AI] Failed to save favorite outfit slot '" + parsed.slot()
                                    + "' (max " + CompanionProfile.MAX_FAVORITE_OUTFITS + " slots)."));
                    return 0;
                }
                CompanionNetworking.markRosterDirty();
                if (src.getPlayer() != null) {
                    CompanionNetworking.pushRosterToPlayer(src.getPlayer());
                }
                src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.favoutfit.saved",
                        c.getCompanionName(), parsed.slot()), false);
                return 1;
            }
            case "apply" -> {
                Optional<String> snapOpt = c.getFavoriteOutfit(parsed.slot());
                if (snapOpt.isEmpty()) {
                    src.sendFailure(Component.translatable("msg.oalgomind.cmd.favoutfit.not_found",
                            parsed.slot(), c.getCompanionName()));
                    return 0;
                }
                if (!applyFavoriteOutfitSnapshot(c, snapOpt.get())) {
                    src.sendFailure(Component.literal(
                            "[AI] Favorite outfit slot '" + parsed.slot() + "' contains invalid snapshot data."));
                    return 0;
                }
                CompanionNetworking.markRosterDirty();
                if (src.getPlayer() != null) {
                    CompanionNetworking.pushRosterToPlayer(src.getPlayer());
                }
                src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.favoutfit.applied",
                        c.getCompanionName(), parsed.slot()), false);
                return 1;
            }
            case "delete" -> {
                if (!c.removeFavoriteOutfit(parsed.slot())) {
                    src.sendFailure(Component.translatable("msg.oalgomind.cmd.favoutfit.not_found",
                            parsed.slot(), c.getCompanionName()));
                    return 0;
                }
                CompanionNetworking.markRosterDirty();
                if (src.getPlayer() != null) {
                    CompanionNetworking.pushRosterToPlayer(src.getPlayer());
                }
                src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.favoutfit.deleted",
                        c.getCompanionName(), parsed.slot()), false);
                return 1;
            }
            default -> {
                src.sendFailure(Component.literal(
                        "[AI] Usage: /mind favoutfit <name> save|apply|list|delete [slot]"));
                return 0;
            }
        }
    }

    /**
     * Atomically restores a favorite outfit snapshot JSON onto {@code companion}.
     */
    private static boolean applyFavoriteOutfitSnapshot(OalgoCompanionEntity companion, String snapshotJson) {
        if (companion == null || snapshotJson == null || snapshotJson.isBlank()) {
            return false;
        }
        try {
            JsonElement el = JsonParser.parseString(snapshotJson);
            if (!el.isJsonObject()) {
                return false;
            }
            JsonObject snap = el.getAsJsonObject();
            String savedModel = JsonUtil.getString(snap, "fbxModel", "");
            if (!savedModel.isBlank()) {
                companion.setFbxModel(savedModel);
            }
            if (snap.has("fbxMenu") && snap.get("fbxMenu").isJsonObject()) {
                Map<String, Float> overrides = CompanionProfile.parseFbxMenuOverrides(snap.getAsJsonObject("fbxMenu"));
                companion.replaceFbxMenuOverrides(overrides);
            } else if (snap.has("fbxMenuJson") && snap.get("fbxMenuJson").isJsonPrimitive()) {
                companion.setFbxMenuJson(JsonUtil.getString(snap, "fbxMenuJson", CompanionProfile.EMPTY_FBX_MENU_JSON));
            }
            String savedPose = JsonUtil.getString(snap, "fbxPose", "");
            float height = (float) JsonUtil.getDouble(snap, "heightOffset",
                    CompanionProfile.DEFAULT_GOGOLOCO_HEIGHT_OFFSET);
            boolean lock = JsonUtil.getBool(snap, "poseLock", CompanionProfile.DEFAULT_GOGOLOCO_POSE_LOCK);
            boolean autoStand = JsonUtil.getBool(snap, "autoStand", CompanionProfile.DEFAULT_GOGOLOCO_AUTO_STAND);
            companion.setFbxGoGoLoco(savedPose, height, lock, autoStand);
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static int cmdRadial(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[AI] /mind radial requires a player."));
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        if (CompanionProfile.isFbxExplicitlyDisabled(c.getFbxModel())) {
            src.sendFailure(Component.translatable("msg.oalgomind.cmd.radial.no_model", c.getCompanionName()));
            return 0;
        }
        CompanionNetworking.pushRosterToPlayer(player);
        CompanionNetworking.pushOpenRadial(player, c);
        src.sendSuccess(() -> Component.translatable("msg.oalgomind.cmd.radial.opening",
                c.getCompanionName()), false);
        return 1;
    }

    // -------------------------------------------------------------------------
    // Voice, Debug & Hub Commands
    // -------------------------------------------------------------------------

    private static int cmdVoiceStatus(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        JsonObject st = CompanionNetworking.buildVoiceStatusForPlayer(player != null ? player.getUUID() : null);
        String msg = "[Voice] svc=" + JsonUtil.getBool(st, "available", false)
                + ", listening=" + JsonUtil.getBool(st, "hearingEnabled", true)
                + ", mutedByMe=" + JsonUtil.getBool(st, "mutedByMe", false)
                + ", heard=" + JsonUtil.getInt(st, "recentCount", 0);
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdVoiceListen(CommandContext<CommandSourceStack> ctx, String state) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        if (!isOpOrSingleplayer(src)) {
            src.sendFailure(Component.literal("[Voice] OP required to toggle server voice hearing."));
            return 0;
        }
        String lower = state.trim().toLowerCase(Locale.ROOT);
        boolean on = "on".equals(lower) || "true".equals(lower) || "1".equals(lower);
        CompanionVoiceManager.getInstance().setHearingEnabled(on);
        CompanionNetworking.pushRosterToAllOwners(src.getServer());
        src.sendSuccess(() -> Component.literal("[Voice] Hearing -> " + (on ? "ON" : "OFF")), false);
        return 1;
    }

    private static int cmdVoiceMute(CommandContext<CommandSourceStack> ctx, boolean muted) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[Voice] Mute requires a player."));
            return 0;
        }
        CompanionVoiceManager.getInstance().setMuted(player.getUUID(), muted);
        CompanionNetworking.pushRosterToPlayer(player);
        src.sendSuccess(() -> Component.literal("[Voice] Privacy mute -> " + (muted ? "ON" : "OFF")), false);
        return 1;
    }

    private static int cmdVoiceStop(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null || isOpOrSingleplayer(src)) {
            CompanionVoiceManager.getInstance().stopAll();
        } else {
            for (OalgoCompanionEntity c : CompanionManager.get(src.getServer()).list(player, false)) {
                CompanionVoiceManager.getInstance().stopSpeaking(c.getUUID());
            }
        }
        src.sendSuccess(() -> Component.literal("[Voice] Stopped active companion playback."), false);
        return 1;
    }

    private static int cmdVoiceCompanionStatus(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        CompanionProfile.VoiceProfile vp = c.getVoiceProfile();
        String idDisplay = vp.voiceId().isEmpty() ? "(auto)" : vp.voiceId();
        src.sendSuccess(() -> Component.translatable(
                "msg.oalgomind.cmd.voice.status",
                c.getCompanionName(),
                vp.voiceLang(),
                String.format(Locale.ROOT, "%.2f", vp.voiceSpeed()),
                String.format(Locale.ROOT, "%+.1f", vp.voicePitch()),
                String.format(Locale.ROOT, "%.2f", vp.voiceVolume()),
                vp.voiceStyle(),
                vp.bargeInEnabled() ? "ON" : "OFF",
                idDisplay
        ), false);
        return 1;
    }

    private static int cmdVoiceCompanionTest(CommandContext<CommandSourceStack> ctx, String name, String emotionArg) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        String emotion = CompanionVoiceProsody.normalizeEmotion(emotionArg);
        byte[] wav = CompanionVoiceProsody.generateTestSpeechWav(c.getVoiceProfile(), emotion);
        JsonObject speakRes = CompanionVoiceManager.getInstance()
                .speakWavOrPcm(c.getUUID(), wav, "wav", "voice_test:" + emotion, true);
        if (JsonUtil.getBool(speakRes, "ok", false)) {
            long durMs = JsonUtil.getLong(speakRes, "duration_ms", 0L);
            src.sendSuccess(() -> Component.translatable(
                    "msg.oalgomind.cmd.voice.test_played",
                    c.getCompanionName(),
                    String.valueOf(durMs),
                    emotion
            ), false);
            return 1;
        }
        src.sendSuccess(() -> Component.translatable(
                "msg.oalgomind.cmd.voice.test_unavailable",
                c.getCompanionName(),
                String.valueOf(wav.length)
        ), false);
        return 1;
    }

    private static int cmdVoiceCompanionStop(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        CompanionVoiceManager.getInstance().stopSpeaking(c.getUUID());
        src.sendSuccess(() -> Component.translatable(
                "msg.oalgomind.cmd.voice.stopped",
                c.getCompanionName()
        ), false);
        return 1;
    }

    private static int cmdVoiceCompanionField(
            CommandContext<CommandSourceStack> ctx,
            String name,
            String field,
            String rawValue
    ) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        OalgoCompanionEntity c = opt.get();
        Optional<CompanionProfile.VoiceProfile> updatedOpt =
                parseVoiceProfileFieldUpdate(c.getVoiceProfile(), field, rawValue);
        if (updatedOpt.isEmpty()) {
            src.sendFailure(Component.literal(
                    "[Voice] Invalid value for " + field + ": " + rawValue));
            return 0;
        }
        CompanionProfile.VoiceProfile next = updatedOpt.get();
        c.setVoiceProfile(next);
        CompanionNetworking.markRosterDirty();
        if (src.getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(src.getPlayer());
        }
        String formattedVal = switch (field.trim().toLowerCase(Locale.ROOT)) {
            case "lang" -> next.voiceLang();
            case "speed" -> String.format(Locale.ROOT, "%.2f", next.voiceSpeed());
            case "pitch" -> String.format(Locale.ROOT, "%+.1f", next.voicePitch());
            case "volume" -> String.format(Locale.ROOT, "%.2f", next.voiceVolume());
            case "style" -> next.voiceStyle();
            case "id" -> next.voiceId().isEmpty() ? "(auto)" : next.voiceId();
            case "bargein" -> next.bargeInEnabled() ? "ON" : "OFF";
            default -> rawValue;
        };
        src.sendSuccess(() -> Component.translatable(
                "msg.oalgomind.cmd.voice.updated",
                c.getCompanionName(),
                field,
                formattedVal
        ), false);
        return 1;
    }

    private static int cmdDebugInspect(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[Debug] inspect requires a player."));
            return 0;
        }
        BlockPos pos = player.blockPosition().below();
        String msg = CompanionDebugEngine.getInstance().inspectBlockChat((ServerLevel) player.level(), pos, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugArea(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerLevel level = src.getLevel();
        BlockPos pos = BlockPos.containing(src.getPosition());
        String msg = CompanionDebugEngine.getInstance().inspectAreaChat(level, pos, 24, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugPerf(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        String msg = CompanionDebugEngine.getInstance().serverPerfChat(src.getServer(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestBlock(CommandContext<CommandSourceStack> ctx, String blockId) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        if (!isOpOrSingleplayer(src)) {
            src.sendFailure(Component.literal("[Debug] OP required for test_block."));
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[Debug] test_block requires a player."));
            return 0;
        }
        OalgoCompanionEntity c = pickAnyCompanion(src.getServer(), player);
        if (c == null) {
            src.sendFailure(Component.literal("[Debug] Summon a companion first (/mind spawn)."));
            return 0;
        }
        BlockPos pos = player.blockPosition().relative(player.getDirection(), 2);
        String msg = CompanionDebugEngine.getInstance().testBlockChat(c, blockId.trim(), pos, true, true, player, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestItem(CommandContext<CommandSourceStack> ctx, String itemId) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        if (!isOpOrSingleplayer(src)) {
            src.sendFailure(Component.literal("[Debug] OP required for test_item."));
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[Debug] test_item requires a player."));
            return 0;
        }
        OalgoCompanionEntity c = pickAnyCompanion(src.getServer(), player);
        if (c == null) {
            src.sendFailure(Component.literal("[Debug] Summon a companion first (/mind spawn)."));
            return 0;
        }
        String msg = CompanionDebugEngine.getInstance().testItemChat(c, itemId.trim(), "use", player, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestRecipe(CommandContext<CommandSourceStack> ctx, String output) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        String msg = CompanionDebugEngine.getInstance().testRecipeChat(src.getLevel(), output.trim(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestEntity(CommandContext<CommandSourceStack> ctx, String entityTypeId) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        if (!isOpOrSingleplayer(src)) {
            src.sendFailure(Component.literal("[Debug] OP required for test_entity."));
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[Debug] test_entity requires a player."));
            return 0;
        }
        OalgoCompanionEntity c = pickAnyCompanion(src.getServer(), player);
        if (c == null) {
            src.sendFailure(Component.literal("[Debug] Summon a companion first (/mind spawn)."));
            return 0;
        }
        String msg = CompanionDebugEngine.getInstance().testEntityChat(c, entityTypeId.trim(), true, player, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugAuditMod(CommandContext<CommandSourceStack> ctx, String modId) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        String msg = CompanionDebugEngine.getInstance().auditModChat(src.getLevel(), modId.trim(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdHub(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        if (!requireAuthorized(src)) {
            return 0;
        }
        ServerPlayer player = src.getPlayer();
        if (player == null) {
            src.sendFailure(Component.literal("[AI] /mind hub requires a player."));
            return 0;
        }
        CompanionNetworking.pushRosterToPlayer(player);
        CompanionNetworking.pushOpenHub(player);
        return 1;
    }

    private static OalgoCompanionEntity pickAnyCompanion(MinecraftServer server, ServerPlayer player) {
        List<OalgoCompanionEntity> owned = CompanionManager.get(server).list(player, CompanionManager.isOp(player));
        return owned.isEmpty() ? null : owned.get(0);
    }

    private static int replyJsonResult(CommandSourceStack src, JsonObject res) {
        boolean ok = JsonUtil.getBool(res, "ok", false);
        String msg = JsonUtil.getString(res, "message",
                JsonUtil.getString(res, "summary",
                        JsonUtil.getString(res, "error", res != null ? res.toString() : "done")));
        if (ok) {
            src.sendSuccess(() -> Component.literal("[AI] " + msg), false);
            return 1;
        }
        src.sendFailure(Component.literal("[AI] " + msg));
        return 0;
    }
}
