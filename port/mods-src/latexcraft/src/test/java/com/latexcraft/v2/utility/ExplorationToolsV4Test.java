package com.latexcraft.v2.utility;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.utility.ExplorationToolsMath.CompassOctant;
import com.latexcraft.v2.utility.ExplorationToolsMath.Vec3Point;
import com.latexcraft.v2.utility.ModExplorationToolsV4.MegaDungeonTarget;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.62 Track L ({@link ModExplorationToolsV4}):
 * {@code abyssal_structure_compass}, {@code obsidian_resonance_obelisk}, and
 * {@code resonance_return_shard}.
 */
class ExplorationToolsV4Test {

    private static final List<String> EXPECTED_MEGA_DUNGEONS = List.of(
            "mega_sunken_sovereign_basilica",
            "mega_abyssal_brood_hive",
            "mega_prime_containment_nexus",
            "mega_crimson_seraph_sanctuary",
            "mega_grand_latex_refinery_complex",
            "mega_abyssal_labyrinth_vault",
            "mega_obsidian_empress_palace",
            "mega_vulcanized_titan_foundry",
            "mega_abyssal_trench_cathedral",
            "mega_prismatic_geode_nexus",
            "mega_velvet_imperial_palace",
            "mega_obsidian_eclipse_citadel",
            "mega_velvet_abyss_sanctum",
            "mega_bioluminescent_geode_basilica",
            "mega_obsidian_sovereign_colosseum"
    );

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui",
            "ground",
            "fixed",
            "head",
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "firstperson_righthand",
            "firstperson_lefthand"
    );

    private static final Pattern BARE_PERCENT_PATTERN = Pattern.compile("%(?![%s])");

    private static Path moduleRoot;
    private static Path mainRes;
    private static Path testRes;
    private static Path utilityJavaDir;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        mainRes = moduleRoot.resolve(Path.of("src", "main", "resources"));
        testRes = moduleRoot.resolve(Path.of("src", "test", "resources"));
        utilityJavaDir = moduleRoot.resolve(Path.of("src", "main", "java", "com", "latexcraft", "v2", "utility"));
    }

    @Test
    void standaloneRegistrationContractAndAllSixMegaDungeonsAreValid() {
        assertEquals(List.of("obsidian_resonance_obelisk"), ModExplorationToolsV4.REGISTERED_BLOCK_IDS);
        assertEquals(
                List.of("abyssal_structure_compass", "obsidian_resonance_obelisk", "resonance_return_shard"),
                ModExplorationToolsV4.REGISTERED_ITEM_IDS
        );
        assertEquals(EXPECTED_MEGA_DUNGEONS, ModExplorationToolsV4.MEGA_DUNGEON_IDS);
        assertEquals(15, MegaDungeonTarget.values().length);

        // Verify all 6 target Mega-Dungeon structure JSONs exist in resources
        Path structDir = mainRes.resolve(Path.of("data", "latexcraft", "worldgen", "structure"));
        for (MegaDungeonTarget target : MegaDungeonTarget.values()) {
            assertTrue(Files.isRegularFile(structDir.resolve(target.structureId() + ".json")),
                    "Missing target Mega-Dungeon structure JSON: " + target.structureId());
            assertEquals("latexcraft:" + target.structureId(), target.structureKey().identifier().toString());
        }

        // Verify zero collisions with v1 IDs and wired into ModIdsV2
        Set<String> v1Ids = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        Set<String> v2Items = new HashSet<>(ModIdsV2.ALL_V2_ITEM_IDS);
        for (String id : ModExplorationToolsV4.REGISTERED_ITEM_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid ID: " + id);
            assertFalse(v1Ids.contains(id), "ID collision with v1 registry ID: " + id);
            assertTrue(v2Items.contains(id), "Expected exploration tool wired into ModIdsV2: " + id);
        }

        // Verify standalone register(DeferredRegister.Blocks, DeferredRegister.Items)
        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModIdsV2.MOD_ID);
        ModExplorationToolsV4.RegisteredExplorationTools reg = ModExplorationToolsV4.register(blocks, items);
        assertNotNull(reg);
        assertEquals(reg, ModExplorationToolsV4.getRegistered());
        assertEquals(1, reg.blocksAsList().size());
        assertEquals(3, reg.itemsAsList().size());
        assertEquals("latexcraft:obsidian_resonance_obelisk", reg.obsidianResonanceObelisk().getId().toString());
        assertEquals("latexcraft:obsidian_resonance_obelisk", reg.obsidianResonanceObeliskItem().getId().toString());
        assertEquals("latexcraft:abyssal_structure_compass", reg.abyssalStructureCompass().getId().toString());
        assertEquals("latexcraft:resonance_return_shard", reg.resonanceReturnShard().getId().toString());
    }

    @Test
    void pureJavaMathHandlesCompassOctantsCyclingDistanceBeamAndOffsets() {
        // Target cycling wrap-around
        assertEquals(1, ExplorationToolsMath.cycleTargetIndex(0, 6));
        assertEquals(0, ExplorationToolsMath.cycleTargetIndex(5, 6));
        assertEquals(0, ExplorationToolsMath.cycleTargetIndex(-1, 6));
        assertEquals(MegaDungeonTarget.SUNKEN_SOVEREIGN_BASILICA, MegaDungeonTarget.byIndex(15));
        assertEquals(MegaDungeonTarget.OBSIDIAN_SOVEREIGN_COLOSSEUM, MegaDungeonTarget.byIndex(-1));

        // Distance
        assertEquals(0, ExplorationToolsMath.computeHorizontalDistance(10, -20, 10, -20));
        assertEquals(5, ExplorationToolsMath.computeHorizontalDistance(0, 0, 3, 4));
        assertEquals(500, ExplorationToolsMath.computeHorizontalDistance(-200, 100, 100, 500));

        // All 8 Minecraft compass octants (-Z=North, +X=East, +Z=South, -X=West)
        assertEquals(CompassOctant.NORTH, ExplorationToolsMath.computeCompassOctant(0.0, -100.0));
        assertEquals(CompassOctant.NORTHEAST, ExplorationToolsMath.computeCompassOctant(100.0, -100.0));
        assertEquals(CompassOctant.EAST, ExplorationToolsMath.computeCompassOctant(100.0, 0.0));
        assertEquals(CompassOctant.SOUTHEAST, ExplorationToolsMath.computeCompassOctant(100.0, 100.0));
        assertEquals(CompassOctant.SOUTH, ExplorationToolsMath.computeCompassOctant(0.0, 100.0));
        assertEquals(CompassOctant.SOUTHWEST, ExplorationToolsMath.computeCompassOctant(-100.0, 100.0));
        assertEquals(CompassOctant.WEST, ExplorationToolsMath.computeCompassOctant(-100.0, 0.0));
        assertEquals(CompassOctant.NORTHWEST, ExplorationToolsMath.computeCompassOctant(-100.0, -100.0));
        assertEquals(CompassOctant.NORTH, ExplorationToolsMath.computeCompassOctant(0.0, 0.0));
        assertEquals(CompassOctant.NORTH, ExplorationToolsMath.computeCompassOctant(Double.NaN, 1.0));

        // Guiding particle beam advances cleanly toward target without NaN
        Vec3Point mid = ExplorationToolsMath.sampleGuidingBeamPoint(0.0, 64.0, 0.0, 100.0, 0.0, 11, 24, 14.0);
        Vec3Point end = ExplorationToolsMath.sampleGuidingBeamPoint(0.0, 64.0, 0.0, 100.0, 0.0, 23, 24, 14.0);
        assertTrue(Double.isFinite(mid.x()) && Double.isFinite(mid.y()) && Double.isFinite(mid.z()));
        assertTrue(mid.x() > 0.0 && end.x() > mid.x() && end.x() <= 14.001);
        assertEquals(0.0, end.z(), 1e-6);

        // Zero-distance overhead beam fallback
        Vec3Point overhead = ExplorationToolsMath.sampleGuidingBeamPoint(5.0, 64.0, 5.0, 5.0, 5.0, 10, 24, 14.0);
        assertEquals(5.0, overhead.x(), 1e-6);
        assertTrue(overhead.y() > 64.5);

        assertEquals(9, ExplorationToolsMath.OBELISK_LANDING_OFFSETS.size());
    }

    @Test
    void javaImplementationsEnforceCooldownsWaterloggingZeroGcAndServerSafety() throws IOException {
        assertEquals(200, AbyssalStructureCompassItem.LOCATE_COOLDOWN_TICKS);
        assertEquals(12, ObsidianResonanceObeliskBlock.LIGHT_LEVEL);
        assertEquals(600, ResonanceReturnShardItem.RETURN_COOLDOWN_TICKS);

        List<String> files = List.of(
                "ExplorationToolsMath.java",
                "AbyssalStructureCompassItem.java",
                "ObsidianResonanceObeliskBlock.java",
                "ResonanceReturnShardItem.java",
                "ModExplorationToolsV4.java"
        );
        for (String fname : files) {
            String src = Files.readString(utilityJavaDir.resolve(fname), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), fname + " must remain dedicated-server safe");
        }

        String compassSrc = Files.readString(utilityJavaDir.resolve("AbyssalStructureCompassItem.java"), StandardCharsets.UTF_8);
        assertTrue(compassSrc.contains("findNearestMapStructure("));
        assertTrue(compassSrc.contains("private static final DustParticleOptions BEAM_PURPLE"));

        String obeliskSrc = Files.readString(utilityJavaDir.resolve("ObsidianResonanceObeliskBlock.java"), StandardCharsets.UTF_8);
        assertTrue(obeliskSrc.contains("implements SimpleWaterloggedBlock"));
        assertTrue(obeliskSrc.contains("return Shapes.empty();"));
        assertTrue(obeliskSrc.contains("protected boolean useShapeForLightOcclusion(BlockState state)"));
        assertTrue(obeliskSrc.contains("Player.PERSISTED_NBT_TAG"));
        int animIdx = obeliskSrc.indexOf("public void animateTick(");
        assertTrue(animIdx > 0);
        assertFalse(obeliskSrc.substring(animIdx).contains("new DustParticleOptions"),
                "ObsidianResonanceObeliskBlock.animateTick must reuse static DustParticleOptions");

        String shardSrc = Files.readString(utilityJavaDir.resolve("ResonanceReturnShardItem.java"), StandardCharsets.UTF_8);
        assertTrue(shardSrc.contains("serverPlayer.teleportTo("));
        assertTrue(shardSrc.contains("instanceof ObsidianResonanceObeliskBlock"));
    }

    @Test
    void modelsBlockstateItemsStudioLabPbrAndZeroZFightingPassStrictChecks() throws IOException {
        // 1. Obelisk blockstate
        JsonObject bs = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "blockstates", "obsidian_resonance_obelisk.json")));
        JsonObject variants = bs.getAsJsonObject("variants");
        Map<String, Integer> expectedY = Map.of(
                "facing=north", 0,
                "facing=east", 90,
                "facing=south", 180,
                "facing=west", 270
        );
        assertEquals(expectedY.keySet(), variants.keySet());
        for (var e : expectedY.entrySet()) {
            JsonObject v = variants.getAsJsonObject(e.getKey());
            assertEquals("latexcraft:block/obsidian_resonance_obelisk", v.get("model").getAsString());
            assertEquals(e.getValue().intValue(), v.has("y") ? v.get("y").getAsInt() : 0);
        }

        // 2. All 3 sculpted 3D JSON models (<= 36 elements, 0 overlaps, 0 Z-fighting)
        verify3dModel("obsidian_resonance_obelisk",
                mainRes.resolve(Path.of("assets", "latexcraft", "models", "block", "obsidian_resonance_obelisk.json")));
        verify3dModel("abyssal_structure_compass",
                mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", "abyssal_structure_compass.json")));
        verify3dModel("resonance_return_shard",
                mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", "resonance_return_shard.json")));

        // 3. MC 26.4 items/*.json & calibrated 8-slot models/item/*.json
        for (String id : ModExplorationToolsV4.REGISTERED_ITEM_IDS) {
            JsonObject itemDef = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "items", id + ".json")));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + id, modelObj.get("model").getAsString());

            JsonObject itemModel = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "models", "item", id + ".json")));
            JsonObject display = itemModel.getAsJsonObject("display");
            assertNotNull(display, id + " missing display calibration");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), id + " missing display slot: " + slot);
            }
        }

        // 4. Block Studio LabPBR 1.3 textures (64x64, neutral mean, 0 transparent emissive leaks)
        Path btex = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "block"));
        for (String stem : List.of("obsidian_resonance_obelisk_body", "obsidian_resonance_obelisk_crystal")) {
            BufferedImage diff = ImageIO.read(btex.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(btex.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(btex.resolve(stem + "_s.png").toFile());
            assertNotNull(diff);
            assertNotNull(norm);
            assertNotNull(spec);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());
            verifyStudioLabPbr(stem, diff, norm, spec);
        }

        // 5. Item 32x32 opaque Bliss-safe textures
        Path itex = mainRes.resolve(Path.of("assets", "latexcraft", "textures", "item"));
        for (String stem : List.of("abyssal_structure_compass", "resonance_return_shard")) {
            BufferedImage img = ImageIO.read(itex.resolve(stem + ".png").toFile());
            assertNotNull(img);
            assertEquals(32, img.getWidth());
            assertEquals(32, img.getHeight());
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = img.getRGB(x, y);
                    assertEquals(255, (argb >>> 24) & 0xFF, stem + " item texture must be opaque");
                    assertTrue(((argb >>> 16) & 0xFF) <= 235);
                    assertTrue(((argb >>> 8) & 0xFF) <= 235);
                    assertTrue((argb & 0xFF) <= 235);
                }
            }
        }
    }

    @Test
    void lootTableRecipesAndBilingualLangFragmentMeetMc264Standards() throws IOException {
        // Obelisk loot table (singular 'condition')
        JsonObject lt = readJsonNoBom(mainRes.resolve(
                Path.of("data", "latexcraft", "loot_table", "blocks", "obsidian_resonance_obelisk.json")));
        assertEquals("minecraft:block", lt.get("type").getAsString());
        assertEquals("latexcraft:blocks/obsidian_resonance_obelisk", lt.get("random_sequence").getAsString());
        JsonObject pool = lt.getAsJsonArray("pools").get(0).getAsJsonObject();
        assertTrue(pool.has("condition") && !pool.has("conditions"));
        assertEquals("minecraft:survives_explosion", pool.getAsJsonObject("condition").get("type").getAsString());
        assertEquals("latexcraft:obsidian_resonance_obelisk",
                pool.getAsJsonArray("entries").get(0).getAsJsonObject().get("name").getAsString());

        // All 3 MC 26.4 crafting recipes
        for (String id : ModExplorationToolsV4.REGISTERED_ITEM_IDS) {
            JsonObject rc = readJsonNoBom(mainRes.resolve(Path.of("data", "latexcraft", "recipe", "v62_" + id + ".json")));
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            assertEquals("latexcraft:" + id, rc.getAsJsonObject("result").get("id").getAsString());
            for (var ke : rc.getAsJsonObject("key").entrySet()) {
                assertTrue(ke.getValue().isJsonPrimitive() && ke.getValue().getAsJsonPrimitive().isString());
            }
        }

        // Bilingual EN/IT lang fragment (100% parity, placeholder parity, 0 BOM, 0 bare %)
        JsonObject lang = readJsonNoBom(testRes.resolve(Path.of("_fragments", "_v62_explore_lang.json")));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch");
        assertTrue(en.size() >= 30, "Expected complete EN/IT fragment (>=30 keys), found " + en.size());

        // Must cover block, 2 items, all 10 Mega-Dungeons (in shared EN/IT), and all 8 compass directions
        assertTrue(en.has("block.latexcraft.obsidian_resonance_obelisk"));
        assertTrue(en.has("item.latexcraft.abyssal_structure_compass"));
        assertTrue(en.has("item.latexcraft.resonance_return_shard"));
        JsonObject sharedEn = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "lang", "en_us.json")));
        JsonObject sharedIt = readJsonNoBom(mainRes.resolve(Path.of("assets", "latexcraft", "lang", "it_it.json")));
        for (MegaDungeonTarget target : MegaDungeonTarget.values()) {
            assertTrue(sharedEn.has(target.nameKey()), "Missing EN dungeon key: " + target.nameKey());
            assertTrue(sharedIt.has(target.nameKey()), "Missing IT dungeon key: " + target.nameKey());
        }
        for (CompassOctant octant : CompassOctant.values()) {
            assertTrue(en.has(octant.langKey()), "Missing EN direction key: " + octant.langKey());
        }

        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertFalse(BARE_PERCENT_PATTERN.matcher(enVal).find(), "Unescaped % in EN: " + key);
            assertFalse(BARE_PERCENT_PATTERN.matcher(itVal).find(), "Unescaped % in IT: " + key);
            assertEquals(countToken(enVal, "%s"), countToken(itVal, "%s"),
                    "Format placeholder count mismatch between EN and IT for " + key);
            assertFalse(enVal.equals(itVal), "Italian entry not localized for " + key);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static int countToken(String text, String token) {
        int count = 0;
        int idx = 0;
        while ((idx = text.indexOf(token, idx)) >= 0) {
            count++;
            idx += token.length();
        }
        return count;
    }

    private static void verify3dModel(String name, Path path) throws IOException {
        JsonObject model = readJsonNoBom(path);
        JsonObject textures = model.getAsJsonObject("textures");
        JsonArray elements = model.getAsJsonArray("elements");
        assertNotNull(textures);
        assertNotNull(elements);
        assertTrue(elements.size() >= 10 && elements.size() <= 36, name + " element count out of [10..36]");

        List<double[]> unrotFrom = new ArrayList<>();
        List<double[]> unrotTo = new ArrayList<>();
        List<JsonObject> unrotElems = new ArrayList<>();
        for (JsonElement raw : elements) {
            JsonObject el = raw.getAsJsonObject();
            double[] f = readVec3(el.getAsJsonArray("from"));
            double[] t = readVec3(el.getAsJsonArray("to"));
            for (int a = 0; a < 3; a++) {
                assertTrue(f[a] >= 0.0 && f[a] < t[a] && t[a] <= 16.0);
            }
            if (el.has("rotation")) {
                double ang = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                assertTrue(VALID_MC_ROTATIONS.contains(ang), name + " invalid rotation: " + ang);
            } else {
                unrotFrom.add(f);
                unrotTo.add(t);
                unrotElems.add(el);
            }
            for (var fe : el.getAsJsonObject("faces").entrySet()) {
                String ref = fe.getValue().getAsJsonObject().get("texture").getAsString();
                assertTrue(ref.startsWith("#") && textures.has(ref.substring(1)));
            }
        }
        for (int i = 0; i < unrotElems.size(); i++) {
            for (int j = i + 1; j < unrotElems.size(); j++) {
                double ox = Math.min(unrotTo.get(i)[0], unrotTo.get(j)[0]) - Math.max(unrotFrom.get(i)[0], unrotFrom.get(j)[0]);
                double oy = Math.min(unrotTo.get(i)[1], unrotTo.get(j)[1]) - Math.max(unrotFrom.get(i)[1], unrotFrom.get(j)[1]);
                double oz = Math.min(unrotTo.get(i)[2], unrotTo.get(j)[2]) - Math.max(unrotFrom.get(i)[2], unrotFrom.get(j)[2]);
                assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4, name + " AABB overlap (" + i + "," + j + ")");
            }
        }
        List<FaceQuad> quads = collectFaceQuads(unrotElems, unrotFrom, unrotTo);
        for (int i = 0; i < quads.size(); i++) {
            FaceQuad a = quads.get(i);
            for (int j = i + 1; j < quads.size(); j++) {
                FaceQuad b = quads.get(j);
                if (a.elemIdx == b.elemIdx || a.axis != b.axis) {
                    continue;
                }
                if (Math.abs(a.coord - b.coord) <= 0.05) {
                    double o1 = Math.min(a.max1, b.max1) - Math.max(a.min1, b.min1);
                    double o2 = Math.min(a.max2, b.max2) - Math.max(a.min2, b.min2);
                    assertFalse(o1 > 1e-4 && o2 > 1e-4, name + " coplanar Z-fighting");
                }
            }
        }
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private record FaceQuad(int elemIdx, int axis, double coord,
                            double min1, double max1, double min2, double max2) {}

    private static List<FaceQuad> collectFaceQuads(
            List<JsonObject> elems,
            List<double[]> froms,
            List<double[]> tos
    ) {
        List<FaceQuad> out = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            double[] f = froms.get(i);
            double[] t = tos.get(i);
            for (String face : elems.get(i).getAsJsonObject("faces").keySet()) {
                int axis = switch (face) {
                    case "west", "east" -> 0;
                    case "down", "up" -> 1;
                    default -> 2;
                };
                boolean maxSide = face.equals("east") || face.equals("up") || face.equals("south");
                double coord = maxSide ? t[axis] : f[axis];
                int a1 = (axis == 0) ? 1 : 0;
                int a2 = (axis == 2) ? 1 : 2;
                out.add(new FaceQuad(i, axis, coord, f[a1], t[a1], f[a2], t[a2]));
            }
        }
        return out;
    }

    private static void verifyStudioLabPbr(String stem, BufferedImage diff, BufferedImage norm, BufferedImage spec) {
        int count = 64 * 64;
        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        for (int y = 0; y < 64; y++) {
            for (int x = 0; x < 64; x++) {
                int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;
                int nArgb = norm.getRGB(x, y);
                int na = (nArgb >>> 24) & 0xFF;
                int nr = (nArgb >>> 16) & 0xFF;
                int ng = (nArgb >>> 8) & 0xFF;
                int nb = nArgb & 0xFF;
                assertTrue(nr >= 104 && nr <= 152);
                assertTrue(ng >= 104 && ng <= 152);
                assertTrue(nb >= 215);
                assertTrue(na >= 190);
                sumR += nr;
                sumG += ng;
                sumR2 += (double) nr * nr;
                sumG2 += (double) ng * ng;

                int sArgb = spec.getRGB(x, y);
                int sa = (sArgb >>> 24) & 0xFF;
                int sr = (sArgb >>> 16) & 0xFF;
                int sg = (sArgb >>> 8) & 0xFF;
                assertTrue(sa >= 1);
                assertTrue(sg <= 254);
                assertFalse(dA == 0 && sa < 255, stem + " transparent pixel emissive leak");
                if (sg >= 230) {
                    assertTrue(sr <= 185, stem + " metallic R > 185: " + sr);
                }
            }
        }
        double meanR = sumR / count;
        double meanG = sumG / count;
        double stdR = Math.sqrt(Math.max(0.0, sumR2 / count - meanR * meanR));
        double stdG = Math.sqrt(Math.max(0.0, sumG2 / count - meanG * meanG));
        assertTrue(Math.abs(meanR - 127.5) <= 2.5 && Math.abs(meanG - 127.5) <= 2.5, stem + " normal mean drift");
        assertTrue(stdR <= 10.0 && stdG <= 10.0, stem + " normal std > 10.0");
    }

    private static JsonObject readJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
