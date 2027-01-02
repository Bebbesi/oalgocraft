package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive LatexCraft v2.0 asset, schema, audio, Blockbench mob, datapack, NBT structure,
 * and bilingual translation integrity test suite.
 */
class V2AssetsAndSchemaIntegrityTest {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> ANIMATED_FLUID_AND_PORTAL_TEXTURES = List.of(
            "black_liquid_latex_still",
            "black_liquid_latex_flow",
            "white_liquid_latex_still",
            "white_liquid_latex_flow",
            "liquid_goo_still",
            "liquid_goo_flow",
            "latex_portal"
    );

    private static final Map<String, String> V2_MOB_MODEL_CLASSES = Map.ofEntries(
            Map.entry(ModIdsV2.GOO_SLIME_STALKER, "com.latexcraft.v2.client.model.GooSlimeStalkerModel"),
            Map.entry(ModIdsV2.LATEX_DRONE, "com.latexcraft.v2.client.model.LatexDroneModel"),
            Map.entry(ModIdsV2.LATEX_CULTIST, "com.latexcraft.v2.client.model.LatexCultistModel"),
            Map.entry(ModIdsV2.LATEX_LEVIATHAN, "com.latexcraft.v2.client.model.LatexLeviathanModel"),
            Map.entry(ModIdsV2.LATEX_PROWLER, "com.latexcraft.v2.client.model.LatexProwlerModel"),
            Map.entry(ModIdsV2.RUBBER_WEAVER, "com.latexcraft.v2.client.model.RubberWeaverModel"),
            Map.entry(ModIdsV2.GOO_SWOOPER, "com.latexcraft.v2.client.model.GooSwooperModel"),
            Map.entry(ModIdsV2.VULCANIZED_JUGGERNAUT, "com.latexcraft.v2.client.model.VulcanizedJuggernautModel"),
            Map.entry(ModIdsV2.SPIRE_SENTINEL, "com.latexcraft.v2.client.model.SpireSentinelModel"),
            Map.entry(ModIdsV2.ABYSSAL_GOO_HOUND, "com.latexcraft.v2.client.model.AbyssalGooHoundModel")
    );

    private static final List<String> V2_STRUCTURE_NBTS = ModIdsV2.STRUCTURE_IDS;

