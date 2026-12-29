package com.latexcraft.fluid.client;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.fluid.LiquidLatexFluidType;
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
 * Client-only rendering & fog extensions for {@link com.latexcraft.fluid.LiquidLatexFluid}.
 *
 * <p>Isolated under {@code com.latexcraft.fluid.client} so common/server classes in
 * {@code com.latexcraft.fluid} contain zero {@code net.minecraft.client.*} imports. Must ONLY be
 * wired on {@code Dist.CLIENT} (e.g. from {@code LatexClientSetup} or a client-dist guard in
 * {@code LatexCraft}).
 */
public final class LiquidLatexFluidClient {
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
            float brightness = Math.max(0.25f, 1.0f - darkenWorldAmount * 0.6f);
            fluidFogColor.set(
                    LiquidLatexFluidType.FOG_RED * brightness,
                    LiquidLatexFluidType.FOG_GREEN * brightness,
                    LiquidLatexFluidType.FOG_BLUE * brightness,
                    LiquidLatexFluidType.FOG_ALPHA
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
            fogData.environmentalStart = LiquidLatexFluidType.FOG_START_DISTANCE;
            fogData.environmentalEnd = LiquidLatexFluidType.FOG_END_DISTANCE;
            fogData.renderDistanceStart = LiquidLatexFluidType.FOG_START_DISTANCE;
            fogData.renderDistanceEnd = LiquidLatexFluidType.FOG_END_DISTANCE;
        }
    };

    private LiquidLatexFluidClient() {}

    /**
     * Registers liquid latex client extensions and MC 26.4 fluid models on the mod event bus.
     */
    public static void registerClientEvents(IEventBus modEventBus) {
        modEventBus.addListener(LiquidLatexFluidClient::onRegisterClientExtensions);
        modEventBus.addListener(LiquidLatexFluidClient::onRegisterFluidModels);
    }

    public static void onRegisterClientExtensions(RegisterClientExtensionsEvent event) {
        event.registerFluid(
                CLIENT_EXTENSIONS,
                FluidRegistry.LIQUID_LATEX.get(),
                FluidRegistry.LIQUID_LATEX_FLOWING.get()
        );
    }

    public static void onRegisterFluidModels(RegisterFluidModelsEvent event) {
        FluidModel.Unbaked latexModel = new FluidModel.Unbaked(
                new Material(LiquidLatexFluidType.STILL_TEXTURE),
                new Material(LiquidLatexFluidType.FLOWING_TEXTURE),
                null,
                FluidTintSources.constant(LiquidLatexFluidType.CREAMY_TINT_ARGB)
        );
        event.register(FluidRegistry.LIQUID_LATEX, latexModel);
        event.register(FluidRegistry.LIQUID_LATEX_FLOWING, latexModel);
    }
}
