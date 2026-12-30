package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import java.util.function.BiConsumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.Entity;

/** Draws the rockets, the rover and the lander. */
abstract class VehicleRenderer<T extends Entity> extends EntityRenderer<T, VehicleRenderer.State> {
    private final PartModel<State> model;
    private final Identifier texture;

    VehicleRenderer(EntityRendererProvider.Context context, String layer, String texture, float shadow,
                    BiConsumer<ModelPart, State> animation) {
        super(context);
        this.shadowRadius = shadow;
        this.model = new PartModel<>(context.bakeLayer(layer(layer)), animation);
        this.texture = Identifier.fromNamespaceAndPath("ad_astra", "textures/entity/" + texture + ".png");
    }

    static ModelLayerLocation layer(String name) {
        return new ModelLayerLocation(Identifier.fromNamespaceAndPath("ad_astra", name), "main");
    }

    @Override
    public State createRenderState() {
        return new State();
    }

    @Override
    public void extractRenderState(T entity, State state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.yRot = Mth.rotLerp(partialTick, entity.yRotO, entity.getYRot());
        state.xRot = Mth.lerp(partialTick, entity.xRotO, entity.getXRot());
    }

    @Override
    public void submit(State state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
        super.submit(state, pose, collector, camera);
        pose.pushPose();
        pose.translate(0, 1.55F, 0);
        pose.rotateDegrees(Axis.YP, 180 - state.yRot);
        pose.rotateDegrees(Axis.ZP, -state.xRot);
        pose.scale(-1, -1, 1);
        collector.submitModel(this.model, state, pose, this.model.renderType(this.texture), state.lightCoords,
                OverlayTexture.NO_OVERLAY, state.outlineColor);
        pose.popPose();
    }

    static final class State extends EntityRenderState {
        float yRot;
        float xRot;
        float wheelXRot;
        float wheelYRot;
    }

    static final class Rocket extends VehicleRenderer<earth.terrarium.adastra.common.entities.vehicles.Rocket> {
        Rocket(EntityRendererProvider.Context context, String name) {
            super(context, name, "rocket/" + name, 0.5F, (_, _) -> {});
        }

        @Override
        public void extractRenderState(earth.terrarium.adastra.common.entities.vehicles.Rocket rocket, State state,
                                       float partialTick) {
            super.extractRenderState(rocket, state, partialTick);
            if ((rocket.isLaunching() || rocket.hasLaunched()) && !Minecraft.getInstance().isPaused()) {
                state.yRot += (float) (rocket.level().getRandom().nextGaussian() * 0.3);
            }
        }
    }

    static final class Rover extends VehicleRenderer<earth.terrarium.adastra.common.entities.vehicles.Rover> {
        private static final String[] WHEELS = {"Wheel1", "Wheel2", "Wheel3", "Wheel4"};

        private static BiConsumer<ModelPart, State> wheelAnimator() {
            return new BiConsumer<>() {
                private ModelPart cachedRoot;
                private ModelPart w0;
                private ModelPart w1;
                private ModelPart w2;
                private ModelPart w3;

                @Override
                public void accept(ModelPart root, State state) {
                    if (root != this.cachedRoot) {
                        ModelPart wheels = root.getChild("main").getChild("Wheels");
                        this.w0 = wheels.getChild(WHEELS[0]);
                        this.w1 = wheels.getChild(WHEELS[1]);
                        this.w2 = wheels.getChild(WHEELS[2]);
                        this.w3 = wheels.getChild(WHEELS[3]);
                        this.cachedRoot = root;
                    }
                    this.w0.xRot = state.wheelXRot;
                    this.w1.xRot = state.wheelXRot;
                    this.w2.xRot = state.wheelXRot;
                    this.w3.xRot = state.wheelXRot;
                    this.w0.yRot = state.wheelYRot;
                    this.w1.yRot = state.wheelYRot;
                }
            };
        }

        Rover(EntityRendererProvider.Context context) {
            super(context, "rover", "rover/tier_1_rover", 1, wheelAnimator());
        }

        @Override
        public void extractRenderState(earth.terrarium.adastra.common.entities.vehicles.Rover rover, State state,
                                       float partialTick) {
            super.extractRenderState(rover, state, partialTick);
            if (!Minecraft.getInstance().isPaused()) rover.wheelXRot += rover.speed() / 7.5F;
            state.wheelXRot = rover.wheelXRot;
            state.wheelYRot = Math.clamp(rover.angle() / 10, -0.3F, 0.3F) * Math.signum(rover.speed());
        }
    }

    static final class Lander extends VehicleRenderer<Entity> {
        Lander(EntityRendererProvider.Context context) {
            super(context, "lander", "lander/lander", 0.5F, (_, _) -> {});
        }
    }
}
