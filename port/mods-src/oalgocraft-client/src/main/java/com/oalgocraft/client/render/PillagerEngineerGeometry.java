package com.oalgocraft.client.render;

import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;

/**
 * Reconstructs the 14-cube 128x128 {@link LayerDefinition} for Create Aeronautics Structures'
 * {@code cr_aero_structures:pillager_engineer}.
 *
 * <p>The upstream {@code PillagerEngineerModel.createBodyLayer()} emitted empty
 * {@link CubeListBuilder#create()} blocks for all 6 bones because
 * {@code assets/cr_aero_structures/geo/entity/pillager_engineer.geo.json} stored per-face UV maps
 * instead of box-UV {@code [u, v]} arrays, rendering the entity completely invisible.
 */
public final class PillagerEngineerGeometry {
    public static final int TEXTURE_WIDTH = 128;
    public static final int TEXTURE_HEIGHT = 128;

    private PillagerEngineerGeometry() {}

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(-4.0F, -10.0F, -4.0F, 8.0F, 10.0F, 8.0F)
                        .texOffs(0, 19)
                        .addBox(-4.0F, -10.0F, -4.0F, 8.0F, 10.0F, 8.0F, new CubeDeformation(0.3F))
                        .texOffs(34, 72)
                        .addBox(-1.0F, -3.0F, -6.0F, 2.0F, 4.0F, 2.0F),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(33, 0)
                        .addBox(-4.0F, -24.0F, -3.0F, 8.0F, 14.0F, 6.0F)
                        .texOffs(89, 0)
                        .addBox(-4.0F, -24.0F, -3.0F, 8.0F, 17.0F, 6.0F, new CubeDeformation(0.3F)),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 38)
                        .addBox(-4.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F)
                        .texOffs(59, 55)
                        .addBox(-4.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F, new CubeDeformation(0.3F))
                        .texOffs(62, 26)
                        .addBox(-2.5F, 9.0F, -1.0F, 1.0F, 1.0F, 1.0F),
                PartPose.offset(-4.0F, 1.0F, 0.0F));

        rightArm.addOrReplaceChild(
                "item",
                CubeListBuilder.create(),
                PartPose.offset(-2.5F, 9.5F, -1.0F));

        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(17, 38)
                        .addBox(0.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F)
                        .texOffs(62, 0)
                        .addBox(0.0F, -1.0F, -2.0F, 4.0F, 12.0F, 4.0F, new CubeDeformation(0.3F)),
                PartPose.offset(4.0F, 1.0F, 0.0F));

        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(34, 38)
                        .addBox(-2.0F, 2.0F, -2.0F, 4.0F, 10.0F, 4.0F)
                        .texOffs(25, 55)
                        .addBox(-2.0F, 2.0F, -2.0F, 4.0F, 10.0F, 4.0F, new CubeDeformation(0.3F)),
                PartPose.offset(-2.0F, 12.0F, 0.0F));

        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(51, 38)
                        .addBox(-2.0F, 2.0F, -2.0F, 4.0F, 10.0F, 4.0F)
                        .texOffs(42, 55)
                        .addBox(-2.0F, 2.0F, -2.0F, 4.0F, 10.0F, 4.0F, new CubeDeformation(0.3F)),
                PartPose.offset(2.0F, 12.0F, 0.0F));

        return LayerDefinition.create(mesh, TEXTURE_WIDTH, TEXTURE_HEIGHT);
    }
}
