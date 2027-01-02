package com.latexcraft.v3.mob.aqua.reef.client;

import com.latexcraft.v3.mob.aqua.reef.GlowingSeaDragonEntity;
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
 * Sculpted MC 26.4 {@link EntityModel} for {@code latexcraft:v3_glowing_sea_dragon}
 * (128x128 non-overlapping Box UV, 30 cubes across 22 articulated bones, zero Z-fighting, zero
 * per-frame allocations).
 *
 * <p>Features an ornate miniature aquatic dragon body with prismatic ventral plates, twin tall
 * leafy dorsal sails, S-curved neck with leafy collar fronds, horned crested dragon head,
 * 2-segment sweeping leafy pectoral dragon-wings, pelvic stabilizer fronds, and a 5-segment
 * sinuous ribbon tail crowned with twin ornate caudal leaf-plumes.
 */
public final class GlowingSeaDragonModel extends EntityModel<GlowingSeaDragonRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", GlowingSeaDragonEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart dorsalSailFront;
    private final ModelPart dorsalSailRear;
    private final ModelPart neck;
    private final ModelPart collarFrondRight;
    private final ModelPart collarFrondLeft;
    private final ModelPart head;
    private final ModelPart hornRight;
    private final ModelPart hornLeft;
    private final ModelPart headCrest;
    private final ModelPart wingFinRight;
    private final ModelPart wingFinRightTip;
    private final ModelPart wingFinLeft;
    private final ModelPart wingFinLeftTip;
    private final ModelPart pelvicFinRight;
    private final ModelPart pelvicFinLeft;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart tail3;
    private final ModelPart tail4;
    private final ModelPart tail5;

    public GlowingSeaDragonModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.dorsalSailFront = this.body.getChild("dorsal_sail_front");
        this.dorsalSailRear = this.body.getChild("dorsal_sail_rear");
        this.neck = this.body.getChild("neck");
        this.collarFrondRight = this.neck.getChild("collar_frond_right");
        this.collarFrondLeft = this.neck.getChild("collar_frond_left");
        this.head = this.neck.getChild("head");
        this.hornRight = this.head.getChild("horn_right");
        this.hornLeft = this.head.getChild("horn_left");
        this.headCrest = this.head.getChild("head_crest");
        this.wingFinRight = this.body.getChild("wing_fin_right");
        this.wingFinRightTip = this.wingFinRight.getChild("wing_fin_right_tip");
        this.wingFinLeft = this.body.getChild("wing_fin_left");
        this.wingFinLeftTip = this.wingFinLeft.getChild("wing_fin_left_tip");
        this.pelvicFinRight = this.body.getChild("pelvic_fin_right");
        this.pelvicFinLeft = this.body.getChild("pelvic_fin_left");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.tail3 = this.tail2.getChild("tail_3");
        this.tail4 = this.tail3.getChild("tail_4");
        this.tail5 = this.tail4.getChild("tail_5");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sleek draconic torso + luminous ventral belly ridge + armored dorsal spine
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.5F, -2.5F, -5.0F, 5.0F, 5.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(30, 0).addBox(-1.5F, 2.55F, -4.0F, 3.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(52, 0).addBox(-1.0F, -4.55F, -4.5F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.5F, 0.0F));

        // Twin tall ornate leafy dorsal sail fins
        body.addOrReplaceChild(
                "dorsal_sail_front",
                CubeListBuilder.create()
                        .texOffs(74, 0).addBox(-0.5F, -6.0F, -2.5F, 1.0F, 6.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.6F, -1.8F, -0.18F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "dorsal_sail_rear",
                CubeListBuilder.create()
                        .texOffs(86, 0).addBox(-0.5F, -5.0F, -2.5F, 1.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.6F, 3.0F, -0.24F, 0.0F, 0.0F));

        // Arched graceful sea-dragon neck + nape ridge + leafy collar fronds
        PartDefinition neck = body.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-1.5F, -2.0F, -5.0F, 3.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(16, 16).addBox(-0.5F, -5.05F, -4.2F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.2F, -5.1F, -0.28F, 0.0F, 0.0F));

        neck.addOrReplaceChild(
                "collar_frond_right",
                CubeListBuilder.create()
                        .texOffs(26, 16).addBox(-4.0F, -1.5F, -0.5F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.6F, -0.4F, -2.6F, 0.0F, 0.55F, -0.16F));

        neck.addOrReplaceChild(
                "collar_frond_left",
                CubeListBuilder.create()
                        .texOffs(36, 16).addBox(0.0F, -1.5F, -0.5F, 4.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.6F, -0.4F, -2.6F, 0.0F, -0.55F, 0.16F));

        // Sculpted miniature aquatic dragon head, slender snout & lower jaw
        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(46, 16).addBox(-2.0F, -2.5F, -5.0F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(64, 16).addBox(-1.0F, -1.6F, -10.1F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(78, 16).addBox(-1.0F, 0.5F, -9.1F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.1F, -5.1F, 0.24F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "horn_right",
                CubeListBuilder.create()
                        .texOffs(90, 16).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.5F, -2.4F, -1.2F, 0.36F, -0.22F, 0.0F));

        head.addOrReplaceChild(
                "horn_left",
                CubeListBuilder.create()
                        .texOffs(102, 16).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.5F, -2.4F, -1.2F, 0.36F, 0.22F, 0.0F));

        head.addOrReplaceChild(
                "head_crest",
                CubeListBuilder.create()
                        .texOffs(114, 16).addBox(-0.5F, -4.0F, -1.0F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.55F, -1.5F, -0.35F, 0.0F, 0.0F));

        // 2-segment ornate leafy pectoral dragon-wings (right & left)
        PartDefinition wingRight = body.addOrReplaceChild(
                "wing_fin_right",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-7.0F, -0.5F, -2.5F, 7.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -0.6F, -1.6F, 0.06F, 0.20F, -0.08F));

        wingRight.addOrReplaceChild(
                "wing_fin_right_tip",
                CubeListBuilder.create()
                        .texOffs(24, 28).addBox(-6.0F, -0.5F, -2.0F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-7.1F, 0.0F, 0.4F));

        PartDefinition wingLeft = body.addOrReplaceChild(
                "wing_fin_left",
                CubeListBuilder.create()
                        .texOffs(44, 28).addBox(0.0F, -0.5F, -2.5F, 7.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -0.6F, -1.6F, 0.06F, -0.20F, 0.08F));

        wingLeft.addOrReplaceChild(
                "wing_fin_left_tip",
                CubeListBuilder.create()
                        .texOffs(68, 28).addBox(0.0F, -0.5F, -2.0F, 6.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(7.1F, 0.0F, 0.4F));

        // Leafy pelvic stabilizer fins
        body.addOrReplaceChild(
                "pelvic_fin_right",
                CubeListBuilder.create()
                        .texOffs(88, 28).addBox(-4.0F, -0.5F, -1.5F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 1.4F, 3.2F, 0.10F, 0.34F, 0.22F));

        body.addOrReplaceChild(
                "pelvic_fin_left",
                CubeListBuilder.create()
                        .texOffs(102, 28).addBox(0.0F, -0.5F, -1.5F, 4.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 1.4F, 3.2F, 0.10F, -0.34F, -0.22F));

        // 5-segment sinuous ribbon tail with leafy dorsal/ventral & caudal fronds
        PartDefinition tail1 = body.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.1F));

        PartDefinition tail2 = tail1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(18, 38).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(34, 38).addBox(-0.5F, -5.55F, 0.5F, 1.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.1F));

        PartDefinition tail3 = tail2.addOrReplaceChild(
                "tail_3",
                CubeListBuilder.create()
                        .texOffs(44, 38).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.1F));

        PartDefinition tail4 = tail3.addOrReplaceChild(
                "tail_4",
                CubeListBuilder.create()
                        .texOffs(60, 38).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(74, 38).addBox(-0.5F, 1.05F, 0.5F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.1F));

        tail4.addOrReplaceChild(
                "tail_5",
                CubeListBuilder.create()
                        .texOffs(84, 38).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(96, 38).addBox(-0.5F, -5.6F, 2.2F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(110, 38).addBox(-0.5F, 0.6F, 2.4F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.1F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(GlowingSeaDragonRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.50F, 0.50F) : 0.0F;
        float flare = Float.isFinite(state.finFlare) ? Math.clamp(state.finFlare, 0.0F, 1.0F) : 0.20F;
        float lash = Float.isFinite(state.lashProgress) ? Math.clamp(state.lashProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -48.0F, 48.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathFactor = (Float.isFinite(state.deathTime) && state.deathTime > 0.0F)
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        float swimRate = 0.24F + speed * 0.16F + flare * 0.08F;
        float phase = age * swimRate;
        float lashArc = Mth.sin(lash * Mth.PI);
        float liquidScale = state.inLiquid ? 1.0F : 0.60F;

        // Graceful serpentine gliding & buoyant lift
        this.body.y += Mth.sin(age * 0.15F) * 0.95F * liquidScale * alive;
        this.body.xRot += (pitch * 0.55F + Mth.sin(phase) * 0.06F) * alive;
        this.body.yRot += (Mth.sin(phase) * 0.09F - lashArc * 0.26F) * alive;
        this.body.zRot += Mth.cos(phase * 0.8F) * 0.07F * alive;

        // Leafy dorsal sail ripples
        this.dorsalSailFront.zRot += Mth.sin(phase * 1.15F) * (0.14F + flare * 0.12F) * alive;
        this.dorsalSailRear.zRot += Mth.sin(phase * 1.15F - 0.7F) * (0.16F + flare * 0.12F) * alive;

        // Expressive sea-dragon neck, collar fronds, horns & head crest
        this.neck.yRot += (headYaw * 0.40F - Mth.sin(phase) * 0.08F) * alive;
        this.neck.xRot += (Mth.sin(age * 0.15F - 0.5F) * 0.07F - lashArc * 0.18F) * alive;
        this.head.yRot += headYaw * 0.60F * alive;
        this.head.xRot += headPitch * 0.65F * alive;

        float collarWave = Mth.sin(phase * 0.95F) * (0.18F + flare * 0.14F) * alive;
        this.collarFrondRight.yRot += collarWave;
        this.collarFrondLeft.yRot -= collarWave;
        this.hornRight.xRot += flare * 0.10F * alive;
        this.hornLeft.xRot += flare * 0.10F * alive;
        this.headCrest.zRot += Mth.sin(phase * 1.1F) * 0.14F * alive;

        // Mirror-symmetric 2-segment travelling-wave pectoral dragon-wings
        float innerZ = Mth.sin(phase) * (0.34F + speed * 0.16F + flare * 0.12F) * alive;
        float tipZ = Mth.sin(phase - 0.85F) * (0.42F + speed * 0.18F) * alive;
        float sweepY = Mth.cos(phase) * 0.16F * alive;

        this.wingFinRight.zRot += innerZ;
        this.wingFinRight.yRot += sweepY + lashArc * 0.24F * alive;
        this.wingFinRightTip.zRot += tipZ;

        this.wingFinLeft.zRot -= innerZ;
        this.wingFinLeft.yRot -= sweepY + lashArc * 0.24F * alive;
        this.wingFinLeftTip.zRot -= tipZ;

        // Leafy pelvic stabilizer fins
        float pelvicBeat = Mth.sin(phase - 1.1F) * 0.22F * alive;
        this.pelvicFinRight.zRot += pelvicBeat;
        this.pelvicFinLeft.zRot -= pelvicBeat;

        // 5-segment travelling sinusoidal sea-dragon ribbon tail + retaliatory lash whip
        float tailAmp = (0.18F + speed * 0.12F + flare * 0.08F) * alive;
        float lashKick = lashArc * 0.42F * alive;
        this.tail1.yRot += Mth.sin(phase - 0.55F) * tailAmp + lashKick * 0.55F;
        this.tail1.xRot += Mth.cos(phase - 0.55F) * 0.06F * alive;
        this.tail2.yRot += Mth.sin(phase - 1.15F) * tailAmp * 1.15F + lashKick * 0.70F;
        this.tail2.xRot += Mth.cos(phase - 1.15F) * 0.07F * alive;
        this.tail3.yRot += Mth.sin(phase - 1.75F) * tailAmp * 1.30F + lashKick * 0.85F;
        this.tail3.xRot += Mth.cos(phase - 1.75F) * 0.08F * alive;
        this.tail4.yRot += Mth.sin(phase - 2.35F) * tailAmp * 1.45F + lashKick * 0.95F;
        this.tail4.xRot += Mth.cos(phase - 2.35F) * 0.09F * alive;
        this.tail5.yRot += Mth.sin(phase - 2.95F) * tailAmp * 1.65F + lashKick * 1.10F;
        this.tail5.xRot += Mth.cos(phase - 2.95F) * 0.10F * alive;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.zRot += Mth.HALF_PI * ease;
            this.body.y += 2.8F * ease;
        }
    }

    public ModelPart getWingFinRight() {
        return this.wingFinRight;
    }

    public ModelPart getWingFinRightTip() {
        return this.wingFinRightTip;
    }

    public ModelPart getWingFinLeft() {
        return this.wingFinLeft;
    }

    public ModelPart getWingFinLeftTip() {
        return this.wingFinLeftTip;
    }

    public ModelPart getTail1() {
        return this.tail1;
    }

    public ModelPart getTail5() {
        return this.tail5;
    }
}
