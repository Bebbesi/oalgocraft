package com.oalgocraft.core.client.perf;

import static org.junit.jupiter.api.Assertions.*;

import it.unimi.dsi.fastutil.objects.Object2IntMap;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ForkJoinPool;
import java.util.function.Predicate;
import net.minecraft.client.color.block.BlockColors;
import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.block.dispatch.multipart.MultiPartModel;
import net.minecraft.client.renderer.texture.SpriteLoader;
import net.minecraft.client.resources.model.ClientItemInfoLoader;
import net.minecraft.client.resources.model.ModelBaker;
import net.minecraft.client.resources.model.ModelManager;
import net.minecraft.client.resources.model.ResolvableModel;
import net.minecraft.util.thread.ParallelMapTransform;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.RenderShape;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BooleanProperty;
import net.minecraft.world.level.block.state.properties.IntegerProperty;
import net.minecraft.world.level.block.state.properties.Property;
import org.junit.jupiter.api.Test;

class ClientBootAndAtlasOptimizationsTest {

    @Test
    void multiPartVisualKeyMatchesExactSemanticsUpTo64Selectors() {
        Object modelA = new Object();
        Object modelB = new Object();

        List<Predicate<Integer>> preds = new ArrayList<>();
        for (int i = 0; i < 64; i++) {
            final int bit = i;
            preds.add(v -> ((v >>> (bit % 31)) & 1) == 1 && (bit == 0 || bit == 31 || bit == 63));
        }

        Object k1 = MultiPartVisualKey.computeFromPredicates(modelA, preds, 1);
        Object k2 = MultiPartVisualKey.computeFromPredicates(modelA, preds, 1);
        Object kDiffState = MultiPartVisualKey.computeFromPredicates(modelA, preds, 0);
        Object kDiffModel = MultiPartVisualKey.computeFromPredicates(modelB, preds, 1);

        assertInstanceOf(MultiPartVisualKey.BitmaskKey.class, k1);
        assertEquals(k1, k2);
        assertEquals(k1.hashCode(), k2.hashCode());
        assertNotEquals(k1, kDiffState);
        assertNotEquals(k1, kDiffModel);

        // Verify bit 63 (sign bit of long) is preserved distinctly from bit 0.
        Object kBit0 = MultiPartVisualKey.compute(modelA, 64, i -> i == 0);
        Object kBit63 = MultiPartVisualKey.compute(modelA, 64, i -> i == 63);
        Object kBit0And63 = MultiPartVisualKey.compute(modelA, 64, i -> i == 0 || i == 63);
        assertNotEquals(kBit0, kBit63);
        assertNotEquals(kBit0, kBit0And63);
        assertNotEquals(kBit63, kBit0And63);
        assertEquals(1L, ((MultiPartVisualKey.BitmaskKey) kBit0).mask());
        assertEquals(Long.MIN_VALUE, ((MultiPartVisualKey.BitmaskKey) kBit63).mask());
    }

    @Test
    void multiPartVisualKeyFallsBackCleanlyAbove64Selectors() {
        Object modelA = new Object();
        Object modelB = new Object();

        Object k1 = MultiPartVisualKey.compute(modelA, 96, i -> i == 0 || i == 64 || i == 95);
        Object k2 = MultiPartVisualKey.compute(modelA, 96, i -> i == 0 || i == 64 || i == 95);
        Object kDiff = MultiPartVisualKey.compute(modelA, 96, i -> i == 0 || i == 65 || i == 95);
        Object kDiffModel = MultiPartVisualKey.compute(modelB, 96, i -> i == 0 || i == 64 || i == 95);

        assertInstanceOf(MultiPartVisualKey.WideBitSetKey.class, k1);
        assertEquals(k1, k2);
        assertEquals(k1.hashCode(), k2.hashCode());
        assertNotEquals(k1, kDiff);
        assertNotEquals(k1, kDiffModel);
    }

    @Test
    void modelGroupCollectorShardCountAndHashMixAreWellFormed() {
        for (int workers = 1; workers <= 64; workers++) {
            int shards = ModelGroupCollectorFast.computeShardCount(workers);
            assertTrue(shards >= 4 && shards <= 32, "shards out of range: " + shards);
            assertEquals(0, shards & (shards - 1), "shards must be power of two: " + shards);
        }
        // Verify distinct sequential ints spread across shards.
        int[] buckets = new int[16];
        for (int i = 0; i < 4096; i++) {
            buckets[ModelGroupCollectorFast.mixHash(i) & 15]++;
        }
        for (int b : buckets) {
            assertTrue(b > 150, "poor hash distribution across shard bucket: " + b);
        }
    }

