package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.v3.mob.fanatic.FanaticCenobiteWardenEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_fanatic_cenobite_warden} with emissive
 * crimson furnace visor slit, reliquary cuirass core, shield sigil, and heated flail bands.
 */
public final class FanaticCenobiteWardenRenderer
        extends MobRenderer<
                FanaticCenobiteWardenEntity,
                FanaticCenobiteWardenRenderState,
                FanaticCenobiteWardenModel> {

    public static final Identifier TEXTURE = FanaticCenobiteWardenModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = FanaticCenobiteWardenModel.EMISSIVE_TEXTURE_LOCATION;

    public FanaticCenobiteWardenRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new FanaticCenobiteWardenModel(context.bakeLayer(FanaticCenobiteWardenModel.LAYER_LOCATION)),
                0.76F);
        final RenderType emissiveType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveType;
            }
        });
    }

    @Override
    public FanaticCenobiteWardenRenderState createRenderState() {
        return new FanaticCenobiteWardenRenderState();
    }

    @Override
    public void extractRenderState(
            FanaticCenobiteWardenEntity entity,
            FanaticCenobiteWardenRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.windupProgress = entity.getWindupProgress(partialTick);
        state.meleeProgress = entity.getMeleeProgress(partialTick);
        state.slamImpactProgress = entity.getSlamImpactProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(FanaticCenobiteWardenRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(FanaticCenobiteWardenEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.isSlamWindup() ? 8 : 4);
    }
}
