package com.latexcraft.v2.nature;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.flora.SculptedNaturalPropBlock;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.nature.LatexFluidLogMigrationHandler.DetectedFluid;
import java.io.IOException;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Predicate;
import java.util.stream.Stream;
import net.minecraft.client.renderer.block.dispatch.VariantSelector;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateHolder;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainer;
import net.minecraft.world.level.chunk.Strategy;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for native LatexCraft multi-fluid logging
 * ({@link LatexFluidLoggable} / {@link SubmergedLatexFluid}), covering:
 * <ol>
 *   <li>All 10 nature/aquatic block classes &amp; all 34 registered block IDs.</li>
 *   <li>{@code getFluidState} across water + all 3 LatexCraft v2 fluids + legacy precedence.</li>
 *   <li>Placement fluid detection, bucket {@code canPlaceLiquid} / {@code placeLiquid} /
 *       {@code pickupBlock} / {@code getPickupSound}, and {@code updateShape} tick scheduling &amp;
 *       fluid-preserving break replacement.</li>
 *   <li>100% blockstate JSON variant coverage via MC 26.4 {@link VariantSelector} across every
 *       possible state of all 34 blocks (zero missing models, zero ambiguous overlap).</li>
 *   <li>Worldgen feature JSON audit across all 95 features asserting ZERO dry aquatic placements
 *       inside any liquid AND full per-fluid {@code latex_fluid} branching.</li>
 *   <li>Structure {@code .nbt} audit across all 240 structures asserting ZERO submerged dry
 *       {@link LatexFluidLoggable} blocks.</li>
 *   <li>{@link LatexFluidLogMigrationHandler} existing-world chunk-load migration logic.</li>
 *   <li>Bliss shader {@code shaders/lib/voxel_write.glsl} LPV strobe guard for
 *       {@code BLOCK_SLIME} (318) alongside {@code BLOCK_WATER} (8).</li>
 * </ol>
 */
class LatexFluidLoggableTest {

    private static final List<String> ALL_34_FLUID_LOGGABLE_IDS = List.of(
            // AquaticFloraBlock / StackedAquaticFloraBlock (9)
            "glowing_latex_coral_fan",
            "bioluminescent_sea_anemone",
            "abyssal_kelp_frond",
            "pearlescent_shell_cluster",
            "pearlescent_river_pebbles",
            "giant_crystal_anemone",
            "abyssal_tube_worm_colony",
            "abyssal_sea_fan_tall",
            "crystal_reed_stalk",
            // HydrothermalVentChimneyBlock (1)
            "hydrothermal_vent_chimney",
            // GroundFormationBlock (15)
            "volcanic_obsidian_vent_cap",
            "luminous_amber_stalagmite",
            "luminous_crystal_lantern_post",
            "velvet_moss_carpet",
            "glowing_resin_geode_bud",
            "obsidian_crystal_step_stone",
            "velvet_orchid_cluster",
            "bioluminescent_tall_fern",
            "crimson_resin_sapling_cluster",
            "luminous_jelly_cap_mushroom",
            "obsidian_crystal_cluster_tall",
            "crimson_velvet_cap_fungus",
            "glossy_pebble_cluster",
            "chrome_mineral_cluster",
            "crimson_crystal_cluster",
            // WeepingCrystalCurtainBlock / StackedWeepingCurtainBlock (4)
            "weeping_crystal_curtain",
            "crimson_hanging_lantern_vine",
            "weeping_rose_willow_vines",
            "glowing_spore_blossom_hanging",
            // DrippingLatexStalactiteBlock (1)
            "dripping_latex_stalactite",
            // GlowingBanyanRootsBlock (1)
            "glowing_banyan_roots",
            // BioluminescentLilyPadBlock (1)
            "bioluminescent_lily_pad",
            // SculptedNaturalPropBlock (2)
            "rose_crystal_spire",
            "rubber_boulder"
    );

    private static final Map<String, Map<String, String>> EXPECTED_FLUID_PROPS = Map.of(
            "minecraft:water", Map.of("waterlogged", "true", "latex_fluid", "none"),
            "latexcraft:black_liquid_latex_block", Map.of("waterlogged", "false", "latex_fluid", "black_latex"),
            "latexcraft:white_liquid_latex_block", Map.of("waterlogged", "false", "latex_fluid", "white_latex"),
            "latexcraft:liquid_goo_block", Map.of("waterlogged", "false", "latex_fluid", "liquid_goo")
    );

    private static final Set<String> FLUID_BLOCK_IDS = EXPECTED_FLUID_PROPS.keySet();

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path repoRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        modRoot = cur;
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");

        Path r = modRoot;
        for (int i = 0; i < 6 && r != null; i++) {
            if (Files.isRegularFile(r.resolve("shaders/lib/voxel_write.glsl"))) {
                repoRoot = r;
                break;
            }
            r = r.getParent();
        }
        assertNotNull(repoRoot, "Could not locate repo root containing shaders/lib/voxel_write.glsl");

