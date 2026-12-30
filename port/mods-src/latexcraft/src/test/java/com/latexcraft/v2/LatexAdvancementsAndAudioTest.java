package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for all LatexCraft v1/v2/v1.0.56 advancements, EN/IT translation
 * parity, and {@code sounds.json} loudness, attenuation, and OGG Vorbis asset integrity.
 */
class LatexAdvancementsAndAudioTest {

    private static final List<String> V56_ADVANCEMENTS = List.of(
            "v2/visit_all_latex_biomes",
            "v2/discover_bio_dome",
            "v2/discover_resin_shrine",
            "v2/discover_refinery_tower",
            "v2/discover_all_latex_structures",
            "v2/slay_latex_predators",
            "v2/giant_latex_tank",
            "v2/vacuum_sealed",
            "v2/rose_crystal_artisan"
    );

    private static final Set<String> VALID_TRIGGERS = Set.of(
            "minecraft:location",
            "minecraft:player_killed_entity",
            "minecraft:player_hurt_entity",
            "minecraft:inventory_changed",
            "minecraft:placed_block",
            "minecraft:changed_dimension",
            "minecraft:effects_changed",
            "minecraft:tick",
            "minecraft:impossible"
    );

    private static final Set<String> GENTLE_AMBIENT_SOUNDS = Set.of(
            ModIdsV2.DIM_AMBIENT_WIND,
            ModIdsV2.DIM_AMBIENT_DRIP,
            ModIdsV2.DIM_CRYSTAL_CHIME,
            ModIdsV2.TANK_HUM,
            ModIdsV2.VACBED_PUMP,
            ModIdsV2.PORTAL_HUM
    );

