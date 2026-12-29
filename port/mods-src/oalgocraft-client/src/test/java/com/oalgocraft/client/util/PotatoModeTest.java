package com.oalgocraft.client.util;

import com.oalgocraft.client.adastra.AdAstraTooltips;
import com.oalgocraft.client.cache.LanguageDiskCache;
import com.oalgocraft.client.cache.PackFingerprint;
import com.oalgocraft.client.cache.SoundDefinitionsAdapter;
import com.oalgocraft.client.ctl.MemoryCensus;
import com.oalgocraft.client.jei.JeiAsyncPacer;
import com.oalgocraft.client.render.PotatoSpriteOptimizer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.resources.sounds.SoundEventRegistration;
import net.minecraft.resources.Identifier;
import net.minecraft.util.valueproviders.ConstantFloat;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import static org.junit.jupiter.api.Assertions.*;

final class PotatoModeTest {
    @AfterEach
    void tearDown() {
        PotatoMode.resetForTest();
    }

    @Test
    void parseEnabledRecognizesTruthyAndFalsyValues() {
        assertTrue(PotatoMode.parseEnabled("true"));
        assertTrue(PotatoMode.parseEnabled("TRUE"));
        assertTrue(PotatoMode.parseEnabled("1"));
        assertTrue(PotatoMode.parseEnabled(" on "));
        assertFalse(PotatoMode.parseEnabled("false"));
        assertFalse(PotatoMode.parseEnabled("0"));
        assertFalse(PotatoMode.parseEnabled(""));
        assertFalse(PotatoMode.parseEnabled("   "));
        assertFalse(PotatoMode.parseEnabled(null));
    }

    @Test
    void jeiAsyncPacerAlwaysPacesInPotatoMode() {
        PotatoMode.setEnabledForTest(false);
        assertFalse(JeiAsyncPacer.shouldPace(16, 8, true));
        assertTrue(JeiAsyncPacer.shouldPace(8, 8, true));
        assertFalse(JeiAsyncPacer.shouldPace(8, 8, false));

        PotatoMode.setEnabledForTest(true);
        assertTrue(JeiAsyncPacer.shouldPace(16, 8, true));
        assertFalse(JeiAsyncPacer.shouldPace(16, 8, false));
    }

    @Test
    void soundDefinitionsAdapterStripsPreloadWithoutMutatingOriginal() {
        Sound preloaded = new Sound(
                Identifier.fromNamespaceAndPath("minecraft", "ambient/cave"),
                ConstantFloat.of(0.8f),
                ConstantFloat.of(1.1f),
                3,
                Sound.Type.FILE,
                false,
                true,
                24);
        Sound normal = new Sound(
                Identifier.fromNamespaceAndPath("minecraft", "block/stone"),
                ConstantFloat.of(1.0f),
                ConstantFloat.of(1.0f),
                1,
                Sound.Type.FILE,
                true,
                false,
                16);
        SoundEventRegistration orig = new SoundEventRegistration(List.of(preloaded, normal), true, "sub.key");

        SoundEventRegistration stripped = SoundDefinitionsAdapter.withoutPreload(orig);
        assertNotSame(orig, stripped);
        assertTrue(orig.getSounds().get(0).shouldPreload());
        assertFalse(stripped.getSounds().get(0).shouldPreload());
        assertEquals(0.8f, stripped.getSounds().get(0).getVolume().sample(null));
        assertEquals(1.1f, stripped.getSounds().get(0).getPitch().sample(null));
        assertEquals(3, stripped.getSounds().get(0).getWeight());
        assertEquals(24, stripped.getSounds().get(0).getAttenuationDistance());
        assertSame(normal, stripped.getSounds().get(1));

        assertSame(stripped, SoundDefinitionsAdapter.withoutPreload(stripped));
    }

    @Test
    void soundDefinitionsAdapterSkipsNonTranslatableSubtitle() {
        Sound s = new Sound(
                Identifier.fromNamespaceAndPath("minecraft", "block/stone"),
                ConstantFloat.of(1.0f),
                ConstantFloat.of(1.0f),
                1,
                Sound.Type.FILE,
                false,
                false,
                16);
        SoundEventRegistration regWithKey = new SoundEventRegistration(List.of(s), false, "subtitles.block.stone");
        assertNotNull(SoundDefinitionsAdapter.fromRegistration(
                Identifier.fromNamespaceAndPath("minecraft", "block.stone"), regWithKey));

        SoundEventRegistration regNoSub = new SoundEventRegistration(List.of(s), false, null);
        assertNotNull(SoundDefinitionsAdapter.fromRegistration(
                Identifier.fromNamespaceAndPath("minecraft", "block.stone"), regNoSub));
    }

