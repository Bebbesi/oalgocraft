package com.latexcraft.v3.blocks.flora;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v2.nature.SubmergedLatexFluid;
import com.latexcraft.v2.nature.VerticalPart;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Predicate;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.renderer.block.dispatch.VariantSelector;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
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
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.StateHolder;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.minecraft.world.item.context.BlockPlaceContext;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for LatexCraft V3 Flora ({@link ModFloraV3}):
 * <ol>
 *   <li>38 distinct flora blocks across all 6 botanical families (6+ variations each), server-side safe.</li>
 *   <li>PR #1380 multi-fluid logging ({@link LatexFluidLoggable}) across water + all 3 LatexCraft fluids
 *       with bucket place/pickup and fluid-preserving break restoration.</li>
 *   <li>Multi-variant anti-repetition blockstates, MC 26.4 {@link VariantSelector} coverage, zero
 *       axis-aligned Z-fighting overlaps, valid rotations, and 100% opaque 3D cube UV faces.</li>
 *   <li>114 Studio LabPBR 1.3 textures (64x64 diffuse + {@code _n} + {@code _s}) with calm normals,
 *       controlled emission on glowing species, zero transparent-pixel emissive leaks, and vertical
 *       seamlessness on all 9 stacked vine/reed/kelp/fan textures.</li>
 *   <li>38 MC 26.4 singular loot tables supporting both Shears and Silk Touch.</li>
 *   <li>18 native MC 26.4 inline worldgen feature + placed_feature pairs covering all 38 blocks,
 *       Audit68 BiomeFilter placement order, and 4-fluid underwater branching with ZERO dry placements.</li>
 *   <li>{@code tools/v3_fragments/lc1_flora_36var.json} schema compliance &amp; 100% EN/IT parity.</li>
 * </ol>
 */
final class FloraV3Test {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final List<String> ALL_FOUR_FLUIDS = List.of(
            "minecraft:water",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block"
    );

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentPath;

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
        fragmentPath = modRoot.resolve("tools/v3_fragments/lc1_flora_36var.json");

        // Bind empty components on test bucket items for lightweight ModDevGradle unitTest JVM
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

    // -------------------------------------------------------------------------
    // 1. Registry Counts, Six Botanical Families & Dedicated-Server Safety
    // -------------------------------------------------------------------------

