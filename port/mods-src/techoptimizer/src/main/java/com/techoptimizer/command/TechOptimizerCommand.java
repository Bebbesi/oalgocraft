package com.techoptimizer.command;

import com.mojang.brigadier.CommandDispatcher;
import com.techoptimizer.api.IHudOverlay;
import com.techoptimizer.api.IMachineTracker;
import com.techoptimizer.api.IManagerRegistry;
import com.techoptimizer.api.OptimizationPreset;
import com.techoptimizer.api.PerformanceSnapshot;
import com.techoptimizer.api.TrackedMachineState;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.perf.PerformanceMonitor;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.neoforged.neoforge.client.event.RegisterClientCommandsEvent;

/**
 * Client-side {@code /techoptimizer} command suite for live telemetry, preset switching,
 * debug HUD toggling, cache reloading, and BlockEntity inspection.
 */
public final class TechOptimizerCommand {
    private final IManagerRegistry registry;
    private final PerformanceMonitor performanceMonitor;
    private final Runnable reloadAction;
    private final Runnable presetChangedAction;

    public TechOptimizerCommand(
        IManagerRegistry registry,
        PerformanceMonitor performanceMonitor,
        Runnable reloadAction
    ) {
        this(registry, performanceMonitor, reloadAction, reloadAction);
    }

    public TechOptimizerCommand(
        IManagerRegistry registry,
        PerformanceMonitor performanceMonitor,
        Runnable reloadAction,
        Runnable presetChangedAction
    ) {
        this.registry = registry;
        this.performanceMonitor = performanceMonitor;
        this.reloadAction = reloadAction;
        this.presetChangedAction = presetChangedAction;
    }

    public void onRegisterClientCommands(RegisterClientCommandsEvent event) {
        register(event.getDispatcher());
    }

