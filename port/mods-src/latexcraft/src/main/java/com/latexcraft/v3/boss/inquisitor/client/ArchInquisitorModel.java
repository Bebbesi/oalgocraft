package com.latexcraft.v3.boss.inquisitor.client;

import com.latexcraft.v3.boss.inquisitor.ArchInquisitorBossMath;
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
 * MC 26.4 {@link EntityModel} for Giant Boss #2 {@code latexcraft:v3_arch_inquisitor}
 * ("Arch-Zealot High Inquisitor of Latex").
 *
 * <p>Towering 4.5-block ({@code 72}-model-pixel, {@code Y=24.0} hem to {@code Y=-48.0} halo crown)
 * armored fanatic cathedral inquisitor with 34 articulated bones, zero-overlap 128x128 Box UV,
 * zero coplanar Z-fighting, and zero per-frame allocations:
 * <ul>
 *   <li>Armored gothic cathedral robe, front liturgical stole, broad mantle cape, split armored
 *       leg greaves, high collar, crimson sternum reliquary, and 4 sweeping mantle streamers.</li>
 *   <li>Glossy latex gas-mask helm with glowing crimson twin-optic visor, protruding respirator
 *       snout, twin angled filter canisters, towering 2-tier cathedral mitre, and rotating
 *       floating Judgment Halo with 6 articulated corona rays.</li>
 *   <li>Articulated left arm swinging a rubber-chain thurible censer and articulated right arm
 *       wielding a colossal Censer-Scythe with curved serrated blade and hanging burning censer.</li>
 * </ul>
 */
