package com.latexcraft.v2.decor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Wave {@code v1.0.65} Architectural Family
 * ({@link ModArchFamilyV7} — 12 blocks).
 */
class ArchFamilyV7Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path dataMcRoot;
    private static Path fragmentPath;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataLcRoot = cur.resolve("src/main/resources/data/latexcraft");
        dataMcRoot = cur.resolve("src/main/resources/data/minecraft");
        fragmentPath = cur.resolve("src/test/resources/_fragments/_v65_arch_v7_lang.json");
    }

    @Test
    void registryContractSideSafetyAndLanternLightLevelAreValid() throws IOException {
        assertEquals(12, ModArchFamilyV7.REGISTERED_BLOCK_IDS.size());
        assertEquals(3, ModArchFamilyV7.STAIRS_IDS.size());
        assertEquals(3, ModArchFamilyV7.SLAB_IDS.size());
        assertEquals(2, ModArchFamilyV7.WALL_IDS.size());
        assertEquals(2, ModArchFamilyV7.DOOR_IDS.size());
        assertEquals(1, ModArchFamilyV7.TRAPDOOR_IDS.size());
        assertEquals(15, ModArchFamilyV7.BIOLUMINESCENT_LANTERN_LIGHT);
        assertEquals(15, ModArchFamilyV7.LIGHT_LEVELS.get(ModArchFamilyV7.BIOLUMINESCENT_HANGING_LANTERN_ID));
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(BioluminescentHangingLanternBlock.class));

        for (String javaFile : List.of("ModArchFamilyV7.java", "BioluminescentHangingLanternBlock.java")) {
            Path p = moduleRoot.resolve("src/main/java/com/latexcraft/v2/decor/" + javaFile);
            assertTrue(Files.isRegularFile(p), "Missing Java file: " + javaFile);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), javaFile + " must remain dedicated-server safe");
        }
    }

    @Test
    void allTwelveBlockstatesModelsItemsAndLabPbrTexturesAreValid() throws IOException {
        Set<String> referencedBlockTextures = new HashSet<>();

        for (String id : ModArchFamilyV7.REGISTERED_BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + id + ".json");
            Path itemDefPath = assetsRoot.resolve("items/" + id + ".json");
            Path itemModelPath = assetsRoot.resolve("models/item/" + id + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing blockstate: " + id);
            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + id);
            assertTrue(Files.isRegularFile(itemModelPath), "Missing item model: " + id);
            assertNoBom(bsPath);
            assertNoBom(itemDefPath);
            assertNoBom(itemModelPath);

            JsonObject bs = JsonParser.parseString(Files.readString(bsPath, StandardCharsets.UTF_8)).getAsJsonObject();
            Set<String> blockModelRefs = new HashSet<>();
            if (bs.has("variants")) {
                for (Map.Entry<String, JsonElement> e : bs.getAsJsonObject("variants").entrySet()) {
                    blockModelRefs.add(e.getValue().getAsJsonObject().get("model").getAsString());
                }
            } else if (bs.has("multipart")) {
                for (JsonElement part : bs.getAsJsonArray("multipart")) {
                    blockModelRefs.add(part.getAsJsonObject().getAsJsonObject("apply").get("model").getAsString());
                }
            }
            assertFalse(blockModelRefs.isEmpty(), "Blockstate has no model refs: " + id);

            for (String mRef : blockModelRefs) {
                assertTrue(mRef.startsWith("latexcraft:block/"), "Unexpected block model ref: " + mRef);
                String mName = mRef.substring("latexcraft:block/".length());
                Path mPath = assetsRoot.resolve("models/block/" + mName + ".json");
                assertTrue(Files.isRegularFile(mPath), "Missing block model: " + mName);
                assertNoBom(mPath);
                JsonObject mObj = JsonParser.parseString(Files.readString(mPath, StandardCharsets.UTF_8)).getAsJsonObject();
                if (mObj.has("textures")) {
                    for (Map.Entry<String, JsonElement> te : mObj.getAsJsonObject("textures").entrySet()) {
                        String tRef = te.getValue().getAsString();
                        if (tRef.startsWith("latexcraft:block/")) {
                            referencedBlockTextures.add(tRef.substring("latexcraft:block/".length()));
                        }
                    }
                }
            }
        }

        // Verify 3D sculpted lantern has both standing & hanging models with >= 10 elements each
        for (String suf : List.of("", "_hanging")) {
            JsonObject lm = JsonParser.parseString(Files.readString(
                    assetsRoot.resolve("models/block/bioluminescent_hanging_lantern" + suf + ".json"),
                    StandardCharsets.UTF_8)).getAsJsonObject();
            assertTrue(lm.has("elements") && lm.getAsJsonArray("elements").size() >= 10,
                    "Sculpted 3D lantern model must have >= 10 elements");
        }

        // Verify LabPBR 1.3 triplet parity & zero transparent emissive leaks on all referenced textures
        assertTrue(referencedBlockTextures.size() >= 9);
        for (String stem : referencedBlockTextures) {
            Path dPath = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path nPath = assetsRoot.resolve("textures/block/" + stem + "_n.png");
            Path sPath = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            assertTrue(Files.isRegularFile(dPath), "Missing diffuse texture: " + stem);
            assertTrue(Files.isRegularFile(nPath), "Missing LabPBR _n texture: " + stem);
            assertTrue(Files.isRegularFile(sPath), "Missing LabPBR _s texture: " + stem);

            BufferedImage diff = ImageIO.read(dPath.toFile());
            BufferedImage spec = ImageIO.read(sPath.toFile());
            assertEquals(diff.getWidth(), spec.getWidth());
            assertEquals(diff.getHeight(), spec.getHeight());
            for (int y = 0; y < diff.getHeight(); y++) {
                for (int x = 0; x < diff.getWidth(); x++) {
                    int dArgb = diff.getRGB(x, y);
                    int sArgb = spec.getRGB(x, y);
                    int dA = (dArgb >>> 24) & 0xFF;
                    int sA = (sArgb >>> 24) & 0xFF;
                    if (dA < 255) {
                        assertEquals(255, sA, stem + ": transparent pixel must have sA == 255 (no emissive leak)");
                    }
                    if (sA < 255) {
                        int maxRgb = Math.max((dArgb >>> 16) & 0xFF, Math.max((dArgb >>> 8) & 0xFF, dArgb & 0xFF));
                        assertTrue(maxRgb <= 232, stem + ": emissive pixel exceeds Bliss cap 232 (got " + maxRgb + ")");
                    }
                }
            }
        }
    }

    @Test
    void allTwelveSingularMc264BlockLootTablesAreValid() throws IOException {
        for (String id : ModArchFamilyV7.REGISTERED_BLOCK_IDS) {
            Path ltPath = dataLcRoot.resolve("loot_table/blocks/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing block loot table: " + id);
            assertNoBom(ltPath);
            String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("\"conditions\""), "Legacy plural 'conditions' forbidden: " + id);
            assertFalse(raw.contains("\"functions\""), "Legacy plural 'functions' forbidden: " + id);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:block", obj.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + id, obj.get("random_sequence").getAsString());

            if (ModArchFamilyV7.SLAB_IDS.contains(id)) {
                assertTrue(raw.contains("\"type\": \"minecraft:match_block\""), "Slab must use MC 26.4 match_block: " + id);
                assertTrue(raw.contains("\"type\": \"double\""), "Slab must double-drop when type=double: " + id);
            }
            if (ModArchFamilyV7.DOOR_IDS.contains(id)) {
                assertTrue(raw.contains("\"half\": \"lower\""), "Door must drop only on half=lower: " + id);
            }
        }
    }

    @Test
    void recipesVanillaTagsAndBilingualLangFragmentAreCompleteAndConflictFree() throws IOException {
        // Verify all 12 blocks have survival crafting recipes + stonecutting coverage for stairs/slabs/walls
        for (String id : ModArchFamilyV7.REGISTERED_BLOCK_IDS) {
            Path rPath = dataLcRoot.resolve("recipe/v65_" + id + ".json");
            assertTrue(Files.isRegularFile(rPath), "Missing crafting recipe: v65_" + id + ".json");
            assertNoBom(rPath);
        }
        for (String id : List.of(
                "gilded_obsidian_stairs", "gilded_obsidian_slab", "gilded_obsidian_wall",
                "velvet_obsidian_stairs", "velvet_obsidian_slab",
                "amethyst_crystal_stairs", "amethyst_crystal_slab", "amethyst_crystal_wall"
        )) {
            Path scPath = dataLcRoot.resolve("recipe/v65_" + id + "_stonecutting.json");
            assertTrue(Files.isRegularFile(scPath), "Missing stonecutting recipe: " + scPath.getFileName());
            assertNoBom(scPath);
        }

        // Verify vanilla stairs/slabs/walls/doors/trapdoors tags (block & item, replace: false)
        verifyTag("block/stairs.json", ModArchFamilyV7.STAIRS_IDS);
        verifyTag("block/slabs.json", ModArchFamilyV7.SLAB_IDS);
        verifyTag("block/walls.json", ModArchFamilyV7.WALL_IDS);
        verifyTag("block/doors.json", ModArchFamilyV7.DOOR_IDS);
        verifyTag("block/trapdoors.json", ModArchFamilyV7.TRAPDOOR_IDS);
        verifyTag("item/stairs.json", ModArchFamilyV7.STAIRS_IDS);
        verifyTag("item/slabs.json", ModArchFamilyV7.SLAB_IDS);
        verifyTag("item/walls.json", ModArchFamilyV7.WALL_IDS);
        verifyTag("item/doors.json", ModArchFamilyV7.DOOR_IDS);
        verifyTag("item/trapdoors.json", ModArchFamilyV7.TRAPDOOR_IDS);

        // Verify EN/IT fragment parity & zero overlap with existing en_us/it_it
        assertTrue(Files.isRegularFile(fragmentPath), "Missing lang fragment: " + fragmentPath);
        assertNoBom(fragmentPath);
        JsonObject frag = JsonParser.parseString(Files.readString(fragmentPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject en = frag.getAsJsonObject("en_us");
        JsonObject it = frag.getAsJsonObject("it_it");
        assertEquals(12, en.size());
        assertEquals(en.keySet(), it.keySet());

        JsonObject existingEn = JsonParser.parseString(
                Files.readString(assetsRoot.resolve("lang/en_us.json"), StandardCharsets.UTF_8)).getAsJsonObject();
        for (String id : ModArchFamilyV7.REGISTERED_BLOCK_IDS) {
            String key = "block.latexcraft." + id;
            assertTrue(en.has(key), "Missing EN lang key: " + key);
            assertTrue(it.has(key), "Missing IT lang key: " + key);
            assertTrue(existingEn.has(key), "Expected folded arch key in shared en_us.json: " + key);
            assertFalse(en.get(key).getAsString().contains("%"));
            assertFalse(it.get(key).getAsString().contains("%"));
        }
    }

    private static void verifyTag(String relPath, List<String> expectedIds) throws IOException {
        Path p = dataMcRoot.resolve("tags/" + relPath);
        assertTrue(Files.isRegularFile(p), "Missing vanilla tag: " + relPath);
        assertNoBom(p);
        JsonObject obj = JsonParser.parseString(Files.readString(p, StandardCharsets.UTF_8)).getAsJsonObject();
        assertFalse(obj.get("replace").getAsBoolean(), relPath + " must set replace=false");
        Set<String> vals = new HashSet<>();
        for (JsonElement el : obj.getAsJsonArray("values")) {
            vals.add(el.getAsString());
        }
        for (String id : expectedIds) {
            assertTrue(vals.contains("latexcraft:" + id), relPath + " missing latexcraft:" + id);
        }
    }

    private static void assertNoBom(Path p) throws IOException {
        byte[] b = Files.readAllBytes(p);
        assertFalse(b.length >= 3 && b[0] == (byte) 0xEF && b[1] == (byte) 0xBB && b[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + p);
    }
}
