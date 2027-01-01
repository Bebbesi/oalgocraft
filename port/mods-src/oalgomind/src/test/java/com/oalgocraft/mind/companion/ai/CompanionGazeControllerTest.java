package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionGazeController.GazeAngles;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 unit tests for {@link CompanionGazeController}: exact Minecraft cardinal
 * yaw/pitch math, vertical pitch clamping, 3D diagonal aim accuracy, owner-gaze parallax &amp; sky
 * projection, glass-window pass-through stepping, and defensive null/degenerate guards.
 */
class CompanionGazeControllerTest {

    private static final float ANGLE_EPS = 1e-3F;
    private static final double VEC_EPS = 1e-4;

    @Test
    void cardinalDirectionsMatchMinecraftConvention() {
        Vec3 eye = new Vec3(10.5, 65.62, -20.25);

        // South (+Z) -> yaw = 0, pitch = 0
        GazeAngles south = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, 0.0, 12.0));
        assertEquals(0.0F, south.yaw(), ANGLE_EPS);
        assertEquals(0.0F, south.pitch(), ANGLE_EPS);
        assertVecEquals(new Vec3(0.0, 0.0, 1.0), south.lookDir());

        // North (-Z) -> yaw = -180 (or |180|), pitch = 0
        GazeAngles north = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, 0.0, -12.0));
        assertEquals(180.0F, Math.abs(north.yaw()), ANGLE_EPS);
        assertEquals(0.0F, north.pitch(), ANGLE_EPS);
        assertVecEquals(new Vec3(0.0, 0.0, -1.0), north.lookDir());

        // East (+X) -> yaw = -90, pitch = 0
        GazeAngles east = CompanionGazeController.computeLookAngles(eye, eye.add(12.0, 0.0, 0.0));
        assertEquals(-90.0F, east.yaw(), ANGLE_EPS);
        assertEquals(0.0F, east.pitch(), ANGLE_EPS);
        assertVecEquals(new Vec3(1.0, 0.0, 0.0), east.lookDir());

        // West (-X) -> yaw = +90, pitch = 0
        GazeAngles west = CompanionGazeController.computeLookAngles(eye, eye.add(-12.0, 0.0, 0.0));
        assertEquals(90.0F, west.yaw(), ANGLE_EPS);
        assertEquals(0.0F, west.pitch(), ANGLE_EPS);
        assertVecEquals(new Vec3(-1.0, 0.0, 0.0), west.lookDir());
    }

    @Test
    void upAndDownTargetsClampPitchToMinus89AndPlus89() {
        Vec3 eye = new Vec3(0.0, 64.62, 0.0);

        // Directly overhead -> clamped to -89 (never -90 gimbal lock)
        GazeAngles straightUp = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, 20.0, 0.0));
        assertEquals(-89.0F, straightUp.pitch(), ANGLE_EPS);
        assertTrue(straightUp.lookDir().y > 0.999, "Straight up lookDir.y should be near +1");
        assertEquals(1.0, straightUp.lookDir().length(), VEC_EPS);

        // Extremely steep upward target -> clamped to -89
        GazeAngles steepUp = CompanionGazeController.computeLookAngles(eye, eye.add(0.01, 100.0, 0.0));
        assertEquals(-89.0F, steepUp.pitch(), ANGLE_EPS);

        // Directly below -> clamped to +89
        GazeAngles straightDown = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, -20.0, 0.0));
        assertEquals(89.0F, straightDown.pitch(), ANGLE_EPS);
        assertTrue(straightDown.lookDir().y < -0.999, "Straight down lookDir.y should be near -1");
        assertEquals(1.0, straightDown.lookDir().length(), VEC_EPS);

        // Extremely steep downward target -> clamped to +89
        GazeAngles steepDown = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, -100.0, -0.01));
        assertEquals(89.0F, steepDown.pitch(), ANGLE_EPS);

        // Direct clampPitch boundary verification
        assertEquals(-89.0F, CompanionGazeController.clampPitch(-90.0F));
        assertEquals(-89.0F, CompanionGazeController.clampPitch(-135.0F));
        assertEquals(89.0F, CompanionGazeController.clampPitch(90.0F));
        assertEquals(89.0F, CompanionGazeController.clampPitch(200.0F));
        assertEquals(0.0F, CompanionGazeController.clampPitch(Float.NaN));
        assertEquals(0.0F, CompanionGazeController.clampPitch(Float.POSITIVE_INFINITY));
    }

    @Test
    void diagonalHorizontalAnd3DTargetsRoundTripAccurately() {
        Vec3 eye = new Vec3(5.0, 70.62, 5.0);

        // Horizontal diagonals
        assertEquals(-45.0F, CompanionGazeController.computeLookAngles(eye, eye.add(10.0, 0.0, 10.0)).yaw(), ANGLE_EPS);
        assertEquals(-135.0F, CompanionGazeController.computeLookAngles(eye, eye.add(10.0, 0.0, -10.0)).yaw(), ANGLE_EPS);
        assertEquals(45.0F, CompanionGazeController.computeLookAngles(eye, eye.add(-10.0, 0.0, 10.0)).yaw(), ANGLE_EPS);
        assertEquals(135.0F, CompanionGazeController.computeLookAngles(eye, eye.add(-10.0, 0.0, -10.0)).yaw(), ANGLE_EPS);

        // 45-degree elevation toward south (+Z, +Y)
        GazeAngles upSouth = CompanionGazeController.computeLookAngles(eye, eye.add(0.0, 10.0, 10.0));
        assertEquals(0.0F, upSouth.yaw(), ANGLE_EPS);
        assertEquals(-45.0F, upSouth.pitch(), ANGLE_EPS);

        // 45-degree depression toward east (+X, -Y)
        GazeAngles downEast = CompanionGazeController.computeLookAngles(eye, eye.add(10.0, -10.0, 0.0));
        assertEquals(-90.0F, downEast.yaw(), ANGLE_EPS);
        assertEquals(45.0F, downEast.pitch(), ANGLE_EPS);

        // Arbitrary 3D oblique target: lookDir must match exact normalized displacement vector
        Vec3 target = new Vec3(17.5, 79.12, -8.25);
        GazeAngles oblique = CompanionGazeController.computeLookAngles(eye, target);
        Vec3 expectedDir = target.subtract(eye).normalize();
        assertVecEquals(expectedDir, oblique.lookDir());
        assertEquals(1.0, oblique.lookDir().length(), VEC_EPS);
        assertNotNull(oblique.targetSummary());
        assertFalse(oblique.targetSummary().isBlank());
    }

    @Test
    void anglesFromDirectionHandlesEnglishItalianAndVerticalFallbackYaw() {
        GazeAngles north = CompanionGazeController.anglesFromDirection("north", 33.0F);
        assertNotNull(north);
        assertEquals(180.0F, Math.abs(north.yaw()), ANGLE_EPS);
        assertEquals(0.0F, north.pitch(), ANGLE_EPS);
        assertVecEquals(new Vec3(0.0, 0.0, -1.0), north.lookDir());

        GazeAngles est = CompanionGazeController.anglesFromDirection("est", 0.0F);
        assertNotNull(est);
        assertEquals(-90.0F, est.yaw(), ANGLE_EPS);
        assertVecEquals(new Vec3(1.0, 0.0, 0.0), est.lookDir());

        GazeAngles ovest = CompanionGazeController.anglesFromDirection("ovest", 0.0F);
        assertNotNull(ovest);
        assertEquals(90.0F, ovest.yaw(), ANGLE_EPS);

        GazeAngles sud = CompanionGazeController.anglesFromDirection("sud", 0.0F);
        assertNotNull(sud);
        assertEquals(0.0F, sud.yaw(), ANGLE_EPS);

        GazeAngles ne = CompanionGazeController.anglesFromDirection("NE", 0.0F);
        assertNotNull(ne);
        assertEquals(-135.0F, ne.yaw(), ANGLE_EPS);

        // Vertical directions preserve current yaw while clamping pitch to +/-89
        GazeAngles up = CompanionGazeController.anglesFromDirection("up", 42.5F);
        assertNotNull(up);
        assertEquals(42.5F, up.yaw(), ANGLE_EPS);
        assertEquals(-89.0F, up.pitch(), ANGLE_EPS);

        GazeAngles down = CompanionGazeController.anglesFromDirection("giu", -115.0F);
        assertNotNull(down);
        assertEquals(-115.0F, down.yaw(), ANGLE_EPS);
        assertEquals(89.0F, down.pitch(), ANGLE_EPS);

        assertNull(CompanionGazeController.anglesFromDirection("invalid_dir", 0.0F));
        assertNull(CompanionGazeController.anglesFromDirection("", 0.0F));
    }

    @Test
    void ownerGazeProjectionCorrectsParallaxToExactHitWorldPoint() {
        // Owner at (0, 65.62, 0) looks due South (yaw=0, pitch=0) and hits a cherry tree at (0, 65.62, 10).
        // Companion stands 10 blocks East at (10, 65.62, 0).
        // Companion MUST aim SW (dx=-10, dz=+10 -> yaw=+45 deg) to look at that exact world point!
        Vec3 ownerEye = new Vec3(0.0, 65.62, 0.0);
        Vec3 companionEye = new Vec3(10.0, 65.62, 0.0);
        Vec3 hitPos = new Vec3(0.0, 65.62, 10.0);

        GazeAngles projected = CompanionGazeController.projectOwnerGaze(
                companionEye, ownerEye, 0.0F, 0.0F, hitPos, "minecraft:cherry_leaves (through window)");

        assertEquals(45.0F, projected.yaw(), ANGLE_EPS);
        assertEquals(0.0F, projected.pitch(), ANGLE_EPS);
        assertVecEquals(hitPos.subtract(companionEye).normalize(), projected.lookDir());
        assertTrue(projected.targetSummary().contains("cherry_leaves"));

        // Elevated distant landmark hit
        Vec3 canopyHit = new Vec3(0.0, 75.62, 20.0);
        GazeAngles elevated = CompanionGazeController.projectOwnerGaze(
                new Vec3(4.0, 65.62, 0.0), ownerEye, 0.0F, -26.5F, canopyHit, "minecraft:cherry_leaves");
        Vec3 expected = canopyHit.subtract(new Vec3(4.0, 65.62, 0.0)).normalize();
        assertVecEquals(expected, elevated.lookDir());
        assertTrue(elevated.pitch() < -20.0F, "Companion must tilt head upward toward elevated canopy");
    }

    @Test
    void ownerGazeProjectionMatchesOwnerAnglesOnOpenSkyAndDegenerateHits() {
        Vec3 ownerEye = new Vec3(0.0, 65.62, 0.0);
        Vec3 companionEye = new Vec3(3.0, 65.62, -2.0);

        // Open sky miss (rayHitPos == null) -> matches owner's exact yaw & pitch (clamped -89..89)
        GazeAngles sky = CompanionGazeController.projectOwnerGaze(
                companionEye, ownerEye, -90.0F, -35.0F, null, "sky (through window)");
        assertEquals(-90.0F, sky.yaw(), ANGLE_EPS);
        assertEquals(-35.0F, sky.pitch(), ANGLE_EPS);
        assertVecEquals(CompanionGazeController.lookDirectionFromAngles(-90.0F, -35.0F), sky.lookDir());
        assertTrue(sky.targetSummary().contains("sky"));

        // Resolved synthetic target point lies 48 blocks along lookDir from companionEye
        Vec3 skyTarget = CompanionGazeController.resolveTargetPoint(companionEye, sky, null, 48.0);
        assertEquals(48.0, skyTarget.distanceTo(companionEye), 1e-3);
        GazeAngles roundTrip = CompanionGazeController.computeLookAngles(companionEye, skyTarget);
        assertEquals(sky.yaw(), roundTrip.yaw(), ANGLE_EPS);
        assertEquals(sky.pitch(), roundTrip.pitch(), ANGLE_EPS);

        // Owner looking straight up (-90) -> clamped safely to -89
        GazeAngles zenith = CompanionGazeController.projectOwnerGaze(
                companionEye, ownerEye, 215.0F, -90.0F, null, "sky");
        assertEquals(-145.0F, zenith.yaw(), ANGLE_EPS);
        assertEquals(-89.0F, zenith.pitch(), ANGLE_EPS);

        // Degenerate hit coinciding with companion's own eye -> safely falls back to owner's angles
        GazeAngles selfHit = CompanionGazeController.projectOwnerGaze(
                companionEye, ownerEye, 60.0F, 12.0F, companionEye, "self");
        assertEquals(60.0F, selfHit.yaw(), ANGLE_EPS);
        assertEquals(12.0F, selfHit.pitch(), ANGLE_EPS);
    }

    @Test
    void wrapDegreesAndDegenerateInputsStayFinite() {
        assertEquals(0.0F, CompanionGazeController.wrapDegrees(0.0F));
        assertEquals(0.0F, CompanionGazeController.wrapDegrees(-0.0F));
        assertEquals(0.0F, CompanionGazeController.wrapDegrees(360.0F));
        assertEquals(-180.0F, CompanionGazeController.wrapDegrees(180.0F));
        assertEquals(-180.0F, CompanionGazeController.wrapDegrees(-180.0F));
        assertEquals(-90.0F, CompanionGazeController.wrapDegrees(270.0F));
        assertEquals(90.0F, CompanionGazeController.wrapDegrees(-270.0F));
        assertEquals(0.0F, CompanionGazeController.wrapDegrees(Float.NaN));

        // Coincident eyePos and targetPos -> finite default, never NaN
        Vec3 pt = new Vec3(4.0, 65.0, 4.0);
        GazeAngles zero = CompanionGazeController.computeLookAngles(pt, pt);
        assertTrue(Float.isFinite(zero.yaw()));
        assertTrue(Float.isFinite(zero.pitch()));
        assertEquals(1.0, zero.lookDir().length(), VEC_EPS);

        // Null / NaN inputs -> safe finite fallback
        GazeAngles nullSafe = CompanionGazeController.computeLookAngles(null, pt);
        assertTrue(Float.isFinite(nullSafe.yaw()));
        assertTrue(Float.isFinite(nullSafe.pitch()));
        GazeAngles nanSafe = CompanionGazeController.computeLookAngles(
                new Vec3(Double.NaN, 0.0, 0.0), pt);
        assertTrue(Float.isFinite(nanSafe.yaw()));
        assertTrue(Float.isFinite(nanSafe.pitch()));
    }

    @Test
    void windowGlassDetectionAndBlockExitSteppingWorkCleanly() {
        assertTrue(CompanionGazeController.isTransparentWindowBlockId("minecraft:glass"));
        assertTrue(CompanionGazeController.isTransparentWindowBlockId("minecraft:pink_stained_glass_pane"));
        assertTrue(CompanionGazeController.isTransparentWindowBlockId("create:oak_window"));
        assertTrue(CompanionGazeController.isTransparentWindowBlockId("ae2:quartz_glass"));

        assertFalse(CompanionGazeController.isTransparentWindowBlockId("minecraft:stone"));
        assertFalse(CompanionGazeController.isTransparentWindowBlockId("minecraft:cherry_leaves"));
        assertFalse(CompanionGazeController.isTransparentWindowBlockId("minecraft:chest"));
        assertFalse(CompanionGazeController.isTransparentWindowBlockId("mod:glass_blower_table"));
        assertFalse(CompanionGazeController.isTransparentWindowBlockId(""));
        assertFalse(CompanionGazeController.isTransparentWindowBlockId(null));

        // Stepping through a unit glass block along +Z exits the block cleanly in one step
        BlockPos glassPos = new BlockPos(0, 65, 3);
        Vec3 hitFront = new Vec3(0.5, 65.5, 3.0);
        Vec3 afterStraight = CompanionGazeController.stepPastBlock(hitFront, new Vec3(0.0, 0.0, 1.0), glassPos);
        assertFalse(BlockPos.containing(afterStraight).equals(glassPos),
                "Straight stepPastBlock must exit the glass voxel in a single step");
        assertTrue(afterStraight.z > 4.0);

        // Diagonal ray at 45 deg also exits the voxel cleanly in one step
        Vec3 diagDir = new Vec3(1.0, 0.0, 1.0).normalize();
        Vec3 afterDiag = CompanionGazeController.stepPastBlock(new Vec3(0.2, 65.5, 3.0), diagDir, glassPos);
        assertFalse(BlockPos.containing(afterDiag).equals(glassPos),
                "Diagonal stepPastBlock must exit the glass voxel in a single step");
    }

    @Test
    void lookAtReturnsStructuredErrorWhenLevelOrCompanionMissing() {
        JsonObject res = CompanionGazeController.lookAt(null, null, new JsonObject());
        assertNotNull(res);
        assertFalse(res.get("ok").getAsBoolean());
        assertEquals("NO_LEVEL", res.get("code").getAsString());
    }

    private static void assertVecEquals(Vec3 expected, Vec3 actual) {
        assertEquals(expected.x, actual.x, VEC_EPS, "lookDir.x mismatch");
        assertEquals(expected.y, actual.y, VEC_EPS, "lookDir.y mismatch");
        assertEquals(expected.z, actual.z, VEC_EPS, "lookDir.z mismatch");
    }
}