    @Test
    void languageDiskCacheRoundTripsVariousStringLengthsAndPrunesStale(@TempDir Path tempDir) throws Exception {
        PackFingerprint fpOld = PackFingerprint.computeFromDescriptors(List.of("old"));
        PackFingerprint fpNew = PackFingerprint.computeFromDescriptors(List.of("new"));
        List<String> stack = List.of("en_us");

        Map<String, String> oldMap = Map.of("k", "v");
        LanguageDiskCache.save(tempDir, stack, fpOld, oldMap);
        Path oldFile = LanguageDiskCache.cacheFile(tempDir, stack, fpOld);
        assertTrue(Files.isRegularFile(oldFile));

        Map<String, String> data = new LinkedHashMap<>();
        data.put("empty", "");
        data.put("short", "hello");
        data.put("utf8", "café 日本語 🌍");
        data.put("medium", "m".repeat(1024));
        data.put("large", "L".repeat(70_000));
        data.put("after_large", "ok");

        LanguageDiskCache.save(tempDir, stack, fpNew, data);
        assertFalse(Files.exists(oldFile));

        Map<String, String> loaded = LanguageDiskCache.load(tempDir, stack, fpNew);
        assertNotNull(loaded);
        assertEquals(data, loaded);
    }

    @Test
    void adAstraTooltipsFiltersNullsSafely() {
        AdAstraTooltips.show(null);
        // Verified no-throw and clean handling of empty/mixed/all-null lists.
        AdAstraTooltips.show(List.of());
        assertDoesNotThrow(() -> AdAstraTooltips.show(java.util.Arrays.asList(
                net.minecraft.network.chat.Component.literal("a"),
                null,
                net.minecraft.network.chat.Component.literal("b"))));
        assertDoesNotThrow(() -> AdAstraTooltips.show(java.util.Arrays.asList(null, null)));
        assertDoesNotThrow(() -> AdAstraTooltips.show(List.of(
                net.minecraft.network.chat.Component.literal("only"))));
    }

    @Test
    void soundManagerMixinGuardsPotatoModeAndBalancesProfilerPopInFinally() throws Exception {
        String classRes = "/com/oalgocraft/client/mixin/SoundManagerMixin.class";
        byte[] bytes;
        try (var in = getClass().getResourceAsStream(classRes)) {
            assertNotNull(in, "Missing compiled SoundManagerMixin class");
            bytes = in.readAllBytes();
        }
        var cm = java.lang.classfile.ClassFile.of().parse(bytes);
        var prep = cm.methods().stream()
                .filter(m -> m.methodName().stringValue().equals("oalgo$prepareWithDiskCache"))
                .findFirst()
                .orElseThrow();
        var code = prep.code().orElseThrow();
        var invokes = code.elementList().stream()
                .filter(java.lang.classfile.instruction.InvokeInstruction.class::isInstance)
                .map(java.lang.classfile.instruction.InvokeInstruction.class::cast)
                .toList();
        long pushCount = invokes.stream()
                .filter(i -> i.owner().asInternalName().equals("net/minecraft/util/profiling/ProfilerFiller")
                        && i.name().stringValue().equals("push"))
                .count();
        long popCount = invokes.stream()
                .filter(i -> i.owner().asInternalName().equals("net/minecraft/util/profiling/ProfilerFiller")
                        && i.name().stringValue().equals("pop"))
                .count();
        // Two pushes (packId + parse) with nested try/finally produce >= 4 pop sites (normal + catch/finally paths).
        assertEquals(2L, pushCount, "Expected exactly 2 profiler.push sites in SoundManagerMixin");
        assertTrue(popCount >= 4L, "Expected profiler.pop on both normal and finally paths, found " + popCount);

        // Verify PotatoMode.isEnabled() is checked BEFORE PackFingerprint.forResourceManager so Potato Mode
        // still strips eager sound preloads even if the disk cache kill-switch is set.
        int potatoIdx = -1;
        int fpIdx = -1;
        for (int i = 0; i < invokes.size(); i++) {
            String key = invokes.get(i).owner().asInternalName() + "." + invokes.get(i).name().stringValue();
            if (potatoIdx < 0 && key.equals("com/oalgocraft/client/util/PotatoMode.isEnabled")) {
                potatoIdx = i;
            }
            if (fpIdx < 0 && key.equals("com/oalgocraft/client/cache/PackFingerprint.forResourceManager")) {
                fpIdx = i;
            }
        }
        assertTrue(potatoIdx >= 0 && fpIdx > potatoIdx,
                "SoundManagerMixin must check PotatoMode.isEnabled() before PackFingerprint.forResourceManager");
    }

