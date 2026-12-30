package com.techoptimizer;

import com.techoptimizer.animation.AnimationManager;
import com.techoptimizer.api.IManagerRegistry;
import com.techoptimizer.api.IRenderOptimizer;
import com.techoptimizer.api.LodLevel;
import com.techoptimizer.api.PerformanceSnapshot;
import com.techoptimizer.api.TechModAdapter;
import com.techoptimizer.api.TrackedMachineState;
import com.techoptimizer.api.VisualDecision;
import com.techoptimizer.command.TechOptimizerCommand;
import com.techoptimizer.compat.RenderingCompatibility;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.culling.OcclusionCullingManager;
import com.techoptimizer.detection.DetectionResult;
import com.techoptimizer.detection.ModDetectionManager;
import com.techoptimizer.lod.LODManager;
import com.techoptimizer.perf.PerformanceMonitor;
import com.techoptimizer.tracking.BlockEntityTracker;
import com.techoptimizer.tracking.RenderStateCache;
import com.techoptimizer.ui.DebugOverlay;
import com.techoptimizer.update.AdaptiveUpdateManager;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManagerReloadListener;
import net.minecraft.util.Mth;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.event.config.ModConfigEvent;
import net.neoforged.neoforge.client.event.AddClientReloadListenersEvent;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterClientCommandsEvent;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.level.ChunkEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import org.jspecify.annotations.Nullable;

/**
 * Client-side orchestrator that wires all 11 TechOptimizer subsystems together,
 * implements {@link IRenderOptimizer} for the client mixins, and handles tick/lifecycle events.
 */
public final class TechOptimizerClient implements IRenderOptimizer {
    private static final long HIDDEN_TELEMETRY_INTERVAL_TICKS = 20L;
    private static final Identifier RELOAD_LISTENER_ID =
        Identifier.fromNamespaceAndPath(TechOptimizerCore.MOD_ID, "cache_invalidator");

    private final ConfigManager configManager;
    private final ModDetectionManager modDetectionManager;
    private final LODManager lodManager;
    private final AdaptiveUpdateManager adaptiveUpdateManager;
    private final BlockEntityTracker blockEntityTracker;
    private final RenderStateCache<BlockEntityRenderState> renderStateCache;
    private final OcclusionCullingManager occlusionCullingManager;
    private final AnimationManager animationManager;
    private final RenderingCompatibility renderingCompatibility;
    private final PerformanceMonitor performanceMonitor;
    private final DebugOverlay debugOverlay;

    private final int[] distributionScratch = new int[7];
    private final Predicate<TrackedMachineState> tickValidityPredicate = this::isBlockEntityStillValidForActiveTick;
    private final Consumer<BlockPos> tickPrunedCallback = this::onTrackedBlockEntityPruned;

    private long clientTick;
    private long lastTelemetryTick = Long.MIN_VALUE;
    private double cachedCamX;
    private double cachedCamY;
    private double cachedCamZ;
    private boolean cameraCached;
    private @Nullable Level activeTickLevel;
    private @Nullable BlockEntityRenderState lastCachedRenderState;
    private @Nullable ExtractionDecision lastCachedDecision;
    // Zero strong BlockEntity references held across frames; primitive markers avoid chunk leaks.
    private @Nullable DetectionResult pendingEvalDetection;
    private long pendingEvalPos = Long.MIN_VALUE;
    private boolean hasPendingEval;
    private @Nullable DetectionResult lastExtractedDetection;
    private long lastExtractedPos = Long.MIN_VALUE;
    private boolean skipNextReturn;

