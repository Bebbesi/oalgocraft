package com.oalgocraft.core.client.perf;

import static org.junit.jupiter.api.Assertions.*;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.ModelManager;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.client.resources.model.geometry.QuadCollection;
import net.minecraft.client.resources.sounds.Sound;
import net.minecraft.client.sounds.SoundBufferLibrary;
import net.minecraft.client.sounds.SoundEngine;
import net.minecraft.core.Direction;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceProvider;
import net.minecraft.util.valueproviders.ConstantFloat;
import net.minecraft.world.level.block.AirBlock;
import net.minecraft.world.level.block.BarrierBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.StairBlock;
import org.joml.Vector3f;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class ClientPerfOptimizationsTest {
    @AfterEach
    void tearDown() {
        ModelDedupPools.clearAfterModelReload();
        AudioStreamPolicy.clearCache();
    }

    @Test
    void modelDedupPoolsCanonicalizesVectorsQuadsCollectionsAndClearsCleanly() {
        ModelDedupPools.clearAfterModelReload();

        Vector3f scratch0 = new Vector3f(0.0f, 0.0f, 0.0f);
        Vector3f scratch1 = new Vector3f(0.0f, 1.0f, 0.0f);
        Vector3f scratch2 = new Vector3f(1.0f, 1.0f, 0.0f);
        Vector3f scratch3 = new Vector3f(1.0f, 0.0f, 0.0f);

        BakedQuad.MaterialInfo mat = new BakedQuad.MaterialInfo(
                null, null, null, null, null, -1, null, 0, true);
        BakedQuad q1 = ModelDedupPools.internQuad(
                new BakedQuad(scratch0, scratch1, scratch2, scratch3, 1L, 2L, 3L, 4L, Direction.NORTH, mat));

        // Mutating the caller's scratch vector must NOT corrupt the canonical BakedQuad.
        scratch0.set(99.0f, 99.0f, 99.0f);
        assertEquals(0.0f, q1.position0().x(), 0.0001f);

        QuadCollection raw1 = new QuadCollection.Builder().addCulledFace(Direction.NORTH, q1).build();
        QuadCollection c1 = ModelDedupPools.internQuadCollection(
                raw1, List.of(), raw1.getQuads(Direction.NORTH), List.of(), List.of(), List.of(), List.of(), List.of());

        // Build an identical second QuadCollection with freshly allocated vectors and MaterialInfo.
        BakedQuad.MaterialInfo mat2 = new BakedQuad.MaterialInfo(
                null, null, null, null, null, -1, null, 0, true);
        BakedQuad q2 = ModelDedupPools.internQuad(new BakedQuad(
                new Vector3f(0.0f, 0.0f, 0.0f),
                new Vector3f(0.0f, 1.0f, 0.0f),
                new Vector3f(1.0f, 1.0f, 0.0f),
                new Vector3f(1.0f, 0.0f, 0.0f),
                1L,
                2L,
                3L,
                4L,
                Direction.NORTH,
                mat2));
        QuadCollection raw2 = new QuadCollection.Builder().addCulledFace(Direction.NORTH, q2).build();
        QuadCollection c2 = ModelDedupPools.internQuadCollection(
                raw2, List.of(), raw2.getQuads(Direction.NORTH), List.of(), List.of(), List.of(), List.of(), List.of());

        assertSame(q1, q2, "Identical BakedQuads should be canonicalized to the same instance");
        assertSame(q1.position0(), q2.position0(), "Identical Vector3fc vertices should be interned");
        assertSame(q1.materialInfo(), q2.materialInfo(), "Identical MaterialInfo records should be interned");
        assertSame(c1, c2, "Identical QuadCollections should be canonicalized to the same instance");

        // Distinct quad must stay distinct.
        BakedQuad qDiff = ModelDedupPools.internQuad(new BakedQuad(
                new Vector3f(0.0f, 0.0f, 0.0f),
                new Vector3f(0.0f, 0.5f, 0.0f),
                new Vector3f(1.0f, 0.5f, 0.0f),
                new Vector3f(1.0f, 0.0f, 0.0f),
                1L,
                2L,
                3L,
                4L,
                Direction.NORTH,
                mat2));
        QuadCollection rawDiff = new QuadCollection.Builder().addCulledFace(Direction.NORTH, qDiff).build();
        QuadCollection cDiff = ModelDedupPools.internQuadCollection(
                rawDiff,
                List.of(),
                rawDiff.getQuads(Direction.NORTH),
                List.of(),
                List.of(),
                List.of(),
                List.of(),
                List.of());
        assertNotSame(q1, qDiff);
        assertNotSame(c1, cDiff);

        // MultiPart list dedup (empty + non-empty with zero-alloc probe reuse)
        List<BlockStateModel> listA = ModelDedupPools.internMultiPartModels(List.of());
        assertTrue(listA.isEmpty());
        BlockStateModel dummy1 = dummyModel("m1");
        BlockStateModel dummy2 = dummyModel("m2");
        List<BlockStateModel> mp1 = ModelDedupPools.internMultiPartModels(new ArrayList<>(List.of(dummy1, dummy2)));
        List<BlockStateModel> mp2 = ModelDedupPools.internMultiPartModels(new ArrayList<>(List.of(dummy1, dummy2)));
        List<BlockStateModel> mpDiff = ModelDedupPools.internMultiPartModels(new ArrayList<>(List.of(dummy2, dummy1)));
        assertSame(mp1, mp2, "Identical MultiPart model lists must be canonicalized to the same instance");
        assertNotSame(mp1, mpDiff, "Differently ordered MultiPart model lists must remain distinct");
        assertTrue(ModelDedupPools.totalPoolEntries() > 0);

        ModelDedupPools.clearAfterModelReload();
        assertEquals(0, ModelDedupPools.totalPoolEntries());
    }

    @Test
    void modelGroupCollectorFastDetectsRenderShapeOverrides() {
        Map<Class<?>, Boolean> cache = new IdentityHashMap<>();
        assertTrue(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(Block.class, cache));
        assertTrue(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(StairBlock.class, cache));
        assertFalse(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(AirBlock.class, cache));
        assertFalse(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(BarrierBlock.class, cache));
        // Second lookup hits class cache.
        assertTrue(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(Block.class, cache));
        assertFalse(ModelGroupCollectorFast.isUnmodifiedModelRenderShape(AirBlock.class, cache));
    }

    private static BlockStateModel dummyModel(String tag) {
        return (BlockStateModel) Proxy.newProxyInstance(
                BlockStateModel.class.getClassLoader(),
                new Class<?>[] {BlockStateModel.class},
                (proxy, method, args) -> switch (method.getName()) {
                    case "hashCode" -> System.identityHashCode(proxy);
                    case "equals" -> proxy == args[0];
                    case "toString" -> "DummyBlockStateModel[" + tag + "]";
                    default -> null;
                });
    }

    @Test
    void audioStreamPolicyPromotesLargeOggsAndCachesDecision() {
        AudioStreamPolicy.clearCache();

        Identifier smallId = Identifier.fromNamespaceAndPath("testmod", "sfx/click");
        Identifier bigId = Identifier.fromNamespaceAndPath("cataclysm", "music_disc/ignis_theme");
        Sound smallSound = new Sound(
                smallId, ConstantFloat.of(1.0f), ConstantFloat.of(1.0f), 1, Sound.Type.FILE, false, false, 16);
        Sound bigSound = new Sound(
                bigId, ConstantFloat.of(1.0f), ConstantFloat.of(1.0f), 1, Sound.Type.FILE, false, false, 16);
        Sound alreadyStreamed = new Sound(
                smallId, ConstantFloat.of(1.0f), ConstantFloat.of(1.0f), 1, Sound.Type.FILE, true, false, 16);

        byte[] smallBytes = new byte[16 * 1024];
        byte[] bigBytes = new byte[300 * 1024];
        AtomicInteger openCalls = new AtomicInteger();

        ResourceProvider provider = id -> {
            if (id.equals(smallSound.getPath())) {
                return Optional.of(new Resource(null, () -> {
                    openCalls.incrementAndGet();
                    return new ByteArrayInputStream(smallBytes);
                }));
            }
            if (id.equals(bigSound.getPath())) {
                return Optional.of(new Resource(null, () -> {
                    openCalls.incrementAndGet();
                    return new ByteArrayInputStream(bigBytes);
                }));
            }
            return Optional.empty();
        };

        assertFalse(AudioStreamPolicy.shouldForceStream(smallSound, provider));
        assertTrue(AudioStreamPolicy.shouldForceStream(bigSound, provider));
        assertTrue(AudioStreamPolicy.shouldForceStream(alreadyStreamed, provider));
        assertEquals(2, openCalls.get(), "Should probe each unstreamed sound exactly once");

        // Second lookup must hit cache with zero I/O.
        assertFalse(AudioStreamPolicy.shouldForceStream(smallSound, provider));
        assertTrue(AudioStreamPolicy.shouldForceStream(bigSound, provider));
        assertEquals(2, openCalls.get());
        assertEquals(1, AudioStreamPolicy.promotedCount());
        assertEquals(2, AudioStreamPolicy.cacheSize());

        AudioStreamPolicy.clearCache();
        assertEquals(0, AudioStreamPolicy.cacheSize());
    }

    @Test
    void clientPerfMixinsAreClientOnlyAndTargetsMatchMc26_4() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            Set<String> common = toSet(root.getAsJsonArray("mixins"));
            Set<String> client = toSet(root.getAsJsonArray("client"));

            List<String> expectedClient = List.of(
                    "client.ModelManagerDedupCleanupMixin",
                    "client.MultiPartSharedStateMixin",
                    "client.QuadCollectionAccessor",
                    "client.QuadCollectionBuilderMixin",
                    "client.SoundBufferLibraryAccessor",
                    "client.SoundEngineAutoStreamMixin");
            for (String m : expectedClient) {
                assertTrue(client.contains(m), "Missing client mixin: " + m);
                assertFalse(common.contains(m), "Client mixin must not be in common list: " + m);
            }
        }

        // Verify exact MC 26.4 target classes & methods exist.
        assertNotNull(QuadCollection.Builder.class.getDeclaredMethod("addCulledFace", Direction.class, BakedQuad.class));
        assertNotNull(QuadCollection.Builder.class.getDeclaredMethod("addUnculledFace", BakedQuad.class));
        assertNotNull(QuadCollection.Builder.class.getDeclaredMethod("build"));
        assertNotNull(Class.forName(
                "net.minecraft.client.renderer.block.dispatch.multipart.MultiPartModel$SharedBakedState"));
        assertNotNull(ModelManager.class.getDeclaredMethod(
                "apply", Class.forName("net.minecraft.client.resources.model.ModelManager$ReloadState")));
        assertNotNull(SoundBufferLibrary.class.getDeclaredField("resourceManager"));
        assertNotNull(SoundEngine.class.getDeclaredMethod("requestPreload", Sound.class));
        assertNotNull(SoundEngine.class.getDeclaredMethod("reload"));
    }

    private static Set<String> toSet(JsonArray arr) {
        Set<String> out = new HashSet<>();
        arr.forEach(e -> out.add(e.getAsString()));
        return out;
    }
}
