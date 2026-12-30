package com.latexcraft.v2.cross;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.client.fbx.mixin.LatexCraftMixinPlugin;
import java.awt.image.BufferedImage;
import java.lang.classfile.Annotation;
import java.lang.classfile.AnnotationElement;
import java.lang.classfile.AnnotationValue;
import java.lang.classfile.Attribute;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.attribute.RuntimeInvisibleAnnotationsAttribute;
import java.lang.classfile.attribute.RuntimeVisibleAnnotationsAttribute;
import java.lang.classfile.constantpool.PoolEntry;
import java.lang.classfile.constantpool.Utf8Entry;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java unit & asset verification suite for St. Andrew's Cross limb poses, seat offsets,
 * mixin registration/priority, mounted item-in-hand pose cycling, 3D model geometry, and calm
 * studio LabPBR maps.
 */
class CrossPoseTest {

    private static final Set<Double> VALID_MC_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    @Test
    void allFourLimbPosePresetsAreDistinctFiniteAndFollowMinecraftSignConventions() {
        CrossPoseMath.LimbPose xSpread = CrossPoseMath.computeLimbPose(CrossPose.X_SPREAD);
        CrossPoseMath.LimbPose highSuspend = CrossPoseMath.computeLimbPose(CrossPose.HIGH_SUSPEND);
        CrossPoseMath.LimbPose kneel = CrossPoseMath.computeLimbPose(CrossPose.KNEEL_RESTRAINT);
        CrossPoseMath.LimbPose sideLean = CrossPoseMath.computeLimbPose(CrossPose.SIDE_LEAN);

        assertEquals(xSpread, CrossPoseMath.computeLimbPose(null), "null pose must safely default to X_SPREAD");

        List<CrossPoseMath.LimbPose> all = List.of(xSpread, highSuspend, kneel, sideLean);
        assertEquals(4, new HashSet<>(all).size(), "All 4 CrossPose presets must produce distinct LimbPose values");

        for (CrossPoseMath.LimbPose p : all) {
            assertAllFinite(p);
            // MC ModelPart sign conventions: +zRot raises rightArm outward/up, -zRot raises leftArm outward/up
            assertTrue(p.rightArmZRot() > (float) Math.toRadians(70.0),
                    "rightArmZRot must raise right arm strongly outward/up (+zRot): " + p);
            assertTrue(p.leftArmZRot() < (float) Math.toRadians(-70.0),
                    "leftArmZRot must raise left arm strongly outward/up (-zRot): " + p);
            // +zRot spreads rightLeg outward, -zRot spreads leftLeg outward
            assertTrue(p.rightLegZRot() > 0.0f, "rightLegZRot must spread right leg outward (+zRot): " + p);
            assertTrue(p.leftLegZRot() < 0.0f, "leftLegZRot must spread left leg outward (-zRot): " + p);
        }

        // 1. X_SPREAD: bold symmetrical X-beam alignment
        assertEquals(xSpread.rightArmZRot(), -xSpread.leftArmZRot(), 1e-5f, "X_SPREAD arms must mirror symmetrically");
        assertEquals(xSpread.rightLegZRot(), -xSpread.leftLegZRot(), 1e-5f, "X_SPREAD legs must mirror symmetrically");
        assertTrue(xSpread.rightArmZRot() > (float) Math.toRadians(105.0)
                        && xSpread.rightArmZRot() < (float) Math.toRadians(140.0),
                "X_SPREAD arms should angle diagonally up along upper X-beams");
        assertTrue(xSpread.rightLegZRot() >= (float) Math.toRadians(25.0),
                "X_SPREAD legs should spread wide along lower X-beams");
        assertEquals(0.0f, xSpread.verticalModelDropPx(), 1e-6f);

        // 2. HIGH_SUSPEND: steepest overhead arms, head pitched down, narrow suspended legs
        assertTrue(highSuspend.rightArmZRot() > xSpread.rightArmZRot() + (float) Math.toRadians(20.0),
                "HIGH_SUSPEND arms must be raised markedly higher than X_SPREAD");
        assertTrue(highSuspend.leftArmZRot() < xSpread.leftArmZRot() - (float) Math.toRadians(20.0),
                "HIGH_SUSPEND left arm must be raised markedly higher than X_SPREAD");
        assertTrue(highSuspend.headXRot() > 0.1f, "HIGH_SUSPEND must tilt head slightly downward");
        assertTrue(highSuspend.rightLegZRot() < xSpread.rightLegZRot(),
                "HIGH_SUSPEND legs should dangle closer together than X_SPREAD");

        // 3. KNEEL_RESTRAINT: low drop, legs folded back, torso bowed forward, head looking up
        assertTrue(kneel.verticalModelDropPx() > 1.5f, "KNEEL_RESTRAINT must lower model vertically");
        assertTrue(kneel.leftLegXRot() > 0.7f && kneel.rightLegXRot() > 0.7f,
                "KNEEL_RESTRAINT must fold legs sharply backward for kneeling silhouette");
        assertTrue(kneel.bodyXRot() > 0.1f, "KNEEL_RESTRAINT torso should angle subtly forward");
        assertTrue(kneel.headXRot() < -0.1f, "KNEEL_RESTRAINT head should tilt upward");

        // 4. SIDE_LEAN: unmistakably asymmetric arms, legs, torso twist/roll, and head cant
        assertTrue(Math.abs(Math.abs(sideLean.rightArmZRot()) - Math.abs(sideLean.leftArmZRot())) > 0.5f,
                "SIDE_LEAN must have strongly asymmetric arm elevation");
        assertTrue(Math.abs(Math.abs(sideLean.rightLegZRot()) - Math.abs(sideLean.leftLegZRot())) > 0.25f,
                "SIDE_LEAN must have asymmetric leg stance");
        assertTrue(Math.abs(sideLean.bodyYRot()) > 0.15f && Math.abs(sideLean.bodyZRot()) > 0.1f,
                "SIDE_LEAN must visibly twist and cant the torso");
        assertTrue(Math.abs(sideLean.headYRot()) > 0.2f && Math.abs(sideLean.headZRot()) > 0.15f,
                "SIDE_LEAN must visibly glance and tilt the head");
    }

