package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.world.level.block.SimpleWaterloggedBlock;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Wave v1.0.63 V5 Mob Assets, 6 Spawn Eggs, 2 Apex Boss Trophies
 * + 2 Sculpted 3D Pedestals ({@link ModBossTrophiesV5}), 8 Studio Mono 44.1 kHz OGG Vorbis SFX,
 * and EN/IT/Spawns fragments.
 */
class MobsV5AssetsAndTrophiesTest {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui", "ground", "fixed", "head",
            "firstperson_righthand", "firstperson_lefthand",
            "thirdperson_righthand", "thirdperson_lefthand"
    );
    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        projectRoot = cursor;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = projectRoot.resolve("src/main/resources/data/latexcraft");
        testResRoot = projectRoot.resolve("src/test/resources");
    }

    @Test
    void registrationContractBossTrophiesAndPedestalsMatchSpec() throws Exception {
        assertEquals(6, ModBossTrophiesV5.ALL_V5_ENTITY_IDS.size());
        assertEquals(2, ModBossTrophiesV5.BOSS_V5_ENTITY_IDS.size());
        assertEquals(4, ModBossTrophiesV5.REGULAR_V5_ENTITY_IDS.size());
        assertEquals(6, ModBossTrophiesV5.ALL_V5_SPAWN_EGG_IDS.size());
        assertEquals(2, ModBossTrophiesV5.TROPHY_V5_IDS.size());
        assertEquals(2, ModBossTrophiesV5.PEDESTAL_V5_IDS.size());
        assertEquals(8, ModBossTrophiesV5.ALL_V5_SOUND_IDS.size());

        Method registerMethod = ModBossTrophiesV5.class.getMethod(
                "register", DeferredRegister.Blocks.class, DeferredRegister.Items.class);
        assertNotNull(registerMethod);

        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(RelicPedestalV5Block.class),
                "RelicPedestalV5Block must implement SimpleWaterloggedBlock");
        assertEquals(10, RelicPedestalV5Block.LIGHT_LEVEL);

        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModBossTrophiesV5.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModBossTrophiesV5.MOD_ID);
        ModBossTrophiesV5.RegisteredTrophiesV5 reg = ModBossTrophiesV5.register(blocks, items);
        assertNotNull(reg);

        assertEquals(ModBossTrophiesV5.TROPHY_V5_IDS,
                reg.allTrophies().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());
        assertEquals(ModBossTrophiesV5.PEDESTAL_V5_IDS,
                reg.allPedestalBlocks().stream().map(DeferredBlock::getId).map(id -> id.getPath()).toList());
        assertEquals(ModBossTrophiesV5.PEDESTAL_V5_IDS,
                reg.allPedestalItems().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());

        // Verify exact heroic fanfare buff suites
        List<ModBossTrophiesV5.TrophyBuffSpec> empressBuffs =
                ModBossTrophiesV5.BossTrophyV5Type.EMPRESS_OBSIDIAN_DIADEM.buffs();
        assertEquals(List.of("night_vision", "speed", "strength"),
                empressBuffs.stream().map(ModBossTrophiesV5.TrophyBuffSpec::effectName).toList());
        assertEquals(1, empressBuffs.get(1).amplifier(), "Empress Diadem must grant Speed II (amp 1)");
        assertEquals(1, empressBuffs.get(2).amplifier(), "Empress Diadem must grant Strength II (amp 1)");

        List<ModBossTrophiesV5.TrophyBuffSpec> colossusBuffs =
                ModBossTrophiesV5.BossTrophyV5Type.COLOSSUS_VULCAN_HEART.buffs();
        assertEquals(List.of("fire_resistance", "resistance", "absorption"),
                colossusBuffs.stream().map(ModBossTrophiesV5.TrophyBuffSpec::effectName).toList());
        assertEquals(1, colossusBuffs.get(1).amplifier(), "Colossus Heart must grant Resistance II (amp 1)");
        assertEquals(2, colossusBuffs.get(2).amplifier(), "Colossus Heart must grant Absorption III (amp 2)");
    }

    @Test
    void all6SpawnEggsHaveUniqueTintsValidMc264DefsAnd3LayerModels() throws IOException {
        Path itemsDir = assetsRoot.resolve("items");
        Set<String> v5EggFileNames = new HashSet<>();
        for (String eggId : ModBossTrophiesV5.ALL_V5_SPAWN_EGG_IDS) {
            v5EggFileNames.add(eggId + ".json");
        }

        // Collect all existing non-V5 spawn egg tint pairs to guarantee 100% uniqueness
        Set<String> existingTints = new HashSet<>();
        try (Stream<Path> walk = Files.list(itemsDir)) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).toList()) {
                if (v5EggFileNames.contains(p.getFileName().toString())) {
                    continue;
                }
                JsonObject obj = parseJsonNoBom(p);
                JsonObject model = obj.getAsJsonObject("model");
                if (model != null && model.has("tints")) {
                    JsonArray tints = model.getAsJsonArray("tints");
                    if (tints.size() == 2) {
                        existingTints.add(tints.get(0).getAsJsonObject().get("value").getAsInt()
                                + ":" + tints.get(1).getAsJsonObject().get("value").getAsInt());
                    }
                }
            }
        }

        Set<String> v5Tints = new HashSet<>();
        for (String eggId : ModBossTrophiesV5.ALL_V5_SPAWN_EGG_IDS) {
            JsonObject itemDef = parseJsonNoBom(itemsDir.resolve(eggId + ".json"));
            JsonObject model = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", model.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, model.get("model").getAsString());

            JsonArray tints = model.getAsJsonArray("tints");
            assertNotNull(tints);
            assertEquals(2, tints.size());
            int c0 = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int c1 = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertEquals("minecraft:constant", tints.get(0).getAsJsonObject().get("type").getAsString());
            assertEquals("minecraft:constant", tints.get(1).getAsJsonObject().get("type").getAsString());
            String pair = c0 + ":" + c1;
            assertFalse(existingTints.contains(pair), "Spawn egg tint collides with existing V3/V4 egg: " + eggId);
            assertTrue(v5Tints.add(pair), "Duplicate V5 spawn egg tint: " + eggId);

            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + eggId + ".json"));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            JsonObject tex = itemModel.getAsJsonObject("textures");
            assertEquals("latexcraft:item/v3_spawn_egg_base", tex.get("layer0").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_overlay", tex.get("layer1").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_gloss", tex.get("layer2").getAsString());
        }
    }

    @Test
    void bothTrophiesAndSculptedPedestalsHaveValid3DModelsLabPbrLootAndReversibleRecipes() throws IOException {
        // 1. 2 Epic Boss Trophies (32x32 RGBA icons + MC 26.4 items & models)
        for (String trophyId : ModBossTrophiesV5.TROPHY_V5_IDS) {
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + trophyId + ".json"));
            assertEquals("latexcraft:item/" + trophyId,
                    itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + trophyId + ".json"));
            assertEquals("latexcraft:item/" + trophyId,
                    itemModel.getAsJsonObject("textures").get("layer0").getAsString());
            BufferedImage icon = ImageIO.read(assetsRoot.resolve("textures/item/" + trophyId + ".png").toFile());
            assertNotNull(icon);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            assertTrue(icon.getColorModel().hasAlpha());
        }

        // 2. 2 Sculpted 3D Pedestals + Studio LabPBR 1.3 + Singular Loot + Reversible Recipes
        for (String texStem : List.of("relic_pedestal_empress", "relic_pedestal_colossus")) {
            Path diffP = assetsRoot.resolve("textures/block/" + texStem + ".png");
            Path normP = assetsRoot.resolve("textures/block/" + texStem + "_n.png");
            Path specP = assetsRoot.resolve("textures/block/" + texStem + "_s.png");
            BufferedImage diff = ImageIO.read(diffP.toFile());
            BufferedImage norm = ImageIO.read(normP.toFile());
            BufferedImage spec = ImageIO.read(specP.toFile());
            assertNotNull(diff);
            assertNotNull(norm);
            assertNotNull(spec);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());

            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            int n = 64 * 64;
            int minAo = 255, minPom = 255, maxMetalR = 0, transEmissiveLeaks = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int np = norm.getRGB(x, y);
                    int nr = (np >>> 16) & 0xFF;
                    int ng = (np >>> 8) & 0xFF;
                    int nb = np & 0xFF;
                    int na = (np >>> 24) & 0xFF;
                    assertTrue(nr >= 100 && nr <= 156 && ng >= 100 && ng <= 156,
                            "Normal channel out of calm Studio bounds in " + texStem);
                    sumR += nr;
                    sumG += ng;
                    sumR2 += nr * nr;
                    sumG2 += ng * ng;
                    minAo = Math.min(minAo, nb);
                    minPom = Math.min(minPom, na);

                    int sp = spec.getRGB(x, y);
                    int sr = (sp >>> 16) & 0xFF;
                    int sg = (sp >>> 8) & 0xFF;
                    int sa = (sp >>> 24) & 0xFF;
                    if (sg >= 230) {
                        maxMetalR = Math.max(maxMetalR, sr);
                    }
                    if (da == 0 && sa < 255) {
                        transEmissiveLeaks++;
                    }
                }
            }
            double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
            double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
            assertTrue(stdR <= 10.0 && stdG <= 10.0, texStem + " _n std exceeded 10.0: " + stdR + "," + stdG);
            assertTrue(minAo >= 200, texStem + " _n min AO too low: " + minAo);
            assertTrue(minPom >= 195, texStem + " _n min POM too low: " + minPom);
            assertTrue(maxMetalR <= 185, texStem + " _s metallic smoothness too mirror-like: " + maxMetalR);
            assertEquals(0, transEmissiveLeaks, texStem + " has transparent-pixel emissive leaks!");
        }

        for (String pedId : ModBossTrophiesV5.PEDESTAL_V5_IDS) {
            // Blockstate + Item + Block Model
            JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/" + pedId + ".json"));
            JsonObject variants = bs.getAsJsonObject("variants");
            for (String dir : List.of("north", "east", "south", "west")) {
                assertTrue(variants.has("facing=" + dir), "Missing facing=" + dir + " in " + pedId);
            }
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + pedId + ".json"));
            assertEquals("latexcraft:item/" + pedId, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + pedId + ".json"));
            assertEquals("latexcraft:block/" + pedId, itemModel.get("parent").getAsString());

            JsonObject blockModel = parseJsonNoBom(assetsRoot.resolve("models/block/" + pedId + ".json"));
            JsonObject display = blockModel.getAsJsonObject("display");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), "Missing display slot " + slot + " in " + pedId);
            }
            JsonArray elements = blockModel.getAsJsonArray("elements");
            assertTrue(elements.size() >= 20, "Expected rich sculpted pedestal (>=20 elems) for " + pedId);

            List<double[]> unrotF = new ArrayList<>();
            List<double[]> unrotT = new ArrayList<>();
            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                double[] f = vec3(el.getAsJsonArray("from"));
                double[] t = vec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(t[a] > f[a], "Degenerate element in " + pedId + " idx " + i);
                }
                if (el.has("rotation")) {
                    double ang = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATIONS.contains(ang), "Invalid rotation " + ang + " in " + pedId);
                } else {
                    unrotF.add(f);
                    unrotT.add(t);
                }
            }
            for (int i = 0; i < unrotF.size(); i++) {
                for (int j = i + 1; j < unrotF.size(); j++) {
                    double ox = Math.min(unrotT.get(i)[0], unrotT.get(j)[0]) - Math.max(unrotF.get(i)[0], unrotF.get(j)[0]);
                    double oy = Math.min(unrotT.get(i)[1], unrotT.get(j)[1]) - Math.max(unrotF.get(i)[1], unrotF.get(j)[1]);
                    double oz = Math.min(unrotT.get(i)[2], unrotT.get(j)[2]) - Math.max(unrotF.get(i)[2], unrotF.get(j)[2]);
                    assertFalse(ox > 0.015 && oy > 0.015 && oz > 0.015,
                            "Z-fighting volume overlap in " + pedId + " between unrotated elems " + i + " & " + j);
                }
            }

            // Native MC 26.4 singular block loot table
            JsonObject loot = parseJsonNoBom(dataRoot.resolve("loot_table/blocks/" + pedId + ".json"));
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + pedId, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition"), "MC 26.4 loot pool must use singular 'condition'");
            assertFalse(pool.has("conditions"), "Legacy plural 'conditions' forbidden in MC 26.4 loot");
            assertEquals("minecraft:survives_explosion",
                    pool.getAsJsonObject("condition").get("type").getAsString());

            // Reversible crafting recipes
            String trophyId = ModBossTrophiesV5.PEDESTAL_TO_TROPHY_V5_ID.get(pedId);
            JsonObject asm = parseJsonNoBom(dataRoot.resolve("recipe/v63_" + pedId + ".json"));
            assertEquals("minecraft:crafting_shapeless", asm.get("type").getAsString());
            assertEquals("latexcraft:" + pedId, asm.getAsJsonObject("result").get("id").getAsString());
            JsonObject dis = parseJsonNoBom(dataRoot.resolve("recipe/v63_" + pedId + "_disassemble.json"));
            assertEquals("minecraft:crafting_shapeless", dis.get("type").getAsString());
            assertEquals("latexcraft:" + trophyId, dis.getAsJsonObject("result").get("id").getAsString());
        }
    }

    @Test
    void all8StudioOggSfxAreValidMono44100VorbisAndMatchSoundsFragment() throws IOException {
        JsonObject soundsFrag = parseJsonNoBom(testResRoot.resolve("_fragments/_v63_mobs_sounds.json"));
        assertEquals(Set.copyOf(ModBossTrophiesV5.ALL_V5_SOUND_IDS), soundsFrag.keySet(),
                "_v63_mobs_sounds.json keys must match all 8 V5 sound IDs 1:1");

        for (String soundId : ModBossTrophiesV5.ALL_V5_SOUND_IDS) {
            JsonObject entry = soundsFrag.getAsJsonObject(soundId);
            assertEquals("subtitles.latexcraft." + soundId, entry.get("subtitle").getAsString());
            JsonObject snd = entry.getAsJsonArray("sounds").get(0).getAsJsonObject();
            assertEquals("latexcraft:mob/v5/" + soundId, snd.get("name").getAsString());

            Path oggPath = assetsRoot.resolve("sounds/mob/v5/" + soundId + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG file: " + oggPath);
            byte[] bytes = Files.readAllBytes(oggPath);
            assertTrue(bytes.length >= 2_500, "OGG unexpectedly tiny: " + soundId + " (" + bytes.length + " B)");
            assertEquals('O', (char) bytes[0]);
            assertEquals('g', (char) bytes[1]);
            assertEquals('g', (char) bytes[2]);
            assertEquals('S', (char) bytes[3]);

            // Parse Vorbis identification header (\x01vorbis) for mono (1 channel) @ 44100 Hz
            int vorbisIdx = findVorbisIdHeader(bytes);
            assertTrue(vorbisIdx >= 0, "Missing Vorbis identification header in " + soundId);
            ByteBuffer bb = ByteBuffer.wrap(bytes, vorbisIdx + 7, 9).order(ByteOrder.LITTLE_ENDIAN);
            int vorbisVersion = bb.getInt();
            int channels = bb.get() & 0xFF;
            int sampleRate = bb.getInt();
            assertEquals(0, vorbisVersion, "Unexpected Vorbis version in " + soundId);
            assertEquals(1, channels, "SFX must be mono (1 channel): " + soundId);
            assertEquals(44_100, sampleRate, "SFX must be 44.1 kHz: " + soundId);
        }
    }

    @Test
    void langAndSpawnsFragmentsHaveFullParityZeroBomAndZeroWildBossSpam() throws IOException {
        // 1. Lang fragment 100% EN/IT parity & 0 bare '%'
        JsonObject langRoot = parseJsonNoBom(testResRoot.resolve("_fragments/_v63_mobs_lang.json"));
        JsonObject en = langRoot.getAsJsonObject("en_us");
        JsonObject it = langRoot.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch in _v63_mobs_lang.json");

        Set<String> requiredKeys = new HashSet<>();
        for (String mob : ModBossTrophiesV5.ALL_V5_ENTITY_IDS) {
            requiredKeys.add("entity.latexcraft." + mob);
            requiredKeys.add("item.latexcraft." + mob + "_spawn_egg");
        }
        for (ModBossTrophiesV5.BossTrophyV5Type t : ModBossTrophiesV5.BossTrophyV5Type.values()) {
            requiredKeys.add("item.latexcraft." + t.itemId());
            requiredKeys.add(t.loreKey());
            requiredKeys.add(t.buffKey());
            requiredKeys.add(t.useKey());
            requiredKeys.add(t.fanfareMessageKey());
        }
        for (String ped : ModBossTrophiesV5.PEDESTAL_V5_IDS) {
            requiredKeys.add("block.latexcraft." + ped);
            requiredKeys.add("tooltip.latexcraft." + ped + ".lore");
            requiredKeys.add("tooltip.latexcraft." + ped + ".usage");
        }
        for (String snd : ModBossTrophiesV5.ALL_V5_SOUND_IDS) {
            requiredKeys.add("subtitles.latexcraft." + snd);
        }
        assertEquals(requiredKeys, en.keySet(), "Lang fragment key set mismatch");

        for (String k : en.keySet()) {
            String ev = en.get(k).getAsString();
            String iv = it.get(k).getAsString();
            assertFalse(ev.isBlank() || iv.isBlank(), "Blank translation for " + k);
            assertFalse(BARE_PERCENT.matcher(ev).find(), "Unescaped bare '%' in EN " + k);
            assertFalse(BARE_PERCENT.matcher(iv).find(), "Unescaped bare '%' in IT " + k);
        }

        // 2. Spawns fragment: 10/10 biomes, MC 26.4 spawns_by_category, 4 regular predators, 0 wild boss spam!
        JsonObject spawns = parseJsonNoBom(testResRoot.resolve("_fragments/_v63_mobs_spawns.json"));
        JsonObject biomes = spawns.getAsJsonObject("biomes");
        assertEquals(10, biomes.size(), "Expected all 10 latex_dimension biomes in _v63_mobs_spawns.json");
        for (String b : ModBossTrophiesV3.ALL_DIMENSION_BIOME_IDS) {
            assertTrue(biomes.has("latexcraft:" + b), "Missing biome in _v63_mobs_spawns.json: " + b);
        }

        Set<String> seenRegular = new HashSet<>();
        Set<String> forbiddenWildBosses = Set.of(
                "latexcraft:" + ModBossTrophiesV5.ABYSSAL_OBSIDIAN_EMPRESS,
                "latexcraft:" + ModBossTrophiesV5.VULCANIZED_TITAN_COLOSSUS
        );
        for (Map.Entry<String, JsonElement> be : biomes.entrySet()) {
            JsonObject bo = be.getValue().getAsJsonObject();
            assertTrue(bo.has("spawns_by_category"), "Missing spawns_by_category in " + be.getKey());
            assertTrue(bo.has("spawn_costs"), "Missing spawn_costs in " + be.getKey());
            JsonObject byCat = bo.getAsJsonObject("spawns_by_category");
            JsonObject costs = bo.getAsJsonObject("spawn_costs");

            for (Map.Entry<String, JsonElement> ce : byCat.entrySet()) {
                for (JsonElement se : ce.getValue().getAsJsonArray()) {
                    JsonObject sp = se.getAsJsonObject();
                    String type = sp.get("type").getAsString();
                    assertFalse(forbiddenWildBosses.contains(type),
                            "ZERO wild boss spam violated: " + type + " in " + be.getKey());
                    assertFalse(sp.has("minCount") || sp.has("maxCount"),
                            "Legacy minCount/maxCount forbidden in MC 26.4 spawns");
                    assertTrue(costs.has(type), "Missing spawn_costs entry for " + type + " in " + be.getKey());
                    if (("latexcraft:" + ModBossTrophiesV5.AMETHYST_MIMIC_SENTINEL).equals(type)) {
                        assertTrue(sp.has("max_y") && sp.get("max_y").getAsInt() <= 55,
                                "amethyst_mimic_sentinel must stay underground Y < 56 in " + be.getKey());
                    }
                    seenRegular.add(type);
                }
            }
        }
        Set<String> expectedRegular = new HashSet<>();
        for (String r : ModBossTrophiesV5.REGULAR_V5_ENTITY_IDS) {
            expectedRegular.add("latexcraft:" + r);
        }
        assertEquals(expectedRegular, seenRegular, "All 4 regular V5 predators must appear in biome spawns");
    }

    private static int findVorbisIdHeader(byte[] bytes) {
        byte[] sig = {0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        outer:
        for (int i = 0; i <= bytes.length - sig.length - 9; i++) {
            for (int j = 0; j < sig.length; j++) {
                if (bytes[i + j] != sig[j]) {
                    continue outer;
                }
            }
            return i;
        }
        return -1;
    }

    private static double[] vec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
