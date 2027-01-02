package com.oalgocraft.client.skills;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.skills.anim.SpringCamera;
import com.oalgocraft.client.skills.model.ConstellationMeta;
import com.oalgocraft.client.skills.model.NodeMeta;
import com.oalgocraft.client.skills.model.PuffishBridge;
import com.oalgocraft.client.skills.model.SkillNodeState;
import com.oalgocraft.client.skills.model.SkillsStateSnapshot;
import com.oalgocraft.client.skills.render.ConstellationCanvasRenderer;
import com.oalgocraft.client.skills.render.SkillTextureResolver;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.net.URI;
import java.net.URL;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import java.util.stream.Stream;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.resources.Identifier;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.TypePath;

final class SkillsVulkanAndHygieneTest {

    private static final String SKILLS_PREFIX = "com/oalgocraft/client/skills/";

    private static final List<String> FORBIDDEN_GL_PATTERNS = List.of(
            "org/lwjgl/opengl/",
            "org.lwjgl.opengl.",
            "org/lwjgl/glfw/",
            "org.lwjgl.glfw.",
            "GlStateManager",
            "RenderSystem",
            "BufferBuilder",
            "Tesselator");

    private static final List<String> FORBIDDEN_PUFFISH_LINKAGE = List.of(
            "net/puffish/",
            "Lnet/puffish/");

    // -------------------------------------------------------------------------
    // Full Bytecode Audit Across EVERY Compiled Class in com/oalgocraft/client/skills/**
    // -------------------------------------------------------------------------

    @Test
    void skillsPackageBytecodeHasZeroGlGlfwRenderSystemBufferBuilderOrHardPuffishRefs() throws Exception {
        List<CompiledClass> classes = loadAllCompiledSkillsClasses();
        assertTrue(classes.size() >= 30,
                "Expected >= 30 compiled classes under " + SKILLS_PREFIX + ", found only " + classes.size());

        // Ensure every Wave 11 subpackage was actually discovered and audited.
        Set<String> names = new HashSet<>();
        for (CompiledClass cc : classes) {
            names.add(cc.internalName());
        }
        assertTrue(names.contains("com/oalgocraft/client/skills/OalgoSkillsScreen"));
        assertTrue(names.contains("com/oalgocraft/client/skills/SkillsScreenController"));
        assertTrue(names.stream().anyMatch(n -> n.startsWith(SKILLS_PREFIX + "model/")), "Missing model classes");
        assertTrue(names.stream().anyMatch(n -> n.startsWith(SKILLS_PREFIX + "anim/")), "Missing anim classes");
        assertTrue(names.stream().anyMatch(n -> n.startsWith(SKILLS_PREFIX + "render/")), "Missing render classes");
        assertTrue(names.stream().anyMatch(n -> n.startsWith(SKILLS_PREFIX + "hud/")), "Missing hud classes");

        List<String> violations = new ArrayList<>();
        for (CompiledClass cc : classes) {
            auditConstantPoolClasses(cc, violations);
            auditWithAsm(cc, violations);
        }

        assertTrue(violations.isEmpty(),
                "Vulkan / Puffish hygiene bytecode audit failed across " + classes.size()
                        + " classes with " + violations.size() + " violation(s):\n"
                        + String.join("\n", violations));
    }

    // -------------------------------------------------------------------------
    // PuffishBridge Reflective Fallback, Missing-Class Safety & Entrypoint Contract
    // -------------------------------------------------------------------------