    @Test
    void modelGroupCollectorParallelMatchesSequentialExactlyAcrossAllEdgeCases() {
        BooleanProperty propA = BooleanProperty.create("prop_a");
        IntegerProperty propB = IntegerProperty.create("prop_b", 0, 7);

        // Use real vanilla MC 26.4 blocks (registry is already frozen in test harness):
        // - STONE & OAK_PLANKS: unmodified MODEL render shape
        // - AIR: overridden getRenderShape -> RenderShape.INVISIBLE (group 0)
        // - GRASS_BLOCK & OAK_LEAVES: registered with 1 and 2 coloring properties
        Block plainBlock1 = Blocks.STONE;
        Block plainBlock2 = Blocks.OAK_PLANKS;
        Block singleColoredBlock = Blocks.GRASS_BLOCK;
        Block multiColoredBlock = Blocks.OAK_LEAVES;
        Block invisibleBlock = Blocks.AIR;
        assertEquals(RenderShape.INVISIBLE, invisibleBlock.defaultBlockState().getRenderShape());

        BlockColors colors = new BlockColors();
        colors.register(List.of(tintSource(Set.of(propA))), singleColoredBlock);
        colors.register(List.of(tintSource(Set.of(propA, propB))), multiColoredBlock);

        Property<?>[] twoProps = new Property<?>[] {propA, propB};
        Map<BlockState, BlockStateModel.UnbakedRoot> models = new IdentityHashMap<>(22_000);
        List<BlockState> allStates = new ArrayList<>(20_000);

        Object sharedCrossBlockKey = "shared_cross_block";
        Object[] groupKeys = new Object[256];
        for (int i = 0; i < groupKeys.length; i++) {
            groupKeys[i] = "grp_" + i;
        }

        // Build 20,000 states exercising:
        // - unmodified MODEL blocks (cross-block shared groups, singletons, null visualEqualityGroup)
        // - single coloring property (SingleColoredGroupKey)
        // - dual coloring properties (ColoredGroupKey)
        // - overridden getRenderShape returning RenderShape.INVISIBLE (group 0)
        for (int i = 0; i < 20_000; i++) {
            boolean a = (i & 1) == 0;
            int b = (i >>> 1) & 7;
            Comparable<?>[] vals = new Comparable<?>[] {a, b};
            Block block;
            Object eqKey;
            int kind = i % 10;
            if (kind == 0) {
                block = invisibleBlock;
                eqKey = groupKeys[i % 16];
            } else if (kind == 1) {
                block = singleColoredBlock;
                eqKey = groupKeys[i % 32];
            } else if (kind == 2) {
                block = multiColoredBlock;
                eqKey = groupKeys[i % 16];
            } else if (kind == 3) {
                block = plainBlock1;
                eqKey = sharedCrossBlockKey;
            } else if (kind == 4) {
                block = plainBlock2;
                eqKey = sharedCrossBlockKey;
            } else if (kind == 5 && i < 200) {
                // Explicitly test null visualEqualityGroup key so INVISIBLE_SENTINEL never collides.
                block = plainBlock1;
                eqKey = null;
            } else if (kind == 6) {
                // Unique singleton states -> must remain absent (-1).
                block = plainBlock2;
                eqKey = "singleton_" + i;
            } else {
                block = (i % 2 == 0) ? plainBlock1 : plainBlock2;
                eqKey = groupKeys[i % 128];
            }
            BlockState state = new BlockState(block, twoProps, vals);
            allStates.add(state);
            models.put(state, fixedRoot(eqKey));
        }

        Object2IntMap<BlockState> seq = ModelGroupCollectorFast.buildSequential(colors, models, models.size());
        Object2IntMap<BlockState> par = ModelGroupCollectorFast.buildParallel(colors, models, models.size(), 8);

        assertEquals(-1, seq.defaultReturnValue());
        assertEquals(-1, par.defaultReturnValue());
        assertEquals(seq.size(), par.size(), "Result map sizes must match exactly");

        // Verify 1-to-1 bijection of group IDs and exact parity for invisible (0) & singleton (-1) states.
        Map<Integer, Integer> seqToPar = new HashMap<>();
        Map<Integer, Integer> parToSeq = new HashMap<>();
        int invisibleCount = 0;
        int singletonCount = 0;
        int groupedCount = 0;
        for (BlockState state : allStates) {
            int sId = seq.getInt(state);
            int pId = par.getInt(state);
            if (sId <= 0) {
                assertEquals(sId, pId, "Mismatch on special group ID (0=invisible, -1=singleton)");
                if (sId == 0) {
                    invisibleCount++;
                } else {
                    singletonCount++;
                }
            } else {
                assertTrue(pId > 0, "Parallel missed grouped state");
                Integer mappedPar = seqToPar.putIfAbsent(sId, pId);
                if (mappedPar != null) {
                    assertEquals(mappedPar.intValue(), pId, "Non-bijective group mapping seq->par");
                }
                Integer mappedSeq = parToSeq.putIfAbsent(pId, sId);
                if (mappedSeq != null) {
                    assertEquals(mappedSeq.intValue(), sId, "Non-bijective group mapping par->seq");
                }
                groupedCount++;
            }
        }
        assertEquals(2000, invisibleCount, "Expected exactly 2000 invisible BARRIER states");
        assertEquals(2000, singletonCount, "Expected exactly 2000 singleton states");
        assertEquals(16_000, groupedCount, "Expected exactly 16000 grouped states (incl. null visualEqualityGroup)");
    }

