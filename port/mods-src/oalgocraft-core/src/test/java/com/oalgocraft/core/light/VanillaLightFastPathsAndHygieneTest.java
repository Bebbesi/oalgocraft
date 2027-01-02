package com.oalgocraft.core.light;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertTrue;

import it.unimi.dsi.fastutil.longs.Long2IntOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongArrayList;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.List;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.DataLayerStorageMap;
import net.minecraft.world.level.lighting.LayerLightSectionStorage;
import net.minecraft.world.level.lighting.SkyLightSectionStorage;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodNode;

final class VanillaLightFastPathsAndHygieneTest {

    private static final List<String> LIGHT_MIXINS = List.of(
            "DataLayerStorageMapMixin",
            "BlockDataLayerStorageMapMixin",
            "SkyDataLayerStorageMapMixin",
            "LayerLightSectionStorageMixin",
            "SkyLightSectionStorageMixin"
    );

    // Annotations with RetentionPolicy.CLASS in SpongeMixin / MixinExtras (legitimately RuntimeInvisible).
    private static final Set<String> CLASS_RETENTION_ANNOTATIONS = Set.of(
            "Lorg/spongepowered/asm/mixin/Mixin;",
            "Lcom/llamalad7/mixinextras/sugar/Local;"
    );

    @Test
    void markAffectedSectionsMatchesVanillaAroundAndAtBlockPosAcrossAll4096PositionsPositiveAndNegative() {
        int[][] sectionOrigins = {
                {0, 0, 0},
                {-1, -1, -1},
                {-100, -4, 77},
                {1024, 19, -512}
        };

        for (int[] origin : sectionOrigins) {
            int baseX = origin[0] << 4;
            int baseY = origin[1] << 4;
            int baseZ = origin[2] << 4;
            for (int dx = 0; dx < 16; dx++) {
                for (int dy = 0; dy < 16; dy++) {
                    for (int dz = 0; dz < 16; dz++) {
                        int x = baseX + dx;
                        int y = baseY + dy;
                        int z = baseZ + dz;
                        long packedBlock = BlockPos.asLong(x, y, z);
                        long sectionPos = SectionPos.blockToSection(packedBlock);

                        LongArrayList vanillaOrder = new LongArrayList();
                        SectionPos.aroundAndAtBlockPos(packedBlock, vanillaOrder::add);

                        LongOpenHashSet vanillaSet = new LongOpenHashSet(vanillaOrder);
                        LongOpenHashSet fastSet = new LongOpenHashSet();
                        VanillaLightFastPaths.markAffectedSections(
                                x, y, z, x & 15, y & 15, z & 15, sectionPos, fastSet);

                        assertEquals(vanillaSet, fastSet,
                                "Affected sections mismatch at (" + x + "," + y + "," + z + ")");
                        if (dx > 0 && dx < 15 && dy > 0 && dy < 15 && dz > 0 && dz < 15) {
                            assertEquals(1, fastSet.size());
                            assertTrue(fastSet.contains(sectionPos));
                        }
                    }
                }
            }
        }
    }