    @Test
    void puffishBridgeAndScreenEntrypointDegradeSafelyWithoutPuffishOrWhenDisabled() throws Exception {
        // Verify exact public static reflective hook signature expected by patch_puffish_skills_ui_hook_26_4.py.
        Method tryCreate = OalgoSkillsScreen.class.getMethod(
                "tryCreate", Object.class, Object.class, Optional.class);
        assertTrue(Modifier.isPublic(tryCreate.getModifiers()));
        assertTrue(Modifier.isStatic(tryCreate.getModifiers()));
        assertEquals(Screen.class, tryCreate.getReturnType());

        // Verify logout cleanup listener is registered via @EventBusSubscriber (zero OalgoCraftClient edits).
        assertTrue(OalgoSkillsScreen.class.isAnnotationPresent(EventBusSubscriber.class));
        Method onLogout = OalgoSkillsScreen.class.getDeclaredMethod(
                "onClientLoggingOut", ClientPlayerNetworkEvent.LoggingOut.class);
        assertTrue(onLogout.isAnnotationPresent(SubscribeEvent.class));

        // Puffish JAR is absent from the test classpath: every bridge call must degrade cleanly with zero LinkageError.
        assertFalse(PuffishBridge.isPuffishAvailable(),
                "Puffish classes must not be on oalgocraft-client's compile/test classpath");

        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();
        assertSame(SkillsStateSnapshot.EMPTY, PuffishBridge.readSnapshot(null, meta));
        assertSame(SkillsStateSnapshot.EMPTY, PuffishBridge.readSnapshot(new Object(), meta));
        assertSame(SkillsStateSnapshot.EMPTY, PuffishBridge.readSnapshot(
                new PuffishBridge.SessionHandle(new Object(), new Object(), PuffishBridge.CLASSES_CATEGORY_ID), meta));

        assertFalse(PuffishBridge.requestUnlock(null, "origin_nexus"));
        assertFalse(PuffishBridge.requestUnlock(new Object(), "origin_nexus"));
        assertFalse(PuffishBridge.requestUnlock(new Object(), ""));
        assertFalse(PuffishBridge.requestReset(null));
        assertFalse(PuffishBridge.requestReset(new Object()));
        assertFalse(PuffishBridge.openVanillaFallback(null));
        assertFalse(PuffishBridge.openVanillaFallback(new Object()));
        assertFalse(PuffishBridge.canLocalPlayerReset());
        assertFalse(PuffishBridge.matchesOpenKey(null));
        assertFalse(PuffishBridge.shouldIntercept(null, null, Optional.empty()));
        assertFalse(PuffishBridge.shouldIntercept(new Object(), new Object(),
                Optional.of(Identifier.parse("puffish_skills:other_category"))));
        PuffishBridge.notifyScreenOpened(null);
        PuffishBridge.notifyScreenOpened(new Object());

        // Without Puffish screenData, tryCreate returns null cleanly to fall back to vanilla Puffish.
        assertNull(OalgoSkillsScreen.tryCreate(null, null, Optional.empty()));
        assertNull(OalgoSkillsScreen.tryCreate(new Object(), new Object(),
                Optional.of(Identifier.parse("puffish_skills:classes"))));

        // Kill-switch -Doalgocraft.skills.ui=false disables interception cleanly.
        String prior = System.getProperty(PuffishBridge.UI_ENABLED_PROPERTY);
        try {
            System.clearProperty(PuffishBridge.UI_ENABLED_PROPERTY);
            assertTrue(PuffishBridge.isEnabled(), "Custom skills UI must default to enabled");

            System.setProperty(PuffishBridge.UI_ENABLED_PROPERTY, "false");
            assertFalse(PuffishBridge.isEnabled(), "-Doalgocraft.skills.ui=false must disable custom UI");
            assertFalse(PuffishBridge.shouldIntercept(new Object(), new Object(), Optional.empty()));
            assertNull(OalgoSkillsScreen.tryCreate(new Object(), new Object(), Optional.empty()));
        } finally {
            if (prior == null) {
                System.clearProperty(PuffishBridge.UI_ENABLED_PROPERTY);
            } else {
                System.setProperty(PuffishBridge.UI_ENABLED_PROPERTY, prior);
            }
        }
    }

    @Test
    void canvasRendererCullingHitTestAndMissingTextureFallbackAreHeadlessSafe() throws IOException {
        ConstellationMeta meta = ConstellationMetaLoaderTest.loadFixtureMeta();
        SpringCamera cam = new SpringCamera(0.0, 0.0, 1.5);

        // Frustum culling skips off-screen nodes when zoomed into origin.
        int visible = 0;
        int culled = 0;
        for (NodeMeta node : meta.nodeList()) {
            if (ConstellationCanvasRenderer.isNodeVisible(meta, node, cam, 0, 0, 640, 360)) {
                visible++;
            } else {
                culled++;
            }
        }
        assertEquals(151, visible + culled);
        assertTrue(visible > 0 && culled > 0,
                "Expected zoomed viewport to cull off-screen nodes, got visible=" + visible + " culled=" + culled);

        // Center pixel hits origin_nexus directly.
        NodeMeta centerHit = ConstellationCanvasRenderer.hitTestNode(meta, cam, 320.0, 180.0, 640, 360);
        assertNotNull(centerHit);
        assertEquals("origin_nexus", centerHit.id());

        // Zoom threshold for branch emblem labels matches spec (< 0.72).
        assertTrue(ConstellationCanvasRenderer.shouldRenderBranchEmblemLabels(0.65));
        assertFalse(ConstellationCanvasRenderer.shouldRenderBranchEmblemLabels(0.90));

        // Missing textures resolve gracefully to null (renderer draws gem-diamond fallback) with zero exceptions.
        SkillTextureResolver missingResolver = new SkillTextureResolver(id -> false);
        assertNull(missingResolver.resolveFrame(centerHit, SkillNodeState.AFFORDABLE));
        assertNull(missingResolver.resolveIcon(centerHit.icon()));

        // Existing texture probe resolves state-specific frame and caches it.
        SkillTextureResolver presentResolver = new SkillTextureResolver(id -> true);
        SkillTextureResolver.ResolvedFrame resolved = presentResolver.resolveFrame(centerHit, SkillNodeState.AFFORDABLE);
        assertNotNull(resolved);
        assertFalse(resolved.neutralTintMask());
        assertEquals("oalgocraft:textures/gui/skills/frame_nexus_affordable.png", resolved.textureId().toString());
        assertTrue(presentResolver.cachedTextureCount() > 0);
        presentResolver.clearCache();
        assertEquals(0, presentResolver.cachedTextureCount());
    }