    @Test
    void seatOffsetsFacingsDismountAndLookClampingHoldAcrossAllPresets() {
        BlockPos anchor = new BlockPos(10, 64, -20);
        for (Direction facing : List.of(Direction.NORTH, Direction.SOUTH, Direction.EAST, Direction.WEST)) {
            CrossPoseMath.PoseTransform xSpread = CrossPoseMath.computePoseTransform(CrossPose.X_SPREAD, facing);
            CrossPoseMath.PoseTransform highSuspend = CrossPoseMath.computePoseTransform(CrossPose.HIGH_SUSPEND, facing);
            CrossPoseMath.PoseTransform kneel = CrossPoseMath.computePoseTransform(CrossPose.KNEEL_RESTRAINT, facing);
            CrossPoseMath.PoseTransform sideLean = CrossPoseMath.computePoseTransform(CrossPose.SIDE_LEAN, facing);

            // Vertical ordering: kneel < xSpread < highSuspend
            assertTrue(kneel.offsetY() < xSpread.offsetY(), "KNEEL_RESTRAINT sits lowest for " + facing);
            assertTrue(highSuspend.offsetY() > xSpread.offsetY(), "HIGH_SUSPEND sits highest for " + facing);
            assertTrue(kneel.crouchingVisual());
            assertFalse(xSpread.crouchingVisual());
            assertFalse(highSuspend.crouchingVisual());
            assertFalse(sideLean.crouchingVisual());

            // Front pad placement shifts in the facing direction from block center (0.5, 0.5)
            double fwdDot = (xSpread.offsetX() - 0.5) * facing.getStepX()
                    + (xSpread.offsetZ() - 0.5) * facing.getStepZ();
            assertEquals(CrossPoseMath.FRONT_PAD_FORWARD_BLOCKS, fwdDot, 1e-6);

            // SIDE_LEAN shifts laterally and tilts roll
            double lateralDist = Math.hypot(sideLean.offsetX() - xSpread.offsetX(), sideLean.offsetZ() - xSpread.offsetZ());
            assertTrue(lateralDist > 0.10, "SIDE_LEAN must offset laterally for " + facing);
            assertTrue(Math.abs(sideLean.bodyTiltRollDeg()) > 10.0f);

            // World-space conversion & safe dismount candidates
            Vec3 worldPos = xSpread.toWorldPos(anchor);
            assertEquals(anchor.getX() + xSpread.offsetX(), worldPos.x, 1e-9);
            assertEquals(anchor.getY() + xSpread.offsetY(), worldPos.y, 1e-9);
            assertEquals(anchor.getZ() + xSpread.offsetZ(), worldPos.z, 1e-9);

            List<CrossPoseMath.DismountOffset> candidates = CrossPoseMath.computeDismountCandidates(facing);
            assertEquals(6, candidates.size());
            assertEquals(CrossPoseMath.overheadFallbackOffset(), candidates.get(candidates.size() - 1));
        }

        // Clamped look helpers bound extreme camera angles and sanitize non-finite inputs
        assertEquals(0.0f, CrossPoseMath.clampLookPitchRad(Float.NaN));
        assertEquals(0.0f, CrossPoseMath.clampLookPitchRad(Float.POSITIVE_INFINITY));
        assertEquals(0.0f, CrossPoseMath.clampLookYawRad(Float.NaN));
        assertTrue(Math.abs(CrossPoseMath.clampLookPitchRad(90.0f)) <= 0.25f);
        assertTrue(Math.abs(CrossPoseMath.clampLookYawRad(-180.0f)) <= 0.45f);
        assertTrue(CrossPoseMath.clampLookPitchRad(20.0f) > 0.0f);
        assertTrue(CrossPoseMath.clampLookYawRad(-30.0f) < 0.0f);
    }

