package com.latexcraft.client.fbx.polish;

import com.latexcraft.client.fbx.FbxAvatarProfile;
import com.latexcraft.client.fbx.FbxAvatarProfileDetector;
import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.FbxWearableManager;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.config.LatexClientConfig.PieceKey;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.FloatArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.suggestion.SuggestionProvider;
import com.mojang.brigadier.suggestion.Suggestions;
import com.mojang.brigadier.suggestion.SuggestionsBuilder;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.suggestions.SerializableCustomSuggestion;
import net.minecraft.commands.suggestions.SuggestionContext;
import net.minecraft.network.chat.Component;
import net.neoforged.neoforge.client.event.RegisterClientCommandsEvent;

/**
 * Client-side live FBX wearable tuning &amp; diagnostics command:
 * {@code /latexcraft fbx <reload|info|offset <piece> <x> <y> <z>|scale <piece> <s>|toggle <piece>|reset [piece]|gloss <boost>>}.
 *
 * <p>Allows players on ANY custom {@code fbxskins} avatar to live-adjust piece offsets, uniform
 * scale ({@code 0.75..1.25}), visibility toggles, and specular gloss boost with immediate visual
 * feedback and clean persistence to {@code config/latexcraft-fbx-client.toml}.
 *
 * <p>Note: intentionally registers NO root {@code .executes(...)} handler on {@code /latexcraft}
 * so server commands like {@code /latexcraft leash ...} fall through cleanly from NeoForge's
 * {@code ClientCommandHandler}.
 */
public final class FbxTuningCommand {
    private static final String GROUP_BOOTS_HEELS = "boots_heels";
    private static final String GROUP_RUBBER_STEEL = "rubber_steel";

    private static final PieceKey[] RUBBER_STEEL_PIECES = {
            PieceKey.RUBBER_STEEL_HELMET,
            PieceKey.RUBBER_STEEL_CHESTPLATE,
            PieceKey.RUBBER_STEEL_LEGGINGS,
            PieceKey.RUBBER_STEEL_BOOTS
    };

    private static final List<String> PIECE_SUGGESTIONS = List.of(
            PieceKey.GAS_MASK.key(),
            PieceKey.TACTICAL_GAS_MASK.key(),
            PieceKey.CATSUIT.key(),
            PieceKey.HARNESS.key(),
            PieceKey.GLOVES.key(),
            PieceKey.BOOTS.key(),
            PieceKey.HEELS.key(),
            GROUP_BOOTS_HEELS,
            PieceKey.COLLAR.key(),
            PieceKey.REINFORCED_COLLAR.key(),
            PieceKey.RUBBER_STEEL_HELMET.key(),
            PieceKey.RUBBER_STEEL_CHESTPLATE.key(),
            PieceKey.RUBBER_STEEL_LEGGINGS.key(),
            PieceKey.RUBBER_STEEL_BOOTS.key(),
            GROUP_RUBBER_STEEL
    );

    private static final List<String> TOGGLE_SUGGESTIONS = List.of(
            PieceKey.GAS_MASK.key(),
            PieceKey.TACTICAL_GAS_MASK.key(),
            PieceKey.CATSUIT.key(),
            PieceKey.HARNESS.key(),
            PieceKey.GLOVES.key(),
            PieceKey.BOOTS.key(),
            PieceKey.HEELS.key(),
            GROUP_BOOTS_HEELS,
            PieceKey.COLLAR.key(),
            PieceKey.REINFORCED_COLLAR.key(),
            PieceKey.RUBBER_STEEL_HELMET.key(),
            PieceKey.RUBBER_STEEL_CHESTPLATE.key(),
            PieceKey.RUBBER_STEEL_LEGGINGS.key(),
            PieceKey.RUBBER_STEEL_BOOTS.key(),
            GROUP_RUBBER_STEEL,
            "all",
            "first_person_head",
            "iris_shadow",
            "fluff"
    );

    private static final List<String> PROFILE_SUGGESTIONS = List.of(
            LatexClientConfig.PROFILE_AUTO,
            LatexClientConfig.PROFILE_DEFAULT,
            LatexClientConfig.PROFILE_HUMANOID_SLIM
    );

