package com.oalgocraft.client.adastra;

import earth.terrarium.adastra.common.entities.mob.GlacianRam;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.SheepRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

final class GlacianRamRenderer extends MobRenderers.Base<GlacianRam, SheepRenderState> {
    private static final Identifier TEXTURE = texture("mob/glacian_ram/glacian_ram");
    private static final Identifier SHEARED = texture("mob/glacian_ram/sheared_glacian_ram");

    GlacianRamRenderer(EntityRendererProvider.Context context) {
        super(context, "glacian_ram", 0.7F, (root, state) -> {
            ModelPart head = root.getChild("head");
            head.y = 12 + state.headEatPositionScale * 9;
            head.z = -2;
            head.xRot = state.headEatAngleScale;
            head.yRot = (state.yRot + 180) * Mth.DEG_TO_RAD; // the head of this model is made the wrong way round
            float angle = Mth.cos(state.walkAnimationPos * 0.6662F) * 1.4F * state.walkAnimationSpeed;
            root.getChild("right_hind_leg").xRot = angle;
            root.getChild("left_hind_leg").xRot = -angle;
            root.getChild("right_front_leg").xRot = -angle;
            root.getChild("left_front_leg").xRot = angle;
        });
    }

    @Override
    public SheepRenderState createRenderState() {
        return new SheepRenderState();
    }

    @Override
    public void extractRenderState(GlacianRam entity, SheepRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.isSheared = entity.isSheared();
        state.headEatPositionScale = entity.getNeckAngle(partialTick);
        state.headEatAngleScale = entity.getHeadAngle(partialTick);
    }

    @Override
    public Identifier getTextureLocation(SheepRenderState state) {
        return state.isSheared ? SHEARED : TEXTURE;
    }
}
