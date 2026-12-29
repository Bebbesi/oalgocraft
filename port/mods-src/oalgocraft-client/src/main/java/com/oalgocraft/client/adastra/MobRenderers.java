package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import java.util.function.BiConsumer;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.state.HoglinRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.monster.hoglin.HoglinBase;

/** Ad Astra mobs that need nothing but a texture and an animation. The animations are the ones of the 1.21.1 mod. */
final class MobRenderers {
    private static final String[] BACK_ARMS = {"backarm1", "backarm2", "backarm3", "backarm4"};
    private static final String[] CRAWLER_LEGS = {"leg1", "leg2", "leg3", "leg4"};

    private MobRenderers() {}

    static EntityRenderer<Mob, ?> corruptedLunarian(EntityRendererProvider.Context context) {
        return new Simple(context, "corrupted_lunarian", "mob/lunarian/corrupted_lunarian", 0.5F, (root, state) -> {
            float walk = state.walkAnimationPos;
            float speed = state.walkAnimationSpeed;
            float sway = Mth.cos(state.ageInTicks * 0.04F) * 0.04F + 0.04F;
            look(root.getChild("head"), state);
            root.getChild("leg0").xRot = -Mth.cos(walk) * speed;
            root.getChild("leg1").xRot = Mth.cos(walk) * speed;
            ModelPart arms = root.getChild("arms");
            float armReach = 30F * Mth.DEG_TO_RAD;
            arms.getChild("arm1").setRotation(armReach + sway, 0, sway);
            arms.getChild("arm2").setRotation(armReach - sway, 0, -sway);
            ModelPart backArms = root.getChild("extra_arms");
            float backRot = Mth.cos(walk * 0.3662F + Mth.PI) * speed / 2;
            for (String arm : BACK_ARMS) {
                backArms.getChild(arm).yRot = backRot;
            }
        });
    }

    static EntityRenderer<Mob, ?> starCrawler(EntityRendererProvider.Context context) {
        return new Simple(context, "star_crawler", "mob/star_crawler", 0, (root, state) -> {
            float angle = Mth.cos(state.walkAnimationPos * 0.6662F) * state.walkAnimationSpeed;
            for (String leg : CRAWLER_LEGS) root.getChild(leg).yRot = angle;
        });
    }

    static EntityRenderer<Mob, ?> martianRaptor(EntityRendererProvider.Context context) {
        return new Simple(context, "martian_raptor", "mob/martian_raptor", 0.5F, (root, state) -> {
            look(root.getChild("body").getChild("head"), state);
            root.getChild("left_leg").xRot = -Mth.cos(state.walkAnimationPos) * state.walkAnimationSpeed;
            root.getChild("right_leg").xRot = Mth.cos(state.walkAnimationPos) * state.walkAnimationSpeed;
        });
    }

    static EntityRenderer<Mob, ?> mogler(EntityRendererProvider.Context context, String name) {
        return new Mogler(context, name);
    }

    static void look(ModelPart head, LivingEntityRenderState state) {
        head.yRot = state.yRot * Mth.DEG_TO_RAD;
        head.xRot = state.xRot * Mth.DEG_TO_RAD;
    }

    /** Babies have no model of their own in Ad Astra, they are half as large. */
    abstract static class Base<T extends Mob, S extends LivingEntityRenderState> extends MobRenderer<T, S, PartModel<S>> {
        Base(EntityRendererProvider.Context context, String layer, float shadow, BiConsumer<ModelPart, S> animation) {
            super(context, new PartModel<>(context.bakeLayer(VehicleRenderer.layer(layer)), animation), shadow);
        }

        static Identifier texture(String name) {
            return Identifier.fromNamespaceAndPath("ad_astra", "textures/entity/" + name + ".png");
        }

        @Override
        protected void scale(S state, PoseStack pose) {
            if (state.isBaby) pose.scale(0.5F, 0.5F, 0.5F);
        }

        @Override
        protected float getShadowRadius(S state) {
            return super.getShadowRadius(state) * (state.isBaby ? 0.5F : 1);
        }
    }

    private static final class Simple extends Base<Mob, LivingEntityRenderState> {
        private final Identifier texture;

        Simple(EntityRendererProvider.Context context, String layer, String texture, float shadow,
               BiConsumer<ModelPart, LivingEntityRenderState> animation) {
            super(context, layer, shadow, animation);
            this.texture = texture(texture);
        }

        @Override
        public LivingEntityRenderState createRenderState() {
            return new LivingEntityRenderState();
        }

        @Override
        public Identifier getTextureLocation(LivingEntityRenderState state) {
            return this.texture;
        }
    }

    private static final class Mogler extends Base<Mob, HoglinRenderState> {
        private final Identifier texture;

        Mogler(EntityRendererProvider.Context context, String name) {
            super(context, "mogler", 0.7F, (root, state) -> {
                ModelPart head = root.getChild("head");
                head.yRot = state.yRot * Mth.DEG_TO_RAD;
                float attack = 1 - Mth.abs(10 - 2 * state.attackAnimationRemainingTicks) / 10F;
                head.xRot = Mth.lerp(attack, 0, -1.14906584F);
                float right = Mth.cos(state.walkAnimationPos) * 1.2F * state.walkAnimationSpeed;
                root.getChild("right_front_leg").xRot = right;
                root.getChild("right_back_leg").xRot = right;
                root.getChild("left_front_leg").xRot = -right;
                root.getChild("left_back_leg").xRot = -right;
            });
            this.texture = texture("mob/" + name);
        }

        @Override
        public HoglinRenderState createRenderState() {
            return new HoglinRenderState();
        }

        @Override
        public void extractRenderState(Mob entity, HoglinRenderState state, float partialTick) {
            super.extractRenderState(entity, state, partialTick);
            if (entity instanceof HoglinBase hoglin) {
                state.attackAnimationRemainingTicks = hoglin.getAttackAnimationRemainingTicks();
            }
        }

        @Override
        public Identifier getTextureLocation(HoglinRenderState state) {
            return this.texture;
        }
    }
}