    private static BlockTintSource tintSource(Set<Property<?>> props) {
        return new BlockTintSource() {
            @Override
            public int color(BlockState state) {
                return -1;
            }

            @Override
            public Set<Property<?>> relevantProperties() {
                return props;
            }
        };
    }

    private static BlockStateModel.UnbakedRoot fixedRoot(Object key) {
        return new BlockStateModel.UnbakedRoot() {
            @Override
            public BlockStateModel bake(BlockState state, ModelBaker baker) {
                return null;
            }

            @Override
            public Object visualEqualityGroup(BlockState state) {
                return key;
            }

            @Override
            public void resolveDependencies(ResolvableModel.Resolver resolver) {}
        };
    }

    @Test
    void clientReloadBatchedRunPreservesOrderAndFiltersNulls() {
        List<Integer> inputs = new ArrayList<>();
        for (int i = 0; i < 2000; i++) {
            inputs.add(i);
        }
        List<String> out = ClientReloadPerfHelper.runBatchedNonNull(
                        inputs,
                        i -> (i % 4 == 0) ? null : ("sprite_" + i),
                        ForkJoinPool.commonPool())
                .join();
        assertEquals(1500, out.size());
        int cursor = 0;
        for (int i = 0; i < 2000; i++) {
            if (i % 4 != 0) {
                assertEquals("sprite_" + i, out.get(cursor++));
            }
        }
    }

    @Test
    void clientReloadBuildBlockStateDispatchReusesIdentityMapAndLogsMissing() {
        Object s1 = new Object();
        Object s2 = new Object();
        Object sMissing = new Object();
        Object m1 = new Object();
        Object m2 = new Object();
        Object mMissing = new Object();

        // Case 1: IdentityHashMap input is reused in-place (zero duplicate copy) and missing state is inserted + logged.
        IdentityHashMap<Object, Object> identityInput = new IdentityHashMap<>();
        identityInput.put(s1, m1);
        identityInput.put(s2, m2);
        List<Object> logged = new ArrayList<>();
        Map<Object, Object> dispatch = ClientReloadPerfHelper.buildBlockStateDispatch(
                identityInput, mMissing, List.of(List.of(s1, s2), List.of(sMissing)), logged::add);
        assertSame(identityInput, dispatch);
        assertSame(m1, dispatch.get(s1));
        assertSame(m2, dispatch.get(s2));
        assertSame(mMissing, dispatch.get(sMissing));
        assertEquals(List.of(sMissing), logged);

        // Case 2: HashMap input is promoted to IdentityHashMap and missing state is inserted into BOTH maps.
        HashMap<Object, Object> hashInput = new HashMap<>();
        hashInput.put(s1, m1);
        List<Object> logged2 = new ArrayList<>();
        Map<Object, Object> dispatch2 = ClientReloadPerfHelper.buildBlockStateDispatch(
                hashInput, mMissing, List.of(List.of(s1, sMissing)), logged2::add);
        assertInstanceOf(IdentityHashMap.class, dispatch2);
        assertSame(m1, dispatch2.get(s1));
        assertSame(mMissing, dispatch2.get(sMissing));
        assertSame(mMissing, hashInput.get(sMissing));
        assertEquals(List.of(sMissing), logged2);
    }

