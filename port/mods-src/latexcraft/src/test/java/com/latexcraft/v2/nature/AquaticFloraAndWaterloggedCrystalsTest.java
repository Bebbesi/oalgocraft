package com.latexcraft.v2.nature;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.flora.SculptedNaturalPropBlock;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.world.item.context.BlockPlaceContext;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone v1.0.61 verification suite locking in:
 * <ol>
 *   <li>Waterlogged crystal/spire/pebble/stalactite fix ({@link SimpleWaterloggedBlock} on
 *       {@link GroundFormationBlock}, {@link DrippingLatexStalactiteBlock}, and
 *       {@link SculptedNaturalPropBlock}).</li>
 *   <li>All 8 new Aquatic &amp; Exotic Dimension Flora/Geology blocks in
 *       {@link ModAquaticFloraV3}, their 64x64 LabPBR 1.3 textures, 0-Z-fight 3D models,
 *       MC 26.4 blockstates/items/loot/recipes, 4 inline worldgen feature pairs, and EN/IT +
 *       biome wiring fragments.</li>
 * </ol>
 */
class AquaticFloraAndWaterloggedCrystalsTest {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final List<String> FOUR_AQUATIC_FEATURES = List.of(
            "v61_aquatic_coral_anemone_bed",
            "v61_floating_lotus_lantern_patch",
            "v61_abyssal_kelp_vent_grove",
            "v61_weeping_crystal_curtain_hang"
    );

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        modRoot = cur;
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
        fragmentsDir = modRoot.resolve("src/test/resources/_fragments");
    }

    @Test
    void allCrystalSpirePebbleAndUnderwaterFloraBlocksImplementSimpleWaterloggedBlock() throws Exception {
        for (Class<?> cls : List.of(
                GroundFormationBlock.class,
                DrippingLatexStalactiteBlock.class,
                SculptedNaturalPropBlock.class,
                AquaticFloraBlock.class,
                WeepingCrystalCurtainBlock.class
        )) {
            assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(cls),
                    cls.getSimpleName() + " must implement SimpleWaterloggedBlock");
            assertNotNull(cls.getDeclaredField("WATERLOGGED"),
                    cls.getSimpleName() + " must declare WATERLOGGED property");
            assertNotNull(cls.getDeclaredMethod("getFluidState", BlockState.class),
                    cls.getSimpleName() + " must override getFluidState");
            assertNotNull(cls.getDeclaredMethod("getStateForPlacement", BlockPlaceContext.class),
                    cls.getSimpleName() + " must override getStateForPlacement");
            assertEquals(VoxelShape.class, cls.getDeclaredMethod("getOcclusionShape", BlockState.class).getReturnType());
            assertEquals(boolean.class, cls.getDeclaredMethod("useShapeForLightOcclusion", BlockState.class).getReturnType());
        }

        // Verify dripping_latex_stalactite.json maps all 4 (hanging x waterlogged) states!
        JsonObject stalBs = parseObj(assetsRoot.resolve("blockstates/dripping_latex_stalactite.json"));
        JsonObject variants = stalBs.getAsJsonObject("variants");
        for (String key : List.of(
                "hanging=true,waterlogged=false",
                "hanging=true,waterlogged=true",
                "hanging=false,waterlogged=false",
                "hanging=false,waterlogged=true"
        )) {
            assertTrue(variants.has(key), "dripping_latex_stalactite blockstate missing variant: " + key);
        }
    }

    @Test
    void modAquaticFloraV3Exposes8CanonicalIdsAndRegisterContract() throws Exception {
        assertEquals(8, ModAquaticFloraV3.REGISTERED_BLOCK_IDS.size());
        assertNotNull(ModAquaticFloraV3.class.getDeclaredMethod(
                "register", DeferredRegister.Blocks.class, DeferredRegister.Items.class));
        for (String id : List.of(
                "glowing_latex_coral_fan",
                "bioluminescent_sea_anemone",
                "weeping_crystal_curtain",
                "floating_lotus_lantern",
                "abyssal_kelp_frond",
                "pearlescent_shell_cluster",
                "volcanic_obsidian_vent_cap",
                "luminous_amber_stalagmite"
        )) {
            assertTrue(ModAquaticFloraV3.REGISTERED_BLOCK_IDS.contains(id), "Missing ID: " + id);
        }
    }

    @Test
    void all8AquaticBlocksHaveValidModelsLabPbrLootAndCollisionFreeRecipes() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");

        for (String id : ModAquaticFloraV3.REGISTERED_BLOCK_IDS) {
            assertTrue(Files.isRegularFile(assetsRoot.resolve("blockstates/" + id + ".json")));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + id + ".json")));

            JsonObject model = parseObj(assetsRoot.resolve("models/block/" + id + ".json"));
            JsonObject textures = model.getAsJsonObject("textures");
            assertNotNull(textures, "Missing textures map in " + id);
            assertTrue(model.has("elements") && !model.getAsJsonArray("elements").isEmpty());
            for (JsonElement el : model.getAsJsonArray("elements")) {
                JsonObject obj = el.getAsJsonObject();
                if (obj.has("rotation")) {
                    double angle = obj.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATIONS.contains(angle), "Invalid MC rotation in " + id + ": " + angle);
                }
                JsonObject faces = obj.getAsJsonObject("faces");
                assertNotNull(faces, "Element missing faces in " + id);
                for (Map.Entry<String, JsonElement> fe : faces.entrySet()) {
                    String tx = fe.getValue().getAsJsonObject().get("texture").getAsString();
                    assertTrue(tx.startsWith("#") && textures.has(tx.substring(1)),
                            "Invalid face texture ref " + tx + " in " + id);
                }
            }

            // Verify 64x64 diffuse + calm Studio LabPBR 1.3 _n & _s
            BufferedImage diff = ImageIO.read(texDir.resolve(id + ".png").toFile());
            BufferedImage norm = ImageIO.read(texDir.resolve(id + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(texDir.resolve(id + "_s.png").toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int n = norm.getRGB(x, y);
                    int r = (n >>> 16) & 0xFF, g = (n >>> 8) & 0xFF, b = n & 0xFF, a = (n >>> 24) & 0xFF;
                    assertTrue(r >= 104 && r <= 152 && g >= 104 && g <= 152, "Noisy _n RG in " + id);
                    assertTrue(b >= 215 && a >= 190, "Low _n B/A in " + id);

                    int s = spec.getRGB(x, y);
                    int sr = (s >>> 16) & 0xFF, sg = (s >>> 8) & 0xFF, sa = (s >>> 24) & 0xFF;
                    assertTrue(sa >= 160, "Invalid _s alpha in " + id);
                    if (sg >= 230) {
                        assertTrue(sr <= 185, "Harsh foil metal in " + id + ": R=" + sr);
                    }
                }
            }

            // MC 26.4 singular loot table
            Path lootPath = dataRoot.resolve("loot_table/blocks/" + id + ".json");
            String rawLoot = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(rawLoot.contains("\"conditions\"") || rawLoot.contains("\"functions\""),
                    "Legacy plural loot keys in " + id);
            JsonObject loot = JsonParser.parseString(rawLoot).getAsJsonObject();
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, loot.get("random_sequence").getAsString());
        }

        // Verify zero shapeless recipe collisions across ALL LatexCraft recipes
        Map<String, String> shapelessSeen = new HashMap<>();
        try (Stream<Path> walk = Files.list(dataRoot.resolve("recipe"))) {
            for (Path rp : walk.filter(p -> p.toString().endsWith(".json")).sorted().toList()) {
                JsonObject r = parseObj(rp);
                if ("minecraft:crafting_shapeless".equals(r.get("type").getAsString())) {
                    List<String> sorted = r.getAsJsonArray("ingredients").asList().stream()
                            .map(JsonElement::toString)
                            .sorted()
                            .toList();
                    String sig = String.join("|", sorted);
                    String prev = shapelessSeen.putIfAbsent(sig, rp.getFileName().toString());
                    assertEquals(null, prev,
                            "Shapeless recipe collision between " + rp.getFileName() + " and " + prev + ": " + sig);
                }
            }
        }
    }

    @Test
    void fourAquaticFeaturesAndLangBiomeFragmentsAreValidMc264AndParityComplete() throws IOException {
        for (String fid : FOUR_AQUATIC_FEATURES) {
            JsonObject feat = parseObj(dataRoot.resolve("worldgen/feature/" + fid + ".json"));
            assertTrue(feat.has("type"), "Feature missing type: " + fid);
            assertFalse(feat.has("config"), "MC 26.4 inline feature must not wrap in legacy 'config': " + fid);

            JsonObject placed = parseObj(dataRoot.resolve("worldgen/placed_feature/" + fid + ".json"));
            assertEquals("latexcraft:" + fid, placed.get("feature").getAsString());
            assertTrue(placed.getAsJsonArray("placement").size() >= 2);
            assertTrue(placed.toString().contains("minecraft:biome") || feat.toString().contains("minecraft:biome"),
                    "Missing minecraft:biome filter in placed_feature or inner feature: " + fid);
        }

        // Biome wiring fragment
        JsonObject wf = parseObj(fragmentsDir.resolve("_v61_aquatic_features.json"));
        JsonObject biomes = wf.getAsJsonObject("biomes");
        for (String b : List.of(
                "latexcraft:latex_basin",
                "latexcraft:pearlescent_latex_marsh",
                "latexcraft:bioluminescent_abyss_canyon"
        )) {
            assertTrue(biomes.has(b) && biomes.getAsJsonArray(b).size() >= 3, "Missing biome wiring: " + b);
        }

        // EN/IT lang fragment parity
        JsonObject lang = parseObj(fragmentsDir.resolve("_v61_aquatic_flora_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang fragment key mismatch");
        assertEquals(8, en.size());
        for (String id : ModAquaticFloraV3.REGISTERED_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key) && !en.get(key).getAsString().isBlank());
            assertTrue(it.has(key) && !it.get(key).getAsString().isBlank());
            assertFalse(en.get(key).getAsString().equals(it.get(key).getAsString()),
                    "IT name should be localized into natural Italian: " + key);
        }
    }

    private static JsonObject parseObj(Path p) throws IOException {
        assertTrue(Files.isRegularFile(p), "Missing JSON: " + p);
        byte[] raw = Files.readAllBytes(p);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM found in " + p);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
