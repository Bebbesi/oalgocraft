package com.latexcraft.v3.mob.volcanic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.mob.volcanic.client.CinderEmberWispModel;
import com.latexcraft.v3.mob.volcanic.client.CinderEmberWispRenderState;
import com.latexcraft.v3.mob.volcanic.client.MoltenLatexStriderModel;
import com.latexcraft.v3.mob.volcanic.client.MoltenLatexStriderRenderState;
import com.latexcraft.v3.mob.volcanic.client.ObsidianSpireGolemModel;
import com.latexcraft.v3.mob.volcanic.client.ObsidianSpireGolemRenderState;
import com.latexcraft.v3.mob.volcanic.client.VolcanicMagmaSlimeModel;
import com.latexcraft.v3.mob.volcanic.client.VolcanicMagmaSlimeRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for all 4 LatexCraft V3 Volcanic &amp; Emissive-Spire
 * Biome Creatures ({@code v3_molten_latex_strider}, {@code v3_obsidian_spire_golem},
 * {@code v3_volcanic_magma_slime}, {@code v3_cinder_ember_wisp}).
 */
class VolcanicMobsV3Test {

    private static final Pattern AMBIENT_INTERVAL_RE =
            Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOLUME_RE =
            Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;");
    private static final Pattern PLAY_SOUND_VOL_RE =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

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
    }

    // -------------------------------------------------------------------------
    // 1. Registry, Stats, Fire/Molten Immunity & Pure-Java Math
    // -------------------------------------------------------------------------

    @Test
    void registryAttributesMoltenImmunityAndPureMathInvariantsPass() {
        assertEquals(4, ModVolcanicMobsV3.ENTITIES.getEntries().size(), "Expected 4 volcanic entity types");
        assertEquals(5, ModVolcanicMobsV3.ITEMS.getEntries().size(), "Expected 4 spawn eggs + molten cinder dust");
        assertEquals(4, ModVolcanicMobsV3.ALL_ENTITIES.size());

        Set<String> entityPaths = new HashSet<>();
        ModVolcanicMobsV3.ENTITIES.getEntries().forEach(h -> entityPaths.add(h.getId().getPath()));
        assertEquals(Set.copyOf(VolcanicMobsIds.ALL_ENTITY_IDS), entityPaths);

        Set<String> itemPaths = new HashSet<>();
        ModVolcanicMobsV3.ITEMS.getEntries().forEach(h -> itemPaths.add(h.getId().getPath()));
        assertEquals(Set.copyOf(VolcanicMobsIds.ALL_ITEM_IDS), itemPaths);

        // Spec HP contracts
        assertEquals(26.0, MoltenLatexStriderEntity.MAX_HEALTH);
        assertEquals(68.0, ObsidianSpireGolemEntity.MAX_HEALTH);
        assertEquals(24.0, VolcanicMagmaSlimeEntity.MAX_HEALTH);
        assertEquals(16.0, CinderEmberWispEntity.MAX_HEALTH);

        // Fire & Molten Black Latex immunity verified through MoltenLatexMath
        assertEquals(0.0F, VolcanicImmunityHelper.computeMoltenDamageForVolcanicMob(), 1.0E-6F);
        assertEquals(0.0F, VolcanicImmunityHelper.computeMoltenIgniteForVolcanicMob(), 1.0E-6F);

        // Heavy slam radial falloff math & NaN resilience
        float centerDmg = VolcanicImmunityHelper.computeSlamDamage(ObsidianSpireGolemEntity.SLAM_BASE_DAMAGE, 0.0, 4.6);
        float midDmg = VolcanicImmunityHelper.computeSlamDamage(ObsidianSpireGolemEntity.SLAM_BASE_DAMAGE, 2.5, 4.6);
        float edgeDmg = VolcanicImmunityHelper.computeSlamDamage(ObsidianSpireGolemEntity.SLAM_BASE_DAMAGE, 4.5, 4.6);
        float outDmg = VolcanicImmunityHelper.computeSlamDamage(ObsidianSpireGolemEntity.SLAM_BASE_DAMAGE, 6.0, 4.6);
        assertEquals(ObsidianSpireGolemEntity.SLAM_BASE_DAMAGE, centerDmg, 1.0E-5F);
        assertTrue(centerDmg > midDmg && midDmg > edgeDmg && edgeDmg > 0.0F);
        assertEquals(0.0F, outDmg, 1.0E-6F);
        assertEquals(0.0F, VolcanicImmunityHelper.computeSlamDamage(Float.NaN, 1.0, 4.6), 1.0E-6F);
        assertEquals(0.0F, VolcanicImmunityHelper.computeSlamDamage(10.0F, Double.NaN, 4.6), 1.0E-6F);

        // Magma slime squash-stretch & wisp hover math
        float landingScale = VolcanicImmunityHelper.computeSlimeHorizontalScale(0.5F, false, 0.0F);
        float airScale = VolcanicImmunityHelper.computeSlimeHorizontalScale(0.0F, true, 0.0F);
        assertTrue(landingScale > 1.20F, "Slime must widen horizontally on landing squash: " + landingScale);
        assertTrue(airScale < 0.92F, "Slime must narrow horizontally while airborne: " + airScale);
        assertTrue(Float.isFinite(VolcanicImmunityHelper.computeSlimeHorizontalScale(Float.NaN, false, Float.NaN)));
        assertTrue(Float.isFinite(VolcanicImmunityHelper.computeWispHoverOffset(Float.NaN, true)));
        assertTrue(CinderEmberWispEntity.isWithinVolcanicFlightBand(72));
        assertFalse(CinderEmberWispEntity.isWithinVolcanicFlightBand(10));
    }

    // -------------------------------------------------------------------------
    // 2. Dedicated-Server Safety, Audio Throttle & Volcanic Behavior Contracts
    // -------------------------------------------------------------------------

    @Test
    void commonSourcesAreDedicatedServerSafeFireImmuneAndAudioThrottled() throws IOException {
        Path commonDir = projectRoot.resolve("src/main/java/com/latexcraft/v3/mob/volcanic");
        String forbiddenClient = "net.minecraft." + "client.";
        String forbiddenBlaze = "com.mojang." + "blaze3d.";

        List<String> commonFiles = List.of(
                "VolcanicMobsIds.java",
                "VolcanicImmunityHelper.java",
                "MoltenCinderDustItem.java",
                "ModVolcanicMobsV3.java",
                "MoltenLatexStriderEntity.java",
                "ObsidianSpireGolemEntity.java",
                "VolcanicMagmaSlimeEntity.java",
                "CinderEmberWispEntity.java"
        );
        for (String fn : commonFiles) {
            String src = Files.readString(commonDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains(forbiddenClient), fn + " must NOT reference client classes");
            assertFalse(src.contains(forbiddenBlaze), fn + " must NOT reference Blaze3D");
            assertFalse(src.contains(".volcanic.client."), fn + " must NOT import .client subpackage");
            assertFalse(src.contains("SoundEvents."), fn + " must route SFX through ModSounds/ModSoundsV2");
            assertFalse(src.contains("ConcurrentHashMap"), fn + " must NOT hold static entity maps");
            assertFalse(src.contains("new Vec3("), fn + " must avoid Vec3 hot-path allocations");
        }

        // Verify all 4 entities declare .fireImmune() in registry
        String regSrc = Files.readString(commonDir.resolve("ModVolcanicMobsV3.java"), StandardCharsets.UTF_8);
        int fireImmuneCount = regSrc.split("\\.fireImmune\\(\\)", -1).length - 1;
        assertTrue(fireImmuneCount >= 4, "All 4 volcanic entity types must set .fireImmune(), found " + fireImmuneCount);

        // Verify neutral strider molten walking & no proactive hostility
        String striderSrc = Files.readString(commonDir.resolve("MoltenLatexStriderEntity.java"), StandardCharsets.UTF_8);
        assertTrue(striderSrc.contains("canStandOnFluid("), "Strider must override canStandOnFluid");
        assertTrue(striderSrc.contains("HurtByTargetGoal"), "Strider must retaliate when provoked");
        assertFalse(striderSrc.contains("NearestAttackableTargetGoal"), "Strider must remain neutral");

        // Verify all 4 entities wire LatexSoundThrottle, ambientInterval >= 280, and vol <= 0.75F
        for (String entityFn : List.of(
                "MoltenLatexStriderEntity.java",
                "ObsidianSpireGolemEntity.java",
                "VolcanicMagmaSlimeEntity.java",
                "CinderEmberWispEntity.java"
        )) {
            String src = Files.readString(commonDir.resolve(entityFn), StandardCharsets.UTF_8);
            assertTrue(src.contains("public boolean fireImmune()"), entityFn + " must override fireImmune()");
            assertTrue(src.contains("isInvulnerableTo("), entityFn + " must guard fire/molten damage");
            assertTrue(src.contains("configureVolcanicPathing(this)"), entityFn + " must configure volcanic pathing");
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    entityFn + " must throttle ambient sounds via LatexSoundThrottle");

            Matcher itv = AMBIENT_INTERVAL_RE.matcher(src);
            assertTrue(itv.find(), entityFn + " missing getAmbientSoundInterval()");
            int interval = Integer.parseInt(itv.group(1));
            assertTrue(interval >= VolcanicImmunityHelper.MIN_VOLCANIC_AMBIENT_INTERVAL,
                    entityFn + " ambient interval " + interval + " < 280");

            Matcher vol = SOUND_VOLUME_RE.matcher(src);
            assertTrue(vol.find(), entityFn + " missing getSoundVolume()");
            float v = Float.parseFloat(vol.group(1));
            assertTrue(v <= VolcanicImmunityHelper.MAX_VOLCANIC_SOUND_VOLUME,
                    entityFn + " getSoundVolume() " + v + " > 0.75F");

            Matcher playVol = PLAY_SOUND_VOL_RE.matcher(src);
            while (playVol.find()) {
                float pv = Float.parseFloat(playVol.group(1));
                assertTrue(pv <= VolcanicImmunityHelper.MAX_VOLCANIC_SOUND_VOLUME,
                        entityFn + " playSound volume " + pv + " > 0.75F");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. Bespoke Client Models Bake & Animate Safely (Including NaN Guards)
    // -------------------------------------------------------------------------

    @Test
    void bespokeClientModelsBakeCleanlyAndAnimateWithNaNSafety() {
        ModelPart striderRoot = MoltenLatexStriderModel.createBodyLayer().bakeRoot();
        MoltenLatexStriderModel striderModel = new MoltenLatexStriderModel(striderRoot);
        MoltenLatexStriderRenderState striderState = new MoltenLatexStriderRenderState();
        striderState.ageInTicks = 42.0F;
        striderState.walkAnimationPos = 4.5F;
        striderState.walkAnimationSpeed = 0.85F;
        striderState.stridingOnMolten = true;
        striderState.agitated = true;
        striderModel.setupAnim(striderState);
        striderState.ageInTicks = Float.NaN;
        striderState.walkAnimationPos = Float.NaN;
        striderState.yRot = Float.POSITIVE_INFINITY;
        striderModel.setupAnim(striderState);

        ModelPart golemRoot = ObsidianSpireGolemModel.createBodyLayer().bakeRoot();
        ObsidianSpireGolemModel golemModel = new ObsidianSpireGolemModel(golemRoot);
        ObsidianSpireGolemRenderState golemState = new ObsidianSpireGolemRenderState();
        golemState.ageInTicks = 64.0F;
        golemState.walkAnimationPos = 2.0F;
        golemState.walkAnimationSpeed = 0.6F;
        golemState.overheated = true;
        for (float slamPhase : new float[]{0.25F, 0.65F, 0.90F}) {
            golemState.slamProgress = slamPhase;
            golemModel.setupAnim(golemState);
        }
        golemState.slamProgress = Float.NaN;
        golemState.ageInTicks = Float.NaN;
        golemModel.setupAnim(golemState);

        ModelPart slimeRoot = VolcanicMagmaSlimeModel.createBodyLayer().bakeRoot();
        VolcanicMagmaSlimeModel slimeModel = new VolcanicMagmaSlimeModel(slimeRoot);
        VolcanicMagmaSlimeRenderState slimeState = new VolcanicMagmaSlimeRenderState();
        slimeState.ageInTicks = 28.0F;
        slimeState.squashProgress = 0.5F;
        slimeModel.setupAnim(slimeState);
        slimeState.squashProgress = 0.0F;
        slimeState.airborne = true;
        slimeModel.setupAnim(slimeState);
        slimeState.ageInTicks = Float.NaN;
        slimeState.squashProgress = Float.NaN;
        slimeModel.setupAnim(slimeState);

        ModelPart wispRoot = CinderEmberWispModel.createBodyLayer().bakeRoot();
        CinderEmberWispModel wispModel = new CinderEmberWispModel(wispRoot);
        CinderEmberWispRenderState wispState = new CinderEmberWispRenderState();
        wispState.ageInTicks = 55.0F;
        wispState.darting = true;
        wispModel.setupAnim(wispState);
        wispState.ageInTicks = Float.NaN;
        wispState.xRot = Float.NaN;
        wispModel.setupAnim(wispState);
    }

    // -------------------------------------------------------------------------
    // 4. Textures, Emissives (Bliss Cap + Zero Leaks), Items & Loot Tables
    // -------------------------------------------------------------------------

    @Test
    void texturesEmissivesItemsAndStrictMc264LootTablesPass() throws IOException {
        Map<String, Integer> entityTexSizes = Map.of(
                VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER, 64,
                VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM, 128,
                VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME, 64,
                VolcanicMobsIds.V3_CINDER_EMBER_WISP, 64
        );

        for (Map.Entry<String, Integer> entry : entityTexSizes.entrySet()) {
            String id = entry.getKey();
            int size = entry.getValue();
            verifyTexture(assetsRoot.resolve("textures/entity/v3/" + id + ".png"), size, 200, false);
            verifyTexture(assetsRoot.resolve("textures/entity/v3/" + id + "_emissive.png"), size, 40, true);

            Path lootPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = readNoBom(lootPath);
            assertFalse(raw.contains("\"functions\""), id + " loot must use singular 'modifier'");
            assertFalse(raw.contains("\"conditions\""), id + " loot must use singular 'condition'");
            assertFalse(raw.contains("latex_tree_seeds"), id + " loot must never drop boss-only latex_tree_seeds");

            JsonObject loot = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", loot.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, loot.get("random_sequence").getAsString());
            JsonArray pools = loot.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, id + " loot must have >= 3 pools");

            Set<String> droppedItems = new HashSet<>();
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = eEl.getAsJsonObject().get("name").getAsString();
                    droppedItems.add(itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        String path = itemId.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + path + ".json")),
                                id + " loot references unknown item: " + itemId);
                    }
                }
            }
            if (VolcanicMobsIds.V3_CINDER_EMBER_WISP.equals(id)) {
                assertTrue(droppedItems.contains("latexcraft:" + VolcanicMobsIds.V3_CINDER_EMBER_WISP_DUST),
                        "Cinder Ember Wisp must drop molten cinder dust");
            }
        }

        // Verify all 5 item defs, item models, and 16x16 icons
        for (String itemId : VolcanicMobsIds.ALL_ITEM_IDS) {
            Path defPath = assetsRoot.resolve("items/" + itemId + ".json");
            Path modelPath = assetsRoot.resolve("models/item/" + itemId + ".json");
            Path pngPath = assetsRoot.resolve("textures/item/" + itemId + ".png");
            assertTrue(Files.isRegularFile(defPath), "Missing item def: " + defPath);
            assertTrue(Files.isRegularFile(modelPath), "Missing item model: " + modelPath);
            parseNoBom(defPath);
            parseNoBom(modelPath);
            verifyTexture(pngPath, 16, 40, false);
        }
    }

    // -------------------------------------------------------------------------
    // 5. NeoForge Biome Modifiers (v3_volc_* Spawns + Golem spawn_costs) & Fragment
    // -------------------------------------------------------------------------

    @Test
    void biomeModifiersAndV3FragmentComplyWithMc264AndBilingualLatticeRules() throws IOException {
        // 1. NeoForge add_spawns modifier across #latexcraft:is_volcanic_latex (all 10 v3_volc_* biomes)
        Path spawnsPath = dataRoot.resolve("neoforge/biome_modifier/v3_volcanic_spawns.json");
        JsonObject spawns = parseNoBom(spawnsPath);
        assertEquals("neoforge:add_spawns", spawns.get("type").getAsString());
        assertEquals("#latexcraft:is_volcanic_latex", spawns.get("biomes").getAsString());
        String rawSpawns = readNoBom(spawnsPath);
        assertFalse(rawSpawns.contains("minCount") || rawSpawns.contains("maxCount"),
                "MC 26.4 SpawnerData must use 'count' IntProvider, never legacy minCount/maxCount");

        Set<String> spawnedEntities = new HashSet<>();
        for (JsonElement el : spawns.getAsJsonArray("spawners")) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(type.startsWith("latexcraft:"));
            spawnedEntities.add(type.substring("latexcraft:".length()));
            int weight = sp.get("weight").getAsInt();
            assertTrue(weight >= 1 && weight <= 80, "Invalid spawn weight for " + type + ": " + weight);
            assertTrue(sp.has("count"), "Missing MC 26.4 'count' field for " + type);
        }
        assertEquals(Set.copyOf(VolcanicMobsIds.ALL_ENTITY_IDS), spawnedEntities,
                "All 4 volcanic species must be present in v3_volcanic_spawns.json");

        // Verify #latexcraft:is_volcanic_latex tag covers all 10 v3_volc_* biomes
        JsonObject volcTag = parseNoBom(dataRoot.resolve("tags/worldgen/biome/is_volcanic_latex.json"));
        JsonArray volcBiomes = volcTag.getAsJsonArray("values");
        assertTrue(volcBiomes.size() >= 10, "Expected >= 10 v3_volc_* biomes in #latexcraft:is_volcanic_latex");
        for (JsonElement bEl : volcBiomes) {
            assertTrue(bEl.getAsString().startsWith("latexcraft:v3_volc_"),
                    "Expected v3_volc_* biome in tag, got " + bEl.getAsString());
        }

        // 2. NeoForge add_spawn_costs modifier throttling v3_obsidian_spire_golem
        JsonObject costs = parseNoBom(dataRoot.resolve(
                "neoforge/biome_modifier/v3_obsidian_spire_golem_spawn_costs.json"));
        assertEquals("neoforge:add_spawn_costs", costs.get("type").getAsString());
        assertEquals("#latexcraft:is_volcanic_latex", costs.get("biomes").getAsString());
        assertEquals("latexcraft:" + VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM, costs.get("entity_types").getAsString());
        JsonObject sc = costs.getAsJsonObject("spawn_cost");
        double charge = sc.get("charge").getAsDouble();
        double budget = sc.get("energy_budget").getAsDouble();
        assertTrue(charge > 0.0 && charge <= 2.0 && budget > 0.0 && budget <= 1.0);

        // 3. V3 Fragment schema, EN/IT parity, and Italian 'Lattice' requirement
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc2_mob_volcanic.json");
        JsonObject frag = parseNoBom(fragPath);
        assertEquals("lc2-mob-volcanic", frag.get("worker").getAsString());
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(Set.copyOf(langEn.keySet()), Set.copyOf(langIt.keySet()),
                "lang_en and lang_it must have 100% identical key sets");
        assertTrue(langEn.size() >= 9);
        boolean sawLattice = false;
        for (Map.Entry<String, JsonElement> itEntry : langIt.entrySet()) {
            String val = itEntry.getValue().getAsString();
            assertFalse(val.toLowerCase().contains("latex"),
                    "Italian localization must use 'Lattice' rather than 'Latex': " + itEntry.getKey() + "=" + val);
            if (val.contains("Lattice")) {
                sawLattice = true;
            }
        }
        assertTrue(sawLattice, "Italian localization must include 'Lattice'");
    }

    private static void verifyTexture(Path path, int expectedSize, int minLitPixels, boolean emissive) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing texture: " + path);
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable PNG: " + path);
        assertEquals(expectedSize, img.getWidth(), "Width mismatch: " + path);
        assertEquals(expectedSize, img.getHeight(), "Height mismatch: " + path);
        int lit = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int y = 0; y < expectedSize; y++) {
            for (int x = 0; x < expectedSize; x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    assertEquals(0, r | g | b, "Transparent RGB leak in " + path + " at (" + x + "," + y + ")");
                } else {
                    lit++;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    if (lum > maxLum) {
                        maxLum = lum;
                    }
                }
            }
        }
        assertTrue(lit >= minLitPixels, "Sparse texture " + path + ": " + lit + " lit pixels");
        if (emissive) {
            assertTrue(maxRgb <= 232, "Bliss anti-bloom maxRGB > 232 in " + path + ": " + maxRgb);
            assertTrue(maxLum <= 210.0, "Bliss anti-bloom maxLum > 210.0 in " + path + ": " + maxLum);
        }
    }

    private static String readNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(
                raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        return JsonParser.parseString(readNoBom(path)).getAsJsonObject();
    }
}
