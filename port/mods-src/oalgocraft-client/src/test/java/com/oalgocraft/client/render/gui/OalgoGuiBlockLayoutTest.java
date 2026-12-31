package com.oalgocraft.client.render.gui;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.util.List;
import org.joml.Matrix3x2f;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.junit.jupiter.api.Test;

final class OalgoGuiBlockLayoutTest {

    @Test
    void extractsOriginAndEffectiveScaleIncludingSequencedAssemblyParentScale() {
        // SequencedAssemblySubCategory$AssemblyPressing: translate(-5, 50) * scale(0.6) -> AnimatedPress.draw(12, 0)
        Matrix3x2f pose = new Matrix3x2f()
                .translate(100.0f, 40.0f)
                .translate(-5.0f, 50.0f)
                .scale(0.6f, 0.6f)
                .translate(12.0f, 0.0f);

        OalgoGuiBlockLayout.OriginAndScale os =
                OalgoGuiBlockLayout.extractOriginAndScale(pose, 0.0f, 0.0f, 24.0);

        assertEquals(100.0f - 5.0f + 0.6f * 12.0f, os.originX(), 1e-3f);
        assertEquals(90.0f, os.originY(), 1e-3f);
        assertEquals(0.6f * 24.0f, os.effectiveScale(), 1e-3f);
    }

    @Test
    void extractsNegativeScaleForCreateMainMenuMirroredCogwheels() {
        Matrix3x2f pose = new Matrix3x2f();
        OalgoGuiBlockLayout.OriginAndScale os =
                OalgoGuiBlockLayout.extractOriginAndScale(pose, 200.0f, 60.0f, -24.0);

        assertEquals(200.0f, os.originX(), 1e-3f);
        assertEquals(60.0f, os.originY(), 1e-3f);
        assertEquals(-24.0f, os.effectiveScale(), 1e-3f);

        // Determinant must remain negative (same as GuiItemAtlas scale(+s,-s,+s)) so faces are not culled.
        Matrix4f m = OalgoGuiBlockLayout.buildPartMatrix(
                os.originX(), os.originY(), os.effectiveScale(),
                45.0f, 0.0f, 0.0f,
                0.0f, 0.0f, 0.0f,
                0.0f, 30.0f, 0.0f,
                0.5f, 0.5f, 0.5f);
        assertTrue(m.determinant() < 0.0f, "Negative builder scale must preserve front-face winding");
    }

    @Test
    void animatedPressAlignsShaftHousingHeadAndBasinToSubPixelAccuracy() {
        OalgoGuiBlockScene.SceneConfig cfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedPress");

        OalgoGuiBlockLayout.ResolvedRotations shaftRot = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0,
                true, -15.5f, 22.5f, 45.0f,
                0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations housingRot = OalgoGuiBlockLayout.resolveRotations(
                true, -15.5f, 22.5f, 0.0f,
                false, 0, 0, 0,
                0.0f, 0.0f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());

        Vector3f shaftCenter = projectCenter(71, 22, 24, 0, 0, 0, shaftRot);
        Vector3f housingCenter = projectCenter(71, 22, 24, 0, 0, 0, housingRot);

        assertEquals(housingCenter.x, shaftCenter.x, 1e-3f);
        assertEquals(housingCenter.y, shaftCenter.y, 1e-3f);
        assertEquals(housingCenter.z, shaftCenter.z, 1e-3f);

        // Top face normal (0, 1, 0) must tilt toward viewer (+Z) so the top of the press is visible.
        Vector3f topNormal = projectNormal(24, housingRot, new Vector3f(0, 1, 0));
        assertTrue(topNormal.z > 0.2f, "Press top face must face viewer (+Z), got " + topNormal);
        assertTrue(topNormal.y < -0.9f, "Press top face must point up (-Y screen), got " + topNormal);

        // Z-axis shaft must spin purely around its own axle with zero wobble across all angles.
        Vector3f axle0 = projectDirection(24, resolvePressShaft(cfg, 0.0f), new Vector3f(0, 0, 1));
        Vector3f axle45 = projectDirection(24, resolvePressShaft(cfg, 45.0f), new Vector3f(0, 0, 1));
        Vector3f axle90 = projectDirection(24, resolvePressShaft(cfg, 90.0f), new Vector3f(0, 0, 1));
        assertVecClose(axle0, axle45, 1e-3f);
        assertVecClose(axle0, axle90, 1e-3f);
    }

