package com.latexcraft.v3.mob.aqua.predators;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.mob.aqua.predators.client.AbyssalAnglerEelModel;
import com.latexcraft.v3.mob.aqua.predators.client.AbyssalAnglerEelRenderState;
import com.latexcraft.v3.mob.aqua.predators.client.AbyssalAnglerEelRenderer;
import com.latexcraft.v3.mob.aqua.predators.client.BiolumLatexSharkModel;
import com.latexcraft.v3.mob.aqua.predators.client.BiolumLatexSharkRenderState;
import com.latexcraft.v3.mob.aqua.predators.client.BiolumLatexSharkRenderer;
import com.latexcraft.v3.mob.aqua.predators.client.ModAquaPredatorsV3Client;
import com.latexcraft.v3.mob.aqua.predators.client.RadiantSeaSerpentModel;
import com.latexcraft.v3.mob.aqua.predators.client.RadiantSeaSerpentRenderState;
import com.latexcraft.v3.mob.aqua.predators.client.RadiantSeaSerpentRenderer;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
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
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for the 3 LatexCraft V3 Deep-Sea Bioluminescent Aquatic
 * Predators:
 * <ul>
 *   <li>{@code latexcraft:v3_abyssal_angler_eel} ({@code 34 HP})</li>
 *   <li>{@code latexcraft:v3_biolum_latex_shark} ({@code 48 HP})</li>
 *   <li>{@code latexcraft:v3_radiant_sea_serpent} ({@code 64 HP})</li>
 * </ul>
 */