    @Test
    void potatoSpriteOptimizerCapsHdSpritesPreservingAspectRatio() {
        assertNull(PotatoSpriteOptimizer.computeCappedSize(16, 16, 32));
        assertNull(PotatoSpriteOptimizer.computeCappedSize(32, 32, 32));
        assertNull(PotatoSpriteOptimizer.computeCappedSize(16, 32, 32));
        assertNull(PotatoSpriteOptimizer.computeCappedSize(64, 64, 0));
        assertNull(PotatoSpriteOptimizer.computeCappedSize(0, 64, 32));

        assertArrayEquals(new int[] {32, 32}, PotatoSpriteOptimizer.computeCappedSize(2048, 2048, 32));
        assertArrayEquals(new int[] {32, 32}, PotatoSpriteOptimizer.computeCappedSize(512, 512, 32));
        assertArrayEquals(new int[] {32, 32}, PotatoSpriteOptimizer.computeCappedSize(64, 64, 32));
        assertArrayEquals(new int[] {32, 16}, PotatoSpriteOptimizer.computeCappedSize(128, 64, 32));
        assertArrayEquals(new int[] {16, 32}, PotatoSpriteOptimizer.computeCappedSize(64, 128, 32));
        assertArrayEquals(new int[] {32, 1}, PotatoSpriteOptimizer.computeCappedSize(256, 1, 32));
    }

    @Test
    void potatoSpriteOptimizerTargetsOnlyBlocksItemsAndParticlesSafely() {
        Identifier blocks = Identifier.withDefaultNamespace("textures/atlas/blocks.png");
        Identifier items = Identifier.withDefaultNamespace("textures/atlas/items.png");
        Identifier particles = Identifier.withDefaultNamespace("textures/atlas/particles.png");
        Identifier gui = Identifier.withDefaultNamespace("textures/atlas/gui.png");

        assertTrue(PotatoSpriteOptimizer.shouldCapAtlasSprites(blocks));
        assertTrue(PotatoSpriteOptimizer.shouldCapAtlasSprites(items));
        assertFalse(PotatoSpriteOptimizer.shouldCapAtlasSprites(gui));
        assertFalse(PotatoSpriteOptimizer.shouldCapAtlasSprites(particles));

        PotatoMode.setEnabledForTest(false);
        assertFalse(PotatoSpriteOptimizer.shouldFreezeAnimations());
        assertFalse(PotatoSpriteOptimizer.shouldStubParticles(particles));

        PotatoMode.setEnabledForTest(true);
        assertTrue(PotatoSpriteOptimizer.shouldFreezeAnimations());
        assertTrue(PotatoSpriteOptimizer.shouldStubParticles(particles));
        assertFalse(PotatoSpriteOptimizer.shouldStubParticles(blocks));
        assertFalse(PotatoSpriteOptimizer.shouldStubParticles(gui));
    }

    @Test
    void memoryCensusReportsJvmMemoryPools() {
        var jvm = MemoryCensus.collectJvmMetrics();
        assertTrue(jvm.has("memoryPools"), "MemoryCensus should include per-pool JVM telemetry");
        var pools = jvm.getAsJsonArray("memoryPools");
        assertFalse(pools.isEmpty(), "Expected at least one JVM MemoryPoolMXBean entry");
        var first = pools.get(0).getAsJsonObject();
        assertTrue(first.has("name"));
        assertTrue(first.has("type"));
        assertTrue(first.has("usedMiB"));
        assertTrue(first.has("committedMiB"));
    }

    @Test
    void potatoVeilBloomMixinIsPseudoAndPluginGated() throws Exception {
        String classRes = "/com/oalgocraft/client/mixin/PotatoVeilBloomMixin.class";
        byte[] bytes;
        try (var in = getClass().getResourceAsStream(classRes)) {
            assertNotNull(in, "Missing compiled PotatoVeilBloomMixin class");
            bytes = in.readAllBytes();
        }
        var cm = java.lang.classfile.ClassFile.of().parse(bytes);
        boolean hasPseudo = cm.findAttribute(java.lang.classfile.Attributes.runtimeInvisibleAnnotations())
                .map(attr -> attr.annotations().stream()
                        .anyMatch(a -> a.className().stringValue().equals("Lorg/spongepowered/asm/mixin/Pseudo;")))
                .orElse(false)
                || cm.findAttribute(java.lang.classfile.Attributes.runtimeVisibleAnnotations())
                .map(attr -> attr.annotations().stream()
                        .anyMatch(a -> a.className().stringValue().equals("Lorg/spongepowered/asm/mixin/Pseudo;")))
                .orElse(false);
        assertTrue(hasPseudo, "PotatoVeilBloomMixin must be annotated @Pseudo");

        var plugin = new com.oalgocraft.client.mixin.OalgoClientMixinPlugin();
        assertFalse(plugin.shouldApplyMixin(
                "com.example.absent.VeilBloomRenderer",
                "com.oalgocraft.client.mixin.PotatoVeilBloomMixin"));
    }
}