    private enum StaticSuggestion implements SerializableCustomSuggestion {
        PIECES(PIECE_SUGGESTIONS),
        TOGGLES(TOGGLE_SUGGESTIONS),
        PROFILES(PROFILE_SUGGESTIONS);

        private final List<String> candidates;
        private final SerializableCustomSuggestion.Type<StaticSuggestion> type;

        StaticSuggestion(List<String> candidates) {
            this.candidates = candidates;
            this.type = SerializableCustomSuggestion.singletonType(this);
        }

        @Override
        public SerializableCustomSuggestion.Type<StaticSuggestion> type() {
            return type;
        }

        @Override
        public CompletableFuture<Suggestions> generate(
                CommandContext<? extends SuggestionContext> ctx,
                SuggestionsBuilder builder
        ) {
            return SuggestionContext.suggest(candidates, builder);
        }
    }

    @SuppressWarnings("unchecked")
    private static final SuggestionProvider<CommandSourceStack> SUGGEST_PIECES =
            (SuggestionProvider<CommandSourceStack>) (SuggestionProvider<?>) StaticSuggestion.PIECES.toBrigadier();

    @SuppressWarnings("unchecked")
    private static final SuggestionProvider<CommandSourceStack> SUGGEST_TOGGLES =
            (SuggestionProvider<CommandSourceStack>) (SuggestionProvider<?>) StaticSuggestion.TOGGLES.toBrigadier();

    @SuppressWarnings("unchecked")
    private static final SuggestionProvider<CommandSourceStack> SUGGEST_PROFILES =
            (SuggestionProvider<CommandSourceStack>) (SuggestionProvider<?>) StaticSuggestion.PROFILES.toBrigadier();

    private FbxTuningCommand() {}

    /** Game-bus listener for {@link RegisterClientCommandsEvent}. */
    public static void onRegisterClientCommands(RegisterClientCommandsEvent event) {
        register(event.getDispatcher());
    }

