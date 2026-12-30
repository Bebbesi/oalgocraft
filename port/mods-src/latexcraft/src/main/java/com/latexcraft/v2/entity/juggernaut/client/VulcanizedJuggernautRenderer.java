package com.latexcraft.v2.entity.juggernaut.client;

import com.latexcraft.v2.client.model.VulcanizedJuggernautModel;
import com.latexcraft.v2.entity.juggernaut.VulcanizedJuggernautEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:vulcanized_juggernaut} with emissive visor,
 * pressure-core, and pressurized latex tank glow layer.
 */
public class VulcanizedJuggernautRenderer
        extends MobRenderer<
                VulcanizedJuggernautEntity,
                VulcanizedJuggernautRenderState,
                VulcanizedJuggernautModel<VulcanizedJuggernautRenderState>> {

    public static final Identifier TEXTURE = VulcanizedJuggernautModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = VulcanizedJuggernautModel.EMISSIVE_TEXTURE_LOCATION;

    public VulcanizedJuggernautRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VulcanizedJuggernautModel<>(context.bakeLayer(VulcanizedJuggernautModel.LAYER_LOCATION)),
                0.95F);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return RenderTypes.eyes(EMISSIVE_TEXTURE);
            }
        });
    }

    @Override
    public VulcanizedJuggernautRenderState createRenderState() {
        return new VulcanizedJuggernautRenderState();
    }

    @Override
    public void extractRenderState(
            VulcanizedJuggernautEntity entity,
            VulcanizedJuggernautRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.slamProgress = entity.getSlamProgress(partialTick);
        state.swingProgress = entity.getMeleeSwingProgress(partialTick);
        state.pressureVenting = entity.isPressureVenting();
    }

    @Override
    public Identifier getTextureLocation(VulcanizedJuggernautRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(VulcanizedJuggernautEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.isPressureVenting() ? 8 : 4);
    }
}
