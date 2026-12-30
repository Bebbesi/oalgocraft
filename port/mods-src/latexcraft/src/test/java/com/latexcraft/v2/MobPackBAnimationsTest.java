package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts.BossPhase;
import com.latexcraft.v2.client.model.AbyssalGooHoundModel;
import com.latexcraft.v2.client.model.LatexCultistModel;
import com.latexcraft.v2.client.model.LatexLeviathanModel;
import com.latexcraft.v2.client.model.SpireSentinelModel;
import com.latexcraft.v2.client.model.VulcanizedJuggernautModel;
import com.latexcraft.v2.entity.boss.LeviathanPhaseMath;
import com.latexcraft.v2.entity.boss.client.LatexLeviathanRenderState;
import com.latexcraft.v2.entity.cultist.client.LatexCultistRenderState;
import com.latexcraft.v2.entity.hound.AbyssalGooHoundEntity;
import com.latexcraft.v2.entity.hound.client.AbyssalGooHoundRenderState;
import com.latexcraft.v2.entity.juggernaut.VulcanizedJuggernautEntity;
import com.latexcraft.v2.entity.juggernaut.client.VulcanizedJuggernautRenderState;
import com.latexcraft.v2.entity.sentinel.SpireSentinelEntity;
import com.latexcraft.v2.entity.sentinel.client.SpireSentinelRenderState;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Function;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.world.entity.HumanoidArm;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
import org.joml.Vector3f;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pack B Elites &amp; Boss (5 mobs: {@code vulcanized_juggernaut}, {@code spire_sentinel},
 * {@code abyssal_goo_hound}, {@code latex_cultist}, {@code latex_leviathan}) verification suite:
 * <ul>
 *   <li>Validates all 5 Blockbench {@code modded_entity} {@code .bbmodel} exports, embedded base64
 *       textures, outliner bone/cube integrity, strict UV bounds, and zero UV island overlaps.</li>
 *   <li>Validates all 10 on-disk entity diffuse + emissive textures ({@code 128x128}/{@code 256x256}).</li>
 *   <li>Validates {@code NaN}-free, finite, expressive multi-phase animation kinematics across all
 *       5 {@code EntityModel} classes (slam wind-up/impact, rotating energy halo + charge lock,
 *       low pack-hunt crouch + leap/bite/howl, ritual staff levitation, serpent-boss coil + roar,
 *       and death collapses).</li>
 *   <li>Validates zero vanilla {@code SoundEvents.*} placeholders in all 5 Pack B entity classes.</li>
 * </ul>
 */
class MobPackBAnimationsTest {

    private static final Map<String, Integer> PACK_B_MOBS_AND_ATLAS_SIZE = Map.of(
            "vulcanized_juggernaut", 128,
            "spire_sentinel", 128,
            "abyssal_goo_hound", 128,
            "latex_cultist", 128,
            "latex_leviathan", 256
    );

    private static final List<String> PACK_B_ENTITY_JAVA_RELPATHS = List.of(
            "src/main/java/com/latexcraft/v2/entity/juggernaut/VulcanizedJuggernautEntity.java",
            "src/main/java/com/latexcraft/v2/entity/sentinel/SpireSentinelEntity.java",
            "src/main/java/com/latexcraft/v2/entity/hound/AbyssalGooHoundEntity.java",
            "src/main/java/com/latexcraft/v2/entity/cultist/LatexCultistEntity.java",
            "src/main/java/com/latexcraft/v2/entity/boss/LatexLeviathanEntity.java"
    );

