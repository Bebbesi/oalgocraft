package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.CavernMobsIdsV3;
import com.latexcraft.v3.mob.cavern.SubterraneanDrillWormEntity;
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
 * Articulated MC 26.4 EntityModel for {@code latexcraft:v3_subterranean_drill_worm} (128x128 strict
 * zero-overlap Box-UV).
 *
 * <p>Features a multi-tier spinning chrome spiral drill-head (3 counter-fluted concentric tiers +
 * superheated boring tip), 4 heavy crusher mandibles around an armored bulkhead collar, and 5
 * articulated vulcanized-rock body segments with glowing thermal dorsal ridges undulating in a
 * traveling subterranean sine wave.
 */
public final class SubterraneanDrillWormModel extends EntityModel<SubterraneanDrillWormRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(CavernMobsIdsV3.id(CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM), "main");

    public static final Identifier TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM + "_emissive.png");

    private final ModelPart body;
    private final ModelPart headCollar;
    private final ModelPart drillAssembly;
    private final ModelPart drillTier2;
    private final ModelPart jawTop;
    private final ModelPart jawBot;
    private final ModelPart jawLeft;
    private final ModelPart jawRight;
    private final ModelPart seg1;
    private final ModelPart seg2;
    private final ModelPart seg3;
    private final ModelPart seg4;
    private final ModelPart seg5;

    public SubterraneanDrillWormModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.headCollar = this.body.getChild("head_collar");
        this.drillAssembly = this.headCollar.getChild("drill_assembly");
        this.drillTier2 = this.drillAssembly.getChild("drill_tier2");
        this.jawTop = this.headCollar.getChild("jaw_top");
        this.jawBot = this.headCollar.getChild("jaw_bot");
        this.jawLeft = this.headCollar.getChild("jaw_left");
        this.jawRight = this.headCollar.getChild("jaw_right");
        this.seg1 = this.body.getChild("seg1");
        this.seg2 = this.seg1.getChild("seg2");
        this.seg3 = this.seg2.getChild("seg3");
        this.seg4 = this.seg3.getChild("seg4");
        this.seg5 = this.seg4.getChild("seg5");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground is Y=24.0; seg1 bottom is 18.0 + 6.0 = 24.0
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 18.0F, 0.0F));

        // Heavy vulcanized armored collar housing the rotary chrome drill + 4 crusher jaws
        PartDefinition headCollar = body.addOrReplaceChild(
                "head_collar",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.5F, -5.5F, -4.0F, 13.0F, 11.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -7.0F));

        PartDefinition drillAssembly = headCollar.addOrReplaceChild(
                "drill_assembly",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-5.0F, -5.0F, -4.0F, 10.0F, 10.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(54, 42).addBox(-2.0F, -2.0F, -12.0F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(72, 42).addBox(-1.0F, -1.0F, -15.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -4.0F));

        // Offset 45-degree mid chrome auger tier creates unmistakable stepped spiral blades
        drillAssembly.addOrReplaceChild(
                "drill_tier2",
                CubeListBuilder.create()
                        .texOffs(30, 42).addBox(-3.5F, -3.5F, -4.0F, 7.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 0.0F, -4.0F, 0.0F, 0.0F, Mth.PI * 0.25F));

        // 4 Crusher Mandibles framing the chrome drill
        headCollar.addOrReplaceChild("jaw_top",
                CubeListBuilder.create().texOffs(84, 42).addBox(-3.0F, -2.0F, -5.0F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.8F, -3.5F, -0.14F, 0.0F, 0.0F));
        headCollar.addOrReplaceChild("jaw_bot",
                CubeListBuilder.create().texOffs(0, 60).addBox(-3.0F, 0.0F, -5.0F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 4.8F, -3.5F, 0.14F, 0.0F, 0.0F));
        headCollar.addOrReplaceChild("jaw_left",
                CubeListBuilder.create().texOffs(24, 60).addBox(0.0F, -3.0F, -5.0F, 2.0F, 6.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.8F, 0.0F, -3.5F, 0.0F, -0.14F, 0.0F));
        headCollar.addOrReplaceChild("jaw_right",
                CubeListBuilder.create().texOffs(40, 60).addBox(-2.0F, -3.0F, -5.0F, 2.0F, 6.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.8F, 0.0F, -3.5F, 0.0F, 0.14F, 0.0F));

        // 5 Chained Articulated Vulcanized-Rock Segments + Glowing Dorsal Ridges
        PartDefinition seg1 = body.addOrReplaceChild(
                "seg1",
                CubeListBuilder.create()
                        .texOffs(42, 0).addBox(-6.0F, -5.0F, -4.0F, 12.0F, 11.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(56, 60).addBox(-2.0F, -7.0F, -3.0F, 4.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -1.0F));

        PartDefinition seg2 = seg1.addOrReplaceChild(
                "seg2",
                CubeListBuilder.create()
                        .texOffs(86, 0).addBox(-5.5F, -4.5F, 0.0F, 11.0F, 10.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(80, 60).addBox(-2.0F, -6.4F, 1.0F, 4.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.4F, 4.5F));

        PartDefinition seg3 = seg2.addOrReplaceChild(
                "seg3",
                CubeListBuilder.create()
                        .texOffs(0, 22).addBox(-5.0F, -4.0F, 0.0F, 10.0F, 9.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(102, 60).addBox(-1.5F, -5.8F, 1.0F, 3.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.4F, 7.5F));

        PartDefinition seg4 = seg3.addOrReplaceChild(
                "seg4",
                CubeListBuilder.create()
                        .texOffs(38, 22).addBox(-4.0F, -3.5F, 0.0F, 8.0F, 8.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(0, 74).addBox(-1.5F, -5.2F, 1.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.5F, 7.5F));

        seg4.addOrReplaceChild(
                "seg5",
                CubeListBuilder.create()
                        .texOffs(70, 22).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(98, 22).addBox(-1.5F, -1.5F, 6.5F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.6F, 6.5F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(SubterraneanDrillWormRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float rpm = Float.isFinite(state.drillRpm) ? Math.clamp(state.drillRpm, 0.20F, 1.0F) : 0.40F;
        float breachNorm = Float.isFinite(state.breachProgress) ? Math.clamp(state.breachProgress, 0.0F, 1.0F) : 0.0F;
        float biteNorm = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        // 1. Continuously spinning multi-tier chrome drill-head (counter-fluted inner helix feel)
        float spinAngle = (age * (0.28F + rpm * 0.72F)) * alive;
        this.drillAssembly.zRot = spinAngle;
        this.drillTier2.zRot = Mth.PI * 0.25F + spinAngle * 0.35F;

        // 2. Traveling lateral S-wave undulation along the 5 vulcanized-rock body segments
        float wavePhase = age * 0.16F + walkPos * 0.72F;
        float waveAmp = (0.12F + walkSpeed * 0.22F) * alive;
        this.seg1.yRot = Mth.sin(wavePhase) * waveAmp * 0.55F;
        this.seg2.yRot = Mth.sin(wavePhase - 0.85F) * waveAmp * 0.90F;
        this.seg3.yRot = Mth.sin(wavePhase - 1.70F) * waveAmp * 1.15F;
        this.seg4.yRot = Mth.sin(wavePhase - 2.55F) * waveAmp * 1.35F;
        this.seg5.yRot = Mth.sin(wavePhase - 3.40F) * waveAmp * 1.55F;

        float verticalPulse = Mth.cos(wavePhase) * 0.045F * alive;
        this.seg2.xRot = verticalPulse;
        this.seg3.xRot = -verticalPulse * 1.2F;
        this.seg4.xRot = verticalPulse * 1.3F;

        // 3. Head tracking + crusher mandible flare on bite/overdrive
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -28.0F, 28.0F) * Mth.DEG_TO_RAD : 0.0F;
        this.headCollar.yRot = headYaw * 0.55F * alive;
        this.headCollar.xRot = headPitch * 0.55F * alive;

        float jawFlare = (0.08F * rpm + Mth.sin(biteNorm * Mth.PI) * 0.42F + Mth.sin(breachNorm * Mth.PI) * 0.36F) * alive;
        this.jawTop.xRot -= jawFlare;
        this.jawBot.xRot += jawFlare;
        this.jawLeft.yRot -= jawFlare;
        this.jawRight.yRot += jawFlare;

        // 4. Subterranean burrow dive / tunnel skim / seismic upward breach pose
        if (state.burrowState == SubterraneanDrillWormEntity.BURROW_DIVING) {
            this.body.y += 3.2F * alive;
            this.headCollar.xRot += 0.55F * alive;
            this.seg1.xRot += 0.22F * alive;
        } else if (state.burrowState == SubterraneanDrillWormEntity.BURROW_SUBTERRANEAN) {
            this.body.y += 6.0F * alive;
            this.headCollar.xRot += 0.16F * alive;
        } else if (state.burrowState == SubterraneanDrillWormEntity.BURROW_EMERGING || breachNorm > 0.01F) {
            float breachArc = Mth.sin(breachNorm * Mth.PI) * alive;
            this.body.y -= 2.8F * breachArc;
            this.headCollar.xRot -= 0.58F * breachArc;
            this.seg1.xRot -= 0.24F * breachArc;
        }

        // 5. Eased death slump (drill stalls & head settles onto floor)
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 1.6F * ease;
            this.headCollar.xRot += 0.32F * ease;
            this.headCollar.zRot += 0.38F * ease;
            this.seg2.zRot += 0.22F * ease;
            this.seg4.zRot -= 0.24F * ease;
        }
    }
}
