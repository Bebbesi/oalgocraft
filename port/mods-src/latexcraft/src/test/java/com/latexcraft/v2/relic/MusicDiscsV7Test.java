package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.relic.ModMusicDiscsV7.MusicDiscSpec;
import com.latexcraft.v2.relic.ModMusicDiscsV7.RegisteredMusicDiscs;
import com.mojang.serialization.DataResult;
import com.mojang.serialization.JsonOps;
import com.mojang.serialization.Lifecycle;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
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
 * Standalone Wave v1.0.65 verification suite for the 4 playable Latex Dimension Music Discs
 * ({@link ModMusicDiscsV7}), including genuine MC 26.4 {@link JukeboxSong#DIRECT_CODEC} JSON
 * roundtrip verification against the 4 looping dimension OST sound events.
 */
class MusicDiscsV7Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataLcRoot;
    private static Path fragmentsDir;

    @BeforeAll
    static void locateRoots() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataLcRoot = candidate.resolve("src/main/resources/data/latexcraft");
        fragmentsDir = candidate.resolve("src/test/resources/_fragments");
    }

    @Test
    void jukeboxSongDirectCodecRoundtripsAllFourDimensionOstSongsCleanly() throws IOException {
        // Build an in-memory SoundEvent HolderLookup containing our 4 existing dimension OST events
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
        for (MusicDiscSpec spec : ModMusicDiscsV7.ALL_SPECS) {
            Identifier soundId = ModIdsV2.id(spec.soundEventId());
            ResourceKey<SoundEvent> key = ResourceKey.create(Registries.SOUND_EVENT, soundId);
            soundHolders.put(key, Holder.Reference.createStandAlone(soundLookup, key));
        }

        HolderLookup.Provider lookupProvider = HolderLookup.Provider.create(Stream.of(soundLookup));
        RegistryOps<JsonElement> registryOps = RegistryOps.create(JsonOps.INSTANCE, lookupProvider);

        JsonObject soundsJson = parseJsonNoBom(assetsRoot.resolve("sounds.json"));
        Set<Integer> seenComparatorOutputs = new HashSet<>();

        for (MusicDiscSpec spec : ModMusicDiscsV7.ALL_SPECS) {
            Path songJsonPath = dataLcRoot.resolve("jukebox_song/" + spec.songId() + ".json");
            assertTrue(Files.isRegularFile(songJsonPath), "Missing jukebox_song JSON: " + songJsonPath);
            JsonObject rawObj = parseJsonNoBom(songJsonPath);

            // 1. Decode via real MC 26.4 JukeboxSong.DIRECT_CODEC
            DataResult<JukeboxSong> decodedRes = JukeboxSong.DIRECT_CODEC.parse(registryOps, rawObj);
            assertTrue(decodedRes.isSuccess(),
                    spec.songId() + ": JukeboxSong.DIRECT_CODEC decode failed: " + decodedRes.error());
            JukeboxSong song = decodedRes.getOrThrow();

            assertEquals(spec.lengthInSeconds(), song.lengthInSeconds(), 1.0e-4F, spec.songId() + " duration mismatch");
            assertEquals(spec.comparatorOutput(), song.comparatorOutput(), spec.songId() + " comparator mismatch");
            assertTrue(song.lengthInTicks() >= 900, spec.songId() + " lengthInTicks unexpectedly short");
            assertTrue(seenComparatorOutputs.add(song.comparatorOutput()),
                    "Duplicate comparator_output across discs: " + song.comparatorOutput());

            assertTrue(song.soundEvent().unwrapKey().isPresent());
            assertEquals(ModIdsV2.id(spec.soundEventId()), song.soundEvent().unwrapKey().get().identifier());

            assertTrue(song.description().getContents() instanceof TranslatableContents);
            TranslatableContents tc = (TranslatableContents) song.description().getContents();
            assertEquals(spec.descriptionKey(), tc.getKey());

            // 2. Re-encode via JukeboxSong.DIRECT_CODEC and verify exact roundtrip equality
            DataResult<JsonElement> encodedRes = JukeboxSong.DIRECT_CODEC.encodeStart(registryOps, song);
            assertTrue(encodedRes.isSuccess(),
                    spec.songId() + ": JukeboxSong.DIRECT_CODEC encode failed: " + encodedRes.error());
            DataResult<JukeboxSong> roundtripRes = JukeboxSong.DIRECT_CODEC.parse(registryOps, encodedRes.getOrThrow());
            assertTrue(roundtripRes.isSuccess(),
                    spec.songId() + ": JukeboxSong.DIRECT_CODEC roundtrip failed: " + roundtripRes.error());
            JukeboxSong roundtrip = roundtripRes.getOrThrow();
            assertEquals(song.lengthInSeconds(), roundtrip.lengthInSeconds(), 1.0e-4F);
            assertEquals(song.comparatorOutput(), roundtrip.comparatorOutput());
            assertEquals(song.soundEvent().unwrapKey(), roundtrip.soundEvent().unwrapKey());
            assertEquals(song.description(), roundtrip.description());

            // 3. Verify backing OST sound event exists in sounds.json and ModIdsV2.SOUND_IDS
            assertTrue(ModIdsV2.SOUND_IDS.contains(spec.soundEventId()),
                    "Missing sound event in ModIdsV2.SOUND_IDS: " + spec.soundEventId());
            assertTrue(soundsJson.has(spec.soundEventId()),
                    "Missing sound event in sounds.json: " + spec.soundEventId());
            Path oggPath = assetsRoot.resolve("sounds/music/" + spec.soundEventId() + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OST .ogg track: " + oggPath);
        }
        assertEquals(4, seenComparatorOutputs.size());
    }

    @Test
    void standaloneDeferredRegisterContractAndZeroClientImportsHold() throws IOException {
        DeferredRegister.Items testReg = DeferredRegister.createItems(ModMusicDiscsV7.MOD_ID);
        RegisteredMusicDiscs reg = ModMusicDiscsV7.register(testReg);
        assertNotNull(reg);
        assertEquals(reg, ModMusicDiscsV7.getRegistered());
        assertEquals(4, reg.asList().size());

        List<String> actualIds = reg.asList().stream()
                .map(DeferredItem::getId)
                .map(id -> {
                    assertEquals("latexcraft", id.getNamespace());
                    return id.getPath();
                })
                .toList();
        assertEquals(ModMusicDiscsV7.REGISTERED_ITEM_IDS, actualIds);

        String src = Files.readString(
                moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic/ModMusicDiscsV7.java"),
                StandardCharsets.UTF_8);
        assertFalse(src.contains("net.minecraft.client"), "Forbidden client import in ModMusicDiscsV7.java");
        assertTrue(src.contains(".jukeboxPlayable("), "ModMusicDiscsV7 must wire MC 26.4 Item.Properties.jukeboxPlayable");
    }

    @Test
    void discItemDefsModelsCrisp32x32TexturesRecipesAndLangFragmentAreValid() throws IOException {
        for (MusicDiscSpec spec : ModMusicDiscsV7.ALL_SPECS) {
            String itemId = spec.itemId();

            // 1. MC 26.4 item def + model
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelObj.get("type").getAsString());
            assertEquals("latexcraft:item/" + itemId, modelObj.get("model").getAsString());

            JsonObject modelJson = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", modelJson.get("parent").getAsString());
            assertEquals("latexcraft:item/" + itemId, modelJson.getAsJsonObject("textures").get("layer0").getAsString());

            // 2. Crisp 32x32 vinyl/obsidian icon (Bliss-safe maxRGB <= 232)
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
            assertTrue(painted >= 300, itemId + " disc icon under-painted: " + painted);
            assertTrue(maxRgb <= 232, itemId + " exceeds Bliss maxRGB<=232: " + maxRgb);

            // 3. Age 9+ crafting recipe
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
                            "Disc recipe " + itemId + " references missing latexcraft item: " + ing);
                }
            }
        }

        // 4. EN/IT localization fragment (12 keys, 100% parity, natural Italian, zero collisions)
        Path langPath = fragmentsDir.resolve("_v65_discs_lang.json");
        assertTrue(Files.isRegularFile(langPath), "Missing _v65_discs_lang.json");
        JsonObject lang = parseJsonNoBom(langPath);
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");

        Set<String> expectedKeys = new HashSet<>();
        for (MusicDiscSpec spec : ModMusicDiscsV7.ALL_SPECS) {
            expectedKeys.add("item.latexcraft." + spec.itemId());
            expectedKeys.add(spec.descriptionKey());
            expectedKeys.add(spec.loreKey());
        }
        assertEquals(12, expectedKeys.size());
        assertEquals(expectedKeys, en.keySet());

        JsonObject existingEn = parseJsonNoBom(assetsRoot.resolve("lang/en_us.json"));
        for (String key : expectedKeys) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank());
            assertFalse(itVal.isBlank());
            assertNotEquals(enVal, itVal, "IT translation must be localized, not identical to EN: " + key);
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
            assertTrue(existingEn.has(key), "Expected folded music disc key in shared en_us.json: " + key);
        }
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