    private static Path projectRoot;
    private static Path bbDir;
    private static Path entityTexDir;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft project root");
        projectRoot = cursor;
        bbDir = projectRoot.resolve("blockbench_models/w56");
        entityTexDir = projectRoot.resolve("src/main/resources/assets/latexcraft/textures/entity");
    }

    // -------------------------------------------------------------------------
    // 1. Blockbench .bbmodel Integrity, Embedded Textures & Zero UV Overlap
    // -------------------------------------------------------------------------

    @Test
    void all5PackBBbmodelsAreValidModdedEntityWithZeroUvOverlap() throws IOException {
        for (Map.Entry<String, Integer> entry : PACK_B_MOBS_AND_ATLAS_SIZE.entrySet()) {
            String mobId = entry.getKey();
            int expectedRes = entry.getValue();

            Path bbPath = bbDir.resolve(mobId + ".bbmodel");
            assertTrue(Files.isRegularFile(bbPath), "Missing Pack B .bbmodel: " + bbPath);

            JsonObject bb = JsonParser.parseString(Files.readString(bbPath, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonObject meta = bb.getAsJsonObject("meta");
            assertNotNull(meta, "Missing meta in " + mobId);
            assertEquals("modded_entity", meta.get("model_format").getAsString(), "Wrong format in " + mobId);
            assertTrue(meta.get("box_uv").getAsBoolean(), "Expected box_uv=true in " + mobId);

            JsonObject res = bb.getAsJsonObject("resolution");
            assertEquals(expectedRes, res.get("width").getAsInt(), "Resolution width mismatch in " + mobId);
            assertEquals(expectedRes, res.get("height").getAsInt(), "Resolution height mismatch in " + mobId);

            // Verify embedded base64 diffuse + emissive textures
            JsonArray textures = bb.getAsJsonArray("textures");
            assertTrue(textures.size() >= 2, "Expected diffuse + emissive textures in " + mobId);
            for (JsonElement texEl : textures) {
                JsonObject tex = texEl.getAsJsonObject();
                String source = tex.get("source").getAsString();
                assertTrue(source.startsWith("data:image/png;base64,"), "Expected embedded base64 PNG in " + mobId);
                byte[] pngBytes = Base64.getDecoder().decode(source.substring("data:image/png;base64,".length()));
                int[] dims = readPngDimensions(pngBytes, mobId + " embedded texture");
                assertEquals(expectedRes, dims[0], "Embedded PNG width mismatch in " + mobId);
                assertEquals(expectedRes, dims[1], "Embedded PNG height mismatch in " + mobId);
            }

            // Verify every cube's geometry, UV bounds, and zero overlap among distinct UV islands
            JsonArray elements = bb.getAsJsonArray("elements");
            assertTrue(elements.size() >= 20, "Expected rich multi-cube model (>=20 cubes) in " + mobId);

            Set<String> elementUuids = new HashSet<>();
            Map<String, int[]> distinctIslands = new LinkedHashMap<>();

            for (JsonElement el : elements) {
                JsonObject cube = el.getAsJsonObject();
                String uuid = cube.get("uuid").getAsString();
                assertTrue(elementUuids.add(uuid), "Duplicate cube UUID in " + mobId + ": " + uuid);

                JsonArray from = cube.getAsJsonArray("from");
                JsonArray to = cube.getAsJsonArray("to");
                double dx = to.get(0).getAsDouble() - from.get(0).getAsDouble();
                double dy = to.get(1).getAsDouble() - from.get(1).getAsDouble();
                double dz = to.get(2).getAsDouble() - from.get(2).getAsDouble();
                assertTrue(dx > 0.0 && dy > 0.0 && dz > 0.0, "Non-positive cube dimensions in " + mobId);

                int idxDx = (int) Math.round(dx);
                int idxDy = (int) Math.round(dy);
                int idxDz = (int) Math.round(dz);
                JsonArray uvOff = cube.getAsJsonArray("uv_offset");
                int u = uvOff.get(0).getAsInt();
                int v = uvOff.get(1).getAsInt();
                int uvW = 2 * idxDz + 2 * idxDx;
                int uvH = idxDz + idxDy;

                assertTrue(u >= 0 && v >= 0 && u + uvW <= expectedRes && v + uvH <= expectedRes,
                        mobId + " cube UV out of bounds: (" + u + "," + v + ")+" + uvW + "x" + uvH);

                String islandKey = u + "," + v + "," + idxDx + "," + idxDy + "," + idxDz;
                distinctIslands.putIfAbsent(islandKey, new int[] {u, v, u + uvW, v + uvH});
            }

            // Assert pairwise non-overlap of all distinct UV islands
            List<Map.Entry<String, int[]>> islands = new ArrayList<>(distinctIslands.entrySet());
            for (int i = 0; i < islands.size(); i++) {
                int[] a = islands.get(i).getValue();
                for (int j = i + 1; j < islands.size(); j++) {
                    int[] b = islands.get(j).getValue();
                    boolean overlaps = a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
                    assertFalse(overlaps,
                            mobId + " UV overlap between island " + islands.get(i).getKey()
                                    + " and " + islands.get(j).getKey());
                }
            }

            // Verify outliner references every cube UUID with zero orphans
            Set<String> outlinerCubeUuids = new HashSet<>();
            collectOutlinerCubeUuids(bb.getAsJsonArray("outliner"), outlinerCubeUuids);
            assertEquals(elementUuids, outlinerCubeUuids,
                    "Outliner cube UUIDs must match elements 1:1 in " + mobId);
        }
    }

    // -------------------------------------------------------------------------
    // 2. On-Disk Diffuse & Emissive Textures (128x128 / 256x256)
    // -------------------------------------------------------------------------

    @Test
    void all10PackBEntityDiffuseAndEmissiveTexturesHaveExactDimensions() throws IOException {
        for (Map.Entry<String, Integer> entry : PACK_B_MOBS_AND_ATLAS_SIZE.entrySet()) {
            String mobId = entry.getKey();
            int expected = entry.getValue();

            for (String suffix : List.of(".png", "_emissive.png")) {
                Path texPath = entityTexDir.resolve(mobId + suffix);
                assertTrue(Files.isRegularFile(texPath), "Missing Pack B entity texture: " + texPath);
                byte[] bytes = Files.readAllBytes(texPath);
                int[] dims = readPngDimensions(bytes, mobId + suffix);
                assertEquals(expected, dims[0], "Width mismatch for " + mobId + suffix);
                assertEquals(expected, dims[1], "Height mismatch for " + mobId + suffix);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. Multi-Phase NaN-Free Animation Kinematics Across All 5 Models
    // -------------------------------------------------------------------------

    @Test
    void vulcanizedJuggernautAnimationsAreFiniteAndDriveSlamWindupAndImpact() {
        ModelPart root = VulcanizedJuggernautModel.createBodyLayer().bakeRoot();
        VulcanizedJuggernautModel<VulcanizedJuggernautRenderState> model = new VulcanizedJuggernautModel<>(root);
        VulcanizedJuggernautRenderState state = new VulcanizedJuggernautRenderState();

        // Sweep full idle, walk, haymaker, slam wind-up -> impact -> recovery, venting, and death
        for (int i = 0; i <= 40; i++) {
            float frac = i / 40.0F;
            state.ageInTicks = i * 7.5F;
            state.walkAnimationPos = i * 1.4F;
            state.walkAnimationSpeed = (i % 3 == 0) ? 0.0F : 0.9F;
            state.yRot = (frac - 0.5F) * 140.0F;
            state.xRot = (frac - 0.5F) * 70.0F;
            state.slamProgress = frac;
            state.swingProgress = (i % 2 == 0) ? frac : 0.0F;
            state.pressureVenting = (i % 2 == 1);
            state.deathTime = (i > 35) ? (i - 35) * 4.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "VulcanizedJuggernaut step " + i);
        }

        // Verify slam wind-up raises gauntlets sky-high and impact smashes pelvis downward
        VulcanizedJuggernautRenderState windup = new VulcanizedJuggernautRenderState();
        windup.ageInTicks = 20.0F;
        windup.slamProgress = 0.48F;
        model.setupAnim(windup);
        float windupArmX = model.getRightArm().xRot;
        float windupPelvisY = model.getPelvis().y;

        VulcanizedJuggernautRenderState impact = new VulcanizedJuggernautRenderState();
        impact.ageInTicks = 26.0F;
        impact.slamProgress = 0.65F;
        model.setupAnim(impact);
        float impactArmX = model.getRightArm().xRot;
        float impactPelvisY = model.getPelvis().y;

        assertTrue(windupArmX < -2.2F, "Slam wind-up must raise gauntlets overhead, got " + windupArmX);
        assertTrue(impactArmX > windupArmX + 1.0F, "Slam impact must smash gauntlets downward");
        assertTrue(impactPelvisY > windupPelvisY + 1.5F, "Slam impact must drop pelvis heavily");

        // Verify heavy stomp shoulder sway, lateral weight shift & gauntlet forearm swing during walk
        VulcanizedJuggernautRenderState stompA = new VulcanizedJuggernautRenderState();
        stompA.ageInTicks = 12.0F;
        stompA.walkAnimationPos = (float) (Math.PI * 0.5 / 0.55);
        stompA.walkAnimationSpeed = 0.95F;
        model.setupAnim(stompA);
        float swayZPos = model.getTorso().zRot;
        float shiftXPos = model.getPelvis().x;

        VulcanizedJuggernautRenderState stompB = new VulcanizedJuggernautRenderState();
        stompB.ageInTicks = 12.0F;
        stompB.walkAnimationPos = (float) (Math.PI * 1.5 / 0.55);
        stompB.walkAnimationSpeed = 0.95F;
        model.setupAnim(stompB);
        assertTrue(swayZPos - model.getTorso().zRot > 0.16F,
                "Juggernaut heavy stomp must drive pronounced shoulder roll sway");
        assertTrue(shiftXPos - model.getPelvis().x > 1.2F,
                "Juggernaut heavy stomp must shift pelvis weight laterally onto stance leg");
    }

    @Test
    void spireSentinelAnimationsAreFiniteAndAccelerateContractHaloOnCharge() {
        ModelPart root = SpireSentinelModel.createBodyLayer().bakeRoot();
        SpireSentinelModel<SpireSentinelRenderState> model = new SpireSentinelModel<>(root);
        SpireSentinelRenderState state = new SpireSentinelRenderState();

        for (int i = 0; i <= 40; i++) {
            float frac = i / 40.0F;
            state.ageInTicks = i * 9.0F;
            state.yRot = (frac - 0.5F) * 160.0F;
            state.xRot = (frac - 0.5F) * 90.0F;
            state.chargeProgress = frac;
            state.firingVolley = i >= 30;
            state.deathTime = (i > 36) ? (i - 36) * 5.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "SpireSentinel step " + i);
        }

        // Verify energy halo rings spin faster & contract tightly when charging beam
        SpireSentinelRenderState idle = new SpireSentinelRenderState();
        idle.ageInTicks = 50.0F;
        idle.chargeProgress = 0.0F;
        model.setupAnim(idle);
        float idleAlphaRot = model.getRingAlpha().yRot;
        float idleRingScale = model.getRingAlpha().xScale;
        float idleIrisScale = model.getEyeIris().xScale;

        SpireSentinelRenderState charged = new SpireSentinelRenderState();
        charged.ageInTicks = 50.0F;
        charged.chargeProgress = 1.0F;
        model.setupAnim(charged);
        assertTrue(Math.abs(model.getRingAlpha().yRot) > Math.abs(idleAlphaRot) * 3.0F,
                "Energy halo must spin significantly faster during charge");
        assertTrue(model.getRingAlpha().xScale < idleRingScale - 0.15F,
                "Energy halo rings must contract tightly while charging");
        assertTrue(model.getEyeIris().xScale > idleIrisScale + 0.15F,
                "Optical iris must dilate during laser beam charge");

        // Verify sleek directional aerial hover pitch & lateral banking roll tilt
        SpireSentinelRenderState bankPos = new SpireSentinelRenderState();
        bankPos.ageInTicks = 20.0F;
        bankPos.hoverPitch = 0.24F;
        bankPos.hoverRoll = 0.26F;
        model.setupAnim(bankPos);
        float pitchFwd = model.getCoreBody().xRot;
        float rollRight = model.getCoreBody().zRot;

        SpireSentinelRenderState bankNeg = new SpireSentinelRenderState();
        bankNeg.ageInTicks = 20.0F;
        bankNeg.hoverPitch = -0.18F;
        bankNeg.hoverRoll = -0.26F;
        model.setupAnim(bankNeg);
        assertTrue(pitchFwd > model.getCoreBody().xRot + 0.30F,
                "SpireSentinel hoverPitch must tilt construct cleanly into aerial movement");
        assertTrue(rollRight > model.getCoreBody().zRot + 0.38F,
                "SpireSentinel hoverRoll must bank construct sleekly into strafes/turns");
    }

    @Test
    void abyssalGooHoundAnimationsAreFiniteAndDriveHuntingCrouchLeapAndBite() {
        ModelPart root = AbyssalGooHoundModel.createBodyLayer().bakeRoot();
        AbyssalGooHoundModel<AbyssalGooHoundRenderState> model = new AbyssalGooHoundModel<>(root);
        AbyssalGooHoundRenderState state = new AbyssalGooHoundRenderState();

        for (int i = 0; i <= 40; i++) {
            float frac = i / 40.0F;
            state.ageInTicks = i * 6.0F;
            state.walkAnimationPos = i * 1.8F;
            state.walkAnimationSpeed = Math.min(1.0F, frac * 1.2F);
            state.yRot = (frac - 0.5F) * 120.0F;
            state.xRot = (frac - 0.5F) * 60.0F;
            state.biteProgress = (i % 4 == 0) ? 0.5F : 0.0F;
            state.howlProgress = (i % 5 == 0) ? 0.5F : 0.0F;
            state.leaping = (i % 6 == 0);
            state.hunting = (i >= 15);
            state.deathTime = (i > 36) ? (i - 36) * 4.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "AbyssalGooHound step " + i);
        }

        // Verify hunting crouch drops body lower than calm idle and bite snaps jaw open
        AbyssalGooHoundRenderState calm = new AbyssalGooHoundRenderState();
        calm.ageInTicks = 10.0F;
        model.setupAnim(calm);
        float calmBodyY = model.getBody().y;
        float calmJawRot = model.getJaw().xRot;

        AbyssalGooHoundRenderState stalkBite = new AbyssalGooHoundRenderState();
        stalkBite.ageInTicks = 10.0F;
        stalkBite.hunting = true;
        stalkBite.biteProgress = 0.5F;
        model.setupAnim(stalkBite);
        assertTrue(model.getBody().y > calmBodyY + 1.0F, "Pack-hunt crouch must lower hound body");
        assertTrue(model.getJaw().xRot > calmJawRot + 0.5F, "Bite animation must snap lower jaw wide open");

        // Verify sinuous head, body & 2-segment whip-tail sway across stride/idle (half-cycle apart)
        AbyssalGooHoundRenderState weaveA = new AbyssalGooHoundRenderState();
        weaveA.ageInTicks = 8.0F;
        weaveA.walkAnimationPos = 2.0F;
        weaveA.walkAnimationSpeed = 0.85F;
        model.setupAnim(weaveA);
        float headYawA = model.getHead().yRot;
        float tailTipA = model.getTailTip().yRot;

        AbyssalGooHoundRenderState weaveB = new AbyssalGooHoundRenderState();
        weaveB.ageInTicks = 17.0F;
        weaveB.walkAnimationPos = 4.2F;
        weaveB.walkAnimationSpeed = 0.85F;
        model.setupAnim(weaveB);
        assertTrue(Math.abs(headYawA - model.getHead().yRot) > 0.08F,
                "AbyssalGooHound head must weave sinuously while stalking/running");
        assertTrue(Math.abs(tailTipA - model.getTailTip().yRot) > 0.25F,
                "AbyssalGooHound whip-tail must sway fluidly in counter-phase");
    }

    @Test
    void latexCultistAnimationsAreFiniteAndDriveRitualStaffLevitation() {
        ModelPart root = LatexCultistModel.createBodyLayer().bakeRoot();
        LatexCultistModel<LatexCultistRenderState> model = new LatexCultistModel<>(root);
        LatexCultistRenderState state = new LatexCultistRenderState();

        for (int i = 0; i <= 40; i++) {
            float frac = i / 40.0F;
            state.ageInTicks = i * 8.0F;
            state.walkAnimationPos = i * 1.2F;
            state.walkAnimationSpeed = 0.7F;
            state.yRot = (frac - 0.5F) * 120.0F;
            state.xRot = (frac - 0.5F) * 60.0F;
            state.attackProgress = (i % 3 == 0) ? frac : 0.0F;
            state.chantProgress = frac;
            state.armRaiseProgress = (i >= 20) ? frac : 0.0F;
            state.deathTime = (i > 36) ? (i - 36) * 4.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "LatexCultist step " + i);
        }

        // Verify ritual casting levitates cultist upward and raises staff anchor
        LatexCultistRenderState idle = new LatexCultistRenderState();
        idle.ageInTicks = 12.0F;
        model.setupAnim(idle);
        float idleBodyY = model.getBody().y;
        float idleAnchorY = model.getRightHandAnchor().y;

        LatexCultistRenderState casting = new LatexCultistRenderState();
        casting.ageInTicks = 12.0F;
        casting.chantProgress = 1.0F;
        casting.armRaiseProgress = 1.0F;
        model.setupAnim(casting);
        assertTrue(model.getBody().y < idleBodyY - 1.5F, "Ritual levitation must lift cultist body upward");
        assertTrue(model.getRightHandAnchor().y < idleAnchorY - 1.0F,
                "Ritual staff levitation must float right_hand_anchor upward");
    }

    @Test
    void latexCultistTranslateToHandMatchesVanillaWithoutDoubleAnchorDrop() {
        ModelPart root = LatexCultistModel.createBodyLayer().bakeRoot();
        LatexCultistModel<LatexCultistRenderState> model = new LatexCultistModel<>(root);

        // Idle armed cultist: translateToHand MUST match arm.translateAndRotate identically
        // (zero extra +9px drop from right_hand_anchor rest offset or left-arm offset!).
        LatexCultistRenderState idle = new LatexCultistRenderState();
        idle.ageInTicks = 18.0F;
        idle.walkAnimationPos = 2.4F;
        idle.walkAnimationSpeed = 0.65F;
        idle.rightArmPose = HumanoidModel.ArmPose.ITEM;
        idle.leftArmPose = HumanoidModel.ArmPose.ITEM;
        model.setupAnim(idle);

        PoseStack actualRight = new PoseStack();
        model.translateToHand(idle, HumanoidArm.RIGHT, actualRight);
        PoseStack expectedRight = new PoseStack();
        model.getRightArm().translateAndRotate(expectedRight);
        assertMatrixEquals(expectedRight.last().pose(), actualRight.last().pose(), 1.0E-5F,
                "Idle RIGHT translateToHand must match vanilla rightArm.translateAndRotate (no +9px drop)");

        PoseStack actualLeft = new PoseStack();
        model.translateToHand(idle, HumanoidArm.LEFT, actualLeft);
        PoseStack expectedLeft = new PoseStack();
        model.getLeftArm().translateAndRotate(expectedLeft);
        assertMatrixEquals(expectedLeft.last().pose(), actualLeft.last().pose(), 1.0E-5F,
                "Idle LEFT translateToHand must match vanilla leftArm.translateAndRotate (no +9px drop)");

        // Ritual casting: applies ONLY the subtle casting levitation delta (never the +9px rest drop!)
        LatexCultistRenderState casting = new LatexCultistRenderState();
        casting.ageInTicks = 12.0F;
        casting.chantProgress = 1.0F;
        casting.armRaiseProgress = 1.0F;
        casting.rightArmPose = HumanoidModel.ArmPose.THROW_TRIDENT;
        model.setupAnim(casting);

        PoseStack castActual = new PoseStack();
        model.translateToHand(casting, HumanoidArm.RIGHT, castActual);
        PoseStack castArmOnly = new PoseStack();
        model.getRightArm().translateAndRotate(castArmOnly);

        Vector3f castOrigin = castActual.last().pose().transformPosition(new Vector3f());
        Vector3f armOrigin = castArmOnly.last().pose().transformPosition(new Vector3f());
        float deltaPx = castOrigin.distance(armOrigin) * 16.0F;
        assertTrue(deltaPx > 1.0F && deltaPx < 4.5F,
                "Casting levitation delta should be subtle (~2-3px), not +9px drop; got " + deltaPx + "px");

        // Returning to idle clears activeLevitation cleanly
        model.setupAnim(idle);
        PoseStack backToIdle = new PoseStack();
        model.translateToHand(idle, HumanoidArm.RIGHT, backToIdle);
        assertMatrixEquals(expectedRight.last().pose(), backToIdle.last().pose(), 1.0E-5F,
                "Returning to idle must clear ritual levitation delta completely");
    }

    @Test
    void all3DWeaponModelsHaveGroundedAlignedThirdPersonHandTransforms() throws IOException {
        Path itemModelsDir = projectRoot.resolve("src/main/resources/assets/latexcraft/models/item");
        List<String> all3DWeapons = List.of(
                "cult_goo_glaive.json",
                "rubber_rope_launcher.json",
                "latex_whip_3d.json",
                "goo_sprayer_3d.json",
                "rubber_steel_blade_3d.json",
                "rubber_steel_baton_3d.json",
                "rubber_steel_maul_3d.json",
                "chain_bolas.json",
                "latex_leash_3d.json"
        );

        for (String modelFile : all3DWeapons) {
            Path path = itemModelsDir.resolve(modelFile);
            assertTrue(Files.isRegularFile(path), "Missing 3D weapon model: " + modelFile);
            JsonObject root = JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonObject display = root.getAsJsonObject("display");
            assertNotNull(display, "Missing display block in " + modelFile);
            for (String ctx : List.of("thirdperson_righthand", "thirdperson_lefthand")) {
                JsonObject tf = display.getAsJsonObject(ctx);
                assertNotNull(tf, "Missing display." + ctx + " in " + modelFile);
                for (String key : List.of("rotation", "translation", "scale")) {
                    JsonArray arr = tf.getAsJsonArray(key);
                    assertEquals(3, arr.size(), modelFile + " " + ctx + "." + key + " must have 3 floats");
                    for (int i = 0; i < 3; i++) {
                        assertTrue(Float.isFinite(arr.get(i).getAsFloat()),
                                "Non-finite float in " + modelFile + " " + ctx + "." + key);
                    }
                }
            }
        }

        // Exact MC 26.4 ItemInHandLayer + ItemTransform simulation for cult_goo_glaive (Cultist & Player, R & L)
        JsonObject glaiveDisp = JsonParser.parseString(
                Files.readString(itemModelsDir.resolve("cult_goo_glaive.json"), StandardCharsets.UTF_8))
                .getAsJsonObject().getAsJsonObject("display");
        ModelPart cultistRoot = LatexCultistModel.createBodyLayer().bakeRoot();
        LatexCultistModel<LatexCultistRenderState> cultistModel = new LatexCultistModel<>(cultistRoot);
        LatexCultistRenderState cultistState = new LatexCultistRenderState();
        cultistState.rightArmPose = HumanoidModel.ArmPose.ITEM;
        cultistState.leftArmPose = HumanoidModel.ArmPose.ITEM;
        cultistModel.setupAnim(cultistState);

        for (boolean leftHand : new boolean[] {false, true}) {
            String ctx = leftHand ? "thirdperson_lefthand" : "thirdperson_righthand";
            PoseStack pose = new PoseStack();
            // LivingEntityRenderer entity base (entity facing +Z, +Y up)
            pose.rotate(Axis.YP.rotationDegrees(180.0F));
            pose.scale(-1.0F, -1.0F, 1.0F);
            pose.translate(0.0F, -1.501F, 0.0F);
            cultistModel.translateToHand(cultistState, leftHand ? HumanoidArm.LEFT : HumanoidArm.RIGHT, pose);
            Matrix4f armWorld = new Matrix4f(pose.last().pose());
            Vector3f fistWorld = armWorld.transformPosition(
                    new Vector3f((leftHand ? 1.0F : -1.0F) / 16.0F, 10.0F / 16.0F, -2.0F / 16.0F));

            Matrix4f itemWorld = applyThirdPersonItemTransform(armWorld, leftHand, glaiveDisp.getAsJsonObject(ctx));
            Vector3f grip = itemWorld.transformPosition(new Vector3f(8.0F / 16.0F, 3.5F / 16.0F, 8.0F / 16.0F));
            Vector3f butt = itemWorld.transformPosition(new Vector3f(8.0F / 16.0F, -8.5F / 16.0F, 8.0F / 16.0F));
            Vector3f tip = itemWorld.transformPosition(new Vector3f(6.0F / 16.0F, 26.6F / 16.0F, 8.0F / 16.0F));
            Vector3f edge = itemWorld.transformPosition(new Vector3f(11.8F / 16.0F, 20.0F / 16.0F, 8.0F / 16.0F))
                    .sub(itemWorld.transformPosition(new Vector3f(8.0F / 16.0F, 20.0F / 16.0F, 8.0F / 16.0F)))
                    .normalize();
            Vector3f shaftDir = new Vector3f(tip).sub(butt).normalize();
            double pitchDeg = Math.toDegrees(Math.asin(Math.clamp(shaftDir.y, -1.0F, 1.0F)));

            assertTrue(grip.distance(fistWorld) * 16.0F < 1.0F,
                    "cult_goo_glaive " + ctx + " shaft grip must sit centered in gauntlet (<1px)");
            assertTrue(butt.y > 0.12F,
                    "cult_goo_glaive " + ctx + " butt must clear the ground, got Y=" + butt.y);
            assertTrue(pitchDeg >= 50.0 && pitchDeg <= 80.0,
                    "cult_goo_glaive " + ctx + " must be held at an upright/forward polearm angle, got " + pitchDeg);
            assertTrue(edge.z > 0.75F,
                    "cult_goo_glaive " + ctx + " curved blade edge must face forward (+Z), got " + edge);
        }

        // Exact third-person simulation for rubber_rope_launcher (must aim forward, NEVER nose-down into grass!)
        JsonObject launcherDisp = JsonParser.parseString(
                Files.readString(itemModelsDir.resolve("rubber_rope_launcher.json"), StandardCharsets.UTF_8))
                .getAsJsonObject().getAsJsonObject("display");
        Matrix4f playerArm = buildPlayerIdleRightArmWorld();
        Vector3f playerFist = playerArm.transformPosition(new Vector3f(-1.0F / 16.0F, 10.0F / 16.0F, -2.0F / 16.0F));
        Matrix4f launcherWorld = applyThirdPersonItemTransform(
                playerArm, false, launcherDisp.getAsJsonObject("thirdperson_righthand"));
        Vector3f launcherGrip = launcherWorld.transformPosition(new Vector3f(8.0F / 16.0F, 4.3F / 16.0F, 11.7F / 16.0F));
        Vector3f launcherBack = launcherWorld.transformPosition(new Vector3f(8.0F / 16.0F, 8.5F / 16.0F, 14.9F / 16.0F));
        Vector3f launcherMuzzle = launcherWorld.transformPosition(new Vector3f(8.0F / 16.0F, 8.5F / 16.0F, -7.2F / 16.0F));
        Vector3f barrelDir = new Vector3f(launcherMuzzle).sub(launcherBack).normalize();
        assertTrue(launcherGrip.distance(playerFist) * 16.0F < 1.0F,
                "rubber_rope_launcher pistol grip must sit centered in fist");
        assertTrue(barrelDir.z > 0.90F && Math.abs(barrelDir.y) < 0.25F,
                "rubber_rope_launcher barrel must aim straight forward (+Z), got " + barrelDir);
        assertTrue(launcherMuzzle.y > 0.85F,
                "rubber_rope_launcher muzzle must be held at hip/chest height, got Y=" + launcherMuzzle.y);

        // Exact third-person simulation for latex_whip_3d (lash tip must NEVER clip below Y = 0!)
        JsonObject whipDisp = JsonParser.parseString(
                Files.readString(itemModelsDir.resolve("latex_whip_3d.json"), StandardCharsets.UTF_8))
                .getAsJsonObject().getAsJsonObject("display");
        Matrix4f whipWorld = applyThirdPersonItemTransform(
                playerArm, false, whipDisp.getAsJsonObject("thirdperson_righthand"));
        Vector3f whipGrip = whipWorld.transformPosition(new Vector3f(8.0F / 16.0F, 4.55F / 16.0F, 8.0F / 16.0F));
        Vector3f whipTip = whipWorld.transformPosition(new Vector3f(7.95F / 16.0F, 9.27F / 16.0F, -12.09F / 16.0F));
        assertTrue(whipGrip.distance(playerFist) * 16.0F < 1.0F,
                "latex_whip_3d grip must sit centered in fist");
        assertTrue(whipTip.y > 0.08F,
                "latex_whip_3d hanging lash tip must stay above ground, got Y=" + whipTip.y);
    }

    @Test
    void latexLeviathanAnimationsAreFiniteAndDriveSerpentCoilAndRoarTelegraph() {
        ModelPart root = LatexLeviathanModel.createBodyLayer().bakeRoot();
        LatexLeviathanModel<LatexLeviathanRenderState> model = new LatexLeviathanModel<>(root);
        LatexLeviathanRenderState state = new LatexLeviathanRenderState();

        for (int phase = 0; phase <= 2; phase++) {
            for (int i = 0; i <= 20; i++) {
                float frac = i / 20.0F;
                state.ageInTicks = i * 11.0F + phase * 40.0F;
                state.walkAnimationPos = i * 1.1F;
                state.walkAnimationSpeed = 0.65F;
                state.yRot = (frac - 0.5F) * 90.0F;
                state.xRot = (frac - 0.5F) * 50.0F;
                state.phaseIndex = phase;
                state.attackTimer = (i % 2 == 0) ? (20.0F * frac) : 0.0F;
                state.roarProgress = (i % 3 == 0) ? frac : 0.0F;
                state.deathTime = (phase == 2 && i > 17) ? (i - 17) * 6.0F : 0.0F;
                model.setupAnim(state);
                assertAllPartsFinite(root, "LatexLeviathan p" + phase + " step " + i);
            }
        }

        // Verify roar telegraph lifts spine, opens maw wide, and coils serpentine body
        LatexLeviathanRenderState calm = new LatexLeviathanRenderState();
        calm.ageInTicks = 15.0F;
        calm.phaseIndex = 1;
        model.setupAnim(calm);
        float calmJawRot = model.getJaw().xRot;
        float calmAbdomenY = model.getLowerAbdomen().y;

        LatexLeviathanRenderState roaring = new LatexLeviathanRenderState();
        roaring.ageInTicks = 15.0F;
        roaring.phaseIndex = 2;
        roaring.roarProgress = 1.0F;
        model.setupAnim(roaring);
        assertTrue(model.getJaw().xRot > calmJawRot + 0.5F, "Roar telegraph must unhinge Leviathan jaw wide");
        assertTrue(model.getLowerAbdomen().y < calmAbdomenY - 1.5F, "Roar telegraph must rear serpent spine upward");

        // Verify horned riveted shoulders flare dynamically on roar & head weaves sinuously in S-curve
        float roarShoulderL = model.getShoulderLeft().zRot;
        model.setupAnim(calm);
        assertTrue(roarShoulderL > model.getShoulderLeft().zRot + 0.14F,
                "Leviathan shoulders must flare outward during cobra roar telegraph");

        LatexLeviathanRenderState coilA = new LatexLeviathanRenderState();
        coilA.ageInTicks = 12.0F;
        coilA.phaseIndex = 1;
        model.setupAnim(coilA);
        float headRollA = model.getHead().zRot;
        float headYawA = model.getHead().yRot;

        LatexLeviathanRenderState coilB = new LatexLeviathanRenderState();
        coilB.ageInTicks = 32.0F;
        coilB.phaseIndex = 1;
        model.setupAnim(coilB);
        assertTrue(Math.abs(headRollA - model.getHead().zRot) > 0.04F
                        || Math.abs(headYawA - model.getHead().yRot) > 0.08F,
                "Leviathan head must weave sinuously along its serpentine coil");
    }

    // -------------------------------------------------------------------------
    // 4. Pack B SFX Integrity (Zero Vanilla SoundEvents.* Placeholders!)
    // -------------------------------------------------------------------------

    @Test
    void all5PackBEntitiesUseModSoundsV2WithZeroVanillaSoundEventsPlaceholders() throws IOException {
        for (String relPath : PACK_B_ENTITY_JAVA_RELPATHS) {
            Path javaFile = projectRoot.resolve(relPath);
            assertTrue(Files.isRegularFile(javaFile), "Missing Pack B entity file: " + javaFile);
            String src = Files.readString(javaFile, StandardCharsets.UTF_8);
            assertTrue(src.contains("ModSoundsV2."), "Expected ModSoundsV2 usage in " + relPath);
            assertFalse(src.contains("SoundEvents."),
                    "Vanilla SoundEvents placeholder must not remain in " + relPath);
        }
    }

    // -------------------------------------------------------------------------
    // 5. Bliss Vulkan Emissive Calibration (No Over-Bloom Blobs!)
    // -------------------------------------------------------------------------

    @Test
    void all5PackBEmissivesAreBlissCalibratedWithControlledBloomCoverage() throws IOException {
        for (Map.Entry<String, Integer> entry : PACK_B_MOBS_AND_ATLAS_SIZE.entrySet()) {
            String mobId = entry.getKey();
            Path emisPath = entityTexDir.resolve(mobId + "_emissive.png");
            BufferedImage img = ImageIO.read(emisPath.toFile());
            assertNotNull(img, "Failed to decode emissive PNG: " + emisPath);

            int total = img.getWidth() * img.getHeight();
            int lit = 0;
            int peak = 0;
            for (int y = 0; y < img.getHeight(); y++) {
                for (int x = 0; x < img.getWidth(); x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a > 0) {
                        lit++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        peak = Math.max(peak, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            double ratio = (double) lit / total;
            assertTrue(lit >= 32, mobId + " emissive has too few glowing pixels: " + lit);
            assertTrue(ratio < 0.08, mobId + " emissive ratio too dense for Bliss bloom: " + ratio);
            assertTrue(peak <= 252, mobId + " emissive peak exceeds HDR Bliss ceiling (252): " + peak);
        }
    }

    // -------------------------------------------------------------------------
    // 6. Pack B Elite/Boss Loot Tables & Strictly Boss-Exclusive Seeds
    // -------------------------------------------------------------------------

    @Test
    void all5PackBLootTablesAreValidMc264AndKeepLatexTreeSeedsBossExclusive() throws IOException {
        Path lootDir = projectRoot.resolve("src/main/resources/data/latexcraft/loot_table/entities");
        Set<String> validIds = new HashSet<>();
        validIds.addAll(ModIds.ALL_CANONICAL_IDS);
        validIds.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        for (String mobId : PACK_B_MOBS_AND_ATLAS_SIZE.keySet()) {
            Path lootPath = lootDir.resolve(mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing Pack B loot table: " + lootPath);
            String raw = Files.readString(lootPath, StandardCharsets.UTF_8);

            assertFalse(raw.contains("\"functions\""), "Legacy 'functions' key in MC 26.4 loot table: " + mobId);
            assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' key in MC 26.4 loot table: " + mobId);

            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", root.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, root.get("random_sequence").getAsString());

            JsonArray pools = root.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, "Expected >=3 loot pools for Pack B elite/boss " + mobId);

            boolean foundSeeds = false;
            for (JsonElement poolEl : pools) {
                JsonArray entries = poolEl.getAsJsonObject().getAsJsonArray("entries");
                for (JsonElement entryEl : entries) {
                    String itemName = entryEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemName.startsWith("latexcraft:"), "Expected latexcraft drop in " + mobId + ": " + itemName);
                    String path = itemName.substring("latexcraft:".length());
                    assertTrue(validIds.contains(path), "Unknown drop item '" + itemName + "' in " + mobId);
                    if (ModIdsV2.LATEX_TREE_SEEDS.equals(path)) {
                        foundSeeds = true;
                    }
                }
            }

            if ("latex_leviathan".equals(mobId)) {
                assertTrue(foundSeeds, "latex_leviathan loot table must include boss-exclusive latex_tree_seeds");
                assertTrue(pools.size() >= 5, "Expected rich multi-pool apex boss loot for latex_leviathan");
            } else {
                assertFalse(foundSeeds, "Non-boss Pack B mob must NOT drop latex_tree_seeds: " + mobId);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 7. Boss Phase Pacing, Telegraph Windows & Anti-Stunlock Invariants
    // -------------------------------------------------------------------------

    @Test
    void bossAndEliteCombatPacingTelegraphsAndThresholdsAreSkillBased() {
        // Crisp 100% -> 66% -> 33% boss HP phase transitions
        assertEquals(BossPhase.PHASE_1_AWAKENED, LeviathanPhaseMath.phaseForHealth(350.0, 350.0));
        assertEquals(BossPhase.PHASE_1_AWAKENED, LeviathanPhaseMath.phaseForHealth(234.5, 350.0)); // 67%
        assertEquals(BossPhase.PHASE_2_SURGE, LeviathanPhaseMath.phaseForHealth(231.0, 350.0));    // 66%
        assertEquals(BossPhase.PHASE_2_SURGE, LeviathanPhaseMath.phaseForHealth(119.0, 350.0));    // 34%
        assertEquals(BossPhase.PHASE_3_ABYSSAL_APEX, LeviathanPhaseMath.phaseForHealth(115.5, 350.0)); // 33%
        assertEquals(BossPhase.PHASE_3_ABYSSAL_APEX, LeviathanPhaseMath.phaseForHealth(1.0, 350.0));

        // Clear roar telegraph before AoE tentacle slam & anti-stunlock recovery windows
        assertTrue(LeviathanPhaseMath.SLAM_TELEGRAPH_TICKS >= 12,
                "Leviathan AoE slam must telegraph for >=12 ticks");
        assertTrue(LeviathanPhaseMath.GLOBAL_SPECIAL_RECOVERY_TICKS >= 24,
                "Leviathan specials must enforce >=24-tick recovery to prevent stunlock");
        assertTrue(LeviathanPhaseMath.POST_PHASE_SHIFT_RECOVERY_TICKS >= 30,
                "Leviathan phase transitions must grant >=30-tick recovery window");

        // Elite fairness invariants
        assertTrue(VulcanizedJuggernautEntity.KNOCKBACK_RESISTANCE >= 0.80);
        assertTrue(VulcanizedJuggernautEntity.SLAM_TOTAL_TICKS - VulcanizedJuggernautEntity.SLAM_IMPACT_TICK >= 12,
                "Juggernaut slam must have >=12-tick wind-up telegraph");
        assertTrue(VulcanizedJuggernautEntity.POST_SLAM_RECOVERY_TICKS >= 12,
                "Juggernaut slam must grant a fair recovery window");

        assertEquals(24, SpireSentinelEntity.CHARGE_DURATION_TICKS,
                "Spire Sentinel laser charge telegraph must be 24 ticks");
        assertTrue(SpireSentinelEntity.LOS_BREAK_CANCEL_TICKS >= 4 && SpireSentinelEntity.LOS_BREAK_CANCEL_TICKS <= 10,
                "Spire Sentinel pillar cover LOS break window must feel responsive");

        assertTrue(AbyssalGooHoundEntity.PACK_RALLY_COOLDOWN_TICKS >= 100,
                "Abyssal Goo Hound pack rally cooldown must prevent multi-hound roar spam");
        assertTrue(AbyssalGooHoundEntity.BARK_COOLDOWN_TICKS >= 40);
    }

    // -------------------------------------------------------------------------
    // 8. Boss ServerBossEvent Lifecycle, SynchedEntityData Guards & Chunk Safety
    // -------------------------------------------------------------------------

    @Test
    void leviathanEnforcesGhostFreeBossBarLifecycleAndFullPhasePersistence() throws IOException {
        Path bossFile = projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/boss/LatexLeviathanEntity.java");
        String src = Files.readString(bossFile, StandardCharsets.UTF_8);

        assertTrue(src.contains("public void remove(Entity.RemovalReason reason)"),
                "LatexLeviathanEntity must override remove(RemovalReason) to clear bossEvent on unload/kill");
        assertTrue(src.contains("this.bossEvent.removeAllPlayers()"),
                "LatexLeviathanEntity must removeAllPlayers() when clearing bossEvent");
        assertTrue(src.contains("this.bossEvent.setVisible(false)"),
                "LatexLeviathanEntity must hide bossEvent on death/removal");
        assertTrue(src.contains("if (this.isAlive() && !this.isRemoved())"),
                "startSeenByPlayer must refuse to attach dead/removed boss bar");
        assertTrue(src.contains("pruneStaleBossBarPlayers"),
                "LatexLeviathanEntity must prune stale/cross-dimension players from bossEvent");
        assertTrue(src.contains("lastSyncedBossProgress"),
                "LatexLeviathanEntity must diff-guard bossEvent.setProgress to avoid per-tick spam");
        assertTrue(src.contains("BossSpecialRecovery") && src.contains("syncBossBarOverlayForPhase"),
                "LatexLeviathanEntity must persist recovery cooldowns and restore phase boss-bar overlay");
        assertTrue(src.contains("level.isLoaded("),
                "LatexLeviathanEntity add summons must guard unloaded chunks with level.isLoaded(...)");
    }

    @Test
    void all5PackBEntitiesGuardSynchedEntityDataWritesAndChunkOrPlayerBounds() throws IOException {
        for (String relPath : PACK_B_ENTITY_JAVA_RELPATHS) {
            Path javaFile = projectRoot.resolve(relPath);
            String src = Files.readString(javaFile, StandardCharsets.UTF_8);

            // Every single entityData.set(...) call must be strictly guarded by a preceding entityData.get(...) != check
            int idx = 0;
            int setCount = 0;
            while ((idx = src.indexOf("this.entityData.set(", idx)) >= 0) {
                setCount++;
                int windowStart = Math.max(0, idx - 180);
                String before = src.substring(windowStart, idx);
                assertTrue(before.contains("this.entityData.get(") && before.contains("!="),
                        "Unguarded entityData.set(...) in " + relPath + " near offset " + idx);
                idx += 20;
            }
            assertTrue(setCount >= 1, "Expected at least one guarded entityData.set in " + relPath);
        }

        // SpireSentinel ground query & laser sightline guards
        String sentinelSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/sentinel/SpireSentinelEntity.java"),
                StandardCharsets.UTF_8);
        assertTrue(sentinelSrc.contains("this.level().isLoaded(cursor)"),
                "SpireSentinelEntity ground query must guard unloaded chunks with level().isLoaded(...)");
        assertTrue(sentinelSrc.contains("hasNearbyAlivePlayer("),
                "SpireSentinelEntity laser telegraph must check hasNearbyAlivePlayer before spawning particles");

        // Hound & Cultist bounded rally caps & cooldown guards
        String houndSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/hound/AbyssalGooHoundEntity.java"),
                StandardCharsets.UTF_8);
        assertTrue(houndSrc.contains("MAX_PACK_ALLIES_PER_RALLY") && houndSrc.contains("hasNearbyAlivePlayer("),
                "AbyssalGooHoundEntity must cap pack rally size and guard trail broadcasts");

        String cultistSrc = Files.readString(
                projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/cultist/LatexCultistEntity.java"),
                StandardCharsets.UTF_8);
        assertTrue(cultistSrc.contains("MAX_ALLIES_PER_RALLY") && cultistSrc.contains("if (this.alertCooldownTicks > 0"),
                "LatexCultistEntity must short-circuit alertNearbyCultists on cooldown before AABB scan");
    }

    // -------------------------------------------------------------------------
    // 9. Wave 5 Lock-In: Exact 1:1 Java Model <-> .bbmodel Parity & Clean Code
    // -------------------------------------------------------------------------

    @Test
    void all5PackBBbmodelsMatchCompiledJavaEntityModelCubesBonesAndTexturesByteForByte() throws IOException {
        Map<String, Supplier<LayerDefinition>> layerSuppliers = Map.of(
                "vulcanized_juggernaut", VulcanizedJuggernautModel::createBodyLayer,
                "spire_sentinel", SpireSentinelModel::createBodyLayer,
                "abyssal_goo_hound", AbyssalGooHoundModel::createBodyLayer,
                "latex_cultist", LatexCultistModel::createBodyLayer,
                "latex_leviathan", LatexLeviathanModel::createBodyLayer
        );

        for (Map.Entry<String, Supplier<LayerDefinition>> entry : layerSuppliers.entrySet()) {
            String mobId = entry.getKey();
            ModelPart bakedRoot = entry.getValue().get().bakeRoot();

            // Count every cube in the baked Java EntityModel via public ModelPart.visit(...)
            AtomicInteger javaCubeCount = new AtomicInteger(0);
            bakedRoot.visit(new PoseStack(), (pose, path, cubeIndex, cube) -> javaCubeCount.incrementAndGet());
            int javaBoneCount = bakedRoot.getAllParts().size() - 1; // exclude synthetic root container
            Function<String, ModelPart> lookup = bakedRoot.createPartLookup();

            // Parse matching .bbmodel and compare cubes, bones, and embedded PNG bytes 1:1
            JsonObject bb = JsonParser.parseString(
                    Files.readString(bbDir.resolve(mobId + ".bbmodel"), StandardCharsets.UTF_8)).getAsJsonObject();

            int bbCubeCount = bb.getAsJsonArray("elements").size();
            assertEquals(javaCubeCount.get(), bbCubeCount,
                    "Java EntityModel vs .bbmodel cube count mismatch for " + mobId);

            List<String> bbBoneNames = new ArrayList<>();
            collectOutlinerBoneNames(bb.getAsJsonArray("outliner"), bbBoneNames);
            assertEquals(javaBoneCount, bbBoneNames.size(),
                    "Java EntityModel vs .bbmodel bone count mismatch for " + mobId);
            for (String boneName : bbBoneNames) {
                assertNotNull(lookup.apply(boneName),
                        "Bone '" + boneName + "' in " + mobId + ".bbmodel missing from compiled Java model");
            }

            // Verify embedded diffuse & emissive PNGs match on-disk textures byte-for-byte
            JsonArray textures = bb.getAsJsonArray("textures");
            for (JsonElement texEl : textures) {
                JsonObject tex = texEl.getAsJsonObject();
                String fileName = tex.get("name").getAsString();
                String source = tex.get("source").getAsString();
                byte[] embedded = Base64.getDecoder().decode(source.substring("data:image/png;base64,".length()));
                byte[] onDisk = Files.readAllBytes(entityTexDir.resolve(fileName));
                assertTrue(Arrays.equals(onDisk, embedded),
                        "Embedded texture '" + fileName + "' in " + mobId + ".bbmodel drifted from on-disk PNG");
            }
        }
    }

    @Test
    void packBJavaSourcesContainZeroDeadTodosUnusedImportsOrStaleConstants() throws IOException {
        List<Path> packBFiles = new ArrayList<>();
        for (String model : List.of(
                "VulcanizedJuggernautModel.java",
                "SpireSentinelModel.java",
                "AbyssalGooHoundModel.java",
                "LatexCultistModel.java",
                "LatexLeviathanModel.java")) {
            packBFiles.add(projectRoot.resolve("src/main/java/com/latexcraft/v2/client/model/" + model));
        }
        for (String pkg : List.of("juggernaut", "sentinel", "hound", "cultist", "boss")) {
            try (Stream<Path> walk = Files.walk(projectRoot.resolve("src/main/java/com/latexcraft/v2/entity/" + pkg))) {
                walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java"))
                        .forEach(packBFiles::add);
            }
        }
        assertTrue(packBFiles.size() >= 25, "Expected full Pack B Java source set");

        Pattern importPat = Pattern.compile("^\\s*import\\s+(?:static\\s+)?[\\w.]+\\.(\\w+);\\s*$");
        Pattern todoPat = Pattern.compile("\\b(TODO|FIXME|XXX)\\b");

        for (Path file : packBFiles) {
            String rel = projectRoot.relativize(file).toString().replace('\\', '/');
            String src = Files.readString(file, StandardCharsets.UTF_8);
            assertFalse(todoPat.matcher(src).find(), "Stale TODO/FIXME in " + rel);
            assertFalse(src.contains("System.out."), "Debug System.out in " + rel);
            assertFalse(src.contains("w5-int-registries"), "Stale w5-int-registries doc in " + rel);

            List<String> lines = src.lines().toList();
            StringBuilder body = new StringBuilder();
            for (String line : lines) {
                if (!line.trim().startsWith("import ")) {
                    body.append(line).append('\n');
                }
            }
            String bodyStr = body.toString();
            for (String line : lines) {
                Matcher m = importPat.matcher(line);
                if (m.matches()) {
                    String sym = m.group(1);
                    assertTrue(Pattern.compile("\\b" + Pattern.quote(sym) + "\\b").matcher(bodyStr).find(),
                            "Unused import '" + sym + "' in " + rel);
                }
            }
        }
    }

    private static void collectOutlinerBoneNames(JsonArray nodes, List<String> out) {
        for (JsonElement el : nodes) {
            if (el.isJsonObject()) {
                JsonObject group = el.getAsJsonObject();
                out.add(group.get("name").getAsString());
                if (group.has("children") && group.get("children").isJsonArray()) {
                    collectOutlinerBoneNames(group.getAsJsonArray("children"), out);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    "Non-finite position in " + context);
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    "Non-finite rotation in " + context);
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    "Non-finite scale in " + context);
        }
    }

    private static void collectOutlinerCubeUuids(JsonArray nodes, Set<String> out) {
        for (JsonElement el : nodes) {
            if (el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
                out.add(el.getAsString());
            } else if (el.isJsonObject()) {
                JsonObject group = el.getAsJsonObject();
                if (group.has("children") && group.get("children").isJsonArray()) {
                    collectOutlinerCubeUuids(group.getAsJsonArray("children"), out);
                }
            }
        }
    }

    private static void assertMatrixEquals(Matrix4f expected, Matrix4f actual, float eps, String msg) {
        for (int c = 0; c < 4; c++) {
            for (int r = 0; r < 4; r++) {
                assertEquals(expected.get(c, r), actual.get(c, r), eps,
                        msg + " [col=" + c + ", row=" + r + "]");
            }
        }
    }

    private static Matrix4f buildPlayerIdleRightArmWorld() {
        Matrix4f m = new Matrix4f();
        m.rotateY((float) Math.toRadians(180.0));
        m.scale(-1.0F, -1.0F, 1.0F);
        m.translate(0.0F, -1.501F, 0.0F);
        m.translate(-5.0F / 16.0F, 2.0F / 16.0F, 0.0F);
        m.rotate(new Quaternionf().rotationZYX(0.0F, 0.0F, -(float) (Math.PI / 10.0)));
        return m;
    }

    private static Matrix4f applyThirdPersonItemTransform(
            Matrix4f armWorld, boolean leftHand, JsonObject displayTransform) {
        Matrix4f m = new Matrix4f(armWorld);
        // Exact MC 26.4 ItemInHandLayer.submitArmWithItem (adult)
        m.rotateX((float) Math.toRadians(-90.0));
        m.rotateY((float) Math.toRadians(180.0));
        m.translate((leftHand ? -1.0F : 1.0F) / 16.0F, 2.0F / 16.0F, -10.0F / 16.0F);

        // Exact MC 26.4 ItemTransform.apply(leftHand, pose)
        JsonArray rot = displayTransform.getAsJsonArray("rotation");
        JsonArray trans = displayTransform.getAsJsonArray("translation");
        JsonArray scale = displayTransform.getAsJsonArray("scale");
        float tx = (leftHand ? -trans.get(0).getAsFloat() : trans.get(0).getAsFloat()) / 16.0F;
        float ty = trans.get(1).getAsFloat() / 16.0F;
        float tz = trans.get(2).getAsFloat() / 16.0F;
        float rx = (float) Math.toRadians(rot.get(0).getAsFloat());
        float ry = (float) Math.toRadians(leftHand ? -rot.get(1).getAsFloat() : rot.get(1).getAsFloat());
        float rz = (float) Math.toRadians(leftHand ? -rot.get(2).getAsFloat() : rot.get(2).getAsFloat());
        m.translate(tx, ty, tz);
        m.rotate(new Quaternionf().rotationXYZ(rx, ry, rz));
        m.scale(scale.get(0).getAsFloat(), scale.get(1).getAsFloat(), scale.get(2).getAsFloat());
        m.translate(-0.5F, -0.5F, -0.5F);
        return m;
    }

    private static int[] readPngDimensions(byte[] png, String label) {
        assertTrue(png.length >= 24, "PNG too short: " + label);
        assertEquals((byte) 0x89, png[0], "Bad PNG magic[0]: " + label);
        assertEquals((byte) 0x50, png[1], "Bad PNG magic[1]: " + label);
        assertEquals((byte) 0x4E, png[2], "Bad PNG magic[2]: " + label);
        assertEquals((byte) 0x47, png[3], "Bad PNG magic[3]: " + label);
        ByteBuffer buf = ByteBuffer.wrap(png, 16, 8);
        return new int[] {buf.getInt(), buf.getInt()};
    }
}
