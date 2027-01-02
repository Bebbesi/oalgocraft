package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.v3.mob.fanatic.FanaticChoristerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_fanatic_chorister} with emissive
 * magenta-crimson respirator lenses, voice grille, liturgical stole runes, and glowing censer core.
 */
public final class FanaticChoristerRenderer
        extends MobRenderer<FanaticChoristerEntity, FanaticChoristerRenderState, FanaticChoristerModel> {

    public static final Identifier TEXTURE = FanaticChoristerModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = FanaticChoristerModel.EMISSIVE_TEXTURE_LOCATION;

    public FanaticChoristerRenderer(EntityRendererProvider.Context context) {
        super(context, new FanaticChoristerModel(context.bakeLayer(FanaticChoristerModel.LAYER_LOCATION)), 0.54F);
        final RenderType emissiveType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveType;
            }
        });
    }

    @Override
    public FanaticChoristerRenderState createRenderState() {
        return new FanaticChoristerRenderState();
    }

    @Override
    public void extractRenderState(
            FanaticChoristerEntity entity, FanaticChoristerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.hymnProgress = entity.getHymnProgress(partialTick);
        state.orbProgress = entity.getOrbProgress(partialTick);
        state.censerSwingProgress = entity.getCenserSwingProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(FanaticChoristerRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(FanaticChoristerEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        boolean casting = entity.isHymnCasting() || entity.isOrbCasting();
        return Math.max(base, casting ? 8 : 4);
    }
}
