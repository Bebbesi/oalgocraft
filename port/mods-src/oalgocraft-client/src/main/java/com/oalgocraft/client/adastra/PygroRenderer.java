package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelLayers;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.ArmorModelSet;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.HumanoidMobRenderer;
import net.minecraft.client.renderer.entity.layers.HumanoidArmorLayer;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Mob;

/** Pygros, zombified pygros and pygro brutes. */
final class PygroRenderer extends HumanoidMobRenderer<Mob, HumanoidRenderState, HumanoidModel<HumanoidRenderState>> {
    private final Identifier texture;

    PygroRenderer(EntityRendererProvider.Context context, String name) {
        super(context, new HumanoidModel<>(withHat(context.bakeLayer(VehicleRenderer.layer(name)))), 0.5F);
        this.texture = Identifier.fromNamespaceAndPath("ad_astra", "textures/entity/mob/" + name + ".png");
        this.addLayer(new HumanoidArmorLayer<>(this,
                ArmorModelSet.bake(ModelLayers.PIGLIN_ARMOR, context.getModelSet(), HumanoidModel::new),
                context.getEquipmentRenderer()));
    }

    /** The hat is a part of the head since 1.21.2. In the models of Ad Astra it is still next to it, and empty. */
    private static ModelPart withHat(ModelPart root) {
        ModelPart head = new ModelPart(List.of(), Map.of("hat", root.getChild("hat"), "head", root.getChild("head")));
        Map<String, ModelPart> parts = new HashMap<>(Map.of("head", head));
        for (String name : List.of("body", "right_arm", "left_arm", "right_leg", "left_leg")) {
            parts.put(name, root.getChild(name));
        }
        return new ModelPart(List.of(), parts);
    }

    @Override
    public HumanoidRenderState createRenderState() {
        return new HumanoidRenderState();
    }

    @Override
    public Identifier getTextureLocation(HumanoidRenderState state) {
        return this.texture;
    }

    @Override
    protected void scale(HumanoidRenderState state, PoseStack pose) {
        if (state.isBaby) pose.scale(0.5F, 0.5F, 0.5F);
    }
}