    // -------------------------------------------------------------------------
    // Bytecode Discovery & OW2 ASM 9 + Constant-Pool Inspection Helpers
    // -------------------------------------------------------------------------

    private record CompiledClass(String internalName, byte[] bytes) {}

    private static List<CompiledClass> loadAllCompiledSkillsClasses() throws Exception {
        URL location = OalgoSkillsScreen.class.getProtectionDomain().getCodeSource().getLocation();
        assertNotNull(location, "Could not locate compiled classes for OalgoSkillsScreen");
        URI uri = location.toURI();
        Path root = Path.of(uri);

        List<CompiledClass> result = new ArrayList<>();
        if (Files.isDirectory(root)) {
            Path skillsDir = root.resolve(SKILLS_PREFIX);
            assertTrue(Files.isDirectory(skillsDir), "Compiled skills directory not found: " + skillsDir);
            try (Stream<Path> walk = Files.walk(skillsDir)) {
                List<Path> classFiles = walk
                        .filter(Files::isRegularFile)
                        .filter(p -> p.getFileName().toString().endsWith(".class"))
                        .sorted()
                        .toList();
                for (Path file : classFiles) {
                    String rel = root.relativize(file).toString().replace('\\', '/');
                    String internalName = rel.substring(0, rel.length() - ".class".length());
                    result.add(new CompiledClass(internalName, Files.readAllBytes(file)));
                }
            }
        } else if (Files.isRegularFile(root)) {
            try (JarFile jar = new JarFile(root.toFile())) {
                Enumeration<JarEntry> entries = jar.entries();
                List<JarEntry> matching = new ArrayList<>();
                while (entries.hasMoreElements()) {
                    JarEntry entry = entries.nextElement();
                    if (!entry.isDirectory()
                            && entry.getName().startsWith(SKILLS_PREFIX)
                            && entry.getName().endsWith(".class")) {
                        matching.add(entry);
                    }
                }
                matching.sort((a, b) -> a.getName().compareTo(b.getName()));
                for (JarEntry entry : matching) {
                    try (InputStream in = jar.getInputStream(entry)) {
                        String name = entry.getName();
                        String internalName = name.substring(0, name.length() - ".class".length());
                        result.add(new CompiledClass(internalName, in.readAllBytes()));
                    }
                }
            }
        } else {
            throw new IllegalStateException("Unexpected code source location: " + root);
        }
        return Collections.unmodifiableList(result);
    }