    @Test
    void thirtyEightBlocksCoverAllSixFamiliesAndStayStrictlyServerSafe() throws IOException {
        assertEquals(38, ModFloraV3.ALL_BLOCK_IDS.size());
        assertEquals(6, ModFloraV3.FERN_IDS.size());
        assertEquals(6, ModFloraV3.BUSH_IDS.size());
        assertEquals(6, ModFloraV3.FUNGI_IDS.size());
        assertEquals(6, ModFloraV3.VINE_IDS.size());
        assertEquals(6, ModFloraV3.SPIRE_IDS.size());
        assertEquals(8, ModFloraV3.AQUATIC_IDS.size());
        assertEquals(38, new HashSet<>(ModFloraV3.ALL_BLOCK_IDS).size(), "Duplicate ID in ALL_BLOCK_IDS");

        assertEquals(38, ModFloraV3.BLOCKS_BY_ID.size());
        assertEquals(38, ModFloraV3.ITEMS_BY_ID.size());
        assertEquals(38, ModFloraV3.FAMILY_BY_ID.size());
        assertEquals(38, ModFloraV3.LIGHT_LEVELS.size());

        for (String id : ModFloraV3.ALL_BLOCK_IDS) {
            assertTrue(id.startsWith("v3_flora_"), "ID must be prefixed v3_flora_: " + id);
            assertTrue(ModFloraV3.BLOCKS_BY_ID.containsKey(id), "Missing block holder for " + id);
            assertTrue(ModFloraV3.ITEMS_BY_ID.containsKey(id), "Missing item holder for " + id);
            assertNotNull(ModFloraV3.FAMILY_BY_ID.get(id), "Missing family for " + id);
            int light = ModFloraV3.LIGHT_LEVELS.get(id);
            assertTrue(light >= 0 && light <= 15, "Invalid light level for " + id + ": " + light);
        }

        // Every V3 flora class must implement LatexFluidLoggable + SimpleWaterloggedBlock
        for (Class<?> cls : List.of(
                V3GroundFloraBlock.class,
                V3StackedFloraBlock.class,
                V3AquaticFloraBlock.class,
                V3StackedAquaticFloraBlock.class,
                V3HangingVineBlock.class,
                V3ShelfFungusBlock.class
        )) {
            assertTrue(LatexFluidLoggable.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement LatexFluidLoggable");
            assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement SimpleWaterloggedBlock");
        }

        // Strictly zero client-only imports anywhere in com.latexcraft.v3.blocks.flora
        Path pkgDir = modRoot.resolve("src/main/java/com/latexcraft/v3/blocks/flora");
        try (Stream<Path> walk = Files.walk(pkgDir)) {
            List<Path> javaFiles = walk.filter(p -> p.toString().endsWith(".java")).sorted().toList();
            assertTrue(javaFiles.size() >= 7, "Expected >= 7 Java files in v3.blocks.flora");
            for (Path jf : javaFiles) {
                String src = readUtf8NoBom(jf);
                assertFalse(src.contains("import net.minecraft.client."), "Client import forbidden in " + jf.getFileName());
                assertFalse(src.contains("import com.mojang.blaze3d."), "Blaze3D import forbidden in " + jf.getFileName());
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. PR #1380 Multi-Fluid-Logging Runtime Verification (All 4 Source Fluids)
    // -------------------------------------------------------------------------

    @Test
    void allSixFloraBlockClassesSupportFourFluidLoggingBucketOpsAndFluidPreservingBreak() throws Exception {
        // Verify every V3 flora block class overrides all required PR #1380 fluid-logging & light-occlusion methods
        for (Class<?> cls : List.of(
                V3GroundFloraBlock.class,
                V3StackedFloraBlock.class,
                V3AquaticFloraBlock.class,
                V3StackedAquaticFloraBlock.class,
                V3HangingVineBlock.class,
                V3ShelfFungusBlock.class
        )) {
            assertTrue(LatexFluidLoggable.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement LatexFluidLoggable");
            assertNotNull(cls.getMethod("getStateForPlacement", BlockPlaceContext.class));
            assertNotNull(findMethod(cls, "getFluidState", BlockState.class));
            assertNotNull(findMethod(cls, "updateShape",
                    BlockState.class, LevelReader.class, ScheduledTickAccess.class,
                    BlockPos.class, Direction.class, BlockPos.class, BlockState.class, RandomSource.class));
            assertEquals(VoxelShape.class, findMethod(cls, "getOcclusionShape", BlockState.class).getReturnType());
            assertEquals(boolean.class, findMethod(cls, "useShapeForLightOcclusion", BlockState.class).getReturnType());
        }

        record FluidCase(
                FluidState fluidState,
                boolean expectWater,
                SubmergedLatexFluid expectLatex,
                Item expectBucket,
                Fluid expectTick,
                Block expectRestoreBlock
        ) {}
        List<FluidCase> fluidCases = List.of(
                new FluidCase(Fluids.WATER.getSource(), true, SubmergedLatexFluid.NONE,
                        Items.WATER_BUCKET, Fluids.WATER, Blocks.WATER),
                new FluidCase(ModFluidsV2.BLACK_LIQUID_LATEX.get().getSource(), false, SubmergedLatexFluid.BLACK_LATEX,
                        ModFluidsV2.BLACK_LIQUID_LATEX_BUCKET.get(),
                        ModFluidsV2.BLACK_LIQUID_LATEX.get(), ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get()),
                new FluidCase(ModFluidsV2.WHITE_LIQUID_LATEX.get().getSource(), false, SubmergedLatexFluid.WHITE_LATEX,
                        ModFluidsV2.WHITE_LIQUID_LATEX_BUCKET.get(),
                        ModFluidsV2.WHITE_LIQUID_LATEX.get(), ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get()),
                new FluidCase(ModFluidsV2.LIQUID_GOO.get().getSource(), false, SubmergedLatexFluid.LIQUID_GOO,
                        ModFluidsV2.LIQUID_GOO_BUCKET.get(),
                        ModFluidsV2.LIQUID_GOO.get(), ModFluidsV2.LIQUID_GOO_BLOCK.get())
        );

        BlockPos pos = new BlockPos(12, 48, 12);
        RandomSource random = RandomSource.create(1380L);

        if (ModFloraV3.AQUA_NEON_KELP.isBound()) {
            // Post-bootstrap merge: exercise ALL 38 live registered ModFloraV3 blocks!
            for (String id : ModFloraV3.ALL_BLOCK_IDS) {
                Block block = BuiltInRegistries.BLOCK.getValue(Identifier.fromNamespaceAndPath("latexcraft", id));
                assertNotEquals(Blocks.AIR, block, "Expected registered block latexcraft:" + id);
                assertTrue(block instanceof LatexFluidLoggable, id + " must implement LatexFluidLoggable");
                Direction breakDir = ModFloraV3.VINE_IDS.contains(id)
                        ? Direction.UP
                        : (ModFloraV3.WALL_MOUNTED_IDS.contains(id) ? Direction.SOUTH : Direction.DOWN);
                verifyBlockFluidLogging(id, block, breakDir, fluidCases, pos, random);
            }
        } else {
            // Pre-bootstrap standalone run (BuiltInRegistries.BLOCK is frozen): verify LatexFluidLoggable
            // contract directly across all 3 state shapes (ground/aquatic, stacked part, wall facing)!
            for (StateDefinition<Block, BlockState> sd : List.of(
                    buildStateDef(false, false),
                    buildStateDef(true, false),
                    buildStateDef(false, true)
            )) {
                BlockState dry = sd.any()
                        .setValue(LatexFluidLoggable.WATERLOGGED, false)
                        .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.NONE);
                assertFalse(LatexFluidLoggable.isFluidLogged(dry));
                assertTrue(LatexFluidLoggable.resolveFluidState(dry).isEmpty());
                assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, Fluids.LAVA.getSource()));
                assertEquals(dry, LatexFluidLoggable.applyFluidState(dry, ModFluidsV2.BLACK_LIQUID_LATEX.get().getFlowing(3)));
                assertEquals(Blocks.AIR.defaultBlockState(), LatexFluidLoggable.getReplacementStateOnBreak(dry));

                for (FluidCase fc : fluidCases) {
                    BlockState logged = LatexFluidLoggable.applyFluidState(dry, fc.fluidState);
                    assertEquals(fc.expectWater, logged.getValue(LatexFluidLoggable.WATERLOGGED));
                    assertEquals(fc.expectLatex, logged.getValue(LatexFluidLoggable.LATEX_FLUID));
                    assertTrue(LatexFluidLoggable.isFluidLogged(logged));
                    assertEquals(fc.fluidState, LatexFluidLoggable.resolveFluidState(logged));
                    assertEquals(fc.expectRestoreBlock.defaultBlockState(),
                            LatexFluidLoggable.getReplacementStateOnBreak(logged));
                }
            }
        }
    }

    private static <T> void verifyBlockFluidLogging(
            String name,
            Block block,
            Direction breakDir,
            List<?> rawCases,
            BlockPos pos,
            RandomSource random
    ) throws Exception {
        BlockState dry = block.defaultBlockState();
        assertTrue(dry.hasProperty(LatexFluidLoggable.WATERLOGGED), name + " missing WATERLOGGED");
        assertTrue(dry.hasProperty(LatexFluidLoggable.LATEX_FLUID), name + " missing LATEX_FLUID");
        assertFalse(LatexFluidLoggable.isFluidLogged(dry), name + " default state must be dry");
        assertTrue(dry.getFluidState().isEmpty(), name + " dry state must return empty FluidState");

        LatexFluidLoggable loggable = (LatexFluidLoggable) block;
        LevelAccessor dummyStone = createLevelProxy(new AtomicReference<>(), new AtomicReference<>(), Blocks.STONE.defaultBlockState());
        assertFalse(loggable.canPlaceLiquid(null, dummyStone, pos, dry, Fluids.LAVA.getSource()),
                name + " must reject lava");
        assertFalse(loggable.canPlaceLiquid(null, dummyStone, pos, dry, ModFluidsV2.BLACK_LIQUID_LATEX.get().getFlowing(3)),
                name + " must reject flowing latex");

        for (Object fcObj : rawCases) {
            FluidState fluidState = (FluidState) fcObj.getClass().getMethod("fluidState").invoke(fcObj);
            boolean expectWater = (boolean) fcObj.getClass().getMethod("expectWater").invoke(fcObj);
            SubmergedLatexFluid expectLatex = (SubmergedLatexFluid) fcObj.getClass().getMethod("expectLatex").invoke(fcObj);
            Item expectBucket = (Item) fcObj.getClass().getMethod("expectBucket").invoke(fcObj);
            Fluid expectTick = (Fluid) fcObj.getClass().getMethod("expectTick").invoke(fcObj);
            Block expectRestoreBlock = (Block) fcObj.getClass().getMethod("expectRestoreBlock").invoke(fcObj);

            AtomicReference<BlockState> written = new AtomicReference<>();
            AtomicReference<Fluid> scheduled = new AtomicReference<>();
            LevelAccessor stoneLevel = createLevelProxy(written, scheduled, Blocks.STONE.defaultBlockState());

            assertTrue(loggable.canPlaceLiquid(null, stoneLevel, pos, dry, fluidState));
            assertTrue(loggable.placeLiquid(stoneLevel, pos, dry, fluidState));
            BlockState logged = written.get();
            assertNotNull(logged);
            assertEquals(expectWater, logged.getValue(LatexFluidLoggable.WATERLOGGED));
            assertEquals(expectLatex, logged.getValue(LatexFluidLoggable.LATEX_FLUID));
            assertEquals(fluidState, logged.getFluidState(), name + " getFluidState mismatch");
            assertEquals(expectTick, scheduled.get(), name + " placeLiquid tick mismatch");

            Optional<SoundEvent> sound = loggable.getPickupSound(logged);
            assertTrue(sound.isPresent(), name + " missing pickup sound");
            written.set(null);
            ItemStack picked = loggable.pickupBlock(null, stoneLevel, pos, logged);
            assertEquals(expectBucket, picked.getItem(), name + " wrong bucket picked up");
            assertNotNull(written.get());
            assertFalse(LatexFluidLoggable.isFluidLogged(written.get()));

            AtomicReference<Fluid> ticked = new AtomicReference<>();
            LevelAccessor airLevel = createLevelProxy(new AtomicReference<>(), ticked, Blocks.AIR.defaultBlockState());
            BlockState replaced = logged.updateShape(
                    airLevel, airLevel, pos, breakDir, pos.relative(breakDir),
                    Blocks.AIR.defaultBlockState(), random);
            assertEquals(expectTick, ticked.get(), name + " updateShape tick mismatch");
            assertEquals(expectRestoreBlock.defaultBlockState(), replaced,
                    name + " updateShape must restore " + expectRestoreBlock + " (ZERO air pockets!)");
        }
    }

    // -------------------------------------------------------------------------
    // 3. Multi-Variant Blockstates, VariantSelector Coverage & Zero Z-Fighting
    // -------------------------------------------------------------------------

    @Test
    void all38BlockstatesAnd158ModelsHaveFullVariantCoverageAntiRepetitionAndZeroZFighting() throws IOException {
        StateDefinition<Block, BlockState> groundDef = buildStateDef(false, false);
        StateDefinition<Block, BlockState> stackedDef = buildStateDef(true, false);
        StateDefinition<Block, BlockState> shelfDef = buildStateDef(false, true);

        Set<String> stackedSet = Set.copyOf(ModFloraV3.STACKABLE_IDS);
        Set<String> wallSet = Set.copyOf(ModFloraV3.WALL_MOUNTED_IDS);
        Path texDir = assetsRoot.resolve("textures/block");

        int verifiedModels = 0;
        for (String id : ModFloraV3.ALL_BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            JsonObject bs = parseObj(bsPath);
            assertTrue(bs.has("variants"), id + " blockstate missing variants");
            JsonObject variants = bs.getAsJsonObject("variants");

            StateDefinition<Block, BlockState> targetDef = ModFloraV3.BLOCKS_BY_ID.get(id).isBound()
                    ? ModFloraV3.BLOCKS_BY_ID.get(id).get().getStateDefinition()
                    : (wallSet.contains(id) ? shelfDef : (stackedSet.contains(id) ? stackedDef : groundDef));

            List<Map.Entry<String, Predicate<StateHolder<Block, BlockState>>>> compiled = new ArrayList<>();
            Set<String> referencedModels = new LinkedHashSet<>();

            for (String key : variants.keySet()) {
                compiled.add(Map.entry(key, VariantSelector.predicate(targetDef, key)));
                JsonElement val = variants.get(key);
                assertTrue(val.isJsonArray(), id + " variant '" + key + "' must be multi-variant array for anti-repetition");
                JsonArray arr = val.getAsJsonArray();
                if (wallSet.contains(id)) {
                    assertTrue(arr.size() >= 2, id + " facing '" + key + "' must have >= 2 variants");
                } else if (stackedSet.contains(id)) {
                    assertTrue(arr.size() >= 8, id + " part '" + key + "' must have >= 8 variants (2+ models x 4 rots)");
                } else {
                    assertTrue(arr.size() >= 12, id + " must have >= 12 variants (3 models x 4 rots)");
                }
                for (JsonElement entry : arr) {
                    String modelRef = entry.getAsJsonObject().get("model").getAsString();
                    assertTrue(modelRef.startsWith("latexcraft:block/"), "Bad model ref: " + modelRef);
                    referencedModels.add(modelRef.substring("latexcraft:block/".length()));
                }
            }

            // Every single possible BlockState (waterlogged x latex_fluid x part/facing) must match exactly 1 variant!
            List<BlockState> possibleStates = targetDef.getPossibleStates();
            assertTrue(possibleStates.size() >= 8, id + " expected >= 8 states (2 waterlogged x 4 latex_fluid)");
            for (BlockState st : possibleStates) {
                int matches = 0;
                for (var c : compiled) {
                    if (c.getValue().test(st)) {
                        matches++;
                    }
                }
                assertEquals(1, matches, id + " state " + st + " matched " + matches + " blockstate keys");
            }

            // Load diffuse texture once to check opaque UV boxes on every 3D cube face
            BufferedImage diffImg = ImageIO.read(texDir.resolve(id + ".png").toFile());
            assertNotNull(diffImg);

            // Verify every referenced block model JSON
            for (String mname : referencedModels) {
                JsonObject model = parseObj(assetsRoot.resolve("models/block/" + mname + ".json"));
                assertEquals("minecraft:cutout", model.get("render_type").getAsString(),
                        mname + " must use minecraft:cutout render_type");
                JsonObject textures = model.getAsJsonObject("textures");
                assertNotNull(textures);
                JsonArray elements = model.getAsJsonArray("elements");
                assertNotNull(elements);
                assertTrue(elements.size() >= 2, mname + " must contain >= 2 elements");

                assertZeroAxisAlignedOverlaps(mname, elements);
                for (JsonElement el : elements) {
                    JsonObject eo = el.getAsJsonObject();
                    if (eo.has("rotation")) {
                        double angle = eo.getAsJsonObject("rotation").get("angle").getAsDouble();
                        assertTrue(VALID_MC_ROTATIONS.contains(angle), "Invalid MC rotation in " + mname + ": " + angle);
                    }
                    JsonArray from = eo.getAsJsonArray("from");
                    JsonArray to = eo.getAsJsonArray("to");
                    boolean isSolidCube =
                            Math.abs(to.get(0).getAsDouble() - from.get(0).getAsDouble()) > 0.05
                                    && Math.abs(to.get(1).getAsDouble() - from.get(1).getAsDouble()) > 0.05
                                    && Math.abs(to.get(2).getAsDouble() - from.get(2).getAsDouble()) > 0.05;
                    JsonObject faces = eo.getAsJsonObject("faces");
                    assertNotNull(faces);
                    for (Map.Entry<String, JsonElement> fe : faces.entrySet()) {
                        JsonObject fobj = fe.getValue().getAsJsonObject();
                        String tx = fobj.get("texture").getAsString();
                        assertTrue(tx.startsWith("#") && textures.has(tx.substring(1)),
                                "Unresolved texture ref " + tx + " in " + mname);
                        if (isSolidCube && fobj.has("uv")) {
                            JsonArray uv = fobj.getAsJsonArray("uv");
                            int px0 = (int) Math.round(uv.get(0).getAsDouble() * 4.0);
                            int py0 = (int) Math.round(uv.get(1).getAsDouble() * 4.0);
                            int px1 = (int) Math.round(uv.get(2).getAsDouble() * 4.0);
                            int py1 = (int) Math.round(uv.get(3).getAsDouble() * 4.0);
                            for (int py = Math.min(py0, py1); py < Math.max(py0, py1); py++) {
                                for (int px = Math.min(px0, px1); px < Math.max(px0, px1); px++) {
                                    int a = (diffImg.getRGB(px, py) >>> 24) & 0xFF;
                                    assertEquals(255, a,
                                            mname + " solid cube '" + eo.get("name") + "' samples transparent px ("
                                                    + px + "," + py + ")");
                                }
                            }
                        }
                    }
                }
                verifiedModels++;
            }

            // Item definition & item model exist
            JsonObject itemDef = parseObj(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id, itemDef.getAsJsonObject("model").get("model").getAsString());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")));
        }

        assertTrue(verifiedModels >= 140, "Expected >= 140 multi-variant block models verified, got " + verifiedModels);
    }

    // -------------------------------------------------------------------------
    // 4. Studio LabPBR 1.3 Textures & Vertical Seamlessness
    // -------------------------------------------------------------------------

    @Test
    void all114LabPbrTexturesPassStudioBoundsZeroEmissiveLeaksAndStackedVerticalWrap() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        Set<String> stackedSet = Set.copyOf(ModFloraV3.STACKABLE_IDS);

        for (String id : ModFloraV3.ALL_BLOCK_IDS) {
            BufferedImage diff = ImageIO.read(texDir.resolve(id + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(id + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(id + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse: " + id);
            assertNotNull(norm, "Missing _n: " + id);
            assertNotNull(spec, "Missing _s: " + id);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            int opaqueCount = 0;
            int emissiveCount = 0;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            double sumSR = 0.0, sumSG = 0.0, sumSR2 = 0.0, sumSG2 = 0.0;
            for (int y = 0; y < 64; y++) {
                // Clean horizontal cutout border
                assertEquals(0, (diff.getRGB(0, y) >>> 24) & 0xFF, id + " non-transparent x=0 border");
                assertEquals(0, (diff.getRGB(63, y) >>> 24) & 0xFF, id + " non-transparent x=63 border");

                for (int x = 0; x < 64; x++) {
                    int dArgb = diff.getRGB(x, y);
                    int dA = (dArgb >>> 24) & 0xFF;
                    assertTrue(dA == 0 || dA == 255, id + " semi-transparent cutout alpha " + dA + " at " + x + "," + y);
                    if (dA == 0) {
                        assertEquals(0, dArgb & 0x00FFFFFF, id + " transparent RGB leak at " + x + "," + y);
                    } else {
                        opaqueCount++;
                    }

                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    if (dA < 255) {
                        assertEquals(255, sA, id + " transparent-pixel emissive leak at " + x + "," + y);
                    } else if (sA < 255) {
                        emissiveCount++;
                    }
                    assertTrue(sA >= 1, id + " invalid sA=0");
                    assertNotEquals(255, sG, id + " invalid sG=255");
                    assertTrue(sR <= 240, id + " harsh specular R=" + sR);
                    sumSR += sR;
                    sumSG += sG;
                    sumSR2 += (double) sR * sR;
                    sumSG2 += (double) sG * sG;

                    int nArgb = norm.getRGB(x, y);
                    int nA = (nArgb >>> 24) & 0xFF;
                    int nR = (nArgb >>> 16) & 0xFF;
                    int nG = (nArgb >>> 8) & 0xFF;
                    int nB = nArgb & 0xFF;
                    assertTrue(nR >= 104 && nR <= 152 && nG >= 104 && nG <= 152, id + " noisy normal RG");
                    assertTrue(nB >= 215 && nA >= 190, id + " low normal B/A");
                    sumR += nR;
                    sumG += nG;
                    sumR2 += (double) nR * nR;
                    sumG2 += (double) nG * nG;
                }
            }
            assertTrue(opaqueCount >= 400, id + " sprite too sparse: " + opaqueCount + " opaque px");
            if (ModFloraV3.LIGHT_LEVELS.get(id) >= 6) {
                assertTrue(emissiveCount >= 20, id + " glowing flora (light=" + ModFloraV3.LIGHT_LEVELS.get(id)
                        + ") must contain emissive _s pixels, found " + emissiveCount);
            }

            double count = 64.0 * 64.0;
            double meanR = sumR / count, meanG = sumG / count;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / count) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / count) - meanG * meanG));
            assertTrue(Math.abs(meanR - 128.0) <= 3.0 && Math.abs(meanG - 128.0) <= 3.0, id + " skewed normal mean");
            assertTrue(stdR <= 10.5 && stdG <= 10.5, id + " noisy normal std");
            assertTrue(stdR >= 0.8 || stdG >= 0.8, id + " flat normal map");

            double meanSR = sumSR / count, meanSG = sumSG / count;
            double stdSR = Math.sqrt(Math.max(0.0, (sumSR2 / count) - meanSR * meanSR));
            double stdSG = Math.sqrt(Math.max(0.0, (sumSG2 / count) - meanSG * meanSG));
            assertTrue(stdSR >= 0.8 || stdSG >= 0.8, id + " flat _s specular map: stdR=" + stdSR + ", stdG=" + stdSG);

            // Vertically stacked textures must wrap seamlessly from y=0 to y=63!
            if (stackedSet.contains(id)) {
                int seamOpaque = 0;
                for (int x = 0; x < 64; x++) {
                    assertEquals(diff.getRGB(x, 0), diff.getRGB(x, 63),
                            id + " stacked vertical seam mismatch at x=" + x);
                    if (((diff.getRGB(x, 0) >>> 24) & 0xFF) == 255) {
                        seamOpaque++;
                    }
                }
                assertTrue(seamOpaque >= 4, id + " stacked texture must connect across y=0/y=63");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. MC 26.4 Singular Loot Tables (Shears & Silk Touch)
    // -------------------------------------------------------------------------

    @Test
    void all38LootTablesAreMc264SingularAndSupportShearsAndSilkTouch() throws IOException {
        for (String id : ModFloraV3.ALL_BLOCK_IDS) {
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            String raw = readUtf8NoBom(lootPath);
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\""),
                    "Legacy plural loot keys forbidden in " + id);
            assertTrue(raw.contains("\"minecraft:tool/can_shear\""), id + " loot missing shears support");
            assertTrue(raw.contains("\"minecraft:tool/can_silk_touch\""), id + " loot missing silk touch support");

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:block", obj.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, obj.get("random_sequence").getAsString());
        }
    }

    // -------------------------------------------------------------------------
    // 6. 18 Worldgen Features (Inline MC 26.4, Audit68 Order, PR #1380 4-Fluid)
    // -------------------------------------------------------------------------

    @Test
    void all18WorldgenFeaturesCoverAll38BlocksAndObeyAudit68AndPr1380AquaticRules() throws IOException {
        assertEquals(18, ModFloraV3.WORLDGEN_FEATURE_IDS.size());
        Set<String> coveredBlocks = new HashSet<>();

        for (String fid : ModFloraV3.WORLDGEN_FEATURE_IDS) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertFalse(fRaw.contains("\"config\""), fid + " must use inline MC 26.4 feature schema");
            assertFalse(fRaw.contains("\"minecraft:biome\""),
                    fid + " feature JSON must NEVER embed minecraft:biome (Audit68 crash guard)");
            JsonObject fObj = JsonParser.parseString(fRaw).getAsJsonObject();
            assertTrue(fObj.has("type"), fid + " missing feature type");

            for (String bid : ModFloraV3.ALL_BLOCK_IDS) {
                if (fRaw.contains("\"latexcraft:" + bid + "\"")) {
                    coveredBlocks.add(bid);
                }
            }

            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            JsonObject pfObj = JsonParser.parseString(pfRaw).getAsJsonObject();
            assertEquals("latexcraft:" + fid, pfObj.get("feature").getAsString());
            JsonArray pl = pfObj.getAsJsonArray("placement");
            int heightIdx = -1;
            int biomeIdx = -1;
            for (int i = 0; i < pl.size(); i++) {
                String t = pl.get(i).getAsJsonObject().get("type").getAsString();
                if (heightIdx < 0 && ("minecraft:heightmap".equals(t) || "minecraft:height_range".equals(t))) {
                    heightIdx = i;
                }
                if ("minecraft:biome".equals(t)) {
                    biomeIdx = i;
                }
            }
            assertTrue(heightIdx >= 0 && biomeIdx > heightIdx,
                    fid + " placed_feature must run heightmap/height_range strictly BEFORE minecraft:biome");
        }

        // Every single one of all 38 flora blocks must appear in worldgen!
        for (String bid : ModFloraV3.ALL_BLOCK_IDS) {
            assertTrue(coveredBlocks.contains(bid), "Flora block missing from V3 worldgen features: " + bid);
        }

        // All 4 aquatic worldgen features MUST handle all 4 fluids with exact waterlogged/latex_fluid properties!
        for (String afid : ModFloraV3.AQUATIC_WORLDGEN_FEATURE_IDS) {
            String fRaw = readUtf8NoBom(dataRoot.resolve("worldgen/feature/" + afid + ".json"));
            String pfRaw = readUtf8NoBom(dataRoot.resolve("worldgen/placed_feature/" + afid + ".json"));
            for (String fluid : ALL_FOUR_FLUIDS) {
                assertTrue(fRaw.contains("\"" + fluid + "\""), afid + " feature missing fluid branch " + fluid);
                assertTrue(pfRaw.contains("\"" + fluid + "\""), afid + " placed_feature missing fluid " + fluid);
            }
            assertTrue(fRaw.contains("\"waterlogged\": \"true\""), afid + " missing waterlogged=true for water");
            assertTrue(fRaw.contains("\"waterlogged\": \"false\""), afid + " missing waterlogged=false for latex fluids");
            for (String lf : List.of("none", "black_latex", "white_latex", "liquid_goo")) {
                assertTrue(fRaw.contains("\"latex_fluid\": \"" + lf + "\""),
                        afid + " missing latex_fluid=" + lf);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 7. V3 Fragment Schema & 100% EN/IT Parity
    // -------------------------------------------------------------------------

    @Test
    void v3FragmentMatchesSchemaAndHasFullEnItLocalizationParity() throws IOException {
        JsonObject frag = parseObj(fragmentPath);
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc1-flora-36var", frag.get("worker").getAsString());

        JsonArray boots = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boots.size());
        assertEquals("com.latexcraft.v3.blocks.flora.ModFloraV3",
                boots.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray creative = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("flora");
        assertEquals(38, creative.size());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key mismatch");
        assertEquals(38, en.size());

        for (String id : ModFloraV3.ALL_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank(), "Missing EN lang: " + key);
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank(), "Missing IT lang: " + key);
            assertNotEquals(en.get(key).getAsString(), it.get(key).getAsString(),
                    "IT translation should be localized into Italian: " + key);
        }

        // Verify singular MC 26.4 tag folders only
        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains(":blocks/") || tagKey.contains(":items/"),
                    "Legacy plural tag key forbidden: " + tagKey);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static StateDefinition<Block, BlockState> buildStateDef(boolean stacked, boolean wallFacing) {
        StateDefinition.Builder<Block, BlockState> builder = new StateDefinition.Builder<>(Blocks.AIR);
        builder.add(LatexFluidLoggable.WATERLOGGED, LatexFluidLoggable.LATEX_FLUID);
        if (stacked) {
            builder.add(V3StackedAquaticFloraBlock.PART);
        }
        if (wallFacing) {
            builder.add(V3ShelfFungusBlock.FACING);
        }
        return builder.create(Block::defaultBlockState, BlockState::new);
    }

    private static java.lang.reflect.Method findMethod(Class<?> cls, String name, Class<?>... params)
            throws NoSuchMethodException {
        Class<?> cur = cls;
        while (cur != null) {
            try {
                return cur.getDeclaredMethod(name, params);
            } catch (NoSuchMethodException ignored) {
                cur = cur.getSuperclass();
            }
        }
        throw new NoSuchMethodException(cls.getName() + "#" + name);
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseObj(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }

    private static void assertZeroAxisAlignedOverlaps(String modelName, JsonArray elems) {
        List<double[]> boxes = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            JsonObject e = elems.get(i).getAsJsonObject();
            if (e.has("rotation")) {
                continue;
            }
            JsonArray f = e.getAsJsonArray("from");
            JsonArray t = e.getAsJsonArray("to");
            double fx = f.get(0).getAsDouble(), fy = f.get(1).getAsDouble(), fz = f.get(2).getAsDouble();
            double tx = t.get(0).getAsDouble(), ty = t.get(1).getAsDouble(), tz = t.get(2).getAsDouble();
            if (Math.abs(tx - fx) < 0.01 || Math.abs(ty - fy) < 0.01 || Math.abs(tz - fz) < 0.01) {
                continue;
            }
            for (double[] prev : boxes) {
                double ox = Math.min(tx, prev[3]) - Math.max(fx, prev[0]);
                double oy = Math.min(ty, prev[4]) - Math.max(fy, prev[1]);
                double oz = Math.min(tz, prev[5]) - Math.max(fz, prev[2]);
                assertFalse(ox > 0.02 && oy > 0.02 && oz > 0.02,
                        "AABB Z-fighting overlap in " + modelName + " element #" + i);
            }
            boxes.add(new double[]{fx, fy, fz, tx, ty, tz});
        }
    }

    private static LevelAccessor createLevelProxy(
            AtomicReference<BlockState> writtenState,
            AtomicReference<Fluid> scheduledFluid,
            BlockState defaultNeighborState
    ) {
        return (LevelAccessor) Proxy.newProxyInstance(
                FloraV3Test.class.getClassLoader(),
                new Class<?>[]{LevelAccessor.class},
                (proxy, method, args) -> {
                    String name = method.getName();
                    if ("isClientSide".equals(name)) {
                        return false;
                    }
                    if ("setBlockAndUpdate".equals(name) || "setBlock".equals(name)) {
                        if (args != null && args.length >= 2 && args[1] instanceof BlockState st) {
                            writtenState.set(st);
                        }
                        return true;
                    }
                    if ("scheduleTick".equals(name) && args != null && args.length >= 2 && args[1] instanceof Fluid fl) {
                        scheduledFluid.set(fl);
                        return null;
                    }
                    if ("getBlockState".equals(name)) {
                        return defaultNeighborState;
                    }
                    if ("getFluidState".equals(name)) {
                        return defaultNeighborState.getFluidState();
                    }
                    if ("isOutsideBuildHeight".equals(name)) {
                        return false;
                    }
                    if ("destroyBlock".equals(name)) {
                        return true;
                    }
                    Class<?> rt = method.getReturnType();
                    if (rt == boolean.class) return false;
                    if (rt == int.class) return 0;
                    if (rt == long.class) return 0L;
                    if (rt == float.class) return 0.0F;
                    if (rt == double.class) return 0.0;
                    return null;
                }
        );
    }
}
