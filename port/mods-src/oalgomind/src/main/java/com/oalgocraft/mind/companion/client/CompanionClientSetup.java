package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.ai.CompanionAutoEmoteController;
import com.oalgocraft.mind.companion.entity.CompanionRegistry;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.companion.net.CompanionNetworking;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only initialization entry point for OalgoMind AI Companions.
 * <p>
 * Must only be loaded and invoked behind {@code FMLEnvironment.getDist().isClient()} during mod
 * construction so {@link DependentDeferredRegister.EntityRenderers} and mod-bus listeners attach
 * before MC 26.4 client registry events fire.
 */
public final class CompanionClientSetup {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(OalgoMindConfig.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<OalgoCompanionEntity>> AI_COMPANION_RENDERER =
            ENTITY_RENDERERS.registerRenderer(
                    CompanionRegistry.AI_COMPANION,
                    OalgoCompanionRenderer::new
            );

    private CompanionClientSetup() {
    }

    /** Idempotent client bootstrap wiring entity renderer, keybinds, HUD layers, Shift+Right-Click radial, and tick handler. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(RegisterRenderStateModifiersEvent.class, CompanionClientSetup::registerRenderStateModifiers);
        modEventBus.addListener(RegisterKeyMappingsEvent.class, CompanionKeybinds::register);
        modEventBus.addListener(RegisterHudLayersEvent.class, CompanionHudOverlay::register);
        modEventBus.addListener(RegisterHudLayersEvent.class, CompanionPovHudPreview::register);
        NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, CompanionClientSetup::onClientTick);
        NeoForge.EVENT_BUS.addListener(PlayerInteractEvent.EntityInteract.class, CompanionClientSetup::onEntityInteract);
        NeoForge.EVENT_BUS.addListener(ClientPlayerNetworkEvent.LoggingOut.class, CompanionClientSetup::onClientLoggingOut);
        NeoForge.EVENT_BUS.addListener(EntityLeaveLevelEvent.class, CompanionClientSetup::onEntityLeaveLevel);
        CompanionAutoEmoteController.setExpressionWeightSink(FbxCompanionBridge::setEntityExpressionWeights);
    }

    private static void registerRenderStateModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerEntityModifier(
                OalgoCompanionRenderer.class,
                OalgoCompanionRenderer::applyFbxRenderStateModifier
        );
    }

    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        CompanionKeybinds.onClientTick(mc);
        CompanionClientPovStreamer.onClientTick(mc);
        tickCompanionFbxSpeakingStates(mc);
    }

    /**
     * Client-tick hook streaming every loaded {@link OalgoCompanionEntity}'s synced speaking flag
     * and live voice amplitude into {@link FbxCompanionBridge#syncEntitySpeakingState} at 20 TPS
     * so FBXCraft v5 speaking telemetry and its 1.5 s auto-expiry stay continuously synchronized.
     */
    public static void tickCompanionFbxSpeakingStates(Minecraft mc) {
        if (mc == null || mc.level == null || !FbxCompanionBridge.isV5Available()) {
            return;
        }
        for (Entity entity : mc.level.entitiesForRendering()) {
            if (entity instanceof OalgoCompanionEntity companion) {
                boolean alive = companion.isAlive();
                boolean hasFbxModel = !FbxCompanionBridge.resolveEffectiveModel(companion.getFbxModel()).isEmpty();
                UUID entityId = companion.getUUID();
                boolean speaking = alive && companion.isSpeaking() && hasFbxModel;
                FbxCompanionBridge.syncEntitySpeakingState(
                        entityId,
                        speaking,
                        companion.getVoiceAmplitude(),
                        companion.tickCount
                );
                if (alive && hasFbxModel) {
                    FbxCompanionBridge.syncEntityExpressionWeightsJson(
                            entityId,
                            companion.getFbxExpressionWeightsJson()
                    );
                }
            }
        }
    }

    private static void onClientLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        resetClientState();
        CompanionNetworking.cleanupClient();
    }

