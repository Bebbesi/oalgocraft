package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.ChromeDroneAutomatonEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/** MC 26.4 renderer for {@code latexcraft:v3_chrome_drone_automaton} with constructor-cached emissive layer. */
public final class ChromeDroneAutomatonRenderer
        extends MobRenderer<ChromeDroneAutomatonEntity, ChromeDroneAutomatonRenderState, ChromeDroneAutomatonModel> {

    public ChromeDroneAutomatonRenderer(EntityRendererProvider.Context context) {
        super(context, new ChromeDroneAutomatonModel(context.bakeLayer(ChromeDroneAutomatonModel.LAYER_LOCATION)), 0.42F);
        this.addLayer(new DroneEmissiveLayer(this));
    }

    @Override
    public ChromeDroneAutomatonRenderState createRenderState() {
        return new ChromeDroneAutomatonRenderState();
    }

    @Override
    public void extractRenderState(
            ChromeDroneAutomatonEntity entity, ChromeDroneAutomatonRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.lockingOn = entity.isLockingOn();
        state.recoilTicks = entity.getRecoilTicks();
    }

    @Override
    public Identifier getTextureLocation(ChromeDroneAutomatonRenderState state) {
        return ChromeDroneAutomatonModel.TEXTURE_LOCATION;
    }

    @Override
    protected int getBlockLightLevel(ChromeDroneAutomatonEntity entity, BlockPos pos) {
        int floor = entity.isLockingOn() ? 13 : 9;
        return Math.max(super.getBlockLightLevel(entity, pos), floor);
    }

    private static final class DroneEmissiveLayer
            extends EyesLayer<ChromeDroneAutomatonRenderState, ChromeDroneAutomatonModel> {
        private final RenderType emissiveRenderType;

        DroneEmissiveLayer(RenderLayerParent<ChromeDroneAutomatonRenderState, ChromeDroneAutomatonModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(ChromeDroneAutomatonModel.EMISSIVE_TEXTURE_LOCATION);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