    /**
     * Directly parses the JVM classfile constant pool (JVMS §4.4) so not even an unused
     * CONSTANT_Class, CONSTANT_String, CONSTANT_MethodType, or CONSTANT_NameAndType entry
     * referencing forbidden GL/GLFW/RenderSystem/BufferBuilder/Tesselator/Puffish symbols can slip past.
     */
    private static void auditConstantPoolClasses(CompiledClass cc, List<String> violations) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(cc.bytes()))) {
            int magic = in.readInt();
            assertEquals(0xCAFEBABE, magic, "Invalid class magic for " + cc.internalName());
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();

            String[] utf8 = new String[cpCount];
            int[] classNameIdx = new int[cpCount];
            int[] stringIdx = new int[cpCount];
            int[] methodTypeIdx = new int[cpCount];
            int[] nameAndTypeDescIdx = new int[cpCount];

            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF(); // CONSTANT_Utf8
                    case 3, 4 -> in.skipBytes(4); // Integer, Float
                    case 5, 6 -> { // Long, Double (occupy 2 slots)
                        in.skipBytes(8);
                        i++;
                    }
                    case 7 -> classNameIdx[i] = in.readUnsignedShort(); // CONSTANT_Class
                    case 8 -> stringIdx[i] = in.readUnsignedShort(); // CONSTANT_String
                    case 9, 10, 11 -> in.skipBytes(4); // Fieldref, Methodref, InterfaceMethodref
                    case 12 -> { // CONSTANT_NameAndType
                        in.readUnsignedShort(); // name_index
                        nameAndTypeDescIdx[i] = in.readUnsignedShort();
                    }
                    case 15 -> in.skipBytes(3); // MethodHandle
                    case 16 -> methodTypeIdx[i] = in.readUnsignedShort(); // CONSTANT_MethodType
                    case 17, 18 -> in.skipBytes(4); // Dynamic, InvokeDynamic
                    case 19, 20 -> in.skipBytes(2); // Module, Package
                    default -> throw new IOException("Unknown constant pool tag " + tag + " in " + cc.internalName());
                }
            }

            for (int i = 1; i < cpCount; i++) {
                if (utf8[i] != null) {
                    checkForbiddenGl(cc.internalName(), "CONSTANT_Utf8#" + i, utf8[i], violations);
                }
                if (classNameIdx[i] > 0 && classNameIdx[i] < cpCount) {
                    String name = utf8[classNameIdx[i]];
                    checkForbiddenGl(cc.internalName(), "CONSTANT_Class#" + i, name, violations);
                    checkForbiddenPuffish(cc.internalName(), "CONSTANT_Class#" + i, name, violations);
                }
                if (stringIdx[i] > 0 && stringIdx[i] < cpCount) {
                    checkForbiddenGl(cc.internalName(), "CONSTANT_String#" + i, utf8[stringIdx[i]], violations);
                }
                if (methodTypeIdx[i] > 0 && methodTypeIdx[i] < cpCount) {
                    String desc = utf8[methodTypeIdx[i]];
                    checkForbiddenGl(cc.internalName(), "CONSTANT_MethodType#" + i, desc, violations);
                    checkForbiddenPuffish(cc.internalName(), "CONSTANT_MethodType#" + i, desc, violations);
                }
                if (nameAndTypeDescIdx[i] > 0 && nameAndTypeDescIdx[i] < cpCount) {
                    String desc = utf8[nameAndTypeDescIdx[i]];
                    checkForbiddenGl(cc.internalName(), "CONSTANT_NameAndType#" + i, desc, violations);
                    checkForbiddenPuffish(cc.internalName(), "CONSTANT_NameAndType#" + i, desc, violations);
                }
            }
        }
    }

    private static void auditWithAsm(CompiledClass cc, List<String> violations) {
        ClassReader cr = new ClassReader(cc.bytes());
        cr.accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public void visit(int version, int access, String name, String signature,
                              String superName, String[] interfaces) {
                checkAll(cc.internalName(), "super", superName, violations);
                checkAll(cc.internalName(), "class-sig", signature, violations);
                if (interfaces != null) {
                    for (String iface : interfaces) {
                        checkAll(cc.internalName(), "interface", iface, violations);
                    }
                }
            }

            @Override
            public AnnotationVisitor visitAnnotation(String descriptor, boolean visible) {
                checkAll(cc.internalName(), "class-anno", descriptor, violations);
                return null;
            }

            @Override
            public FieldVisitor visitField(int access, String name, String descriptor,
                                           String signature, Object value) {
                checkAll(cc.internalName(), "field:" + name, descriptor, violations);
                checkAll(cc.internalName(), "field-sig:" + name, signature, violations);
                if (value instanceof Type t) {
                    checkAll(cc.internalName(), "field-val:" + name, t.getDescriptor(), violations);
                } else if (value instanceof String s) {
                    checkForbiddenGl(cc.internalName(), "field-str:" + name, s, violations);
                }
                return null;
            }

            @Override
            public MethodVisitor visitMethod(int access, String mName, String descriptor,
                                             String signature, String[] exceptions) {
                String loc = "method:" + mName;
                checkAll(cc.internalName(), loc + ":desc", descriptor, violations);
                checkAll(cc.internalName(), loc + ":sig", signature, violations);
                if (exceptions != null) {
                    for (String ex : exceptions) {
                        checkAll(cc.internalName(), loc + ":throws", ex, violations);
                    }
                }
                return new MethodVisitor(Opcodes.ASM9) {
                    @Override
                    public void visitTypeInsn(int opcode, String type) {
                        checkAll(cc.internalName(), loc + ":type", type, violations);
                    }

                    @Override
                    public void visitFieldInsn(int opcode, String owner, String name, String desc) {
                        checkAll(cc.internalName(), loc + ":field-owner", owner, violations);
                        checkAll(cc.internalName(), loc + ":field-desc", desc, violations);
                    }

                    @Override
                    public void visitMethodInsn(int opcode, String owner, String name, String desc, boolean isIface) {
                        checkAll(cc.internalName(), loc + ":call-owner", owner, violations);
                        checkAll(cc.internalName(), loc + ":call-desc", desc, violations);
                    }

                    @Override
                    public void visitInvokeDynamicInsn(String name, String desc, Handle bsm, Object... bsmArgs) {
                        checkAll(cc.internalName(), loc + ":indy-desc", desc, violations);
                        if (bsm != null) {
                            checkAll(cc.internalName(), loc + ":bsm-owner", bsm.getOwner(), violations);
                            checkAll(cc.internalName(), loc + ":bsm-desc", bsm.getDesc(), violations);
                        }
                        if (bsmArgs != null) {
                            for (Object arg : bsmArgs) {
                                if (arg instanceof Type t) {
                                    checkAll(cc.internalName(), loc + ":bsm-type", t.getDescriptor(), violations);
                                } else if (arg instanceof Handle h) {
                                    checkAll(cc.internalName(), loc + ":bsm-handle-owner", h.getOwner(), violations);
                                    checkAll(cc.internalName(), loc + ":bsm-handle-desc", h.getDesc(), violations);
                                }
                            }
                        }
                    }

                    @Override
                    public void visitLdcInsn(Object value) {
                        if (value instanceof Type t) {
                            checkAll(cc.internalName(), loc + ":ldc-type", t.getDescriptor(), violations);
                        } else if (value instanceof Handle h) {
                            checkAll(cc.internalName(), loc + ":ldc-handle", h.getOwner(), violations);
                        } else if (value instanceof String s) {
                            checkForbiddenGl(cc.internalName(), loc + ":ldc-str", s, violations);
                        }
                    }

                    @Override
                    public void visitMultiANewArrayInsn(String desc, int numDimensions) {
                        checkAll(cc.internalName(), loc + ":multianewarray", desc, violations);
                    }

                    @Override
                    public void visitTryCatchBlock(Label start, Label end, Label handler, String type) {
                        checkAll(cc.internalName(), loc + ":catch", type, violations);
                    }

                    @Override
                    public void visitLocalVariable(String name, String desc, String sig,
                                                   Label start, Label end, int index) {
                        checkAll(cc.internalName(), loc + ":lvt-desc", desc, violations);
                        checkAll(cc.internalName(), loc + ":lvt-sig", sig, violations);
                    }

                    @Override
                    public AnnotationVisitor visitInsnAnnotation(int typeRef, TypePath typePath,
                                                                 String desc, boolean visible) {
                        checkAll(cc.internalName(), loc + ":insn-anno", desc, violations);
                        return null;
                    }
                };
            }
        }, 0);
    }

    private static void checkAll(String cls, String site, String value, List<String> violations) {
        if (value == null || value.isEmpty()) {
            return;
        }
        checkForbiddenGl(cls, site, value, violations);
        checkForbiddenPuffish(cls, site, value, violations);
    }

    private static void checkForbiddenGl(String cls, String site, String value, List<String> violations) {
        if (value == null || value.isEmpty()) {
            return;
        }
        for (String forbidden : FORBIDDEN_GL_PATTERNS) {
            if (value.contains(forbidden)) {
                violations.add(cls + " [" + site + "] references forbidden GL/Vulkan-unsafe token '"
                        + forbidden + "' in: " + value);
            }
        }
    }

    private static void checkForbiddenPuffish(String cls, String site, String value, List<String> violations) {
        if (value == null || value.isEmpty()) {
            return;
        }
        for (String forbidden : FORBIDDEN_PUFFISH_LINKAGE) {
            if (value.contains(forbidden)) {
                violations.add(cls + " [" + site + "] has hard Puffish class linkage '"
                        + forbidden + "' in: " + value);
            }
        }
    }
}
