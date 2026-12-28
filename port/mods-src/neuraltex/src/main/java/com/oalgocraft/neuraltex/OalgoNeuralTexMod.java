package com.oalgocraft.neuraltex;

import com.oalgocraft.neuraltex.command.NeuralTexCommands;
import com.oalgocraft.neuraltex.config.NeuralTexConfig;
import com.oalgocraft.neuraltex.pipeline.DynamicLodStreamingManager;
import com.oalgocraft.neuraltex.pipeline.HybridTexturePipeline;
import net.minecraft.client.Minecraft;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.loading.FMLPaths;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterClientCommandsEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.GameShuttingDownEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.nio.file.Path;

/**
 * OalgoCraft NeuralTex 256x PBR — Client-only NeoForge 26.4 mod.
 *
 * <p>Combines mathematically 100% seamless 4D-toroidal procedural PBR textures (rock, cobble,
 * masonry, wood, soil, sand, gravel, ice, crystal, ores, foliage) with a locally trained
 * DLSS5-style Neural Texture Reconstruction (NTR) model ({@code ntr_v1.ntrw}) and real-time
 * distance-based dynamic LOD upscaling/downscaling integrated with Iris + Bliss Vulkan shaders
 * (POM, Dynamic Hardware Tessellation, POM Self-Shadows, LabPBR Reflections, Distant Horizons).
 */
@Mod(value = OalgoNeuralTexMod.MOD_ID, dist = Dist.CLIENT)
public final class OalgoNeuralTexMod {
    public static final String MOD_ID = "oalgoneuraltex";
    private static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    public OalgoNeuralTexMod(IEventBus modBus) {
        Path cfgPath = FMLPaths.CONFIGDIR.get().resolve("oalgoneuraltex.json");
        NeuralTexConfig.load(cfgPath);

        // Pre-warm neural weights early so first atlas stitch has zero weight-load latency
        Path gameDir = FMLPaths.GAMEDIR.get();
        HybridTexturePipeline.getOrInit(gameDir);

        NeoForge.EVENT_BUS.addListener(this::onClientTickPost);
        NeoForge.EVENT_BUS.addListener(this::onRegisterClientCommands);
        NeoForge.EVENT_BUS.addListener(this::onGameShuttingDown);

        LOGGER.info("[oalgoneuraltex] Loaded OalgoCraft NeuralTex 256x PBR (mode={}, targetRes={}, dynamicLod={})",
                NeuralTexConfig.get().mode,
                NeuralTexConfig.get().targetResolution,
                NeuralTexConfig.get().dynamicDistanceLod);
    }

    private void onClientTickPost(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null) {
            DynamicLodStreamingManager.get().onClientTick(mc);
        }
    }

    private void onRegisterClientCommands(RegisterClientCommandsEvent event) {
        NeuralTexCommands.register(event.getDispatcher());
    }

    private void onGameShuttingDown(GameShuttingDownEvent event) {
        DynamicLodStreamingManager.get().shutdown();
    }
}
