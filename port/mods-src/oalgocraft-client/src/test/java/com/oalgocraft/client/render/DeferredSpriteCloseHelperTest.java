package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodNode;

final class DeferredSpriteCloseHelperTest {
    private static final class FakeSprite implements AutoCloseable {
        final int width;
        final int height;
        final int pixelValue;
        final boolean throwOnClose;
        boolean closed;

        FakeSprite(int width, int height, int pixelValue, boolean throwOnClose) {
            this.width = width;
            this.height = height;
            this.pixelValue = pixelValue;
            this.throwOnClose = throwOnClose;
        }

        @Override
        public void close() {
            closed = true;
            if (throwOnClose) {
                throw new IllegalStateException("simulated close failure");
            }
        }
    }

    @Test
    void propertyToggleDefaultsTrueAndRespectsDisableValues() {
        assertTrue(DeferredSpriteCloseHelper.resolveEnabled(null));
        assertTrue(DeferredSpriteCloseHelper.resolveEnabled(""));
        assertTrue(DeferredSpriteCloseHelper.resolveEnabled("   "));
        assertTrue(DeferredSpriteCloseHelper.resolveEnabled("true"));
        assertTrue(DeferredSpriteCloseHelper.resolveEnabled("1"));
        assertFalse(DeferredSpriteCloseHelper.resolveEnabled("false"));
        assertFalse(DeferredSpriteCloseHelper.resolveEnabled("FALSE"));
        assertFalse(DeferredSpriteCloseHelper.resolveEnabled("off"));
        assertFalse(DeferredSpriteCloseHelper.resolveEnabled(" Off "));
        assertFalse(DeferredSpriteCloseHelper.resolveEnabled("0"));
    }

    @Test
    void deferAndGraceCountdownWithOverlayReset() {
        var queue = new DeferredSpriteCloseHelper.DeferredBatchQueue(4, 3);
        var s1 = new FakeSprite(16, 16, 0xFF112233, false);
        var s2 = new FakeSprite(16, 16, 0xFF445566, false);

        // Disabled or not reloading or empty batches must not defer
        assertFalse(queue.defer(List.of(s1), false, true));
        assertFalse(queue.defer(List.of(s1), true, false));
        assertFalse(queue.defer(List.of(), true, true));
        assertFalse(queue.defer(null, true, true));
        assertEquals(0, queue.pendingBatchCount());

        // Live reload defers batch and arms grace ticks
        assertTrue(queue.defer(List.of(s1, s2), true, true));
        assertEquals(1, queue.pendingBatchCount());
        assertEquals(2, queue.pendingItemCount());
        assertEquals(3, queue.remainingGraceTicks());
        assertFalse(s1.closed);
        assertFalse(s2.closed);

        // Active overlay keeps resetting grace countdown
        assertEquals(0, queue.onTick(true));
        assertEquals(3, queue.remainingGraceTicks());
        assertEquals(0, queue.onTick(false));
        assertEquals(2, queue.remainingGraceTicks());
        // Overlay re-appearing resets grace back to 3
        assertEquals(0, queue.onTick(true));
        assertEquals(3, queue.remainingGraceTicks());
        assertFalse(s1.closed);

        // 3 consecutive non-overlay ticks flush and close all sprites
        assertEquals(0, queue.onTick(false));
        assertEquals(2, queue.remainingGraceTicks());
        assertEquals(0, queue.onTick(false));
        assertEquals(1, queue.remainingGraceTicks());
        assertFalse(s1.closed);
        assertEquals(2, queue.onTick(false));
        assertTrue(s1.closed);
        assertTrue(s2.closed);
        assertEquals(0, queue.pendingBatchCount());
        assertEquals(0, queue.pendingItemCount());
        assertEquals(0, queue.onTick(false));
    }

    @Test
    void boundedQueueEvictsAndClosesOldestBatch() {
        var queue = new DeferredSpriteCloseHelper.DeferredBatchQueue(2, 5);
        var b1 = new FakeSprite(16, 16, 1, false);
        var b2 = new FakeSprite(16, 16, 2, false);
        var b3 = new FakeSprite(16, 16, 3, false);

        assertTrue(queue.defer(List.of(b1), true, true));
        assertTrue(queue.defer(List.of(b2), true, true));
        assertEquals(2, queue.pendingBatchCount());
        assertFalse(b1.closed);

        // 3rd batch exceeds cap=2 -> oldest (b1) evicted and closed immediately
        assertTrue(queue.defer(List.of(b3), true, true));
        assertTrue(b1.closed);
        assertFalse(b2.closed);
        assertFalse(b3.closed);
        assertEquals(2, queue.pendingBatchCount());
        assertEquals(2, queue.pendingItemCount());

        // Shutdown flush closes remaining batches even if one throws
        var throwing = new FakeSprite(16, 16, 4, true);
        var survivor = new FakeSprite(16, 16, 5, false);
        assertTrue(queue.defer(List.of(throwing, survivor), true, true));
        assertTrue(b2.closed); // evicted when adding 3rd
        int flushed = queue.flushAllImmediate();
        assertEquals(2, flushed); // b3 + survivor succeeded; throwing did not abort survivor
        assertTrue(b3.closed);
        assertTrue(throwing.closed);
        assertTrue(survivor.closed);
        assertEquals(0, queue.pendingBatchCount());
        assertEquals(0, queue.pendingItemCount());
    }