    private static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide() && event.getEntity() instanceof OalgoCompanionEntity companion) {
            FbxCompanionBridge.clearEntityState(companion.getUUID());
        }
    }

    /**
     * Shift+Right-Click on an {@link OalgoCompanionEntity} in-world opens FBXCraft's full radial
     * wheel directly on that companion when FBXCraft v3 is installed and the companion has an
     * active FBX avatar. Falls back cleanly to the server-side status prompt when FBXCraft is
     * absent or the companion is using a 64x64 PNG skin.
     */
    public static void onEntityInteract(PlayerInteractEvent.EntityInteract event) {
        if (event == null || !event.getLevel().isClientSide() || event.getHand() != InteractionHand.MAIN_HAND) {
            return;
        }
        if (event.getEntity() == null || !event.getEntity().isShiftKeyDown()) {
            return;
        }
        if (!(event.getTarget() instanceof OalgoCompanionEntity companion)) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && !mc.isLocalServer()) {
            String targetUuid = companion.getUUID().toString();
            List<CompanionClientBridge.CompanionRosterEntry> roster = CompanionClientBridge.getRoster();
            boolean authorized = false;
            for (int i = 0, n = roster.size(); i < n; i++) {
                if (targetUuid.equals(roster.get(i).uuid())) {
                    authorized = true;
                    break;
                }
            }
            if (!authorized) {
                return;
            }
        }
        if (!FbxCompanionBridge.supportsEntityRadialMenu()) {
            return;
        }
        String effectiveModel = FbxCompanionBridge.resolveEffectiveModel(companion.getFbxModel());
        if (effectiveModel.isEmpty()) {
            return;
        }
        if (openCompanionRadialMenu(null, companion)) {
            event.setCanceled(true);
            event.setCancellationResult(InteractionResult.SUCCESS);
        }
    }

    /** Convenience helper for {@code /mind hub} command or bridge calls on the client thread. */
    public static void openHubScreen() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        mc.execute(() -> {
            if (mc.gui != null && mc.player != null) {
                CompanionClientBridge.requestRosterRefresh();
                mc.gui.setScreen(new CompanionHubScreen());
            }
        });
    }

    /**
     * Opens FBXCraft's entity-bound radial wheel on the client thread for the companion matching
     * {@code targetNameOrUuid} (invoked by {@code /mind radial <name>} S2C events).
     */
    public static void openCompanionRadialByNameOrUuid(String targetNameOrUuid) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        mc.execute(() -> {
            if (mc.player != null && mc.level != null) {
                openCompanionRadialByTarget(null, targetNameOrUuid);
            }
        });
    }

    /**
     * Finds the loaded client-side {@link OalgoCompanionEntity} matching {@code targetNameOrUuid}
     * (falling back to the first loaded companion when blank) and opens FBXCraft's full radial
     * wheel on it, returning to {@code parent} on close.
     */
    public static boolean openCompanionRadialByTarget(Screen parent, String targetNameOrUuid) {
        Minecraft mc = Minecraft.getInstance();
        OalgoCompanionEntity companion = findClientCompanion(mc, targetNameOrUuid);
        if (companion == null) {
            CompanionClientBridge.setLastFeedback("No active companion nearby");
            return false;
        }
        return openCompanionRadialMenu(parent, companion);
    }

    /**
     * Opens FBXCraft's full radial wheel + live rotating 3D preview directly on {@code companion},
     * routing every toggle/slider/preset/reset/GoGoLoco change cleanly to
     * {@link CompanionClientBridge} -> server for authoritative persistence and multiplayer sync.
     */
    public static boolean openCompanionRadialMenu(Screen parent, OalgoCompanionEntity companion) {
        if (companion == null) {
            return false;
        }
        if (!FbxCompanionBridge.supportsEntityRadialMenu()) {
            CompanionClientBridge.setLastFeedback("FBXCraft radial menu unavailable");
            return false;
        }
        String effectiveModel = FbxCompanionBridge.resolveEffectiveModel(companion.getFbxModel());
        if (effectiveModel.isEmpty()) {
            CompanionClientBridge.setLastFeedback("No FBX avatar set on " + companion.getCompanionName());
            return false;
        }

        UUID entityId = companion.getUUID();
        String targetName = companion.getCompanionName();
        FbxCompanionBridge.GoGoLocoRenderParams gogo =
                FbxCompanionBridge.parseGoGoLocoJson(companion.getFbxGoGoLocoJson());
        FbxCompanionBridge.setEntityGoGoLoco(entityId, companion.getFbxPose(), gogo.heightOffset(), gogo.poseLock());
        FbxCompanionBridge.syncEntityMenuState(
                entityId, effectiveModel, companion.getFbxMenuJson(), companion.getFbxMenuOverrides());

        BiConsumer<String, Float> onMenuValue = (path, val) -> {
            if (path != null && !path.isBlank() && val != null && Float.isFinite(val)) {
                CompanionClientBridge.sendSetOutfit(targetName, path, val);
                CompanionClientBridge.setLastFeedback("Outfit " + shortMenuPath(path));
            }
        };
        Consumer<String> onPreset = presetPath -> {
            if (presetPath != null && !presetPath.isBlank()) {
                CompanionClientBridge.sendApplyOutfitSet(targetName, presetPath);
                CompanionClientBridge.setLastFeedback("Set -> " + shortMenuPath(presetPath));
            }
        };
        Runnable onResetMenu = () -> {
            CompanionClientBridge.sendResetOutfit(targetName);
            CompanionClientBridge.setLastFeedback("Outfit reset -> defaults");
        };
        Consumer<String> onGoGoLocoJson = json -> {
            CompanionClientBridge.sendSetGoGoLocoFromJson(targetName, json, companion.isFbxAutoStand());
            CompanionClientBridge.setLastFeedback("GoGoLoco updated");
        };

        String title = "[AI] " + targetName + " \u2022 " + effectiveModel;
        boolean opened = FbxCompanionBridge.openEntityRadialMenu(
                parent,
                companion,
                effectiveModel,
                title,
                onMenuValue,
                onPreset,
                onResetMenu,
                onGoGoLocoJson
        );
        if (!opened) {
            CompanionClientBridge.setLastFeedback("Could not open radial for " + effectiveModel);
        }
        return opened;
    }

    /**
     * Locates an active {@link OalgoCompanionEntity} currently loaded in the client world by name
     * or UUID (also resolving via {@link CompanionClientBridge} roster UUIDs when needed).
     */
    public static OalgoCompanionEntity findClientCompanion(Minecraft mc, String nameOrUuid) {
        if (mc == null || mc.level == null) {
            return null;
        }
        String needle = (nameOrUuid == null) ? "" : nameOrUuid.trim();
        String rosterUuid = CompanionClientBridge.findByNameOrUuid(needle)
                .map(CompanionClientBridge.CompanionRosterEntry::uuid)
                .orElse("");
        OalgoCompanionEntity firstFound = null;
        for (Entity entity : mc.level.entitiesForRendering()) {
            if (entity instanceof OalgoCompanionEntity companion && companion.isAlive()) {
                if (firstFound == null) {
                    firstFound = companion;
                }
                if (!needle.isEmpty()) {
                    if (needle.equalsIgnoreCase(companion.getCompanionName())
                            || needle.equalsIgnoreCase(companion.getStringUUID())
                            || (!rosterUuid.isEmpty() && rosterUuid.equalsIgnoreCase(companion.getStringUUID()))) {
                        return companion;
                    }
                }
            }
        }
        return needle.isEmpty() ? firstFound : firstFound;
    }

    private static String shortMenuPath(String path) {
        if (path == null) {
            return "";
        }
        int slash = path.lastIndexOf('/');
        return slash >= 0 && slash + 1 < path.length() ? path.substring(slash + 1) : path;
    }

    public static void resetClientState() {
        CompanionKeybinds.resetState();
        CompanionClientBridge.reset();
        FbxCompanionBridge.clearClientCaches();
        OalgoCompanionRenderer.clearRenderCaches();
        CompanionClientPovStreamer.resetClientState();
        CompanionPovHudPreview.resetState();
        ClientBlockAppearanceCache.get().clearCache();
    }
}
