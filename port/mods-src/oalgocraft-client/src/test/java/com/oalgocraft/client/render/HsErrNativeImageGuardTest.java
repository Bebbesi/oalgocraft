package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNotSame;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.blaze3d.platform.Transparency;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodNode;

final class HsErrNativeImageGuardTest {
    private static final String[] BUFFER_BUILDER_ELEMENT_NAMES = {
        "Position", "Color", "UV0", "UV1", "UV2", "UV3", "Normal", "LineWidth"
    };

    private static final class FakeSpriteEntry implements AutoCloseable {
        final int width;
        final int height;
        boolean open;
        boolean closed;

        FakeSpriteEntry(int width, int height, boolean open) {
            this.width = width;
            this.height = height;
            this.open = open;
        }

        @Override
        public void close() {
            this.open = false;
            this.closed = true;
        }
    }

    @Test
    void deferredSpriteCloseDefaultsPreventMidReloadEvictionAcrossBackToBackReloads() {
        assertEquals(128, DeferredSpriteCloseHelper.MAX_PENDING_BATCHES);
        assertEquals(120, DeferredSpriteCloseHelper.DEFAULT_GRACE_TICKS);

        // 5 back-to-back reloads x 25 atlases = 125 batches (< 128) must NOT evict blocks.png.
        var queue = new DeferredSpriteCloseHelper.DeferredBatchQueue(
                DeferredSpriteCloseHelper.MAX_PENDING_BATCHES,
                DeferredSpriteCloseHelper.DEFAULT_GRACE_TICKS);
        var blocksBatch = new FakeSpriteEntry(16, 16, true);
        assertTrue(queue.defer(List.of(blocksBatch), true, true));
        for (int i = 1; i < 125; i++) {
            assertTrue(queue.defer(List.of(new FakeSpriteEntry(16, 16, true)), true, true));
        }
        assertEquals(125, queue.pendingBatchCount());
        assertFalse(blocksBatch.closed, "blocks.png must remain alive across 5 back-to-back reloads");
        assertEquals(120, queue.remainingGraceTicks());

        // Active overlay keeps resetting grace countdown to 120.
        assertEquals(0, queue.onTick(true));
        assertEquals(120, queue.remainingGraceTicks());

        // 119 non-overlay ticks keep batches alive; tick 120 drains all 125 batches cleanly.
        for (int t = 0; t < 119; t++) {
            assertEquals(0, queue.onTick(false));
        }
        assertFalse(blocksBatch.closed);
        assertEquals(125, queue.onTick(false));
        assertTrue(blocksBatch.closed);
        assertEquals(0, queue.pendingBatchCount());
    }

    @Test
    void nativeImageClosedGuardHelperProvidesSafeEmptyDirectBuffersAndPointerCheck() {
        assertTrue(NativeImageClosedGuardHelper.isUnallocatedPointer(0L));
        assertFalse(NativeImageClosedGuardHelper.isUnallocatedPointer(1L));
        assertFalse(NativeImageClosedGuardHelper.isUnallocatedPointer(0x7F00_1234_0000L));
        assertFalse(NativeImageClosedGuardHelper.isUnallocatedPointer(-1L));

        ByteBuffer b1 = NativeImageClosedGuardHelper.emptyPixelBytes();
        ByteBuffer b2 = NativeImageClosedGuardHelper.emptyPixelBytes();
        assertNotNull(b1);
        assertNotNull(b2);
        assertNotSame(b1, b2, "Each call must return an independent view for thread safety");
        assertTrue(b1.isDirect(), "Fallback pixel buffer must be direct like MemoryUtil.memByteBuffer");
        assertEquals(0, b1.capacity());
        assertEquals(0, b1.limit());
        assertEquals(0, b1.position());
        assertEquals(0, b1.remaining());
        assertFalse(b1.hasRemaining());
    }