    @Test
    void animatedDeployerPolePointsStraightDownTowardDepotAndAlignsWithCasing() {
        OalgoGuiBlockScene.SceneConfig cfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedDeployer");

        OalgoGuiBlockLayout.ResolvedRotations casingRot = OalgoGuiBlockLayout.resolveRotations(
                true, -15.5f, 22.5f, 0.0f, false, 0, 0, 0, 0, 0, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations poleRot = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 74.5f, 22.5f, 0.0f, 0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());

        assertEquals(90.0f, poleRot.blockXRot(), 1e-3f);
        assertEquals(0.0f, poleRot.blockYRot(), 1e-3f);

        Vector3f casingCenter = projectCenter(75, 22, 20, 0, 0, 0, casingRot);
        Vector3f poleCenter = projectCenter(75, 22, 20, 0, 0, 0, poleRot);
        assertVecClose(casingCenter, poleCenter, 1e-3f);

        // Hand sits on +Z end of deployer/pole.json (z = 12..21); must point straight DOWN (+Y screen, dx == 0).
        Vector3f handDir = projectDirection(20, poleRot, new Vector3f(0, 0, 1));
        assertEquals(0.0f, handDir.x, 1e-3f, "Deployer pole must point vertically down without sideways skew");
        assertTrue(handDir.y > 18.0f, "Deployer hand must point DOWN (+Y screen), got " + handDir);
    }

    @Test
    void animatedBlazeBurnerCentersBlazeHeadInsideCageInsteadOfOffset20Px() {
        OalgoGuiBlockScene.SceneConfig cfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedBlazeBurner");

        OalgoGuiBlockLayout.ResolvedRotations burnerRot = OalgoGuiBlockLayout.resolveRotations(
                true, -15.5f, 22.5f, 0.0f, false, 0, 0, 0, 0, 0, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations blazeRot = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -15.5f, 202.5f, 0.0f, 0.5f, 0.5f, 1.0f, 1.0f,
                cfg.mode(), cfg.camX(), cfg.camY());

        Vector3f burnerCenter = projectCenter(75, 22, 23, 0, 1.65f, 0, burnerRot);
        Vector3f blazeCenter = projectCenter(75, 22, 23, 1.0f, 1.8f, 1.0f, blazeRot);

        assertEquals(burnerCenter.x, blazeCenter.x, 1e-3f, "Blaze head X must align inside burner cage");
        assertTrue(Math.abs(blazeCenter.y - burnerCenter.y) < 5.0f, "Blaze head Y must sit inside burner cage");
    }

    @Test
    void animatedSawShaftSpinsWithoutWobbleAndBladePointsStraightUp() {
        OalgoGuiBlockScene.SceneConfig cfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedSaw");

        OalgoGuiBlockLayout.ResolvedRotations shaft0 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -15.5f, 112.5f, 0, 0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations shaft73 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -15.5f - 73.0f, 112.5f, 0, 0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        assertVecClose(
                projectDirection(25, shaft0, new Vector3f(1, 0, 0)),
                projectDirection(25, shaft73, new Vector3f(1, 0, 0)),
                1e-3f);

        // Blade protrudes +Z in model; must stick straight UP (-Y screen, dx == 0) out the top of the saw.
        OalgoGuiBlockLayout.ResolvedRotations bladeRot = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -15.5f, 22.5f, -90.0f, 0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
        Vector3f bladeProtrusion = projectDirection(25, bladeRot, new Vector3f(0, 0, 1));
        assertEquals(0.0f, bladeProtrusion.x, 1e-3f);
        assertTrue(bladeProtrusion.y < -20.0f, "Saw blade must point UP (-Y screen), got " + bladeProtrusion);
    }

    @Test
    void animatedCrushingWheelsAndCrafterCogSpinAroundTrueAxlesWithZeroWobble() {
        OalgoGuiBlockScene.SceneConfig crushCfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedCrushingWheels");
        OalgoGuiBlockLayout.ResolvedRotations w0 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 0, 67.5f, 0, 0.5f, 0.5f, 0, 0,
                crushCfg.mode(), crushCfg.camX(), crushCfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations w60 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 0, 67.5f, -60, 0.5f, 0.5f, 0, 0,
                crushCfg.mode(), crushCfg.camX(), crushCfg.camY());
        assertVecClose(
                projectDirection(22, w0, new Vector3f(1, 0, 0)),
                projectDirection(22, w60, new Vector3f(1, 0, 0)),
                1e-3f);

