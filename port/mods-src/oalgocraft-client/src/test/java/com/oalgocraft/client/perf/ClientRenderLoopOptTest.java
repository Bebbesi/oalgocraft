package com.oalgocraft.client.perf;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.render.OitRenderTypeGuard;
import java.io.InputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;
import java.util.function.ToIntFunction;
import net.minecraft.network.chat.Component;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class ClientRenderLoopOptTest {

    @Test
    void nameTagWidthCacheAvoidsRepeatedMeasuresAndHandlesFontSwap() throws Exception {
        Class<?> cacheClass = Class.forName("com.oalgocraft.client.nametag.NameTagWidthCache");
        Method getWidth = cacheClass.getDeclaredMethod("getWidth", Object.class, Component.class, ToIntFunction.class);
        getWidth.setAccessible(true);

        Object fontA = new Object();
        Object fontB = new Object();
        Component name = Component.literal("PlayerOne");
        AtomicInteger measures = new AtomicInteger();
        ToIntFunction<Component> measurer = c -> {
            measures.incrementAndGet();
            return 42 + (c == name ? 1 : 0);
        };

        assertEquals(0, (int) getWidth.invoke(null, null, name, measurer));
        assertEquals(0, (int) getWidth.invoke(null, fontA, null, measurer));
        assertEquals(43, (int) getWidth.invoke(null, fontA, name, measurer));
        assertEquals(43, (int) getWidth.invoke(null, fontA, name, measurer));
        assertEquals(1, measures.get(), "Second lookup for same font+component must hit cache");

        assertEquals(43, (int) getWidth.invoke(null, fontB, name, measurer));
        assertEquals(2, measures.get(), "Font swap must recompute width without flushing unrelated entries");

        Method slotCount = cacheClass.getDeclaredMethod("slotCount");
        slotCount.setAccessible(true);
        assertEquals(128, (int) slotCount.invoke(null));
    }

    @Test
    void atlasSpriteCacheGenerationSlotInvalidatesOnReloadTokenSwap() throws Exception {
        Class<?> slotClass = Class.forName("com.oalgocraft.client.render.AtlasSpriteCache$GenerationSlot");
        Constructor<?> ctor = slotClass.getDeclaredConstructor();
        ctor.setAccessible(true);
        Object slot = ctor.newInstance();
        Method get = slotClass.getDeclaredMethod("get", Object.class, Supplier.class);
        get.setAccessible(true);

        Object gen1 = new Object();
        Object gen2 = new Object();
        AtomicInteger loads = new AtomicInteger();
        Supplier<String> loader = () -> "sprite#" + loads.incrementAndGet();

        assertEquals("sprite#1", get.invoke(slot, gen1, loader));
        assertEquals("sprite#1", get.invoke(slot, gen1, loader));
        assertEquals(1, loads.get());
        assertEquals("sprite#2", get.invoke(slot, gen2, loader));
        assertEquals(2, loads.get());
    }

    @Test
    void oitGuardFastPathAndEmptySableBridgeAreSafe() throws Exception {
        assertFalse(OitRenderTypeGuard.shouldRouteNonOitToSolid(null));
        List<String> bridgeCalls = methodCalls(
                "com/oalgocraft/client/sable/SableSubLevelOutlineBridge",
                "findClientSubLevel");
        assertTrue(
                bridgeCalls.stream().anyMatch(c -> c.endsWith("List.isEmpty")),
                "SableSubLevelOutlineBridge.findClientSubLevel must fast-return on empty sample lists");
    }

    @Test
    void hotPathBytecodeContainsExpectedOptimizations() throws Exception {
        List<String> nameTagScaleCalls = methodCalls(
                "com/oalgocraft/client/mixin/SubmitNodeCollectionNameTagMixin",
                "oalgo$scaleNameTag");
        assertFalse(
                nameTagScaleCalls.stream().anyMatch(c -> c.endsWith("NameTagTweakConfig.maybeReload")),
                "SubmitNodeCollectionNameTagMixin must not poll config reload per entity per frame");

        List<String> modelRouteCalls = methodCalls(
                "com/oalgocraft/client/mixin/SubmitNodeCollectionMixin",
                "oalgocraft$routeNonOitModelToSolid");
        assertTrue(
                modelRouteCalls.stream().anyMatch(c -> c.endsWith("OitRenderTypeGuard.shouldRouteNonOitToSolid")),
                "submitModel must use OitRenderTypeGuard.shouldRouteNonOitToSolid to avoid double forceSolidModelPhase()");

        List<String> suitSubmitCalls = methodCalls(
                "com/oalgocraft/client/adastra/SpaceSuitLayer",
                "submit");
        assertFalse(
                suitSubmitCalls.stream().anyMatch(c -> c.contains("BuiltInRegistries") || c.endsWith(".getKey")),
                "SpaceSuitLayer.submit must use cached identity set instead of per-frame registry getKey()");

        List<String> vesselCalls = methodCalls(
                "com/oalgocraft/client/mixin/EssenceVesselRendererMixin",
                "oalgocraft$drawContents");
        assertTrue(
                vesselCalls.stream().anyMatch(c -> c.endsWith("AtlasSpriteCache.get")),
                "EssenceVesselRendererMixin must read cached sprite via AtlasSpriteCache");

        List<String> gravityCalls = methodCalls(
                "com/oalgocraft/client/adastra/MachineTopRenderer$GravityNormalizer",
                "submit");
        assertFalse(
                gravityCalls.stream().anyMatch(c -> c.endsWith("Axis.rotationDegrees")),
                "GravityNormalizer.submit must reuse ThreadLocal<Quaternionf> instead of allocating via Axis.rotationDegrees");

        List<String> lightingNews = newTypes(
                "com/oalgocraft/client/sable/SableSubLevelLighting",
                "sampleWorldBlockLight");
        assertFalse(
                lightingNews.stream().anyMatch(t -> t.endsWith("MutableBlockPos")),
                "SableSubLevelLighting.sampleWorldBlockLight must reuse ThreadLocal<MutableBlockPos>");

        List<String> creativeCalls = methodCalls(
                "com/oalgocraft/client/mixin/CreativeModeTabsMixin",
                "oalgocraft$consolidateFamily");
        assertTrue(
                creativeCalls.stream().anyMatch(c -> c.endsWith("CreateUnifiedTabRegistry.updateGroupInPlacePreDedup")),
                "CreativeModeTabsMixin must use updateGroupInPlacePreDedup to skip redundant ItemStackLinkedSet copies");

        List<String> globeCalls = methodCalls(
                "com/oalgocraft/client/adastra/MachineTopRenderer$Globe",
                "extractRenderState");
        assertFalse(
                globeCalls.stream().anyMatch(c -> c.contains("BuiltInRegistries") || c.endsWith(".getKey")),
                "MachineTopRenderer$Globe.extractRenderState must use cached block->part name map");

        List<String> doorCalls = methodCalls(
                "com/oalgocraft/client/adastra/SlidingDoorRenderer",
                "extractRenderState");
        assertFalse(
                doorCalls.stream().anyMatch(c -> c.contains("BuiltInRegistries") || c.endsWith(".getKey")),
                "SlidingDoorRenderer.extractRenderState must use cached DoorMeta map");

        List<String> clusterCalls = methodCalls(
                "com/oalgocraft/client/mixin/SableCreateBlockClusterOutlineMixin",
                "oalgo$pushSubLevelPose");
        assertTrue(
                clusterCalls.stream().anyMatch(c -> c.endsWith(".oalgo$ensureSubLevelResolved")),
                "SableCreateBlockClusterOutlineMixin must share a single lookup per render() call");

        List<String> clientInitCalls = allCalls("com/oalgocraft/client/OalgoCraftClient");
        assertTrue(
                clientInitCalls.stream().anyMatch(c -> c.endsWith("NameTagTweakConfig.maybeReload")),
                "OalgoCraftClient must poll NameTagTweakConfig.maybeReload() once per client tick");
    }

    private static List<String> methodCalls(String internalName, String methodName) throws Exception {
        try (InputStream in = ClientRenderLoopOptTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            List<String> calls = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    if (methodName.equals(name)) {
                        return new MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitMethodInsn(int op, String owner, String mName, String mDesc, boolean itf) {
                                calls.add(owner + "." + mName);
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            return calls;
        }
    }

    private static List<String> allCalls(String internalName) throws Exception {
        try (InputStream in = ClientRenderLoopOptTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            List<String> calls = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int op, String owner, String mName, String mDesc, boolean itf) {
                            calls.add(owner + "." + mName);
                        }
                    };
                }
            }, 0);
            return calls;
        }
    }

    private static List<String> newTypes(String internalName, String methodName) throws Exception {
        try (InputStream in = ClientRenderLoopOptTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            List<String> types = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    if (methodName.equals(name)) {
                        return new MethodVisitor(Opcodes.ASM9) {
                            @Override
                            public void visitTypeInsn(int op, String type) {
                                if (op == Opcodes.NEW) {
                                    types.add(type);
                                }
                            }
                        };
                    }
                    return null;
                }
            }, 0);
            return types;
        }
    }
}