    @Test
    void bufferBuilderMissingElementsHelperFixesVanillaBitmaskBug() {
        for (int i = 0; i < 8; i++) {
            assertEquals(1 << i, BufferBuilderMissingElementsHelper.elementBitMask(i));
        }
        assertEquals(0, BufferBuilderMissingElementsHelper.elementBitMask(-1));
        assertEquals(0, BufferBuilderMissingElementsHelper.elementBitMask(32));
        assertEquals(0, BufferBuilderMissingElementsHelper.elementBitMask(64));
        assertEquals(0, BufferBuilderMissingElementsHelper.elementBitMask(Integer.MIN_VALUE));
        assertEquals(0, BufferBuilderMissingElementsHelper.elementBitMask(Integer.MAX_VALUE));
        assertFalse(BufferBuilderMissingElementsHelper.isElementMissing(-1, -1));
        assertFalse(BufferBuilderMissingElementsHelper.isElementMissing(-1, 32));

        // Exact reproduction of Dec 31 TaCZ crash: ENTITY missing UV1 (8), UV2 (16), Normal (64) = 88.
        int taczCrashMask = (1 << 3) | (1 << 4) | (1 << 6);
        assertEquals(88, taczCrashMask);
        assertEquals("UV1, UV2, Normal", formatMissingElements(taczCrashMask));

        assertEquals(
                "Position, Color, UV0, UV1, UV2, UV3, Normal, LineWidth",
                formatMissingElements(0xFF));
        assertEquals("LineWidth", formatMissingElements(1 << 7));
        assertEquals("Color, UV0", formatMissingElements((1 << 1) | (1 << 2)));
        assertEquals("", formatMissingElements(0));
    }

    private static String formatMissingElements(int elementsToFill) {
        return IntStream.range(0, BUFFER_BUILDER_ELEMENT_NAMES.length)
                .filter(i -> (elementsToFill & BufferBuilderMissingElementsHelper.elementBitMask(i)) != 0)
                .mapToObj(i -> BUFFER_BUILDER_ELEMENT_NAMES[i])
                .collect(Collectors.joining(", "));
    }