    @Test
    void parallelMapTransformPreservesIdentityHashMapTypeWhenInputIsIdentityHashMap() {
        IdentityHashMap<Object, Integer> identityIn = new IdentityHashMap<>();
        List<Object> keys = new ArrayList<>(500);
        for (int i = 0; i < 500; i++) {
            Object k = new Object();
            keys.add(k);
            identityIn.put(k, i);
        }
        Map<Object, String> out = ParallelMapTransform.schedule(
                        identityIn,
                        (k, v) -> (v % 5 == 0) ? null : ("m_" + v),
                        8,
                        ForkJoinPool.commonPool())
                .join();
        assertInstanceOf(IdentityHashMap.class, out);
        assertEquals(400, out.size());
        for (int i = 0; i < 500; i++) {
            if (i % 5 == 0) {
                assertFalse(out.containsKey(keys.get(i)));
            } else {
                assertEquals("m_" + i, out.get(keys.get(i)));
            }
        }
    }

    @Test
    void atlasEffectivePaddingMatchesClientSpriteLoaderBlocksZeroAniso() {
        // blocks.png with atlas_padding=true and mip>0 MUST force effective aniso=0 (padding = 1 << mip)
        // even when user enables 16x anisotropic filtering (anisotropyBit=4).
        assertEquals(0, ClientReloadPerfHelper.computeEffectiveAtlasAnisotropyBit(
                "minecraft:textures/atlas/blocks.png", 2, 4, true));
        assertEquals(4, ClientReloadPerfHelper.computeEffectiveAtlasPadding(
                "minecraft:textures/atlas/blocks.png", 2, 4, true));
        // blocks.png with mip=0 and atlas_padding=true -> padding=0 (Potato Mode).
        assertEquals(0, ClientReloadPerfHelper.computeEffectiveAtlasPadding(
                "minecraft:textures/atlas/blocks.png", 0, 4, true));
        // When atlas_padding=false, vanilla anisotropy padding is preserved.
        assertEquals(4, ClientReloadPerfHelper.computeEffectiveAtlasAnisotropyBit(
                "minecraft:textures/atlas/blocks.png", 2, 4, false));
        assertEquals(32, ClientReloadPerfHelper.computeEffectiveAtlasPadding(
                "minecraft:textures/atlas/blocks.png", 2, 4, false));
        // Non-blocks atlases preserve user anisotropyBit.
        assertEquals(4, ClientReloadPerfHelper.computeEffectiveAtlasAnisotropyBit(
                "minecraft:textures/atlas/items.png", 2, 4, true));
        assertEquals(32, ClientReloadPerfHelper.computeEffectiveAtlasPadding(
                "minecraft:textures/atlas/items.png", 2, 4, true));
    }

    @Test
    void verifyNewMixinTargetMethodsAndFieldsExistInMc264() throws Exception {
        // MultiPartUnbakedVisualGroupMixin targets
        Field selectorsField = MultiPartModel.Unbaked.class.getDeclaredField("selectors");
        assertNotNull(selectorsField);
        Method veg = MultiPartModel.Unbaked.class.getDeclaredMethod(
                "visualEqualityGroup", net.minecraft.world.level.block.state.BlockState.class);
        assertEquals(Object.class, veg.getReturnType());

        // ModelManagerDedupCleanupMixin target
        Method dispatch = ModelManager.class.getDeclaredMethod(
                "createBlockStateToModelDispatch", Map.class, BlockStateModel.class);
        assertEquals(Map.class, dispatch.getReturnType());
        assertNotNull(ModelManager.class.getDeclaredField("LOGGER"));

        // SpriteLoaderMixin target
        Method runSuppliers = SpriteLoader.class.getDeclaredMethod(
                "runSpriteSuppliers",
                net.minecraft.client.renderer.texture.atlas.SpriteResourceLoader.class,
                List.class,
                java.util.concurrent.Executor.class);
        assertNotNull(runSuppliers);

        // ClientItemInfoLoaderMixin target
        Method sched1 = ClientItemInfoLoader.class.getDeclaredMethod(
                "lambda$scheduleLoad$1",
                net.minecraft.core.RegistryAccess.Frozen.class,
                java.util.concurrent.Executor.class,
                Map.class);
        assertNotNull(sched1);
        assertNotNull(ClientItemInfoLoader.class.getDeclaredField("LOGGER"));
        assertNotNull(ClientItemInfoLoader.class.getDeclaredField("LISTER"));
    }
}
