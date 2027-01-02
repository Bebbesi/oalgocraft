package com.latexcraft.v3.mob.aqua.benthic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.aqua.benthic.client.RubberShellCrabModel;
import com.latexcraft.v3.mob.aqua.benthic.client.RubberShellCrabRenderState;
import com.latexcraft.v3.mob.aqua.benthic.client.ThermalVentPupModel;
import com.latexcraft.v3.mob.aqua.benthic.client.ThermalVentPupRenderState;
import com.latexcraft.v3.mob.aqua.benthic.client.TrenchLanternSquidModel;
import com.latexcraft.v3.mob.aqua.benthic.client.TrenchLanternSquidRenderState;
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
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Verification suite for the 3 V3 Bioluminescent Benthic / Deep-Trench &amp; Thermal-Vent Aquatic
 * Creatures ({@code lc2-aqua-benthic}): registry integrity, dedicated-server side safety,
 * {@code LatexSoundThrottle} compliance, real MC 26.4 {@code EntityModel} baking &amp; animation
 * sweeps, 128x128 diffuse + Bliss HDR-calibrated emissive textures, 32x32 item sprites, MC 26.4
 * strict loot tables, NeoForge 26.4 biome modifier spawns, and V3 fragment compliance.
 */
class AquaBenthicMobsV3Test {

    private static final Pattern AMBIENT_INTERVAL_PATTERN =
            Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOLUME_PATTERN =
            Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+([0-9.]+)[fF]\\s*;");
    private static final Pattern PLAY_SOUND_VOL_PATTERN =
            Pattern.compile("this\\.playSound\\([^,]+,\\s*([0-9.]+)[fF]");

