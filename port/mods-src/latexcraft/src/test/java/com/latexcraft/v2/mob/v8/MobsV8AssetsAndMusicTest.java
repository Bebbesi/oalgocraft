package com.latexcraft.v2.mob.v8;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.relic.ModMusicDiscsV7.MusicDiscSpec;
import com.latexcraft.v2.relic.ModMusicDiscsV8;
import com.latexcraft.v2.relic.ModMusicDiscsV8.RegisteredMusicDiscsV8;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import com.mojang.serialization.Lifecycle;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.sounds.JOrbisAudioStream;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.RegistryOps;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.JukeboxSong;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave {@code v1.0.66} ("The Grand Sovereign Apotheosis") verification suite for:
 * <ul>
 *   <li>8 globally unique MC 26.4 Spawn Eggs (Boss 9/10 + 2 Rideable Mounts + 4 V8 Creatures)
 *       with strict perceptual RGB distance verification against all 49 existing eggs.</li>
 *   <li>10 Studio Mono 44.1 kHz OGG Vorbis SFX ({@code sounds/mob/v8/*.ogg}), OpenAL-safe
 *       volumes {@code <= 1.0}, decoded end-to-end via MC 26.4 {@link JOrbisAudioStream}.</li>
 *   <li>2 Brand-New Original Looping Dimension OST Tracks ({@code music_crystal_caverns.ogg},
 *       {@code music_eclipse_pantheon.ogg}) + playable MC 26.4 Music Discs ({@link ModMusicDiscsV8},
 *       verified with {@link JukeboxSong#DIRECT_CODEC}, 6 total OSTs/discs).</li>
 *   <li>Conflict-free {@code _v66_mobs_v8_sounds.json} &amp; {@code _v66_mobs_v8_lang.json}
 *       fragments (100% EN/IT parity, natural Italian, zero BOM, zero collisions).</li>
 * </ul>
 */
class MobsV8AssetsAndMusicTest {

    private static final List<String> V8_ENTITIES = List.of(
            "obsidian_eclipse_archon",
            "velvet_abyss_hydra_queen",
            "obsidian_velvet_steed",
            "abyssal_manta_mount",
            "amethyst_crystal_fox",
            "obsidian_lantern_owl",
            "crimson_cavern_serpent",
            "pearlescent_jelly_leviathan"
    );

    private static final List<String> V8_SFX_EVENTS = List.of(
            "v8_archon_roar",
            "v8_archon_vortex",
            "v8_hydra_roar",
            "v8_hydra_surge",
            "v8_steed_neigh",
            "v8_manta_mount_call",
            "v8_fox_chirp",
            "v8_owl_hoot",
            "v8_serpent_hiss",
            "v8_jelly_pulse"
    );

    private static final List<String> V8_MUSIC_EVENTS = List.of(
            "music_crystal_caverns",
            "music_eclipse_pantheon"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath().normalize();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataLcRoot = candidate.resolve("src/main/resources/data/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void allEightV8SpawnEggsHaveGloballyUniqueTintsStrongPerceptualDistanceAndValidMc264Assets()
            throws IOException {
        assertEquals(8, V8_ENTITIES.size());

        Set<String> v8EggFiles = V8_ENTITIES.stream()
                .map(id -> id + "_spawn_egg.json")
                .collect(Collectors.toSet());

        Map<String, int[]> checkedTintPairs = new LinkedHashMap<>();
        int existingEggCount = 0;

        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).sorted().toList()) {
                String fname = p.getFileName().toString();
                if (v8EggFiles.contains(fname)) {
                    continue;
                }
                existingEggCount++;
                JsonObject existing = parseJsonNoBom(p);
                JsonObject modelObj = existing.getAsJsonObject("model");
                if (modelObj != null && modelObj.has("tints")) {
                    JsonArray tints = modelObj.getAsJsonArray("tints");
                    if (tints.size() == 2) {
                        checkedTintPairs.put(
                                fname,
                                new int[]{
                                        tints.get(0).getAsJsonObject().get("value").getAsInt(),
                                        tints.get(1).getAsJsonObject().get("value").getAsInt()
                                }
                        );
                    }
                }
            }
        }
        assertTrue(existingEggCount >= 49, "Expected >= 49 existing spawn eggs before Wave v1.0.66, found " + existingEggCount);
        assertTrue(checkedTintPairs.size() >= 38,
                "Expected >=38 existing tinted spawn eggs before V8, found " + checkedTintPairs.size());

        for (String mobId : V8_ENTITIES) {
            String eggId = mobId + "_spawn_egg";
            Path itemDefPath = assetsRoot.resolve("items/" + eggId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + eggId + ".json");

            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing 3-layer item model: " + modelPath);

            JsonObject itemDef = parseJsonNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj);
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, modelObj.get("model").getAsString());

            JsonArray tints = modelObj.getAsJsonArray("tints");
            assertNotNull(tints);
            assertEquals(2, tints.size(), eggId + ": expected 2 constant ARGB tints");
            int primary = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int secondary = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertEquals("minecraft:constant", tints.get(0).getAsJsonObject().get("type").getAsString());
            assertEquals("minecraft:constant", tints.get(1).getAsJsonObject().get("type").getAsString());
            assertNotEquals(primary, secondary, eggId + ": primary and secondary tints must differ");

            double selfContrast = redmeanDistance(primary, secondary);
            assertTrue(selfContrast >= 150.0,
                    eggId + ": insufficient primary/secondary contrast (" + selfContrast + ")");

            for (Map.Entry<String, int[]> other : checkedTintPairs.entrySet()) {
                int[] oPair = other.getValue();
                assertFalse(oPair[0] == primary && oPair[1] == secondary,
                        eggId + ": exact tint pair collision with " + other.getKey());
                double euclid6D = pairEuclidean6D(primary, secondary, oPair[0], oPair[1]);
                double perceptual = pairRedmeanDistance(primary, secondary, oPair[0], oPair[1]);
                assertTrue(euclid6D >= 70.0,
                        eggId + ": 6D RGB Euclidean distance too close (" + euclid6D + ") to " + other.getKey());
                assertTrue(perceptual >= 90.0,
                        eggId + ": Redmean perceptual RGB distance too close (" + perceptual + ") to " + other.getKey());
            }
            checkedTintPairs.put(eggId + ".json", new int[]{primary, secondary});

            JsonObject modelJson = parseJsonNoBom(modelPath);
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString());
            JsonObject textures = modelJson.getAsJsonObject("textures");
            assertEquals("latexcraft:item/v3_spawn_egg_base", textures.get("layer0").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_overlay", textures.get("layer1").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_gloss", textures.get("layer2").getAsString());

            for (Map.Entry<String, JsonElement> te : textures.entrySet()) {
                String ref = te.getValue().getAsString();
                Path png = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                assertTrue(Files.isRegularFile(png), eggId + ": missing texture PNG " + png);
                int[] dims = readPngDimensions(png);
                assertEquals(32, dims[0]);
                assertEquals(32, dims[1]);
            }
        }
    }

    @Test
    void allTenStudioOggVorbisSfxDecodeCleanlyThroughMc264VorbisMono44kHzAndOpenAlSafe() throws IOException {
        JsonObject fragment = parseJsonNoBom(fragmentsDir.resolve("_v66_mobs_v8_sounds.json"));
        JsonObject sharedSounds = parseJsonNoBom(assetsRoot.resolve("sounds.json"));

        Set<String> expectedAllEvents = new HashSet<>(V8_SFX_EVENTS);
        expectedAllEvents.addAll(V8_MUSIC_EVENTS);
        assertEquals(12, expectedAllEvents.size());
        assertEquals(expectedAllEvents, fragment.keySet(),
                "_v66_mobs_v8_sounds.json must declare exact 10 V8 SFX + 2 V8 music OST events");

        Path v8SoundDir = assetsRoot.resolve("sounds/mob/v8");
        assertTrue(Files.isDirectory(v8SoundDir), "Missing sounds/mob/v8 directory");
        List<Path> diskOggs;
        try (Stream<Path> s = Files.list(v8SoundDir)) {
            diskOggs = s.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".ogg")).sorted().toList();
        }
        assertEquals(10, diskOggs.size(), "Expected exact 10 studio OGG files under sounds/mob/v8/");

        for (String eventId : V8_SFX_EVENTS) {
            assertTrue(sharedSounds.has(eventId), "V8 SFX event must be folded into shared sounds.json: " + eventId);

            JsonObject ev = fragment.getAsJsonObject(eventId);
            assertEquals("subtitles.latexcraft." + eventId, ev.get("subtitle").getAsString());

            JsonArray sounds = ev.getAsJsonArray("sounds");
            assertEquals(1, sounds.size());
            JsonObject sObj = sounds.get(0).getAsJsonObject();
            String name = sObj.get("name").getAsString();
            assertEquals("latexcraft:mob/v8/" + eventId, name);

            double vol = sObj.get("volume").getAsDouble();
            int atten = sObj.get("attenuation_distance").getAsInt();
            assertTrue(vol > 0.0 && vol <= 1.0, eventId + ": OpenAL-unsafe volume: " + vol);
            assertTrue(atten >= 12 && atten <= 48, eventId + ": attenuation out of [12..48]: " + atten);

            Path oggPath = assetsRoot.resolve("sounds/" + name.substring("latexcraft:".length()) + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG SFX file: " + oggPath);

            OggFrameInfo frame = inspectOggVorbisFraming(oggPath);
            assertEquals(1, frame.channels(), eventId + ": must be mono (1ch)");
            assertEquals(44_100, frame.sampleRate(), eventId + ": must be 44.1 kHz");

            DecodedAudioStats stats = decodeViaJOrbis(oggPath);
            assertEquals(1, stats.channels(), eventId + ": decoded channels mismatch");
            assertEquals(44_100.0F, stats.sampleRate(), 1.0F, eventId + ": decoded sample rate mismatch");
            assertTrue(stats.durationSeconds() >= 0.80 && stats.durationSeconds() <= 2.30,
                    eventId + ": unexpected SFX duration " + stats.durationSeconds() + "s");
            assertTrue(stats.peakDbfs() <= -0.8 && stats.peakDbfs() >= -5.0,
                    eventId + ": SFX peak out of studio calibrated range: " + stats.peakDbfs() + " dBFS");
            assertTrue(stats.rmsDbfs() > -28.0,
                    eventId + ": SFX unexpectedly silent (RMS=" + stats.rmsDbfs() + " dBFS)");
            assertTrue(Math.abs(stats.firstSample()) < 0.05F && Math.abs(stats.lastSample()) < 0.05F,
                    eventId + ": SFX missing smooth fade-in/out");
        }
    }

    @Test
    void bothNewDimensionOstTracksDecodeCleanlyThroughMc264VorbisWithSeamlessLoopAndStudioLoudness()
            throws IOException {
        JsonObject fragment = parseJsonNoBom(fragmentsDir.resolve("_v66_mobs_v8_sounds.json"));
        JsonObject sharedSounds = parseJsonNoBom(assetsRoot.resolve("sounds.json"));

        for (MusicDiscSpec spec : ModMusicDiscsV8.ALL_SPECS) {
            String soundId = spec.soundEventId();
            assertTrue(sharedSounds.has(soundId), "V8 music event must be folded into shared sounds.json: " + soundId);
            assertTrue(fragment.has(soundId), "Missing music event in _v66_mobs_v8_sounds.json: " + soundId);

            JsonObject ev = fragment.getAsJsonObject(soundId);
            assertEquals("subtitles.latexcraft." + soundId, ev.get("subtitle").getAsString());
            JsonArray arr = ev.getAsJsonArray("sounds");
            assertEquals(1, arr.size());
            JsonObject sObj = arr.get(0).getAsJsonObject();
            assertEquals("latexcraft:music/" + soundId, sObj.get("name").getAsString());
            assertTrue(sObj.has("stream") && sObj.get("stream").getAsBoolean(),
                    soundId + ": music OST must declare \"stream\": true");
            double vol = sObj.get("volume").getAsDouble();
            assertTrue(vol > 0.0 && vol <= 1.0, soundId + ": out-of-bounds volume " + vol);

            Path oggPath = assetsRoot.resolve("sounds/music/" + soundId + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OST .ogg track: " + oggPath);
            assertTrue(Files.size(oggPath) > 100_000L, soundId + ": music OGG unexpectedly small");

            OggFrameInfo frame = inspectOggVorbisFraming(oggPath);
            assertEquals(1, frame.channels(), soundId + ": expected mono 1ch for SoundscapeIntegrityTest parity");
            assertEquals(44_100, frame.sampleRate(), soundId + ": expected 44.1 kHz studio sample rate");

            DecodedAudioStats stats = decodeViaJOrbis(oggPath);
            assertEquals(1, stats.channels());
            assertEquals(44_100.0F, stats.sampleRate(), 1.0F);
            assertEquals(spec.lengthInSeconds(), stats.durationSeconds(), 0.15,
                    soundId + ": JukeboxSong duration must match actual decoded OST length");
            assertTrue(stats.durationSeconds() >= 45.0 && stats.durationSeconds() <= 60.0,
                    soundId + ": expected OST duration in [45..60]s, got " + stats.durationSeconds());
            assertTrue(stats.peakDbfs() <= -4.0 && stats.peakDbfs() >= -8.5,
                    soundId + ": OST peak must lie in [-8.5..-4.0] dBFS, got " + stats.peakDbfs());
            assertTrue(stats.rmsDbfs() > -32.0,
                    soundId + ": OST appears silent (RMS=" + stats.rmsDbfs() + " dBFS)");
            float seamDiff = Math.abs(stats.lastSample() - stats.firstSample());
            assertTrue(seamDiff < 0.02F,
                    soundId + ": audible loop-seam discontinuity: " + seamDiff);
        }
    }

    @Test
    void modMusicDiscsV8JukeboxSongDirectCodecRoundtripAssetsRecipesAndComparatorUniquenessHold()
            throws IOException {
        // 1. Standalone DeferredRegister contract & server safety
        DeferredRegister.Items testReg = DeferredRegister.createItems(ModMusicDiscsV8.MOD_ID);
        RegisteredMusicDiscsV8 reg = ModMusicDiscsV8.register(testReg);
        assertNotNull(reg);
        assertEquals(reg, ModMusicDiscsV8.getRegistered());
        assertEquals(2, reg.asList().size());

        List<String> actualIds = reg.asList().stream()
                .map(DeferredItem::getId)
                .map(id -> {
                    assertEquals("latexcraft", id.getNamespace());
                    return id.getPath();
                })
                .toList();
        assertEquals(ModMusicDiscsV8.REGISTERED_ITEM_IDS, actualIds);

        String src = Files.readString(
                moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/ModMusicDiscsV8.java"),
                StandardCharsets.UTF_8);
        assertFalse(src.contains("net.minecraft.client"), "Forbidden client import in ModMusicDiscsV8.java");
        assertTrue(src.contains(".jukeboxPlayable("), "ModMusicDiscsV8 must wire MC 26.4 jukeboxPlayable");

        // 2. Build in-memory SoundEvent lookup covering all 6 OST sound events and verify JukeboxSong.DIRECT_CODEC
        Map<ResourceKey<SoundEvent>, Holder.Reference<SoundEvent>> soundHolders = new HashMap<>();
        HolderLookup.RegistryLookup<SoundEvent> soundLookup = new HolderLookup.RegistryLookup<>() {
            @Override
            public ResourceKey<? extends net.minecraft.core.Registry<? extends SoundEvent>> key() {
                return Registries.SOUND_EVENT;
            }

            @Override
            public Lifecycle registryLifecycle() {
                return Lifecycle.stable();
            }

            @Override
            public Optional<Holder.Reference<SoundEvent>> get(ResourceKey<SoundEvent> resourceKey) {
                return Optional.ofNullable(soundHolders.get(resourceKey));
            }

            @Override
            public Optional<HolderSet.Named<SoundEvent>> get(TagKey<SoundEvent> tagKey) {
                return Optional.empty();
            }

            @Override
            public Stream<Holder.Reference<SoundEvent>> listElements() {
                return soundHolders.values().stream();
            }

            @Override
            public Stream<HolderSet.Named<SoundEvent>> listTags() {
                return Stream.empty();
            }
        };
        for (String ev : List.of(
                "music_velvet_twilight", "music_abyssal_depths", "music_obsidian_citadel",
                "music_boss_sovereigns", "music_crystal_caverns", "music_eclipse_pantheon")) {
            ResourceKey<SoundEvent> key = ResourceKey.create(Registries.SOUND_EVENT, ModIdsV2.id(ev));
            soundHolders.put(key, Holder.Reference.createStandAlone(soundLookup, key));
        }

        RegistryOps<JsonElement> registryOps = RegistryOps.create(
                JsonOps.INSTANCE, HolderLookup.Provider.create(Stream.of(soundLookup)));

        // Verify ALL 6 jukebox_song/*.json files across V7 + V8 decode cleanly with 6 unique comparator outputs!
        Set<Integer> allComparators = new HashSet<>();
        List<Path> allSongFiles;
        try (Stream<Path> s = Files.list(dataLcRoot.resolve("jukebox_song"))) {
            allSongFiles = s.filter(p -> p.toString().endsWith(".json")).sorted().toList();
        }
        assertEquals(6, allSongFiles.size(), "Expected 6 total jukebox_song definitions (4 V7 + 2 V8)");
        for (Path songFile : allSongFiles) {
            JsonObject rawObj = parseJsonNoBom(songFile);
            DataResult<JukeboxSong> decoded = JukeboxSong.DIRECT_CODEC.parse(registryOps, rawObj);
            assertTrue(decoded.isSuccess(), songFile.getFileName() + ": DIRECT_CODEC decode failed: " + decoded.error());
            int comp = decoded.getOrThrow().comparatorOutput();
            assertTrue(comp >= 1 && comp <= 15, songFile.getFileName() + ": comparator out of [1..15]: " + comp);
            assertTrue(allComparators.add(comp), "Duplicate comparator_output across 6 music discs: " + comp);
        }
        assertEquals(6, allComparators.size());

        // Detailed roundtrip + asset + recipe check for both V8 discs
        for (MusicDiscSpec spec : ModMusicDiscsV8.ALL_SPECS) {
            Path songPath = dataLcRoot.resolve("jukebox_song/" + spec.songId() + ".json");
            JsonObject rawObj = parseJsonNoBom(songPath);
            JukeboxSong song = JukeboxSong.DIRECT_CODEC.parse(registryOps, rawObj).getOrThrow();

            assertEquals(spec.lengthInSeconds(), song.lengthInSeconds(), 1.0e-4F);
            assertEquals(spec.comparatorOutput(), song.comparatorOutput());
            assertEquals(ModIdsV2.id(spec.soundEventId()), song.soundEvent().unwrapKey().orElseThrow().identifier());
            assertTrue(song.description().getContents() instanceof TranslatableContents);
            assertEquals(spec.descriptionKey(), ((TranslatableContents) song.description().getContents()).getKey());

            JsonElement encoded = JukeboxSong.DIRECT_CODEC.encodeStart(registryOps, song).getOrThrow();
            JukeboxSong roundtrip = JukeboxSong.DIRECT_CODEC.parse(registryOps, encoded).getOrThrow();
            assertEquals(song.lengthInSeconds(), roundtrip.lengthInSeconds(), 1.0e-4F);
            assertEquals(song.comparatorOutput(), roundtrip.comparatorOutput());
            assertEquals(song.soundEvent().unwrapKey(), roundtrip.soundEvent().unwrapKey());
            assertEquals(song.description(), roundtrip.description());

            String itemId = spec.itemId();
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertEquals("minecraft:model", itemDef.getAsJsonObject("model").get("type").getAsString());
            assertEquals("latexcraft:item/" + itemId, itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject modelJson = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString());
            assertEquals("latexcraft:item/" + itemId, modelJson.getAsJsonObject("textures").get("layer0").getAsString());

            Path pngPath = assetsRoot.resolve("textures/item/" + itemId + ".png");
            assertTrue(Files.isRegularFile(pngPath), "Missing 32x32 disc texture: " + pngPath);
            BufferedImage img = ImageIO.read(pngPath.toFile());
            assertEquals(32, img.getWidth());
            assertEquals(32, img.getHeight());
            int painted = 0;
            int maxRgb = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        painted++;
                        maxRgb = Math.max(maxRgb, Math.max((argb >>> 16) & 0xFF, Math.max((argb >>> 8) & 0xFF, argb & 0xFF)));
                    }
                }
            }
            assertTrue(painted >= 350, itemId + ": disc icon under-painted: " + painted);
            assertTrue(maxRgb <= 232, itemId + ": exceeds Bliss anti-bloom maxRGB<=232: " + maxRgb);

            Path recipePath = dataLcRoot.resolve("recipe/" + itemId + ".json");
            assertTrue(Files.isRegularFile(recipePath), "Missing disc recipe: " + recipePath);
            JsonObject recipe = parseJsonNoBom(recipePath);
            assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
            assertEquals("latexcraft:" + itemId, recipe.getAsJsonObject("result").get("id").getAsString());
            for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
                String ing = e.getValue().getAsString();
                if (ing.startsWith("latexcraft:")) {
                    String stem = ing.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Disc recipe " + itemId + " references missing item: " + ing);
                }
            }
        }
    }

    @Test
    void v8LangFragmentHas100PercentEnItParityNaturalItalianZeroBomAndZeroSharedCollisions() throws IOException {
        JsonObject root = parseJsonNoBom(fragmentsDir.resolve("_v66_mobs_v8_lang.json"));
        JsonObject en = root.getAsJsonObject("en_us");
        JsonObject it = root.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (String mobId : V8_ENTITIES) {
            expectedKeys.add("entity.latexcraft." + mobId);
            expectedKeys.add("item.latexcraft." + mobId + "_spawn_egg");
        }
        for (String soundId : V8_SFX_EVENTS) {
            expectedKeys.add("subtitles.latexcraft." + soundId);
        }
        for (MusicDiscSpec spec : ModMusicDiscsV8.ALL_SPECS) {
            expectedKeys.add("subtitles.latexcraft." + spec.soundEventId());
            expectedKeys.add("music.latexcraft." + spec.soundEventId());
            expectedKeys.add("item.latexcraft." + spec.itemId());
            expectedKeys.add(spec.descriptionKey());
            expectedKeys.add(spec.loreKey());
        }
        assertEquals(36, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject existingIt = parseJsonNoBom(assetsRoot.resolve("lang/it_it.json"));
        for (String key : expectedKeys) {
            assertTrue(existingEn.has(key), "Fragment key must be folded into shared en_us.json: " + key);
            assertTrue(existingIt.has(key), "Fragment key must be folded into shared it_it.json: " + key);
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN value: " + key);
            assertFalse(itVal.isBlank(), "Blank IT value: " + key);
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static double redmeanDistance(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF;
        int g1 = (argb1 >>> 8) & 0xFF;
        int b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF;
        int g2 = (argb2 >>> 8) & 0xFF;
        int b2 = argb2 & 0xFF;
        double rMean = 0.5 * (r1 + r2);
        double dr = r1 - r2;
        double dg = g1 - g2;
        double db = b1 - b2;
        return Math.sqrt(
                (2.0 + rMean / 256.0) * dr * dr
                        + 4.0 * dg * dg
                        + (2.0 + (255.0 - rMean) / 256.0) * db * db
        );
    }

    private static double pairRedmeanDistance(int p1, int s1, int p2, int s2) {
        return Math.hypot(redmeanDistance(p1, p2), redmeanDistance(s1, s2));
    }

    private static double pairEuclidean6D(int p1, int s1, int p2, int s2) {
        int dr1 = ((p1 >>> 16) & 0xFF) - ((p2 >>> 16) & 0xFF);
        int dg1 = ((p1 >>> 8) & 0xFF) - ((p2 >>> 8) & 0xFF);
        int db1 = (p1 & 0xFF) - (p2 & 0xFF);
        int dr2 = ((s1 >>> 16) & 0xFF) - ((s2 >>> 16) & 0xFF);
        int dg2 = ((s1 >>> 8) & 0xFF) - ((s2 >>> 8) & 0xFF);
        int db2 = (s1 & 0xFF) - (s2 & 0xFF);
        return Math.sqrt(dr1 * dr1 + dg1 * dg1 + db1 * db1 + dr2 * dr2 + dg2 * dg2 + db2 * db2);
    }

    private record OggFrameInfo(int channels, int sampleRate, long maxGranule) {}

    private static OggFrameInfo inspectOggVorbisFraming(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        assertTrue(bytes.length > 1024, oggPath.getFileName() + ": OGG unexpectedly small");
        assertEquals('O', (char) bytes[0]);
        assertEquals('g', (char) bytes[1]);
        assertEquals('g', (char) bytes[2]);
        assertEquals('S', (char) bytes[3]);

        byte[] needle = new byte[]{0x01, 'v', 'o', 'r', 'b', 'i', 's'};
        int vIdx = indexOf(bytes, needle);
        assertTrue(vIdx >= 0 && vIdx + 16 < bytes.length,
                oggPath.getFileName() + ": missing \\x01vorbis identification header");
        int channels = bytes[vIdx + 11] & 0xFF;
        int sampleRate = ByteBuffer.wrap(bytes, vIdx + 12, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();

        long maxGranule = 0L;
        int offset = 0;
        int pages = 0;
        while (offset + 27 <= bytes.length) {
            assertEquals('O', (char) bytes[offset]);
            assertEquals('g', (char) bytes[offset + 1]);
            assertEquals('g', (char) bytes[offset + 2]);
            assertEquals('S', (char) bytes[offset + 3]);
            long granule = ByteBuffer.wrap(bytes, offset + 6, 8).order(ByteOrder.LITTLE_ENDIAN).getLong();
            if (granule > maxGranule) {
                maxGranule = granule;
            }
            int segCount = bytes[offset + 26] & 0xFF;
            assertTrue(offset + 27 + segCount <= bytes.length);
            int bodyLen = 0;
            for (int i = 0; i < segCount; i++) {
                bodyLen += bytes[offset + 27 + i] & 0xFF;
            }
            offset += 27 + segCount + bodyLen;
            pages++;
        }
        assertEquals(bytes.length, offset, oggPath.getFileName() + ": trailing bytes after last Ogg page");
        assertTrue(pages >= 3);
        return new OggFrameInfo(channels, sampleRate, maxGranule);
    }

    private record DecodedAudioStats(
            int channels,
            float sampleRate,
            long sampleCount,
            double durationSeconds,
            double peakDbfs,
            double rmsDbfs,
            float firstSample,
            float lastSample
    ) {}

    private static DecodedAudioStats decodeViaJOrbis(Path oggPath) throws IOException {
        byte[] bytes = Files.readAllBytes(oggPath);
        final long[] count = {0L};
        final float[] peak = {0.0F};
        final double[] sumSq = {0.0};
        final float[] first = {Float.NaN};
        final float[] last = {0.0F};
        int channels;
        float rate;

        try (JOrbisAudioStream stream = new JOrbisAudioStream(new ByteArrayInputStream(bytes))) {
            AudioFormat fmt = stream.getFormat();
            channels = fmt.getChannels();
            rate = fmt.getSampleRate();
            while (stream.readChunk(sample -> {
                assertTrue(Float.isFinite(sample), "Non-finite PCM sample in " + oggPath.getFileName());
                if (count[0] == 0L) {
                    first[0] = sample;
                }
                last[0] = sample;
                count[0]++;
                float abs = Math.abs(sample);
                if (abs > peak[0]) {
                    peak[0] = abs;
                }
                sumSq[0] += (double) sample * (double) sample;
            })) {
                // consume entire Vorbis stream
            }
        }
        double dur = count[0] / (double) rate;
        double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, peak[0]));
        double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / Math.max(1L, count[0]))));
        return new DecodedAudioStats(channels, rate, count[0], dur, peakDb, rmsDb, first[0], last[0]);
    }

    private static int indexOf(byte[] haystack, byte[] needle) {
        outer:
        for (int i = 0; i <= haystack.length - needle.length; i++) {
            for (int j = 0; j < needle.length; j++) {
                if (haystack[i + j] != needle[j]) {
                    continue outer;
                }
            }
            return i;
        }
        return -1;
    }

    private static int[] readPngDimensions(Path pngPath) throws IOException {
        byte[] bytes = Files.readAllBytes(pngPath);
        assertTrue(bytes.length >= 24);
        assertEquals((byte) 0x89, bytes[0]);
        assertEquals((byte) 0x50, bytes[1]);
        assertEquals((byte) 0x4E, bytes[2]);
        assertEquals((byte) 0x47, bytes[3]);
        ByteBuffer buf = ByteBuffer.wrap(bytes, 16, 8).order(ByteOrder.BIG_ENDIAN);
        return new int[]{buf.getInt(), buf.getInt()};
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && raw[0] == (byte) 0xEF
                        && raw[1] == (byte) 0xBB
                        && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
