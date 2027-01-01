package com.oalgocraft.mind.companion.client;

import com.oalgocraft.mind.companion.entity.CompanionRegistry;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import com.oalgocraft.mind.core.OalgoMindConfig;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterHudLayersEvent;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;
import net.neoforged.neoforge.common.NeoForge;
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

    /** Idempotent client bootstrap wiring entity renderer, keybinds, HUD layer, and tick handler. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(RegisterRenderStateModifiersEvent.class, CompanionClientSetup::registerRenderStateModifiers);
        modEventBus.addListener(RegisterKeyMappingsEvent.class, CompanionKeybinds::register);
        modEventBus.addListener(RegisterHudLayersEvent.class, CompanionHudOverlay::register);
        NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, CompanionClientSetup::onClientTick);
    }

    private static void registerRenderStateModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerEntityModifier(
                OalgoCompanionRenderer.class,
                OalgoCompanionRenderer::applyFbxRenderStateModifier
        );
    }

    public static void onClientTick(ClientTickEvent.Post event) {
        CompanionKeybinds.onClientTick(Minecraft.getInstance());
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

    public static void resetClientState() {
        CompanionKeybinds.resetState();
        CompanionClientBridge.reset();
        FbxCompanionBridge.clearClientCaches();
    }
}
