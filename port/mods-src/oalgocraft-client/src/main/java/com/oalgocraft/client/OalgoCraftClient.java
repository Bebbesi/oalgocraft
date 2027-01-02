package com.oalgocraft.client;

import com.oalgocraft.client.adastra.AdAstraModels;
import com.oalgocraft.client.compat.StaleClientReferences;
import com.oalgocraft.client.ctl.OalgoControlServer;
import com.oalgocraft.client.render.DeferredSpriteCloseHelper;
import com.oalgocraft.client.render.gui.OalgoGuiBlockRenderState;
import com.oalgocraft.client.render.gui.OalgoGuiBlockRenderer;
import com.oalgocraft.client.ui.IpnConfigSanitizer;
import com.oalgocraft.client.ui.JourneyMapTimeMigration;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.LoadingOverlay;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvent;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterPictureInPictureRenderersEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.GameShuttingDownEvent;

@Mod(value = OalgoCraftClient.MOD_ID, dist = Dist.CLIENT)
public final class OalgoCraftClient {
    public static final String MOD_ID = "oalgocraft_client";
    /**
     * Not registered on purpose: the sound_event registry is synced from the server, and this mod is client-only.
     * The sound manager resolves the event by its location through assets/oalgocraft_client/sounds.json.
     */
    public static final SoundEvent STARTUP_SOUND = SoundEvent.createVariableRangeEvent(
            Identifier.fromNamespaceAndPath(MOD_ID, "pegi18"));

    public OalgoCraftClient(IEventBus modBus) {
        IpnConfigSanitizer.sanitizeDefault();
        JourneyMapTimeMigration.migrateDefault();
        com.oalgocraft.client.nametag.NameTagTweakConfig.load();
        com.oalgocraft.client.adastra.SpaceSuitLayer.register(modBus);
        modBus.addListener((RegisterPictureInPictureRenderersEvent event) ->
                event.register(OalgoGuiBlockRenderState.class, OalgoGuiBlockRenderer::new));
        VoskNatives.prepare();   // before Iron's Spells: Incantation loads its speech engine
        OalgoControlServer.startDefaultIfEnabled();
        if (ModList.get().isLoaded("ad_astra")) modBus.addListener(AdAstraModels::register);
        NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, event -> {
            com.oalgocraft.client.nametag.NameTagTweakConfig.maybeReload();
            Minecraft mc = Minecraft.getInstance();
            DeferredSpriteCloseHelper.onClientTick(mc != null && mc.gui != null && mc.gui.overlay() instanceof LoadingOverlay);
        });
        NeoForge.EVENT_BUS.addListener(GameShuttingDownEvent.class, event ->
                DeferredSpriteCloseHelper.flushAllImmediate());
        StaleClientReferences.register();
    }
}