        OalgoGuiBlockScene.SceneConfig crafterCfg = OalgoGuiBlockScene.configForAnimatedClass(
                "com.simibubi.create.compat.jei.category.animations.AnimatedCrafter");
        OalgoGuiBlockLayout.ResolvedRotations c0 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 77.5f, -22.5f, 0, 0.5f, 0.5f, 0, 0,
                crafterCfg.mode(), crafterCfg.camX(), crafterCfg.camY());
        OalgoGuiBlockLayout.ResolvedRotations c75 = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 77.5f, -22.5f, 75, 0.5f, 0.5f, 0, 0,
                crafterCfg.mode(), crafterCfg.camX(), crafterCfg.camY());
        assertVecClose(
                projectDirection(22, c0, new Vector3f(0, 1, 0)),
                projectDirection(22, c75, new Vector3f(0, 1, 0)),
                1e-3f);
    }

    @Test
    void processingViaFanPlacesCatalystOverSecondShadowAndPreservesFanEndingRotation() {
        OalgoGuiBlockLayout.ResolvedRotations fanCasing = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -12.5f, 202.5f, 0, 0.5f, 0.5f, 0, 0,
                OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_FAN_ONLY, -12.5f, 22.5f);
        OalgoGuiBlockLayout.ResolvedRotations fanLava = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, false, 0, 0, 0, 0, 0, 0, 2.0f,
                OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_FAN_ONLY, -12.5f, 22.5f);
        OalgoGuiBlockLayout.ResolvedRotations fanEnding = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, 0.0f, 180.0f, 0.0f, 0.5f, 0.5f, 0, 2.0f,
                OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_FAN_ONLY, -12.5f, 22.5f);

        Vector3f fanPos = projectCenter(56, 33, 24, 0, 0, 0, fanCasing);
        Vector3f lavaPos = projectCenter(56, 33, 24, 0, 0, 2.0f, fanLava);

        // Fan shadow is centered around (72, 34.5), catalyst shadow around (91, 44.5).
        assertEquals(71.7f, fanPos.x, 0.5f);
        assertEquals(90.0f, lavaPos.x, 0.5f);
        assertTrue(lavaPos.z > fanPos.z + 30.0f, "Catalyst must render in front of fan");

        // FanEndingCategory's rotateBlock(0, 180, 0) did not bake (-12.5, 22.5); must stay (0, 180, 0).
        assertEquals(-12.5f, fanEnding.camXRot(), 1e-3f);
        assertEquals(22.5f, fanEnding.camYRot(), 1e-3f);
        assertEquals(0.0f, fanEnding.blockXRot(), 1e-3f);
        assertEquals(180.0f, fanEnding.blockYRot(), 1e-3f);
    }

    @Test
    void standaloneChainedRotateAndRotateBlockPreserveBothStages() {
        // AnimatedBulkFermenter / AnimatedGrindstone / CreateMainMenuScreen chain both rotate() and rotateBlock().
        OalgoGuiBlockLayout.ResolvedRotations combined = OalgoGuiBlockLayout.resolveRotations(
                true, -15.5f, 22.5f, 0.0f,
                true, 0.0f, 90.0f, 0.0f,
                0.5f, 0.5f, 0.0f, 0.0f,
                null, 0.0f, 0.0f);
        assertEquals(-15.5f, combined.camXRot(), 1e-3f);
        assertEquals(22.5f, combined.camYRot(), 1e-3f);
        assertEquals(0.0f, combined.blockXRot(), 1e-3f);
        assertEquals(90.0f, combined.blockYRot(), 1e-3f);
        assertEquals(0.5f, combined.rotOffZ(), 1e-3f);

        // AnimatedMillstone calls only rotateBlock(22.5, angle, 0) with no outer rotate -> top face visible.
        OalgoGuiBlockLayout.ResolvedRotations millstone = OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0,
                true, 22.5f, 22.5f, 0.0f,
                0.5f, 0.5f, 0.0f, 0.0f,
                null, 0.0f, 0.0f);
        Vector3f topNormal = projectNormal(22, millstone, new Vector3f(0, 1, 0));
        assertTrue(topNormal.z > 0.3f, "Millstone top face must face viewer (+Z), got " + topNormal);
    }

    @Test
    void pooledBatchDimensionsStayConstantAcrossPressAndSequencedAssemblyAnimationCycles() {
        for (float scale : new float[] {24.0f, 14.4f}) {
            OalgoGuiBlockLayout.Rect firstRect = null;
            for (int frame = 0; frame <= 20; frame++) {
                float headOffset = frame / 20.0f; // 0.0 -> 1.0 blocks downward
                OalgoGuiBlockLayout.Rect housing = OalgoGuiBlockLayout.computePartExtent(220.0f, 140.0f, scale);
                OalgoGuiBlockLayout.Rect head =
                        OalgoGuiBlockLayout.computePartExtent(220.0f, 140.0f + headOffset * scale, scale);
                OalgoGuiBlockLayout.Rect rect =
                        OalgoGuiBlockLayout.computeBatchRect(List.of(housing, head), 640, 360);
                assertNotNull(rect);
                if (firstRect == null) {
                    firstRect = rect;
                } else {
                    assertEquals(firstRect.width(), rect.width(),
                            "Batch width must stay stable across animation for scale=" + scale);
                    assertEquals(firstRect.height(), rect.height(),
                            "Batch height must stay stable across animation for scale=" + scale);
                }
            }
        }
    }

    @Test
    void offscreenElementsReturnNullAndGiantScaleCompressesZWithinOrthoClipPlanes() {
        assertNull(OalgoGuiBlockLayout.computeSinglePartRect(-500.0f, 100.0f, 24.0f, 640, 360));
        assertNull(OalgoGuiBlockLayout.computeSinglePartRect(100.0f, 100.0f, 0.0f, 640, 360));
        assertNull(OalgoGuiBlockLayout.computeSinglePartRect(Float.NaN, 100.0f, 24.0f, 640, 360));

        // Normal JEI preview at guiScale 2..4 stays uncompressed.
        assertEquals(1.0f, OalgoGuiBlockLayout.computeZCompression(24.0f, 2), 1e-5f);
        assertEquals(1.0f, OalgoGuiBlockLayout.computeZCompression(25.0f, 4), 1e-5f);

        // Giant ConfigScreen (scale = 200) at 4K guiScale = 4 compresses Z cleanly within [-1000, +1000].
        float zComp = OalgoGuiBlockLayout.computeZCompression(200.0f, 4);
        assertTrue(zComp < 1.0f && zComp > 0.0f);
        float maxCornerZ = (float) (Math.sqrt(3.0) * 200.0 * 4.0 * zComp);
        assertTrue(maxCornerZ < 900.0f, "Compressed Z must stay strictly inside ortho [-1000, 1000], got " + maxCornerZ);
    }

    @Test
    void mixinPluginGatesAllNewCatnipAndCreateJeiMixins() {
        List<String> newMixins = List.of(
                "com.oalgocraft.client.mixin.CatnipAbstractRenderElementMixin",
                "com.oalgocraft.client.mixin.CatnipGuiRenderBuilderMixin",
                "com.oalgocraft.client.mixin.CatnipGuiBlockModelRenderBuilderMixin",
                "com.oalgocraft.client.mixin.CatnipGuiFluidMixin",
                "com.oalgocraft.client.mixin.CreateJeiAnimatedBatchMixin",
                "com.oalgocraft.client.mixin.CreateJeiFanCategoryMixin");
        for (String mixin : newMixins) {
            assertFalse(
                    OalgoClientMixinPlugin.shouldApplyMixin("com.example.Missing", mixin, name -> false),
                    mixin + " must be skipped when target class is absent");
            assertTrue(
                    OalgoClientMixinPlugin.shouldApplyMixin("com.example.Present", mixin, name -> true),
                    mixin + " must apply when target class is present");
        }
    }

    @Test
    void newCatnipAndCreateJeiMixinsAvoidOverwriteAndInlineFieldInitializers() throws Exception {
        List<String> mixinInternalNames = List.of(
                "com/oalgocraft/client/mixin/CatnipAbstractRenderElementMixin",
                "com/oalgocraft/client/mixin/CatnipGuiRenderBuilderMixin",
                "com/oalgocraft/client/mixin/CatnipGuiBlockModelRenderBuilderMixin",
                "com/oalgocraft/client/mixin/CatnipGuiFluidMixin",
                "com/oalgocraft/client/mixin/CreateJeiAnimatedBatchMixin",
                "com/oalgocraft/client/mixin/CreateJeiFanCategoryMixin");
        for (String internalName : mixinInternalNames) {
            try (var in = OalgoGuiBlockLayoutTest.class.getClassLoader()
                    .getResourceAsStream(internalName + ".class")) {
                assertNotNull(in, internalName + ".class must be readable");
                org.objectweb.asm.tree.ClassNode cn = new org.objectweb.asm.tree.ClassNode();
                new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(cn, 0);
                for (org.objectweb.asm.tree.MethodNode mn : cn.methods) {
                    if (mn.visibleAnnotations != null) {
                        for (org.objectweb.asm.tree.AnnotationNode an : mn.visibleAnnotations) {
                            assertFalse(
                                    "Lorg/spongepowered/asm/mixin/Overwrite;".equals(an.desc),
                                    internalName + "." + mn.name + " must not use @Overwrite");
                        }
                    }
                    if ("<init>".equals(mn.name)) {
                        for (org.objectweb.asm.tree.AbstractInsnNode insn = mn.instructions.getFirst();
                                insn != null;
                                insn = insn.getNext()) {
                            assertFalse(
                                    insn.getOpcode() == org.objectweb.asm.Opcodes.PUTFIELD,
                                    internalName + ".<init> must not have inline PUTFIELD initializers");
                        }
                    }
                }
            }
        }
    }

    private static OalgoGuiBlockLayout.ResolvedRotations resolvePressShaft(
            OalgoGuiBlockScene.SceneConfig cfg, float angle) {
        return OalgoGuiBlockLayout.resolveRotations(
                false, 0, 0, 0, true, -15.5f, 22.5f, angle, 0.5f, 0.5f, 0, 0,
                cfg.mode(), cfg.camX(), cfg.camY());
    }

    private static Vector3f projectCenter(
            float ox, float oy, float scale, float xL, float yL, float zL,
            OalgoGuiBlockLayout.ResolvedRotations r) {
        Matrix4f m = OalgoGuiBlockLayout.buildPartMatrix(
                ox, oy, scale, r.camXRot(), r.camYRot(), r.camZRot(),
                xL, yL, zL, r.blockXRot(), r.blockYRot(), r.blockZRot(),
                r.rotOffX(), r.rotOffY(), r.rotOffZ());
        return m.transformPosition(0.5f, 0.5f, 0.5f, new Vector3f());
    }

    private static Vector3f projectDirection(float scale, OalgoGuiBlockLayout.ResolvedRotations r, Vector3f dir) {
        Matrix4f m = OalgoGuiBlockLayout.buildPartMatrix(
                0, 0, scale, r.camXRot(), r.camYRot(), r.camZRot(),
                0, 0, 0, r.blockXRot(), r.blockYRot(), r.blockZRot(),
                r.rotOffX(), r.rotOffY(), r.rotOffZ());
        return m.transformDirection(dir, new Vector3f());
    }

    private static Vector3f projectNormal(float scale, OalgoGuiBlockLayout.ResolvedRotations r, Vector3f nrm) {
        Matrix4f m = OalgoGuiBlockLayout.buildPartMatrix(
                0, 0, scale, r.camXRot(), r.camYRot(), r.camZRot(),
                0, 0, 0, r.blockXRot(), r.blockYRot(), r.blockZRot(),
                r.rotOffX(), r.rotOffY(), r.rotOffZ());
        return m.normal(new org.joml.Matrix3f()).transform(nrm, new Vector3f()).normalize();
    }

    private static void assertVecClose(Vector3f expected, Vector3f actual, float eps) {
        assertEquals(expected.x, actual.x, eps, "x mismatch: expected " + expected + ", got " + actual);
        assertEquals(expected.y, actual.y, eps, "y mismatch: expected " + expected + ", got " + actual);
        assertEquals(expected.z, actual.z, eps, "z mismatch: expected " + expected + ", got " + actual);
    }
}
