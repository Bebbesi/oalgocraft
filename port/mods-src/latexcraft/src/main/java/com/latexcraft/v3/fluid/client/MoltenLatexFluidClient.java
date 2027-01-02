package com.latexcraft.v3.fluid.client;

import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import com.latexcraft.v3.fluid.MoltenLatexFluidType;
import net.minecraft.client.Camera;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.block.FluidModel;
import net.minecraft.client.renderer.fog.FogData;
import net.minecraft.client.renderer.fog.environment.FogEnvironment;
import net.minecraft.client.resources.model.sprite.Material;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.RegisterFluidModelsEvent;
import net.neoforged.neoforge.client.extensions.common.IClientFluidExtensions;
import net.neoforged.neoforge.client.extensions.common.RegisterClientExtensionsEvent;
import net.neoforged.neoforge.client.fluid.FluidTintSources;
import org.joml.Vector4f;
import org.jspecify.annotations.Nullable;

/**
 * Client-only rendering, animated sprite bindings, and volcanic obsidian-crimson submerged fog
 * extensions for Molten Black Latex Lava ({@code latexcraft:molten_latex}).
 *
 * <p>Strictly isolated under {@code com.latexcraft.v3.fluid.client} so common/server classes in
 * {@code com.latexcraft.v3.fluid} have zero {@code net.minecraft.client.*} imports. Wired solely
 * on {@code Dist.CLIENT} via {@code ModV3ClientBootstrap}.
 */
public final class MoltenLatexFluidClient {
    private static final IClientFluidExtensions CLIENT_EXTENSIONS = new IClientFluidExtensions() {
        @Override
        public void modifyFogColor(
                Camera camera,
                float partialTick,
                ClientLevel level,
                int renderDistance,
                float darkenWorldAmount,
                Vector4f fluidFogColor
        ) {
            // Molten latex is strongly self-illuminated, so keep crimson glow vivid even in deep caverns.
            float brightness = Math.max(0.65f, 1.0f - darkenWorldAmount * 0.25f);
            fluidFogColor.set(
                    MoltenLatexFluidType.FOG_RED * brightness,
                    MoltenLatexFluidType.FOG_GREEN * brightness,
                    MoltenLatexFluidType.FOG_BLUE * brightness,
                    MoltenLatexFluidType.FOG_ALPHA
            );
        }

        @Override
        public void modifyFogRender(
                Camera camera,
                @Nullable FogEnvironment environment,
                float renderDistance,
                float partialTick,
                FogData fogData
        ) {
            fogData.environmentalStart = MoltenLatexFluidType.FOG_START_DISTANCE;
            fogData.environmentalEnd = MoltenLatexFluidType.FOG_END_DISTANCE;
            fogData.renderDistanceStart = MoltenLatexFluidType.FOG_START_DISTANCE;
            fogData.renderDistanceEnd = MoltenLatexFluidType.FOG_END_DISTANCE;
        }
    };

    private MoltenLatexFluidClient() {}

    /** Canonical V3 client bootstrap entry point called by {@code ModV3ClientBootstrap}. */
    public static void initClient(IEventBus modEventBus) {
        registerClientEvents(modEventBus);
    }

    /** Registers molten black latex client fluid extensions and MC 26.4 fluid models. */
    public static void registerClientEvents(IEventBus modEventBus) {
        modEventBus.addListener(MoltenLatexFluidClient::onRegisterClientExtensions);
        modEventBus.addListener(MoltenLatexFluidClient::onRegisterFluidModels);
    }

    public static void onRegisterClientExtensions(RegisterClientExtensionsEvent event) {
        event.registerFluid(
                CLIENT_EXTENSIONS,
                ModMoltenFluidV3.MOLTEN_LATEX.get(),
                ModMoltenFluidV3.MOLTEN_LATEX_FLOWING.get()
        );
    }

    public static void onRegisterFluidModels(RegisterFluidModelsEvent event) {
        FluidModel.Unbaked moltenModel = new FluidModel.Unbaked(
                new Material(MoltenLatexFluidType.STILL_TEXTURE),
                new Material(MoltenLatexFluidType.FLOWING_TEXTURE),
                null,
                FluidTintSources.constant(MoltenLatexFluidType.SPRITE_TINT_ARGB)
        );
        event.register(ModMoltenFluidV3.MOLTEN_LATEX, moltenModel);
        event.register(ModMoltenFluidV3.MOLTEN_LATEX_FLOWING, moltenModel);
    }
}
