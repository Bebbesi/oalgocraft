package com.latexcraft.v3.weapon.melee;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for all 5 Wave 2 heavy V3 melee weapons
 * ({@code com.latexcraft.v3.weapon.melee.*}): registration, combat math, dedicated-server
 * side-safety, Audit 68 targeting/sound guards, bespoke 3D multi-element models, 64x64 textures +
 * LabPBR maps, 10 Wave 1 recipes with zero collisions, and {@code lc2_wpn_melee.json} fragment.
 */
class MeleeWeaponsV3Test {

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final Set<String> REQUIRED_DISPLAY_SLOTS = Set.of(
            "gui",
            "firstperson_righthand",
            "firstperson_lefthand",
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "ground",
            "fixed",
            "head"
    );
    private static final List<String> ALL_RECIPE_FILES = List.of(
            "v3_molten_latex_flail.json",
            "v3_rubber_steel_greatsword.json",
            "v3_fanatic_censer_scythe.json",
            "v3_elastic_shock_hammer.json",
            "v3_pressurized_latex_sawblade.json",
            "v3_wpn_melee_infusion_molten_flail.json",
            "v3_wpn_melee_infusion_censer_scythe.json",
            "v3_wpn_melee_infusion_sawblade.json",
            "v3_wpn_melee_laminating_greatsword.json",
            "v3_wpn_melee_laminating_shock_hammer.json"
    );