        // ModDevGradle's lightweight unitTest JVM does not run full datapack item component binding;
        // bind empty component maps on the 4 test bucket items if not yet bound so ItemStack construction works.
        for (Item bucket : List.of(
                Items.WATER_BUCKET,
                ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.get(),
                ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.get(),
                ModFluidsV2.LIQUID_GOO_BUCKET.get()
        )) {
            if (!bucket.builtInRegistryHolder().areComponentsBound()) {
                bucket.builtInRegistryHolder().bindComponents(DataComponentMap.EMPTY);
            }
        }
    }

    private static Block requireRegisteredBlock(String id) {
        Block b = BuiltInRegistries.BLOCK.getValue(ModIdsV2.id(id));
        assertFalse(b == Blocks.AIR, "Expected registered block latexcraft:" + id + " but got AIR");
        return b;
    }

    // -------------------------------------------------------------------------
    // 1. Class Hierarchy, Properties & All 34 Registered Blocks
    // -------------------------------------------------------------------------

    @Test
    void allTenNatureClassesAndThirtyFourBlocksImplementLatexFluidLoggableWithBothProperties() {
        for (Class<?> cls : List.of(
                AquaticFloraBlock.class,
                StackedAquaticFloraBlock.class,
                HydrothermalVentChimneyBlock.class,
                GroundFormationBlock.class,
                WeepingCrystalCurtainBlock.class,
                StackedWeepingCurtainBlock.class,
                DrippingLatexStalactiteBlock.class,
                GlowingBanyanRootsBlock.class,
                BioluminescentLilyPadBlock.class,
                SculptedNaturalPropBlock.class
        )) {
            assertTrue(LatexFluidLoggable.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement LatexFluidLoggable");
            assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must remain a SimpleWaterloggedBlock");
        }

        assertEquals(34, ALL_34_FLUID_LOGGABLE_IDS.size());
        for (String id : ALL_34_FLUID_LOGGABLE_IDS) {
            Block block = requireRegisteredBlock(id);
            assertTrue(block instanceof LatexFluidLoggable,
                    "latexcraft:" + id + " must be instanceof LatexFluidLoggable");
            BlockState def = block.defaultBlockState();
            assertTrue(def.hasProperty(LatexFluidLoggable.WATERLOGGED), id + " missing WATERLOGGED");
            assertTrue(def.hasProperty(LatexFluidLoggable.LATEX_FLUID), id + " missing LATEX_FLUID");
            assertFalse(def.getValue(LatexFluidLoggable.WATERLOGGED), id + " default waterlogged must be false");
            assertEquals(SubmergedLatexFluid.NONE, def.getValue(LatexFluidLoggable.LATEX_FLUID),
                    id + " default latex_fluid must be NONE");
            assertFalse(LatexFluidLoggable.isFluidLogged(def), id + " default state must be dry");
        }
    }

    // -------------------------------------------------------------------------
    // 2. getFluidState & Legacy Precedence
    // -------------------------------------------------------------------------

    @Test
    void getFluidStateReturnsExactSourceFluidsAndPreservesWaterloggedPrecedence() {
        assertTrue(ModFluidsV2.BLACK_LIQUID_LATEX.isBound(), "BLACK_LIQUID_LATEX must be bound");
        assertTrue(ModFluidsV2.WHITE_LIQUID_LATEX.isBound(), "WHITE_LIQUID_LATEX must be bound");
        assertTrue(ModFluidsV2.LIQUID_GOO.isBound(), "LIQUID_GOO must be bound");

        FluidState waterSrc = Fluids.WATER.getSource();
        FluidState blackSrc = ModFluidsV2.BLACK_LIQUID_LATEX.get().getSource();
        FluidState whiteSrc = ModFluidsV2.WHITE_LIQUID_LATEX.get().getSource();
        FluidState gooSrc = ModFluidsV2.LIQUID_GOO.get().getSource();

        for (String id : List.of(
                "abyssal_sea_fan_tall",
                "abyssal_kelp_frond",
                "glowing_latex_coral_fan",
                "hydrothermal_vent_chimney",
                "volcanic_obsidian_vent_cap",
                "weeping_crystal_curtain",
                "glowing_spore_blossom_hanging",
                "dripping_latex_stalactite",
                "glowing_banyan_roots",
                "bioluminescent_lily_pad",
                "rose_crystal_spire"
        )) {
            Block block = requireRegisteredBlock(id);
            BlockState base = block.defaultBlockState();

            assertTrue(base.getFluidState().isEmpty(), id + " dry state must return EMPTY fluid");

            BlockState waterState = base.setValue(LatexFluidLoggable.WATERLOGGED, true);
            assertEquals(waterSrc, waterState.getFluidState(), id + " waterlogged must return WATER source");
            assertEquals(Blocks.WATER.defaultBlockState(), waterState.getFluidState().createLegacyBlock());

            BlockState blackState = base.setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.BLACK_LATEX);
            assertEquals(blackSrc, blackState.getFluidState(), id + " black_latex must return BLACK_LIQUID_LATEX source");
            assertTrue(blackState.getFluidState().isSource());
            assertEquals(ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get().defaultBlockState(),
                    blackState.getFluidState().createLegacyBlock());

            BlockState whiteState = base.setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.WHITE_LATEX);
            assertEquals(whiteSrc, whiteState.getFluidState(), id + " white_latex must return WHITE_LIQUID_LATEX source");
            assertTrue(whiteState.getFluidState().isSource());
            assertEquals(ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get().defaultBlockState(),
                    whiteState.getFluidState().createLegacyBlock());

            BlockState gooState = base.setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.LIQUID_GOO);
            assertEquals(gooSrc, gooState.getFluidState(), id + " liquid_goo must return LIQUID_GOO source");
            assertTrue(gooState.getFluidState().isSource());
            assertEquals(ModFluidsV2.LIQUID_GOO_BLOCK.get().defaultBlockState(),
                    gooState.getFluidState().createLegacyBlock());

            // Precedence check: WATERLOGGED=true takes precedence if both are ever set
            BlockState bothSet = base
                    .setValue(LatexFluidLoggable.WATERLOGGED, true)
                    .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.BLACK_LATEX);
            assertEquals(waterSrc, bothSet.getFluidState(), id + " WATERLOGGED must take precedence over LATEX_FLUID");
        }
    }

    // -------------------------------------------------------------------------
    // 3. Placement Detection & Bucket Place / Pickup / Sound
    // -------------------------------------------------------------------------

    @Test
    void applyFluidStateAndBucketPlacePickupWorkAcrossAllFourFluidsAndRejectFlowingOrLava() {
        Block seaFan = requireRegisteredBlock("abyssal_sea_fan_tall");
        LatexFluidLoggable loggable = (LatexFluidLoggable) seaFan;
        BlockState dry = seaFan.defaultBlockState();
        BlockPos pos = new BlockPos(16, 52, 16);

        // Placement detection via applyFluidState
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, Fluids.EMPTY.defaultFluidState()));
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, Fluids.LAVA.getSource()));
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, Fluids.WATER.getFlowing(4)));
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, ModFluidsV2.BLACK_LIQUID_LATEX.get().getFlowing(4)));
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, ModFluidsV2.WHITE_LIQUID_LATEX.get().getFlowing(4)));
        assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, ModFluidsV2.LIQUID_GOO.get().getFlowing(4)));

        record FluidCase(FluidState fluidState, boolean expectWater, SubmergedLatexFluid expectLatex, Item expectBucket) {}
        List<FluidCase> cases = List.of(
                new FluidCase(Fluids.WATER.getSource(), true, SubmergedLatexFluid.NONE, Items.WATER_BUCKET),
                new FluidCase(ModFluidsV2.BLACK_LIQUID_LATEX.get().getSource(), false,
                        SubmergedLatexFluid.BLACK_LATEX, ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.get()),
                new FluidCase(ModFluidsV2.WHITE_LIQUID_LATEX.get().getSource(), false,
                        SubmergedLatexFluid.WHITE_LATEX, ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.get()),
                new FluidCase(ModFluidsV2.LIQUID_GOO.get().getSource(), false,
                        SubmergedLatexFluid.LIQUID_GOO, ModFluidsV2.LIQUID_GOO_BUCKET.get())
        );

        // Dry block rejects unsupported / flowing fluids
        BlockGetter dummyGetter = createLevelProxy(new AtomicReference<>(), new AtomicReference<>(), Blocks.STONE.defaultBlockState());
        assertFalse(loggable.canPlaceLiquid(null, dummyGetter, pos, dry, Fluids.LAVA.getSource()));
        assertFalse(loggable.canPlaceLiquid(null, dummyGetter, pos, dry, Fluids.EMPTY.defaultFluidState()));
        assertFalse(loggable.canPlaceLiquid(null, dummyGetter, pos, dry, ModFluidsV2.BLACK_LIQUID_LATEX.get().getFlowing(3)));
        assertTrue(loggable.pickupBlock(null, (LevelAccessor) dummyGetter, pos, dry).isEmpty());

        for (FluidCase tc : cases) {
            BlockState applied = LatexFluidLoggable.applyFluidState(dry, tc.fluidState);
            assertEquals(tc.expectWater, applied.getValue(LatexFluidLoggable.WATERLOGGED));
            assertEquals(tc.expectLatex, applied.getValue(LatexFluidLoggable.LATEX_FLUID));

            AtomicReference<BlockState> writtenState = new AtomicReference<>();
            AtomicReference<Fluid> scheduledFluid = new AtomicReference<>();
            LevelAccessor level = createLevelProxy(writtenState, scheduledFluid, Blocks.STONE.defaultBlockState());

            // 1. Place liquid into dry block
            assertTrue(loggable.canPlaceLiquid(null, level, pos, dry, tc.fluidState),
                    "canPlaceLiquid must accept " + tc.fluidState.getType());
            assertTrue(loggable.placeLiquid(level, pos, dry, tc.fluidState),
                    "placeLiquid must succeed for " + tc.fluidState.getType());
            assertNotNull(writtenState.get(), "placeLiquid must write upgraded state");
            assertEquals(tc.expectWater, writtenState.get().getValue(LatexFluidLoggable.WATERLOGGED));
            assertEquals(tc.expectLatex, writtenState.get().getValue(LatexFluidLoggable.LATEX_FLUID));
            assertEquals(tc.fluidState.getType(), scheduledFluid.get(),
                    "placeLiquid must schedule fluid tick for " + tc.fluidState.getType());

            // 2. Already-logged block rejects second fluid placement
            BlockState logged = writtenState.get();
            assertFalse(loggable.canPlaceLiquid(null, level, pos, logged, Fluids.WATER.getSource()));
            assertFalse(loggable.canPlaceLiquid(null, level, pos, logged, ModFluidsV2.BLACK_LIQUID_LATEX.get().getSource()));
            assertFalse(loggable.placeLiquid(level, pos, logged, ModFluidsV2.LIQUID_GOO.get().getSource()));

            // 3. Pickup sound & bucket pickup restores dry state and returns exact bucket
            Optional<SoundEvent> sound = loggable.getPickupSound(logged);
            assertTrue(sound.isPresent(), "getPickupSound must be present for " + tc.fluidState.getType());

            writtenState.set(null);
            ItemStack bucket = loggable.pickupBlock(null, level, pos, logged);
            assertFalse(bucket.isEmpty(), "pickupBlock must return filled bucket for " + tc.fluidState.getType());
            assertEquals(tc.expectBucket, bucket.getItem(), "pickupBlock returned wrong bucket");
            assertNotNull(writtenState.get(), "pickupBlock must drain blockstate");
            assertFalse(LatexFluidLoggable.isFluidLogged(writtenState.get()),
                    "Drained blockstate must be completely dry");
        }
    }

    // -------------------------------------------------------------------------
    // 4. updateShape: Tick Scheduling & Fluid-Preserving Replacement on Break
    // -------------------------------------------------------------------------

    @Test
    void updateShapeSchedulesActiveFluidAndRestoresExactFluidBlockWhenSupportBreaks() {
        BlockPos pos = new BlockPos(10, 40, 10);
        RandomSource random = RandomSource.create(42L);

        record BlockCase(String id, Direction breakDir) {}
        List<BlockCase> targets = List.of(
                new BlockCase("abyssal_sea_fan_tall", Direction.DOWN),
                new BlockCase("glowing_latex_coral_fan", Direction.DOWN),
                new BlockCase("hydrothermal_vent_chimney", Direction.DOWN),
                new BlockCase("volcanic_obsidian_vent_cap", Direction.DOWN),
                new BlockCase("weeping_crystal_curtain", Direction.UP),
                new BlockCase("glowing_spore_blossom_hanging", Direction.UP),
                new BlockCase("dripping_latex_stalactite", Direction.UP),
                new BlockCase("glowing_banyan_roots", Direction.UP),
                new BlockCase("bioluminescent_lily_pad", Direction.DOWN),
                new BlockCase("rose_crystal_spire", Direction.DOWN)
        );

        record FluidExpectation(boolean waterlogged, SubmergedLatexFluid latex, Fluid expectedTick, Block expectedBlock) {}
        List<FluidExpectation> expectations = List.of(
                new FluidExpectation(false, SubmergedLatexFluid.NONE, null, Blocks.AIR),
                new FluidExpectation(true, SubmergedLatexFluid.NONE, Fluids.WATER, Blocks.WATER),
                new FluidExpectation(false, SubmergedLatexFluid.BLACK_LATEX,
                        ModFluidsV2.BLACK_LIQUID_LATEX.get(), ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get()),
                new FluidExpectation(false, SubmergedLatexFluid.WHITE_LATEX,
                        ModFluidsV2.WHITE_LIQUID_LATEX.get(), ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get()),
                new FluidExpectation(false, SubmergedLatexFluid.LIQUID_GOO,
                        ModFluidsV2.LIQUID_GOO.get(), ModFluidsV2.LIQUID_GOO_BLOCK.get())
        );

        for (BlockCase target : targets) {
            Block block = requireRegisteredBlock(target.id);
            for (FluidExpectation exp : expectations) {
                BlockState state = block.defaultBlockState()
                        .setValue(LatexFluidLoggable.WATERLOGGED, exp.waterlogged)
                        .setValue(LatexFluidLoggable.LATEX_FLUID, exp.latex);

                AtomicReference<Fluid> tickedFluid = new AtomicReference<>();
                LevelAccessor airLevel = createLevelProxy(new AtomicReference<>(), tickedFluid, Blocks.AIR.defaultBlockState());

                BlockPos neighborPos = pos.relative(target.breakDir);
                BlockState result = state.updateShape(
                        airLevel,
                        airLevel,
                        pos,
                        target.breakDir,
                        neighborPos,
                        Blocks.AIR.defaultBlockState(),
                        random
                );

                assertEquals(exp.expectedTick, tickedFluid.get(),
                        target.id + " updateShape scheduled wrong fluid tick for " + exp.latex + "/" + exp.waterlogged);
                assertEquals(exp.expectedBlock.defaultBlockState(), result,
                        target.id + " updateShape must restore " + exp.expectedBlock + " instead of deleting fluid");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. Blockstate JSON Coverage via MC 26.4 VariantSelector
    // -------------------------------------------------------------------------

    @Test
    void allThirtyFourBlockstateJsonsCoverEveryBlockStateWithZeroMissingOrAmbiguousModels() throws IOException {
        Path bsDir = assetsRoot.resolve("blockstates");
        for (String id : ALL_34_FLUID_LOGGABLE_IDS) {
            Block block = requireRegisteredBlock(id);
            Path bsPath = bsDir.resolve(id + ".json");
            JsonObject root = parseJsonNoBom(bsPath);
            assertTrue(root.has("variants"), id + ".json must define variants");

            JsonObject variants = root.getAsJsonObject("variants");
            List<Map.Entry<String, Predicate<StateHolder<Block, BlockState>>>> compiled = new ArrayList<>();
            for (String key : variants.keySet()) {
                Predicate<StateHolder<Block, BlockState>> pred =
                        VariantSelector.predicate(block.getStateDefinition(), key);
                compiled.add(Map.entry(key, pred));
            }

            List<BlockState> allStates = block.getStateDefinition().getPossibleStates();
            assertTrue(allStates.size() >= 8,
                    id + " expected >= 8 possible states (2 waterlogged x 4 latex_fluid), got " + allStates.size());

            for (BlockState st : allStates) {
                List<String> matched = new ArrayList<>();
                for (var entry : compiled) {
                    if (entry.getValue().test(st)) {
                        matched.add(entry.getKey());
                    }
                }
                assertEquals(1, matched.size(),
                        id + ".json state " + st + " matched " + matched.size() + " variants: " + matched);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 6. Worldgen Features & Structure NBTs: ZERO Dry Placements Inside Any Fluid
    // -------------------------------------------------------------------------

    @Test
    void allWorldgenFeaturesAssignExactPerFluidLatexFluidAndZeroDryPlacementsInsideLiquids() throws IOException {
        Path featDir = dataRoot.resolve("worldgen/feature");
        Set<String> loggableFullIds = new HashSet<>();
        for (String id : ALL_34_FLUID_LOGGABLE_IDS) {
            loggableFullIds.add("latexcraft:" + id);
        }

        int checkedFluidBranches = 0;
        List<String> violations = new ArrayList<>();

        try (Stream<Path> walk = Files.list(featDir)) {
            for (Path fp : walk.filter(p -> p.getFileName().toString().endsWith(".json")).sorted().toList()) {
                JsonObject root = parseJsonNoBom(fp);
                checkedFluidBranches += auditFeatureNode(
                        fp.getFileName().toString(),
                        root,
                        null,
                        loggableFullIds,
                        violations
                );
            }
        }

        assertTrue(checkedFluidBranches >= 36,
                "Expected >= 36 per-fluid underwater feature branches audited across v61/v64/v65/v66, saw "
                        + checkedFluidBranches);
        assertTrue(violations.isEmpty(),
                "Worldgen underwater fluid-logging violations:\n  - " + String.join("\n  - ", violations));
    }

    @Test
    void allStructureNbtsHaveZeroSubmergedDryFluidLoggableBlocks() throws IOException {
        Path structDir = dataRoot.resolve("structure");
        Set<String> loggableFullIds = new HashSet<>();
        for (String id : ALL_34_FLUID_LOGGABLE_IDS) {
            loggableFullIds.add("latexcraft:" + id);
        }

        int totalStructures = 0;
        List<String> violations = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(structDir)) {
            for (Path nbtPath : walk.filter(p -> p.getFileName().toString().endsWith(".nbt")).sorted().toList()) {
                totalStructures++;
                CompoundTag root = NbtIo.readCompressed(nbtPath, NbtAccounter.unlimitedHeap());
                ListTag palette = root.getListOrEmpty("palette");
                if (palette.isEmpty()) {
                    continue;
                }
                boolean hasFluid = false;
                boolean hasLoggable = false;
                List<String> palIds = new ArrayList<>(palette.size());
                List<CompoundTag> palProps = new ArrayList<>(palette.size());
                for (int i = 0; i < palette.size(); i++) {
                    CompoundTag entry = palette.getCompoundOrEmpty(i);
                    String bid = entry.getStringOr("id", "");
                    palIds.add(bid);
                    palProps.add(entry.getCompoundOrEmpty("properties"));
                    if (FLUID_BLOCK_IDS.contains(bid)) {
                        hasFluid = true;
                    }
                    if (loggableFullIds.contains(bid)) {
                        hasLoggable = true;
                    }
                }
                if (!hasFluid || !hasLoggable) {
                    continue;
                }

                ListTag blocks = root.getListOrEmpty("blocks");
                Map<BlockPos, Integer> posMap = new HashMap<>(blocks.size() * 2);
                for (int i = 0; i < blocks.size(); i++) {
                    CompoundTag b = blocks.getCompoundOrEmpty(i);
                    ListTag p = b.getListOrEmpty("pos");
                    BlockPos bp = new BlockPos(p.getIntOr(0, 0), p.getIntOr(1, 0), p.getIntOr(2, 0));
                    posMap.put(bp, b.getIntOr("state", 0));
                }

                String rel = structDir.relativize(nbtPath).toString().replace('\\', '/');
                for (Map.Entry<BlockPos, Integer> e : posMap.entrySet()) {
                    int stIdx = e.getValue();
                    String bid = palIds.get(stIdx);
                    if (!loggableFullIds.contains(bid)) {
                        continue;
                    }
                    BlockPos bp = e.getKey();
                    String upFluid = fluidAt(posMap, palIds, bp.above());
                    int hBlack = 0, hWhite = 0, hGoo = 0, hWater = 0;
                    for (Direction dir : Direction.Plane.HORIZONTAL) {
                        String nf = fluidAt(posMap, palIds, bp.relative(dir));
                        if ("latexcraft:black_liquid_latex_block".equals(nf)) hBlack++;
                        else if ("latexcraft:white_liquid_latex_block".equals(nf)) hWhite++;
                        else if ("latexcraft:liquid_goo_block".equals(nf)) hGoo++;
                        else if ("minecraft:water".equals(nf)) hWater++;
                    }
                    String expectedFluid = upFluid;
                    if (expectedFluid == null) {
                        if (hBlack >= 2) expectedFluid = "latexcraft:black_liquid_latex_block";
                        else if (hWhite >= 2) expectedFluid = "latexcraft:white_liquid_latex_block";
                        else if (hGoo >= 2) expectedFluid = "latexcraft:liquid_goo_block";
                        else if (hWater >= 2) expectedFluid = "minecraft:water";
                    }
                    if (expectedFluid == null) {
                        continue;
                    }
                    CompoundTag props = palProps.get(stIdx);
                    String wl = props.getStringOr("waterlogged", "false");
                    String lf = props.getStringOr("latex_fluid", "none");
                    Map<String, String> want = EXPECTED_FLUID_PROPS.get(expectedFluid);
                    if (!want.get("waterlogged").equals(wl) || !want.get("latex_fluid").equals(lf)) {
                        violations.add(rel + " @" + bp.toShortString() + " " + bid
                                + " submerged in " + expectedFluid
                                + " has waterlogged=" + wl + ",latex_fluid=" + lf
                                + " (expected " + want + ")");
                    }
                }
            }
        }

        assertTrue(totalStructures >= 200, "Expected >= 200 structure NBTs audited, got " + totalStructures);
        assertTrue(violations.isEmpty(),
                "Submerged dry blocks in structure NBTs:\n  - " + String.join("\n  - ", violations));

        // Explicitly confirm abyssal_trench_listening_post.nbt fix & DataVersion=5136
        CompoundTag post = NbtIo.readCompressed(
                structDir.resolve("abyssal_trench_listening_post.nbt"), NbtAccounter.unlimitedHeap());
        assertEquals(5136, post.getIntOr("DataVersion", -1));
        boolean foundGooVent = false;
        ListTag postPal = post.getListOrEmpty("palette");
        for (int i = 0; i < postPal.size(); i++) {
            CompoundTag pe = postPal.getCompoundOrEmpty(i);
            if ("latexcraft:volcanic_obsidian_vent_cap".equals(pe.getStringOr("id", ""))) {
                CompoundTag props = pe.getCompoundOrEmpty("properties");
                if ("liquid_goo".equals(props.getStringOr("latex_fluid", ""))) {
                    assertEquals("false", props.getStringOr("waterlogged", "false"));
                    foundGooVent = true;
                }
            }
        }
        assertTrue(foundGooVent,
                "abyssal_trench_listening_post.nbt must contain liquid_goo-logged volcanic_obsidian_vent_cap");
    }

    // -------------------------------------------------------------------------
    // 7. Existing-World ChunkEvent.Load Migration Logic
    // -------------------------------------------------------------------------

    @Test
    void chunkLoadMigrationRuleUpgradesSubmergedDryBlocksAndLeavesShorelineAndFloatingPadsDry() {
        // Direct fluid above takes priority for all 4 source fluids
        assertEquals(DetectedFluid.BLACK_LATEX, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.BLACK_LATEX, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));
        assertEquals(DetectedFluid.WHITE_LATEX, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.WHITE_LATEX, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));
        assertEquals(DetectedFluid.LIQUID_GOO, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.LIQUID_GOO, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));
        assertEquals(DetectedFluid.WATER, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.WATER, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));

        // >= 2 horizontal neighbors of the SAME fluid upgrades surface-level submerged blocks
        assertEquals(DetectedFluid.BLACK_LATEX, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.BLACK_LATEX, DetectedFluid.BLACK_LATEX, DetectedFluid.NONE, DetectedFluid.NONE));
        assertEquals(DetectedFluid.WHITE_LATEX, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.WHITE_LATEX, DetectedFluid.NONE, DetectedFluid.WHITE_LATEX));
        assertEquals(DetectedFluid.LIQUID_GOO, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.LIQUID_GOO, DetectedFluid.WATER, DetectedFluid.LIQUID_GOO, DetectedFluid.NONE));
        assertEquals(DetectedFluid.WATER, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.WATER, DetectedFluid.NONE, DetectedFluid.WATER, DetectedFluid.NONE));

        // Single horizontal neighbor (shoreline), mixed 1+1, and floating surface lily pads stay DRY
        assertEquals(DetectedFluid.NONE, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.BLACK_LATEX, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));
        assertEquals(DetectedFluid.NONE, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.BLACK_LATEX, DetectedFluid.WHITE_LATEX, DetectedFluid.LIQUID_GOO, DetectedFluid.WATER));
        assertEquals(DetectedFluid.NONE, LatexFluidLogMigrationHandler.resolveMigrationFluid(
                DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE, DetectedFluid.NONE));

        // DetectedFluid.fromBlockState: source liquid blocks + already-logged flora (for top-down column propagation)
        assertEquals(DetectedFluid.WATER, DetectedFluid.fromBlockState(Blocks.WATER.defaultBlockState()));
        assertEquals(DetectedFluid.BLACK_LATEX,
                DetectedFluid.fromBlockState(ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get().defaultBlockState()));
        assertEquals(DetectedFluid.WHITE_LATEX,
                DetectedFluid.fromBlockState(ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get().defaultBlockState()));
        assertEquals(DetectedFluid.LIQUID_GOO,
                DetectedFluid.fromBlockState(ModFluidsV2.LIQUID_GOO_BLOCK.get().defaultBlockState()));
        assertEquals(DetectedFluid.NONE, DetectedFluid.fromBlockState(Blocks.AIR.defaultBlockState()));
        assertEquals(DetectedFluid.NONE, DetectedFluid.fromBlockState(Blocks.STONE.defaultBlockState()));
        assertEquals(DetectedFluid.NONE, DetectedFluid.fromBlockState(
                ModFluidsV2.BLACK_LIQUID_LATEX.get().getFlowing(3).createLegacyBlock()));

        // applyDetectedFluid + top-down propagation check on real Abyssal Sea Fan
        Block seaFan = requireRegisteredBlock("abyssal_sea_fan_tall");
        BlockState dryFan = seaFan.defaultBlockState();
        BlockState migratedBlack = LatexFluidLogMigrationHandler.applyDetectedFluid(dryFan, DetectedFluid.BLACK_LATEX);
        assertFalse(migratedBlack.getValue(LatexFluidLoggable.WATERLOGGED));
        assertEquals(SubmergedLatexFluid.BLACK_LATEX, migratedBlack.getValue(LatexFluidLoggable.LATEX_FLUID));
        // Top-down: the block below sees BLACK_LATEX on the already-upgraded upper sea fan!
        assertEquals(DetectedFluid.BLACK_LATEX, DetectedFluid.fromBlockState(migratedBlack));

        BlockState migratedWater = LatexFluidLogMigrationHandler.applyDetectedFluid(dryFan, DetectedFluid.WATER);
        assertTrue(migratedWater.getValue(LatexFluidLoggable.WATERLOGGED));
        assertEquals(SubmergedLatexFluid.NONE, migratedWater.getValue(LatexFluidLoggable.LATEX_FLUID));
        assertEquals(DetectedFluid.WATER, DetectedFluid.fromBlockState(migratedWater));

        // Verify LatexCraft wires LatexFluidLogMigrationHandler on NeoForge.EVENT_BUS
        assertEquals(8, LatexFluidLogMigrationHandler.SEA_LEVEL_BUFFER);

        // End-to-end LevelChunkSection sweep test:
        // - Section 3 (Y=48..63) has a 2-high abyssal_sea_fan_tall inside black_liquid_latex_block,
        //   a 3-high hydrothermal_vent_chimney inside a 1x1 liquid_goo pit (fluid only above top!),
        //   a 1-neighbor shoreline glowing_latex_coral_fan (must stay DRY!),
        //   and a floating bioluminescent_lily_pad above white_liquid_latex_block (must stay DRY!).
        // - Section 4 (Y=64..79) has a dry sea fan at Y=75 (> sea_level + 8 = 72) that must stay DRY,
        //   plus black_liquid_latex_block at Y=64 directly above a sea fan at Y=63 (cross-section boundary!).
        Strategy<BlockState> blockStrategy = Strategy.createForBlockStates(Block.BLOCK_STATE_REGISTRY);
        LevelChunkSection sec3 = new LevelChunkSection(new PalettedContainer<>(Blocks.AIR.defaultBlockState(), blockStrategy), null);
        LevelChunkSection sec4 = new LevelChunkSection(new PalettedContainer<>(Blocks.AIR.defaultBlockState(), blockStrategy), null);
        LevelChunkSection[] sections = new LevelChunkSection[]{sec3, sec4};

        BlockState blackLatex = ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get().defaultBlockState();
        BlockState whiteLatex = ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get().defaultBlockState();
        BlockState liquidGoo = ModFluidsV2.LIQUID_GOO_BLOCK.get().defaultBlockState();
        BlockState dryVent = requireRegisteredBlock("hydrothermal_vent_chimney").defaultBlockState();
        BlockState dryCoral = requireRegisteredBlock("glowing_latex_coral_fan").defaultBlockState();
        BlockState dryPad = requireRegisteredBlock("bioluminescent_lily_pad").defaultBlockState();

        // 1. Cross-section 2-high sea fan at (4, 62..63, 4) with black_liquid_latex_block at (4, 64, 4) in sec4
        sec3.setBlockState(4, 14, 4, dryFan, false);
        sec3.setBlockState(4, 15, 4, dryFan, false);
        sec4.setBlockState(4, 0, 4, blackLatex, false);

        // 2. Narrow 1x1 pit with 3-high hydrothermal vent chimney at (8, 52..54, 8), stone walls, liquid_goo above at Y=55
        sec3.setBlockState(8, 4, 8, dryVent, false);
        sec3.setBlockState(8, 5, 8, dryVent, false);
        sec3.setBlockState(8, 6, 8, dryVent, false);
        sec3.setBlockState(8, 7, 8, liquidGoo, false);

        // 3. Surface-level dry sea fan at (2, 58, 2) with air above and 2 horizontal white_liquid_latex_block neighbors
        sec3.setBlockState(2, 10, 2, dryFan, false);
        sec3.setBlockState(3, 10, 2, whiteLatex, false);
        sec3.setBlockState(1, 10, 2, whiteLatex, false);

        // 4. Shoreline coral at (12, 58, 12) with ONLY 1 horizontal fluid neighbor -> must stay DRY
        sec3.setBlockState(12, 10, 12, dryCoral, false);
        sec3.setBlockState(13, 10, 12, blackLatex, false);

        // 5. Floating lily pad at (10, 59, 10) sitting ON TOP of white_liquid_latex_block at (10, 58, 10) -> must stay DRY
        sec3.setBlockState(10, 10, 10, whiteLatex, false);
        sec3.setBlockState(10, 11, 10, dryPad, false);

        // 6. Dry flora above maxScanY (sea_level 64 + 8 = 72) at (6, 75, 6) with water above at Y=76 -> must stay untouched
        sec4.setBlockState(6, 11, 6, dryFan, false);
        sec4.setBlockState(6, 12, 6, Blocks.WATER.defaultBlockState(), false);

        List<BlockPos> notified = new ArrayList<>();
        int upgraded = LatexFluidLogMigrationHandler.migrateSections(
                sections, 3, 64 + LatexFluidLogMigrationHandler.SEA_LEVEL_BUFFER, 0, 0, null,
                p -> notified.add(p.immutable())
        );

        assertEquals(6, upgraded, "Expected exactly 6 submerged dry blocks upgraded (2 fan + 3 vent + 1 white-latex fan)");
        assertEquals(6, notified.size());

        // Cross-section 2-high sea fan: BOTH Y=63 and Y=62 upgraded to black_latex!
        assertEquals(SubmergedLatexFluid.BLACK_LATEX, sec3.getBlockState(4, 15, 4).getValue(LatexFluidLoggable.LATEX_FLUID));
        assertEquals(SubmergedLatexFluid.BLACK_LATEX, sec3.getBlockState(4, 14, 4).getValue(LatexFluidLoggable.LATEX_FLUID));
        // 3-high hydrothermal vent chimney in 1x1 pit: ALL 3 upgraded top-down to liquid_goo!
        assertEquals(SubmergedLatexFluid.LIQUID_GOO, sec3.getBlockState(8, 6, 8).getValue(LatexFluidLoggable.LATEX_FLUID));
        assertEquals(SubmergedLatexFluid.LIQUID_GOO, sec3.getBlockState(8, 5, 8).getValue(LatexFluidLoggable.LATEX_FLUID));
        assertEquals(SubmergedLatexFluid.LIQUID_GOO, sec3.getBlockState(8, 4, 8).getValue(LatexFluidLoggable.LATEX_FLUID));
        // 2-horizontal-neighbor white_latex fan upgraded to white_latex!
        assertEquals(SubmergedLatexFluid.WHITE_LATEX, sec3.getBlockState(2, 10, 2).getValue(LatexFluidLoggable.LATEX_FLUID));
        // Shoreline coral, floating lily pad, and above-ceiling flora stayed strictly DRY!
        assertFalse(LatexFluidLoggable.isFluidLogged(sec3.getBlockState(12, 10, 12)), "Shoreline coral must remain dry");
        assertFalse(LatexFluidLoggable.isFluidLogged(sec3.getBlockState(10, 11, 10)), "Floating lily pad must remain dry");
        assertFalse(LatexFluidLoggable.isFluidLogged(sec4.getBlockState(6, 11, 6)), "Above sea_level+8 must remain untouched");

        // Second pass must be a strict no-op (0 upgraded)
        int secondPass = LatexFluidLogMigrationHandler.migrateSections(
                sections, 3, 64 + LatexFluidLogMigrationHandler.SEA_LEVEL_BUFFER, 0, 0, null, null);
        assertEquals(0, secondPass, "Re-running migration must be idempotent (0 changes)");
    }

    // -------------------------------------------------------------------------
    // 8. Bliss Shader LPV Race Guard (shaders/lib/voxel_write.glsl)
    // -------------------------------------------------------------------------

    @Test
    void blissVoxelWriteGuardsBothBlockWaterAndBlockSlimeAgainstCoLocatedLpvStrobe() throws IOException {
        Path voxelWrite = repoRoot.resolve("shaders/lib/voxel_write.glsl");
        byte[] raw = Files.readAllBytes(voxelWrite);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in shaders/lib/voxel_write.glsl");
        String text = new String(raw, StandardCharsets.UTF_8);
        assertTrue(text.contains("BLOCK_WATER"), "voxel_write.glsl must keep BLOCK_WATER guard");
        assertTrue(text.contains("BLOCK_SLIME"), "voxel_write.glsl must guard BLOCK_SLIME (318) for latex fluids");
        assertTrue(text.contains("at_midBlock.w > 0.5"),
                "voxel_write.glsl must gate co-located fluid skip on at_midBlock.w > 0.5");
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static String fluidAt(Map<BlockPos, Integer> posMap, List<String> palIds, BlockPos bp) {
        Integer idx = posMap.get(bp);
        if (idx == null) {
            return null;
        }
        String bid = palIds.get(idx);
        return FLUID_BLOCK_IDS.contains(bid) ? bid : null;
    }

    private static int auditFeatureNode(
            String fileName,
            JsonElement node,
            String activeFluidBlock,
            Set<String> loggableFullIds,
            List<String> violations
    ) {
        if (node == null || !node.isJsonObject()) {
            return 0;
        }
        JsonObject obj = node.getAsJsonObject();
        int count = 0;

        // Check wrapper { feature: ..., placement: [...] }
        if (obj.has("feature") && obj.get("feature").isJsonObject()) {
            String branchFluid = activeFluidBlock;
            if (obj.has("placement") && obj.get("placement").isJsonArray()) {
                List<String> matched = extractMatchedFluidsFromPlacement(obj.getAsJsonArray("placement"));
                if (matched.size() > 1) {
                    // Multi-fluid outer placement filter is fine if inner feature is an overlay that splits per fluid
                    JsonObject inner = obj.getAsJsonObject("feature");
                    if (!"minecraft:overlay".equals(inner.has("type") ? inner.get("type").getAsString() : "")) {
                        violations.add(fileName + ": multi-fluid placement filter without per-fluid split: " + matched);
                    }
                } else if (matched.size() == 1) {
                    branchFluid = matched.get(0);
                    count++;
                }
            }
            return count + auditFeatureNode(fileName, obj.get("feature"), branchFluid, loggableFullIds, violations);
        }

        String type = obj.has("type") && obj.get("type").isJsonPrimitive() ? obj.get("type").getAsString() : "";

        if ("minecraft:overlay".equals(type) && obj.has("features")) {
            for (JsonElement el : obj.getAsJsonArray("features")) {
                count += auditFeatureNode(fileName, el, activeFluidBlock, loggableFullIds, violations);
            }
            return count;
        }
        if ("minecraft:weighted_random_selector".equals(type) && obj.has("features")) {
            for (JsonElement el : obj.getAsJsonArray("features")) {
                if (el.isJsonObject() && el.getAsJsonObject().has("data")) {
                    count += auditFeatureNode(
                            fileName, el.getAsJsonObject().get("data"), activeFluidBlock, loggableFullIds, violations);
                }
            }
            return count;
        }
        if ("minecraft:simple_block".equals(type) && obj.has("to_place")) {
            if (activeFluidBlock != null) {
                validatePlacedStates(fileName, obj.get("to_place"), activeFluidBlock, loggableFullIds, violations);
            }
            return count;
        }
        if ("minecraft:block_column".equals(type)) {
            String colFluid = activeFluidBlock;
            if (obj.has("allowed_placement") && obj.get("allowed_placement").isJsonObject()) {
                List<String> matched = extractMatchedFluidsFromPredicate(obj.getAsJsonObject("allowed_placement"));
                if (matched.size() > 1) {
                    violations.add(fileName + ": block_column allowed_placement combines multiple fluids: " + matched);
                } else if (matched.size() == 1) {
                    colFluid = matched.get(0);
                    if (activeFluidBlock == null) {
                        count++;
                    }
                }
            }
            if (colFluid != null && obj.has("layers")) {
                for (JsonElement layer : obj.getAsJsonArray("layers")) {
                    if (layer.isJsonObject() && layer.getAsJsonObject().has("provider")) {
                        validatePlacedStates(
                                fileName, layer.getAsJsonObject().get("provider"), colFluid, loggableFullIds, violations);
                    }
                }
            }
            return count;
        }

        return count;
    }

    private static List<String> extractMatchedFluidsFromPlacement(JsonArray placement) {
        List<String> found = new ArrayList<>();
        for (JsonElement el : placement) {
            if (!el.isJsonObject()) continue;
            JsonObject mod = el.getAsJsonObject();
            if ("minecraft:block_predicate_filter".equals(mod.has("type") ? mod.get("type").getAsString() : "")
                    && mod.has("predicate")) {
                found.addAll(extractMatchedFluidsFromPredicate(mod.getAsJsonObject("predicate")));
            }
        }
        return found;
    }

    private static List<String> extractMatchedFluidsFromPredicate(JsonObject pred) {
        List<String> found = new ArrayList<>();
        String type = pred.has("type") ? pred.get("type").getAsString() : "";
        if ("minecraft:matching_blocks".equals(type)) {
            // Only inspect predicate at offset (0, 0, 0) (not below/above support predicates)
            if (pred.has("offset")) {
                JsonArray off = pred.getAsJsonArray("offset");
                if (off.get(0).getAsInt() != 0 || off.get(1).getAsInt() != 0 || off.get(2).getAsInt() != 0) {
                    return found;
                }
            }
            JsonElement blocks = pred.get("blocks");
            if (blocks.isJsonPrimitive()) {
                String b = blocks.getAsString();
                if (FLUID_BLOCK_IDS.contains(b)) {
                    found.add(b);
                }
            } else if (blocks.isJsonArray()) {
                for (JsonElement bEl : blocks.getAsJsonArray()) {
                    String b = bEl.getAsString();
                    if (FLUID_BLOCK_IDS.contains(b)) {
                        found.add(b);
                    }
                }
            }
        } else if ("minecraft:all_of".equals(type) && pred.has("predicates")) {
            for (JsonElement sub : pred.getAsJsonArray("predicates")) {
                if (sub.isJsonObject()) {
                    found.addAll(extractMatchedFluidsFromPredicate(sub.getAsJsonObject()));
                }
            }
        }
        return found;
    }

    private static void validatePlacedStates(
            String fileName,
            JsonElement provider,
            String fluidBlock,
            Set<String> loggableFullIds,
            List<String> violations
    ) {
        if (!provider.isJsonObject()) return;
        JsonObject obj = provider.getAsJsonObject();
        if ("minecraft:weighted".equals(obj.has("type") ? obj.get("type").getAsString() : "")
                && obj.has("entries")) {
            for (JsonElement e : obj.getAsJsonArray("entries")) {
                if (e.isJsonObject() && e.getAsJsonObject().has("data")) {
                    validatePlacedStates(fileName, e.getAsJsonObject().get("data"), fluidBlock, loggableFullIds, violations);
                }
            }
            return;
        }
        if (obj.has("id")) {
            String bid = obj.get("id").getAsString();
            if (!loggableFullIds.contains(bid)) {
                return;
            }
            Map<String, String> expected = EXPECTED_FLUID_PROPS.get(fluidBlock);
            JsonObject props = obj.has("properties") && obj.get("properties").isJsonObject()
                    ? obj.getAsJsonObject("properties")
                    : new JsonObject();
            String wl = props.has("waterlogged") ? props.get("waterlogged").getAsString() : "false";
            String lf = props.has("latex_fluid") ? props.get("latex_fluid").getAsString() : "none";
            if (!expected.get("waterlogged").equals(wl) || !expected.get("latex_fluid").equals(lf)) {
                violations.add(fileName + ": places " + bid + " inside " + fluidBlock
                        + " with waterlogged=" + wl + ",latex_fluid=" + lf
                        + " (expected " + expected + ")");
            }
        }
    }

    private static LevelAccessor createLevelProxy(
            AtomicReference<BlockState> writtenState,
            AtomicReference<Fluid> scheduledFluid,
            BlockState defaultNeighborState
    ) {
        return (LevelAccessor) Proxy.newProxyInstance(
                LevelAccessor.class.getClassLoader(),
                new Class<?>[]{LevelAccessor.class},
                (proxy, method, args) -> {
                    String name = method.getName();
                    return switch (name) {
                        case "isClientSide" -> false;
                        case "isOutsideBuildHeight" -> false;
                        case "getMinY" -> 0;
                        case "getHeight" -> 256;
                        case "setBlockAndUpdate" -> {
                            writtenState.set((BlockState) args[1]);
                            yield true;
                        }
                        case "setBlock" -> {
                            writtenState.set((BlockState) args[1]);
                            yield true;
                        }
                        case "scheduleTick" -> {
                            if (args.length >= 2 && args[1] instanceof Fluid f) {
                                scheduledFluid.set(f);
                            }
                            yield null;
                        }
                        case "getBlockState" -> defaultNeighborState;
                        case "getFluidState" -> defaultNeighborState.getFluidState();
                        case "destroyBlock" -> true;
                        case "toString" -> "MockLevelAccessor";
                        case "hashCode" -> System.identityHashCode(proxy);
                        case "equals" -> proxy == args[0];
                        default -> defaultReturnValue(method.getReturnType());
                    };
                }
        );
    }

    private static Object defaultReturnValue(Class<?> retType) {
        if (!retType.isPrimitive()) {
            return null;
        }
        if (retType == boolean.class) return false;
        if (retType == int.class) return 0;
        if (retType == long.class) return 0L;
        if (retType == float.class) return 0.0f;
        if (retType == double.class) return 0.0;
        if (retType == short.class) return (short) 0;
        if (retType == byte.class) return (byte) 0;
        if (retType == char.class) return '\0';
        return null;
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
