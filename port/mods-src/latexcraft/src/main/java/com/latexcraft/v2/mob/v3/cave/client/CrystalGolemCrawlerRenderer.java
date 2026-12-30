package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.CrystalGolemCrawlerEntity;

import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:crystal_golem_crawler} with radiant emissive
 * dorsal amethyst crystal cluster, visor eyes, and knuckle rune overlay.
 */
public class CrystalGolemCrawlerRenderer
        extends MobRenderer<CrystalGolemCrawlerEntity, CrystalGolemCrawlerRenderState, CrystalGolemCrawlerModel> {

    public static final Identifier TEXTURE = CrystalGolemCrawlerModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = CrystalGolemCrawlerModel.EMISSIVE_TEXTURE_LOCATION;

    public CrystalGolemCrawlerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CrystalGolemCrawlerModel(context.bakeLayer(CrystalGolemCrawlerModel.LAYER_LOCATION)),
                0.85F);
        final RenderType emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveRenderType;
            }
        });
    }

    @Override
    public CrystalGolemCrawlerRenderState createRenderState() {
        return new CrystalGolemCrawlerRenderState();
    }

    @Override
    public void extractRenderState(
            CrystalGolemCrawlerEntity entity,
            CrystalGolemCrawlerRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.slamProgress = entity.getSlamProgress(partialTick);
        state.poundProgress = entity.getPoundProgress(partialTick);
        state.poundLeft = entity.isPoundLeft();
        state.crystalCharged = entity.isCrystalCharged();
    }

    @Override
    public Identifier getTextureLocation(CrystalGolemCrawlerRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(CrystalGolemCrawlerEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.isCrystalCharged() ? 10 : 6);
    }
}
