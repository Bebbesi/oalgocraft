package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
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
 * Standalone verification suite for Wave v1.0.64 V6 Mob Assets, 6 Spawn Eggs, 2 Apex Boss Trophies,
 * 2 Sculpted 3D Pedestals, 2 Boss Summoning Catalysts ({@link ModBossTrophiesV6}), 10 Studio Mono
 * 44.1 kHz OGG Vorbis SFX (OpenAL-safe volumes &lt;= 1.0), and EN/IT lang + sounds fragments.
 */
class MobsV6AssetsAndTrophiesTest {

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
    void registrationContractTrophiesPedestalsCatalystsAndServerSafetyHold() throws Exception {
        assertEquals(6, ModBossTrophiesV6.ALL_V6_ENTITY_IDS.size());
        assertEquals(2, ModBossTrophiesV6.BOSS_V6_ENTITY_IDS.size());
        assertEquals(4, ModBossTrophiesV6.REGULAR_V6_ENTITY_IDS.size());
        assertEquals(6, ModBossTrophiesV6.ALL_V6_SPAWN_EGG_IDS.size());
        assertEquals(2, ModBossTrophiesV6.TROPHY_V6_IDS.size());
        assertEquals(2, ModBossTrophiesV6.PEDESTAL_V6_IDS.size());
        assertEquals(2, ModBossTrophiesV6.CATALYST_V6_IDS.size());
        assertEquals(10, ModBossTrophiesV6.ALL_V6_SOUND_IDS.size());

        Method registerMethod = ModBossTrophiesV6.class.getMethod(
                "register", DeferredRegister.Blocks.class, DeferredRegister.Items.class);
        assertNotNull(registerMethod);
        assertTrue(SimpleWaterloggedBlock.class.isAssignableFrom(RelicPedestalV6Block.class));
        assertEquals(10, RelicPedestalV6Block.LIGHT_LEVEL);

        DeferredRegister.Blocks blocks = DeferredRegister.createBlocks(ModBossTrophiesV6.MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(ModBossTrophiesV6.MOD_ID);
        ModBossTrophiesV6.RegisteredTrophiesV6 reg = ModBossTrophiesV6.register(blocks, items);
        assertNotNull(reg);

        assertEquals(ModBossTrophiesV6.TROPHY_V6_IDS,
                reg.allTrophies().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());
        assertEquals(ModBossTrophiesV6.PEDESTAL_V6_IDS,
                reg.allPedestalBlocks().stream().map(DeferredBlock::getId).map(id -> id.getPath()).toList());
        assertEquals(ModBossTrophiesV6.PEDESTAL_V6_IDS,
                reg.allPedestalItems().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());
        assertEquals(ModBossTrophiesV6.CATALYST_V6_IDS,
                reg.allCatalysts().stream().map(DeferredItem::getId).map(id -> id.getPath()).toList());

        // Dedicated-server safety: zero client imports across all V6 relic files
        Path relicDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String jf : List.of("ModBossTrophiesV6.java", "RelicPedestalV6Block.java", "RelicPedestalV6BlockItem.java")) {
            String src = Files.readString(relicDir.resolve(jf), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), jf + " must have zero client imports");
        }
    }

    @Test
    void all6SpawnEggsHaveGloballyUniqueTintsValidMc264DefsAnd3LayerModels() throws IOException {
        Path itemsDir = assetsRoot.resolve("items");
        Set<String> v6EggFiles = new HashSet<>();
        for (String eggId : ModBossTrophiesV6.ALL_V6_SPAWN_EGG_IDS) {
            v6EggFiles.add(eggId + ".json");
        }

        Set<String> existingTints = new HashSet<>();
        try (Stream<Path> walk = Files.list(itemsDir)) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).toList()) {
                if (v6EggFiles.contains(p.getFileName().toString())) {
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

        Set<String> v6Tints = new HashSet<>();
        for (String eggId : ModBossTrophiesV6.ALL_V6_SPAWN_EGG_IDS) {
            JsonObject itemDef = parseJsonNoBom(itemsDir.resolve(eggId + ".json"));
            JsonObject model = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", model.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, model.get("model").getAsString());

            JsonArray tints = model.getAsJsonArray("tints");
            assertEquals(2, tints.size());
            int c0 = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int c1 = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertEquals("minecraft:constant", tints.get(0).getAsJsonObject().get("type").getAsString());
            assertEquals("minecraft:constant", tints.get(1).getAsJsonObject().get("type").getAsString());
            String pair = c0 + ":" + c1;
            assertFalse(existingTints.contains(pair), "Spawn egg tint collides with existing egg: " + eggId);
            assertTrue(v6Tints.add(pair), "Duplicate V6 spawn egg tint: " + eggId);

            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + eggId + ".json"));
            assertEquals("minecraft:item/generated", itemModel.get("parent").getAsString());
            JsonObject tex = itemModel.getAsJsonObject("textures");
            assertEquals("latexcraft:item/v3_spawn_egg_base", tex.get("layer0").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_overlay", tex.get("layer1").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_gloss", tex.get("layer2").getAsString());
        }
    }

    @Test
    void trophiesCatalystsSculptedPedestalsLabPbrLootAndRecipesAreCompleteAndZFightFree() throws IOException {
        // 1. 2 Trophies + 2 Catalysts (32x32 RGBA icons + MC 26.4 items & item models)
        List<String> iconItems = new ArrayList<>();
        iconItems.addAll(ModBossTrophiesV6.TROPHY_V6_IDS);
        iconItems.addAll(ModBossTrophiesV6.CATALYST_V6_IDS);
        for (String itemId : iconItems) {
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, itemModel.getAsJsonObject("textures").get("layer0").getAsString());
            BufferedImage icon = ImageIO.read(assetsRoot.resolve("textures/item/" + itemId + ".png").toFile());
            assertNotNull(icon);
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            assertTrue(icon.getColorModel().hasAlpha());
        }

        // 2. Both Catalyst Age 9+ shaped crafting recipes
        for (String catId : ModBossTrophiesV6.CATALYST_V6_IDS) {
            JsonObject rc = parseJsonNoBom(dataRoot.resolve("recipe/v64_" + catId + ".json"));
            assertEquals("minecraft:crafting_shaped", rc.get("type").getAsString());
            assertEquals("latexcraft:" + catId, rc.getAsJsonObject("result").get("id").getAsString());
        }

        // 3. Both 64x64 Studio LabPBR 1.3 pedestal relic texture sets (0 transparent emissive leaks!)
        for (String texStem : List.of("relic_pedestal_behemoth", "relic_pedestal_matriarch")) {
            BufferedImage diff = ImageIO.read(assetsRoot.resolve("textures/block/" + texStem + ".png").toFile());
            BufferedImage norm = ImageIO.read(assetsRoot.resolve("textures/block/" + texStem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(assetsRoot.resolve("textures/block/" + texStem + "_s.png").toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, spec.getWidth());

            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            int n = 64 * 64, minAo = 255, minPom = 255, maxMetalR = 0, transLeaks = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int da = (diff.getRGB(x, y) >>> 24) & 0xFF;
                    int np = norm.getRGB(x, y);
                    int nr = (np >>> 16) & 0xFF, ng = (np >>> 8) & 0xFF, nb = np & 0xFF, na = (np >>> 24) & 0xFF;
                    assertTrue(nr >= 100 && nr <= 156 && ng >= 100 && ng <= 156, "Noisy _n in " + texStem);
                    sumR += nr; sumG += ng; sumR2 += nr * nr; sumG2 += ng * ng;
                    minAo = Math.min(minAo, nb);
                    minPom = Math.min(minPom, na);

                    int sp = spec.getRGB(x, y);
                    int sr = (sp >>> 16) & 0xFF, sg = (sp >>> 8) & 0xFF, sa = (sp >>> 24) & 0xFF;
                    if (sg >= 230) maxMetalR = Math.max(maxMetalR, sr);
                    if (da < 255 && sa < 255) transLeaks++;
                }
            }
            double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - (sumR / n) * (sumR / n)));
            double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - (sumG / n) * (sumG / n)));
            assertTrue(stdR <= 10.0 && stdG <= 10.0, texStem + " _n std > 10.0");
            assertTrue(minAo >= 200 && minPom >= 195, texStem + " low AO/POM");
            assertTrue(maxMetalR <= 185, texStem + " harsh metal R=" + maxMetalR);
            assertEquals(0, transLeaks, texStem + " transparent-pixel emissive leaks");
        }

        // 4. Both Sculpted 3D Pedestals: blockstate, model (0 AABB & 0 coplanar Z-fight), singular loot, reversible recipes
        for (String pedId : ModBossTrophiesV6.PEDESTAL_V6_IDS) {
            JsonObject bs = parseJsonNoBom(assetsRoot.resolve("blockstates/" + pedId + ".json"));
            assertEquals(Set.of("facing=north", "facing=east", "facing=south", "facing=west"),
                    bs.getAsJsonObject("variants").keySet());
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + pedId + ".json"));
            assertEquals("latexcraft:item/" + pedId, itemDef.getAsJsonObject("model").get("model").getAsString());
            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + pedId + ".json"));
            assertEquals("latexcraft:block/" + pedId, itemModel.get("parent").getAsString());

            JsonObject bm = parseJsonNoBom(assetsRoot.resolve("models/block/" + pedId + ".json"));
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(bm.getAsJsonObject("display").has(slot), "Missing display slot " + slot + " in " + pedId);
            }
            JsonArray elements = bm.getAsJsonArray("elements");
            assertTrue(elements.size() >= 20, "Expected rich sculpted pedestal (>=20 elems) for " + pedId);

            List<double[]> unrotF = new ArrayList<>();
            List<double[]> unrotT = new ArrayList<>();
            List<JsonObject> unrotE = new ArrayList<>();
            for (JsonElement elRaw : elements) {
                JsonObject el = elRaw.getAsJsonObject();
                double[] f = vec3(el.getAsJsonArray("from"));
                double[] t = vec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(f[a] >= 0.0 && f[a] < t[a] && t[a] <= 16.0);
                }
                if (el.has("rotation")) {
                    assertTrue(VALID_MC_ROTATIONS.contains(el.getAsJsonObject("rotation").get("angle").getAsDouble()));
                } else {
                    unrotF.add(f); unrotT.add(t); unrotE.add(el);
                }
            }
            for (int i = 0; i < unrotF.size(); i++) {
                for (int j = i + 1; j < unrotF.size(); j++) {
                    double ox = Math.min(unrotT.get(i)[0], unrotT.get(j)[0]) - Math.max(unrotF.get(i)[0], unrotF.get(j)[0]);
                    double oy = Math.min(unrotT.get(i)[1], unrotT.get(j)[1]) - Math.max(unrotF.get(i)[1], unrotF.get(j)[1]);
                    double oz = Math.min(unrotT.get(i)[2], unrotT.get(j)[2]) - Math.max(unrotF.get(i)[2], unrotF.get(j)[2]);
                    assertFalse(ox > 1e-4 && oy > 1e-4 && oz > 1e-4, "AABB overlap in " + pedId);
                }
            }
            List<FaceQuad> quads = collectFaceQuads(unrotE, unrotF, unrotT);
            for (int i = 0; i < quads.size(); i++) {
                FaceQuad a = quads.get(i);
                for (int j = i + 1; j < quads.size(); j++) {
                    FaceQuad b = quads.get(j);
                    if (a.elemIdx == b.elemIdx || a.axis != b.axis) continue;
                    if (Math.abs(a.coord - b.coord) <= 0.05) {
                        double o1 = Math.min(a.max1, b.max1) - Math.max(a.min1, b.min1);
                        double o2 = Math.min(a.max2, b.max2) - Math.max(a.min2, b.min2);
                        assertFalse(o1 > 1e-4 && o2 > 1e-4,
                                pedId + " coplanar Z-fighting: elem " + a.elemIdx + "(" + a.face + ") vs " + b.elemIdx + "(" + b.face + ")");
                    }
                }
            }

            // Singular MC 26.4 block loot table
            JsonObject loot = parseJsonNoBom(dataRoot.resolve("loot_table/blocks/" + pedId + ".json"));
            assertEquals("minecraft:block", loot.get("type").getAsString());
            assertEquals("latexcraft:blocks/" + pedId, loot.get("random_sequence").getAsString());
            JsonObject pool = loot.getAsJsonArray("pools").get(0).getAsJsonObject();
            assertTrue(pool.has("condition") && !pool.has("conditions"));

            // Reversible crafting recipes
            String trophyId = ModBossTrophiesV6.PEDESTAL_TO_TROPHY_V6_ID.get(pedId);
            JsonObject asm = parseJsonNoBom(dataRoot.resolve("recipe/v64_" + pedId + ".json"));
            assertEquals("latexcraft:" + pedId, asm.getAsJsonObject("result").get("id").getAsString());
            JsonObject dis = parseJsonNoBom(dataRoot.resolve("recipe/v64_" + pedId + "_disassemble.json"));
            assertEquals("latexcraft:" + trophyId, dis.getAsJsonObject("result").get("id").getAsString());
        }
    }

    @Test
    void all10StudioOggSfxAreValidMono44100VorbisWithOpenAlSafeVolumesAndLangParity() throws IOException {
        JsonObject soundsFrag = parseJsonNoBom(testResRoot.resolve("_fragments/_v64_mobs_v6_sounds.json"));
        assertEquals(Set.copyOf(ModBossTrophiesV6.ALL_V6_SOUND_IDS), soundsFrag.keySet());

        for (String soundId : ModBossTrophiesV6.ALL_V6_SOUND_IDS) {
            JsonObject entry = soundsFrag.getAsJsonObject(soundId);
            assertEquals("subtitles.latexcraft." + soundId, entry.get("subtitle").getAsString());
            JsonObject snd = entry.getAsJsonArray("sounds").get(0).getAsJsonObject();
            assertEquals("latexcraft:mob/v6/" + soundId, snd.get("name").getAsString());
            double vol = snd.get("volume").getAsDouble();
            assertTrue(vol > 0.0 && vol <= 1.0, "OpenAL volume must be in (0, 1.0]: " + soundId + " -> " + vol);

            Path oggPath = assetsRoot.resolve("sounds/mob/v6/" + soundId + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG: " + oggPath);
            byte[] bytes = Files.readAllBytes(oggPath);
            assertTrue(bytes.length >= 2_500, "OGG too small: " + soundId);
            assertEquals('O', (char) bytes[0]);
            assertEquals('g', (char) bytes[1]);
            assertEquals('g', (char) bytes[2]);
            assertEquals('S', (char) bytes[3]);

            int vorbisIdx = findVorbisIdHeader(bytes);
            assertTrue(vorbisIdx >= 0, "Missing Vorbis ID header in " + soundId);
            ByteBuffer bb = ByteBuffer.wrap(bytes, vorbisIdx + 7, 9).order(ByteOrder.LITTLE_ENDIAN);
            assertEquals(0, bb.getInt());
            assertEquals(1, bb.get() & 0xFF, "SFX must be mono: " + soundId);
            assertEquals(44_100, bb.getInt(), "SFX must be 44.1 kHz: " + soundId);
        }

        // Bilingual EN/IT fragment parity
        JsonObject lang = parseJsonNoBom(testResRoot.resolve("_fragments/_v64_mobs_v6_lang.json"));
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT key parity mismatch");

        Set<String> requiredKeys = new HashSet<>();
        for (String mob : ModBossTrophiesV6.ALL_V6_ENTITY_IDS) {
            requiredKeys.add("entity.latexcraft." + mob);
            requiredKeys.add("item.latexcraft." + mob + "_spawn_egg");
        }
        for (ModBossTrophiesV6.BossTrophyV6Type t : ModBossTrophiesV6.BossTrophyV6Type.values()) {
            requiredKeys.add("item.latexcraft." + t.itemId());
            requiredKeys.add(t.loreKey());
            requiredKeys.add(t.buffKey());
            requiredKeys.add(t.useKey());
            requiredKeys.add(t.fanfareMessageKey());
        }
        for (String ped : ModBossTrophiesV6.PEDESTAL_V6_IDS) {
            requiredKeys.add("block.latexcraft." + ped);
            requiredKeys.add("tooltip.latexcraft." + ped + ".lore");
            requiredKeys.add("tooltip.latexcraft." + ped + ".usage");
        }
        for (ModBossTrophiesV6.BossCatalystV6Type c : ModBossTrophiesV6.BossCatalystV6Type.values()) {
            requiredKeys.add("item.latexcraft." + c.itemId());
            requiredKeys.add(c.loreKey());
            requiredKeys.add(c.usageKey());
        }
        for (String snd : ModBossTrophiesV6.ALL_V6_SOUND_IDS) {
            requiredKeys.add("subtitles.latexcraft." + snd);
        }
        assertEquals(requiredKeys, en.keySet(), "Lang fragment key set mismatch");

        for (String k : en.keySet()) {
            String ev = en.get(k).getAsString();
            String iv = it.get(k).getAsString();
            assertFalse(ev.isBlank() || iv.isBlank());
            assertFalse(ev.equals(iv), "Italian must be localized for " + k);
            assertFalse(BARE_PERCENT.matcher(ev).find() || BARE_PERCENT.matcher(iv).find(), "Bare '%' in " + k);
        }
    }

    private record FaceQuad(int elemIdx, String face, int axis, double coord,
                            double min1, double max1, double min2, double max2) {}

    private static List<FaceQuad> collectFaceQuads(
            List<JsonObject> elems, List<double[]> froms, List<double[]> tos) {
        List<FaceQuad> out = new ArrayList<>();
        for (int i = 0; i < elems.size(); i++) {
            double[] f = froms.get(i), t = tos.get(i);
            for (String face : elems.get(i).getAsJsonObject("faces").keySet()) {
                int axis = switch (face) { case "west", "east" -> 0; case "down", "up" -> 1; default -> 2; };
                boolean maxSide = face.equals("east") || face.equals("up") || face.equals("south");
                double coord = maxSide ? t[axis] : f[axis];
                int a1 = (axis == 0) ? 1 : 0, a2 = (axis == 2) ? 1 : 2;
                out.add(new FaceQuad(i, face, axis, coord, f[a1], t[a1], f[a2], t[a2]));
            }
        }
        return out;
    }

    private static int findVorbisIdHeader(byte[] bytes) {
        byte[] sig = {0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        outer:
        for (int i = 0; i <= bytes.length - sig.length - 9; i++) {
            for (int j = 0; j < sig.length; j++) {
                if (bytes[i + j] != sig[j]) continue outer;
            }
            return i;
        }
        return -1;
    }

    private static double[] vec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM in " + path);
        return JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