    public TechOptimizerClient(IManagerRegistry registry, IEventBus modEventBus) {
        this.configManager = registry.getConfigManager();
        this.modDetectionManager = new ModDetectionManager(configManager);
        this.lodManager = new LODManager(configManager);
        this.adaptiveUpdateManager = new AdaptiveUpdateManager(configManager);
        this.blockEntityTracker = new BlockEntityTracker(
            modDetectionManager,
            lodManager,
            adaptiveUpdateManager
        );
        this.renderStateCache = new RenderStateCache<>();
        this.occlusionCullingManager = new OcclusionCullingManager();
        this.animationManager = new AnimationManager();
        this.renderingCompatibility = new RenderingCompatibility();
        this.performanceMonitor = new PerformanceMonitor();
        this.debugOverlay = new DebugOverlay(configManager, performanceMonitor);
        TechOptimizerCommand command = new TechOptimizerCommand(
            registry,
            performanceMonitor,
            this::reloadAll,
            this::onPresetChanged
        );

        for (TechModAdapter adapter : modDetectionManager.getRegisteredAdapters()) {
            registry.registerModAdapter(adapter);
        }
        registry.setMachineTracker(blockEntityTracker);
        registry.setRenderOptimizer(this);
        registry.setHudOverlay(debugOverlay);

        modEventBus.addListener(RegisterHudLayersEvent.class, debugOverlay::onRegisterHudLayers);
        modEventBus.addListener(ModConfigEvent.Loading.class, this::onConfigEvent);
        modEventBus.addListener(ModConfigEvent.Reloading.class, this::onConfigEvent);
        modEventBus.addListener(AddClientReloadListenersEvent.class, this::onAddReloadListeners);

        IEventBus gameBus = NeoForge.EVENT_BUS;
        gameBus.addListener(ClientTickEvent.Post.class, this::onClientTickPost);
        gameBus.addListener(RenderFrameEvent.Pre.class, this::onRenderFramePre);
        gameBus.addListener(RenderFrameEvent.Post.class, this::onRenderFramePost);
        gameBus.addListener(RegisterClientCommandsEvent.class, command::onRegisterClientCommands);
        gameBus.addListener(ClientPlayerNetworkEvent.LoggingOut.class, this::onClientDisconnect);
        gameBus.addListener(LevelEvent.Unload.class, this::onLevelUnload);
        gameBus.addListener(ChunkEvent.Unload.class, this::onChunkUnload);

        TechOptimizerCore.LOGGER.info(
            "TechOptimizerClient wired (adapters={}, compat={}).",
            modDetectionManager.getRegisteredAdapters().size(),
            renderingCompatibility.getCompatibilitySummary()
        );
    }

    public PerformanceMonitor getPerformanceMonitor() {
        return performanceMonitor;
    }

    private void onConfigEvent(ModConfigEvent event) {
        if (!TechOptimizerCore.MOD_ID.equals(event.getConfig().getModId())) {
            return;
        }
        configManager.invalidateFilterCaches();
        applyCacheConfig();
        modDetectionManager.clearCache();
        renderStateCache.clear();
    }

    private void onAddReloadListeners(AddClientReloadListenersEvent event) {
        event.addListener(RELOAD_LISTENER_ID, (ResourceManagerReloadListener) rm -> {
            modDetectionManager.clearCache();
            renderStateCache.clear();
            occlusionCullingManager.invalidateAll();
        });
    }

    private void applyCacheConfig() {
        try {
            renderStateCache.configure(
                configManager.getMaxCachedRenderStates(),
                configManager.getRenderStateCacheTtlTicks()
            );
            animationManager.configure(configManager.getMaxTrackedAnimations());
        } catch (IllegalStateException ignored) {
            // Config spec not yet bound during early startup.
        }
    }

    private void onPresetChanged() {
        clearExtractionScratch();
        renderStateCache.clear();
        occlusionCullingManager.invalidateAll();
        animationManager.clear();
    }

    public void reloadAll() {
        cameraCached = false;
        lastTelemetryTick = Long.MIN_VALUE;
        clearExtractionScratch();
        configManager.invalidateFilterCaches();
        applyCacheConfig();
        blockEntityTracker.clear();
        renderStateCache.clear();
        occlusionCullingManager.invalidateAll();
        animationManager.clear();
        modDetectionManager.clearCache();
        renderingCompatibility.refresh();
        performanceMonitor.resetAll();
        TechOptimizerCore.LOGGER.info("TechOptimizer caches cleared and detection/compatibility refreshed.");
    }

    private void clearExtractionScratch() {
        lastCachedRenderState = null;
        lastCachedDecision = null;
        pendingEvalDetection = null;
        pendingEvalPos = Long.MIN_VALUE;
        hasPendingEval = false;
        lastExtractedDetection = null;
        lastExtractedPos = Long.MIN_VALUE;
        skipNextReturn = false;
    }

