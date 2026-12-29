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
import net.minecraft.util.Mth;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import net.neoforged.bus.api.IEventBus;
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
    private final IManagerRegistry registry;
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
    private final TechOptimizerCommand command;

    private static final long HIDDEN_TELEMETRY_INTERVAL_TICKS = 20L;

    private long clientTick;
    private long lastTelemetryTick = Long.MIN_VALUE;
    private double cachedCamX;
    private double cachedCamY;
    private double cachedCamZ;
    private boolean cameraCached;
    private @Nullable Level activeTickLevel;
    private final Predicate<TrackedMachineState> tickValidityPredicate = this::isBlockEntityStillValidForActiveTick;
    private final Consumer<BlockPos> tickPrunedCallback = this::onTrackedBlockEntityPruned;
    private @Nullable BlockEntityRenderState lastCachedRenderState;
    private @Nullable ExtractionDecision lastCachedDecision;
    private @Nullable BlockEntity pendingEvalEntity;
    private @Nullable DetectionResult pendingEvalDetection;
    private @Nullable BlockEntity lastSkippedReturnEntity;

    public TechOptimizerClient(IManagerRegistry registry, IEventBus modEventBus) {
        this.registry = registry;
        this.configManager = registry.getConfigManager();
        this.modDetectionManager = new ModDetectionManager(configManager);
        this.lodManager = new LODManager(configManager);
        this.adaptiveUpdateManager = new AdaptiveUpdateManager(configManager);
        this.blockEntityTracker = new BlockEntityTracker(
            configManager,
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
        this.command = new TechOptimizerCommand(registry, performanceMonitor, this::reloadAll);

        for (TechModAdapter adapter : modDetectionManager.getRegisteredAdapters()) {
            registry.registerModAdapter(adapter);
        }
        registry.setMachineTracker(blockEntityTracker);
        registry.setRenderOptimizer(this);
        registry.setHudOverlay(debugOverlay);

        modEventBus.addListener(RegisterHudLayersEvent.class, debugOverlay::onRegisterHudLayers);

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

    public void reloadAll() {
        cameraCached = false;
        lastTelemetryTick = Long.MIN_VALUE;
        lastCachedRenderState = null;
        lastCachedDecision = null;
        pendingEvalEntity = null;
        pendingEvalDetection = null;
        lastSkippedReturnEntity = null;
        blockEntityTracker.clear();
        renderStateCache.clear();
        occlusionCullingManager.invalidateAll();
        animationManager.clear();
        modDetectionManager.clearCache();
        renderingCompatibility.refresh();
        performanceMonitor.resetAll();
        TechOptimizerCore.LOGGER.info("TechOptimizer caches cleared and detection/compatibility refreshed.");
    }

    private void onClientTickPost(ClientTickEvent.Post event) {
        clientTick++;
        Minecraft mc = Minecraft.getInstance();
        Level level = mc.level;
        if (level == null) {
            return;
        }

        Camera camera = mc.gameRenderer.mainCamera();
        Vec3 camPos = camera.position();
        blockEntityTracker.setCameraPosition(camPos.x, camPos.y, camPos.z);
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
        Vec3 camPos = mc.gameRenderer.mainCamera().position();
        cachedCamX = camPos.x;
        cachedCamY = camPos.y;
        cachedCamZ = camPos.z;
        cameraCached = true;
        pendingEvalEntity = null;
        pendingEvalDetection = null;
        lastSkippedReturnEntity = null;
        performanceMonitor.markFrameStart();
        animationManager.resetFrameCounters();
    }

    private void onRenderFramePost(RenderFrameEvent.Post event) {
        if (Minecraft.getInstance().level == null) {
            return;
        }
        boolean shouldPublish = debugOverlay.isVisible()
            || (clientTick != lastTelemetryTick && (clientTick % HIDDEN_TELEMETRY_INTERVAL_TICKS == 0L));
        if (shouldPublish) {
            lastTelemetryTick = clientTick;
            performanceMonitor.recordTrackedDistribution(blockEntityTracker.getAllTrackedStates());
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
        lastCachedRenderState = null;
        lastCachedDecision = null;
        lastSkippedReturnEntity = null;
        blockEntityTracker.removeChunk(chunkX, chunkZ);
        renderStateCache.invalidateChunk(chunkX, chunkZ);
        animationManager.removeChunk(chunkX, chunkZ);
        occlusionCullingManager.invalidateChunk(chunkX, chunkZ);
    }

    private void clearWorldState() {
        cameraCached = false;
        lastTelemetryTick = Long.MIN_VALUE;
        lastCachedRenderState = null;
        lastCachedDecision = null;
        pendingEvalEntity = null;
        pendingEvalDetection = null;
        lastSkippedReturnEntity = null;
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
        lastCachedRenderState = null;
        lastCachedDecision = null;
        renderStateCache.invalidate(pos);
        animationManager.invalidate(pos);
        occlusionCullingManager.invalidateBlock(pos);
    }

    private boolean isBlockEntityStillValid(Level level, TrackedMachineState state) {
        BlockEntity blockEntity = level.getBlockEntity(state.pos());
        if (blockEntity == null) {
            return false;
        }
        DetectionResult current = modDetectionManager.detect(blockEntity);
        return current.blockEntityId().equals(state.blockEntityId());
    }

    @Override
    public boolean shouldBypassBeforeBounds(BlockEntity blockEntity) {
        DetectionResult detection = modDetectionManager.detect(blockEntity);
        if (renderingCompatibility.shouldBypassBlockEntityOptimization(
            detection.modId(),
            detection.blockEntityId()
        )) {
            pendingEvalEntity = null;
            pendingEvalDetection = null;
            lastSkippedReturnEntity = blockEntity;
            performanceMonitor.recordMachineEvaluation(LodLevel.LOD0, true, false, true, false, false);
            return true;
        }
        // Stash non-bypassed detection briefly for the immediately following evaluateRenderExtraction call.
        pendingEvalEntity = blockEntity;
        pendingEvalDetection = detection;
        lastSkippedReturnEntity = null;
        return false;
    }

    @Override
    public ExtractionDecision evaluateRenderExtraction(
        BlockEntity blockEntity,
        @Nullable Frustum frustum,
        @Nullable AABB renderBounds,
        boolean hasBreakProgress
    ) {
        DetectionResult detection;
        if (pendingEvalEntity == blockEntity && pendingEvalDetection != null) {
            detection = pendingEvalDetection;
            pendingEvalEntity = null;
            pendingEvalDetection = null;
        } else {
            pendingEvalEntity = null;
            pendingEvalDetection = null;
            detection = modDetectionManager.detect(blockEntity);
            if (renderingCompatibility.shouldBypassBlockEntityOptimization(
                detection.modId(),
                detection.blockEntityId()
            )) {
                lastSkippedReturnEntity = blockEntity;
                performanceMonitor.recordMachineEvaluation(LodLevel.LOD0, true, false, true, false, false);
                return ExtractionDecision.EXTRACT;
            }
        }
        if (!detection.shouldTrack()) {
            lastSkippedReturnEntity = blockEntity;
            performanceMonitor.recordMachineEvaluation(LodLevel.LOD0, true, false, true, false, false);
            return ExtractionDecision.EXTRACT;
        }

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
        long posLong = pos.asLong();

        boolean conservativeFrustum = renderingCompatibility.shouldUseConservativeFrustumForShaders();
        boolean inFrustum;
        if (frustum == null) {
            inFrustum = true;
        } else if (renderBounds == null && !conservativeFrustum) {
            inFrustum = OcclusionCullingManager.isBlockInFrustum(frustum, pos);
        } else {
            AABB effectiveBounds = renderBounds != null ? renderBounds : new AABB(pos);
            inFrustum = OcclusionCullingManager.isAabbInFrustum(
                frustum,
                conservativeFrustum ? effectiveBounds.inflate(1.0) : effectiveBounds
            );
        }

        VisualDecision decision = blockEntityTracker.evaluateBlockEntity(
            blockEntity,
            detection,
            camX,
            camY,
            camZ,
            inFrustum
        );

        if (!inFrustum || decision.lodLevel() == LodLevel.SUSPENDED) {
            lastSkippedReturnEntity = blockEntity;
            performanceMonitor.recordMachineEvaluation(decision.lodLevel(), false, true, false, true, true);
            return ExtractionDecision.CULL;
        }

        boolean occluded = false;
        Level level = blockEntity.getLevel();
        if (decision.shouldExtractAndSubmit()) {
            if (level != null
                && configManager.isOcclusionCullingEnabled()
                && renderingCompatibility.canUseOcclusionCulling()
                && !detection.whitelisted()) {
                TechModAdapter adapter = detection.adapter();
                boolean isCriticalVisual = adapter != null && safeIsCriticalVisual(adapter, blockEntity);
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
        } else {
            TrackedMachineState existingState = blockEntityTracker.getTrackedStateOrNull(posLong);
            occluded = existingState != null && existingState.occluded();
        }

        if (occluded) {
            lastSkippedReturnEntity = blockEntity;
            performanceMonitor.recordMachineEvaluation(decision.lodLevel(), false, true, false, true, true);
            return ExtractionDecision.CULL;
        }

        if (!decision.shouldExtractAndSubmit()) {
            BlockEntityRenderState cached = renderStateCache.get(posLong, blockEntity.getType(), hasBreakProgress);
            if (cached != null) {
                lastSkippedReturnEntity = blockEntity;
                performanceMonitor.recordMachineEvaluation(decision.lodLevel(), true, false, false, true, true);
                return reuseCachedDecision(cached);
            }
            // Cache miss or active breakProgress: allow one extraction to populate the cache.
            lastSkippedReturnEntity = null;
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

        lastSkippedReturnEntity = null;

        boolean animActive = decision.shouldAnimate();
        boolean animSuspended = !animActive;
        boolean updateSaved = decision.effectiveIntervalTicks() > 1;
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
            return;
        }
        if (blockEntity == lastSkippedReturnEntity) {
            lastSkippedReturnEntity = null;
            if (!hasBreakProgress) {
                return;
            }
        }
        long posLong = blockEntity.getBlockPos().asLong();
        if (hasBreakProgress) {
            renderStateCache.invalidate(posLong);
            return;
        }
        if (state == null) {
            return;
        }
        TrackedMachineState tracked = blockEntityTracker.getTrackedStateOrNull(posLong);
        if (tracked == null || tracked.whitelisted() || tracked.lodLevel() == LodLevel.LOD0
            || !configManager.isAdaptiveUpdatesEnabled()) {
            renderStateCache.invalidate(posLong);
            return;
        }
        renderStateCache.put(posLong, state, blockEntity.getType());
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
        DetectionResult detection = modDetectionManager.detect(blockEntity);
        if (renderingCompatibility.shouldBypassAnimationForInstancing(
            detection.modId(),
            detection.blockEntityId()
        )) {
            return rawPartialTick;
        }
        return animationManager.getInterpolatedPartialTick(
            posLong,
            lod,
            clientTick,
            rawPartialTick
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
        DetectionResult detection = modDetectionManager.detect(blockEntity);
        if (renderingCompatibility.shouldBypassAnimationForInstancing(
            detection.modId(),
            detection.blockEntityId()
        )) {
            return true;
        }
        return animationManager.shouldAnimate(pos, state.lodLevel(), clientTick);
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
        long posLong = BlockPos.asLong(Mth.floor(x), Mth.floor(y), Mth.floor(z));
        TrackedMachineState state = blockEntityTracker.getTrackedStateOrNull(posLong);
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
