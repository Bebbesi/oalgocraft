package com.latexcraft.v2.fluid.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import net.minecraft.client.Camera;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.block.FluidModel;
import net.minecraft.client.renderer.fog.FogData;
import net.minecraft.client.renderer.fog.environment.FogEnvironment;
import net.minecraft.client.resources.model.sprite.Material;
import net.minecraft.resources.Identifier;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.RegisterFluidModelsEvent;
import net.neoforged.neoforge.client.extensions.common.IClientFluidExtensions;
import net.neoforged.neoforge.client.extensions.common.RegisterClientExtensionsEvent;
import net.neoforged.neoforge.client.fluid.FluidTintSources;
import org.joml.Vector4f;
import org.jspecify.annotations.Nullable;

/**
 * Client-only rendering, animated sprite bindings, and underwater fog extensions for all 3
 * LatexCraft v2.0 fluids ({@code black_liquid_latex}, {@code white_liquid_latex},
 * {@code liquid_goo}).
 *
 * <p>Isolated under {@code com.latexcraft.v2.fluid.client} so common/server classes in
 * {@code com.latexcraft.v2.fluid} contain zero {@code net.minecraft.client.*} imports. Must ONLY
 * be wired on {@code Dist.CLIENT}.
 */
public final class ModFluidsV2Client {
    public static final Identifier BLACK_LATEX_STILL_TEXTURE =
            ModIdsV2.id("block/black_liquid_latex_still");
    public static final Identifier BLACK_LATEX_FLOW_TEXTURE =
            ModIdsV2.id("block/black_liquid_latex_flow");

    public static final Identifier WHITE_LATEX_STILL_TEXTURE =
            ModIdsV2.id("block/white_liquid_latex_still");
    public static final Identifier WHITE_LATEX_FLOW_TEXTURE =
            ModIdsV2.id("block/white_liquid_latex_flow");

    public static final Identifier LIQUID_GOO_STILL_TEXTURE =
            ModIdsV2.id("block/liquid_goo_still");
    public static final Identifier LIQUID_GOO_FLOW_TEXTURE =
            ModIdsV2.id("block/liquid_goo_flow");

    /** Neutral white tint so pre-colored animated fluid spritesheets preserve full gloss & hue. */
    private static final int NEUTRAL_SPRITE_TINT_ARGB = 0xFFFFFFFF;

    private static final IClientFluidExtensions BLACK_LATEX_EXTENSIONS =
            createFogExtensions(0.078f, 0.086f, 0.102f, 1.0f, 0.20f, 3.8f);

    private static final IClientFluidExtensions WHITE_LATEX_EXTENSIONS =
            createFogExtensions(0.949f, 0.957f, 0.973f, 1.0f, 0.25f, 4.5f);

    private static final IClientFluidExtensions LIQUID_GOO_EXTENSIONS =
            createFogExtensions(0.280f, 0.082f, 0.420f, 1.0f, 0.15f, 3.0f);

    private ModFluidsV2Client() {}

    /**
     * Registers all v2 fluid client extensions and MC 26.4 fluid models on the mod event bus.
     */
    public static void registerClientEvents(IEventBus modEventBus) {
        modEventBus.addListener(ModFluidsV2Client::onRegisterClientExtensions);
        modEventBus.addListener(ModFluidsV2Client::onRegisterFluidModels);
    }

    public static void onRegisterClientExtensions(RegisterClientExtensionsEvent event) {
        event.registerFluid(
                BLACK_LATEX_EXTENSIONS,
                ModFluidsV2.BLACK_LIQUID_LATEX.get(),
                ModFluidsV2.BLACK_LIQUID_LATEX_FLOWING.get()
        );
        event.registerFluid(
                WHITE_LATEX_EXTENSIONS,
                ModFluidsV2.WHITE_LIQUID_LATEX.get(),
                ModFluidsV2.WHITE_LIQUID_LATEX_FLOWING.get()
        );
        event.registerFluid(
                LIQUID_GOO_EXTENSIONS,
                ModFluidsV2.LIQUID_GOO.get(),
                ModFluidsV2.LIQUID_GOO_FLOWING.get()
        );
    }

    public static void onRegisterFluidModels(RegisterFluidModelsEvent event) {
        FluidModel.Unbaked blackLatexModel = new FluidModel.Unbaked(
                new Material(BLACK_LATEX_STILL_TEXTURE),
                new Material(BLACK_LATEX_FLOW_TEXTURE),
                null,
                FluidTintSources.constant(NEUTRAL_SPRITE_TINT_ARGB)
        );
        event.register(ModFluidsV2.BLACK_LIQUID_LATEX, blackLatexModel);
        event.register(ModFluidsV2.BLACK_LIQUID_LATEX_FLOWING, blackLatexModel);

        FluidModel.Unbaked whiteLatexModel = new FluidModel.Unbaked(
                new Material(WHITE_LATEX_STILL_TEXTURE),
                new Material(WHITE_LATEX_FLOW_TEXTURE),
                null,
                FluidTintSources.constant(NEUTRAL_SPRITE_TINT_ARGB)
        );
        event.register(ModFluidsV2.WHITE_LIQUID_LATEX, whiteLatexModel);
        event.register(ModFluidsV2.WHITE_LIQUID_LATEX_FLOWING, whiteLatexModel);

        FluidModel.Unbaked liquidGooModel = new FluidModel.Unbaked(
                new Material(LIQUID_GOO_STILL_TEXTURE),
                new Material(LIQUID_GOO_FLOW_TEXTURE),
                null,
                FluidTintSources.constant(NEUTRAL_SPRITE_TINT_ARGB)
        );
        event.register(ModFluidsV2.LIQUID_GOO, liquidGooModel);
        event.register(ModFluidsV2.LIQUID_GOO_FLOWING, liquidGooModel);
    }

    private static IClientFluidExtensions createFogExtensions(
            float red,
            float green,
            float blue,
            float alpha,
            float fogStart,
            float fogEnd
    ) {
        return new IClientFluidExtensions() {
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
                fluidFogColor.set(red * brightness, green * brightness, blue * brightness, alpha);
            }

            @Override
            public void modifyFogRender(
                    Camera camera,
                    @Nullable FogEnvironment environment,
                    float renderDistance,
                    float partialTick,
                    FogData fogData
            ) {
                fogData.environmentalStart = fogStart;
                fogData.environmentalEnd = fogEnd;
                fogData.renderDistanceStart = fogStart;
                fogData.renderDistanceEnd = fogEnd;
            }
        };
    }
}
