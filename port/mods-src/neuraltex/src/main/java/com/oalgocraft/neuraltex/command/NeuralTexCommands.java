package com.oalgocraft.neuraltex.command;

import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.arguments.IntegerArgumentType;
import com.mojang.brigadier.arguments.StringArgumentType;
import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.pipeline.DynamicLodStreamingManager;
import com.oalgocraft.neuraltex.pipeline.HybridTexturePipeline;
import net.minecraft.client.Minecraft;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.network.chat.Component;

import java.util.Locale;
import java.util.Map;

/**
 * Client commands under {@code /neuraltex} for inspecting live dynamic LOD distribution,
 * mathematical vs neural statistics, and switching modes/resolutions on the fly.
 */
public final class NeuralTexCommands {
    private NeuralTexCommands() {}

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(Commands.literal("neuraltex")
                .then(Commands.literal("status").executes(ctx -> showStatus(ctx.getSource())))
                .then(Commands.literal("lod").executes(ctx -> showLod(ctx.getSource())))
                .then(Commands.literal("reload").executes(ctx -> reloadAtlas(ctx.getSource())))
                .then(Commands.literal("mode")
                        .then(Commands.argument("value", StringArgumentType.word())
                                .executes(ctx -> setMode(ctx.getSource(), StringArgumentType.getString(ctx, "value")))))
                .then(Commands.literal("res")
                        .then(Commands.argument("size", IntegerArgumentType.integer(64, 256))
                                .executes(ctx -> setResolution(ctx.getSource(), IntegerArgumentType.getInteger(ctx, "size")))))
                .executes(ctx -> showStatus(ctx.getSource()))
        );
    }

    private static int showStatus(CommandSourceStack src) {
        NeuralTexConfig cfg = NeuralTexConfig.get();
        HybridTexturePipeline pipe = HybridTexturePipeline.getIfInitialized();
        DynamicLodStreamingManager lod = DynamicLodStreamingManager.get();
        Map<Integer, Integer> hist = lod.lodHistogram();

        String msg = String.format(Locale.ROOT,
                "[NeuralTex] enabled=%s mode=%s targetRes=%dx%d dynamicLod=%s | managed=%d (256:%d 128:%d 64:%d 32:%d 16:%d) | math=%d neural=%d cacheHits=%d avg=%.2fms | promos=%d demos=%d gpuUploads=%d ram=%.1fMiB",
                cfg.enabled, cfg.mode, cfg.targetResolution, cfg.targetResolution, cfg.dynamicDistanceLod,
                lod.managedCount(),
                hist.getOrDefault(256, 0), hist.getOrDefault(128, 0), hist.getOrDefault(64, 0),
                hist.getOrDefault(32, 0), hist.getOrDefault(16, 0),
                pipe != null ? pipe.mathGeneratedCount() : 0,
                pipe != null ? pipe.neuralGeneratedCount() : 0,
                pipe != null ? pipe.cacheHitCount() : 0,
                pipe != null ? pipe.avgComputeMs() : 0.0,
                lod.promotionCount(), lod.demotionCount(), lod.gpuUploadCount(), lod.residentRamMiB()
        );
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int showLod(CommandSourceStack src) {
        NeuralTexConfig cfg = NeuralTexConfig.get();
        DynamicLodStreamingManager lod = DynamicLodStreamingManager.get();
        Map<Integer, Integer> hist = lod.lodHistogram();
        String msg = String.format(Locale.ROOT,
                "[NeuralTex LOD] rings=[256<=%.0fm, 128<=%.0fm, 64<=%.0fm, 32<=%.0fm, 16>%.0fm] | active: 256x=%d 128x=%d 64x=%d 32x=%d 16x=%d | pendingUploads=%d | residentRAM=%.1fMiB",
                cfg.lodDist256, cfg.lodDist128, cfg.lodDist64, cfg.lodDist32, cfg.lodDist32,
                hist.getOrDefault(256, 0), hist.getOrDefault(128, 0), hist.getOrDefault(64, 0),
                hist.getOrDefault(32, 0), hist.getOrDefault(16, 0),
                lod.pendingUploadCount(), lod.residentRamMiB()
        );
        src.sendSuccess(() -> Component.literal(msg), false);
        return 1;
    }

    private static int setMode(CommandSourceStack src, String raw) {
        try {
            NeuralTexConfig.Mode m = NeuralTexConfig.Mode.valueOf(raw.toUpperCase(Locale.ROOT));
            NeuralTexConfig.get().mode = m;
            NeuralTexConfig.save();
            src.sendSuccess(() -> Component.literal("[NeuralTex] Mode set to " + m + ". Run /neuraltex reload or F3+T to apply."), false);
            return 1;
        } catch (IllegalArgumentException e) {
            src.sendFailure(Component.literal("[NeuralTex] Invalid mode '" + raw + "'. Valid: HYBRID, MATH_ONLY, NEURAL_ONLY, OFF"));
            return 0;
        }
    }

    private static int setResolution(CommandSourceStack src, int size) {
        if (size != 64 && size != 128 && size != 256) {
            src.sendFailure(Component.literal("[NeuralTex] Supported resolutions: 64, 128, 256"));
            return 0;
        }
        NeuralTexConfig.get().targetResolution = size;
        NeuralTexConfig.save();
        src.sendSuccess(() -> Component.literal("[NeuralTex] Target resolution set to " + size + "x" + size + ". Run /neuraltex reload or F3+T to apply."), false);
        return 1;
    }

    private static int reloadAtlas(CommandSourceStack src) {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null) {
            mc.reloadResourcePacks();
            src.sendSuccess(() -> Component.literal("[NeuralTex] Triggered resource pack & PBR atlas reload."), false);
            return 1;
        }
        return 0;
    }
}
