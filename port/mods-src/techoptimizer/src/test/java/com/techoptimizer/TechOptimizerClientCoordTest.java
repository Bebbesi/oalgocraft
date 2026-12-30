package com.techoptimizer;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

final class TechOptimizerClientCoordTest {
    @Test
    void rejectsNonFiniteAndOutOfBoundsParticleCoordinatesToPreventBlockPosBitWrap() {
        assertTrue(TechOptimizerClient.isValidParticleBlockCoord(0.0, 64.0, 0.0));
        assertTrue(TechOptimizerClient.isValidParticleBlockCoord(-29_999_999.0, -64.0, 29_999_999.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(Double.NaN, 64.0, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, Double.POSITIVE_INFINITY, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, 64.0, Double.NEGATIVE_INFINITY));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, 4096.0, 0.0),
                "Y outside 12-bit signed BlockPos.asLong range must not bit-wrap onto an occluded block");
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(0.0, -3000.0, 0.0));
        assertFalse(TechOptimizerClient.isValidParticleBlockCoord(50_000_000.0, 64.0, 0.0));
    }

    @Test
    void modDetectionManagerCachesRenderersFieldInsteadOfPerCallReflection() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream(
                "com/techoptimizer/detection/ModDetectionManager.class")) {
            org.junit.jupiter.api.Assertions.assertNotNull(in);
            java.util.List<String> calls = new java.util.ArrayList<>();
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if ("checkClientCustomRenderer".equals(name)) {
                        return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                                calls.add(mName);
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            assertFalse(calls.contains("getDeclaredField"),
                    "checkClientCustomRenderer must use cached Field holder instead of per-call getDeclaredField");
        }
    }

    @Test
    void techOptimizerClientUsesPrimitiveSkipFlagWithZeroStrongBlockEntityFields() throws Exception {
        var field = TechOptimizerClient.class.getDeclaredField("skipNextReturn");
        org.junit.jupiter.api.Assertions.assertEquals(boolean.class, field.getType());
        for (var declared : TechOptimizerClient.class.getDeclaredFields()) {
            assertFalse(
                net.minecraft.world.level.block.entity.BlockEntity.class.isAssignableFrom(declared.getType()),
                "TechOptimizerClient must not hold strong BlockEntity reference field: " + declared.getName()
            );
        }
    }

    @Test
    void debugOverlayFormatsMetricsWithoutStringFormat() throws Exception {
        var snap = new com.techoptimizer.api.PerformanceSnapshot(
            16.666, 60.0, 12, 8, 4, 3, 1, 5, 2, com.techoptimizer.api.OptimizationPreset.BALANCED
        );
        var metrics = new com.techoptimizer.perf.PerformanceMonitor.DetailedMetrics(
            snap, 5, 2, 1, 0, 1, 3, 2, 30L, 20L, 50L, 125.04, 0.125
        );
        String[] lines = com.techoptimizer.ui.DebugOverlay.buildLines(metrics, snap);
        org.junit.jupiter.api.Assertions.assertEquals("TechOptimizer [BALANCED]", lines[0]);
        org.junit.jupiter.api.Assertions.assertEquals("Frame: 16.67 ms (60 FPS)", lines[1]);
        org.junit.jupiter.api.Assertions.assertEquals("Machines: 12 det | 8 rnd | 4 cull", lines[2]);
        org.junit.jupiter.api.Assertions.assertEquals("LOD0:5 LOD1:2 LOD2:1 LOD3:0", lines[3]);
        org.junit.jupiter.api.Assertions.assertEquals("Est. Saved: 125.0 us (0.125 ms)", lines[7]);

        try (var in = getClass().getClassLoader().getResourceAsStream("com/techoptimizer/ui/DebugOverlay.class")) {
            org.junit.jupiter.api.Assertions.assertNotNull(in);
            java.util.List<String> calls = new java.util.ArrayList<>();
            new org.objectweb.asm.ClassReader(in.readAllBytes()).accept(new org.objectweb.asm.ClassVisitor(org.objectweb.asm.Opcodes.ASM9) {
                @Override
                public org.objectweb.asm.MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new org.objectweb.asm.MethodVisitor(org.objectweb.asm.Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            if ("java/lang/String".equals(owner) && "format".equals(mName)) {
                                calls.add(mName);
                            }
                        }
                    };
                }
            }, 0);
            assertTrue(calls.isEmpty(), "DebugOverlay must not call String.format on the per-frame HUD path");
        }
    }
}
