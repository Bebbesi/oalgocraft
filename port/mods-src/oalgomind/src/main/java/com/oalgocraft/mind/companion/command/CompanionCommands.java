package com.oalgocraft.mind.companion.command;

import com.google.gson.JsonObject;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.builder.LiteralArgumentBuilder;
import com.mojang.brigadier.context.CommandContext;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.ai.CompanionActionExecutor;
import com.oalgocraft.mind.companion.ai.CompanionChatRouter;
import com.oalgocraft.mind.companion.debug.CompanionDebugEngine;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import java.util.List;
import java.util.Locale;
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
 * optional Simple Voice Chat controls, and live co-op mod diagnostics.
 *
 * <p>Strictly free of client-side and optional voicechat-mod imports.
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
                .then(Commands.literal("pose")
                        .then(Commands.argument("name", StringArgument.word())
                                .then(Commands.argument("pose", StringArgument.word())
                                        .executes(ctx -> cmdPose(
                                                ctx,
                                                StringArgument.getString(ctx, "name"),
                                                StringArgument.getString(ctx, "pose")
                                        )))))
                .then(Commands.literal("voice")
                        .then(Commands.literal("status").executes(CompanionCommands::cmdVoiceStatus))
                        .then(Commands.literal("listen")
                                .then(Commands.argument("state", StringArgument.word())
                                        .executes(ctx -> cmdVoiceListen(ctx, StringArgument.getString(ctx, "state")))))
                        .then(Commands.literal("mute").executes(ctx -> cmdVoiceMute(ctx, true)))
                        .then(Commands.literal("unmute").executes(ctx -> cmdVoiceMute(ctx, false)))
                        .then(Commands.literal("stop").executes(CompanionCommands::cmdVoiceStop)))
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

    private static boolean isOpOrSingleplayer(CommandSourceStack src) {
        MinecraftServer server = src.getServer();
        if (server != null && server.isSingleplayer()) {
            return true;
        }
        return src.permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER);
    }

    private static int cmdSpawn(CommandContext<CommandSourceStack> ctx, String presetArg) {
        CommandSourceStack src = ctx.getSource();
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

    private static int cmdTp(CommandContext<CommandSourceStack> ctx, String name) {
        CommandSourceStack src = ctx.getSource();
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

    private static int cmdAvatar(CommandContext<CommandSourceStack> ctx, String name, String modelArg) {
        Optional<OalgoCompanionEntity> opt = resolveOwned(ctx, name);
        if (opt.isEmpty()) {
            return 0;
        }
        String raw = modelArg != null ? modelArg.trim() : "";
        if (raw.length() >= 2 && raw.startsWith("\"") && raw.endsWith("\"")) {
            raw = raw.substring(1, raw.length() - 1).trim();
        }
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
            c.clearFbxMenuOverrides();
        } else {
            c.setFbxMenuValue(parsed.togglePath(), parsed.value());
        }
        CompanionNetworking.markRosterDirty();
        if (ctx.getSource().getPlayer() != null) {
            CompanionNetworking.pushRosterToPlayer(ctx.getSource().getPlayer());
        }
        String msg = parsed.reset()
                ? "[AI] " + c.getCompanionName() + " outfit overrides cleared"
                : "[AI] " + c.getCompanionName() + " outfit " + parsed.togglePath() + " -> " + parsed.value();
        ctx.getSource().sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdPose(CommandContext<CommandSourceStack> ctx, String name, String poseArg) {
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

    private static int cmdVoiceStatus(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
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

    private static int cmdDebugInspect(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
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
        ServerLevel level = src.getLevel();
        BlockPos pos = BlockPos.containing(src.getPosition());
        String msg = CompanionDebugEngine.getInstance().inspectAreaChat(level, pos, 24, "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugPerf(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
        String msg = CompanionDebugEngine.getInstance().serverPerfChat(src.getServer(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestBlock(CommandContext<CommandSourceStack> ctx, String blockId) {
        CommandSourceStack src = ctx.getSource();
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
        String msg = CompanionDebugEngine.getInstance().testRecipeChat(src.getLevel(), output.trim(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdDebugTestEntity(CommandContext<CommandSourceStack> ctx, String entityTypeId) {
        CommandSourceStack src = ctx.getSource();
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
        String msg = CompanionDebugEngine.getInstance().auditModChat(src.getLevel(), modId.trim(), "en");
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int cmdHub(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack src = ctx.getSource();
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
