package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.CreeperRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.monster.Creeper;

final class SulfurCreeperRenderer extends MobRenderers.Base<Creeper, CreeperRenderState> {
    private static final Identifier TEXTURE = texture("mob/sulfur_creeper");

    SulfurCreeperRenderer(EntityRendererProvider.Context context) {
        super(context, "sulfur_creeper", 0.5F, (root, state) -> {
            ModelPart body = root.getChild("body");
            MobRenderers.look(body.getChild("head"), state);
            float angle = Mth.cos(state.walkAnimationPos * 0.6662F) * 1.4F * state.walkAnimationSpeed;
            body.getChild("BackLeftLeg").xRot = angle;
            body.getChild("BackRightLeg").xRot = -angle;
            body.getChild("FrontLeftLeg").xRot = -angle;
            body.getChild("FrontRightLeg").xRot = angle;
        });
    }

    @Override
    public CreeperRenderState createRenderState() {
        return new CreeperRenderState();
    }

    @Override
    public void extractRenderState(Creeper entity, CreeperRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.swelling = entity.getSwelling(partialTick);
    }

    /** Same as the vanilla creeper. */
    @Override
    protected void scale(CreeperRenderState state, PoseStack pose) {
        float wobble = 1 + Mth.sin(state.swelling * 100) * state.swelling * 0.01F;
        float swelling = Math.clamp(state.swelling, 0, 1);
        swelling *= swelling;
        swelling *= swelling;
        float width = (1 + swelling * 0.4F) * wobble;
        pose.scale(width, (1 + swelling * 0.1F) / wobble, width);
    }

    @Override
    protected float getWhiteOverlayProgress(CreeperRenderState state) {
        return (int) (state.swelling * 10) % 2 == 0 ? 0 : Math.clamp(state.swelling, 0.5F, 1);
    }

    @Override
    public Identifier getTextureLocation(CreeperRenderState state) {
        return TEXTURE;
    }
}
