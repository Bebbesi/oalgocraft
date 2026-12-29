package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.client.renderer.oit.OitStage;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class OitRenderTypeGuardTest {
    private static final List<String> HARDENED_RENDER_MIXINS = List.of(
            "com/oalgocraft/client/mixin/SubmitNodeCollectionMixin",
            "com/oalgocraft/client/mixin/PreparedRenderTypeMixin",
            "com/oalgocraft/client/mixin/EntityRenderDispatcherMixin",
            "com/oalgocraft/client/mixin/BlockEntityRenderDispatcherMixin",
            "com/oalgocraft/client/mixin/GameRendererMixin",
            "com/oalgocraft/client/mixin/VulkanGpuSurfaceMixin",
            "com/oalgocraft/client/mixin/SpriteLoaderMixin",
            "com/oalgocraft/client/mixin/CatnipGuiFluidMixin",
            "com/oalgocraft/client/mixin/SablePlotSectionSnapshotLightingMixin",
            "com/oalgocraft/client/mixin/CpmVBuffersMixin");

    @Test
    void hasAllOitPipelinesHandlesNullAndThrowingProviders() {
        assertFalse(OitRenderTypeGuard.hasAllOitPipelines(null));
        assertFalse(OitRenderTypeGuard.hasAllOitPipelines(stage -> null));
        assertFalse(OitRenderTypeGuard.hasAllOitPipelines(stage -> {
            throw new IllegalStateException("missing pipeline for " + stage);
        }));
    }

    @Test
    void warningHelpersHandleNullArgumentsSafely() {
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnMissingOitPipeline(null, null));
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnMissingOitPipeline("test_oit_type", OitStage.values()[0]));
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnMissingNonOitPipeline(null));
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnMissingNonOitPipeline("test_non_oit_type"));
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnNullRenderType(null));
        assertDoesNotThrow(() -> OitRenderTypeGuard.warnNullRenderType("submitCustomGeometry"));
    }

    @Test
    void renderMixinsAvoidRedirectAndLocalIntRefAllocations() throws Exception {
        for (String mixin : HARDENED_RENDER_MIXINS) {
            MixinAudit audit = auditClass(mixin);
            assertFalse(
                    audit.methodAnnotations.contains("Lorg/spongepowered/asm/mixin/injection/Redirect;"),
                    mixin + " must use @WrapOperation/@ModifyArg instead of @Redirect");
        }

        for (String dispatcher : List.of(
                "com/oalgocraft/client/mixin/EntityRenderDispatcherMixin",
                "com/oalgocraft/client/mixin/BlockEntityRenderDispatcherMixin")) {
            MixinAudit audit = auditClass(dispatcher);
            assertTrue(
                    audit.methodAnnotations.contains(
                            "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;"),
                    dispatcher + " must use @WrapOperation for zero-allocation PoseStack isolation");
            assertFalse(
                    audit.referencedTypes.stream().anyMatch(t -> t.contains("LocalIntRef")),
                    dispatcher + " must not allocate MixinExtras LocalIntRef per submission");
        }

        MixinAudit prepared = auditClass("com/oalgocraft/client/mixin/PreparedRenderTypeMixin");
        assertTrue(prepared.methods.contains("oalgocraft$guardMissingNonOitPipeline"));
        assertTrue(prepared.methods.contains("oalgocraft$guardMissingOitPipeline"));

        MixinAudit submit = auditClass("com/oalgocraft/client/mixin/SubmitNodeCollectionMixin");
        assertTrue(submit.methods.contains("oalgocraft$guardNullModelRenderType"));
        assertTrue(submit.methods.contains("oalgocraft$guardNullBlockModelRenderType"));
        assertTrue(submit.methods.contains("oalgocraft$guardNullCustomGeometryRenderType"));
        assertTrue(submit.methods.contains("oalgocraft$guardNullCrumblingRenderType"));
        assertTrue(submit.methods.contains("oalgocraft$routeNonOitShapeOutlineToSolid"));

        MixinAudit cpm = auditClass("com/oalgocraft/client/mixin/CpmVBuffersMixin");
        assertTrue(cpm.classAnnotations.contains("Lorg/spongepowered/asm/mixin/Pseudo;"),
                "CpmVBuffersMixin must be @Pseudo for Potato Mode safety");
    }

    @Test
    void mixinPluginResolvesCrossModuleTargetsViaBytecodeProviderAndClassLoaderFallback() {
        // JPMS ModuleClassLoader returning null from getResource must still apply when MixinService finds bytecode
        assertTrue(OalgoClientMixinPlugin.classExists(
                "foundry.veil.api.client.render.gpu.GpuShaderSource",
                name -> true,
                name -> false));
        // Unit test / unbootstrapped MixinService falls back to ClassLoader.getResource
        assertTrue(OalgoClientMixinPlugin.classExists(
                "java.lang.Object",
                name -> false,
                name -> true));
        // Both probes false -> absent mod mixin safely skipped
        assertFalse(OalgoClientMixinPlugin.classExists(
                "com.example.absent.ModTarget",
                name -> false,
                name -> false));
        // Null/empty guard
        assertFalse(OalgoClientMixinPlugin.classExists(null, name -> true, name -> true));
        assertFalse(OalgoClientMixinPlugin.classExists("", name -> true, name -> true));
    }

    private record MixinAudit(
            Set<String> classAnnotations,
            Set<String> methodAnnotations,
            Set<String> methods,
            List<String> referencedTypes) {}

    private static MixinAudit auditClass(String internalName) throws Exception {
        try (InputStream in = OitRenderTypeGuardTest.class.getClassLoader()
                .getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must be readable");
            Set<String> classAnns = new HashSet<>();
            Set<String> methodAnns = new HashSet<>();
            Set<String> methods = new HashSet<>();
            List<String> types = new ArrayList<>();
            new ClassReader(in.readAllBytes()).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public AnnotationVisitor visitAnnotation(String descriptor, boolean visible) {
                    classAnns.add(descriptor);
                    return null;
                }

                @Override
                public MethodVisitor visitMethod(
                        int access, String name, String descriptor, String signature, String[] exceptions) {
                    methods.add(name);
                    types.add(descriptor);
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String annDesc, boolean visible) {
                            methodAnns.add(annDesc);
                            return null;
                        }

                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            types.add(type);
                        }

                        @Override
                        public void visitMethodInsn(
                                int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            types.add(owner);
                        }
                    };
                }
            }, 0);
            return new MixinAudit(classAnns, methodAnns, methods, types);
        }
    }
}