    /** Registers the {@code /latexcraft fbx ...} client command subtree onto {@code dispatcher}. */
    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(
                Commands.literal("latexcraft")
                        .then(Commands.literal("fbx")
                                .executes(FbxTuningCommand::executeInfo)
                                .then(Commands.literal("reload")
                                        .executes(FbxTuningCommand::executeReload))
                                .then(Commands.literal("info")
                                        .executes(FbxTuningCommand::executeInfo))
                                .then(Commands.literal("offset")
                                        .then(Commands.argument("piece", StringArgumentType.word())
                                                .suggests(SUGGEST_PIECES)
                                                .then(Commands.argument("x", FloatArgumentType.floatArg(
                                                                (float) LatexClientConfig.MIN_OFFSET,
                                                                (float) LatexClientConfig.MAX_OFFSET))
                                                        .then(Commands.argument("y", FloatArgumentType.floatArg(
                                                                        (float) LatexClientConfig.MIN_OFFSET,
                                                                        (float) LatexClientConfig.MAX_OFFSET))
                                                                .then(Commands.argument("z", FloatArgumentType.floatArg(
                                                                                (float) LatexClientConfig.MIN_OFFSET,
                                                                                (float) LatexClientConfig.MAX_OFFSET))
                                                                        .executes(FbxTuningCommand::executeOffset))))))
                                .then(Commands.literal("scale")
                                        .then(Commands.argument("piece", StringArgumentType.word())
                                                .suggests(SUGGEST_PIECES)
                                                .then(Commands.argument("s", FloatArgumentType.floatArg(
                                                                (float) LatexClientConfig.MIN_SCALE,
                                                                (float) LatexClientConfig.MAX_SCALE))
                                                        .executes(FbxTuningCommand::executeScale))))
                                .then(Commands.literal("toggle")
                                        .then(Commands.argument("piece", StringArgumentType.word())
                                                .suggests(SUGGEST_TOGGLES)
                                                .executes(FbxTuningCommand::executeToggle)))
                                .then(Commands.literal("gloss")
                                        .then(Commands.argument("boost", FloatArgumentType.floatArg(
                                                        (float) LatexClientConfig.MIN_GLOSS_SPECULAR_BOOST,
                                                        (float) LatexClientConfig.MAX_GLOSS_SPECULAR_BOOST))
                                                .executes(FbxTuningCommand::executeGloss)))
                                .then(Commands.literal("profile")
                                        .executes(FbxTuningCommand::executeProfileStatus)
                                        .then(Commands.argument("mode", StringArgumentType.word())
                                                .suggests(SUGGEST_PROFILES)
                                                .executes(FbxTuningCommand::executeProfileSet)))
                                .then(Commands.literal("reset")
                                        .executes(FbxTuningCommand::executeResetAll)
                                        .then(Commands.argument("piece", StringArgumentType.word())
                                                .suggests(SUGGEST_PIECES)
                                                .executes(FbxTuningCommand::executeResetPiece)))
                        )
        );
    }

    private static int executeReload(CommandContext<CommandSourceStack> ctx) {
        LatexClientConfig.reloadFromSpec();
        FbxPolishHooks.install();
        FbxWearableManager.getInstance().reloadAssets();
        FbxMaterialPolisher.refreshFrameState();

        sendSuccess(
                ctx.getSource(),
                "Reloaded LatexCraft FBX tuning (" + LatexClientConfig.CONFIG_FILE_NAME
                        + ") and invalidated 3D wearable asset caches.",
                ChatFormatting.GREEN
        );
        return 1;
    }

    private static int executeInfo(CommandContext<CommandSourceStack> ctx) {
        CommandSourceStack source = ctx.getSource();
        FbxMaterialPolisher.refreshFrameState();

        String override = LatexClientConfig.avatarProfileOverride();
        FbxAvatarProfile detected = FbxSkinsBridge.lastLocalDetectedProfile();
        FbxAvatarProfile effective = FbxAvatarProfileDetector.resolveEffectiveProfile(detected, override);
        String profileSummary = detected != null
                ? String.format(Locale.ROOT, "%s (detected=%s, effective=%s)", override, detected.id(), effective.id())
                : String.format(Locale.ROOT, "%s (effective=%s)", override, effective.id());

        String header = String.format(
                Locale.ROOT,
                "[LatexCraft FBX] enabled=%s | profile=%s | glossBoost=%.2f | fpHideHead=%s | irisSafeShadow=%s | fluff=%s | iris=%s(shaders=%s)",
                onOff(LatexClientConfig.enableFbxWearables()),
                profileSummary,
                LatexClientConfig.glossSpecularBoost(),
                onOff(LatexClientConfig.firstPersonHideHeadWearables()),
                onOff(LatexClientConfig.irisSafeShadowPass()),
                onOff(LatexClientConfig.autoHideAvatarFluff()),
                FbxMaterialPolisher.isIrisOrOculusPresent() ? "yes" : "no",
                FbxMaterialPolisher.isShaderPackInUse() ? "on" : "off"
        );
        sendSuccess(source, header, ChatFormatting.AQUA);
        sendSuccess(source, "  Assets: " + FbxWearableManager.getInstance().getStatsSummary(), ChatFormatting.GRAY);

        for (PieceKey piece : PieceKey.all()) {
            String line = String.format(
                    Locale.ROOT,
                    "  %-24s [%s] offset=(%+.3f, %+.3f, %+.3f) scale=%.2f",
                    piece.key(),
                    onOff(LatexClientConfig.isPieceVisible(piece)),
                    LatexClientConfig.pieceOffsetX(piece),
                    LatexClientConfig.pieceOffsetY(piece),
                    LatexClientConfig.pieceOffsetZ(piece),
                    LatexClientConfig.pieceScale(piece)
            );
            sendSuccess(
                    source,
                    line,
                    LatexClientConfig.isPieceVisible(piece) ? ChatFormatting.WHITE : ChatFormatting.DARK_GRAY
            );
        }
        return 1;
    }

    private static int executeOffset(CommandContext<CommandSourceStack> ctx) {
        String rawPiece = StringArgumentType.getString(ctx, "piece");
        float x = FloatArgumentType.getFloat(ctx, "x");
        float y = FloatArgumentType.getFloat(ctx, "y");
        float z = FloatArgumentType.getFloat(ctx, "z");

        if (isBootsHeelsGroup(rawPiece)) {
            LatexClientConfig.setPieceOffset(PieceKey.BOOTS, x, y, z);
            LatexClientConfig.setPieceOffset(PieceKey.HEELS, x, y, z);
            sendSuccess(
                    ctx.getSource(),
                    String.format(
                            Locale.ROOT,
                            "Set boots & heels offset to (%+.3f, %+.3f, %+.3f) and saved.",
                            LatexClientConfig.pieceOffsetX(PieceKey.BOOTS),
                            LatexClientConfig.pieceOffsetY(PieceKey.BOOTS),
                            LatexClientConfig.pieceOffsetZ(PieceKey.BOOTS)
                    ),
                    ChatFormatting.GREEN
            );
            return 1;
        }

        if (isRubberSteelGroup(rawPiece)) {
            for (PieceKey rs : RUBBER_STEEL_PIECES) {
                LatexClientConfig.setPieceOffset(rs, x, y, z);
            }
            sendSuccess(
                    ctx.getSource(),
                    String.format(
                            Locale.ROOT,
                            "Set all 4 rubber_steel pieces offset to (%+.3f, %+.3f, %+.3f) and saved.",
                            LatexClientConfig.pieceOffsetX(PieceKey.RUBBER_STEEL_CHESTPLATE),
                            LatexClientConfig.pieceOffsetY(PieceKey.RUBBER_STEEL_CHESTPLATE),
                            LatexClientConfig.pieceOffsetZ(PieceKey.RUBBER_STEEL_CHESTPLATE)
                    ),
                    ChatFormatting.GREEN
            );
            return 1;
        }

        PieceKey piece = PieceKey.parse(rawPiece);
        if (piece == null) {
            return failUnknownPiece(ctx.getSource(), rawPiece);
        }
        LatexClientConfig.setPieceOffset(piece, x, y, z);
        sendSuccess(
                ctx.getSource(),
                String.format(
                        Locale.ROOT,
                        "Set %s offset to (%+.3f, %+.3f, %+.3f) and saved.",
                        piece.key(),
                        LatexClientConfig.pieceOffsetX(piece),
                        LatexClientConfig.pieceOffsetY(piece),
                        LatexClientConfig.pieceOffsetZ(piece)
                ),
                ChatFormatting.GREEN
        );
        return 1;
    }

    private static int executeScale(CommandContext<CommandSourceStack> ctx) {
        String rawPiece = StringArgumentType.getString(ctx, "piece");
        float s = FloatArgumentType.getFloat(ctx, "s");

        if (isBootsHeelsGroup(rawPiece)) {
            float saved = LatexClientConfig.setPieceScale(PieceKey.BOOTS, s);
            LatexClientConfig.setPieceScale(PieceKey.HEELS, s);
            sendSuccess(
                    ctx.getSource(),
                    String.format(Locale.ROOT, "Set boots & heels scale to %.3f and saved.", saved),
                    ChatFormatting.GREEN
            );
            return 1;
        }

        if (isRubberSteelGroup(rawPiece)) {
            float saved = (float) LatexClientConfig.DEFAULT_SCALE;
            for (PieceKey rs : RUBBER_STEEL_PIECES) {
                saved = LatexClientConfig.setPieceScale(rs, s);
            }
            sendSuccess(
                    ctx.getSource(),
                    String.format(Locale.ROOT, "Set all 4 rubber_steel pieces scale to %.3f and saved.", saved),
                    ChatFormatting.GREEN
            );
            return 1;
        }

        PieceKey piece = PieceKey.parse(rawPiece);
        if (piece == null) {
            return failUnknownPiece(ctx.getSource(), rawPiece);
        }
        float saved = LatexClientConfig.setPieceScale(piece, s);
        sendSuccess(
                ctx.getSource(),
                String.format(Locale.ROOT, "Set %s scale to %.3f and saved.", piece.key(), saved),
                ChatFormatting.GREEN
        );
        return 1;
    }

    private static int executeToggle(CommandContext<CommandSourceStack> ctx) {
        String raw = StringArgumentType.getString(ctx, "piece");
        String norm = raw.trim().toLowerCase(Locale.ROOT);

        if ("all".equals(norm) || "fbx".equals(norm) || "wearables".equals(norm)) {
            boolean next = !LatexClientConfig.enableFbxWearables();
            LatexClientConfig.setEnableFbxWearables(next);
            sendSuccess(
                    ctx.getSource(),
                    "FBX wearables rendering: " + onOff(next) + " (saved).",
                    next ? ChatFormatting.GREEN : ChatFormatting.YELLOW
            );
            return 1;
        }
        if ("first_person_head".equals(norm) || "fp_head".equals(norm)) {
            boolean next = !LatexClientConfig.firstPersonHideHeadWearables();
            LatexClientConfig.setFirstPersonHideHeadWearables(next);
            sendSuccess(
                    ctx.getSource(),
                    "First-person hide head wearables: " + onOff(next) + " (saved).",
                    ChatFormatting.GREEN
            );
            return 1;
        }
        if ("iris_shadow".equals(norm) || "shadow".equals(norm)) {
            boolean next = !LatexClientConfig.irisSafeShadowPass();
            LatexClientConfig.setIrisSafeShadowPass(next);
            sendSuccess(
                    ctx.getSource(),
                    "Iris safe shadow pass: " + onOff(next) + " (saved).",
                    ChatFormatting.GREEN
            );
            return 1;
        }
        if ("fluff".equals(norm) || "auto_hide_fluff".equals(norm) || "hide_fluff".equals(norm)) {
            boolean next = !LatexClientConfig.autoHideAvatarFluff();
            LatexClientConfig.setAutoHideAvatarFluff(next);
            sendSuccess(
                    ctx.getSource(),
                    "Auto-hide avatar elbow/leg fluff: " + onOff(next) + " (saved).",
                    next ? ChatFormatting.GREEN : ChatFormatting.YELLOW
            );
            return 1;
        }
        if (isBootsHeelsGroup(norm)) {
            boolean next = LatexClientConfig.toggleBootsHeels();
            sendSuccess(
                    ctx.getSource(),
                    "Visibility for boots & heels: " + onOff(next) + " (saved).",
                    next ? ChatFormatting.GREEN : ChatFormatting.YELLOW
            );
            return 1;
        }

        if (isRubberSteelGroup(norm)) {
            boolean anyVisible = false;
            for (PieceKey rs : RUBBER_STEEL_PIECES) {
                if (LatexClientConfig.isPieceVisible(rs)) {
                    anyVisible = true;
                    break;
                }
            }
            boolean next = !anyVisible;
            for (PieceKey rs : RUBBER_STEEL_PIECES) {
                LatexClientConfig.setPieceVisible(rs, next);
            }
            sendSuccess(
                    ctx.getSource(),
                    "Visibility for all 4 rubber_steel pieces: " + onOff(next) + " (saved).",
                    next ? ChatFormatting.GREEN : ChatFormatting.YELLOW
            );
            return 1;
        }

        PieceKey piece = PieceKey.parse(raw);
        if (piece == null) {
            return failUnknownPiece(ctx.getSource(), raw);
        }
        boolean next = LatexClientConfig.togglePiece(piece);
        sendSuccess(
                ctx.getSource(),
                "Visibility for " + piece.key() + ": " + onOff(next) + " (saved).",
                next ? ChatFormatting.GREEN : ChatFormatting.YELLOW
        );
        return 1;
    }

    private static int executeGloss(CommandContext<CommandSourceStack> ctx) {
        float boost = FloatArgumentType.getFloat(ctx, "boost");
        float saved = LatexClientConfig.setGlossSpecularBoost(boost);
        sendSuccess(
                ctx.getSource(),
                String.format(Locale.ROOT, "Set FBX gloss specular boost to %.2f and saved.", saved),
                ChatFormatting.GREEN
        );
        return 1;
    }

    private static int executeProfileStatus(CommandContext<CommandSourceStack> ctx) {
        String override = LatexClientConfig.avatarProfileOverride();
        FbxAvatarProfile detected = FbxSkinsBridge.lastLocalDetectedProfile();
        FbxAvatarProfile effective = FbxAvatarProfileDetector.resolveEffectiveProfile(detected, override);
        String msg = String.format(
                Locale.ROOT,
                "FBX avatar profile: override=%s | detected=%s | effective=%s",
                override,
                detected != null ? detected.id() : "none",
                effective.id()
        );
        sendSuccess(ctx.getSource(), msg, ChatFormatting.AQUA);
        return 1;
    }

    private static int executeProfileSet(CommandContext<CommandSourceStack> ctx) {
        String raw = StringArgumentType.getString(ctx, "mode");
        String parsed = LatexClientConfig.parseAvatarProfileOverride(raw);
        if (parsed == null) {
            ctx.getSource().sendFailure(Component.literal(
                    "Unknown FBX avatar profile '" + raw + "'. Valid modes: "
                            + String.join(", ", PROFILE_SUGGESTIONS)
            ));
            return 0;
        }
        String saved = LatexClientConfig.setAvatarProfileOverride(parsed);
        FbxAvatarProfile detected = FbxSkinsBridge.lastLocalDetectedProfile();
        FbxAvatarProfile effective = FbxAvatarProfileDetector.resolveEffectiveProfile(detected, saved);
        sendSuccess(
                ctx.getSource(),
                String.format(
                        Locale.ROOT,
                        "Set FBX avatar profile override to '%s' (effective=%s) and saved.",
                        saved,
                        effective.id()
                ),
                ChatFormatting.GREEN
        );
        return 1;
    }

    private static int executeResetAll(CommandContext<CommandSourceStack> ctx) {
        LatexClientConfig.resetAll();
        sendSuccess(
                ctx.getSource(),
                "Reset all LatexCraft FBX wearable visibility, offsets, scales, and polish settings to defaults.",
                ChatFormatting.YELLOW
        );
        return 1;
    }

    private static int executeResetPiece(CommandContext<CommandSourceStack> ctx) {
        String rawPiece = StringArgumentType.getString(ctx, "piece");
        if (isBootsHeelsGroup(rawPiece)) {
            LatexClientConfig.resetPiece(PieceKey.BOOTS);
            LatexClientConfig.resetPiece(PieceKey.HEELS);
            sendSuccess(
                    ctx.getSource(),
                    "Reset boots & heels tuning to defaults and saved.",
                    ChatFormatting.YELLOW
            );
            return 1;
        }

        if (isRubberSteelGroup(rawPiece)) {
            for (PieceKey rs : RUBBER_STEEL_PIECES) {
                LatexClientConfig.resetPiece(rs);
            }
            sendSuccess(
                    ctx.getSource(),
                    "Reset all 4 rubber_steel pieces tuning to defaults and saved.",
                    ChatFormatting.YELLOW
            );
            return 1;
        }

        PieceKey piece = PieceKey.parse(rawPiece);
        if (piece == null) {
            return failUnknownPiece(ctx.getSource(), rawPiece);
        }
        LatexClientConfig.resetPiece(piece);
        sendSuccess(
                ctx.getSource(),
                "Reset " + piece.key() + " tuning to defaults and saved.",
                ChatFormatting.YELLOW
        );
        return 1;
    }

    private static boolean isBootsHeelsGroup(String raw) {
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return GROUP_BOOTS_HEELS.equals(norm) || "bootsheels".equals(norm) || "footwear".equals(norm);
    }

    private static boolean isRubberSteelGroup(String raw) {
        String norm = raw.trim().toLowerCase(Locale.ROOT);
        return GROUP_RUBBER_STEEL.equals(norm) || "rubbersteel".equals(norm) || "rs".equals(norm);
    }

    private static int failUnknownPiece(CommandSourceStack source, String rawPiece) {
        source.sendFailure(Component.literal(
                "Unknown FBX piece '" + rawPiece + "'. Valid pieces: "
                        + String.join(", ", PIECE_SUGGESTIONS)
        ));
        return 0;
    }

    private static void sendSuccess(CommandSourceStack source, String message, ChatFormatting color) {
        source.sendSuccess(() -> Component.literal(message).withStyle(color), false);
    }

    private static String onOff(boolean value) {
        return value ? "ON" : "OFF";
    }
}