class AquaPredatorMobsV3Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\.");
    private static final Pattern AMBIENT_INTERVAL_RE = Pattern.compile(
            "getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOLUME_RE = Pattern.compile(
            "getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;");
    private static final Pattern CLAMP_PLAYSOUND_RE = Pattern.compile(
            "clampPlaySoundVolume\\(\\s*(\\d+\\.\\d+)[fF]\\s*\\)");

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null
                && !(Files.isRegularFile(cursor.resolve("build.gradle"))
                        && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft")))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root containing build.gradle");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void anglerEelModelBakesArticulatedEscaAndSevenSegmentsAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", AquaPredatorSwimSupport.ANGLER_EEL_ID),
                AbyssalAnglerEelModel.LAYER_LOCATION.model());
        assertEquals("main", AbyssalAnglerEelModel.LAYER_LOCATION.layer());

        ModelPart root = AbyssalAnglerEelModel.createBodyLayer().bakeRoot();
        AbyssalAnglerEelModel model = new AbyssalAnglerEelModel(root);
        AbyssalAnglerEelRenderState state = new AbyssalAnglerEelRenderState();

        ModelPart bodyRoot = root.getChild("body_root");
        ModelPart head = bodyRoot.getChild("head");
        assertNotNull(head.getChild("lower_jaw"));
        assertNotNull(head.getChild("cheek_fin_left"));
        assertNotNull(head.getChild("cheek_fin_right"));
        assertNotNull(head.getChild("esca_stalk_base")
                .getChild("esca_stalk_mid")
                .getChild("esca_stalk_tip")
                .getChild("esca_lantern"));
        ModelPart seg1 = bodyRoot.getChild("seg_1");
        assertNotNull(seg1.getChild("pectoral_left"));
        assertNotNull(seg1.getChild("pectoral_right"));
        for (int i = 0; i < AbyssalAnglerEelModel.SEGMENT_COUNT; i++) {
            assertNotNull(model.getSegment(i), "Missing angler eel spine segment " + (i + 1));
        }

        int cubes = countCubes(root);
        assertTrue(cubes >= 26, "Expected richly articulated angler eel (>=26 cubes), got " + cubes);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.inLiquid = (tick % 70) < 55;
            state.lunging = (tick >= 60 && tick < 76);
            state.swimSpeed = state.lunging ? 1.85F : 0.70F;
            state.verticalPitch = (float) Math.sin(tick * 0.08) * 0.35F;
            state.lureFlicker = AquaPredatorSwimSupport.computeLureFlicker(tick, state.lunging ? 1.0F : 0.2F);
            state.jawSnapProgress = (tick >= 72 && tick < 86) ? (tick - 72) / 14.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "v3_abyssal_angler_eel tick=" + tick);
        }

        // Verify NaN/Infinity resilience
        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NEGATIVE_INFINITY;
        state.lureFlicker = Float.NaN;
        state.jawSnapProgress = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "v3_abyssal_angler_eel NaN-guard");
    }

    @Test
    void biolumLatexSharkModelBakesHydrodynamicBodyFinsAndTailAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", AquaPredatorSwimSupport.BIOLUM_SHARK_ID),
                BiolumLatexSharkModel.LAYER_LOCATION.model());
        assertEquals("main", BiolumLatexSharkModel.LAYER_LOCATION.layer());

        ModelPart root = BiolumLatexSharkModel.createBodyLayer().bakeRoot();
        BiolumLatexSharkModel model = new BiolumLatexSharkModel(root);
        BiolumLatexSharkRenderState state = new BiolumLatexSharkRenderState();

        ModelPart torso = root.getChild("body_root").getChild("torso");
        assertNotNull(torso.getChild("head").getChild("lower_jaw"));
        assertNotNull(torso.getChild("dorsal_fin_main"));
        assertNotNull(torso.getChild("dorsal_fin_rear"));
        assertNotNull(torso.getChild("pectoral_left"));
        assertNotNull(torso.getChild("pectoral_right"));
        assertNotNull(torso.getChild("pelvic_left"));
        assertNotNull(torso.getChild("pelvic_right"));
        assertNotNull(torso.getChild("tail_1").getChild("tail_2").getChild("caudal_fin"));

        int cubes = countCubes(root);
        assertTrue(cubes >= 18, "Expected sculpted shark model (>=18 cubes), got " + cubes);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.inLiquid = (tick % 80) < 68;
            state.darting = (tick >= 50 && tick < 70);
            state.swimSpeed = state.darting ? 1.95F : 0.95F;
            state.verticalPitch = (float) Math.cos(tick * 0.07) * 0.30F;
            state.bankRoll = (float) Math.sin(tick * 0.11) * 0.38F;
            state.stripeCharge = state.darting ? 1.0F : 0.4F;
            state.biteProgress = (tick >= 66 && tick < 78) ? (tick - 66) / 12.0F : 0.0F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "v3_biolum_latex_shark tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NaN;
        state.bankRoll = Float.NEGATIVE_INFINITY;
        state.stripeCharge = Float.NaN;
        state.biteProgress = Float.POSITIVE_INFINITY;
        model.setupAnim(state);
        assertAllPartsFinite(root, "v3_biolum_latex_shark NaN-guard");
    }

    @Test
    void radiantSeaSerpentModelBakesNineChainedSegmentsAndShockCoilAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", AquaPredatorSwimSupport.SEA_SERPENT_ID),
                RadiantSeaSerpentModel.LAYER_LOCATION.model());
        assertEquals("main", RadiantSeaSerpentModel.LAYER_LOCATION.layer());

        ModelPart root = RadiantSeaSerpentModel.createBodyLayer().bakeRoot();
        RadiantSeaSerpentModel model = new RadiantSeaSerpentModel(root);
        RadiantSeaSerpentRenderState state = new RadiantSeaSerpentRenderState();

        ModelPart bodyRoot = root.getChild("body_root");
        ModelPart head = bodyRoot.getChild("head");
        assertNotNull(head.getChild("lower_jaw"));
        assertNotNull(head.getChild("horn_left"));
        assertNotNull(head.getChild("horn_right"));
        assertNotNull(head.getChild("barbel_left"));
        assertNotNull(head.getChild("barbel_right"));
        assertNotNull(model.getSegment(0).getChild("fin_left_1"));
        assertNotNull(model.getSegment(0).getChild("fin_right_1"));
        assertNotNull(model.getSegment(3).getChild("fin_left_4"));
        assertNotNull(model.getSegment(3).getChild("fin_right_4"));
        for (int i = 0; i < RadiantSeaSerpentModel.SEGMENT_COUNT; i++) {
            assertNotNull(model.getSegment(i), "Missing sea serpent segment " + (i + 1));
        }

        int cubes = countCubes(root);
        assertTrue(cubes >= 28, "Expected long 9-segment sea serpent (>=28 cubes), got " + cubes);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.1F;
            state.inLiquid = (tick % 90) < 75;
            state.coilCharge = (tick >= 40 && tick < 62) ? (tick - 40) / 22.0F : 0.0F;
            state.shockActive = (tick >= 62 && tick < 80);
            state.shockProgress = state.shockActive ? (tick - 62) / 18.0F : 0.0F;
            state.biteProgress = (tick >= 110 && tick < 124) ? (tick - 110) / 14.0F : 0.0F;
            state.swimSpeed = 0.90F;
            state.verticalPitch = (float) Math.sin(tick * 0.06) * 0.30F;
            model.setupAnim(state);
            assertAllPartsFinite(root, "v3_radiant_sea_serpent tick=" + tick);
        }

        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NEGATIVE_INFINITY;
        state.coilCharge = Float.NaN;
        state.shockProgress = Float.POSITIVE_INFINITY;
        state.biteProgress = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "v3_radiant_sea_serpent NaN-guard");
    }

    @Test
    void statsAttributesSwimCombatMathAndNullBusRegistrationHold() throws Exception {
        assertEquals(34.0, AbyssalAnglerEelEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(48.0, BiolumLatexSharkEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(64.0, RadiantSeaSerpentEntity.MAX_HEALTH, 1.0e-6);

        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/v3_abyssal_angler_eel.png"),
                AbyssalAnglerEelRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/v3_biolum_latex_shark.png"),
                BiolumLatexSharkRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/v3_radiant_sea_serpent.png"),
                RadiantSeaSerpentRenderer.TEXTURE);

        // Null bus calls must be clean no-ops (check ModAquaPredatorsV3 DeferredRegisters when FML is active)
        ModAquaPredatorsV3Client.initClient(null);
        if (net.neoforged.fml.loading.FMLLoader.getCurrentOrNull() != null) {
            ModAquaPredatorsV3.register(null);
            assertEquals(3, ModAquaPredatorsV3.ENTITY_TYPES.getEntries().size());
            assertEquals(7, ModAquaPredatorsV3.ITEMS.getEntries().size());
        }

        for (Class<?> cls : List.of(
                AbyssalAnglerEelEntity.class,
                BiolumLatexSharkEntity.class,
                RadiantSeaSerpentEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " ctor must be public");
            Method attrs = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(attrs.getModifiers()) && Modifier.isStatic(attrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, attrs.getReturnType());
            if (net.neoforged.fml.loading.FMLLoader.getCurrentOrNull() != null) {
                assertNotNull(attrs.invoke(null));
            }
        }

        // Pure-Java math invariants
        float idleFlicker = AquaPredatorSwimSupport.computeLureFlicker(10, 0.0F);
        float ambushFlicker = AquaPredatorSwimSupport.computeLureFlicker(10, 1.0F);
        assertTrue(idleFlicker >= 0.15F && idleFlicker <= 1.0F);
        assertTrue(ambushFlicker > idleFlicker && ambushFlicker <= 1.0F);

        double sharkCruise = AquaPredatorSwimSupport.computeSharkSwimSpeed(true, false, 1.0F);
        double sharkDart = AquaPredatorSwimSupport.computeSharkSwimSpeed(true, true, 1.0F);
        double sharkScentDart = AquaPredatorSwimSupport.computeSharkSwimSpeed(true, true, 0.25F);
        assertTrue(sharkDart > sharkCruise);
        assertTrue(sharkScentDart > sharkDart);

        float centerShock = AquaPredatorSwimSupport.computeShockCoilDamage(0.25, 4.8, 8.5F);
        float edgeShock = AquaPredatorSwimSupport.computeShockCoilDamage(4.6 * 4.6, 4.8, 8.5F);
        float outsideShock = AquaPredatorSwimSupport.computeShockCoilDamage(5.5 * 5.5, 4.8, 8.5F);
        assertTrue(centerShock > edgeShock && edgeShock > 0.0F);
        assertEquals(0.0F, outsideShock, 1.0e-6F);

        assertEquals(1.05F, AquaPredatorSwimSupport.clampPlaySoundVolume(2.5F), 1.0e-6F);
        assertEquals(0.78F, AquaPredatorSwimSupport.clampAmbientVolume(1.5F), 1.0e-6F);
        assertFalse(AquaPredatorSwimSupport.isSwimmableFluid(null));
    }

    @Test
    void dedicatedServerSafetyZeroGcAudioThrottleAndCachedRenderTypeHold() throws IOException {
        Path commonDir = moduleRoot.resolve("src/main/java/com/latexcraft/v3/mob/aqua/predators");
        Path clientDir = commonDir.resolve("client");

        // 1. Common classes must contain zero client references
        for (String commonFile : List.of(
                "AquaPredatorSwimSupport.java",
                "ModAquaPredatorsV3.java",
                "AbyssalAnglerEelEntity.java",
                "BiolumLatexSharkEntity.java",
                "RadiantSeaSerpentEntity.java")) {
            String src = Files.readString(commonDir.resolve(commonFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), commonFile + " must not import client classes");
            assertFalse(src.contains("com.mojang.blaze3d"), commonFile + " must not reference Blaze3D");
            assertFalse(src.contains("import com.latexcraft.v3.mob.aqua.predators.client"),
                    commonFile + " must not import .client package");
        }

        // 2. Entity zero-GC & strict LatexSoundThrottle audio audit
        for (String entFile : List.of(
                "AbyssalAnglerEelEntity.java",
                "BiolumLatexSharkEntity.java",
                "RadiantSeaSerpentEntity.java")) {
            String src = Files.readString(commonDir.resolve(entFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("new Vec3("), entFile + " must not allocate Vec3");
            assertFalse(src.contains(".subtract("), entFile + " must not call Vec3.subtract");
            assertFalse(src.contains(".scale("), entFile + " must not call Vec3.scale");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    entFile + " must reuse mutable BlockPos");
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    entFile + " must enforce LatexSoundThrottle spatial anti-chorus gate");

            Matcher itv = AMBIENT_INTERVAL_RE.matcher(src);
            assertTrue(itv.find(), entFile + " missing getAmbientSoundInterval()");
            assertTrue(Integer.parseInt(itv.group(1)) >= AquaPredatorSwimSupport.MIN_AMBIENT_INTERVAL_TICKS,
                    entFile + " ambient interval must be >= 260");

            Matcher vol = SOUND_VOLUME_RE.matcher(src);
            assertTrue(vol.find(), entFile + " missing getSoundVolume()");
            assertTrue(Double.parseDouble(vol.group(1)) <= AquaPredatorSwimSupport.MAX_AMBIENT_SOUND_VOLUME + 1e-6,
                    entFile + " getSoundVolume() must be <= 0.78F");

            Matcher psVol = CLAMP_PLAYSOUND_RE.matcher(src);
            while (psVol.find()) {
                double v = Double.parseDouble(psVol.group(1));
                assertTrue(v <= AquaPredatorSwimSupport.MAX_PLAYSOUND_VOLUME + 1e-6,
                        entFile + " playSound volume exceeds 1.05F: " + v);
            }
        }

        // 3. Constructor-cached EyesLayer RenderType & zero-allocation setupAnim
        for (String renFile : List.of(
                "AbyssalAnglerEelRenderer.java",
                "BiolumLatexSharkRenderer.java",
                "RadiantSeaSerpentRenderer.java")) {
            String src = Files.readString(clientDir.resolve(renFile), StandardCharsets.UTF_8);
            int rtIdx = src.indexOf("public RenderType renderType()");
            assertTrue(rtIdx >= 0, renFile + " missing EyesLayer.renderType()");
            String body = src.substring(rtIdx, src.indexOf('}', rtIdx) + 1);
            assertFalse(body.contains("RenderTypes.eyes("),
                    renFile + " must cache RenderType in constructor rather than allocating per frame");
        }

        for (String modFile : List.of(
                "AbyssalAnglerEelModel.java",
                "BiolumLatexSharkModel.java",
                "RadiantSeaSerpentModel.java")) {
            String src = Files.readString(clientDir.resolve(modFile), StandardCharsets.UTF_8);
            int idx = src.indexOf("public void setupAnim(");
            assertTrue(idx >= 0, modFile + " missing setupAnim");
            String body = src.substring(idx);
            assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(body).find(),
                    modFile + ".setupAnim must have zero per-frame allocations");
        }
    }

    @Test
    void texturesAreZeroLeakBlissSafeAndItemModelsExist() throws IOException {
        for (String mobId : AquaPredatorSwimSupport.REGISTERED_ENTITY_IDS) {
            Path diffPath = assetsRoot.resolve("textures/entity/v3/" + mobId + ".png");
            Path emPath = assetsRoot.resolve("textures/entity/v3/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(emPath), "Missing emissive texture: " + emPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage em = ImageIO.read(emPath.toFile());
            assertEquals(128, diff.getWidth());
            assertEquals(128, diff.getHeight());
            assertEquals(128, em.getWidth());
            assertEquals(128, em.getHeight());

            int painted = auditZeroLeakImage(diff, mobId + ".png", false);
            int glowing = auditZeroLeakImage(em, mobId + "_emissive.png", true);
            assertTrue(painted >= 2000, mobId + " diffuse under-painted: " + painted);
            assertTrue(glowing >= 400, mobId + " emissive too sparse: " + glowing);
        }

        for (String dropId : AquaPredatorSwimSupport.REGISTERED_DROP_ITEM_IDS) {
            Path iconPath = assetsRoot.resolve("textures/item/" + dropId + ".png");
            assertTrue(Files.isRegularFile(iconPath), "Missing drop icon PNG: " + iconPath);
            BufferedImage icon = ImageIO.read(iconPath.toFile());
            assertEquals(16, icon.getWidth());
            assertEquals(16, icon.getHeight());
            int painted = auditZeroLeakImage(icon, dropId + ".png", false);
            assertTrue(painted >= 40, dropId + " icon under-painted: " + painted);

            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + dropId + ".json")),
                    "Missing item client definition for " + dropId);
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + dropId + ".json")),
                    "Missing item model for " + dropId);
        }

        for (String eggId : AquaPredatorSwimSupport.REGISTERED_SPAWN_EGG_IDS) {
            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + eggId + ".json"));
            assertNotNull(itemDef.getAsJsonObject("model").getAsJsonArray("tints"));
            assertTrue(Files.isRegularFile(assetsRoot.resolve("models/item/" + eggId + ".json")),
                    "Missing spawn egg model for " + eggId);
        }
    }

    @Test
    void lootTablesBiomeModifiersAndFragmentAreMc264StrictAndBilingual() throws IOException {
        Map<String, List<String>> expectedDrops = Map.of(
                AquaPredatorSwimSupport.ANGLER_EEL_ID,
                List.of("latexcraft:v3_abyssal_angler_fang", "latexcraft:phosphor_crystal"),
                AquaPredatorSwimSupport.BIOLUM_SHARK_ID,
                List.of("latexcraft:v3_biolum_latex_shark_scale", "latexcraft:v3_biolum_latex_shark_sinew"),
                AquaPredatorSwimSupport.SEA_SERPENT_ID,
                List.of("latexcraft:v3_radiant_sea_serpent_core"));

        for (String mobId : AquaPredatorSwimSupport.REGISTERED_ENTITY_IDS) {
            Path lootPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            String raw = readNoBom(lootPath);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    "Legacy plural loot keys forbidden in MC 26.4: " + mobId);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds forbidden in predator loot: " + mobId);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());

            Set<String> itemsInTable = new HashSet<>();
            for (JsonElement pEl : obj.getAsJsonArray("pools")) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String ref = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(ref.startsWith("latexcraft:"), "Unexpected loot namespace: " + ref);
                    String stem = ref.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Loot references missing item definition: " + ref);
                    itemsInTable.add(ref);
                }
            }
            for (String required : expectedDrops.get(mobId)) {
                assertTrue(itemsInTable.contains(required), mobId + " loot table missing required drop: " + required);
            }
        }

        // Biome modifier: neoforge:add_spawns in deep v3_aqua_* biomes with maxCount <= 2
        Path spawnsPath = dataRoot.resolve("neoforge/biome_modifier/v3_aqua_predators_spawns.json");
        JsonObject spawnsMod = parseNoBom(spawnsPath);
        assertEquals("neoforge:add_spawns", spawnsMod.get("type").getAsString());
        assertEquals("#latexcraft:is_abyssal_latex", spawnsMod.get("biomes").getAsString());

        // Confirm target biome tag strictly resolves to deep v3_aqua_* biomes
        JsonObject abyssTag = parseNoBom(dataRoot.resolve("tags/worldgen/biome/is_abyssal_latex.json"));
        JsonArray tagBiomes = abyssTag.getAsJsonArray("values");
        assertTrue(tagBiomes.size() >= 4);
        for (JsonElement bEl : tagBiomes) {
            assertTrue(bEl.getAsString().startsWith("latexcraft:v3_aqua_"),
                    "Expected deep v3_aqua_* biome in #latexcraft:is_abyssal_latex: " + bEl);
        }

        JsonArray spawners = spawnsMod.getAsJsonArray("spawners");
        assertEquals(3, spawners.size());
        Set<String> spawnedEntities = new HashSet<>();
        for (JsonElement spEl : spawners) {
            JsonObject sp = spEl.getAsJsonObject();
            assertFalse(sp.has("minCount") || sp.has("maxCount"),
                    "MC 26.4 spawner must use 'count', never legacy minCount/maxCount");
            String type = sp.get("type").getAsString();
            assertTrue(type.startsWith("latexcraft:"));
            spawnedEntities.add(type.substring("latexcraft:".length()));
            int weight = sp.get("weight").getAsInt();
            assertTrue(weight >= 1 && weight <= 30, "Unbalanced predator weight: " + weight);
            JsonElement countEl = sp.get("count");
            int maxCount;
            if (countEl.isJsonPrimitive()) {
                maxCount = countEl.getAsInt();
                assertTrue(maxCount >= 1 && maxCount <= 2);
            } else {
                JsonObject cObj = countEl.getAsJsonObject();
                assertEquals("minecraft:uniform", cObj.get("type").getAsString());
                int minInc = cObj.get("min_inclusive").getAsInt();
                maxCount = cObj.get("max_inclusive").getAsInt();
                assertTrue(minInc >= 1 && minInc <= maxCount && maxCount <= 2,
                        "Predator pack maxCount must be <= 2, got " + minInc + ".." + maxCount);
            }
        }
        assertEquals(Set.copyOf(AquaPredatorSwimSupport.REGISTERED_ENTITY_IDS), spawnedEntities);

        // Spawn cost biome modifiers for all 3 predators
        Map<String, String> costFiles = Map.of(
                "v3_abyssal_angler_spawn_costs.json", "latexcraft:v3_abyssal_angler_eel",
                "v3_biolum_latex_shark_spawn_costs.json", "latexcraft:v3_biolum_latex_shark",
                "v3_radiant_sea_serpent_spawn_costs.json", "latexcraft:v3_radiant_sea_serpent");
        for (Map.Entry<String, String> entry : costFiles.entrySet()) {
            JsonObject costMod = parseNoBom(dataRoot.resolve("neoforge/biome_modifier/" + entry.getKey()));
            assertEquals("neoforge:add_spawn_costs", costMod.get("type").getAsString());
            assertEquals("#latexcraft:is_abyssal_latex", costMod.get("biomes").getAsString());
            assertEquals(entry.getValue(), costMod.get("entity_types").getAsString());
            JsonObject sc = costMod.getAsJsonObject("spawn_cost");
            double charge = sc.get("charge").getAsDouble();
            double budget = sc.get("energy_budget").getAsDouble();
            assertTrue(charge > 0.0 && charge <= 1.5);
            assertTrue(budget > 0.0 && budget <= 1.0);
        }

        // Fragment schema, EN/IT parity, Italian 'Lattice', and zero en==it
        JsonObject frag = parseNoBom(moduleRoot.resolve("tools/v3_fragments/lc2_aqua_predators.json"));
        assertEquals("lc2-aqua-predators", frag.get("worker").getAsString());
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "Fragment lang_en and lang_it keys must match 100%");
        assertTrue(en.size() >= 10, "Expected >=10 localized keys, got " + en.size());
        boolean sawLattice = false;
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertNotEquals(enVal, itVal, "Untranslated EN==IT key: " + key);
            assertFalse(itVal.contains("Latex") || itVal.contains("latex"),
                    "Italian localization must use 'Lattice', not 'Latex': " + key + "=" + itVal);
            if (itVal.contains("Lattice")) {
                sawLattice = true;
            }
        }
        assertTrue(sawLattice, "Italian localization must reference 'Lattice'");
    }

    private static int auditZeroLeakImage(BufferedImage img, String ctx, boolean checkBlissCaps) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        int painted = 0;
        int leaks = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int argb : px) {
            int a = (argb >>> 24) & 0xFF;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;
            if (a == 0) {
                if ((argb & 0x00FFFFFF) != 0) {
                    leaks++;
                }
                continue;
            }
            painted++;
            maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
            double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
            if (lum > maxLum) {
                maxLum = lum;
            }
        }
        assertEquals(0, leaks, ctx + ": transparent RGB leaks detected");
        if (checkBlissCaps) {
            assertTrue(maxRgb <= 232, ctx + ": Bliss maxRGB > 232 (" + maxRgb + ")");
            assertTrue(maxLum <= 210.0, ctx + ": Bliss maxLum > 210.0 (" + maxLum + ")");
        }
        return painted;
    }

    private static int countCubes(ModelPart root) {
        int[] count = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> count[0]++);
        return count[0];
    }

    private static void assertAllPartsFinite(ModelPart part, String ctx) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                ctx + ": non-finite translation");
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                ctx + ": non-finite rotation");
        for (ModelPart child : part.getAllParts()) {
            assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z),
                    ctx + ": non-finite child translation");
            assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot),
                    ctx + ": non-finite child rotation");
        }
    }

    private static String readNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        return JsonParser.parseString(readNoBom(path)).getAsJsonObject();
    }
}