    private static Path projectRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateProject() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                resourcesRoot = cursor.resolve("src/main/resources");
                assetsRoot = resourcesRoot.resolve("assets/latexcraft");
                dataRoot = resourcesRoot.resolve("data/latexcraft");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root");
        ModAquaBenthicMobsV3.init();
    }

    @Test
    void registryEntitiesDropItemsSpawnEggsAndAttributesMatchSpecification() {
        assertEquals(3, ModAquaBenthicMobsV3.ALL_ENTITY_IDS.size());
        assertEquals(2, ModAquaBenthicMobsV3.ALL_DROP_ITEM_IDS.size());
        assertEquals(3, ModAquaBenthicMobsV3.ALL_SPAWN_EGG_IDS.size());
        assertEquals(5, ModAquaBenthicMobsV3.ALL_ITEM_IDS.size());

        Set<String> entityPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModAquaBenthicMobsV3.ENTITY_TYPES.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()), "Invalid entity path: " + h.getId());
            assertTrue(entityPaths.add(h.getId().getPath()), "Duplicate entity: " + h.getId());
        }
        assertEquals(Set.copyOf(ModAquaBenthicMobsV3.ALL_ENTITY_IDS), entityPaths);

        Set<String> itemPaths = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModAquaBenthicMobsV3.ITEMS.getEntries()) {
            assertEquals(ModIds.MOD_ID, h.getId().getNamespace());
            assertTrue(ModIds.isValidPath(h.getId().getPath()), "Invalid item path: " + h.getId());
            assertTrue(itemPaths.add(h.getId().getPath()), "Duplicate item: " + h.getId());
            assertFalse(ModIds.STANDALONE_ITEM_IDS.contains(h.getId().getPath()),
                    "V3 benthic item collided with v1 ModIds: " + h.getId());
        }
        assertEquals(Set.copyOf(ModAquaBenthicMobsV3.ALL_ITEM_IDS), itemPaths);

        // Exact brief HP specifications
        assertEquals(22.0, TrenchLanternSquidEntity.MAX_HEALTH);
        assertEquals(24.0, RubberShellCrabEntity.MAX_HEALTH);
        assertEquals(26.0, ThermalVentPupEntity.MAX_HEALTH);
    }

    @Test
    void commonSourcesAreDedicatedServerSafeAndRespectSoundThrottleAndImmunities() throws IOException {
        Path pkgDir = projectRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/benthic");
        assertTrue(Files.isDirectory(pkgDir));

        List<Path> commonFiles;
        try (Stream<Path> walk = Files.list(pkgDir)) {
            commonFiles = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }
        assertEquals(4, commonFiles.size(), "Expected 4 common Java files in v3.mob.aqua.benthic");

        for (Path jf : commonFiles) {
            String src = Files.readString(jf, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), "Client import in common file " + jf.getFileName());
            assertFalse(src.contains("com.mojang.blaze3d"), "Blaze3D import in common file " + jf.getFileName());
            assertFalse(src.contains("Minecraft.getInstance"), "Minecraft.getInstance in common file " + jf.getFileName());
            assertFalse(src.contains(".benthic.client."), "Client package ref in common file " + jf.getFileName());
        }

        // Verify LatexSoundThrottle, ambientInterval >= 260, vol <= 0.70F on all 3 species
        for (String entityClass : List.of(
                "TrenchLanternSquidEntity.java",
                "RubberShellCrabEntity.java",
                "ThermalVentPupEntity.java"
        )) {
            String src = Files.readString(pkgDir.resolve(entityClass), StandardCharsets.UTF_8);
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    entityClass + " missing LatexSoundThrottle ambient gate");

            Matcher intervalMatcher = AMBIENT_INTERVAL_PATTERN.matcher(src);
            assertTrue(intervalMatcher.find(), entityClass + " missing getAmbientSoundInterval override");
            int interval = Integer.parseInt(intervalMatcher.group(1));
            assertTrue(interval >= 260, entityClass + " ambient interval < 260: " + interval);

            Matcher volMatcher = SOUND_VOLUME_PATTERN.matcher(src);
            assertTrue(volMatcher.find(), entityClass + " missing getSoundVolume override");
            float vol = Float.parseFloat(volMatcher.group(1));
            assertTrue(vol <= 0.70F, entityClass + " getSoundVolume > 0.70F: " + vol);

            Matcher playMatcher = PLAY_SOUND_VOL_PATTERN.matcher(src);
            while (playMatcher.find()) {
                float callVol = Float.parseFloat(playMatcher.group(1));
                assertTrue(callVol <= 0.70F, entityClass + " playSound vol > 0.70F: " + callVol);
            }
        }

        // Verify ThermalVentPup fire & molten-latex immunity + RubberShellCrab neutrality
        String pupSrc = Files.readString(pkgDir.resolve("ThermalVentPupEntity.java"), StandardCharsets.UTF_8);
        assertTrue(pupSrc.contains("public boolean fireImmune()"), "ThermalVentPup must override fireImmune()");
        assertTrue(pupSrc.contains("DamageTypeTags.IS_FIRE"), "ThermalVentPup must guard IS_FIRE damage");
        String regSrc = Files.readString(pkgDir.resolve("ModAquaBenthicMobsV3.java"), StandardCharsets.UTF_8);
        assertTrue(regSrc.contains(".fireImmune()"), "ThermalVentPup EntityType must set .fireImmune()");

        String crabSrc = Files.readString(pkgDir.resolve("RubberShellCrabEntity.java"), StandardCharsets.UTF_8);
        assertTrue(crabSrc.contains("HurtByTargetGoal"), "RubberShellCrab must retaliate via HurtByTargetGoal");
        assertFalse(crabSrc.contains("NearestAttackableTargetGoal"), "RubberShellCrab must remain neutral");
    }

    @Test
    void allThreeEntityModelsBakeAndAnimateFinelyAcrossAllStatesIncludingNaN() {
        // 1. Trench Lantern Squid (8 articulated 2-segment tentacles + 8 lantern photophores)
        ModelPart squidRoot = TrenchLanternSquidModel.createBodyLayer().bakeRoot();
        TrenchLanternSquidModel squidModel = new TrenchLanternSquidModel(squidRoot);
        assertEquals(8, TrenchLanternSquidModel.TENTACLE_COUNT);
        for (int i = 0; i < 8; i++) {
            assertNotNull(squidModel.getTentacleBase(i));
            assertNotNull(squidModel.getTentacleTip(i));
            assertNotNull(squidModel.getPhotophore(i));
        }
        TrenchLanternSquidRenderState squidState = new TrenchLanternSquidRenderState();
        squidState.ageInTicks = 12.0F;
        squidState.jetPulse = 0.0F;
        squidModel.setupAnim(squidState);
        float idleT0 = squidModel.getTentacleBase(0).xRot;
        assertAllPartsFinite(squidRoot);

        squidState.ageInTicks = 28.0F;
        squidState.jetPulse = 1.0F;
        squidState.startled = true;
        squidState.verticalPitch = 0.30F;
        squidModel.setupAnim(squidState);
        assertNotEquals(idleT0, squidModel.getTentacleBase(0).xRot, "Squid tentacles must animate across jet pulse");
        assertAllPartsFinite(squidRoot);

        squidState.ageInTicks = Float.NaN;
        squidState.jetPulse = Float.POSITIVE_INFINITY;
        squidState.verticalPitch = Float.NaN;
        squidState.deathTime = Float.NaN;
        squidModel.setupAnim(squidState);
        assertAllPartsFinite(squidRoot);

        // 2. Rubber-Shell Crab (6 jointed legs + snapping glowing pincers)
        ModelPart crabRoot = RubberShellCrabModel.createBodyLayer().bakeRoot();
        RubberShellCrabModel crabModel = new RubberShellCrabModel(crabRoot);
        RubberShellCrabRenderState crabState = new RubberShellCrabRenderState();
        crabState.ageInTicks = 10.0F;
        crabState.walkAnimationPos = 0.0F;
        crabState.walkAnimationSpeed = 0.0F;
        crabModel.setupAnim(crabState);
        float idleClaw = crabRoot.getChild("carapace")
                .getChild("pincer_arm_right")
                .getChild("claw_right_upper").xRot;
        assertAllPartsFinite(crabRoot);

        crabState.ageInTicks = 22.0F;
        crabState.walkAnimationPos = 5.4F;
        crabState.walkAnimationSpeed = 0.85F;
        crabState.inLiquid = true;
        crabState.guardCharge = 0.8F;
        crabState.pincerSnapProgress = 0.35F;
        crabState.alert = true;
        crabModel.setupAnim(crabState);
        float snapClaw = crabRoot.getChild("carapace")
                .getChild("pincer_arm_right")
                .getChild("claw_right_upper").xRot;
        assertNotEquals(idleClaw, snapClaw, "Crab pincers must animate during guard/snap");
        assertAllPartsFinite(crabRoot);

        crabState.ageInTicks = Float.NaN;
        crabState.walkAnimationPos = Float.NaN;
        crabState.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        crabState.guardCharge = Float.NaN;
        crabState.pincerSnapProgress = Float.NaN;
        crabModel.setupAnim(crabState);
        assertAllPartsFinite(crabRoot);

        // 3. Thermal Vent Pup (3 dorsal vents + 4 webbed legs + 3-segment swimming tail)
        ModelPart pupRoot = ThermalVentPupModel.createBodyLayer().bakeRoot();
        ThermalVentPupModel pupModel = new ThermalVentPupModel(pupRoot);
        ThermalVentPupRenderState pupState = new ThermalVentPupRenderState();
        pupState.ageInTicks = 8.0F;
        pupState.ventPressure = 0.25F;
        pupModel.setupAnim(pupState);
        float idleVentY = pupRoot.getChild("body").getChild("vent_mid").y;
        assertAllPartsFinite(pupRoot);

        pupState.ageInTicks = 30.0F;
        pupState.walkAnimationPos = 4.2F;
        pupState.walkAnimationSpeed = 0.90F;
        pupState.inLiquid = true;
        pupState.ventPressure = 1.0F;
        pupState.ventPuffProgress = 0.5F;
        pupModel.setupAnim(pupState);
        float puffVentY = pupRoot.getChild("body").getChild("vent_mid").y;
        assertNotEquals(idleVentY, puffVentY, "Thermal vent chimney must pulse during vent puff");
        assertAllPartsFinite(pupRoot);

        pupState.ageInTicks = Float.NaN;
        pupState.ventPressure = Float.NaN;
        pupState.ventPuffProgress = Float.NEGATIVE_INFINITY;
        pupModel.setupAnim(pupState);
        assertAllPartsFinite(pupRoot);
    }

    @Test
    void entityTexturesEmissivesAndItemSpritesHaveZeroLeaksAndRespectBlissCaps() throws IOException {
        Path entityDir = assetsRoot.resolve("textures/entity/v3");
        for (String entityId : ModAquaBenthicMobsV3.ALL_ENTITY_IDS) {
            Path diffPath = entityDir.resolve(entityId + ".png");
            Path emisPath = entityDir.resolve(entityId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing entity diffuse PNG: " + diffPath);
            assertTrue(Files.isRegularFile(emisPath), "Missing entity emissive PNG: " + emisPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage emis = ImageIO.read(emisPath.toFile());
            assertEquals(128, diff.getWidth());
            assertEquals(128, diff.getHeight());
            assertEquals(128, emis.getWidth());
            assertEquals(128, emis.getHeight());

            int diffOpaque = verifyZeroTransparentRgbLeaks(diff, entityId + ".png");
            assertTrue(diffOpaque >= 1200, entityId + " diffuse too sparse: " + diffOpaque);

            int emisLit = 0;
            int maxRgb = 0;
            double maxLum = 0.0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = emis.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a == 0) {
                        assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in " + entityId + "_emissive.png");
                        continue;
                    }
                    emisLit++;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                }
            }
            assertTrue(emisLit >= 100, entityId + " emissive too sparse: " + emisLit);
            assertTrue(maxRgb <= 232, entityId + " emissive maxRGB > 232: " + maxRgb);
            assertTrue(maxLum <= 210.0, entityId + " emissive maxLum > 210: " + maxLum);
        }

        // Verify 32x32 drop item sprites
        Path itemTexDir = assetsRoot.resolve("textures/item");
        for (String dropId : ModAquaBenthicMobsV3.ALL_DROP_ITEM_IDS) {
            Path iconPath = itemTexDir.resolve(dropId + ".png");
            assertTrue(Files.isRegularFile(iconPath), "Missing drop icon PNG: " + iconPath);
            BufferedImage icon = ImageIO.read(iconPath.toFile());
            assertEquals(32, icon.getWidth());
            assertEquals(32, icon.getHeight());
            int opaque = verifyZeroTransparentRgbLeaks(icon, dropId + ".png");
            assertTrue(opaque >= 180, dropId + " sprite too sparse: " + opaque);
        }
    }

    @Test
    void spawnEggsItemDefsLootTablesAndBiomeModifierFollowMc264StrictSchemas() throws IOException {
        // 1. All 5 items (2 drop items + 3 spawn eggs) have items/*.json and models/item/*.json
        for (String itemId : ModAquaBenthicMobsV3.ALL_ITEM_IDS) {
            JsonObject ci = parseJsonNoBom(assetsRoot.resolve("items/" + itemId + ".json"));
            assertEquals("latexcraft:item/" + itemId, ci.getAsJsonObject("model").get("model").getAsString());
            JsonObject model = parseJsonNoBom(assetsRoot.resolve("models/item/" + itemId + ".json"));
            assertEquals("minecraft:item/generated", model.get("parent").getAsString());
            assertTrue(model.getAsJsonObject("textures").has("layer0"));
        }

        // 2. All 3 entity loot tables obey MC 26.4 strict schema and drop expected signature items
        Map<String, String> expectedDrops = Map.of(
                ModAquaBenthicMobsV3.TRENCH_LANTERN_SQUID_ID, "latexcraft:" + ModAquaBenthicMobsV3.TRENCH_LANTERN_SQUID_INK_SAC_ID,
                ModAquaBenthicMobsV3.RUBBER_SHELL_CRAB_ID, "latexcraft:" + ModAquaBenthicMobsV3.RUBBER_SHELL_CRAB_CARAPACE_ID,
                ModAquaBenthicMobsV3.THERMAL_VENT_PUP_ID, "latexcraft:vulcanite_crystal"
        );
        for (Map.Entry<String, String> e : expectedDrops.entrySet()) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + e.getKey() + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing loot table: " + ltPath);
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("\"functions\""), "Legacy plural functions in " + e.getKey());
            assertFalse(raw.contains("\"conditions\""), "Legacy plural conditions in " + e.getKey());
            assertTrue(raw.contains(e.getValue()), "Loot table missing signature drop " + e.getValue());
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + e.getKey(), obj.get("random_sequence").getAsString());
        }

        // 3. NeoForge 26.4 biome modifier spawns all 3 benthic species in #latexcraft:is_aquatic_latex
        Path bmPath = dataRoot.resolve("neoforge/biome_modifier/v3_aqua_benthic_spawns.json");
        assertTrue(Files.isRegularFile(bmPath), "Missing biome modifier: " + bmPath);
        String bmRaw = readUtf8NoBom(bmPath);
        assertFalse(bmRaw.contains("\"minCount\""), "Legacy minCount found in biome modifier");
        assertFalse(bmRaw.contains("\"maxCount\""), "Legacy maxCount found in biome modifier");
        JsonObject bm = JsonParser.parseString(bmRaw).getAsJsonObject();
        assertEquals("neoforge:add_spawns", bm.get("type").getAsString());
        assertEquals("#latexcraft:is_aquatic_latex", bm.get("biomes").getAsString());

        Set<String> spawnedTypes = new HashSet<>();
        for (JsonElement el : bm.getAsJsonArray("spawners")) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(spawnedTypes.add(type), "Duplicate spawner entry: " + type);
            assertTrue(sp.get("weight").getAsInt() > 0, "Invalid spawn weight for " + type);
            JsonObject count = sp.getAsJsonObject("count");
            assertEquals("minecraft:uniform", count.get("type").getAsString());
            int min = count.get("min_inclusive").getAsInt();
            int max = count.get("max_inclusive").getAsInt();
            assertTrue(min >= 1 && max >= min && max <= 3, "Unbalanced spawn count for " + type);
        }
        assertEquals(
                Set.of(
                        "latexcraft:" + ModAquaBenthicMobsV3.TRENCH_LANTERN_SQUID_ID,
                        "latexcraft:" + ModAquaBenthicMobsV3.RUBBER_SHELL_CRAB_ID,
                        "latexcraft:" + ModAquaBenthicMobsV3.THERMAL_VENT_PUP_ID
                ),
                spawnedTypes
        );
    }

    @Test
    void v3FragmentPassesSchemaBilingualParityLatticeItalianAndSingularTags() throws IOException {
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc2_aqua_benthic.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        JsonObject frag = parseJsonNoBom(fragPath);

        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-aqua-benthic", frag.get("worker").getAsString());

        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        assertEquals("com.latexcraft.v3.mob.aqua.benthic.ModAquaBenthicMobsV3",
                boot.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray client = frag.getAsJsonArray("client_modules");
        assertEquals(1, client.size());
        assertEquals("com.latexcraft.v3.mob.aqua.benthic.client.ModAquaBenthicMobsV3Client",
                client.get(0).getAsJsonObject().get("class").getAsString());

        Set<String> creativeAll = new HashSet<>();
        JsonObject creative = frag.getAsJsonObject("creative_tab_items");
        creative.getAsJsonArray("misc").forEach(e -> creativeAll.add(e.getAsString()));
        creative.getAsJsonArray("spawn_eggs").forEach(e -> creativeAll.add(e.getAsString()));
        assertEquals(Set.copyOf(ModAquaBenthicMobsV3.ALL_ITEM_IDS), creativeAll);

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(8, en.size());
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key parity mismatch");
        boolean foundLatticeIt = false;
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertNotEquals(enVal, itVal, "Identical EN/IT translation for " + key);
            assertFalse(itVal.toLowerCase().contains("latex"),
                    "Italian translation must use 'Lattice', not 'Latex': " + key + " -> " + itVal);
            if (itVal.contains("Lattice")) {
                foundLatticeIt = true;
            }
        }
        assertTrue(foundLatticeIt, "Expected Italian 'Lattice' terminology in lang_it");

        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains("entity_types/"), "Legacy plural entity_types tag folder: " + tagKey);
            assertTrue(tagKey.contains(":entity_type/"), "Expected singular entity_type tag: " + tagKey);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void assertAllPartsFinite(ModelPart root) {
        root.getAllParts().forEach(part -> {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    "Non-finite ModelPart translation");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    "Non-finite ModelPart rotation");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    "Non-finite ModelPart scale");
        });
    }

    private static int verifyZeroTransparentRgbLeaks(BufferedImage img, String label) {
        int opaque = 0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                if (a == 0) {
                    assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in " + label);
                } else {
                    opaque++;
                }
            }
        }
        return opaque;
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