    @Test
    void dhPixelReadRetryResolvesLiveSpriteAndHandlesBoundsOrFailuresSafely() {
        var stale = new FakeSprite(32, 32, 0xFFFF00FF, false);
        var live = new FakeSprite(16, 16, 0xFF33AA44, false);
        AtomicInteger calls = new AtomicInteger();

        DeferredSpriteCloseHelper.PixelReader<FakeSprite> reader = (sprite, frame, x, y) -> {
            calls.incrementAndGet();
            if (sprite == stale) {
                throw new IllegalStateException("Image is not allocated.");
            }
            return sprite.pixelValue;
        };

        // In-bounds pixel retries against live sprite
        int color = DeferredSpriteCloseHelper.retryPixelReadOnLive(
                stale, 0, 8, 8, reader, s -> live, s -> s.width, s -> s.height);
        assertEquals(0xFF33AA44, color);
        assertEquals(1, calls.get());

        // Out-of-bounds (32x -> 16x pack swap) returns 0 cleanly without invoking reader
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale, 0, 24, 24, reader, s -> live, s -> s.width, s -> s.height));
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale, 0, -1, 0, reader, s -> live, s -> s.width, s -> s.height));
        assertEquals(1, calls.get());

        // Same sprite / null / lookup exception / retry exception all return 0 cleanly
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale, 0, 4, 4, reader, s -> stale, s -> s.width, s -> s.height));
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale, 0, 4, 4, reader, s -> null, s -> s.width, s -> s.height));
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale,
                        0,
                        4,
                        4,
                        reader,
                        s -> {
                            throw new IllegalStateException("atlas missing");
                        },
                        s -> s.width,
                        s -> s.height));
        assertEquals(
                0,
                DeferredSpriteCloseHelper.retryPixelReadOnLive(
                        stale,
                        0,
                        4,
                        4,
                        (s, f, x, y) -> {
                            throw new IllegalStateException("also closed");
                        },
                        s -> live,
                        s -> s.width,
                        s -> s.height));
    }

    @Test
    void mixinsRegisteredClientOnlyGuardedAndNonOverwriting() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean hasAtlasMixin = false;
            boolean hasDhMixin = false;
            for (var el : client) {
                String name = el.getAsString();
                if ("TextureAtlasDeferredCloseMixin".equals(name)) {
                    hasAtlasMixin = true;
                } else if ("DhSpritePixelGuardMixin".equals(name)) {
                    hasDhMixin = true;
                }
            }
            assertTrue(hasAtlasMixin, "TextureAtlasDeferredCloseMixin must be registered in client mixins");
            assertTrue(hasDhMixin, "DhSpritePixelGuardMixin must be registered in client mixins");
        }

        // DhSpritePixelGuardMixin must be guarded by classExists(targetClassName)
        OalgoClientMixinPlugin plugin = new OalgoClientMixinPlugin();
        String dhMixinName = "com.oalgocraft.client.mixin.DhSpritePixelGuardMixin";
        assertFalse(plugin.shouldApplyMixin("com.oalgocraft.nonexistent.MissingDhWrapper", dhMixinName));
        assertTrue(plugin.shouldApplyMixin(Object.class.getName(), dhMixinName));

        // Inspect compiled Mixin bytecode via ASM (MixinExtras is compileOnly and absent from testRuntime)
        ClassNode atlasNode = readClassNode("com/oalgocraft/client/mixin/TextureAtlasDeferredCloseMixin.class");
        boolean foundWrapOp = false;
        for (MethodNode m : atlasNode.methods) {
            if (m.visibleAnnotations == null) {
                continue;
            }
            for (AnnotationNode ann : m.visibleAnnotations) {
                assertFalse("Lorg/spongepowered/asm/mixin/Overwrite;".equals(ann.desc), "Zero @Overwrite allowed");
                if ("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(ann.desc)) {
                    foundWrapOp = true;
                }
            }
        }
        assertTrue(foundWrapOp, "TextureAtlasDeferredCloseMixin must use @WrapOperation on upload");

        ClassNode dhNode = readClassNode("com/oalgocraft/client/mixin/DhSpritePixelGuardMixin.class");
        assertEquals(0, dhNode.fields.size(), "DhSpritePixelGuardMixin must declare zero fields");
        boolean foundWrapMethod = false;
        for (MethodNode m : dhNode.methods) {
            assertFalse(m.name.startsWith("lambda$"), "DhSpritePixelGuardMixin should not emit synthetic lambdas");
            if (m.visibleAnnotations == null) {
                continue;
            }
            for (AnnotationNode ann : m.visibleAnnotations) {
                assertFalse("Lorg/spongepowered/asm/mixin/Overwrite;".equals(ann.desc), "Zero @Overwrite allowed");
                if ("Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;".equals(ann.desc)) {
                    assertTrue((m.access & Opcodes.ACC_STATIC) != 0, "getPixelARGB target is static");
                    foundWrapMethod = true;
                }
            }
        }
        assertTrue(foundWrapMethod, "DhSpritePixelGuardMixin must use static @WrapMethod on getPixelARGB");
    }

    private static ClassNode readClassNode(String resourcePath) throws Exception {
        try (var in = DeferredSpriteCloseHelperTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Missing compiled class: " + resourcePath);
            ClassNode cn = new ClassNode();
            new ClassReader(in.readAllBytes()).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
            return cn;
        }
    }
}