    @Test
    void mixinRegistrationPriorityUnconditionalApplicationAndMountedItemCyclingHold() throws Exception {
        Path root = locateProjectRoot();

        // 1. latexcraft.mixins.json must register CrossPosePlayerModelMixin in client[]
        Path mixinsJsonPath = root.resolve("src/main/resources/latexcraft.mixins.json");
        JsonObject mixinsJson = JsonParser.parseString(Files.readString(mixinsJsonPath, StandardCharsets.UTF_8))
                .getAsJsonObject();
        JsonArray clientMixins = mixinsJson.getAsJsonArray("client");
        boolean found = false;
        for (JsonElement el : clientMixins) {
            if ("CrossPosePlayerModelMixin".equals(el.getAsString())) {
                found = true;
                break;
            }
        }
        assertTrue(found, "CrossPosePlayerModelMixin must be registered in latexcraft.mixins.json client[]");

        // 2. Inspect compiled CrossPosePlayerModelMixin bytecode directly via JDK 25 ClassFile
        // (avoids Sponge Mixin's IllegalClassLoadError for registered mixins) to verify priority=900,
        // target PlayerModel, @Inject setupAnim(AvatarRenderState)V, and zero dev/fbxskins refs.
        Path mixinClassFile = root.resolve(
                "build/classes/java/main/com/latexcraft/client/fbx/mixin/CrossPosePlayerModelMixin.class"
        );
        assertTrue(Files.isRegularFile(mixinClassFile), "Missing compiled CrossPosePlayerModelMixin.class");
        ClassModel cm = ClassFile.of().parse(mixinClassFile);
        Integer mixinPriority = null;
        boolean targetsPlayerModel = false;
        for (Attribute<?> attr : cm.attributes()) {
            List<Annotation> anns = List.of();
            if (attr instanceof RuntimeInvisibleAnnotationsAttribute ria) {
                anns = ria.annotations();
            } else if (attr instanceof RuntimeVisibleAnnotationsAttribute rva) {
                anns = rva.annotations();
            }
            for (Annotation ann : anns) {
                if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(ann.className().stringValue())) {
                    for (AnnotationElement elem : ann.elements()) {
                        if ("priority".equals(elem.name().stringValue())
                                && elem.value() instanceof AnnotationValue.OfInt ofInt) {
                            mixinPriority = ofInt.intValue();
                        } else if ("value".equals(elem.name().stringValue())
                                && elem.value() instanceof AnnotationValue.OfArray arr) {
                            for (AnnotationValue v : arr.values()) {
                                if (v instanceof AnnotationValue.OfClass ofCls
                                        && "Lnet/minecraft/client/model/player/PlayerModel;"
                                                .equals(ofCls.className().stringValue())) {
                                    targetsPlayerModel = true;
                                }
                            }
                        }
                    }
                }
            }
        }
        assertTrue(targetsPlayerModel, "CrossPosePlayerModelMixin must target PlayerModel.class");
        assertEquals(900, mixinPriority,
                "CrossPosePlayerModelMixin must use priority=900 so it executes before fbxskins PlayerModelMixin (1000)");
        boolean hasSetupAnimDescriptor = false;
        for (PoolEntry pe : cm.constantPool()) {
            if (pe instanceof Utf8Entry u) {
                String s = u.stringValue();
                assertFalse(s.contains("dev/fbxskins/"),
                        "CrossPosePlayerModelMixin must have zero hard dev.fbxskins.* references");
                if (s.contains("setupAnim(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;)V")) {
                    hasSetupAnimDescriptor = true;
                }
            }
        }
        assertTrue(hasSetupAnimDescriptor,
                "CrossPosePlayerModelMixin must target setupAnim(AvatarRenderState)V");

