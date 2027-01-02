package com.oalgocraft.client.util;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.reflect.TypeToken;
import com.oalgocraft.client.adastra.AdAstraTooltips;
import com.oalgocraft.client.cache.LanguageDiskCache;
import com.oalgocraft.client.cache.PackFingerprint;
import com.oalgocraft.client.cache.SoundDefinitionsAdapter;
import com.oalgocraft.client.cache.SoundDefinitionsDiskCache;
import com.oalgocraft.client.ctl.MemoryCensus;
import com.oalgocraft.client.jei.JeiAsyncPacer;
import com.oalgocraft.client.render.PotatoSpriteOptimizer;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.stream.Stream;
import net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.resources.sounds.SoundEventRegistration;
import net.minecraft.client.resources.sounds.SoundEventRegistrationSerializer;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceProvider;
import net.minecraft.util.Mth;
import net.minecraft.util.valueproviders.ConstantFloat;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assumptions;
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

    @Test
    void potatoSpriteOptimizerStripsLabPbrSuffixesSafely() {
        assertEquals("block/obsidian_latex", PotatoSpriteOptimizer.stripLabPbrSuffix("block/obsidian_latex_n"));
        assertEquals("block/obsidian_latex", PotatoSpriteOptimizer.stripLabPbrSuffix("block/obsidian_latex_s"));
        assertEquals("item/cult_goo_glaive", PotatoSpriteOptimizer.stripLabPbrSuffix("item/cult_goo_glaive_n"));
        assertEquals("item/cult_goo_glaive", PotatoSpriteOptimizer.stripLabPbrSuffix("item/cult_goo_glaive_s"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix("block/obsidian_latex"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix("block/stone_normal"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix("block/_n"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix("block/_s"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix("_n"));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix(""));
        assertNull(PotatoSpriteOptimizer.stripLabPbrSuffix(null));
    }

    @Test
    void potatoSpriteOptimizerSkipsPairedLabPbrMapsWithoutOpeningPng() throws Exception {
        Identifier blocksAtlas = Identifier.withDefaultNamespace("textures/atlas/blocks.png");
        Identifier itemsAtlas = Identifier.withDefaultNamespace("textures/atlas/items.png");
        Identifier guiAtlas = Identifier.withDefaultNamespace("textures/atlas/gui.png");

        Resource throwingRes = new Resource(null, () -> {
            throw new AssertionError("LabPBR sprite stream must not be opened in Potato Mode");
        });
        Map<Identifier, Resource> files = Map.of(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/block/obsidian_latex.png"), throwingRes,
                Identifier.fromNamespaceAndPath("latexcraft", "textures/block/obsidian_latex_n.png"), throwingRes,
                Identifier.fromNamespaceAndPath("latexcraft", "textures/block/obsidian_latex_s.png"), throwingRes,
                Identifier.fromNamespaceAndPath("latexcraft", "textures/item/cult_goo_glaive.png"), throwingRes,
                Identifier.fromNamespaceAndPath("latexcraft", "textures/item/cult_goo_glaive_n.png"), throwingRes,
                Identifier.fromNamespaceAndPath("latexcraft", "textures/item/cult_goo_glaive_s.png"), throwingRes,
                Identifier.fromNamespaceAndPath("goety", "textures/block/haunted_glass/haunted_glass_n.png"), throwingRes);
        ResourceProvider provider = ResourceProvider.fromMap(files);

        Identifier blockBase = Identifier.fromNamespaceAndPath("latexcraft", "block/obsidian_latex");
        Identifier blockN = Identifier.fromNamespaceAndPath("latexcraft", "block/obsidian_latex_n");
        Identifier blockS = Identifier.fromNamespaceAndPath("latexcraft", "block/obsidian_latex_s");
        Identifier itemN = Identifier.fromNamespaceAndPath("latexcraft", "item/cult_goo_glaive_n");
        Identifier itemS = Identifier.fromNamespaceAndPath("latexcraft", "item/cult_goo_glaive_s");
        Identifier orphanN = Identifier.fromNamespaceAndPath("goety", "block/haunted_glass/haunted_glass_n");

        assertFalse(PotatoSpriteOptimizer.isPairedLabPbrSprite(blockBase, provider));
        assertTrue(PotatoSpriteOptimizer.isPairedLabPbrSprite(blockN, provider));
        assertTrue(PotatoSpriteOptimizer.isPairedLabPbrSprite(blockS, provider));
        assertTrue(PotatoSpriteOptimizer.isPairedLabPbrSprite(itemN, provider));
        assertTrue(PotatoSpriteOptimizer.isPairedLabPbrSprite(itemS, provider));
        // Orphan _n sprite with no sibling base PNG must NOT be skipped (matches Iris MixinDirectoryLister).
        assertFalse(PotatoSpriteOptimizer.isPairedLabPbrSprite(orphanN, provider));

        String prevSkipProp = System.getProperty(PotatoSpriteOptimizer.PROP_SKIP_PBR_SPRITES);
        try {
            System.clearProperty(PotatoSpriteOptimizer.PROP_SKIP_PBR_SPRITES);
            PotatoMode.setEnabledForTest(false);
            assertFalse(PotatoSpriteOptimizer.shouldSkipPbrSprites(blocksAtlas));

            PotatoMode.setEnabledForTest(true);
            assertTrue(PotatoSpriteOptimizer.shouldSkipPbrSprites(blocksAtlas));
            assertTrue(PotatoSpriteOptimizer.shouldSkipPbrSprites(itemsAtlas));
            assertFalse(PotatoSpriteOptimizer.shouldSkipPbrSprites(guiAtlas));

            SpriteResourceLoader dummyDelegate = (id, res, ctor) -> {
                throw new AssertionError("delegate should not be invoked when wrapped");
            };
            SpriteResourceLoader blockLoader =
                    PotatoSpriteOptimizer.wrapLoader(blocksAtlas, Set.of(), dummyDelegate, provider);
            SpriteResourceLoader itemLoader =
                    PotatoSpriteOptimizer.wrapLoader(itemsAtlas, Set.of(), dummyDelegate, provider);

            // Must return null immediately before opening throwingRes (0 PNG decodes, 0 NativeImage allocs).
            assertNull(blockLoader.loadSprite(blockN, throwingRes, null));
            assertNull(blockLoader.loadSprite(blockS, throwingRes, null));
            assertNull(itemLoader.loadSprite(itemN, throwingRes, null));
            assertNull(itemLoader.loadSprite(itemS, throwingRes, null));

            // Kill-switch disables LabPBR skipping cleanly.
            System.setProperty(PotatoSpriteOptimizer.PROP_SKIP_PBR_SPRITES, "false");
            assertFalse(PotatoSpriteOptimizer.shouldSkipPbrSprites(blocksAtlas));
            AtomicBoolean opened = new AtomicBoolean(false);
            Resource probeRes = new Resource(null, () -> {
                opened.set(true);
                throw new IOException("expected probe open");
            });
            SpriteResourceLoader unskippedLoader =
                    PotatoSpriteOptimizer.wrapLoader(blocksAtlas, Set.of(), dummyDelegate, provider);
            assertNull(unskippedLoader.loadSprite(blockN, probeRes, null));
            assertTrue(opened.get(), "With skipPbrSprites=false, loader must proceed to open the sprite");
        } finally {
            if (prevSkipProp == null) {
                System.clearProperty(PotatoSpriteOptimizer.PROP_SKIP_PBR_SPRITES);
            } else {
                System.setProperty(PotatoSpriteOptimizer.PROP_SKIP_PBR_SPRITES, prevSkipProp);
            }
        }

        // Verify SpriteLoaderMixin passes ResourceManager to PotatoSpriteOptimizer.wrapLoader.
        String mixinRes = "/com/oalgocraft/client/mixin/SpriteLoaderMixin.class";
        byte[] bytes;
        try (var in = getClass().getResourceAsStream(mixinRes)) {
            assertNotNull(in, "Missing compiled SpriteLoaderMixin class");
            bytes = in.readAllBytes();
        }
        var cm = java.lang.classfile.ClassFile.of().parse(bytes);
        var wrapMethod = cm.methods().stream()
                .filter(m -> m.methodName().stringValue().equals("oalgocraft$wrapPotatoSpriteLoader"))
                .findFirst()
                .orElseThrow();
        assertTrue(wrapMethod.methodTypeSymbol().descriptorString()
                        .contains("Lnet/minecraft/server/packs/resources/ResourceManager;"),
                "SpriteLoaderMixin must capture ResourceManager via @Local(argsOnly = true)");
        boolean callsFourArgWrap = wrapMethod.code().orElseThrow().elementList().stream()
                .filter(java.lang.classfile.instruction.InvokeInstruction.class::isInstance)
                .map(java.lang.classfile.instruction.InvokeInstruction.class::cast)
                .anyMatch(i -> i.owner().asInternalName().equals("com/oalgocraft/client/render/PotatoSpriteOptimizer")
                        && i.name().stringValue().equals("wrapLoader")
                        && i.type().stringValue().contains("Lnet/minecraft/server/packs/resources/ResourceProvider;"));
        assertTrue(callsFourArgWrap, "SpriteLoaderMixin must invoke 4-arg PotatoSpriteOptimizer.wrapLoader");
    }

    @Test
    void latexcraftSoundsRoundTripThroughSoundDefinitionsAdapterAndPreserveStreamingInPotatoMode(
            @TempDir Path tempDir) throws Exception {
        Path assetsDir = Path.of("../latexcraft/src/main/resources/assets/latexcraft").normalize();
        Assumptions.assumeTrue(Files.isDirectory(assetsDir), "latexcraft sibling module not present");
        Path soundsJson = assetsDir.resolve("sounds.json");
        Path soundsDir = assetsDir.resolve("sounds");

        Gson gson = new GsonBuilder()
                .registerTypeAdapter(SoundEventRegistration.class, new SoundEventRegistrationSerializer())
                .create();
        Map<String, SoundEventRegistration> parsed;
        try (var reader = Files.newBufferedReader(soundsJson, StandardCharsets.UTF_8)) {
            parsed = gson.fromJson(reader, new TypeToken<Map<String, SoundEventRegistration>>() {}.getType());
        }
        assertNotNull(parsed);
        assertTrue(parsed.size() >= 133, "Expected >= 133 latexcraft sound events, found " + parsed.size());

        List<SoundDefinitionsDiskCache.CachedRegistration> cachedList = new ArrayList<>(parsed.size());
        int totalSoundRefs = 0;
        int streamingTracks = 0;
        int musicStreamingTracks = 0;

        for (var entry : parsed.entrySet()) {
            Identifier eventId = Identifier.fromNamespaceAndPath("latexcraft", entry.getKey());
            SoundEventRegistration reg = entry.getValue();
            assertNotNull(reg, "Null SoundEventRegistration for " + eventId);

            // Must NEVER return null (which would abort SoundDefinitionsDiskCache for the entire pack).
            SoundDefinitionsDiskCache.CachedRegistration adapted =
                    SoundDefinitionsAdapter.fromRegistration(eventId, reg);
            assertNotNull(adapted, "SoundDefinitionsAdapter.fromRegistration returned null for " + eventId);
            cachedList.add(adapted);

            SoundEventRegistration potatoDirect = SoundDefinitionsAdapter.withoutPreload(reg);
            assertEquals(reg.getSounds().size(), potatoDirect.getSounds().size());

            for (int i = 0; i < reg.getSounds().size(); i++) {
                Sound s = reg.getSounds().get(i);
                Sound ps = potatoDirect.getSounds().get(i);
                totalSoundRefs++;
                assertFalse(s.shouldPreload(), "LatexCraft sound should not set preload=true: " + eventId);
                assertFalse(ps.shouldPreload(), "Potato withoutPreload must keep preload=false: " + eventId);
                assertEquals(s.shouldStream(), ps.shouldStream(),
                        "Potato withoutPreload must preserve stream flag for " + eventId);

                if ("latexcraft".equals(s.getLocation().getNamespace()) && s.getType() == Sound.Type.FILE) {
                    Path ogg = soundsDir.resolve(s.getLocation().getPath() + ".ogg");
                    assertTrue(Files.isRegularFile(ogg), "Missing OGG file referenced by sounds.json: " + ogg);
                    long bytes = Files.size(ogg);
                    if (bytes >= 100_000L) {
                        assertTrue(s.shouldStream(),
                                "Large OGG (" + bytes + " B) must have stream=true to avoid PCM memory spike: " + ogg);
                    }
                    if (s.shouldStream()) {
                        streamingTracks++;
                        if (entry.getKey().startsWith("music_")) {
                            musicStreamingTracks++;
                        }
                    }
                }
            }
        }

        assertTrue(totalSoundRefs >= 146, "Expected >= 146 latexcraft sound refs, found " + totalSoundRefs);
        assertTrue(musicStreamingTracks >= 6, "Expected >= 6 streaming music tracks, found " + musicStreamingTracks);
        assertTrue(streamingTracks >= 9, "Expected >= 9 streaming tracks (music + ambient), found " + streamingTracks);

        // Round-trip through SoundDefinitionsDiskCache and verify Potato Mode replay preserves stream=true.
        PackFingerprint fp = PackFingerprint.computeFromDescriptors(List.of("latexcraft-sounds-audit"));
        SoundDefinitionsDiskCache.save(tempDir, fp, cachedList);
        List<SoundDefinitionsDiskCache.CachedRegistration> reloaded = SoundDefinitionsDiskCache.load(tempDir, fp);
        assertNotNull(reloaded);
        assertEquals(cachedList.size(), reloaded.size());

        int replayedMusicStreams = 0;
        for (SoundDefinitionsDiskCache.CachedRegistration cr : reloaded) {
            SoundEventRegistration replayed = SoundDefinitionsAdapter.toRegistration(cr, true);
            for (Sound s : replayed.getSounds()) {
                assertFalse(s.shouldPreload(), "Potato cache replay must force preload=false: " + cr.eventLocation());
                if (cr.eventLocation().startsWith("latexcraft:music_")) {
                    assertTrue(s.shouldStream(),
                            "Potato cache replay must preserve stream=true for music: " + cr.eventLocation());
                    replayedMusicStreams++;
                }
            }
        }
        assertEquals(musicStreamingTracks, replayedMusicStreams);
    }

    @Test
    void latexcraftTexturesArePotatoSpriteOptimizerCompatibleWithZeroMemorySpikes() throws Exception {
        Path texturesDir = Path.of("../latexcraft/src/main/resources/assets/latexcraft/textures").normalize();
        Assumptions.assumeTrue(Files.isDirectory(texturesDir), "latexcraft sibling module not present");

        List<Path> pngs;
        try (Stream<Path> walk = Files.walk(texturesDir)) {
            pngs = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".png"))
                    .sorted()
                    .toList();
        }
        assertTrue(pngs.size() >= 1380, "Expected >= 1380 latexcraft PNGs, found " + pngs.size());

        // Lightweight ResourceProvider backed by latexcraft's real textures/ tree.
        Resource dummyRes = new Resource(null, () -> InputStream.nullInputStream());
        ResourceProvider provider = id -> {
            if (!"latexcraft".equals(id.getNamespace()) || !id.getPath().startsWith("textures/")) {
                return Optional.empty();
            }
            Path rel = texturesDir.resolve(id.getPath().substring("textures/".length()));
            return Files.isRegularFile(rel) ? Optional.of(dummyRes) : Optional.empty();
        };

        int skippedPbrCount = 0;
        int diffuseAtlasCount = 0;
        int animatedDiffuseCount = 0;
        int downscaledDiffuseCount = 0;
        long rawAtlasBytesNormal = 0L;
        long rawPbrBytesEliminated = 0L;
        long rawAtlasBytesPotato = 0L;
        int fbxCount = 0;

        for (Path png : pngs) {
            String rel = texturesDir.relativize(png).toString().replace('\\', '/');
            int[] dims = readPngDimensions(png);
            int w = dims[0];
            int h = dims[1];
            assertTrue(w > 0 && h > 0, "Invalid PNG dimensions for " + rel);

            if (rel.startsWith("fbx/")) {
                // High-res 1024x1024 FBX textures live outside vanilla atlas dirs and stay dormant without fbxskins.
                fbxCount++;
                continue;
            }
            if (!rel.startsWith("block/") && !rel.startsWith("item/")) {
                continue;
            }

            String spritePath = rel.substring(0, rel.length() - 4);
            Identifier spriteId = Identifier.fromNamespaceAndPath("latexcraft", spritePath);
            boolean isPbrName = spritePath.endsWith("_n") || spritePath.endsWith("_s");
            boolean skipped = PotatoSpriteOptimizer.isPairedLabPbrSprite(spriteId, provider);

            if (isPbrName) {
                assertTrue(skipped, "Paired LabPBR texture must be skipped in Potato Mode: " + rel);
                skippedPbrCount++;
                rawPbrBytesEliminated += (long) w * h * 4L;
                continue;
            }
            assertFalse(skipped, "Diffuse atlas texture must NOT be skipped as LabPBR: " + rel);
            diffuseAtlasCount++;
            rawAtlasBytesNormal += (long) w * h * 4L;

            int frameW = w;
            int frameH = h;
            Path mcmeta = Path.of(png.toString() + ".mcmeta");
            if (Files.isRegularFile(mcmeta)) {
                JsonObject meta = JsonParser.parseString(Files.readString(mcmeta, StandardCharsets.UTF_8))
                        .getAsJsonObject();
                if (meta.has("animation")) {
                    animatedDiffuseCount++;
                    JsonObject anim = meta.getAsJsonObject("animation");
                    int side = Math.min(w, h);
                    frameW = anim.has("width") ? anim.get("width").getAsInt() : side;
                    frameH = anim.has("height") ? anim.get("height").getAsInt() : side;
                    assertTrue(Mth.isMultipleOf(w, frameW) && Mth.isMultipleOf(h, frameH),
                            "Animated sprite dimensions must be exact multiple of frame size: " + rel);
                }
            }

            int[] capped = PotatoSpriteOptimizer.computeCappedSize(
                    frameW, frameH, PotatoSpriteOptimizer.DEFAULT_MAX_SPRITE_SIZE);
            int dstW = capped != null ? capped[0] : frameW;
            int dstH = capped != null ? capped[1] : frameH;
            if (capped != null) {
                downscaledDiffuseCount++;
            }
            assertTrue(dstW >= 1 && dstW <= 32 && dstH >= 1 && dstH <= 32,
                    "Potato sprite cap exceeded 32px for " + rel);
            rawAtlasBytesPotato += (long) dstW * dstH * 4L;
        }

        assertTrue(skippedPbrCount >= 700, "Expected >= 700 skipped LabPBR maps, got " + skippedPbrCount);
        assertTrue(diffuseAtlasCount >= 480, "Expected >= 480 diffuse block/item sprites, got " + diffuseAtlasCount);
        assertTrue(animatedDiffuseCount >= 9, "Expected >= 9 animated diffuse strips, got " + animatedDiffuseCount);
        assertTrue(downscaledDiffuseCount >= 300, "Expected >= 300 downscaled HD diffuse sprites, got " + downscaledDiffuseCount);
        assertTrue(fbxCount >= 39, "Expected >= 39 isolated FBX textures outside atlas dirs, got " + fbxCount);

        double potatoMiB = rawAtlasBytesPotato / (1024.0 * 1024.0);
        double normalTotalMiB = (rawAtlasBytesNormal + rawPbrBytesEliminated) / (1024.0 * 1024.0);
        // LatexCraft Omega expands to 62 biomes / 979 items / 1,342+ block albedos (~6.24 MiB capped at <=32px).
        assertTrue(potatoMiB <= 8.0,
                "LatexCraft Potato Mode block+item atlas footprint too high: " + potatoMiB + " MiB");
        assertTrue(rawAtlasBytesPotato * 5L < (rawAtlasBytesNormal + rawPbrBytesEliminated),
                "Potato Mode should cut LatexCraft block+item raw RGBA by >80% (was " + normalTotalMiB + " MiB -> " + potatoMiB + " MiB)");
    }

    private static int[] readPngDimensions(Path png) throws IOException {
        byte[] header = new byte[24];
        try (InputStream in = Files.newInputStream(png)) {
            int n = in.readNBytes(header, 0, header.length);
            assertEquals(24, n, "Truncated PNG header: " + png);
        }
        assertEquals((byte) 0x89, header[0], "Bad PNG signature: " + png);
        assertEquals((byte) 'P', header[1], "Bad PNG signature: " + png);
        assertEquals((byte) 'N', header[2], "Bad PNG signature: " + png);
        assertEquals((byte) 'G', header[3], "Bad PNG signature: " + png);
        ByteBuffer buf = ByteBuffer.wrap(header, 16, 8);
        return new int[] {buf.getInt(), buf.getInt()};
    }
}
