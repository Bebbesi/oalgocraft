package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.VolcanicImmunityHelper;
import com.latexcraft.v3.mob.volcanic.VolcanicMobsIds;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Bespoke MC 26.4 {@link EntityModel} for {@code latexcraft:v3_volcanic_magma_slime} (64x64
 * zero-overlap Box-UV, 12 cubes).
 *
 * <p>Glossy pitch-black molten-veined latex dome with bubbling dorsal blisters, glowing incandescent
 * inner magma core, fiery eyes/maw, and 4 elastic dripping latex skirt tendrils that squash and
 * stretch dynamically on every bounce.
 */
public final class VolcanicMagmaSlimeModel extends EntityModel<VolcanicMagmaSlimeRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(VolcanicMobsIds.id(VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME), "main");

    public static final Identifier TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME + "_emissive.png");

    private final ModelPart body;
    private final ModelPart core;
    private final ModelPart dripFL;
    private final ModelPart dripFR;
    private final ModelPart dripBL;
    private final ModelPart dripBR;
    private final ModelPart blisterL;
    private final ModelPart blisterR;

    public VolcanicMagmaSlimeModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.core = this.body.getChild("core");
        this.dripFL = this.body.getChild("drip_fl");
        this.dripFR = this.body.getChild("drip_fr");
        this.dripBL = this.body.getChild("drip_bl");
        this.dripBR = this.body.getChild("drip_br");
        this.blisterL = this.body.getChild("blister_l");
        this.blisterR = this.body.getChild("blister_r");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Bottom-anchored at Y=24.0 so squash/stretch expands cleanly on the ground plane
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -13.0F, -7.0F, 14.0F, 13.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(0, 27).addBox(-5.0F, -15.0F, -5.0F, 10.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(40, 27).addBox(2.0F, -9.5F, -7.6F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(48, 27).addBox(-5.0F, -9.5F, -7.6F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(40, 31).addBox(-3.0F, -5.0F, -7.4F, 6.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 24.0F, 0.0F)
        );

        body.addOrReplaceChild(
                "core",
                CubeListBuilder.create()
                        .texOffs(0, 39).addBox(-4.0F, -4.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -6.5F, 0.0F)
        );

        body.addOrReplaceChild(
                "drip_fl",
                CubeListBuilder.create()
                        .texOffs(32, 39).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(6.5F, -4.0F, -6.5F)
        );
        body.addOrReplaceChild(
                "drip_fr",
                CubeListBuilder.create()
                        .texOffs(40, 39).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-6.5F, -4.0F, -6.5F)
        );
        body.addOrReplaceChild(
                "drip_bl",
                CubeListBuilder.create()
                        .texOffs(48, 39).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(6.5F, -4.0F, 6.5F)
        );
        body.addOrReplaceChild(
                "drip_br",
                CubeListBuilder.create()
                        .texOffs(56, 39).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(-6.5F, -4.0F, 6.5F)
        );

        body.addOrReplaceChild(
                "blister_l",
                CubeListBuilder.create()
                        .texOffs(32, 46).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(3.5F, -14.5F, 2.0F)
        );
        body.addOrReplaceChild(
                "blister_r",
                CubeListBuilder.create()
                        .texOffs(44, 46).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-3.5F, -14.0F, -2.5F)
        );

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(VolcanicMagmaSlimeRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float hScale = VolcanicImmunityHelper.computeSlimeHorizontalScale(
                state.squashProgress, state.airborne, age);
        float vScale = 1.0F / (hScale * hScale);

        this.body.xScale = hScale;
        this.body.zScale = hScale;
        this.body.yScale = Math.clamp(vScale, 0.62F, 1.38F);

        // Pulsating inner volcanic core & bubbling blisters
        float pulse = 1.0F + Mth.sin(age * 0.24F) * 0.09F;
        this.core.xScale = pulse;
        this.core.yScale = pulse;
        this.core.zScale = pulse;

        float b1 = 1.0F + Mth.sin(age * 0.30F) * 0.16F;
        float b2 = 1.0F + Mth.cos(age * 0.27F) * 0.16F;
        this.blisterL.yScale = b1;
        this.blisterR.yScale = b2;

        // Elastic oozing skirt jiggle
        float jiggle = Mth.sin(age * 0.34F) * 0.14F + (state.airborne ? 0.22F : 0.0F);
        this.dripFL.zRot = -jiggle;
        this.dripFR.zRot = jiggle;
        this.dripBL.zRot = -jiggle * 0.85F;
        this.dripBR.zRot = jiggle * 0.85F;
    }
}
