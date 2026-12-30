package com.latexcraft.v2.mob.v3.cave.client;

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
 * MC 26.4 articulated quadruped model for {@code latexcraft:crystal_golem_crawler} (64x64 Box UV).
 *
 * <p>Features a heavy vulcanized-basalt armored torso crowned with a 5-spire glowing amethyst
 * crystal cluster, an articulated basalt jaw, twin 2-segment crystal-knuckled pounding forelimbs,
 * and sturdy hind haunches grounded cleanly at {@code Y = 24.0}.
 */
public class CrystalGolemCrawlerModel extends EntityModel<CrystalGolemCrawlerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "crystal_golem_crawler"), "main");
    public static final Identifier TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/crystal_golem_crawler.png");
    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/crystal_golem_crawler_emissive.png");

    public static final float TORSO_REST_Y = 14.5F;

    private final ModelPart torso;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart crystalMain;
    private final ModelPart crystalLeft;
    private final ModelPart crystalRight;
    private final ModelPart crystalRearLeft;
    private final ModelPart crystalRearRight;
    private final ModelPart armLeft;
    private final ModelPart forearmLeft;
    private final ModelPart armRight;
    private final ModelPart forearmRight;
    private final ModelPart legLeft;
    private final ModelPart legRight;

    public CrystalGolemCrawlerModel(ModelPart root) {
        super(root);
        this.torso = root.getChild("torso");
        this.head = this.torso.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.crystalMain = this.torso.getChild("crystal_main");
        this.crystalLeft = this.torso.getChild("crystal_left");
        this.crystalRight = this.torso.getChild("crystal_right");
        this.crystalRearLeft = this.torso.getChild("crystal_rear_l");
        this.crystalRearRight = this.torso.getChild("crystal_rear_r");
        this.armLeft = this.torso.getChild("arm_left");
        this.forearmLeft = this.armLeft.getChild("forearm_left");
        this.armRight = this.torso.getChild("arm_right");
        this.forearmRight = this.armRight.getChild("forearm_right");
        this.legLeft = this.torso.getChild("leg_left");
        this.legRight = this.torso.getChild("leg_right");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Hunched basalt torso + non-overlapping rear pelvis & dorsal shoulder collar
        PartDefinition torso = root.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-6.0F, -4.0F, -6.0F, 12.0F, 8.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 17).addBox(-5.0F, -2.0F, 3.0F, 10.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(0, 29).addBox(-5.0F, -6.0F, -5.0F, 10.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, TORSO_REST_Y, 0.0F));

        // 5-spire radiant amethyst crystal cluster back (strictly disjoint, zero coplanar overlap)
        torso.addOrReplaceChild(
                "crystal_main",
                CubeListBuilder.create()
                        .texOffs(42, 0).addBox(-2.0F, -7.0F, -2.0F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.0F, -1.5F, -0.18F, 0.20F, 0.0F));

        torso.addOrReplaceChild(
                "crystal_left",
                CubeListBuilder.create()
                        .texOffs(42, 11).addBox(-1.5F, -6.0F, -1.5F, 3.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.5F, -5.8F, -0.5F, -0.12F, 0.0F, 0.42F));

        torso.addOrReplaceChild(
                "crystal_right",
                CubeListBuilder.create()
                        .texOffs(42, 11).addBox(-1.5F, -6.0F, -1.5F, 3.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.5F, -5.8F, -0.5F, -0.12F, 0.0F, -0.42F));

        torso.addOrReplaceChild(
                "crystal_rear_l",
                CubeListBuilder.create()
                        .texOffs(54, 11).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -2.0F, 5.2F, -0.46F, 0.0F, 0.30F));

        torso.addOrReplaceChild(
                "crystal_rear_r",
                CubeListBuilder.create()
                        .texOffs(54, 11).addBox(-1.0F, -5.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -2.0F, 5.2F, -0.46F, 0.0F, -0.30F));

        // Recessed monolithic basalt skull + articulated lower jaw
        PartDefinition head = torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(34, 20).addBox(-3.5F, -2.5F, -5.0F, 7.0F, 5.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -6.0F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(34, 30).addBox(-2.5F, 0.0F, -4.0F, 5.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 2.5F, -0.5F));

        // Massive 2-segment pounding forelimbs (14.5 - 1.5 + 5.0 + 6.0 = 24.0 exact floor!)
        PartDefinition armLeft = torso.addOrReplaceChild(
                "arm_left",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(0.0F, -1.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(6.5F, -1.5F, -3.0F));

        armLeft.addOrReplaceChild(
                "forearm_left",
                CubeListBuilder.create()
                        .texOffs(16, 38).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 6.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(52, 30).addBox(-1.5F, 2.0F, -3.5F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(2.0F, 5.0F, 0.0F));

        PartDefinition armRight = torso.addOrReplaceChild(
                "arm_right",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-4.0F, -1.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-6.5F, -1.5F, -3.0F));

        armRight.addOrReplaceChild(
                "forearm_right",
                CubeListBuilder.create()
                        .texOffs(16, 38).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 6.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(52, 30).addBox(-1.5F, 2.0F, -3.5F, 3.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(-2.0F, 5.0F, 0.0F));

        // Sturdy basalt rear haunches (14.5 + 2.5 + 7.0 = 24.0 exact floor!)
        torso.addOrReplaceChild(
                "leg_left",
                CubeListBuilder.create()
                        .texOffs(36, 38).addBox(0.0F, 0.0F, -2.0F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(5.2F, 2.5F, 6.0F));

        torso.addOrReplaceChild(
                "leg_right",
                CubeListBuilder.create()
                        .texOffs(36, 38).addBox(-4.0F, 0.0F, -2.0F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-5.2F, 2.5F, 6.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(CrystalGolemCrawlerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float deathFactor = state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 20.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        float headYaw = Float.isFinite(state.yRot)
                ? Math.clamp(state.yRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD * 0.65F
                : 0.0F;
        float headPitch = Float.isFinite(state.xRot)
                ? Math.clamp(state.xRot, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.55F
                : 0.0F;
        this.head.yRot = headYaw * alive;
        this.head.xRot = headPitch * alive;

        // Heavy lumbering quadruped knuckle-walk gait
        float gait = walkPos * 0.62F;
        float stride = Mth.cos(gait) * 0.52F * walkSpeed * alive;
        float breath = Mth.sin(age * 0.10F) * alive;

        this.torso.y += breath * 0.25F - Math.abs(Mth.sin(gait)) * 0.65F * walkSpeed * alive;
        this.torso.zRot += Mth.sin(gait) * 0.055F * walkSpeed * alive;

        this.armLeft.xRot += stride;
        this.armRight.xRot -= stride;
        this.forearmLeft.xRot -= Math.max(0.0F, -stride) * 0.45F + 0.10F * alive;
        this.forearmRight.xRot -= Math.max(0.0F, stride) * 0.45F + 0.10F * alive;
        this.legLeft.xRot -= stride * 0.72F;
        this.legRight.xRot += stride * 0.72F;

        // Dorsal crystal resonance shimmer (amplifies when charged or slamming)
        float slam = Float.isFinite(state.slamProgress)
                ? Math.clamp(state.slamProgress, 0.0F, 1.0F) * alive
                : 0.0F;
        float chargeVib = (state.crystalCharged || slam > 0.01F)
                ? Mth.sin(age * 0.95F) * 0.05F * alive
                : breath * 0.025F;
        this.crystalMain.xRot += chargeVib;
        this.crystalLeft.zRot += chargeVib * 1.1F;
        this.crystalRight.zRot -= chargeVib * 1.1F;
        this.crystalRearLeft.zRot += chargeVib * 0.8F;
        this.crystalRearRight.zRot -= chargeVib * 0.8F;

        // Alternating melee forelimb pound
        float poundNorm = Float.isFinite(state.poundProgress)
                ? Math.clamp(state.poundProgress, 0.0F, 1.0F) * alive
                : 0.0F;
        if (poundNorm > 0.001F && slam <= 0.001F) {
            float raise = poundNorm < 0.45F
                    ? (poundNorm / 0.45F)
                    : Math.max(0.0F, 1.0F - (poundNorm - 0.45F) / 0.30F);
            float strike = poundNorm >= 0.45F
                    ? Mth.sin(Math.clamp((poundNorm - 0.45F) / 0.55F, 0.0F, 1.0F) * Mth.PI)
                    : 0.0F;
            ModelPart activeArm = state.poundLeft ? this.armLeft : this.armRight;
            ModelPart activeForearm = state.poundLeft ? this.forearmLeft : this.forearmRight;
            float sideSign = state.poundLeft ? 1.0F : -1.0F;
            activeArm.xRot += -1.55F * raise + 0.72F * strike;
            activeForearm.xRot += -0.45F * raise + 0.25F * strike;
            this.torso.yRot += sideSign * (-0.18F * raise + 0.22F * strike);
            this.jaw.xRot += 0.26F * raise;
        }

        // Telegraphed 3-phase seismic crystal slam: rear-up windup -> brutal smash -> recovery
        if (slam > 0.001F) {
            float rearUp;
            float smash;
            if (slam < 0.56F) {
                float u = slam / 0.56F;
                rearUp = u * u * (3.0F - 2.0F * u);
                smash = 0.0F;
            } else if (slam < 0.72F) {
                float u = (slam - 0.56F) / 0.16F;
                rearUp = 1.0F - u;
                smash = u;
            } else {
                float u = (slam - 0.72F) / 0.28F;
                rearUp = 0.0F;
                smash = 1.0F - (u * u * (3.0F - 2.0F * u));
            }
            this.torso.xRot += -0.48F * rearUp + 0.30F * smash;
            this.torso.y += -2.4F * rearUp + 1.9F * smash;
            this.armLeft.xRot = -2.05F * rearUp + 0.42F * smash;
            this.armRight.xRot = -2.05F * rearUp + 0.42F * smash;
            this.forearmLeft.xRot = -0.52F * rearUp + 0.18F * smash;
            this.forearmRight.xRot = -0.52F * rearUp + 0.18F * smash;
            this.jaw.xRot += 0.44F * rearUp + 0.18F * smash;
        }

        // Heavy basalt death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.torso.y += 4.6F * ease;
            this.torso.xRot += 0.38F * ease;
            this.armLeft.xRot -= 0.75F * ease;
            this.armRight.xRot -= 0.75F * ease;
            this.armLeft.zRot -= 0.35F * ease;
            this.armRight.zRot += 0.35F * ease;
            this.jaw.xRot += 0.32F * ease;
        }
    }
}