    private static Path moduleRoot;
    private static Path javaMeleeRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentPath;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                moduleRoot = cursor;
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(moduleRoot, "Could not locate latexcraft module root");
        javaMeleeRoot = moduleRoot.resolve("src/main/java/com/latexcraft/v3/weapon/melee");
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        fragmentPath = moduleRoot.resolve("tools/v3_fragments/lc2_wpn_melee.json");
    }

    @Test
    void allFiveWeaponsRegisterCleanlyWithBootstrapContract() throws Exception {
        assertEquals(5, MeleeWeaponsV3Ids.ALL_WEAPON_IDS.size());
        assertEquals(5, ModMeleeWeaponsV3.WEAPONS_BY_ID.size());

        Set<String> deferredPaths = new HashSet<>();
        for (DeferredHolder<?, ?> entry : ModMeleeWeaponsV3.ITEMS.getEntries()) {
            deferredPaths.add(entry.getId().getPath());
        }
        assertEquals(new HashSet<>(MeleeWeaponsV3Ids.ALL_WEAPON_IDS), deferredPaths,
                "ModMeleeWeaponsV3.ITEMS must contain exact 5 heavy melee weapons");

        // Null event bus calls must be safe no-ops
        ModMeleeWeaponsV3.register(null);
        ModMeleeWeaponsV3.registerGameEvents(null);

        Method reg = ModMeleeWeaponsV3.class.getMethod("register", IEventBus.class);
        Method regGame = ModMeleeWeaponsV3.class.getMethod("registerGameEvents", IEventBus.class);
        assertNotNull(reg);
        assertNotNull(regGame);
    }

    @Test
    void weaponStatsCooldownsAndCombatMathAreBalancedAndFinite() {
        // Exact brief-mandated cooldowns & overdrive duration
        assertEquals(100, MeleeWeaponsV3Math.FLAIL_COOLDOWN_TICKS); // 5s
        assertEquals(80, MeleeWeaponsV3Math.GREATSWORD_COOLDOWN_TICKS); // 4s
        assertEquals(120, MeleeWeaponsV3Math.SCYTHE_COOLDOWN_TICKS); // 6s
        assertEquals(100, MeleeWeaponsV3Math.HAMMER_COOLDOWN_TICKS); // 5s
        assertEquals(80, MeleeWeaponsV3Math.SAWBLADE_OVERDRIVE_DURATION_TICKS); // 4s
        assertEquals(160, MeleeWeaponsV3Math.SAWBLADE_COOLDOWN_TICKS); // 8s

        // Balanced mid-late industrial tier durability (2000..2400) and base DPS (10.0..13.5)
        for (int dur : List.of(
                MeleeWeaponsV3Math.FLAIL_DURABILITY,
                MeleeWeaponsV3Math.GREATSWORD_DURABILITY,
                MeleeWeaponsV3Math.SCYTHE_DURABILITY,
                MeleeWeaponsV3Math.HAMMER_DURABILITY,
                MeleeWeaponsV3Math.SAWBLADE_DURABILITY
        )) {
            assertTrue(dur >= 1900 && dur <= 2500, "Durability out of balanced V3 tier: " + dur);
        }

        double[] baseDps = {
                MeleeWeaponsV3Math.FLAIL_TOTAL_DAMAGE * MeleeWeaponsV3Math.FLAIL_TOTAL_SPEED,
                MeleeWeaponsV3Math.GREATSWORD_TOTAL_DAMAGE * MeleeWeaponsV3Math.GREATSWORD_TOTAL_SPEED,
                MeleeWeaponsV3Math.SCYTHE_TOTAL_DAMAGE * MeleeWeaponsV3Math.SCYTHE_TOTAL_SPEED,
                MeleeWeaponsV3Math.HAMMER_TOTAL_DAMAGE * MeleeWeaponsV3Math.HAMMER_TOTAL_SPEED,
                MeleeWeaponsV3Math.SAWBLADE_TOTAL_DAMAGE * MeleeWeaponsV3Math.SAWBLADE_TOTAL_SPEED
        };
        for (double dps : baseDps) {
            assertTrue(dps >= 10.0 && dps <= 13.5, "Base DPS outside balanced tier [10.0, 13.5]: " + dps);
        }

        // Forward arc sweep math
        assertTrue(MeleeWeaponsV3Math.isTargetInForwardArc(0, 0, 0, 0, 1, 0, 0, 4.0, 5.5, 70.0));
        assertTrue(MeleeWeaponsV3Math.isTargetInForwardArc(0, 0, 0, 0, 1, 0.3, 0, -0.3, 5.5, 70.0)); // point-blank
        assertFalse(MeleeWeaponsV3Math.isTargetInForwardArc(0, 0, 0, 0, 1, 0, 0, -3.5, 5.5, 70.0)); // behind
        assertFalse(MeleeWeaponsV3Math.isTargetInForwardArc(0, 0, 0, 0, 1, 0, 0, 7.0, 5.5, 70.0)); // out of range
        assertFalse(MeleeWeaponsV3Math.isTargetInForwardArc(Double.NaN, 0, 0, 0, 1, 0, 0, 2.0, 5.5, 70.0));

        // Greatsword 55% armor-pierce math
        float unarmored = MeleeWeaponsV3Math.computeArmorPiercingDamage(9.5F, 0.0, 0.0, 0.55);
        float diamondArmored = MeleeWeaponsV3Math.computeArmorPiercingDamage(9.5F, 20.0, 8.0, 0.55);
        float cappedArmored = MeleeWeaponsV3Math.computeArmorPiercingDamage(9.5F, 100.0, 50.0, 0.85);
        assertEquals(9.5F, unarmored, 1.0e-5F);
        assertTrue(diamondArmored > 9.5F * 1.35F && diamondArmored <= 9.5F * 2.0F,
                "Expected substantial armor-pierce boost vs diamond armor, got " + diamondArmored);
        assertTrue(cappedArmored <= 9.5F * MeleeWeaponsV3Math.GREATSWORD_MAX_PIERCE_COMPENSATION_MULT + 1.0e-4F);

        MeleeWeaponsV3Math.Vec3d cleaveKb = MeleeWeaponsV3Math.computeGreatswordCleaveKnockback(2.0, 1.5, 2.5, 0.0);
        MeleeWeaponsV3Math.Vec3d bossCleaveKb = MeleeWeaponsV3Math.computeGreatswordCleaveKnockback(2.0, 1.5, 2.5, 0.85);
        assertTrue(cleaveKb.isFinite() && bossCleaveKb.isFinite());
        assertTrue(cleaveKb.horizontalLength() > bossCleaveKb.horizontalLength() * 2.0);

        // Fanatic Censer Scythe Ritual Siphon heal cap
        assertEquals(0.0F, MeleeWeaponsV3Math.computeScytheSiphonHeal(0), 1.0e-5F);
        assertEquals(4.0F, MeleeWeaponsV3Math.computeScytheSiphonHeal(2), 1.0e-5F);
        assertEquals(MeleeWeaponsV3Math.SCYTHE_MAX_HEAL_PER_CAST, MeleeWeaponsV3Math.computeScytheSiphonHeal(25), 1.0e-5F);

        // Elastic Shock Hammer Seismic Bounce Slam damage + launch vector
        float groundSlam = MeleeWeaponsV3Math.computeHammerSlamDamage(0.0, 1.0);
        float fallSlam = MeleeWeaponsV3Math.computeHammerSlamDamage(6.0, 1.0);
        assertTrue(fallSlam > groundSlam && fallSlam <= MeleeWeaponsV3Math.HAMMER_SLAM_MAX_DAMAGE);
        assertEquals(0.0F, MeleeWeaponsV3Math.computeHammerSlamDamage(4.0, 9.0), 1.0e-5F);

        MeleeWeaponsV3Math.Vec3d launch = MeleeWeaponsV3Math.computeHammerBounceVector(1.0, 0.0, 1.5, 4.0, 0.0);
        MeleeWeaponsV3Math.Vec3d nanLaunch = MeleeWeaponsV3Math.computeHammerBounceVector(Double.NaN, 0.0, 1.0, 0.0, 0.0);
        assertTrue(launch.isFinite() && launch.y() > 0.65 && launch.horizontalLength() > 0.5);
        assertTrue(nanLaunch.isFinite() && nanLaunch.length() == 0.0);

        // Pressurized Latex Sawblade Overdrive Rev boost & expiry window
        assertEquals(MeleeWeaponsV3Math.SAWBLADE_TOTAL_SPEED, MeleeWeaponsV3Math.computeSawbladeAttackSpeed(false), 1.0e-5);
        assertEquals(2.40, MeleeWeaponsV3Math.computeSawbladeAttackSpeed(true), 1.0e-5);
        assertEquals(0.0F, MeleeWeaponsV3Math.computeSawbladeShredBonus(false), 1.0e-5F);
        assertEquals(3.5F, MeleeWeaponsV3Math.computeSawbladeShredBonus(true), 1.0e-5F);
        assertTrue(MeleeWeaponsV3Math.isOverdriveTickActive(100L, 180L));
        assertTrue(MeleeWeaponsV3Math.isOverdriveTickActive(179L, 180L));
        assertFalse(MeleeWeaponsV3Math.isOverdriveTickActive(180L, 180L));
        assertFalse(MeleeWeaponsV3Math.isOverdriveTickActive(10L, 180L)); // clock rewind safe

        // Gentle combat SFX clamp & LatexSoundThrottle integration sanity
        assertEquals(MeleeWeaponsV3Math.MAX_COMBAT_SFX_VOLUME, MeleeWeaponsV3Math.clampCombatSfxVolume(2.4F), 1.0e-5F);
        assertEquals(MeleeWeaponsV3Math.MIN_COMBAT_SFX_VOLUME, MeleeWeaponsV3Math.clampCombatSfxVolume(0.01F), 1.0e-5F);
        assertEquals(0.55F, MeleeWeaponsV3Math.clampCombatSfxVolume(Float.NaN), 1.0e-5F);

        LatexSoundThrottle.clearAll();
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(99L, MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT, 100L, 8L));
        assertFalse(LatexSoundThrottle.tryAcquireEntityCooldown(99L, MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT, 105L, 8L));
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(99L, MeleeWeaponsV3Math.SOUND_CHANNEL_MELEE_HIT, 108L, 8L));
    }

    @Test
    void meleePackageEnforcesDedicatedServerSafetyAndAudit68CombatGuards() throws IOException {
        List<Path> sources;
        try (Stream<Path> walk = Files.walk(javaMeleeRoot)) {
            sources = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }
        assertEquals(10, sources.size(), "Expected 10 Java source files under v3/weapon/melee/");

        Pattern clientLeak = Pattern.compile(
                "(?m)^\\s*import\\s+(?:net\\.minecraft\\.client\\.|com\\.mojang\\.blaze3d\\.|com\\.latexcraft\\.(?:[^;]*\\.)?client\\.)");
        for (Path p : sources) {
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(clientLeak.matcher(src).find(), "Client import leak in common melee class: " + p.getFileName());
        }

        // Verify Audit 68 target safety in shared MeleeWeaponsV3Combat helper
        String combatSrc = Files.readString(javaMeleeRoot.resolve("MeleeWeaponsV3Combat.java"), StandardCharsets.UTF_8);
        for (String required : List.of(
                "isCreative()",
                "canHarmPlayer(",
                "TamableAnimal",
                "isOwnedBy(",
                "isAlliedTo(",
                "Enemy",
                "MobCategory.MONSTER",
                "LatexSoundThrottle.tryAcquireEntityCooldown",
                "LatexSoundThrottle.tryAcquireServerSpatialCooldown"
        )) {
            assertTrue(combatSrc.contains(required), "MeleeWeaponsV3Combat missing safety guard: " + required);
        }

        // Verify all 4 AoE ability weapons enforce LOS + isValidAbilityTarget + hurtServer gating
        for (String itemFile : List.of(
                "MoltenLatexFlailItem.java",
                "RubberSteelGreatswordItem.java",
                "FanaticCenserScytheItem.java",
                "ElasticShockHammerItem.java"
        )) {
            String src = Files.readString(javaMeleeRoot.resolve(itemFile), StandardCharsets.UTF_8);
            assertTrue(src.contains("isValidAbilityTarget("), itemFile + " missing isValidAbilityTarget filter");
            assertTrue(src.contains("hasLineOfSight("), itemFile + " missing line-of-sight guard");
            assertTrue(src.contains("if (!target.hurtServer("), itemFile + " must gate CC/effects on hurtServer == true");
            assertTrue(src.contains("playThrottledCombatSound("), itemFile + " missing throttled SFX");
        }

        String hammerSrc = Files.readString(javaMeleeRoot.resolve("ElasticShockHammerItem.java"), StandardCharsets.UTF_8);
        assertTrue(hammerSrc.contains("isNearGroundForSlam("),
                "ElasticShockHammerItem must guard fall-distance reset with isNearGroundForSlam");

        String sawSrc = Files.readString(javaMeleeRoot.resolve("PressurizedLatexSawbladeItem.java"), StandardCharsets.UTF_8);
        assertTrue(sawSrc.contains("activateSawbladeOverdrive(") && sawSrc.contains("playThrottledCombatSound("),
                "PressurizedLatexSawbladeItem must wire Overdrive Rev & throttled SFX");
    }

    @Test
    void allFiveWeaponsHaveBespoke3DModels8DisplaySlotsZeroZFightingAndCleanLabPbrTextures() throws IOException {
        for (String id : MeleeWeaponsV3Ids.ALL_WEAPON_IDS) {
            // 1. MC 26.4 items/<id>.json
            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + id + ".json"));
            assertEquals("latexcraft:item/" + id,
                    itemDef.getAsJsonObject("model").get("model").getAsString(),
                    id + ": item definition must point to latexcraft:item/" + id);

            // 2. Crisp 64x64 diffuse PNG (zero transparent RGB leaks) + LabPBR _n & _s
            Path texPath = assetsRoot.resolve("textures/item/" + id + ".png");
            Path normPath = assetsRoot.resolve("textures/item/" + id + "_n.png");
            Path specPath = assetsRoot.resolve("textures/item/" + id + "_s.png");
            assertTrue(Files.isRegularFile(texPath), "Missing diffuse texture: " + texPath);
            assertTrue(Files.isRegularFile(normPath), "Missing LabPBR normal map: " + normPath);
            assertTrue(Files.isRegularFile(specPath), "Missing LabPBR specular map: " + specPath);

            BufferedImage diff = ImageIO.read(texPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            assertEquals(64, diff.getWidth(), id + " width");
            assertEquals(64, diff.getHeight(), id + " height");
            assertEquals(64, norm.getWidth(), id + "_n width");
            assertEquals(64, spec.getWidth(), id + "_s width");

            int[] diffPx = diff.getRGB(0, 0, 64, 64, null, 0, 64);
            for (int argb : diffPx) {
                if (((argb >>> 24) & 0xFF) == 0) {
                    assertEquals(0, argb & 0x00FFFFFF, id + ": transparent RGB leak detected");
                }
            }

            // LabPBR normal & specular strict bounds matching GlobalZeroDefectAuditTest
            int[] normPx = norm.getRGB(0, 0, 64, 64, null, 0, 64);
            double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
            for (int argb : normPx) {
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                sumR += r;
                sumG += g;
                sumR2 += (double) r * r;
                sumG2 += (double) g * g;
                assertTrue(b >= 128 && a >= 1, id + "_n invalid B/A");
            }
            double n = normPx.length;
            double meanR = sumR / n, meanG = sumG / n;
            double stdR = Math.sqrt(Math.max(0.0, sumR2 / n - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, sumG2 / n - meanG * meanG));
            assertTrue(stdR >= 0.8 && stdR <= 16.0 && stdG >= 0.8 && stdG <= 16.0,
                    id + "_n std out of bounds: (" + stdR + ", " + stdG + ")");
            assertTrue(meanR >= 118.0 && meanR <= 137.0 && meanG >= 118.0 && meanG <= 137.0,
                    id + "_n mean drifted: (" + meanR + ", " + meanG + ")");

            int[] specPx = spec.getRGB(0, 0, 64, 64, null, 0, 64);
            for (int argb : specPx) {
                int sa = (argb >>> 24) & 0xFF;
                int sr = (argb >>> 16) & 0xFF;
                int sg = (argb >>> 8) & 0xFF;
                assertTrue(sa >= 1, id + "_s zero alpha");
                assertTrue(sg < 255, id + "_s invalid G==255");
                assertFalse(sg >= 230 && sr > 210, id + "_s harsh foil metallic");
            }

            // 3. Sculpted non-flat multi-element 3D model
            JsonObject model = parseJsonNoBom(assetsRoot.resolve("models/item/" + id + ".json"));
            assertFalse(model.has("parent"), id + ": bespoke 3D model must not inherit flat item/generated");
            assertEquals("side", model.get("gui_light").getAsString(), id + ": expected gui_light=side");

            JsonObject display = model.getAsJsonObject("display");
            assertNotNull(display, id + ": missing display transforms");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), id + ": missing MC 26.4 display slot " + slot);
            }

            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements, id + ": missing 3D elements");
            assertTrue(elements.size() >= 24, id + ": expected rich 3D geometry (>=24 elements), got " + elements.size());

            List<double[]> unrotatedFrom = new ArrayList<>();
            List<double[]> unrotatedTo = new ArrayList<>();
            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                double[] f = readVec3(el.getAsJsonArray("from"));
                double[] t = readVec3(el.getAsJsonArray("to"));
                for (int a = 0; a < 3; a++) {
                    assertTrue(f[a] >= -16.0 && t[a] <= 32.0 && t[a] > f[a],
                            id + " el " + i + " axis " + a + " invalid bounds");
                }
                if (el.has("rotation")) {
                    double ang = el.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATIONS.contains(ang), id + " el " + i + " invalid MC angle " + ang);
                } else {
                    unrotatedFrom.add(f);
                    unrotatedTo.add(t);
                }
                JsonObject faces = el.getAsJsonObject("faces");
                for (Map.Entry<String, JsonElement> fe : faces.entrySet()) {
                    JsonArray uv = fe.getValue().getAsJsonObject().getAsJsonArray("uv");
                    double u0 = uv.get(0).getAsDouble(), v0 = uv.get(1).getAsDouble();
                    double u1 = uv.get(2).getAsDouble(), v1 = uv.get(3).getAsDouble();
                    assertTrue(u0 >= 0.0 && u0 < u1 && u1 <= 16.0 && v0 >= 0.0 && v0 < v1 && v1 <= 16.0,
                            id + " el " + i + " face " + fe.getKey() + " invalid UV");
                }
            }

            // Strict zero-Z-fighting check across all unrotated cuboid pairs
            double eps = 0.02;
            for (int i = 0; i < unrotatedFrom.size(); i++) {
                double[] af = unrotatedFrom.get(i), at = unrotatedTo.get(i);
                for (int j = i + 1; j < unrotatedFrom.size(); j++) {
                    double[] bf = unrotatedFrom.get(j), bt = unrotatedTo.get(j);
                    double ox = Math.min(at[0], bt[0]) - Math.max(af[0], bf[0]);
                    double oy = Math.min(at[1], bt[1]) - Math.max(af[1], bf[1]);
                    double oz = Math.min(at[2], bt[2]) - Math.max(af[2], bf[2]);
                    assertFalse(ox > eps && oy > eps && oz > eps,
                            id + ": Z-fighting overlap between unrotated elements " + i + " and " + j);
                }
            }
        }
    }

    @Test
    void allTenRecipesReferenceValidWave1ItemsAndHaveZeroCollisionsAcrossAllRecipes() throws IOException {
        Path recipeDir = dataRoot.resolve("recipe");
        Set<String> ourFiles = new HashSet<>(ALL_RECIPE_FILES);

        int shapedCount = 0;
        int infusionCount = 0;
        int laminatingCount = 0;
        Map<String, String> ourShapedSigs = new HashMap<>();
        Map<String, String> ourInfusionSigs = new HashMap<>();
        Map<String, String> ourLaminatingSigs = new HashMap<>();
        Set<String> craftedOutputs = new HashSet<>();

        for (String fn : ALL_RECIPE_FILES) {
            JsonObject rec = parseJsonNoBom(recipeDir.resolve(fn));
            String type = rec.get("type").getAsString();
            String resultId = rec.getAsJsonObject("result").get("id").getAsString();
            assertTrue(resultId.startsWith("latexcraft:"), fn + " invalid result " + resultId);
            String stem = resultId.substring("latexcraft:".length());
            assertTrue(MeleeWeaponsV3Ids.ALL_WEAPON_IDS.contains(stem), fn + " unexpected output " + resultId);
            craftedOutputs.add(stem);

            if ("minecraft:crafting_shaped".equals(type)) {
                shapedCount++;
                for (Map.Entry<String, JsonElement> e : rec.getAsJsonObject("key").entrySet()) {
                    assertIngredientItemExists(e.getValue().getAsString(), fn);
                }
                String sig = canonicalShapedSig(rec);
                assertFalse(ourShapedSigs.containsKey(sig), "Duplicate shaped sig among melee recipes: " + fn);
                ourShapedSigs.put(sig, fn);
            } else if ("latexcraft:latex_infusion".equals(type)) {
                infusionCount++;
                assertIngredientItemExists(rec.get("base").getAsString(), fn);
                assertIngredientItemExists(rec.get("core").getAsString(), fn);
                if (rec.has("catalyst")) {
                    assertIngredientItemExists(rec.get("catalyst").getAsString(), fn);
                }
                assertTrue(rec.get("fluid_amount").getAsInt() >= 500, fn + " low fluid_amount");
                String sig = canonicalInfusionSig(rec);
                assertFalse(ourInfusionSigs.containsKey(sig), "Duplicate infusion sig: " + fn);
                ourInfusionSigs.put(sig, fn);
            } else if ("latexcraft:laminating".equals(type)) {
                laminatingCount++;
                assertIngredientItemExists(rec.get("base").getAsString(), fn);
                assertIngredientItemExists(rec.get("layer").getAsString(), fn);
                String sig = canonicalLaminatingSig(rec);
                assertFalse(ourLaminatingSigs.containsKey(sig), "Duplicate laminating sig: " + fn);
                ourLaminatingSigs.put(sig, fn);
            }
        }

        assertEquals(5, shapedCount, "Expected 5 shaped crafting recipes");
        assertEquals(3, infusionCount, "Expected 3 latex_infusion recipes");
        assertEquals(2, laminatingCount, "Expected 2 laminating recipes");
        assertEquals(new HashSet<>(MeleeWeaponsV3Ids.ALL_WEAPON_IDS), craftedOutputs,
                "All 5 melee weapons must have recipes");

        // Verify zero collisions against every other recipe in data/latexcraft/recipe/
        try (Stream<Path> walk = Files.list(recipeDir)) {
            for (Path other : walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).toList()) {
                String fn = other.getFileName().toString();
                if (ourFiles.contains(fn)) {
                    continue;
                }
                JsonObject obj = parseJsonNoBom(other);
                if (!obj.has("type")) {
                    continue;
                }
                String type = obj.get("type").getAsString();
                if ("minecraft:crafting_shaped".equals(type)) {
                    String sig = canonicalShapedSig(obj);
                    assertFalse(ourShapedSigs.containsKey(sig),
                            "Shaped recipe collision between " + ourShapedSigs.get(sig) + " and " + fn);
                } else if ("latexcraft:latex_infusion".equals(type)) {
                    String sig = canonicalInfusionSig(obj);
                    assertFalse(ourInfusionSigs.containsKey(sig),
                            "latex_infusion collision between " + ourInfusionSigs.get(sig) + " and " + fn);
                } else if ("latexcraft:laminating".equals(type)) {
                    String sig = canonicalLaminatingSig(obj);
                    assertFalse(ourLaminatingSigs.containsKey(sig),
                            "laminating collision between " + ourLaminatingSigs.get(sig) + " and " + fn);
                }
            }
        }
    }

    @Test
    void fragmentHasFullEnItLatticeParityBootstrapWiringCreativeTabAndWeaponTags() throws IOException {
        JsonObject frag = parseJsonNoBom(fragmentPath);
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-wpn-melee", frag.get("worker").getAsString());

        // Bootstrap wiring
        JsonArray boot = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boot.size());
        JsonObject modEntry = boot.get(0).getAsJsonObject();
        assertEquals("com.latexcraft.v3.weapon.melee.ModMeleeWeaponsV3", modEntry.get("class").getAsString());
        assertEquals("register", modEntry.get("method").getAsString());
        assertEquals("registerGameEvents", modEntry.get("game_events_method").getAsString());

        // Creative tab entries
        JsonArray creative = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("weapons");
        List<String> creativeIds = new ArrayList<>();
        for (JsonElement e : creative) {
            creativeIds.add(e.getAsString());
        }
        assertEquals(MeleeWeaponsV3Ids.ALL_WEAPON_IDS, creativeIds);

        // EN / IT 100% parity + 'Lattice' in Italian + safe format specifiers
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key parity mismatch");

        Pattern fmtRe = Pattern.compile("%(?:(\\d+)\\$)?([-#+ 0,(]*)?(\\d+)?(?:\\.(\\d+))?([a-zA-Z%])");
        int italianLatticeCount = 0;
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN string for " + key);
            assertFalse(itVal.isBlank(), "Blank IT string for " + key);
            assertEquals(extractPlaceholders(enVal, fmtRe), extractPlaceholders(itVal, fmtRe),
                    "Placeholder mismatch for " + key);
            if (itVal.contains("Lattice")) {
                italianLatticeCount++;
            }
        }
        assertTrue(italianLatticeCount >= 5, "Italian localization must use 'Lattice' cleanly across weapons");

        for (String id : MeleeWeaponsV3Ids.ALL_WEAPON_IDS) {
            assertTrue(en.has("item.latexcraft." + id), "Missing item name lang key for " + id);
            assertTrue(en.has("tooltip.latexcraft." + id + ".lore"), "Missing lore tooltip key for " + id);
            assertTrue(en.has("tooltip.latexcraft." + id + ".ability"), "Missing ability tooltip key for " + id);
            assertTrue(en.has("tooltip.latexcraft." + id + ".passive"), "Missing passive tooltip key for " + id);
        }

        // Singular MC 26.4 weapon tags
        JsonObject tags = frag.getAsJsonObject("tags");
        for (String tagKey : List.of(
                "minecraft:item/swords",
                "minecraft:item/enchantable/durability",
                "c:item/tools/melee_weapon",
                "latexcraft:item/v3_melee_weapons"
        )) {
            assertTrue(tags.has(tagKey), "Missing weapon tag: " + tagKey);
            JsonArray vals = tags.getAsJsonArray(tagKey);
            assertEquals(5, vals.size(), "Tag " + tagKey + " must include all 5 melee weapons");
        }
    }

    private static void assertIngredientItemExists(String ing, String recipeFile) {
        if (ing.startsWith("latexcraft:")) {
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    recipeFile + " references missing latexcraft item: " + ing);
        }
    }

    private static List<String> extractPlaceholders(String val, Pattern pattern) {
        List<String> out = new ArrayList<>();
        Matcher m = pattern.matcher(val);
        while (m.find()) {
            String conv = m.group(5);
            if ("%".equals(conv)) {
                continue;
            }
            String pos = m.group(1) == null ? "" : m.group(1);
            out.add(pos.isEmpty() ? conv : pos + "$" + conv);
        }
        return out;
    }

    private static double[] readVec3(JsonArray arr) {
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private static String canonicalShapedSig(JsonObject recipe) {
        Map<Character, String> km = new HashMap<>();
        for (Map.Entry<String, JsonElement> e : recipe.getAsJsonObject("key").entrySet()) {
            km.put(e.getKey().charAt(0), e.getValue().toString());
        }
        StringBuilder sb = new StringBuilder();
        for (JsonElement rowEl : recipe.getAsJsonArray("pattern")) {
            String row = rowEl.getAsString();
            for (int i = 0; i < row.length(); i++) {
                char c = row.charAt(i);
                sb.append(c == ' ' ? "_" : km.getOrDefault(c, "?")).append('|');
            }
            sb.append('/');
        }
        return sb.toString();
    }

    private static String canonicalInfusionSig(JsonObject rec) {
        String base = rec.get("base").toString();
        String core = rec.get("core").toString();
        String cat = rec.has("catalyst") ? rec.get("catalyst").toString() : "NONE";
        return base + "|" + core + "|" + cat;
    }

    private static String canonicalLaminatingSig(JsonObject rec) {
        String a = rec.get("base").toString();
        String b = rec.get("layer").toString();
        return a.compareTo(b) <= 0 ? (a + "|" + b) : (b + "|" + a);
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
