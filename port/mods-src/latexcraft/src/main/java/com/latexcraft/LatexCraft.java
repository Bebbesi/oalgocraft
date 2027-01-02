package com.latexcraft;

import com.latexcraft.client.fbx.polish.LatexFbxPolishInit;
import com.latexcraft.client.render.LatexClientSetup;
import com.latexcraft.compat.curios.CuriosCompat;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.leash.LeashRegistry;
import com.latexcraft.machine.MachineRegistry;
import com.latexcraft.v2.client.LatexV2ClientSetup;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.entity.boss.ModBossLeviathanV2;
import com.latexcraft.v2.entity.cultist.ModMobCultistV2;
import com.latexcraft.v2.entity.goo.ModMobGooV2;
import com.latexcraft.v2.fluid.V2LiquidBlock;
import com.latexcraft.v2.nature.LatexFluidLogMigrationHandler;
import com.latexcraft.v2.tree.ModLatexTreeV2;
import com.latexcraft.v3.ModV3Bootstrap;
import com.latexcraft.v3.client.ModV3ClientBootstrap;
import com.mojang.logging.LogUtils;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;

/**
 * LatexCraft mod entry point for Minecraft 26.4 / NeoForge 26.4 (Java 25).
 */
@Mod(ModIds.MOD_ID)
public final class LatexCraft {
    public static final String MOD_ID = ModIds.MOD_ID;
    public static final Logger LOGGER = LogUtils.getLogger();

    public LatexCraft(IEventBus modEventBus, ModContainer modContainer) {
        ModRegistries.registerAll(modEventBus);
        ModV3Bootstrap.registerAll(modEventBus);

        modContainer.registerConfig(net.neoforged.fml.config.ModConfig.Type.LOCAL, ModConfig.COMMON_SPEC);
        modContainer.registerConfig(net.neoforged.fml.config.ModConfig.Type.CLIENT, ModConfig.CLIENT_SPEC);
        modEventBus.addListener(ModConfig::onConfigEvent);

        // Common mod-bus capabilities, network payloads, and optional Curios registration
        modEventBus.addListener(FluidRegistry::registerCapabilities);
        modEventBus.addListener(MachineRegistry::registerCapabilities);
        modEventBus.addListener(LeashRegistry::registerPayloads);
        CuriosCompat.registerCurios(modEventBus);

        // Wave-5 / v2.0 entity attributes & spawn placements
        // (ModMobDroneV2 + Pack A/B predators register their own listeners inside their respective register() calls)
        modEventBus.addListener(ModMobGooV2::registerAttributes);
        modEventBus.addListener(ModMobGooV2::registerSpawnPlacements);
        modEventBus.addListener(ModMobCultistV2::registerAttributes);
        modEventBus.addListener(ModMobCultistV2::registerSpawnPlacements);
        modEventBus.addListener(ModBossLeviathanV2::registerAttributes);

        // Wave-5 / v2.0 NeoForge game-bus event hooks (effects, canopy aura, fluid debounce cleanup, /latexdim command)
        ModEffectsV2.registerEvents(NeoForge.EVENT_BUS);
        ModLatexTreeV2.registerEvents(NeoForge.EVENT_BUS);
        V2LiquidBlock.registerEvents(NeoForge.EVENT_BUS);
        LatexFluidLogMigrationHandler.registerEvents(NeoForge.EVENT_BUS);
        ModDimensionV2.registerGameEvents(NeoForge.EVENT_BUS);
        ModV3Bootstrap.registerGameEvents(NeoForge.EVENT_BUS);

        // Client-only rendering, HUD, fluid visuals, FBX wearables, shader polish, and keybinds (guarded by Dist.CLIENT)
        if (FMLEnvironment.getDist().isClient()) {
            LatexClientSetup.initClient(modEventBus);
            LatexV2ClientSetup.initClient(modEventBus);
            LatexFbxPolishInit.initClient(modEventBus, modContainer);
            ModV3ClientBootstrap.initClient(modEventBus);
        }

        boolean hasIf = ModList.get().isLoaded(ModIds.MOD_INDUSTRIAL_FOREGOING);
        boolean hasCurios = ModList.get().isLoaded(ModIds.MOD_CURIOS);
        boolean hasFbxSkins = ModList.get().isLoaded(ModIds.MOD_FBXSKINS);
        boolean hasJei = ModList.get().isLoaded(ModIds.MOD_JEI);
        LOGGER.info(
                "LatexCraft initialized (optional compat: industrialforegoing={}, curios={}, fbxskins={}, jei={})",
                hasIf,
                hasCurios,
                hasFbxSkins,
                hasJei
        );
    }
}