        // 3. LatexCraftMixinPlugin must apply CrossPosePlayerModelMixin unconditionally (with or without fbxskins)
        LatexCraftMixinPlugin plugin = new LatexCraftMixinPlugin();
        assertTrue(plugin.shouldApplyMixin(
                "net.minecraft.client.model.player.PlayerModel",
                "com.latexcraft.client.fbx.mixin.CrossPosePlayerModelMixin"
        ));

        // 4. CrossPoseClientHandler must keep state.isPassenger = true for fbxskins upright=false passthrough
        String handlerSrc = Files.readString(
                root.resolve("src/main/java/com/latexcraft/v2/cross/client/CrossPoseClientHandler.java"),
                StandardCharsets.UTF_8
        );
        assertTrue(handlerSrc.contains("state.isPassenger = true;"),
                "CrossPoseClientHandler must preserve isPassenger=true so fbxskins Acting does not override limbs");
        assertTrue(handlerSrc.contains("CrossPoseMath.computeLimbPose(pose)"),
                "CrossPoseClientHandler must compute and attach CrossPoseMath.LimbPose");

        // 5. StAndrewsCrossBlock.useItemOn must cycle pose for already-mounted players even when holding an item
        String blockSrc = Files.readString(
                root.resolve("src/main/java/com/latexcraft/v2/cross/StAndrewsCrossBlock.java"),
                StandardCharsets.UTF_8
        );
        int useItemIdx = blockSrc.indexOf("protected InteractionResult useItemOn(");
        int useWithoutIdx = blockSrc.indexOf("protected InteractionResult useWithoutItem(");
        assertTrue(useItemIdx > 0 && useWithoutIdx > useItemIdx);
        String useItemBody = blockSrc.substring(useItemIdx, useWithoutIdx);
        assertTrue(useItemBody.contains("isMountedOnThisCross(") && useItemBody.contains("return cyclePose("),
                "useItemOn must cycle pose when the player is already mounted on this cross even while holding an item");
    }

    @Test
    void redesignedCrossModelAndCalmStudioLabPbrMapsMeetAaaQualityGates() throws Exception {
        Path assets = locateProjectRoot().resolve("src/main/resources/assets/latexcraft");

        // 1. Model geometry & UV checks
        JsonObject model = JsonParser.parseString(
                Files.readString(assets.resolve("models/block/st_andrews_cross.json"), StandardCharsets.UTF_8)
        ).getAsJsonObject();
        JsonArray elems = model.getAsJsonArray("elements");
        assertTrue(elems.size() >= 24 && elems.size() <= 36,
                "st_andrews_cross.json must stay in [24..36] elements, got " + elems.size());

        int cuffCount = 0;
        for (int i = 0; i < elems.size(); i++) {
            JsonObject el = elems.get(i).getAsJsonObject();
            String name = el.has("name") ? el.get("name").getAsString() : "";
            if (name.startsWith("cuff_")) {
                cuffCount++;
            }
            JsonArray f = el.getAsJsonArray("from");
            JsonArray t = el.getAsJsonArray("to");
            for (int c = 0; c < 3; c++) {
                double fv = f.get(c).getAsDouble();
                double tv = t.get(c).getAsDouble();
                assertTrue(fv >= -16.0 && fv <= 32.0 && tv >= -16.0 && tv <= 32.0 && fv <= tv,
                        "Out-of-bounds element " + name);
            }
            if (el.has("rotation")) {
                assertTrue(VALID_MC_ANGLES.contains(el.getAsJsonObject("rotation").get("angle").getAsDouble()));
            }
            for (Map.Entry<String, JsonElement> fe : el.getAsJsonObject("faces").entrySet()) {
                JsonArray uv = fe.getValue().getAsJsonObject().getAsJsonArray("uv");
                for (int u = 0; u < 4; u++) {
                    double v = uv.get(u).getAsDouble();
                    assertTrue(v >= 0.0 && v <= 16.0, "UV out of range on " + name);
                }
            }
        }
        assertEquals(12, cuffCount, "All 4 chunky 3-layer cuffs (12 cuff_* elements) must be present");

        // 2. Calm studio LabPBR normal & specular map checks
        BufferedImage diff = ImageIO.read(assets.resolve("textures/block/st_andrews_cross.png").toFile());
        BufferedImage norm = ImageIO.read(assets.resolve("textures/block/st_andrews_cross_n.png").toFile());
        BufferedImage spec = ImageIO.read(assets.resolve("textures/block/st_andrews_cross_s.png").toFile());
        assertNotNull(diff);
        assertNotNull(norm);
        assertNotNull(spec);
        int w = diff.getWidth();
        int h = diff.getHeight();
        assertEquals(w, norm.getWidth());
        assertEquals(h, norm.getHeight());
        assertEquals(w, spec.getWidth());
        assertEquals(h, spec.getHeight());

        double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
        int nPix = w * h;
        int leatherSpecCount = 0;
        int steelSpecCount = 0;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int nArgb = norm.getRGB(x, y);
                int nr = (nArgb >>> 16) & 0xFF;
                int ng = (nArgb >>> 8) & 0xFF;
                int na = (nArgb >>> 24) & 0xFF;
                assertTrue(nr >= 108 && nr <= 148, "Normal R out of calm [108..148] range: " + nr);
                assertTrue(ng >= 108 && ng <= 148, "Normal G out of calm [108..148] range: " + ng);
                assertTrue(na >= 16, "Normal height alpha must be >= 16, got " + na);
                sumR += nr;
                sumG += ng;
                sumR2 += (double) nr * nr;
                sumG2 += (double) ng * ng;

                int sArgb = spec.getRGB(x, y);
                int sr = (sArgb >>> 16) & 0xFF;
                int sg = (sArgb >>> 8) & 0xFF;
                int sa = (sArgb >>> 24) & 0xFF;
                assertEquals(255, sa, "st_andrews_cross_s.png alpha must be 255 (non-emissive)");
                if (sr == 185 && sg == 32) {
                    leatherSpecCount++;
                } else if (sr == 168 && sg == 236) {
                    steelSpecCount++;
                }
            }
        }
        double meanR = sumR / nPix;
        double meanG = sumG / nPix;
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / nPix - meanR * meanR));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / nPix - meanG * meanG));
        assertTrue(stdR <= 8.0 && stdG <= 8.0,
                String.format("Normal std must be <= 8.0 for calm studio shading, got stdR=%.2f stdG=%.2f", stdR, stdG));
        assertTrue(leatherSpecCount > 5000, "Expected substantial satin leather (R=185,G=32) region in _s.png");
        assertTrue(steelSpecCount > 2000, "Expected substantial brushed steel (R=168,G=236) region in _s.png");
    }

    @Test
    void phase5ApparatusUxDismountSafetyZeroGcAndFiveFillContractsHold() throws Exception {
        Path javaRoot = locateProjectRoot().resolve("src/main/java/com/latexcraft");

        // 1. StAndrewsCrossBlock: non-block mount + mounted cycling + BlockItem pass-through + static spark particle
        String crossBlockSrc = Files.readString(javaRoot.resolve("v2/cross/StAndrewsCrossBlock.java"), StandardCharsets.UTF_8);
        assertTrue(crossBlockSrc.contains("if (stack.getItem() instanceof BlockItem)"),
                "StAndrewsCrossBlock.useItemOn must pass through BlockItem for adjacent block placement");
        assertTrue(crossBlockSrc.contains("return mountOrInteract(level, pos, state, player);"),
                "StAndrewsCrossBlock.useItemOn must mount cleanly when holding a non-block item");
        assertTrue(crossBlockSrc.contains("CUFF_LATCH_SPARK"),
                "StAndrewsCrossBlock must hoist static CUFF_LATCH_SPARK particle options");

        // 2. CrossSeatEntity & VacbedSeatEntity: standing-pose dismount checks + isLoaded(head) guards + zero-GC
        String crossSeatSrc = Files.readString(javaRoot.resolve("v2/cross/CrossSeatEntity.java"), StandardCharsets.UTF_8);
        assertTrue(crossSeatSrc.contains("Pose.STANDING"),
                "CrossSeatEntity must validate standing bounding box on dismount so KNEEL_RESTRAINT never clips ceilings");
        assertTrue(crossSeatSrc.contains("level.isLoaded(headPos)"),
                "CrossSeatEntity must guard headPos chunk load during dismount scan");

        String vacbedBlockSrc = Files.readString(javaRoot.resolve("v2/vacbed/LatexVacbedBlock.java"), StandardCharsets.UTF_8);
        assertTrue(vacbedBlockSrc.contains("protected InteractionResult useItemOn("),
                "LatexVacbedBlock must override useItemOn so seated occupants release cleanly even while holding items");
        assertTrue(vacbedBlockSrc.contains("GAUGE_PULSE_DUST") && !vacbedBlockSrc.contains("new DustParticleOptions(VacbedLogic.GAUGE_PULSE_COLOR_RGB, 0.5f)\n                ,"),
                "LatexVacbedBlock must hoist GAUGE_PULSE_DUST instead of allocating in animateTick");
        assertFalse(vacbedBlockSrc.contains("Pose.SWIMMING"),
                "LatexVacbedBlock must never force Pose.SWIMMING");

        String vacbedSeatSrc = Files.readString(javaRoot.resolve("v2/vacbed/VacbedSeatEntity.java"), StandardCharsets.UTF_8);
        assertTrue(vacbedSeatSrc.contains("Pose.STANDING"),
                "VacbedSeatEntity must validate standing bounding box on dismount");
        assertTrue(vacbedSeatSrc.contains("GAUGE_PULSE_DUST") && vacbedSeatSrc.contains("RELEASE_SHEEN_DUST"),
                "VacbedSeatEntity must use hoisted static particle options for zero-GC gauge & release hiss");
        assertFalse(vacbedSeatSrc.contains("Pose.SWIMMING"),
                "VacbedSeatEntity must never force Pose.SWIMMING");

        // 3. PetBowlBlock: all 5 filled states + UseRemainder preservation + full-bowl guard + ambient latex sheen
        String petBowlSrc = Files.readString(javaRoot.resolve("v2/utility/PetBowlBlock.java"), StandardCharsets.UTF_8);
        for (String fillName : List.of("WATER", "MILK", "BLACK_LATEX", "WHITE_LATEX", "KIBBLE")) {
            assertTrue(petBowlSrc.contains("BowlFillType." + fillName),
                    "PetBowlBlock must handle fill type " + fillName);
        }
        assertTrue(petBowlSrc.contains("DataComponents.USE_REMAINDER"),
                "PetBowlBlock must preserve container remainders (e.g., soup bowls / honey bottles) on kibble fill");
        assertTrue(petBowlSrc.contains("public void animateTick("),
                "PetBowlBlock must emit calm glossy sheen particles on latex-filled bowls");
    }

    private static void assertAllFinite(CrossPoseMath.LimbPose p) {
        float[] vals = {
                p.headXRot(), p.headYRot(), p.headZRot(),
                p.bodyXRot(), p.bodyYRot(), p.bodyZRot(),
                p.leftArmXRot(), p.leftArmYRot(), p.leftArmZRot(),
                p.rightArmXRot(), p.rightArmYRot(), p.rightArmZRot(),
                p.leftLegXRot(), p.leftLegYRot(), p.leftLegZRot(),
                p.rightLegXRot(), p.rightLegYRot(), p.rightLegZRot(),
                p.verticalModelDropPx()
        };
        for (float v : vals) {
            assertTrue(Float.isFinite(v), "Non-finite LimbPose component in " + p);
        }
    }

    private static Path locateProjectRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources"))) {
                return cur;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root");
    }
}
