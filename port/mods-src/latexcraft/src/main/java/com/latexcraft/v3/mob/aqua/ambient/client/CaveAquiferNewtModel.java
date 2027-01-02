package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.v3.mob.aqua.ambient.CaveAquiferNewtEntity;
import java.util.List;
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
 * MC 26.4 sculpted subterranean bioluminescent amphibian {@link EntityModel} for
 * {@code latexcraft:v3_cave_aquifer_newt} (64x64 non-overlapping Box UV, zero per-frame allocs).
 *
 * <p>Features an elongated pearl-slate newt torso with translucent luminescent dorsal fin crest,
 * sculpted wide head &amp; tapered snout, <strong>6 feathery glowing gill plumes</strong>,
 * <strong>4 articulated splayed webbed amphibious limbs</strong> (swimming tuck vs cavern-ledge
 * diagonal crawl), and a <strong>3-segment finned ribbon tail</strong> (15 articulated parts).
 */
public class CaveAquiferNewtModel extends EntityModel<CaveAquiferNewtRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CaveAquiferNewtEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart gillR1;
    private final ModelPart gillR2;
    private final ModelPart gillR3;
    private final ModelPart gillL1;
    private final ModelPart gillL2;
    private final ModelPart gillL3;
    private final ModelPart legFR;
    private final ModelPart legFL;
    private final ModelPart legBR;
    private final ModelPart legBL;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;
    private final List<ModelPart> articulated;

    public CaveAquiferNewtModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.gillR1 = this.head.getChild("gill_r1");
        this.gillR2 = this.head.getChild("gill_r2");
        this.gillR3 = this.head.getChild("gill_r3");
        this.gillL1 = this.head.getChild("gill_l1");
        this.gillL2 = this.head.getChild("gill_l2");
        this.gillL3 = this.head.getChild("gill_l3");
        this.legFR = this.body.getChild("leg_fr");
        this.legFL = this.body.getChild("leg_fl");
        this.legBR = this.body.getChild("leg_br");
        this.legBL = this.body.getChild("leg_bl");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
        this.articulated = List.of(
                this.body,
                this.head,
                this.gillR1,
                this.gillR2,
                this.gillR3,
                this.gillL1,
                this.gillL2,
                this.gillL3,
                this.legFR,
                this.legFL,
                this.legBR,
                this.legBL,
                this.tailBase,
                this.tailMid,
                this.tailTip
        );
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Elongated amphibious torso + glowing turquoise dorsal crest + pale aquifer belly pad
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-2.5F, -1.8F, -4.5F, 5.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(28, 0).addBox(-0.5F, -3.8F, -4.0F, 1.0F, 2.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(0, 13).addBox(-2.0F, 1.2F, -3.5F, 4.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.5F, -0.5F));

        // Sculpted wide cranium + gently tapered snout
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(24, 13).addBox(-3.0F, -2.0F, -4.0F, 6.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(46, 13).addBox(-2.0F, -1.2F, -6.0F, 4.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.2F, -4.6F));

        // 6 Feathery bioluminescent external aquifer gill plumes
        head.addOrReplaceChild(
                "gill_r1",
                CubeListBuilder.create().texOffs(0, 23).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.1F, -1.3F, -0.8F, 0.0F, 0.30F, 0.40F));
        head.addOrReplaceChild(
                "gill_r2",
                CubeListBuilder.create().texOffs(10, 23).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.1F, -0.1F, -0.6F, 0.0F, 0.34F, 0.04F));
        head.addOrReplaceChild(
                "gill_r3",
                CubeListBuilder.create().texOffs(20, 23).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.1F, 1.1F, -0.8F, 0.0F, 0.28F, -0.32F));

        head.addOrReplaceChild(
                "gill_l1",
                CubeListBuilder.create().texOffs(30, 23).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.1F, -1.3F, -0.8F, 0.0F, -0.30F, -0.40F));
        head.addOrReplaceChild(
                "gill_l2",
                CubeListBuilder.create().texOffs(40, 23).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.1F, -0.1F, -0.6F, 0.0F, -0.34F, -0.04F));
        head.addOrReplaceChild(
                "gill_l3",
                CubeListBuilder.create().texOffs(50, 23).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.1F, 1.1F, -0.8F, 0.0F, -0.28F, 0.32F));

        // 4 Splayed amphibious legs with webbed feet
        body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(0, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 33).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 0.8F, -2.8F, 0.0F, 0.25F, 0.50F));
        body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(12, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(12, 33).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 0.8F, -2.8F, 0.0F, -0.25F, -0.50F));
        body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(24, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(24, 33).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, 0.8F, 2.8F, 0.0F, -0.25F, 0.50F));
        body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(36, 27).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 33).addBox(-1.5F, 2.6F, -2.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, 0.8F, 2.8F, 0.0F, 0.25F, -0.50F));

        // 3-Segment finned swimming ribbon tail
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(18, 38).addBox(-0.5F, -2.8F, 0.0F, 1.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 4.5F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(32, 38).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(48, 38).addBox(-0.5F, -2.2F, 0.0F, 1.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(0, 50).addBox(-0.5F, -1.5F, 0.0F, 1.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    public List<ModelPart> articulatedParts() {
        return this.articulated;
    }

    @Override
    public void setupAnim(CaveAquiferNewtRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.45F, 0.45F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -42.0F, 42.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        float waveRate = 0.26F + speed * 0.22F + (state.aquiferGlowing ? 0.10F : 0.0F);
        float phase = age * waveRate;

        this.body.y += (state.inLiquid ? Mth.sin(age * 0.17F) * 0.50F : 0.0F) * alive;
        this.body.xRot += (state.inLiquid ? pitch : 0.0F) * alive;
        this.body.yRot += Mth.sin(phase) * (state.inLiquid ? 0.08F : 0.05F) * alive;

        this.head.yRot += headYaw * 0.72F * alive;
        this.head.xRot += headPitch * 0.60F * alive;

        // Fluttering luminescent gill plumes (more animated when aquifer-blessed)
        float gillWave = Mth.sin(age * 0.30F) * (state.aquiferGlowing ? 0.28F : 0.15F) * alive;
        this.gillR1.yRot += gillWave;
        this.gillR2.yRot += gillWave * 0.90F;
        this.gillR3.yRot += gillWave * 0.80F;
        this.gillL1.yRot -= gillWave;
        this.gillL2.yRot -= gillWave * 0.90F;
        this.gillL3.yRot -= gillWave * 0.80F;

        // Amphibious limbs: streamlined swim tuck in aquifers vs diagonal crawl stride on cavern floor
        float legSweep = Mth.sin(phase) * (state.inLiquid ? (0.20F + speed * 0.16F) : (0.36F + speed * 0.24F)) * alive;
        float swimTuck = (state.inLiquid ? 0.72F : 0.0F) * alive;
        this.legFR.xRot += swimTuck + legSweep;
        this.legBL.xRot += swimTuck + legSweep;
        this.legFL.xRot += swimTuck - legSweep;
        this.legBR.xRot += swimTuck - legSweep;

        // 3-Segment fluid ribbon tail undulation
        float tailAmp = ((state.inLiquid ? 0.28F : 0.16F) + speed * 0.14F) * alive;
        this.tailBase.yRot += Mth.sin(phase) * tailAmp;
        this.tailMid.yRot += Mth.sin(phase - 0.85F) * tailAmp * 1.25F;
        this.tailTip.yRot += Mth.sin(phase - 1.70F) * tailAmp * 1.50F;

        if (deathFactor > 0.001F) {
            this.body.zRot += Mth.HALF_PI * deathFactor;
            this.body.y += 1.4F * deathFactor;
        }
    }
}