    @Test
    void moreCullingHelperResolvesLiveSpriteFallbackTransparencyAndFiltersClosedImages() {
        assertTrue(MoreCullingSpriteGuardHelper.isUnallocated(null));
        assertTrue(MoreCullingSpriteGuardHelper.isSpriteImageClosed(null));
        assertFalse(MoreCullingSpriteGuardHelper.hasAnyOpenImage(null));
        assertTrue(MoreCullingSpriteGuardHelper.fallbackHasTranslucency(null));
        assertTrue(MoreCullingSpriteGuardHelper.fallbackHasTransparency(null));

        // Translucency fallback: !isOpaque() (conservative true when null).
        assertFalse(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(Transparency.NONE, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(Transparency.TRANSPARENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(Transparency.TRANSLUCENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(
                Transparency.TRANSPARENT_AND_TRANSLUCENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(null, null));
        // Live sprite transparency takes precedence over stale sprite transparency.
        assertTrue(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(
                Transparency.TRANSLUCENT, Transparency.NONE));
        assertFalse(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(
                Transparency.NONE, Transparency.TRANSLUCENT));
        assertFalse(MoreCullingSpriteGuardHelper.resolveTranslucencyFallback(null, Transparency.NONE));

        // Transparency fallback: hasTransparent() (conservative true when null).
        assertFalse(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(Transparency.NONE, null));
        assertFalse(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(Transparency.TRANSLUCENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(Transparency.TRANSPARENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(
                Transparency.TRANSPARENT_AND_TRANSLUCENT, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(null, null));
        assertTrue(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(
                Transparency.TRANSPARENT, Transparency.NONE));
        assertFalse(MoreCullingSpriteGuardHelper.resolveTransparencyFallback(null, Transparency.TRANSLUCENT));

        // Live sprite resolution & dimension matching.
        var stale = new FakeSpriteEntry(16, 16, false);
        var liveSame = new FakeSpriteEntry(16, 16, true);
        var liveResized = new FakeSpriteEntry(32, 32, true);
        var liveClosed = new FakeSpriteEntry(16, 16, false);

        assertSame(
                liveSame,
                MoreCullingSpriteGuardHelper.resolveOpenLive(stale, s -> liveSame, s -> s.open));
        assertNull(MoreCullingSpriteGuardHelper.resolveOpenLive(stale, s -> stale, s -> true));
        assertNull(MoreCullingSpriteGuardHelper.resolveOpenLive(stale, s -> liveClosed, s -> s.open));
        assertNull(MoreCullingSpriteGuardHelper.resolveOpenLive(stale, s -> null, s -> s.open));
        assertNull(MoreCullingSpriteGuardHelper.resolveOpenLive(
                stale,
                s -> {
                    throw new IllegalArgumentException("unregistered atlas");
                },
                s -> s.open));

        assertSame(
                liveSame,
                MoreCullingSpriteGuardHelper.resolveOpenLiveMatchingDimensions(
                        stale, s -> liveSame, s -> s.open, s -> s.width, s -> s.height));
        assertNull(MoreCullingSpriteGuardHelper.resolveOpenLiveMatchingDimensions(
                stale, s -> liveResized, s -> s.open, s -> s.width, s -> s.height));

        // filterOpen: zero allocation when null/empty/all-open; drops closed and null entries.
        assertNull(MoreCullingSpriteGuardHelper.filterOpen(null, s -> true));
        List<FakeSpriteEntry> empty = List.of();
        assertSame(empty, MoreCullingSpriteGuardHelper.filterOpen(empty, s -> s.open));

        List<FakeSpriteEntry> allOpen = List.of(liveSame, liveResized);
        assertSame(allOpen, MoreCullingSpriteGuardHelper.filterOpen(allOpen, s -> s.open));

        List<FakeSpriteEntry> mixed = new ArrayList<>();
        mixed.add(liveSame);
        mixed.add(liveClosed);
        mixed.add(null);
        mixed.add(liveResized);
        List<FakeSpriteEntry> filtered = MoreCullingSpriteGuardHelper.filterOpen(mixed, s -> s.open);
        assertEquals(List.of(liveSame, liveResized), filtered);

        List<FakeSpriteEntry> allClosed = new ArrayList<>();
        allClosed.add(liveClosed);
        allClosed.add(null);
        assertTrue(MoreCullingSpriteGuardHelper.filterOpen(allClosed, s -> s.open).isEmpty());
    }

    @Test
    void mixinsRegisteredGuardedAndTargetExactMc264BytecodeWithZeroGlCalls() throws Exception {
        Set<String> expectedMixins = Set.of(
                "NativeImageClosedGuardMixin",
                "MoreCullingSpriteGuardMixin",
                "MoreCullingTextureAtlasSpriteGuardMixin",
                "BufferBuilderMissingElementsMixin");

        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            Set<String> registered = new HashSet<>();
            for (var el : client) {
                registered.add(el.getAsString());
            }
            for (String mixin : expectedMixins) {
                assertTrue(registered.contains(mixin), mixin + " must be registered in oalgocraft_client.mixins.json");
            }
        }

        // Plugin gating: MoreCulling mixins stay off when MoreCulling is absent; core MC mixins always apply.
        String mcSpriteUtils = "ca.fxco.moreculling.utils.SpriteUtils";
        String mcSpriteOpacity = "ca.fxco.moreculling.api.sprite.SpriteOpacity";
        String spriteGuardMixin = "com.oalgocraft.client.mixin.MoreCullingSpriteGuardMixin";
        String tasGuardMixin = "com.oalgocraft.client.mixin.MoreCullingTextureAtlasSpriteGuardMixin";

        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(mcSpriteUtils, spriteGuardMixin, cls -> false));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                mcSpriteUtils, spriteGuardMixin, cls -> mcSpriteUtils.equals(cls)));

        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.minecraft.client.renderer.texture.TextureAtlasSprite", tasGuardMixin, cls -> false));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.minecraft.client.renderer.texture.TextureAtlasSprite",
                tasGuardMixin,
                cls -> mcSpriteUtils.equals(cls)));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.minecraft.client.renderer.texture.TextureAtlasSprite",
                tasGuardMixin,
                cls -> mcSpriteOpacity.equals(cls)));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.minecraft.client.renderer.texture.TextureAtlasSprite",
                tasGuardMixin,
                cls -> mcSpriteUtils.equals(cls) || mcSpriteOpacity.equals(cls)));

        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "com.mojang.blaze3d.platform.NativeImage",
                "com.oalgocraft.client.mixin.NativeImageClosedGuardMixin",
                cls -> false));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "com.mojang.blaze3d.vertex.BufferBuilder",
                "com.oalgocraft.client.mixin.BufferBuilderMissingElementsMixin",
                cls -> false));

        // Verify exact MC 26.4 bytecode targets exist on test classpath.
        verifyMcNativeImageTargets();
        verifyMcBufferBuilderTargets();

        // Verify all new mixins & helpers: zero @Overwrite, visible mixin annotations, @Pseudo on MoreCulling,
        // and ZERO OpenGL/GLFW/GlStateManager references.
        List<String> newClasses = List.of(
                "com/oalgocraft/client/mixin/NativeImageClosedGuardMixin.class",
                "com/oalgocraft/client/mixin/MoreCullingSpriteGuardMixin.class",
                "com/oalgocraft/client/mixin/MoreCullingTextureAtlasSpriteGuardMixin.class",
                "com/oalgocraft/client/mixin/BufferBuilderMissingElementsMixin.class",
                "com/oalgocraft/client/render/NativeImageClosedGuardHelper.class",
                "com/oalgocraft/client/render/MoreCullingSpriteGuardHelper.class",
                "com/oalgocraft/client/render/BufferBuilderMissingElementsHelper.class",
                "com/oalgocraft/client/render/DeferredSpriteCloseHelper.class");
        for (String clsPath : newClasses) {
            assertNoForbiddenGlOrOverwrite(clsPath);
        }

        ClassNode spriteGuardNode = readClassNode("com/oalgocraft/client/mixin/MoreCullingSpriteGuardMixin.class");
        assertTrue(hasClassAnnotation(spriteGuardNode, "Lorg/spongepowered/asm/mixin/Pseudo;"),
                "MoreCullingSpriteGuardMixin must be @Pseudo");
        assertEquals(0, spriteGuardNode.fields.size(), "MoreCullingSpriteGuardMixin must declare zero fields");

        ClassNode tasGuardNode = readClassNode(
                "com/oalgocraft/client/mixin/MoreCullingTextureAtlasSpriteGuardMixin.class");
        assertTrue(hasClassAnnotation(tasGuardNode, "Lorg/spongepowered/asm/mixin/Pseudo;"),
                "MoreCullingTextureAtlasSpriteGuardMixin must be @Pseudo");
        assertEquals(0, tasGuardNode.fields.size(), "MoreCullingTextureAtlasSpriteGuardMixin must declare zero fields");

        ClassNode nativeImageMixinNode = readClassNode("com/oalgocraft/client/mixin/NativeImageClosedGuardMixin.class");
        assertTrue(hasMethodAnnotation(nativeImageMixinNode, "Lorg/spongepowered/asm/mixin/injection/Redirect;"));
        assertTrue(hasMethodAnnotation(nativeImageMixinNode, "Lorg/spongepowered/asm/mixin/injection/Inject;"));

        ClassNode bbMixinNode = readClassNode("com/oalgocraft/client/mixin/BufferBuilderMissingElementsMixin.class");
        assertTrue(hasMethodAnnotation(bbMixinNode, "Lorg/spongepowered/asm/mixin/injection/ModifyVariable;"));
        assertEquals(0, bbMixinNode.fields.size(), "BufferBuilderMissingElementsMixin must declare zero fields");
    }

    private static void verifyMcNativeImageTargets() throws Exception {
        byte[] bytes = readResourceBytes("com/mojang/blaze3d/platform/NativeImage.class");
        Set<String> methods = new HashSet<>();
        Set<String> fields = new HashSet<>();
        Set<String> callsInLuminance = new HashSet<>();
        Set<String> callsInPixelBytes = new HashSet<>();

        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                fields.add(name + ":" + desc);
                return null;
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                String key = name + desc;
                methods.add(key);
                if ("getLuminanceOrAlpha(II)B".equals(key)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int op, String owner, String mName, String mDesc, boolean itf) {
                            callsInLuminance.add(owner + "." + mName + mDesc);
                        }
                    };
                }
                if ("getPixelBytes()Ljava/nio/ByteBuffer;".equals(key)) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int op, String owner, String mName, String mDesc, boolean itf) {
                            callsInPixelBytes.add(owner + "." + mName + mDesc);
                        }
                    };
                }
                return null;
            }
        }, 0);

        assertTrue(fields.contains("pixels:J"), "NativeImage must have pixels:J field");
        assertTrue(methods.contains("getLuminanceOrAlpha(II)B"));
        assertTrue(callsInLuminance.contains("org/lwjgl/system/MemoryUtil.memGetByte(J)B"));
        assertTrue(methods.contains("getPixelBytes()Ljava/nio/ByteBuffer;"));
        assertTrue(callsInPixelBytes.contains("org/lwjgl/system/MemoryUtil.memByteBuffer(JI)Ljava/nio/ByteBuffer;"));
        assertTrue(methods.contains("copyFromFont(Lorg/lwjgl/util/freetype/FT_Face;I)Z"));
        assertTrue(methods.contains("writeToChannel(Ljava/nio/channels/WritableByteChannel;)Z"));
        assertTrue(methods.contains("resizeSubRectTo(IIIILcom/mojang/blaze3d/platform/NativeImage;)V"));
    }

    private static void verifyMcBufferBuilderTargets() throws Exception {
        byte[] bytes = readResourceBytes("com/mojang/blaze3d/vertex/BufferBuilder.class");
        Set<String> methods = new HashSet<>();
        Set<String> fields = new HashSet<>();
        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                fields.add(name + ":" + desc);
                return null;
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                methods.add(name + desc);
                return null;
            }
        }, 0);
        assertTrue(fields.contains("elementsToFill:I"), "BufferBuilder must have elementsToFill:I field");
        assertTrue(methods.contains("lambda$endLastVertex$0(I)Z"), "BufferBuilder must have lambda$endLastVertex$0(I)Z");
    }

    private static void assertNoForbiddenGlOrOverwrite(String resourcePath) throws Exception {
        byte[] bytes = readResourceBytes(resourcePath);
        String raw = new String(bytes, StandardCharsets.ISO_8859_1);
        assertFalse(raw.contains("org/lwjgl/opengl/"), resourcePath + " must not reference OpenGL");
        assertFalse(raw.contains("org/lwjgl/glfw/"), resourcePath + " must not reference GLFW");
        assertFalse(raw.contains("GlStateManager"), resourcePath + " must not reference GlStateManager");

        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        for (MethodNode m : cn.methods) {
            if (m.visibleAnnotations != null) {
                for (AnnotationNode ann : m.visibleAnnotations) {
                    assertFalse(
                            "Lorg/spongepowered/asm/mixin/Overwrite;".equals(ann.desc),
                            resourcePath + " must not use @Overwrite");
                }
            }
            if (m.invisibleAnnotations != null) {
                for (AnnotationNode ann : m.invisibleAnnotations) {
                    assertFalse(
                            ann.desc.startsWith("Lorg/spongepowered/asm/mixin/injection/")
                                    || ann.desc.startsWith("Lcom/llamalad7/mixinextras/injector/"),
                            resourcePath + " injector annotation must be RuntimeVisible: " + ann.desc);
                }
            }
        }
    }

    private static boolean hasClassAnnotation(ClassNode cn, String desc) {
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode ann : cn.visibleAnnotations) {
                if (desc.equals(ann.desc)) {
                    return true;
                }
            }
        }
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode ann : cn.invisibleAnnotations) {
                if (desc.equals(ann.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasMethodAnnotation(ClassNode cn, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.visibleAnnotations == null) {
                continue;
            }
            for (AnnotationNode ann : m.visibleAnnotations) {
                if (desc.equals(ann.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static ClassNode readClassNode(String resourcePath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(readResourceBytes(resourcePath)).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        return cn;
    }

    private static byte[] readResourceBytes(String resourcePath) throws Exception {
        try (var in = HsErrNativeImageGuardTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Missing compiled class: " + resourcePath);
            return in.readAllBytes();
        }
    }
}
