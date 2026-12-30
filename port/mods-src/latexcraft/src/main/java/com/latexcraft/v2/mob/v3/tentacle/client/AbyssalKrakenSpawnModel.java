package com.latexcraft.v2.mob.v3.tentacle.client;

import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Articulated amphibious squid-horror model for {@code latexcraft:abyssal_kraken_spawn} using a
 * strict non-overlapping 64x64 Box-UV atlas and fullbright emissive overlay.
 *
 * <p>Geometry features (zero coplanar Z-fighting):
 * <ul>
 *   <li>3-tier tapered ridged vulcanized-latex mantle with dorsal spine crest and twin fluttering
 *       arrowhead mantle fins</li>
 *   <li>Predatory head with proud twin glowing violet eyes, heavy brow ridge, and articulated
 *       upper/lower chitinous beak</li>
 *   <li>8 radial articulated 3-segment grasping tentacles (24 tentacle bones: {@code 3x6x3} base
 *       -> {@code 2x6x2} mid -> {@code 1x5x1} whip tip) animating seamlessly between terrestrial
 *       stalking crawl and horizontal jet-propulsion liquid glide</li>
 * </ul>
 */
public class AbyssalKrakenSpawnModel extends EntityModel<AbyssalKrakenSpawnRenderState> {
    public static final int TENTACLE_COUNT = 8;
    public static final int SEGMENTS_PER_TENTACLE = 3;

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "abyssal_kraken_spawn"), "main");

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/abyssal_kraken_spawn.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/abyssal_kraken_spawn_eyes.png");

    private final ModelPart rootPart;
    private final ModelPart body;
    private final ModelPart mantle;
    private final ModelPart finLeft;
    private final ModelPart finRight;
    private final ModelPart head;
    private final ModelPart beakUpper;
    private final ModelPart beakLower;

    private final ModelPart[] tentBase = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentMid = new ModelPart[TENTACLE_COUNT];
    private final ModelPart[] tentTip = new ModelPart[TENTACLE_COUNT];
    private final boolean[] frontHuntingTentacle = new boolean[TENTACLE_COUNT];
    private final float[] lateralSign = new float[TENTACLE_COUNT];

    public AbyssalKrakenSpawnModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.body = this.rootPart.getChild("body");
        this.mantle = this.body.getChild("mantle");
        this.finLeft = this.mantle.getChild("fin_left");
        this.finRight = this.mantle.getChild("fin_right");
        this.head = this.body.getChild("head");
        this.beakUpper = this.body.getChild("beak_upper");
        this.beakLower = this.body.getChild("beak_lower");

        for (int i = 0; i < TENTACLE_COUNT; i++) {
            String prefix = "tentacle_" + i;
            ModelPart base = this.body.getChild(prefix + "_base");
            ModelPart mid = base.getChild(prefix + "_mid");
            ModelPart tip = mid.getChild(prefix + "_tip");
            this.tentBase[i] = base;
            this.tentMid[i] = mid;
            this.tentTip[i] = tip;

            float angle = ((i + 0.5F) * Mth.TWO_PI) / TENTACLE_COUNT;
            // Forward hemisphere (-Z) tentacles (indices 0, 1, 6, 7) lead predatory grasps & lashes
            this.frontHuntingTentacle[i] = Mth.cos(angle) > 0.0F;
            this.lateralSign[i] = Mth.sin(angle) >= 0.0F ? 1.0F : -1.0F;
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition rootDef = mesh.getRoot();

        PartDefinition root = rootDef.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F)
        );

        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, -13.0F, 0.0F)
        );

        // Ridged 3-tier tapered obsidian-latex squid mantle (strictly stacked Y segments: 0..-7..-13..-18)
        PartDefinition mantle = body.addOrReplaceChild(
                "mantle",
                CubeListBuilder.create()
                        // Lower mantle bell: (10,7,10) -> UV [0..40) x [0..17)
                        .texOffs(0, 0).addBox(-5.0F, -7.0F, -5.0F, 10.0F, 7.0F, 10.0F)
                        // Mid mantle dome: (8,6,8) -> UV [0..32) x [17..31)
                        .texOffs(0, 17).addBox(-4.0F, -13.0F, -4.0F, 8.0F, 6.0F, 8.0F)
                        // Upper spear crown: (4,5,4) -> UV [40..56) x [0..9)
                        .texOffs(40, 0).addBox(-2.0F, -18.0F, -2.0F, 4.0F, 5.0F, 4.0F)
                        // Dorsal bioluminescent spine ridge (proud +0.1px on +Z): (2,10,2) -> UV [56..64) x [0..12)
                        .texOffs(56, 0).addBox(-1.0F, -15.0F, 4.1F, 2.0F, 10.0F, 2.0F),
                PartPose.offsetAndRotation(0.0F, -5.0F, 0.0F, -0.10F, 0.0F, 0.0F)
        );

        // Twin sweeping arrowhead mantle fins (proud 0.1px outside mid mantle: 0 Z-fighting)
        mantle.addOrReplaceChild(
                "fin_left",
                CubeListBuilder.create()
                        // (5,6,4) -> UV [32..50) x [17..27)
                        .texOffs(32, 17).addBox(-5.0F, -3.0F, -2.0F, 5.0F, 6.0F, 4.0F),
                PartPose.offsetAndRotation(-4.1F, -11.5F, 0.0F, 0.0F, 0.14F, 0.22F)
        );

        mantle.addOrReplaceChild(
                "fin_right",
                CubeListBuilder.create()
                        .texOffs(32, 17).mirror(true).addBox(0.0F, -3.0F, -2.0F, 5.0F, 6.0F, 4.0F)
                        .mirror(false),
                PartPose.offsetAndRotation(4.1F, -11.5F, 0.0F, 0.0F, -0.14F, -0.22F)
        );

        // Predatory head collar with proud twin glowing violet eyes & brow ridge (zero coplanar faces)
        body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Head block: (8,5,8) -> UV [0..32) x [31..44)
                        .texOffs(0, 31).addBox(-4.0F, -5.0F, -4.0F, 8.0F, 5.0F, 8.0F)
                        // Proud glowing violet left eye: (1,3,3) -> UV [50..58) x [17..23)
                        .texOffs(50, 17).addBox(-5.1F, -4.0F, -3.5F, 1.0F, 3.0F, 3.0F)
                        // Proud glowing violet right eye
                        .texOffs(50, 17).mirror(true).addBox(4.1F, -4.0F, -3.5F, 1.0F, 3.0F, 3.0F)
                        .mirror(false)
                        // Heavy angular brow crest (0.2px clear of mantle bottom & head front): (9,1,2) -> UV [32..54) x [27..30)
                        .texOffs(32, 27).addBox(-4.5F, -4.9F, -5.1F, 9.0F, 1.0F, 2.0F),
                PartPose.ZERO
        );

        // Articulated hooked chitinous beak tucked cleanly beneath head (0.2px clear of head bottom)
        body.addOrReplaceChild(
                "beak_upper",
                CubeListBuilder.create()
                        // (3,2,3) -> UV [32..44) x [31..36)
                        .texOffs(32, 31).addBox(-1.5F, 0.0F, -2.5F, 3.0F, 2.0F, 3.0F),
                PartPose.offsetAndRotation(0.0F, 0.2F, -1.2F, 0.12F, 0.0F, 0.0F)
        );

        body.addOrReplaceChild(
                "beak_lower",
                CubeListBuilder.create()
                        // (3,2,2) -> UV [44..54) x [31..35)
                        .texOffs(44, 31).addBox(-1.5F, 0.0F, -1.8F, 3.0F, 2.0F, 2.0F),
                PartPose.offsetAndRotation(0.0F, 0.2F, 1.0F, -0.18F, 0.0F, 0.0F)
        );

        // 8 radial articulated 3-segment grasping tentacles (24 tentacle bones total!)
        // Tapered 3x6x3 -> 2x6x2 -> 1x5x1 so joints seat cleanly with zero coplanar overlap
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float angle = ((i + 0.5F) * Mth.TWO_PI) / TENTACLE_COUNT;
            float rx = Mth.sin(angle) * 4.2F;
            float rz = -Mth.cos(angle) * 4.2F;
            boolean accent = (i & 1) == 0;
            int baseU = accent ? 24 : 0;
            int midU = accent ? 36 : 12;
            int tipU = accent ? 44 : 20;
            String prefix = "tentacle_" + i;

            PartDefinition base = body.addOrReplaceChild(
                    prefix + "_base",
                    CubeListBuilder.create()
                            // (3,6,3) -> UV [0..12) or [24..36) x [44..53)
                            .texOffs(baseU, 44).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 6.0F, 3.0F),
                    PartPose.offsetAndRotation(rx, 0.2F, rz, 0.56F, -angle, 0.0F)
            );

            PartDefinition mid = base.addOrReplaceChild(
                    prefix + "_mid",
                    CubeListBuilder.create()
                            // (2,6,2) -> UV [12..20) or [36..44) x [44..52)
                            .texOffs(midU, 44).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F),
                    PartPose.offsetAndRotation(0.0F, 5.6F, 0.0F, -0.58F, 0.0F, 0.0F)
            );

            mid.addOrReplaceChild(
                    prefix + "_tip",
                    CubeListBuilder.create()
                            // (1,5,1) -> UV [20..24) or [44..48) x [44..50)
                            .texOffs(tipU, 44).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 5.0F, 1.0F),
                    PartPose.offsetAndRotation(0.0F, 5.6F, 0.0F, 0.42F, 0.0F, 0.0F)
            );
        }

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AbyssalKrakenSpawnRenderState state) {
        this.resetPose();
        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(state.walkAnimationSpeed) ? state.walkAnimationSpeed : 0.0F, 0.0F, 1.0F);
        float yRotDeg = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -60.0F, 60.0F) : 0.0F;
        float xRotDeg = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -45.0F, 45.0F) : 0.0F;
        float swim = Math.clamp(Float.isFinite(state.swimBlend) ? state.swimBlend : 0.0F, 0.0F, 1.0F);
        float grasp = Math.clamp(Float.isFinite(state.graspCharge) ? state.graspCharge : 0.0F, 0.0F, 1.0F);
        float attack = Math.clamp(Float.isFinite(state.attackProgress) ? state.attackProgress : 0.0F, 0.0F, 1.0F);
        float death = Float.isFinite(state.deathTime) ? Math.max(0.0F, state.deathTime) : 0.0F;

        float land = 1.0F - swim;
        float t = age * (0.14F + 0.06F * swim);
        float lashWave = attack > 0.0F ? Mth.sin(attack * Mth.PI) : 0.0F;

        // Amphibious posture: upright predatory stalk on land -> horizontal jet-propulsion glide in liquid
        float landBob = Mth.sin(t * 1.1F) * 0.85F + Mth.cos(walkPos * 0.65F) * 0.9F * walkSpeed;
        float swimBob = Mth.sin(t * 1.4F) * 1.15F;
        this.body.y += Mth.lerp(swim, landBob, swimBob) - grasp * 1.35F + lashWave * 0.75F;
        this.body.z -= lashWave * 2.2F;
        this.body.xRot += swim * 1.18F + xRotDeg * Mth.DEG_TO_RAD * 0.35F + lashWave * 0.24F - grasp * 0.16F;
        this.body.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.45F;

        // Mantle jet-pulse breathing (stronger rhythmic contraction in liquid and during grasp coil)
        float pulseFreq = 1.35F + 0.65F * swim;
        float pulseAmp = 0.045F + 0.065F * swim + 0.055F * grasp;
        float pulse = Mth.sin(t * pulseFreq) * pulseAmp;
        this.mantle.xScale = 1.0F + pulse;
        this.mantle.zScale = 1.0F + pulse;
        this.mantle.yScale = 1.0F - pulse * 0.65F;
        this.mantle.xRot += Mth.sin(t * 0.9F) * 0.05F - grasp * 0.14F;

        // Sweeping lateral arrowhead fins steer smoothly in liquid and flare subtly on land
        float finFlutter = Mth.sin(t * (2.2F + 1.2F * swim)) * (0.14F + 0.34F * swim + 0.12F * grasp);
        this.finLeft.zRot += finFlutter + swim * 0.22F;
        this.finRight.zRot -= finFlutter + swim * 0.22F;
        this.finLeft.yRot += Mth.cos(t * 1.8F) * (0.08F + 0.16F * swim);
        this.finRight.yRot -= Mth.cos(t * 1.8F) * (0.08F + 0.16F * swim);

        // Head micro-tracking + chitinous beak snapping
        this.head.yRot += yRotDeg * Mth.DEG_TO_RAD * 0.30F;
        float beakSnap = Math.max(grasp * 0.55F, lashWave * 0.90F);
        this.beakUpper.xRot -= beakSnap * 0.42F + 0.05F * Mth.sin(t * 2.1F);
        this.beakLower.xRot += beakSnap * 0.52F + 0.05F * Mth.sin(t * 2.1F);

        // 8 articulated 3-segment tentacles (24 bones): travelling multi-harmonic wave kinematics
        float waveAmp = 0.20F + 0.18F * walkSpeed + 0.12F * swim;
        for (int i = 0; i < TENTACLE_COUNT; i++) {
            float phase = i * (Mth.TWO_PI / TENTACLE_COUNT);
            float alt = (i & 1) == 0 ? 1.0F : -1.0F;
            float side = this.lateralSign[i];
            boolean front = this.frontHuntingTentacle[i];

            // 3-stage phase-delayed travelling wave propagating base -> mid -> tip
            float w0 = Mth.sin(t * 1.55F + phase);
            float w1 = Mth.sin(t * 1.55F + phase - 0.85F);
            float w2 = Mth.sin(t * 1.55F + phase - 1.70F);
            float lat0 = Mth.cos(t * 1.15F + phase) * (0.10F + 0.08F * swim);
            float lat1 = Mth.cos(t * 1.15F + phase - 0.85F) * (0.14F + 0.10F * swim);
            float lat2 = Mth.cos(t * 1.15F + phase - 1.70F) * (0.18F + 0.12F * swim);

            // Terrestrial crawling stride: odd/even tentacles push alternately along walkPos
            float crawlPush = Mth.sin(walkPos * 0.75F + phase) * 0.26F * walkSpeed * land;

            // Amphibious stream-back in liquid: arms streamline behind the head while fluttering
            float swimBaseOffset = -0.44F * swim;
            float swimMidOffset = 0.54F * swim;
            float swimTipOffset = -0.28F * swim;

            // Grasp telegraph & predatory lash strike on the 4 forward hunting tentacles
            float graspBase = front ? (grasp * 0.48F) : (-grasp * 0.14F);
            float graspMid = front ? (-grasp * 0.42F) : (grasp * 0.12F);
            float graspTip = front ? (grasp * 0.52F) : 0.0F;

            float lashBase = front ? (lashWave * 0.65F) : (-lashWave * 0.22F);
            float lashMid = front ? (lashWave * 0.48F) : 0.0F;
            float lashTip = front ? (-lashWave * 0.55F) : 0.0F;

            this.tentBase[i].xRot += swimBaseOffset + w0 * waveAmp * 0.78F + crawlPush + graspBase + lashBase;
            this.tentBase[i].zRot += side * (lat0 + alt * 0.06F * land) - side * lashWave * (front ? 0.24F : 0.0F);

            this.tentMid[i].xRot += swimMidOffset + w1 * waveAmp * 1.05F - crawlPush * 0.55F + graspMid + lashMid;
            this.tentMid[i].zRot += side * lat1;

            this.tentTip[i].xRot += swimTipOffset + w2 * waveAmp * 1.35F + graspTip + lashTip;
            this.tentTip[i].zRot += side * lat2;
        }

        // Smooth death collapse onto floor/seabed
        if (death > 0.0F) {
            float d = Math.clamp(death / 20.0F, 0.0F, 1.0F);
            this.body.y += d * 7.5F;
            this.body.zRot += d * 0.55F;
            this.mantle.xRot += d * 0.40F;
        }
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getMantle() {
        return this.mantle;
    }

    public ModelPart getTentacleBase(int index) {
        return this.tentBase[index];
    }

    public ModelPart getTentacleMid(int index) {
        return this.tentMid[index];
    }

    public ModelPart getTentacleTip(int index) {
        return this.tentTip[index];
    }
}