    @Test
    void getVisibleSkyLightValueMatchesVanillaForDirectHitClimbTopOutAndAbsentColumn() {
        int cx = -3;
        int cz = 7;
        long col = SectionPos.getZeroNode(cx, cz);

        Long2ObjectOpenHashMap<DataLayer> backing = new Long2ObjectOpenHashMap<>();
        // Populate section y=0 and section y=3, leaving y=1 and y=2 null (empty air sections).
        DataLayer sec0 = new DataLayer(0);
        sec0.set(5, 9, 11, 6);
        DataLayer sec3 = new DataLayer(0);
        sec3.set(5, 0, 11, 13); // bottom slice sampled when climbing up from y=1 or y=2
        sec3.set(5, 4, 11, 10);

        backing.put(SectionPos.asLong(cx, 0, cz), sec0);
        backing.put(SectionPos.asLong(cx, 3, cz), sec3);

        Long2IntOpenHashMap topBacking = new Long2IntOpenHashMap();
        int lowestY = -4;
        topBacking.defaultReturnValue(lowestY);
        topBacking.put(col, 4); // topY = maxSectionY + 1 = 4

        ShardedDataLayerMap cowMap = ShardedDataLayerMap.fromMap(backing);
        ShardedTopSectionsMap cowTop = ShardedTopSectionsMap.fromMap(topBacking);

        int bx = (cx << 4) + 5;
        int bz = (cz << 4) + 11;

        // 1. Direct hit in section 0 at relY=9 -> 6
        assertEquals(6, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, 9, bz), null, cowMap, cowTop, lowestY));

        // 2. Direct hit in section 3 at relY=4 -> 10
        assertEquals(10, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, (3 << 4) + 4, bz), null, cowMap, cowTop, lowestY));

        // 3. Climb from missing section 1 (relY=12) up to section 3 -> samples flat bottom slice (relY=0) = 13!
        assertEquals(13, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, (1 << 4) + 12, bz), null, cowMap, cowTop, lowestY));

        // 4. Climb from missing section -2 up to section 0 -> samples flat bottom slice of sec0 (relY=0) = 0!
        assertEquals(0, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, (-2 << 4) + 7, bz), null, cowMap, cowTop, lowestY));

        // 5. At or above topY (section 4) -> full skylight 15
        assertEquals(15, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, (4 << 4) + 1, bz), null, cowMap, cowTop, lowestY));

        // 6. Absent column -> topY == currentLowestY -> full skylight 15
        assertEquals(15, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(1000, 10, -1000), null, cowMap, cowTop, lowestY));

        // 7. Missing top section under topY=5 (top-out during climb) -> 15
        topBacking.put(col, 5);
        ShardedTopSectionsMap cowTopHigher = ShardedTopSectionsMap.fromMap(topBacking);
        assertEquals(15, VanillaLightFastPaths.getVisibleSkyLightValue(
                BlockPos.asLong(bx, (4 << 4) + 2, bz), null, cowMap, cowTopHigher, lowestY));
    }

    @Test
    void killSwitchesRespectMasterAndGranularSystemProperties() {
        String prevMaster = System.getProperty(VanillaLightOptConfig.PROP_MASTER);
        String prevSwap = System.getProperty(VanillaLightOptConfig.PROP_SWAP_COW);
        String prevSet = System.getProperty(VanillaLightOptConfig.PROP_FAST_SET_STORED_LEVEL);
        try {
            System.clearProperty(VanillaLightOptConfig.PROP_MASTER);
            System.clearProperty(VanillaLightOptConfig.PROP_SWAP_COW);
            System.clearProperty(VanillaLightOptConfig.PROP_FAST_SET_STORED_LEVEL);
            VanillaLightOptConfig.refreshFromSystemProperties();
            assertTrue(VanillaLightOptConfig.isSwapCowEnabled());
            assertTrue(VanillaLightOptConfig.isFastSetStoredLevelEnabled());

            System.setProperty(VanillaLightOptConfig.PROP_SWAP_COW, "false");
            VanillaLightOptConfig.refreshFromSystemProperties();
            assertFalse(VanillaLightOptConfig.isSwapCowEnabled());
            assertTrue(VanillaLightOptConfig.isFastSetStoredLevelEnabled());

            System.setProperty(VanillaLightOptConfig.PROP_SWAP_COW, "true");
            System.setProperty(VanillaLightOptConfig.PROP_FAST_SET_STORED_LEVEL, "0");
            VanillaLightOptConfig.refreshFromSystemProperties();
            assertTrue(VanillaLightOptConfig.isSwapCowEnabled());
            assertFalse(VanillaLightOptConfig.isFastSetStoredLevelEnabled());

            System.clearProperty(VanillaLightOptConfig.PROP_FAST_SET_STORED_LEVEL);
            System.setProperty(VanillaLightOptConfig.PROP_MASTER, "false");
            VanillaLightOptConfig.refreshFromSystemProperties();
            assertFalse(VanillaLightOptConfig.isSwapCowEnabled());
            assertFalse(VanillaLightOptConfig.isFastSetStoredLevelEnabled());
        } finally {
            restoreProp(VanillaLightOptConfig.PROP_MASTER, prevMaster);
            restoreProp(VanillaLightOptConfig.PROP_SWAP_COW, prevSwap);
            restoreProp(VanillaLightOptConfig.PROP_FAST_SET_STORED_LEVEL, prevSet);
            VanillaLightOptConfig.refreshFromSystemProperties();
        }
    }

    @Test
    void mc26_4LightingTargetClassesFieldsAndMethodsMatchExactDescriptors() throws Exception {
        // DataLayerStorageMap
        Field backingMap = DataLayerStorageMap.class.getDeclaredField("map");
        assertSame(Long2ObjectOpenHashMap.class, backingMap.getType());
        assertSame(DataLayer.class, DataLayerStorageMap.class.getDeclaredMethod("getLayer", long.class).getReturnType());
        assertSame(boolean.class, DataLayerStorageMap.class.getDeclaredMethod("hasLayer", long.class).getReturnType());
        assertSame(DataLayerStorageMap.class, DataLayerStorageMap.class.getDeclaredMethod("copy").getReturnType());

        // BlockDataLayerStorageMap (protected static final inner class)
        Class<?> blockMapClass = Class.forName(
                "net.minecraft.world.level.lighting.BlockLightSectionStorage$BlockDataLayerStorageMap");
        assertNotNull(blockMapClass.getDeclaredConstructor(Long2ObjectOpenHashMap.class));
        assertSame(blockMapClass, blockMapClass.getDeclaredMethod("copy").getReturnType());

        // SkyDataLayerStorageMap (protected static final inner class)
        Class<?> skyMapClass = Class.forName(
                "net.minecraft.world.level.lighting.SkyLightSectionStorage$SkyDataLayerStorageMap");
        assertNotNull(skyMapClass.getDeclaredConstructor(
                Long2ObjectOpenHashMap.class, Long2IntOpenHashMap.class, int.class));
        assertSame(int.class, skyMapClass.getDeclaredField("currentLowestY").getType());
        assertSame(Long2IntOpenHashMap.class, skyMapClass.getDeclaredField("topSections").getType());
        assertSame(skyMapClass, skyMapClass.getDeclaredMethod("copy").getReturnType());

        // LayerLightSectionStorage
        assertNotNull(LayerLightSectionStorage.class.getDeclaredConstructor(
                LightLayer.class, LightChunkGetter.class, DataLayerStorageMap.class));
        Method swap = LayerLightSectionStorage.class.getDeclaredMethod("swapSectionMap");
        assertSame(void.class, swap.getReturnType());
        Method setStored = LayerLightSectionStorage.class.getDeclaredMethod("setStoredLevel", long.class, int.class);
        assertSame(void.class, setStored.getReturnType());
        Method getLayer = LayerLightSectionStorage.class.getDeclaredMethod("getDataLayer", long.class, boolean.class);
        assertSame(DataLayer.class, getLayer.getReturnType());

        // SkyLightSectionStorage
        assertNotNull(SkyLightSectionStorage.class.getDeclaredConstructor(LightChunkGetter.class));
        assertSame(void.class, SkyLightSectionStorage.class.getDeclaredMethod("onNodeAdded", long.class).getReturnType());
        assertSame(void.class, SkyLightSectionStorage.class.getDeclaredMethod("onNodeRemoved", long.class).getReturnType());
        assertSame(int.class, SkyLightSectionStorage.class
                .getDeclaredMethod("getLightValue", long.class, boolean.class).getReturnType());

        // Verify zero-reflection subclass factories recognize real MC 26.4 map instances at runtime.
        Object realBlockMap = blockMapClass.getDeclaredConstructor(Long2ObjectOpenHashMap.class)
                .newInstance(new Long2ObjectOpenHashMap<>());
        Object realSkyMap = skyMapClass.getDeclaredConstructor(
                        Long2ObjectOpenHashMap.class, Long2IntOpenHashMap.class, int.class)
                .newInstance(new Long2ObjectOpenHashMap<>(), new Long2IntOpenHashMap(), Integer.MAX_VALUE);
        assertTrue(BlockLightStorageFactory.isBlockMap(realBlockMap));
        assertFalse(BlockLightStorageFactory.isBlockMap(realSkyMap));
        assertFalse(BlockLightStorageFactory.isBlockMap(null));
        assertTrue(SkyLightStorageFactory.isSkyMap(realSkyMap));
        assertFalse(SkyLightStorageFactory.isSkyMap(realBlockMap));
        assertFalse(SkyLightStorageFactory.isSkyMap(null));
    }

    @Test
    void lightMixinsHave100PercentRvaMembersZeroCancellableInjectAndJdk25SafeConstructors() throws Exception {
        for (String mixinName : LIGHT_MIXINS) {
            String path = "/com/oalgocraft/core/mixin/light/" + mixinName + ".class";
            byte[] bytes;
            try (InputStream in = VanillaLightFastPathsAndHygieneTest.class.getResourceAsStream(path)) {
                assertNotNull(in, path + " must be compiled and present on test classpath");
                bytes = in.readAllBytes();
            }
            ClassNode node = new ClassNode();
            new ClassReader(bytes).accept(node, 0);

            // 1. Class-level @Mixin must be present (RetentionPolicy.CLASS -> invisibleAnnotations).
            assertHasAnnotation(mixinName, node.invisibleAnnotations, "Lorg/spongepowered/asm/mixin/Mixin;");
            assertNoUnexpectedInvisibleMixinAnnotations(mixinName + " (class)", node.invisibleAnnotations);

            // 2. ALL field-level Mixin annotations (@Shadow, @Final, @Unique) must be in RuntimeVisibleAnnotations.
            for (FieldNode f : node.fields) {
                assertNoUnexpectedInvisibleMixinAnnotations(mixinName + "." + f.name, f.invisibleAnnotations);
            }

            // 3. ALL method/injector annotations (@Inject, @WrapMethod, @WrapOperation, @At) must be in
            //    RuntimeVisibleAnnotations; NO cancellable @Inject (zero CallbackInfo allocation);
            //    NO <clinit>, NO PUTFIELD in <init>, and NO trailing LineNumberNode before RETURN in <init>.
            MethodNode ctor = null;
            int visibleInjectorCount = 0;
            for (MethodNode m : node.methods) {
                assertFalse("<clinit>".equals(m.name), mixinName + " must not define <clinit>");
                assertNoUnexpectedInvisibleMixinAnnotations(mixinName + "." + m.name, m.invisibleAnnotations);
                if (m.invisibleParameterAnnotations != null) {
                    for (int p = 0; p < m.invisibleParameterAnnotations.length; p++) {
                        assertNoUnexpectedInvisibleMixinAnnotations(
                                mixinName + "." + m.name + " param#" + p, m.invisibleParameterAnnotations[p]);
                    }
                }
                if (m.visibleAnnotations != null) {
                    for (AnnotationNode ann : m.visibleAnnotations) {
                        if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(ann.desc)
                                || "Lcom/llamalad7/mixinextras/injector/wrapmethod/WrapMethod;".equals(ann.desc)
                                || "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(ann.desc)) {
                            visibleInjectorCount++;
                        }
                        if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(ann.desc) && ann.values != null) {
                            for (int i = 0; i < ann.values.size(); i += 2) {
                                if ("cancellable".equals(ann.values.get(i))) {
                                    assertFalse(Boolean.TRUE.equals(ann.values.get(i + 1)),
                                            mixinName + "." + m.name + " must not use cancellable @Inject");
                                }
                            }
                        }
                    }
                }
                if ("<init>".equals(m.name)) {
                    ctor = m;
                }
            }
            assertTrue(visibleInjectorCount > 0, mixinName + " must have >=1 visible injector annotation");
            assertNotNull(ctor, mixinName + " must have <init>");

            AbstractInsnNode lastReal = null;
            for (AbstractInsnNode insn = ctor.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                assertFalse(insn.getOpcode() == Opcodes.PUTFIELD,
                        mixinName + ".<init> must not inline-initialize instance fields");
                if (insn.getOpcode() >= 0) {
                    lastReal = insn;
                }
            }
            assertNotNull(lastReal);
            assertEquals(Opcodes.RETURN, lastReal.getOpcode());
            for (AbstractInsnNode prev = lastReal.getPrevious(); prev != null && prev.getOpcode() < 0; prev = prev.getPrevious()) {
                assertFalse(prev instanceof LineNumberNode,
                        mixinName + ": trailing LineNumberNode before RETURN breaks JDK 25 SpongeMixin Constructor.getRange()");
            }
        }
    }

    private static void assertNoUnexpectedInvisibleMixinAnnotations(String where, List<AnnotationNode> invisible) {
        if (invisible == null) {
            return;
        }
        for (AnnotationNode ann : invisible) {
            boolean isMixinOrExtras = ann.desc.startsWith("Lorg/spongepowered/asm/mixin/")
                    || ann.desc.startsWith("Lcom/llamalad7/mixinextras/");
            if (isMixinOrExtras && !CLASS_RETENTION_ANNOTATIONS.contains(ann.desc)) {
                throw new AssertionError(where + " has invisible member/injector annotation: " + ann.desc);
            }
        }
    }

    private static void assertHasAnnotation(String where, List<AnnotationNode> annotations, String desc) {
        assertNotNull(annotations, where + " missing expected annotations list");
        for (AnnotationNode ann : annotations) {
            if (desc.equals(ann.desc)) {
                return;
            }
        }
        throw new AssertionError(where + " missing annotation " + desc);
    }

    private static void restoreProp(String key, String prev) {
        if (prev == null) {
            System.clearProperty(key);
        } else {
            System.setProperty(key, prev);
        }
    }
}