    private void onClientTickPost(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        Level level = mc.level;
        if (level == null) {
            return;
        }
        clientTick++;

        var gameRenderer = mc.gameRenderer;
        if (gameRenderer != null) {
            Camera camera = gameRenderer.mainCamera();
            if (camera != null) {
                Vec3 camPos = camera.position();
                blockEntityTracker.setCameraPosition(camPos.x, camPos.y, camPos.z);
            }
        }
        activeTickLevel = level;
        try {
            blockEntityTracker.processAmortizedTick(clientTick, tickValidityPredicate, tickPrunedCallback);
        } finally {
            activeTickLevel = null;
        }
        occlusionCullingManager.onClientTick(clientTick);
        animationManager.onClientTick(clientTick);
    }

    private void onRenderFramePre(RenderFrameEvent.Pre event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.level == null) {
            return;
        }
        var gameRenderer = mc.gameRenderer;
        if (gameRenderer != null && gameRenderer.mainCamera() != null) {
            Vec3 camPos = gameRenderer.mainCamera().position();
            cachedCamX = camPos.x;
            cachedCamY = camPos.y;
            cachedCamZ = camPos.z;
            cameraCached = true;
        } else {
            cameraCached = false;
        }
        renderingCompatibility.refreshShaderFrameState();
        pendingEvalDetection = null;
        pendingEvalPos = Long.MIN_VALUE;
        hasPendingEval = false;
        lastExtractedDetection = null;
        lastExtractedPos = Long.MIN_VALUE;
        skipNextReturn = false;
        performanceMonitor.markFrameStart();
        animationManager.resetFrameCounters();
    }

    private void onRenderFramePost(RenderFrameEvent.Post event) {
        clearExtractionScratch();
        if (Minecraft.getInstance().level == null) {
            return;
        }
        boolean shouldPublish = debugOverlay.isVisible()
            || (clientTick != lastTelemetryTick && (clientTick % HIDDEN_TELEMETRY_INTERVAL_TICKS == 0L));
        if (shouldPublish) {
            lastTelemetryTick = clientTick;
            blockEntityTracker.fillDistribution(distributionScratch);
            performanceMonitor.updateTrackedDistribution(
                distributionScratch[0],
                distributionScratch[1],
                distributionScratch[2],
                distributionScratch[3],
                distributionScratch[4],
                distributionScratch[5],
                distributionScratch[6]
            );
        }
        performanceMonitor.endFrameDeferred(configManager.getPreset(), shouldPublish);
        performanceMonitor.resetFrameCounters();
    }

    private void onClientDisconnect(ClientPlayerNetworkEvent.LoggingOut event) {
        clearWorldState();
    }

    private void onLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel().isClientSide()) {
            clearWorldState();
        }
    }

    private void onChunkUnload(ChunkEvent.Unload event) {
        if (!event.getLevel().isClientSide()) {
            return;
        }
        ChunkPos chunkPos = event.getChunk().getPos();
        int chunkX = chunkPos.x();
        int chunkZ = chunkPos.z();
        clearExtractionScratch();
        blockEntityTracker.removeChunk(chunkX, chunkZ);
        renderStateCache.invalidateChunk(chunkX, chunkZ);
        animationManager.removeChunk(chunkX, chunkZ);
        occlusionCullingManager.invalidateChunk(chunkX, chunkZ);
    }

    @Override
    public void onBlockUpdated(BlockPos pos, @Nullable BlockState oldState, @Nullable BlockState newState) {
        if (pos == null) {
            return;
        }
        long posLong = pos.asLong();
        renderStateCache.invalidate(posLong);
        if (oldState == null || newState == null
            || oldState.canOcclude() != newState.canOcclude()
            || oldState.isSolidRender() != newState.isSolidRender()) {
            occlusionCullingManager.invalidateBlock(pos);
        }
    }

    @Override
    public void onExtractionAborted() {
        pendingEvalDetection = null;
        pendingEvalPos = Long.MIN_VALUE;
        hasPendingEval = false;
        lastExtractedDetection = null;
        lastExtractedPos = Long.MIN_VALUE;
        skipNextReturn = false;
    }

    private void clearWorldState() {
        cameraCached = false;
        lastTelemetryTick = Long.MIN_VALUE;
        clearExtractionScratch();
        blockEntityTracker.clear();
        renderStateCache.clear();
        occlusionCullingManager.invalidateAll();
        animationManager.clear();
        performanceMonitor.resetAll();
    }

    private boolean isBlockEntityStillValidForActiveTick(TrackedMachineState state) {
        Level level = activeTickLevel;
        return level != null && isBlockEntityStillValid(level, state);
    }

    private void onTrackedBlockEntityPruned(BlockPos pos) {
        clearExtractionScratch();
        renderStateCache.invalidate(pos);
        animationManager.invalidate(pos);
        occlusionCullingManager.invalidateBlock(pos);
    }

    private boolean isBlockEntityStillValid(Level level, TrackedMachineState state) {
        BlockPos pos = state.pos();
        if (!level.isLoaded(pos)) {
            return false;
        }
        BlockEntity blockEntity = level.getBlockEntity(pos);
        if (blockEntity == null) {
            return false;
        }
        DetectionResult current = modDetectionManager.detect(blockEntity);
        return current.blockEntityId().equals(state.blockEntityId());
    }

    @Override
    public boolean shouldBypassBeforeBounds(BlockEntity blockEntity) {
        DetectionResult detection = modDetectionManager.detect(blockEntity);
        if (!detection.shouldTrack()
            || renderingCompatibility.shouldBypassBlockEntityOptimization(
                detection.modId(),
                detection.blockEntityId()
            )) {
            pendingEvalDetection = null;
            pendingEvalPos = Long.MIN_VALUE;
            hasPendingEval = false;
            lastExtractedDetection = null;
            lastExtractedPos = Long.MIN_VALUE;
            skipNextReturn = true;
            return true;
        }
        pendingEvalDetection = detection;
        pendingEvalPos = blockEntity.getBlockPos().asLong();
        hasPendingEval = true;
        skipNextReturn = false;
        return false;
    }

    @Override
    public ExtractionDecision evaluateRenderExtraction(
        BlockEntity blockEntity,
        @Nullable Frustum frustum,
        @Nullable AABB renderBounds,
        boolean hasBreakProgress
    ) {
        long posLong = blockEntity.getBlockPos().asLong();
        DetectionResult detection;
        if (hasPendingEval && pendingEvalPos == posLong && pendingEvalDetection != null) {
            detection = pendingEvalDetection;
            pendingEvalDetection = null;
            hasPendingEval = false;
        } else {
            pendingEvalDetection = null;
            hasPendingEval = false;
            detection = modDetectionManager.detect(blockEntity);
            if (!detection.shouldTrack()
                || renderingCompatibility.shouldBypassBlockEntityOptimization(
                    detection.modId(),
                    detection.blockEntityId()
                )) {
                lastExtractedDetection = null;
                lastExtractedPos = Long.MIN_VALUE;
                skipNextReturn = true;
                return ExtractionDecision.EXTRACT;
            }
        }
        lastExtractedDetection = detection;
        lastExtractedPos = posLong;

        double camX;
        double camY;
        double camZ;
        if (cameraCached) {
            camX = cachedCamX;
            camY = cachedCamY;
            camZ = cachedCamZ;
        } else {
            Vec3 camPos = Minecraft.getInstance().gameRenderer.mainCamera().position();
            camX = camPos.x;
            camY = camPos.y;
            camZ = camPos.z;
        }
        BlockPos pos = blockEntity.getBlockPos();

        boolean shadowPass = renderingCompatibility.isRenderingShadowPass();
        boolean conservativeFrustum = renderingCompatibility.shouldUseConservativeFrustumForShaders();
        boolean inFrustum;
        if (shadowPass || frustum == null) {
            inFrustum = true;
        } else if (renderBounds == null) {
            double pad = conservativeFrustum ? 1.25 : 0.25;
            double x = pos.getX();
            double y = pos.getY();
            double z = pos.getZ();
            inFrustum = OcclusionCullingManager.isBoundsInFrustum(
                frustum,
                x - pad, y - pad, z - pad,
                x + 1.0 + pad, y + 1.0 + pad, z + 1.0 + pad
            );
        } else if (conservativeFrustum) {
            inFrustum = OcclusionCullingManager.isBoundsInFrustum(
                frustum,
                renderBounds.minX - 1.0, renderBounds.minY - 1.0, renderBounds.minZ - 1.0,
                renderBounds.maxX + 1.0, renderBounds.maxY + 1.0, renderBounds.maxZ + 1.0
            );
        } else {
            inFrustum = OcclusionCullingManager.isAabbInFrustum(frustum, renderBounds);
        }

        VisualDecision decision = blockEntityTracker.evaluateBlockEntity(
            blockEntity,
            detection,
            camX,
            camY,
            camZ,
            inFrustum
        );

        if (!shadowPass && (!inFrustum || decision.lodLevel() == LodLevel.SUSPENDED)) {
            skipNextReturn = true;
            performanceMonitor.recordMachineEvaluation(decision.lodLevel(), false, true, false, true, true);
            return ExtractionDecision.CULL;
        }

        boolean occluded = false;
        Level level = blockEntity.getLevel();
        if (!shadowPass && decision.shouldExtractAndSubmit()) {
            if (level != null
                && configManager.isOcclusionCullingEnabled()
                && renderingCompatibility.canUseOcclusionCulling()
                && !detection.whitelisted()) {
                TechModAdapter adapter = detection.adapter();
                boolean isCriticalVisual = (adapter != null && adapter.usesDynamicCriticalState())
                    ? safeIsCriticalVisual(adapter, blockEntity)
                    : detection.criticalVisual();
                if (!OcclusionCullingManager.shouldBypassOcclusionCulling(
                    detection.category(),
                    isCriticalVisual,
                    renderBounds
                )) {
                    boolean visible = OcclusionCullingManager.isLargeBoundingBox(renderBounds, pos)
                        ? occlusionCullingManager.isBoxVisible(level, renderBounds, camX, camY, camZ)
                        : occlusionCullingManager.isVisible(level, pos, camX, camY, camZ, frustum, true);
                    occluded = !visible;
                    blockEntityTracker.updateOcclusion(posLong, occluded);
                }
            }
        } else if (!shadowPass) {
            TrackedMachineState existingState = blockEntityTracker.getTrackedStateOrNull(posLong);
            occluded = existingState != null && existingState.occluded();
        }

        if (occluded) {
            skipNextReturn = true;
            performanceMonitor.recordMachineEvaluation(decision.lodLevel(), false, true, false, true, true);
            return ExtractionDecision.CULL;
        }

        if (!decision.shouldExtractAndSubmit()
            && !detection.dynamicCacheUnsafe()
            && configManager.isRenderStateCacheEnabled()) {
            BlockEntityRenderState cached = renderStateCache.get(
                posLong,
                blockEntity.getType(),
                blockEntity.getBlockState(),
                clientTick,
                hasBreakProgress
            );
            if (cached != null) {
                skipNextReturn = true;
                performanceMonitor.recordMachineEvaluation(decision.lodLevel(), true, false, false, true, true);
                return reuseCachedDecision(cached);
            }
            skipNextReturn = false;
            performanceMonitor.recordMachineEvaluation(
                decision.lodLevel(),
                true,
                false,
                decision.shouldAnimate(),
                !decision.shouldAnimate(),
                false
            );
            return ExtractionDecision.EXTRACT;
        }

        skipNextReturn = false;

        boolean animActive = decision.shouldAnimate();
        boolean animSuspended = !animActive;
        boolean updateSaved = decision.effectiveIntervalTicks() > 1 && !decision.shouldExtractAndSubmit();
        performanceMonitor.recordMachineEvaluation(
            decision.lodLevel(),
            true,
            false,
            animActive,
            animSuspended,
            updateSaved
        );
        return ExtractionDecision.EXTRACT;
    }

    private ExtractionDecision reuseCachedDecision(BlockEntityRenderState cached) {
        ExtractionDecision decision = lastCachedDecision;
        if (decision != null && lastCachedRenderState == cached) {
            return decision;
        }
        decision = ExtractionDecision.useCached(cached);
        lastCachedRenderState = cached;
        lastCachedDecision = decision;
        return decision;
    }

    @Override
    public void onRenderStateExtracted(
        BlockEntity blockEntity,
        @Nullable BlockEntityRenderState state,
        boolean hasBreakProgress
    ) {
        if (blockEntity == null) {
            skipNextReturn = false;
            return;
        }
        if (skipNextReturn) {
            skipNextReturn = false;
            if (!hasBreakProgress) {
                return;
            }
        }
        long posLong = blockEntity.getBlockPos().asLong();
        if (hasBreakProgress) {
            renderStateCache.invalidate(posLong);
            return;
        }
        if (state == null || !configManager.isRenderStateCacheEnabled() || !configManager.isAdaptiveUpdatesEnabled()) {
            return;
        }
        TrackedMachineState tracked = blockEntityTracker.getTrackedStateOrNull(posLong);
        if (tracked == null || tracked.whitelisted() || tracked.lodLevel() == LodLevel.LOD0) {
            renderStateCache.invalidate(posLong);
            return;
        }
        DetectionResult detection = (lastExtractedDetection != null && lastExtractedPos == posLong)
            ? lastExtractedDetection
            : modDetectionManager.detect(blockEntity);
        lastExtractedDetection = null;
        lastExtractedPos = Long.MIN_VALUE;
        if (detection.dynamicCacheUnsafe()) {
            renderStateCache.invalidate(posLong);
            return;
        }
        renderStateCache.put(posLong, state, blockEntity.getType(), blockEntity.getBlockState(), clientTick);
    }

    @Override
    public float adjustAnimationPartialTick(BlockEntity blockEntity, float rawPartialTick) {
        if (!configManager.isAnimationOptimizationEnabled()) {
            return rawPartialTick;
        }
        long posLong = blockEntity.getBlockPos().asLong();
        TrackedMachineState state = blockEntityTracker.getTrackedStateOrNull(posLong);
        if (state == null || state.whitelisted()) {
            return rawPartialTick;
        }
        LodLevel lod = state.lodLevel();
        if (lod == LodLevel.LOD0 && !animationManager.hasState(posLong)) {
            return rawPartialTick;
        }
        if (renderingCompatibility.shouldBypassAnimationForInstancing(
            state.modId(),
            state.blockEntityId()
        )) {
            return rawPartialTick;
        }
        int effectiveInterval = adaptiveUpdateManager.getEffectiveIntervalTicks(lod);
        return animationManager.getInterpolatedPartialTick(
            posLong,
            lod,
            clientTick,
            rawPartialTick,
            effectiveInterval
        );
    }

    @Override
    public boolean shouldExtractBlockEntity(BlockEntity blockEntity, @Nullable Frustum frustum) {
        return evaluateRenderExtraction(blockEntity, frustum, null, false).action() != ExtractionAction.CULL;
    }

    @Override
    public boolean shouldAnimateBlockEntity(BlockEntity blockEntity) {
        if (!configManager.isAnimationOptimizationEnabled()) {
            return true;
        }
        BlockPos pos = blockEntity.getBlockPos();
        TrackedMachineState state = blockEntityTracker.getTrackedStateOrNull(pos.asLong());
        if (state == null || state.whitelisted()) {
            return true;
        }
        if (renderingCompatibility.shouldBypassAnimationForInstancing(
            state.modId(),
            state.blockEntityId()
        )) {
            return true;
        }
        int effectiveInterval = adaptiveUpdateManager.getEffectiveIntervalTicks(state.lodLevel());
        return animationManager.shouldAnimate(pos, state.lodLevel(), clientTick, effectiveInterval);
    }

    static boolean isValidParticleBlockCoord(double x, double y, double z) {
        return Double.isFinite(x) && Double.isFinite(y) && Double.isFinite(z)
            && Math.abs(x) <= 30_000_000.0
            && Math.abs(z) <= 30_000_000.0
            && y >= -2048.0
            && y <= 2047.0;
    }

    @Override
    public boolean shouldSpawnParticle(double x, double y, double z) {
        if (!configManager.isAnimationOptimizationEnabled() || !configManager.getPreset().isThrottleParticles()) {
            return true;
        }
        if (blockEntityTracker.getTrackedCount() == 0 || !isValidParticleBlockCoord(x, y, z)) {
            return true;
        }
        int bx = Mth.floor(x);
        int by = Mth.floor(y);
        int bz = Mth.floor(z);
        // Suppress chimney/exhaust particles spawned directly above a throttled/occluded machine with one lock acquisition.
        TrackedMachineState state = blockEntityTracker.getTrackedStateOrBelow(bx, by, bz, by > -2048);
        if (state == null || state.whitelisted()) {
            return true;
        }
        if (state.occluded() || !state.lodLevel().shouldRenderParticles()) {
            performanceMonitor.recordParticleAvoided();
            return false;
        }
        return true;
    }

    private static boolean safeIsCriticalVisual(TechModAdapter adapter, BlockEntity blockEntity) {
        try {
            return adapter.isCriticalVisualBlockEntity(blockEntity);
        } catch (Throwable ignored) {
            return false;
        }
    }

    @Override
    public PerformanceSnapshot getSnapshot() {
        return performanceMonitor.getSnapshot();
    }

    @Override
    public void resetFrameCounters() {
        performanceMonitor.resetFrameCounters();
        animationManager.resetFrameCounters();
    }
}