    private void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(
            Commands.literal("techoptimizer")
                .executes(ctx -> showStats(ctx.getSource()))
                .then(Commands.literal("stats").executes(ctx -> showStats(ctx.getSource())))
                .then(
                    Commands.literal("debug")
                        .executes(ctx -> setDebug(ctx.getSource(), DebugAction.TOGGLE))
                        .then(Commands.literal("on").executes(ctx -> setDebug(ctx.getSource(), DebugAction.ON)))
                        .then(Commands.literal("off").executes(ctx -> setDebug(ctx.getSource(), DebugAction.OFF)))
                        .then(Commands.literal("toggle").executes(ctx -> setDebug(ctx.getSource(), DebugAction.TOGGLE)))
                )
                .then(
                    Commands.literal("mode")
                        .then(
                            Commands.literal("performance")
                                .executes(ctx -> setMode(ctx.getSource(), OptimizationPreset.PERFORMANCE))
                        )
                        .then(
                            Commands.literal("balanced")
                                .executes(ctx -> setMode(ctx.getSource(), OptimizationPreset.BALANCED))
                        )
                        .then(
                            Commands.literal("quality")
                                .executes(ctx -> setMode(ctx.getSource(), OptimizationPreset.QUALITY))
                        )
                )
                .then(Commands.literal("reload").executes(ctx -> reload(ctx.getSource())))
                .then(Commands.literal("inspect").executes(ctx -> inspectTarget(ctx.getSource())))
        );
    }

    private int showStats(CommandSourceStack source) {
        PerformanceMonitor.DetailedMetrics metrics = performanceMonitor.getDetailedMetrics();
        PerformanceSnapshot snap = metrics.snapshot();

        source.sendSuccess(
            () -> Component.literal("=== TechOptimizer Stats ===").withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "Preset: %s | Frame: %.2f ms (%.0f FPS)",
                snap.activePreset().name(),
                snap.averageFrameTimeMs(),
                snap.estimatedFps()
            )).withStyle(ChatFormatting.GREEN),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "Machines: %d detected | %d rendered | %d culled",
                snap.totalTrackedMachines(),
                snap.renderedMachines(),
                snap.culledMachines()
            )),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "LOD Distribution: LOD0=%d, LOD1=%d, LOD2=%d, LOD3=%d, SUSPENDED=%d",
                metrics.lod0Count(),
                metrics.lod1Count(),
                metrics.lod2Count(),
                metrics.lod3Count(),
                metrics.suspendedCount()
            )),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "Saved Updates: %d (session %d) | Anim Suspended: %d (session %d)",
                metrics.frameVisualUpdatesSaved(),
                metrics.totalVisualUpdatesSaved(),
                metrics.frameAnimationsSuspended(),
                metrics.totalAnimationsSuspended()
            )),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "Particles Avoided: %d (session %d) | Est. Render Time Saved: %.1f us (%.3f ms)",
                snap.particlesSuppressed(),
                metrics.totalParticlesAvoided(),
                metrics.estimatedSavedTimeUs(),
                metrics.estimatedSavedTimeMs()
            )).withStyle(ChatFormatting.YELLOW),
            false
        );
        return 1;
    }

    private int setDebug(CommandSourceStack source, DebugAction action) {
        ConfigManager config = registry.getConfigManager();
        Optional<IHudOverlay> overlay = registry.getHudOverlay();
        boolean nextState = switch (action) {
            case ON -> true;
            case OFF -> false;
            case TOGGLE -> !config.isDebugMode();
        };

        if (overlay.isPresent()) {
            overlay.get().setVisible(nextState);
        } else {
            config.setDebugMode(nextState);
        }

        source.sendSuccess(
            () -> Component.literal("TechOptimizer Debug Overlay: " + (nextState ? "ON" : "OFF"))
                .withStyle(nextState ? ChatFormatting.GREEN : ChatFormatting.GRAY),
            false
        );
        return 1;
    }

    private int setMode(CommandSourceStack source, OptimizationPreset preset) {
        registry.getConfigManager().setPreset(preset);
        presetChangedAction.run();
        source.sendSuccess(
            () -> Component.literal("TechOptimizer optimization mode set to " + preset.name())
                .withStyle(ChatFormatting.GREEN),
            false
        );
        return 1;
    }

    private int reload(CommandSourceStack source) {
        reloadAction.run();
        source.sendSuccess(
            () -> Component.literal("TechOptimizer caches cleared and mod detection/config reloaded.")
                .withStyle(ChatFormatting.AQUA),
            false
        );
        return 1;
    }

    private int inspectTarget(CommandSourceStack source) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.level == null) {
            source.sendFailure(Component.literal("No active client level."));
            return 0;
        }
        HitResult hit = mc.hitResult;
        if (!(hit instanceof BlockHitResult blockHit) || hit.getType() != HitResult.Type.BLOCK) {
            source.sendFailure(Component.literal("Look at a block/machine to inspect it."));
            return 0;
        }

        BlockPos pos = blockHit.getBlockPos();
        BlockEntity be = mc.level.getBlockEntity(pos);
        if (be == null) {
            source.sendFailure(Component.literal("No BlockEntity at " + pos.toShortString() + "."));
            return 0;
        }

        Optional<IMachineTracker> trackerOpt = registry.getMachineTracker();
        Optional<TrackedMachineState> stateOpt = trackerOpt.flatMap(t -> t.getTrackedState(pos));
        if (stateOpt.isEmpty()) {
            var typeKey = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(be.getType());
            String typeName = typeKey != null ? typeKey.toString() : be.getClass().getSimpleName();
            source.sendSuccess(
                () -> Component.literal(
                    "BlockEntity at " + pos.toShortString() + " (" + typeName
                        + ") is not currently tracked by TechOptimizer."
                ).withStyle(ChatFormatting.YELLOW),
                false
            );
            return 1;
        }

        TrackedMachineState state = stateOpt.get();
        double distance = Math.sqrt(Math.max(0.0, state.distanceSq()));
        source.sendSuccess(
            () -> Component.literal("=== TechOptimizer Inspect @ " + pos.toShortString() + " ===")
                .withStyle(ChatFormatting.AQUA, ChatFormatting.BOLD),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "ID: %s | Mod/Adapter: %s | Category: %s",
                state.blockEntityId(),
                state.modId(),
                state.category().name()
            )),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "Distance: %.2f m | LOD: %s | Interval: %d ticks",
                distance,
                state.lodLevel().name(),
                state.updateIntervalTicks()
            )),
            false
        );
        source.sendSuccess(
            () -> Component.literal(String.format(
                "In Frustum: %s | Occluded: %s | Whitelisted: %s | Blacklisted: %s",
                state.visibleInFrustum(),
                state.occluded(),
                state.whitelisted(),
                state.blacklisted()
            )),
            false
        );
        return 1;
    }

    private enum DebugAction {
        ON,
        OFF,
        TOGGLE
    }
}
