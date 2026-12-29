package com.oalgocraft.client.sable;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
import org.joml.Vector3f;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class SableSubLevelOutlineHelperTest {
    private static final double EPS = 1e-4;

    @Test
    void resolveCameraRelativeOriginFallsBackWhenTransformOrCameraMissing() {
        Vec3 fallbackNoOrigin = SableSubLevelOutlineHelper.resolveCameraRelativeOrigin(
                1.5, 2.5, -3.5, null, new Vec3(10.0, 20.0, 30.0));
        assertEquals(new Vec3(1.5, 2.5, -3.5), fallbackNoOrigin);

        Vec3 fallbackNoCamera = SableSubLevelOutlineHelper.resolveCameraRelativeOrigin(
                4.0, 5.0, 6.0, new Vec3(100.0, 64.0, -200.0), null);
        assertEquals(new Vec3(4.0, 5.0, 6.0), fallbackNoCamera);
    }

    @Test
    void resolveCameraRelativeOriginProjectsPlotCornerRelativeToCamera() {
        Vec3 globalOrigin = new Vec3(124.25, 72.5, -48.75);
        Vec3 cameraPos = new Vec3(120.0, 70.0, -50.0);

        Vec3 rel = SableSubLevelOutlineHelper.resolveCameraRelativeOrigin(
                16_000_000.0, 64.0, 16_000_000.0, globalOrigin, cameraPos);

        assertEquals(4.25, rel.x, EPS);
        assertEquals(2.5, rel.y, EPS);
        assertEquals(1.25, rel.z, EPS);
    }

    @Test
    void adjustClusterCameraHandlesNullAndZeroWithoutReallocating() {
        Vec3 camera = new Vec3(12.0, 65.0, -8.0);
        assertNull(SableSubLevelOutlineHelper.adjustClusterCamera(null, new Vec3(1.0, 2.0, 3.0)));
        assertSame(camera, SableSubLevelOutlineHelper.adjustClusterCamera(camera, null));
        assertSame(camera, SableSubLevelOutlineHelper.adjustClusterCamera(camera, Vec3.ZERO));
    }

    @Test
    void adjustClusterCameraCancelsPosePlotToProjectedCameraOffsetForRotatedSubgrid() {
        Vec3 posePos = new Vec3(42.5, 80.0, -17.25);
        Vec3 rotationPoint = new Vec3(16_000_010.5, 64.0, 16_000_020.5);
        Quaternionf orientation = new Quaternionf().rotateYXZ(0.65f, -0.3f, 0.2f);
        Vec3 camera = new Vec3(40.0, 79.0, -20.0);
        BlockPos anchor = new BlockPos(16_000_012, 66, 16_000_019);
        Vector3f localVertex = new Vector3f(0.25f, 0.75f, 0.5f);

        // Simulate SublevelRenderOffsetHelper.posePlotToProjected followed by BlockClusterOutline's
        // translate(anchor - adjustedCamera).
        Vec3 adjustedCamera = SableSubLevelOutlineHelper.adjustClusterCamera(camera, rotationPoint);
        assertNotNull(adjustedCamera);

        PoseStack poseStack = new PoseStack();
        poseStack.translate(posePos.x - camera.x, posePos.y - camera.y, posePos.z - camera.z);
        poseStack.rotate(orientation);
        poseStack.translate(camera.x, camera.y, camera.z);
        poseStack.translate(
                anchor.getX() - adjustedCamera.x,
                anchor.getY() - adjustedCamera.y,
                anchor.getZ() - adjustedCamera.z);

        Matrix4f mat = poseStack.last().pose();
        Vector3f rendered = mat.transformPosition(new Vector3f(localVertex));

        // Expected camera-relative position: (posePos - camera) + R(orientation) * ((anchor - rotationPoint) + v)
        Vector3f plotMinusPivot = new Vector3f(
                (float) ((anchor.getX() - rotationPoint.x) + localVertex.x),
                (float) ((anchor.getY() - rotationPoint.y) + localVertex.y),
                (float) ((anchor.getZ() - rotationPoint.z) + localVertex.z));
        Vector3f expected = orientation.transform(plotMinusPivot).add(
                (float) (posePos.x - camera.x),
                (float) (posePos.y - camera.y),
                (float) (posePos.z - camera.z));

        assertEquals(expected.x, rendered.x, 1e-3f);
        assertEquals(expected.y, rendered.y, 1e-3f);
        assertEquals(expected.z, rendered.z, 1e-3f);
    }

    @Test
    void snapshotChunkRepresentativesDeduplicatesCopiesMutableAndHandlesFaultyIterables() {
        assertTrue(SableSubLevelOutlineHelper.snapshotChunkRepresentatives(null).isEmpty());
        assertTrue(SableSubLevelOutlineHelper.snapshotChunkRepresentatives(List.of()).isEmpty());

        BlockPos.MutableBlockPos mutable = new BlockPos.MutableBlockPos(10, 64, 12);
        BlockPos sameChunk = new BlockPos(15, 70, 1);
        BlockPos otherChunk = new BlockPos(32, 64, -16);
        List<BlockPos> samples = SableSubLevelOutlineHelper.snapshotChunkRepresentatives(
                Arrays.asList(null, mutable, sameChunk, otherChunk));
        mutable.set(999, 999, 999);

        assertEquals(List.of(new BlockPos(10, 64, 12), otherChunk), samples);

        Iterable<BlockPos> exhausted = () -> {
            throw new IllegalStateException("already consumed");
        };
        assertTrue(SableSubLevelOutlineHelper.snapshotChunkRepresentatives(exhausted).isEmpty());
    }

    @Test
    void findFirstSubLevelMatchReturnsFirstPlotHitCenterAndSkipsNulls() {
        assertNull(SableSubLevelOutlineHelper.findFirstSubLevelMatch(null, (x, z) -> "sub"));
        assertNull(SableSubLevelOutlineHelper.findFirstSubLevelMatch(List.of(BlockPos.ZERO), null));

        BlockPos mainWorld = new BlockPos(5, 64, 5);
        BlockPos plotFirst = new BlockPos(16_000_004, 65, -32_000_002);
        BlockPos plotSecond = new BlockPos(16_000_005, 66, -32_000_001);
        List<double[]> queried = new ArrayList<>();

        SableSubLevelOutlineHelper.SubLevelMatch<String> match =
                SableSubLevelOutlineHelper.findFirstSubLevelMatch(
                        Arrays.asList(null, mainWorld, plotFirst, plotSecond),
                        (x, z) -> {
                            queried.add(new double[] {x, z});
                            return x > 1_000_000.0 ? "airship-plot" : null;
                        });

        assertNotNull(match);
        assertEquals("airship-plot", match.subLevel());
        assertEquals(Vec3.atCenterOf(plotFirst), match.center());
        assertEquals(2, queried.size());
        assertEquals(5.5, queried.get(0)[0], EPS);
        assertEquals(5.5, queried.get(0)[1], EPS);
        assertEquals(16_000_004.5, queried.get(1)[0], EPS);
        assertEquals(-32_000_001.5, queried.get(1)[1], EPS);

        assertNull(SableSubLevelOutlineHelper.findFirstSubLevelMatch(List.of(mainWorld), (x, z) -> null));
    }

    @Test
    void aabbTransformDefaultsEnabled() {
        assertTrue(SableSubLevelOutlineHelper.shouldDefaultAABBTransform());
    }

    @Test
    void mixinPluginGatesAllThreeSableOutlineMixinsOnRequiredModClasses() {
        String levelRenderer = "net.minecraft.client.renderer.LevelRenderer";
        String blockOutlineMixin = "com.oalgocraft.client.mixin.SableBlockOutlineMixin";
        String aabbTarget = "net.createmod.catnip.api.client.outliner.AABBOutline";
        String aabbMixin = "com.oalgocraft.client.mixin.SableCreateAABBOutlineMixin";
        String clusterTarget = "net.createmod.catnip.api.client.outliner.BlockClusterOutline";
        String clusterMixin = "com.oalgocraft.client.mixin.SableCreateBlockClusterOutlineMixin";

        Set<String> allPresent = Set.of(
                levelRenderer,
                aabbTarget,
                clusterTarget,
                "dev.ryanhcode.sable.Sable",
                "dev.ryanhcode.sable.mixinterface.PlotBlockRenderStateExtension",
                "dev.ryanhcode.sable.neoforge.mixinhelper.compatibility.create.renderers.AABBOutlineRenderingOptions",
                "dev.ryanhcode.sable.util.SublevelRenderOffsetHelper");

        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(levelRenderer, blockOutlineMixin, allPresent::contains));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(aabbTarget, aabbMixin, allPresent::contains));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(clusterTarget, clusterMixin, allPresent::contains));

        // Absent Sable disables all three mixins even when vanilla/Catnip targets exist.
        Set<String> catnipOnly = Set.of(levelRenderer, aabbTarget, clusterTarget);
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(levelRenderer, blockOutlineMixin, catnipOnly::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(aabbTarget, aabbMixin, catnipOnly::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(clusterTarget, clusterMixin, catnipOnly::contains));

        // Absent Catnip disables Create outline mixins while keeping vanilla block outline mixin active.
        Set<String> sableOnly = Set.of(
                levelRenderer,
                "dev.ryanhcode.sable.Sable",
                "dev.ryanhcode.sable.mixinterface.PlotBlockRenderStateExtension",
                "dev.ryanhcode.sable.neoforge.mixinhelper.compatibility.create.renderers.AABBOutlineRenderingOptions",
                "dev.ryanhcode.sable.util.SublevelRenderOffsetHelper");
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(levelRenderer, blockOutlineMixin, sableOnly::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(aabbTarget, aabbMixin, sableOnly::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(clusterTarget, clusterMixin, sableOnly::contains));
    }

    @Test
    void newSableOutlineMixinsAvoidOverwriteAndInlineFieldInitializers() throws Exception {
        for (String mixinInternal : List.of(
                "com/oalgocraft/client/mixin/SableBlockOutlineMixin",
                "com/oalgocraft/client/mixin/SableCreateAABBOutlineMixin",
                "com/oalgocraft/client/mixin/SableCreateBlockClusterOutlineMixin")) {
            try (InputStream in = SableSubLevelOutlineHelperTest.class
                    .getClassLoader()
                    .getResourceAsStream(mixinInternal + ".class")) {
                assertNotNull(in, mixinInternal + ".class must be present on test classpath");
                List<String> violations = new ArrayList<>();
                new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                    @Override
                    public MethodVisitor visitMethod(
                            int access, String name, String descriptor, String signature, String[] exceptions) {
                        if (name.startsWith("lambda$")) {
                            violations.add("synthetic lambda in mixin: " + name);
                        }
                        return new MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                                if ("Lorg/spongepowered/asm/mixin/Overwrite;".equals(desc)) {
                                    violations.add("@Overwrite on " + name);
                                }
                                return super.visitAnnotation(desc, visible);
                            }

                            @Override
                            public void visitFieldInsn(int opcode, String owner, String fName, String fDesc) {
                                if ("<init>".equals(name)
                                        && opcode == Opcodes.PUTFIELD
                                        && mixinInternal.equals(owner)) {
                                    violations.add("inline field initializer in <init> for " + fName);
                                }
                                super.visitFieldInsn(opcode, owner, fName, fDesc);
                            }
                        };
                    }
                }, 0);
                assertTrue(violations.isEmpty(), mixinInternal + " violations: " + violations);
            }
        }
    }
}