public final class ArchInquisitorModel extends EntityModel<ArchInquisitorRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath(ArchInquisitorBossMath.MOD_ID, ArchInquisitorBossMath.ENTITY_ID),
            "main"
    );

    public static final int ARTICULATED_BONE_COUNT = 34;
    public static final int HALO_RAY_COUNT = 6;
    public static final int STREAMER_COUNT = 4;

    private final ModelPart bodyRoot;
    private final ModelPart stoleFront;
    private final ModelPart mantleCape;
    private final ModelPart legLeft;
    private final ModelPart legRight;

    private final ModelPart head;
    private final ModelPart gasMaskRespirator;
    private final ModelPart filterLeft;
    private final ModelPart filterRight;
    private final ModelPart mitreLower;
    private final ModelPart mitreSpire;
    private final ModelPart judgmentHalo;
    private final ModelPart[] haloRays = new ModelPart[HALO_RAY_COUNT];

    private final ModelPart pauldronLeft;
    private final ModelPart armLeftUpper;
    private final ModelPart armLeftForearm;
    private final ModelPart bindingChainUpper;
    private final ModelPart leftCenser;

    private final ModelPart pauldronRight;
    private final ModelPart armRightUpper;
    private final ModelPart armRightForearm;
    private final ModelPart censerScythe;
    private final ModelPart scytheBladeMain;
    private final ModelPart scytheBladeTip;
    private final ModelPart scytheCenser;

    private final ModelPart[] streamers = new ModelPart[STREAMER_COUNT];

    public ArchInquisitorModel(ModelPart root) {
        super(root);
        this.bodyRoot = root.getChild("body_root");
        this.stoleFront = this.bodyRoot.getChild("stole_front");
        this.mantleCape = this.bodyRoot.getChild("mantle_cape");
        this.legLeft = this.bodyRoot.getChild("leg_left");
        this.legRight = this.bodyRoot.getChild("leg_right");

        this.head = this.bodyRoot.getChild("head");
        this.gasMaskRespirator = this.head.getChild("gas_mask_respirator");
        this.filterLeft = this.gasMaskRespirator.getChild("filter_left");
        this.filterRight = this.gasMaskRespirator.getChild("filter_right");
        this.mitreLower = this.head.getChild("mitre_lower");
        this.mitreSpire = this.mitreLower.getChild("mitre_spire");
        this.judgmentHalo = this.head.getChild("judgment_halo");
        for (int i = 0; i < HALO_RAY_COUNT; i++) {
            this.haloRays[i] = this.judgmentHalo.getChild("halo_ray_" + i);
        }

        this.pauldronLeft = this.bodyRoot.getChild("pauldron_left");
        this.armLeftUpper = this.pauldronLeft.getChild("arm_left_upper");
        this.armLeftForearm = this.armLeftUpper.getChild("arm_left_forearm");
        this.bindingChainUpper = this.armLeftForearm.getChild("binding_chain_upper");
        this.leftCenser = this.bindingChainUpper.getChild("left_censer");

        this.pauldronRight = this.bodyRoot.getChild("pauldron_right");
        this.armRightUpper = this.pauldronRight.getChild("arm_right_upper");
        this.armRightForearm = this.armRightUpper.getChild("arm_right_forearm");
        this.censerScythe = this.armRightForearm.getChild("censer_scythe");
        this.scytheBladeMain = this.censerScythe.getChild("scythe_blade_main");
        this.scytheBladeTip = this.scytheBladeMain.getChild("scythe_blade_tip");
        this.scytheCenser = this.censerScythe.getChild("scythe_censer");

        this.streamers[0] = this.bodyRoot.getChild("streamer_left_outer");
        this.streamers[1] = this.bodyRoot.getChild("streamer_left_inner");
        this.streamers[2] = this.bodyRoot.getChild("streamer_right_inner");
        this.streamers[3] = this.bodyRoot.getChild("streamer_right_outer");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // 1. Towering Cathedral Armored Robe, Ribbed Waist Corset, Cuirass, Sternum Seal & High Collar
        // Grounded hem flush at Y = 24.0
        PartDefinition bodyRoot = root.addOrReplaceChild(
                "body_root",
                CubeListBuilder.create()
                        // lower_robe: (0,0) 14x18x12 -> [0..52) x [0..30)
                        .texOffs(0, 0).addBox(-7.0F, 6.0F, -6.0F, 14.0F, 18.0F, 12.0F, CubeDeformation.NONE)
                        // waist_corset: (0,30) 12x14x8 -> [0..40) x [30..52)
                        .texOffs(0, 30).addBox(-6.0F, -8.0F, -4.0F, 12.0F, 14.0F, 8.0F, CubeDeformation.NONE)
                        // belt_buckle_chains: (8,106) 14x3x1 -> [8..38) x [106..110)
                        .texOffs(8, 106).addBox(-7.0F, 3.0F, -4.6F, 14.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        // upper_chest: (52,0) 14x14x10 -> [52..100) x [0..24)
                        .texOffs(52, 0).addBox(-7.0F, -22.0F, -5.0F, 14.0F, 14.0F, 10.0F, CubeDeformation.NONE)
                        // sternum_seal: (100,0) 4x6x2 -> [100..112) x [0..8)
                        .texOffs(100, 0).addBox(-2.0F, -19.0F, -6.2F, 4.0F, 6.0F, 2.0F, CubeDeformation.NONE)
                        // high_collar: (40,34) 16x10x2 -> [40..76) x [34..46)
                        .texOffs(40, 34).addBox(-8.0F, -30.0F, 3.6F, 16.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F)
        );

        // 2. Front Liturgical Stole Tabard (72,74) 5x18x1 -> [72..84) x [74..93)
        bodyRoot.addOrReplaceChild(
                "stole_front",
                CubeListBuilder.create()
                        .texOffs(72, 74).addBox(-2.5F, 0.0F, -0.5F, 5.0F, 18.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -8.0F, -5.8F, -0.06F, 0.0F, 0.0F)
        );

        // 3. Broad Cathedral Mantle Cape (56,102) 12x22x2 -> [56..84) x [102..126)
        bodyRoot.addOrReplaceChild(
                "mantle_cape",
                CubeListBuilder.create()
                        .texOffs(56, 102).addBox(-6.0F, 0.0F, -1.0F, 12.0F, 22.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -21.0F, 5.4F, 0.16F, 0.0F, 0.0F)
        );

        // 4..5. Twin Armored Leg Greaves beneath split gothic cassock (grounded at Y = 8 + 16 = 24)
        bodyRoot.addOrReplaceChild(
                "leg_left",
                CubeListBuilder.create()
                        .texOffs(0, 52).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 16.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(3.6F, 8.0F, -1.0F)
        );
        bodyRoot.addOrReplaceChild(
                "leg_right",
                CubeListBuilder.create()
                        .texOffs(20, 52).addBox(-2.5F, 0.0F, -2.5F, 5.0F, 16.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-3.6F, 8.0F, -1.0F)
        );

        // 6..18. Gas-Mask Hooded Helm + Respirator + Twin Filters + Cathedral Mitre + 6-Ray Judgment Halo
        PartDefinition head = bodyRoot.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // head_helm: (96,30) 8x9x8 -> [96..128) x [30..47)
                        .texOffs(96, 30).addBox(-4.0F, -9.0F, -4.0F, 8.0F, 9.0F, 8.0F, CubeDeformation.NONE)
                        // goggle_visor: (76,34) 6x3x2 -> [76..92) x [34..39)
                        .texOffs(76, 34).addBox(-3.0F, -6.5F, -5.1F, 6.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -22.5F, 0.0F)
        );

        PartDefinition gasMask = head.addOrReplaceChild(
                "gas_mask_respirator",
                CubeListBuilder.create()
                        // respirator_snout: (112,0) 4x4x4 -> [112..128) x [0..8)
                        .texOffs(112, 0).addBox(-2.0F, -2.0F, -3.5F, 4.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.2F, -4.3F)
        );

        gasMask.addOrReplaceChild(
                "filter_left",
                CubeListBuilder.create()
                        // filter_left: (100,8) 2x3x3 -> [100..110) x [8..14)
                        .texOffs(100, 8).addBox(-1.0F, -1.5F, -1.5F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, 0.5F, -1.4F, 0.10F, -0.45F, 0.20F)
        );

        gasMask.addOrReplaceChild(
                "filter_right",
                CubeListBuilder.create()
                        // filter_right: (110,8) 2x3x3 -> [110..120) x [8..14)
                        .texOffs(110, 8).addBox(-1.0F, -1.5F, -1.5F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, 0.5F, -1.4F, 0.10F, 0.45F, -0.20F)
        );

        // Towering 2-tier Papal Cathedral Mitre (reaches Y = -22.5 - 9 - 7 - 6 = -44.5)
        PartDefinition mitreLower = head.addOrReplaceChild(
                "mitre_lower",
                CubeListBuilder.create()
                        // mitre_lower: (88,47) 6x7x6 -> [88..112) x [47..60)
                        .texOffs(88, 47).addBox(-3.0F, -7.0F, -3.0F, 6.0F, 7.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -9.0F, 0.0F)
        );

        mitreLower.addOrReplaceChild(
                "mitre_spire",
                CubeListBuilder.create()
                        // mitre_spire: (100,14) 4x6x4 -> [100..116) x [14..24)
                        .texOffs(100, 14).addBox(-2.0F, -6.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.0F, 0.0F)
        );

        // Floating Rotating Crimson-Gold Judgment Halo (top ray reaches Y = -48.0 -> exact 4.50 blocks!)
        PartDefinition halo = head.addOrReplaceChild(
                "judgment_halo",
                CubeListBuilder.create()
                        // judgment_halo: (104,60) 10x10x2 -> [104..128) x [60..72)
                        .texOffs(104, 60).addBox(-5.0F, -5.0F, -1.0F, 10.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -13.5F, 4.6F)
        );

        int[] rayU = {8, 16, 24, 32, 40, 48};
        int[] rayV = {86, 86, 94, 94, 94, 94};
        for (int i = 0; i < HALO_RAY_COUNT; i++) {
            float angle = (Mth.TWO_PI * i) / HALO_RAY_COUNT;
            float rx = Mth.sin(angle) * 5.4F;
            float ry = -Mth.cos(angle) * 5.4F;
            halo.addOrReplaceChild(
                    "halo_ray_" + i,
                    CubeListBuilder.create()
                            .texOffs(rayU[i], rayV[i]).addBox(-1.0F, -7.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                    PartPose.offsetAndRotation(rx, ry, 0.0F, 0.0F, 0.0F, angle)
            );
        }

        // 19..23. Left Cathedral Pauldron + Arm + Swinging Rubber-Chain Thurible Censer
        PartDefinition pauldronLeft = bodyRoot.addOrReplaceChild(
                "pauldron_left",
                CubeListBuilder.create()
                        // pauldron_left: (40,46) 6x6x6 -> [40..64) x [46..58)
                        .texOffs(40, 46).addBox(-2.0F, -3.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(9.0F, -19.5F, 0.0F, -0.18F, 0.0F, -0.14F)
        );

        PartDefinition armLeftUpper = pauldronLeft.addOrReplaceChild(
                "arm_left_upper",
                CubeListBuilder.create()
                        // arm_left_upper: (40,58) 4x10x4 -> [40..56) x [58..72)
                        .texOffs(40, 58).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.2F, 2.8F, 0.0F, -0.22F, 0.0F, -0.08F)
        );

        PartDefinition armLeftForearm = armLeftUpper.addOrReplaceChild(
                "arm_left_forearm",
                CubeListBuilder.create()
                        // arm_left_forearm: (56,58) 4x10x4 -> [56..72) x [58..72)
                        .texOffs(56, 58).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 9.6F, 0.0F, -0.45F, 0.0F, 0.0F)
        );

        PartDefinition bindingChainUpper = armLeftForearm.addOrReplaceChild(
                "binding_chain_upper",
                CubeListBuilder.create()
                        // binding_chain_upper: (84,24) 2x8x2 -> [84..92) x [24..34)
                        .texOffs(84, 24).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 9.2F, -1.2F, 0.35F, 0.0F, 0.0F)
        );

        bindingChainUpper.addOrReplaceChild(
                "left_censer",
                CubeListBuilder.create()
                        // left_censer: (68,24) 4x5x4 -> [68..84) x [24..33)
                        .texOffs(68, 24).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.6F, 0.0F)
        );

        // 24..30. Right Cathedral Pauldron + Arm + Colossal Censer-Scythe
        PartDefinition pauldronRight = bodyRoot.addOrReplaceChild(
                "pauldron_right",
                CubeListBuilder.create()
                        // pauldron_right: (64,46) 6x6x6 -> [64..88) x [46..58)
                        .texOffs(64, 46).addBox(-4.0F, -3.0F, -3.0F, 6.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-9.0F, -19.5F, 0.0F, -0.22F, 0.0F, 0.14F)
        );

        PartDefinition armRightUpper = pauldronRight.addOrReplaceChild(
                "arm_right_upper",
                CubeListBuilder.create()
                        // arm_right_upper: (72,58) 4x10x4 -> [72..88) x [58..72)
                        .texOffs(72, 58).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.2F, 2.8F, 0.0F, -0.32F, 0.0F, 0.08F)
        );

        PartDefinition armRightForearm = armRightUpper.addOrReplaceChild(
                "arm_right_forearm",
                CubeListBuilder.create()
                        // arm_right_forearm: (88,60) 4x10x4 -> [88..104) x [60..74)
                        .texOffs(88, 60).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 10.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 9.6F, 0.0F, -0.52F, 0.0F, 0.0F)
        );

        PartDefinition censerScythe = armRightForearm.addOrReplaceChild(
                "censer_scythe",
                CubeListBuilder.create()
                        // scythe_shaft: (0,74) 2x38x2 -> [0..8) x [74..114)
                        .texOffs(0, 74).addBox(-1.0F, -24.0F, -1.0F, 2.0F, 38.0F, 2.0F, CubeDeformation.NONE)
                        // scythe_crook: (8,74) 2x4x6 -> [8..24) x [74..84)
                        .texOffs(8, 74).addBox(-1.0F, -26.0F, -6.0F, 2.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.8F, -1.6F, 0.56F, 0.08F, 0.0F)
        );

        PartDefinition bladeMain = censerScythe.addOrReplaceChild(
                "scythe_blade_main",
                CubeListBuilder.create()
                        // scythe_blade_main: (24,74) 2x6x12 -> [24..52) x [74..92)
                        .texOffs(24, 74).addBox(-1.0F, -3.0F, -12.0F, 2.0F, 6.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -24.5F, -5.2F, 0.14F, 0.0F, 0.0F)
        );

        bladeMain.addOrReplaceChild(
                "scythe_blade_tip",
                CubeListBuilder.create()
                        // scythe_blade_tip: (52,74) 2x5x8 -> [52..72) x [74..87)
                        .texOffs(52, 74).addBox(-1.0F, -1.0F, -8.0F, 2.0F, 5.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 1.5F, -11.4F, 0.36F, 0.0F, 0.0F)
        );

        censerScythe.addOrReplaceChild(
                "scythe_censer",
                CubeListBuilder.create()
                        // scythe_chain: (116,14) 2x5x2 -> [116..124) x [14..21)
                        .texOffs(116, 14).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE)
                        // scythe_censer: (52,24) 4x5x4 -> [52..68) x [24..33)
                        .texOffs(52, 24).addBox(-2.0F, 5.0F, -2.0F, 4.0F, 5.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -22.2F, -5.5F, -0.35F, 0.0F, 0.0F)
        );

        // 31..34. Four Articulated Sweeping Cathedral Mantle Streamers
        bodyRoot.addOrReplaceChild(
                "streamer_left_outer",
                CubeListBuilder.create()
                        .texOffs(84, 74).addBox(-2.0F, 0.0F, -0.5F, 4.0F, 22.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(6.4F, -12.0F, 5.8F, 0.28F, 0.20F, -0.14F)
        );

        bodyRoot.addOrReplaceChild(
                "streamer_left_inner",
                CubeListBuilder.create()
                        .texOffs(94, 74).addBox(-2.0F, 0.0F, -0.5F, 4.0F, 26.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.4F, -11.5F, 6.4F, 0.22F, 0.08F, -0.05F)
        );

        bodyRoot.addOrReplaceChild(
                "streamer_right_inner",
                CubeListBuilder.create()
                        .texOffs(104, 74).addBox(-2.0F, 0.0F, -0.5F, 4.0F, 26.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.4F, -11.5F, 6.4F, 0.22F, -0.08F, 0.05F)
        );

        bodyRoot.addOrReplaceChild(
                "streamer_right_outer",
                CubeListBuilder.create()
                        .texOffs(114, 74).addBox(-2.0F, 0.0F, -0.5F, 4.0F, 22.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-6.4F, -12.0F, 5.8F, 0.28F, -0.20F, 0.14F)
        );

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(ArchInquisitorRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float windup = Float.isFinite(state.windupProgress) ? Math.clamp(state.windupProgress, 0.0F, 1.0F) : 0.0F;
        float cleave = Float.isFinite(state.cleaveProgress) ? Math.clamp(state.cleaveProgress, 0.0F, 1.0F) : 0.0F;
        float chains = Float.isFinite(state.chainsProgress) ? Math.clamp(state.chainsProgress, 0.0F, 1.0F) : 0.0F;
        float choir = Float.isFinite(state.choirProgress) ? Math.clamp(state.choirProgress, 0.0F, 1.0F) : 0.0F;
        float nova = Float.isFinite(state.novaProgress) ? Math.clamp(state.novaProgress, 0.0F, 1.0F) : 0.0F;
        float roar = Float.isFinite(state.roarProgress) ? Math.clamp(state.roarProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -70.0F, 70.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;
        float deathTime = Float.isFinite(state.deathTime) ? Math.clamp(state.deathTime, 0.0F, 40.0F) : 0.0F;

        int phase = Math.clamp(state.phase, ArchInquisitorBossMath.PHASE_1, ArchInquisitorBossMath.PHASE_3);
        boolean beam = state.beamActive;
        float tempo = phase == ArchInquisitorBossMath.PHASE_3 ? 1.45F : (phase == ArchInquisitorBossMath.PHASE_2 ? 1.22F : 1.0F);

        float cleaveArc = cleave > 0.0F ? Mth.sin(cleave * Mth.PI) : 0.0F;
        float chainsCast = chains > 0.0F ? Mth.sin(chains * Mth.PI) : 0.0F;
        float choirLift = choir > 0.0F ? Mth.sin(choir * Mth.PI) : 0.0F;
        float novaBurst = nova > 0.0F ? Mth.sin(nova * Mth.PI) : 0.0F;
        float roarArch = roar > 0.0F ? Mth.sin(roar * Mth.PI) : 0.0F;

        // Heavy cathedral march bob & phase-roar lean
        float marchBob = Mth.abs(Mth.sin(walkPos * 0.55F)) * 0.75F * walkSpeed;
        float breath = Mth.sin(age * 0.08F * tempo) * 0.35F;
        this.bodyRoot.y = -marchBob + breath - (beam ? 1.2F : 0.0F) - novaBurst * 1.4F;
        this.bodyRoot.xRot = 0.04F + walkSpeed * 0.09F + cleaveArc * 0.16F - roarArch * 0.24F - (beam ? 0.14F : 0.0F);
        this.bodyRoot.yRot = cleaveArc * 0.42F - (state.activeAttack == ArchInquisitorBossMath.ATTACK_CLEAVE ? windup * 0.45F : 0.0F);

        // Weighted armored stride under split cathedral cassock
        float legSwing = Mth.sin(walkPos * 0.55F) * 0.42F * walkSpeed;
        this.legLeft.xRot = legSwing;
        this.legRight.xRot = -legSwing;

        // Front liturgical stole & broad cape sway
        this.stoleFront.xRot = -0.06F - walkSpeed * 0.16F + Mth.sin(age * 0.11F * tempo) * 0.07F;
        this.mantleCape.xRot = 0.16F + walkSpeed * 0.28F + Mth.sin(age * 0.10F * tempo) * 0.09F + novaBurst * 0.35F;

        // Head tracking + gas-mask breathing shudder
        this.head.yRot = headYaw * 0.70F;
        this.head.xRot = headPitch * 0.58F - roarArch * 0.30F - (beam ? 0.16F : 0.0F);
        this.gasMaskRespirator.z = -4.3F - Mth.sin(age * 0.16F * tempo) * 0.15F;

        // Rotating floating Judgment Halo + 6 flaring cathedral rays
        float haloRate = beam ? 0.22F : (phase == ArchInquisitorBossMath.PHASE_3 ? 0.11F : (phase == ArchInquisitorBossMath.PHASE_2 ? 0.075F : 0.045F));
        this.judgmentHalo.zRot = age * haloRate;
        this.judgmentHalo.y = -13.5F + Mth.sin(age * 0.13F * tempo) * 0.75F - (beam ? 1.5F : 0.0F);
        float rayFlare = (beam ? 1.9F : 0.0F) + novaBurst * 1.4F + roarArch * 1.2F + (phase - 1) * 0.45F
                + Mth.sin(age * 0.16F * tempo) * 0.4F;
        for (int i = 0; i < HALO_RAY_COUNT; i++) {
            float baseAngle = (Mth.TWO_PI * i) / HALO_RAY_COUNT;
            float dist = 5.4F + rayFlare;
            this.haloRays[i].x = Mth.sin(baseAngle) * dist;
            this.haloRays[i].y = -Mth.cos(baseAngle) * dist;
        }

        // Left Arm: swings rubber-chain thurible censer; raises aloft for Chains, Choir Summon, Nova & Beam
        float leftWindup = (state.activeAttack == ArchInquisitorBossMath.ATTACK_CHAINS
                || state.activeAttack == ArchInquisitorBossMath.ATTACK_CHOIR
                || state.activeAttack == ArchInquisitorBossMath.ATTACK_NOVA) ? windup : 0.0F;
        float armWalk = Mth.cos(walkPos * 0.55F) * 0.26F * walkSpeed;
        this.pauldronLeft.zRot = -0.14F - leftWindup * 0.25F - novaBurst * 0.35F - (beam ? 0.30F : 0.0F);
        this.armLeftUpper.xRot = -0.22F + armWalk - leftWindup * 1.25F - chainsCast * 1.10F
                - choirLift * 1.45F - novaBurst * 1.20F - (beam ? 1.10F : 0.0F) - roarArch * 0.85F;
        this.armLeftForearm.xRot = -0.45F - chainsCast * 0.35F - choirLift * 0.40F;

        float chainSway = Mth.sin(age * 0.18F * tempo) * (0.24F + walkSpeed * 0.25F) + chainsCast * 0.95F;
        this.bindingChainUpper.xRot = 0.35F + chainSway;
        this.bindingChainUpper.zRot = Mth.cos(age * 0.14F * tempo) * 0.18F;
        this.leftCenser.xRot = -chainSway * 0.45F + Mth.sin(age * 0.22F * tempo) * 0.20F;

        // Right Arm & Colossal Censer-Scythe: winds back high, executes wide horizontal cleave, lifts in Nova/Roar
        float rightWindup = (state.activeAttack == ArchInquisitorBossMath.ATTACK_CLEAVE
                || state.activeAttack == ArchInquisitorBossMath.ATTACK_NOVA) ? windup : 0.0F;
        this.pauldronRight.zRot = 0.14F + rightWindup * 0.30F + novaBurst * 0.35F + (beam ? 0.30F : 0.0F);
        this.armRightUpper.xRot = -0.32F - armWalk - rightWindup * 1.30F + cleaveArc * 1.65F
                - choirLift * 0.95F - novaBurst * 1.15F - (beam ? 0.90F : 0.0F) - roarArch * 0.90F;
        this.armRightUpper.yRot = -rightWindup * 0.65F + cleaveArc * 0.85F;
        this.armRightForearm.xRot = -0.52F - rightWindup * 0.35F + cleaveArc * 0.55F;
        this.censerScythe.xRot = 0.56F - rightWindup * 0.40F + cleaveArc * 0.95F;
        this.scytheCenser.xRot = -0.35F - cleaveArc * 0.75F + Mth.sin(age * 0.20F * tempo) * 0.24F;
        this.scytheCenser.zRot = Mth.cos(age * 0.16F * tempo) * 0.18F;

        // 4 Sweeping Cathedral Mantle Streamers
        for (int i = 0; i < STREAMER_COUNT; i++) {
            float wave = Mth.sin(age * 0.13F * tempo + i * 0.90F) * (0.20F + walkSpeed * 0.22F);
            this.streamers[i].xRot = 0.25F + wave + novaBurst * 0.38F + (beam ? 0.28F : 0.0F);
            this.streamers[i].zRot = (i < 2 ? -0.09F : 0.09F) + Mth.cos(age * 0.11F + i) * 0.08F;
        }

        // Solemn cathedral collapse on defeat
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 20.0F, 0.0F, 1.0F);
            this.bodyRoot.xRot += d * 1.25F;
            this.bodyRoot.y += d * 6.0F;
            this.armLeftUpper.xRot += d * 0.55F;
            this.armRightUpper.xRot += d * 0.55F;
        }
    }

    public ModelPart getBodyRoot() { return this.bodyRoot; }
    public ModelPart getHead() { return this.head; }
    public ModelPart getGasMaskRespirator() { return this.gasMaskRespirator; }
    public ModelPart getMitreLower() { return this.mitreLower; }
    public ModelPart getMitreSpire() { return this.mitreSpire; }
    public ModelPart getJudgmentHalo() { return this.judgmentHalo; }
    public ModelPart getHaloRay(int idx) { return this.haloRays[idx]; }
    public ModelPart getArmLeftUpper() { return this.armLeftUpper; }
    public ModelPart getArmRightUpper() { return this.armRightUpper; }
    public ModelPart getCenserScythe() { return this.censerScythe; }
    public ModelPart getScytheCenser() { return this.scytheCenser; }
    public ModelPart getLeftCenser() { return this.leftCenser; }
    public ModelPart getStreamer(int idx) { return this.streamers[idx]; }
}