    private static final List<String> V2_ADVANCEMENT_IDS = List.of(
            "v2_enter_dimension",
            "v2_vacbed_seal",
            "v2_tank_plunge",
            "v2_st_andrews_cross",
            "v2_rubberscreen_shower",
            "v2_rubber_rope_bind",
            "v2_chain_bolas_cage",
            "v2_defeat_leviathan",
            "v2_grow_latex_tree"
    );

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateProjectDirectories() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate project root containing src/main/resources/assets/latexcraft");
        projectRoot = candidate;
        assetsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = projectRoot.resolve("src/main/resources/data/latexcraft");
    }

    // -------------------------------------------------------------------------
    // 1. Blockstates, Item Definitions, Models, Texture Refs & MC Rotations
    // -------------------------------------------------------------------------

    @Test
    void everyV2BlockHasBlockstateAndResolvesModelsTexturesAndValidMcRotations() throws IOException {
        Set<String> referencedModels = new HashSet<>();

        for (String blockId : ModIdsV2.BLOCK_IDS) {
            Path bsPath = assetsRoot.resolve("blockstates/" + blockId + ".json");
            assertTrue(Files.isRegularFile(bsPath), "Missing v2 blockstate: " + bsPath);
            JsonObject bs = parseJsonObject(bsPath);
            boolean hasVariants = bs.has("variants") && bs.get("variants").isJsonObject()
                    && !bs.getAsJsonObject("variants").isEmpty();
            boolean hasMultipart = bs.has("multipart") && bs.get("multipart").isJsonArray()
                    && !bs.getAsJsonArray("multipart").isEmpty();
            assertTrue(hasVariants || hasMultipart, "Blockstate has neither variants nor multipart: " + blockId);

            collectModelRefsFromBlockstate(bs, referencedModels);
        }

        // Every v2 item (53/53) has MC 26.4 client item def under assets/latexcraft/items/<id>.json
        for (String itemId : ModIdsV2.ALL_V2_ITEM_IDS) {
            Path itemDefPath = assetsRoot.resolve("items/" + itemId + ".json");
            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            JsonObject itemDef = parseJsonObject(itemDefPath);
            assertTrue(itemDef.has("model"), "Item def missing 'model' object: " + itemId);
            collectModelRefsFromItemDef(itemDef.get("model"), referencedModels);
        }

        assertFalse(referencedModels.isEmpty(), "Expected referenced v2 models");

        // Validate every referenced latexcraft model (and transitive latexcraft parents)
        Set<String> visited = new HashSet<>();
        List<String> queue = new ArrayList<>(referencedModels);
        while (!queue.isEmpty()) {
            String modelRef = queue.remove(queue.size() - 1);
            if (!visited.add(modelRef)) {
                continue;
            }
            if (!isLatexCraftRef(modelRef)) {
                continue;
            }
            String relPath = stripLatexCraftNamespace(modelRef);
            Path modelPath = assetsRoot.resolve("models/" + relPath + ".json");
            assertTrue(Files.isRegularFile(modelPath), "Missing referenced model JSON: " + modelRef + " -> " + modelPath);

            JsonObject model = parseJsonObject(modelPath);

            // Queue latexcraft parent model if present
            if (model.has("parent") && model.get("parent").isJsonPrimitive()) {
                String parent = model.get("parent").getAsString();
                if (isLatexCraftRef(parent)) {
                    queue.add(parent);
                }
            }

            // Validate every latexcraft texture reference resolves to an existing PNG
            if (model.has("textures") && model.get("textures").isJsonObject()) {
                for (Map.Entry<String, JsonElement> entry : model.getAsJsonObject("textures").entrySet()) {
                    String texRef = entry.getValue().getAsString();
                    if (texRef.startsWith("#")) {
                        continue; // internal texture variable alias
                    }
                    if (isLatexCraftRef(texRef)) {
                        String texRel = stripLatexCraftNamespace(texRef);
                        Path texPath = assetsRoot.resolve("textures/" + texRel + ".png");
                        assertTrue(Files.isRegularFile(texPath),
                                "Missing texture '" + texRef + "' referenced by model " + modelRef);
                    }
                }
            }

            // Validate MC single-axis element rotations (-45, -22.5, 0, 22.5, 45)
            if (model.has("elements") && model.get("elements").isJsonArray()) {
                JsonArray elements = model.getAsJsonArray("elements");
                for (int i = 0; i < elements.size(); i++) {
                    JsonObject el = elements.get(i).getAsJsonObject();
                    if (el.has("rotation") && el.get("rotation").isJsonObject()) {
                        JsonObject rot = el.getAsJsonObject("rotation");
                        if (rot.has("angle") && rot.get("angle").isJsonPrimitive()) {
                            double angle = rot.get("angle").getAsDouble();
                            assertTrue(VALID_MC_ROTATIONS.contains(angle),
                                    "Invalid MC rotation angle " + angle + " in " + modelRef + " element[" + i + "]");
                        }
                        if (rot.has("axis") && rot.get("axis").isJsonPrimitive()) {
                            String axis = rot.get("axis").getAsString();
                            assertTrue(axis.equals("x") || axis.equals("y") || axis.equals("z"),
                                    "Invalid rotation axis '" + axis + "' in " + modelRef);
                        }
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 2. Animated Fluid & Portal Spritesheets + .mcmeta
    // -------------------------------------------------------------------------

    @Test
    void animatedFluidAndPortalSpritesheetsMatchMcmetaFrameGeometry() throws IOException {
        for (String texName : ANIMATED_FLUID_AND_PORTAL_TEXTURES) {
            Path pngPath = assetsRoot.resolve("textures/block/" + texName + ".png");
            Path mcmetaPath = assetsRoot.resolve("textures/block/" + texName + ".png.mcmeta");

            assertTrue(Files.isRegularFile(pngPath), "Missing animated spritesheet PNG: " + pngPath);
            assertTrue(Files.isRegularFile(mcmetaPath), "Missing animated spritesheet .mcmeta: " + mcmetaPath);

            int[] dims = readPngDimensions(pngPath);
            int width = dims[0];
            int height = dims[1];
            assertTrue(width > 0, "Invalid PNG width for " + texName);
            assertEquals(0, height % width,
                    "Animated spritesheet height (" + height + ") must be an exact multiple of width (" + width + ") for " + texName);
            int frames = height / width;
            assertTrue(frames >= 2, "Animated spritesheet must have >=2 frames for " + texName + ", got " + frames);
            assertEquals(width * frames, height, "height == width * frames failed for " + texName);

            JsonObject meta = parseJsonObject(mcmetaPath);
            assertTrue(meta.has("animation") && meta.get("animation").isJsonObject(),
                    "Missing 'animation' object in " + mcmetaPath);
            JsonObject anim = meta.getAsJsonObject("animation");
            if (anim.has("frametime")) {
                assertTrue(anim.get("frametime").getAsInt() >= 1, "Invalid frametime in " + mcmetaPath);
            }
            if (anim.has("frames") && anim.get("frames").isJsonArray()) {
                for (JsonElement f : anim.getAsJsonArray("frames")) {
                    int idx = f.isJsonObject() ? f.getAsJsonObject().get("index").getAsInt() : f.getAsInt();
                    assertTrue(idx >= 0 && idx < frames, "Out-of-range frame index " + idx + " in " + mcmetaPath);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. All 51 v2/v1.0.56 .ogg SFX + sounds.json + ModSoundsV2
    // -------------------------------------------------------------------------

    @Test
    void all51V2SoundsExistWithOggSMagicAndMatchSoundsJsonAndModSoundsV2() throws IOException {
        Path soundsJsonPath = assetsRoot.resolve("sounds.json");
        assertTrue(Files.isRegularFile(soundsJsonPath), "Missing sounds.json");
        JsonObject soundsJson = parseJsonObject(soundsJsonPath);

        // Verify ModSoundsV2 DeferredRegister entries match ModIdsV2.SOUND_IDS 1:1
        Set<String> registeredSoundPaths = new HashSet<>();
        for (DeferredHolder<?, ?> holder : ModSoundsV2.SOUNDS.getEntries()) {
            registeredSoundPaths.add(holder.getId().getPath());
        }
        assertEquals(131, ModIdsV2.SOUND_IDS.size());
        assertEquals(Set.copyOf(ModIdsV2.SOUND_IDS), registeredSoundPaths,
                "ModSoundsV2 registered entries must match ModIdsV2.SOUND_IDS 1:1");

        for (String soundId : ModIdsV2.SOUND_IDS) {
            assertTrue(soundsJson.has(soundId) && soundsJson.get(soundId).isJsonObject(),
                    "sounds.json missing v2 sound event: " + soundId);
            JsonObject entry = soundsJson.getAsJsonObject(soundId);
            assertTrue(entry.has("sounds") && entry.get("sounds").isJsonArray()
                            && !entry.getAsJsonArray("sounds").isEmpty(),
                    "sounds.json entry has empty sounds array: " + soundId);

            for (JsonElement sEl : entry.getAsJsonArray("sounds")) {
                String soundRef = sEl.isJsonObject()
                        ? sEl.getAsJsonObject().get("name").getAsString()
                        : sEl.getAsString();
                assertTrue(isLatexCraftRef(soundRef), "Expected latexcraft sound ref for " + soundId + ", got " + soundRef);
                String relOgg = stripLatexCraftNamespace(soundRef);
                Path oggPath = assetsRoot.resolve("sounds/" + relOgg + ".ogg");
                assertTrue(Files.isRegularFile(oggPath), "Missing .ogg file: " + oggPath);
                byte[] bytes = Files.readAllBytes(oggPath);
                assertTrue(bytes.length > 64, "OGG file unexpectedly tiny: " + oggPath);
                assertEquals('O', (char) bytes[0], "Missing OggS magic[0] in " + oggPath);
                assertEquals('g', (char) bytes[1], "Missing OggS magic[1] in " + oggPath);
                assertEquals('g', (char) bytes[2], "Missing OggS magic[2] in " + oggPath);
                assertEquals('S', (char) bytes[3], "Missing OggS magic[3] in " + oggPath);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. All 10 modded_entity Models + Entity Textures + Java Model Classes
    // -------------------------------------------------------------------------

    @Test
    void all10ModdedEntityTexturesAndJavaModelClassesExist() throws IOException {
        assertEquals(10, V2_MOB_MODEL_CLASSES.size());
        for (Map.Entry<String, String> entry : V2_MOB_MODEL_CLASSES.entrySet()) {
            String mobId = entry.getKey();
            String modelClassName = entry.getValue();

            // 1. Editable .bbmodel with model_format == "modded_entity" (verified when offline blockbench_models/ is present)
            Path bbDir = projectRoot.resolve("blockbench_models/w5");
            if (Files.isDirectory(bbDir)) {
                Path bbPath = bbDir.resolve(mobId + ".bbmodel");
                assertTrue(Files.isRegularFile(bbPath), "Missing mob .bbmodel: " + bbPath);
                JsonObject bb = parseJsonObject(bbPath);
                assertTrue(bb.has("meta") && bb.get("meta").isJsonObject(), "Missing meta in " + bbPath);
                assertEquals("modded_entity", bb.getAsJsonObject("meta").get("model_format").getAsString(),
                        "Expected modded_entity format in " + bbPath);
            }

            // 2. Entity texture PNG with valid PNG header
            Path texPath = assetsRoot.resolve("textures/entity/" + mobId + ".png");
            assertTrue(Files.isRegularFile(texPath), "Missing entity texture: " + texPath);
            int[] dims = readPngDimensions(texPath);
            assertTrue(dims[0] >= 64 && dims[1] >= 64, "Entity texture too small for " + mobId);

            // 3. Java EntityModel class exists on classpath & source tree
            try {
                Class<?> cls = Class.forName(modelClassName, false, getClass().getClassLoader());
                assertNotNull(cls);
            } catch (ClassNotFoundException e) {
                fail("Missing compiled Java EntityModel class: " + modelClassName, e);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. All Dimension / Biome / Feature / Structure / Recipe / Loot / Advancement JSONs
    // -------------------------------------------------------------------------

    @Test
    void allDataPackJsonsParseCleanlyAndMatchRealModIdsAndBossExclusivity() throws IOException {
        // MC 26.4 singular folders only (no legacy plural folders)
        for (String legacyPlural : List.of("recipes", "loot_tables", "advancements", "structures")) {
            assertFalse(Files.exists(dataRoot.resolve(legacyPlural)),
                    "Legacy plural datapack folder must not exist in MC 26.4: " + legacyPlural);
        }
        assertFalse(Files.exists(dataRoot.resolve("worldgen/dimension")),
                "MC 26.4 dimension JSON must live in data/latexcraft/dimension/, not worldgen/dimension/");

        // Collect all valid known latexcraft IDs (v1 + v2 + v3 + datapack file stems + fluid/auxiliary IDs)
        Set<String> validLatexCraftIds = new HashSet<>();
        validLatexCraftIds.addAll(ModIds.ALL_CANONICAL_IDS);
        validLatexCraftIds.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);
        validLatexCraftIds.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3CanonicalIds());
        validLatexCraftIds.add("root");
        validLatexCraftIds.add("vacbed_seat");
        validLatexCraftIds.add("cross_seat");

        List<Path> allDataJsons;
        try (Stream<Path> walk = Files.walk(dataRoot)) {
            allDataJsons = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).toList();
        }
        assertTrue(allDataJsons.size() >= 120, "Expected >=120 datapack JSONs, found " + allDataJsons.size());

        // Add datapack resource paths (recipes, loot tables, advancements, features, structures, tags)
        for (Path jsonPath : allDataJsons) {
            String rel = dataRoot.relativize(jsonPath).toString().replace('\\', '/');
            String noExt = rel.substring(0, rel.length() - 5);
            int slash = noExt.indexOf('/');
            if (slash > 0) {
                String afterFirst = noExt.substring(slash + 1);
                validLatexCraftIds.add(afterFirst);
                int secondSlash = afterFirst.indexOf('/');
                if (secondSlash > 0) {
                    validLatexCraftIds.add(afterFirst.substring(secondSlash + 1));
                }
            }
            String fileStem = jsonPath.getFileName().toString();
            validLatexCraftIds.add(fileStem.substring(0, fileStem.length() - 5));
        }
        // Add tag folder names under data/latexcraft/tags/
        Path tagsRoot = dataRoot.resolve("tags");
        if (Files.isDirectory(tagsRoot)) {
            try (Stream<Path> walk = Files.walk(tagsRoot)) {
                walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json"))
                        .forEach(p -> {
                            String rel = tagsRoot.relativize(p).toString().replace('\\', '/');
                            String noExt = rel.substring(0, rel.length() - 5);
                            int slash = noExt.indexOf('/');
                            if (slash > 0) {
                                String afterFirst = noExt.substring(slash + 1);
                                validLatexCraftIds.add(afterFirst);
                                // MC 26.4 worldgen tags (e.g. tags/worldgen/biome/has_structure/foo.json -> #latexcraft:has_structure/foo)
                                if (noExt.startsWith("worldgen/")) {
                                    int secondSlash = afterFirst.indexOf('/');
                                    if (secondSlash > 0) {
                                        validLatexCraftIds.add(afterFirst.substring(secondSlash + 1));
                                    }
                                }
                            }
                        });
            }
        }
        // Add real structure template .nbt paths under data/latexcraft/structure/ (including nested jigsaw pieces)
        Path structuresRoot = dataRoot.resolve("structure");
        if (Files.isDirectory(structuresRoot)) {
            try (Stream<Path> walk = Files.walk(structuresRoot)) {
                walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".nbt"))
                        .forEach(p -> {
                            String rel = structuresRoot.relativize(p).toString().replace('\\', '/');
                            validLatexCraftIds.add(rel.substring(0, rel.length() - 4));
                        });
            }
        }

        // Parse every single datapack JSON and validate all latexcraft:* ID references
        for (Path jsonPath : allDataJsons) {
            JsonElement root = JsonParser.parseString(Files.readString(jsonPath, StandardCharsets.UTF_8));
            assertTrue(root.isJsonObject(), "Datapack JSON must be an object: " + jsonPath);

            String rel = dataRoot.relativize(jsonPath).toString().replace('\\', '/');
            List<String> latexRefs = new ArrayList<>();
            collectLatexCraftIdStrings(root, latexRefs);
            for (String ref : latexRefs) {
                String clean = ref.startsWith("#") ? ref.substring(1) : ref;
                String path = clean.substring("latexcraft:".length());
                // Skip advancement/translation keys or texture paths
                if (path.contains(".") || path.startsWith("textures/")) {
                    continue;
                }
                assertTrue(validLatexCraftIds.contains(path),
                        "Unknown latexcraft ID '" + ref + "' in datapack file " + rel);
            }
        }

        // Verify required dimension, dimension_type (incl. MC 26.4 8-digit ARGB cloud_color), and all 6 surreal multi-biomes exist
        assertTrue(Files.isRegularFile(dataRoot.resolve("dimension/latex_dimension.json")));
        Path dimTypePath = dataRoot.resolve("dimension_type/latex_dimension.json");
        assertTrue(Files.isRegularFile(dimTypePath));
        JsonObject dimAttrs = parseJsonObject(dimTypePath).getAsJsonObject("attributes");
        if (dimAttrs != null && dimAttrs.has("minecraft:visual/cloud_color")) {
            String cc = dimAttrs.get("minecraft:visual/cloud_color").getAsString();
            assertTrue(cc.matches("^#[0-9a-fA-F]{8}$"),
                    "MC 26.4 minecraft:visual/cloud_color must be 8-digit #AARRGGBB hex, got: " + cc);
        }
        assertEquals(12, ModIdsV2.BIOME_IDS.size());
        for (String biome : ModIdsV2.BIOME_IDS) {
            Path biomePath = dataRoot.resolve("worldgen/biome/" + biome + ".json");
            assertTrue(Files.isRegularFile(biomePath), "Missing biome JSON: " + biomePath);
        }

        // Verify all 63 v2/v1.0.56 block loot tables & all 10 entity loot tables exist
        for (String blockId : ModIdsV2.BLOCK_IDS) {
            assertTrue(Files.isRegularFile(dataRoot.resolve("loot_table/blocks/" + blockId + ".json")),
                    "Missing block loot table for v2 block: " + blockId);
        }
        for (String mobId : V2_MOB_MODEL_CLASSES.keySet()) {
            assertTrue(Files.isRegularFile(dataRoot.resolve("loot_table/entities/" + mobId + ".json")),
                    "Missing entity loot table for v2 mob: " + mobId);
        }

        // Boss-exclusive latex_tree_seeds check: present in leviathan loot, absent from leaves & chests
        String leviathanLoot = Files.readString(
                dataRoot.resolve("loot_table/entities/latex_leviathan.json"), StandardCharsets.UTF_8);
        assertTrue(leviathanLoot.contains("latexcraft:latex_tree_seeds"),
                "Leviathan loot table must include latexcraft:latex_tree_seeds");
        String leavesLoot = Files.readString(
                dataRoot.resolve("loot_table/blocks/latex_tree_leaves.json"), StandardCharsets.UTF_8);
        assertFalse(leavesLoot.contains("latex_tree_seeds"),
                "latex_tree_leaves must NOT drop latex_tree_seeds");

        // All 9 v2 advancements exist
        for (String advId : V2_ADVANCEMENT_IDS) {
            assertTrue(Files.isRegularFile(dataRoot.resolve("advancement/" + advId + ".json")),
                    "Missing v2 advancement: " + advId);
        }
    }

    // -------------------------------------------------------------------------
    // 6. All 8 .nbt Structures (Non-Empty Valid Gzip NBT)
    // -------------------------------------------------------------------------

    @Test
    void all8V2StructureNbtsExistAndAreValidNonEmptyGzipNbt() throws IOException {
        assertEquals(140, V2_STRUCTURE_NBTS.size());
        int validatedNbts = 0;
        for (String structureId : V2_STRUCTURE_NBTS) {
            Path singleNbt = dataRoot.resolve("structure/" + structureId + ".nbt");
            Path multiDir = dataRoot.resolve("structure/" + structureId);
            List<Path> nbtPaths;
            if (Files.isRegularFile(singleNbt)) {
                nbtPaths = List.of(singleNbt);
            } else if (Files.isDirectory(multiDir)) {
                try (Stream<Path> walk = Files.walk(multiDir)) {
                    nbtPaths = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".nbt"))
                            .sorted().toList();
                }
            } else {
                nbtPaths = List.of();
            }
            assertFalse(nbtPaths.isEmpty(), "Missing structure .nbt or piece dir for: " + structureId);
            for (Path nbtPath : nbtPaths) {
                byte[] compressed = Files.readAllBytes(nbtPath);
                assertTrue(compressed.length > 256, "Structure .nbt unexpectedly tiny: " + nbtPath);
                assertEquals((byte) 0x1F, compressed[0], "Not gzip (byte 0) in " + nbtPath);
                assertEquals((byte) 0x8B, compressed[1], "Not gzip (byte 1) in " + nbtPath);
                byte[] raw;
                try (InputStream gz = new GZIPInputStream(new ByteArrayInputStream(compressed))) {
                    raw = gz.readAllBytes();
                }
                assertTrue(raw.length > 512, "Decompressed NBT unexpectedly tiny: " + nbtPath);
                assertEquals(0x0A, raw[0], "NBT root tag must be TAG_Compound (0x0A) in " + nbtPath);
                validatedNbts++;
            }
        }
        assertTrue(validatedNbts >= 188, "Expected >=188 validated structure .nbt files across 112 structures, got " + validatedNbts);
    }

    // -------------------------------------------------------------------------
    // 7. Bilingual Translations (en_us.json & it_it.json)
    // -------------------------------------------------------------------------

    @Test
    void enUsAndItItContainEveryV2KeyWithFullParity() throws IOException {
        JsonObject enUs = parseJsonObject(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseJsonObject(assetsRoot.resolve("lang/it_it.json"));

        assertEquals(enUs.keySet(), itIt.keySet(),
                "en_us.json and it_it.json must have 100% key parity");

        List<String> requiredV2Keys = new ArrayList<>();
        for (String blockId : ModIdsV2.BLOCK_IDS) {
            requiredV2Keys.add("block.latexcraft." + blockId);
        }
        for (String itemId : ModIdsV2.STANDALONE_ITEM_IDS) {
            requiredV2Keys.add("item.latexcraft." + itemId);
        }
        for (String entityId : ModIdsV2.ENTITY_IDS) {
            requiredV2Keys.add("entity.latexcraft." + entityId);
        }
        for (String effectId : ModIdsV2.MOB_EFFECT_IDS) {
            requiredV2Keys.add("effect.latexcraft." + effectId);
        }
        requiredV2Keys.add("itemGroup.latexcraft." + ModIdsV2.CREATIVE_TAB_EXPANSION);
        for (String advId : V2_ADVANCEMENT_IDS) {
            requiredV2Keys.add("advancement.latexcraft." + advId + ".title");
            requiredV2Keys.add("advancement.latexcraft." + advId + ".description");
        }
        for (String biomeId : ModIdsV2.BIOME_IDS) {
            requiredV2Keys.add("biome.latexcraft." + biomeId);
        }
        for (String soundId : ModIdsV2.SOUND_IDS) {
            requiredV2Keys.add("subtitles.latexcraft." + soundId);
        }

        for (String key : requiredV2Keys) {
            assertTrue(enUs.has(key) && !enUs.get(key).getAsString().isBlank(),
                    "Missing or blank en_us.json key: " + key);
            assertTrue(itIt.has(key) && !itIt.get(key).getAsString().isBlank(),
                    "Missing or blank it_it.json key: " + key);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static JsonObject parseJsonObject(Path path) throws IOException {
        JsonElement el = JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }

    private static boolean isLatexCraftRef(String ref) {
        return ref != null && (ref.startsWith("latexcraft:") || !ref.contains(":"));
    }

    private static String stripLatexCraftNamespace(String ref) {
        return ref.startsWith("latexcraft:") ? ref.substring("latexcraft:".length()) : ref;
    }

    private static void collectModelRefsFromBlockstate(JsonObject bs, Set<String> out) {
        if (bs.has("variants") && bs.get("variants").isJsonObject()) {
            for (Map.Entry<String, JsonElement> e : bs.getAsJsonObject("variants").entrySet()) {
                collectApplyModelRefs(e.getValue(), out);
            }
        }
        if (bs.has("multipart") && bs.get("multipart").isJsonArray()) {
            for (JsonElement part : bs.getAsJsonArray("multipart")) {
                if (part.isJsonObject() && part.getAsJsonObject().has("apply")) {
                    collectApplyModelRefs(part.getAsJsonObject().get("apply"), out);
                }
            }
        }
    }

    private static void collectApplyModelRefs(JsonElement apply, Set<String> out) {
        if (apply.isJsonObject()) {
            JsonObject obj = apply.getAsJsonObject();
            if (obj.has("model") && obj.get("model").isJsonPrimitive()) {
                out.add(obj.get("model").getAsString());
            }
        } else if (apply.isJsonArray()) {
            for (JsonElement el : apply.getAsJsonArray()) {
                collectApplyModelRefs(el, out);
            }
        }
    }

    private static void collectModelRefsFromItemDef(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("model") && obj.get("model").isJsonPrimitive()) {
                out.add(obj.get("model").getAsString());
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                if (e.getValue().isJsonObject() || e.getValue().isJsonArray()) {
                    collectModelRefsFromItemDef(e.getValue(), out);
                }
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectModelRefsFromItemDef(el, out);
            }
        }
    }

    private static void collectLatexCraftIdStrings(JsonElement node, List<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonPrimitive() && node.getAsJsonPrimitive().isString()) {
            String s = node.getAsString();
            if (s.startsWith("latexcraft:") || s.startsWith("#latexcraft:")) {
                out.add(s);
            }
        } else if (node.isJsonObject()) {
            for (Map.Entry<String, JsonElement> e : node.getAsJsonObject().entrySet()) {
                // MC minecraft:vertical_gradient random_name is a PRNG seed identifier, not a registry ID
                if ("random_name".equals(e.getKey())) {
                    continue;
                }
                collectLatexCraftIdStrings(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectLatexCraftIdStrings(el, out);
            }
        }
    }

    private static int[] readPngDimensions(Path pngPath) throws IOException {
        byte[] header = Files.readAllBytes(pngPath);
        assertTrue(header.length >= 24, "PNG file too short: " + pngPath);
        // PNG magic: 89 50 4E 47 0D 0A 1A 0A
        assertEquals((byte) 0x89, header[0], "Bad PNG magic in " + pngPath);
        assertEquals((byte) 0x50, header[1], "Bad PNG magic in " + pngPath);
        assertEquals((byte) 0x4E, header[2], "Bad PNG magic in " + pngPath);
        assertEquals((byte) 0x47, header[3], "Bad PNG magic in " + pngPath);
        ByteBuffer buf = ByteBuffer.wrap(header, 16, 8);
        return new int[]{buf.getInt(), buf.getInt()};
    }
}