    private static final Set<String> EPIC_REACH_SOUNDS = Set.of(
            ModIdsV2.LEVIATHAN_ROAR,
            ModIdsV2.LEVIATHAN_TENTACLE_SLAM,
            ModIdsV2.JUGGERNAUT_SLAM,
            ModIdsV2.JUGGERNAUT_DEATH,
            ModIdsV2.SENTINEL_BEAM,
            ModIdsV2.SWOOPER_SWOOP
    );

    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void allAdvancementsHaveValidMc264SchemasParentsIconsAndBilingualEnItKeys() throws IOException {
        Path advDir = dataRoot.resolve("advancement");
        List<Path> advFiles;
        try (Stream<Path> walk = Files.walk(advDir)) {
            advFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).sorted().toList();
        }
        assertTrue(advFiles.size() >= 27, "Expected >=27 total advancements (18 existing + 9 new), found " + advFiles.size());

        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));
        assertEquals(enUs.keySet(), itIt.keySet(), "en_us.json and it_it.json must have 100% key parity");

        Set<String> validItems = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        validItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        Map<String, String> parentOf = new HashMap<>();
        Set<String> allIds = new HashSet<>();
        for (Path p : advFiles) {
            String rel = advDir.relativize(p).toString().replace('\\', '/');
            String stem = rel.substring(0, rel.length() - ".json".length());
            allIds.add(stem);
            JsonObject adv = parseNoBom(p);

            // Display & icon validation
            assertTrue(adv.has("display") && adv.get("display").isJsonObject(), "Missing display in " + stem);
            JsonObject disp = adv.getAsJsonObject("display");
            JsonObject icon = disp.getAsJsonObject("icon");
            assertNotNull(icon, "Missing icon in " + stem);
            String iconId = icon.get("id").getAsString();
            assertTrue(iconId.startsWith("latexcraft:"), "Expected latexcraft icon in " + stem + ", got " + iconId);
            assertTrue(validItems.contains(iconId.substring("latexcraft:".length())),
                    "Unknown icon item ID in " + stem + ": " + iconId);

            // Bilingual title & description resolution
            String titleKey = disp.getAsJsonObject("title").get("translate").getAsString();
            String descKey = disp.getAsJsonObject("description").get("translate").getAsString();
            for (String key : List.of(titleKey, descKey)) {
                assertTrue(enUs.has(key) && !enUs.get(key).getAsString().isBlank(),
                        "Missing en_us translation '" + key + "' for advancement " + stem);
                assertTrue(itIt.has(key) && !itIt.get(key).getAsString().isBlank(),
                        "Missing it_it translation '" + key + "' for advancement " + stem);
            }

            if (adv.has("parent")) {
                String parent = adv.get("parent").getAsString();
                assertTrue(parent.startsWith("latexcraft:"), "Unexpected parent namespace in " + stem + ": " + parent);
                parentOf.put(stem, parent.substring("latexcraft:".length()));
            }

            // Criteria & MC 26.4 trigger validation
            assertTrue(adv.has("criteria") && adv.get("criteria").isJsonObject(), "Missing criteria in " + stem);
            JsonObject criteria = adv.getAsJsonObject("criteria");
            assertFalse(criteria.isEmpty(), "Empty criteria in " + stem);
            for (Map.Entry<String, JsonElement> ce : criteria.entrySet()) {
                JsonObject cObj = ce.getValue().getAsJsonObject();
                String trigger = cObj.get("trigger").getAsString();
                assertTrue(VALID_TRIGGERS.contains(trigger), "Unexpected trigger '" + trigger + "' in " + stem);
                if ("minecraft:location".equals(trigger)) {
                    JsonObject cond = cObj.getAsJsonObject("conditions");
                    JsonObject player = cond.getAsJsonObject("player");
                    assertEquals("minecraft:entity_properties", player.get("type").getAsString(),
                            "MC 26.4 location trigger must wrap player in minecraft:entity_properties in " + stem);
                    JsonObject loc = player.getAsJsonObject("predicate").getAsJsonObject("minecraft:location");
                    assertNotNull(loc, "Missing predicate.minecraft:location in " + stem);
                } else if ("minecraft:player_killed_entity".equals(trigger)) {
                    JsonObject entity = cObj.getAsJsonObject("conditions").getAsJsonObject("entity");
                    assertEquals("minecraft:entity_properties", entity.get("type").getAsString(),
                            "MC 26.4 player_killed_entity must wrap entity in minecraft:entity_properties in " + stem);
                    assertTrue(entity.getAsJsonObject("predicate").has("minecraft:entity_type"),
                            "Missing predicate.minecraft:entity_type in " + stem);
                }
            }
        }

        // Verify all 9 new v1.0.56 advancements exist & parent DAG is acyclic with zero broken parents
        for (String req : V56_ADVANCEMENTS) {
            assertTrue(allIds.contains(req), "Missing required v1.0.56 advancement: " + req);
        }
        for (Map.Entry<String, String> pe : parentOf.entrySet()) {
            assertTrue(allIds.contains(pe.getValue()),
                    "Advancement '" + pe.getKey() + "' points to missing parent '" + pe.getValue() + "'");
            // Walk parent chain to detect cycles
            Set<String> visited = new HashSet<>();
            String cur = pe.getKey();
            while (cur != null) {
                assertTrue(visited.add(cur), "Cycle in advancement parent chain at " + cur);
                cur = parentOf.get(cur);
            }
        }

        // Verify visit_all_latex_biomes covers all 6 biomes & slay_latex_predators covers all 6 predators
        JsonObject biomesAdv = parseNoBom(advDir.resolve("v2/visit_all_latex_biomes.json"));
        assertEquals(Set.copyOf(ModIdsV2.BIOME_IDS), biomesAdv.getAsJsonObject("criteria").keySet(),
                "visit_all_latex_biomes must cover all 6 surreal biomes");

        JsonObject predatorsAdv = parseNoBom(advDir.resolve("v2/slay_latex_predators.json"));
        assertEquals(Set.of(
                ModIdsV2.LATEX_PROWLER,
                ModIdsV2.RUBBER_WEAVER,
                ModIdsV2.GOO_SWOOPER,
                ModIdsV2.VULCANIZED_JUGGERNAUT,
                ModIdsV2.SPIRE_SENTINEL,
                ModIdsV2.ABYSSAL_GOO_HOUND
        ), predatorsAdv.getAsJsonObject("criteria").keySet(),
                "slay_latex_predators must cover all 6 new predators");
    }

    @Test
    void soundsJsonHasValidOggVorbisFilesSubtitlesAndStudioVolumeAttenuationCalibration() throws IOException {
        JsonObject soundsJson = parseNoBom(assetsRoot.resolve("sounds.json"));
        JsonObject enUs = parseNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itIt = parseNoBom(assetsRoot.resolve("lang/it_it.json"));

        assertEquals(59, soundsJson.size(), "Expected 59 sound events (8 v1 + 51 v2/v1.0.56)");

        Set<String> v2Ids = Set.copyOf(ModIdsV2.SOUND_IDS);
        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            String soundId = entry.getKey();
            JsonObject obj = entry.getValue().getAsJsonObject();

            String subKey = obj.get("subtitle").getAsString();
            assertEquals("subtitles.latexcraft." + soundId, subKey);
            assertTrue(enUs.has(subKey) && !enUs.get(subKey).getAsString().isBlank(), "Missing en_us subtitle: " + subKey);
            assertTrue(itIt.has(subKey) && !itIt.get(subKey).getAsString().isBlank(), "Missing it_it subtitle: " + subKey);

            JsonArray sounds = obj.getAsJsonArray("sounds");
            assertFalse(sounds.isEmpty(), "Empty sounds array for " + soundId);

            for (JsonElement sEl : sounds) {
                String ref;
                double volume = 1.0;
                double pitch = 1.0;
                int atten = 16;
                if (sEl.isJsonObject()) {
                    JsonObject sObj = sEl.getAsJsonObject();
                    ref = sObj.get("name").getAsString();
                    if (sObj.has("volume")) {
                        volume = sObj.get("volume").getAsDouble();
                    }
                    if (sObj.has("pitch")) {
                        pitch = sObj.get("pitch").getAsDouble();
                    }
                    if (sObj.has("attenuation_distance")) {
                        atten = sObj.get("attenuation_distance").getAsInt();
                    }
                } else {
                    ref = sEl.getAsString();
                }

                assertTrue(ref.startsWith("latexcraft:"), "Unexpected sound namespace: " + ref);
                Path ogg = assetsRoot.resolve("sounds/" + ref.substring("latexcraft:".length()) + ".ogg");
                assertTrue(Files.isRegularFile(ogg), "Missing OGG file: " + ogg);
                byte[] bytes = Files.readAllBytes(ogg);
                assertTrue(bytes.length > 256, "OGG unexpectedly tiny: " + ogg);
                assertEquals('O', (char) bytes[0]);
                assertEquals('g', (char) bytes[1]);
                assertEquals('g', (char) bytes[2]);
                assertEquals('S', (char) bytes[3]);

                assertTrue(volume > 0.0 && volume <= 1.0, "Out-of-bounds volume " + volume + " for " + soundId);
                assertTrue(pitch >= 0.5 && pitch <= 2.0, "Out-of-bounds pitch " + pitch + " for " + soundId);
                assertTrue(atten >= 4 && atten <= 64, "Out-of-bounds attenuation_distance " + atten + " for " + soundId);

                if (v2Ids.contains(soundId)) {
                    assertTrue(sEl.isJsonObject(), "All 51 v2 sounds must carry explicit volume & attenuation_distance: " + soundId);
                }
                if (GENTLE_AMBIENT_SOUNDS.contains(soundId)) {
                    assertTrue(volume >= 0.45 && volume <= 0.70,
                            "Ambient loop/FX " + soundId + " volume must sit in [0.45, 0.70], got " + volume);
                }
                if (EPIC_REACH_SOUNDS.contains(soundId)) {
                    assertTrue(atten >= 24 && atten <= 32,
                            "Epic boss/elite SFX " + soundId + " attenuation_distance must sit in [24, 32], got " + atten);
                }
            }
        }
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        String raw = Files.readString(path, StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in " + path);
        return JsonParser.parseString(raw).getAsJsonObject();
    }
}
