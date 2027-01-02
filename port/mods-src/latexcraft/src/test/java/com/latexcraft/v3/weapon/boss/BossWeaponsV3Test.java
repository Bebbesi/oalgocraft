package com.latexcraft.v3.weapon.boss;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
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
import net.neoforged.neoforge.registries.DeferredItem;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for all **6 Endgame Wave 2 Giant-Boss Signature
 * Weapons** ({@code com.latexcraft.v3.weapon.boss}):
 * <ol>
 *   <li>{@code v3_leviathan_magma_cleaver} (Molten Caldera Fissure Line)</li>
 *   <li>{@code v3_inquisitor_judgment_halberd} (Binding Steel-Rubber Stakes &amp; Crimson Halo)</li>
 *   <li>{@code v3_kraken_abyssal_scepter} (Abyssal Bioluminescent Vortex &amp; Conduit/Swim Surge)</li>
 *   <li>{@code v3_juggernaut_pilebunker_gauntlet} (Hydraulic Rocket-Punch &amp; Huge Armor-Shatter)</li>
 *   <li>{@code v3_seraph_prismatic_lance} (Aerial Lunge &amp; 5-Ray Radiant Prismatic Shard Fan)</li>
 *   <li>{@code v3_goomother_hive_blade} (8-Tendril Ground Eruption, Max-Tier Goo Coating V &amp; Lifesteal)</li>
 * </ol>
 */
class BossWeaponsV3Test {

    private static final Set<Double> VALID_MC_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);
    private static final List<String> REQUIRED_DISPLAY_SLOTS = List.of(
            "gui", "ground", "fixed", "head",
            "thirdperson_righthand", "thirdperson_lefthand",
            "firstperson_righthand", "firstperson_lefthand"
    );
    private static final Pattern BARE_PERCENT = Pattern.compile("(?<!%)%(?![%sd])");
    private static final Pattern ENGLISH_STOPWORDS = Pattern.compile(
            "\\b(the|with|from|into|when|your|that|through|right-click|left-click|crafted|wearing|"
                    + "summoned|defeat|discover|visit|predators|structures|biomes|holding|sneak|antigaz)\\b",
            Pattern.CASE_INSENSITIVE
    );
    private static final Pattern PLAYSOUND_VOL = Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaBossWpnRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
                javaBossWpnRoot = cursor.resolve("src/main/java/com/latexcraft/v3/weapon/boss");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root (build.gradle)");
    }

    // -------------------------------------------------------------------------
    // 1. Registry Contract, IDs & Boss Core Pairings
    // -------------------------------------------------------------------------

    @Test
    void registrationContractIdsAndBossCorePairingsAreExactAndCollisionFree() {
        assertEquals(6, BossWeaponIdsV3.ALL_WEAPON_IDS.size());
        assertEquals(6, BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.size());
        assertEquals(6, ModBossWeaponsV3.ALL_ITEMS.size());
        assertEquals(6, ModBossWeaponsV3.ITEMS_BY_ID.size());
        assertEquals(6, ModBossWeaponsV3.ITEMS.getEntries().size());

        Set<String> legacy = new HashSet<>(ModIds.ALL_CANONICAL_IDS);
        legacy.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        List<String> registeredPaths = ModBossWeaponsV3.ALL_ITEMS.stream()
                .map(DeferredItem::getId)
                .map(id -> id.getPath())
                .toList();
        assertEquals(BossWeaponIdsV3.ALL_WEAPON_IDS, registeredPaths);

        for (String id : BossWeaponIdsV3.ALL_WEAPON_IDS) {
            assertTrue(BossWeaponIdsV3.isValidPath(id), "Invalid weapon ID: " + id);
            assertFalse(legacy.contains(id), "Weapon ID collides with v1/v2 ID: " + id);
            assertNotNull(ModBossWeaponsV3.getItem(id), "Missing holder for: " + id);
            String core = BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get(id);
            assertNotNull(core, "Missing boss core pairing for: " + id);
            assertTrue(BossWeaponIdsV3.isValidPath(core), "Invalid boss core ID: " + core);
        }

        assertEquals("v3_obsidian_leviathan_heart",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_leviathan_magma_cleaver"));
        assertEquals("v3_inquisitor_seal_relic",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_inquisitor_judgment_halberd"));
        assertEquals("v3_kraken_abyssal_pearl",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_kraken_abyssal_scepter"));
        assertEquals("v3_juggernaut_reactor_core",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_juggernaut_pilebunker_gauntlet"));
        assertEquals("v3_seraph_prism_crown",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_seraph_prismatic_lance"));
        assertEquals("v3_goomother_brood_core",
                BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.get("v3_goomother_hive_blade"));
    }

    // -------------------------------------------------------------------------
    // 2. Pure-Java Combat Math, Kinematics & Throttled Audio Bounds
    // -------------------------------------------------------------------------

    @Test
    void allSixBossWeaponCombatMathAndKinematicsAreBalancedAndNanSafe() {
        // 1. Leviathan Magma Cleaver: volcanic fissure corridor & damage decay
        assertTrue(BossWeaponsV3Math.isTargetInMoltenFissure(0, 64, 0, 0, 1, 14.0, 0.8, 64.5, 7.0, 0.4));
        assertFalse(BossWeaponsV3Math.isTargetInMoltenFissure(0, 64, 0, 0, 1, 14.0, 5.0, 64.5, 7.0, 0.4));
        assertFalse(BossWeaponsV3Math.isTargetInMoltenFissure(0, 64, 0, 0, 1, 14.0, 0.0, 64.0, -3.0, 0.4));
        assertFalse(BossWeaponsV3Math.isTargetInMoltenFissure(Double.NaN, 64, 0, 0, 1, 14.0, 0, 64, 5.0, 0.4));
        float nearDmg = BossWeaponsV3Math.computeMoltenFissureDamage(1.0, 14.0);
        float farDmg = BossWeaponsV3Math.computeMoltenFissureDamage(13.5, 14.0);
        assertTrue(nearDmg > farDmg && farDmg >= BossWeaponsV3Math.LEVIATHAN_FISSURE_TIP_DAMAGE);
        assertEquals(0.0F, BossWeaponsV3Math.computeMoltenFissureDamage(-1.0, 14.0), 1e-6F);

        // 2. Inquisitor Judgment Halberd: 6 binding stakes perimeter + crimson halo radial burst
        assertEquals(6, BossWeaponsV3Math.INQUISITOR_STAKE_COUNT);
        for (int i = 0; i < 6; i++) {
            double sx = BossWeaponsV3Math.computeStakeX(10.0, i, 0.0);
            double sz = BossWeaponsV3Math.computeStakeZ(-5.0, i, 0.0);
            assertEquals(BossWeaponsV3Math.INQUISITOR_STAKE_RING_RADIUS, Math.hypot(sx - 10.0, sz + 5.0), 1e-5);
        }
        assertTrue(BossWeaponsV3Math.computeJudgmentHaloDamage(1.0) > BossWeaponsV3Math.computeJudgmentHaloDamage(6.5));
        assertEquals(0.0F, BossWeaponsV3Math.computeJudgmentHaloDamage(8.5), 1e-6F);

        // 3. Kraken Abyssal Scepter: vortex pull/swirl + submerged Hadal resonance + Conduit duration
        float dryDmg = BossWeaponsV3Math.computeAbyssalVortexDamage(2.0, false);
        float wetDmg = BossWeaponsV3Math.computeAbyssalVortexDamage(2.0, true);
        assertTrue(wetDmg > dryDmg * 1.20F);
        assertEquals(0.0F, BossWeaponsV3Math.computeAbyssalVortexDamage(9.0, true), 1e-6F);
        BossWeaponsV3Math.MotionVec pullLight = BossWeaponsV3Math.computeAbyssalVortexPull(4.0, 0.0, 0.0);
        BossWeaponsV3Math.MotionVec pullHeavy = BossWeaponsV3Math.computeAbyssalVortexPull(4.0, 0.0, 1.0);
        assertTrue(pullLight.isFinite() && pullLight.x() < 0.0 && pullLight.z() > 0.0); // inward + swirl
        assertTrue(pullLight.horizontalLength() > pullHeavy.horizontalLength());
        assertTrue(BossWeaponsV3Math.computeKrakenConduitTicks(true) > BossWeaponsV3Math.computeKrakenConduitTicks(false));

        // 4. Juggernaut Pilebunker Gauntlet: huge armor-shatter scaling + cone + knockback
        float shatterZero = BossWeaponsV3Math.computeArmorShatterBonus(0.0, 0.0, BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP);
        float shatterMid = BossWeaponsV3Math.computeArmorShatterBonus(16.0, 4.0, BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP);
        float shatterMax = BossWeaponsV3Math.computeArmorShatterBonus(40.0, 20.0, BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP);
        assertEquals(0.0F, shatterZero, 1e-6F);
        assertTrue(shatterMid > 5.0F && shatterMid < BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP);
        assertEquals(BossWeaponsV3Math.JUGGERNAUT_ABILITY_SHATTER_CAP, shatterMax, 1e-6F);
        assertTrue(BossWeaponsV3Math.isTargetInPilebunkerShockwave(0, 0, 0, 0, 1, 0, 0, 5.5));
        assertTrue(BossWeaponsV3Math.isTargetInPilebunkerShockwave(0, 0, 0, 0, 1, 0, 0, -2.5)); // point-blank impact sphere
        assertFalse(BossWeaponsV3Math.isTargetInPilebunkerShockwave(0, 0, 0, 0, 1, 0, 0, -5.0));
        BossWeaponsV3Math.MotionVec kb = BossWeaponsV3Math.computePilebunkerKnockback(0, 2.0, 0, 1, 0.0);
        assertTrue(kb.isFinite() && kb.z() > 1.0 && kb.y() > 0.3);

        // 5. Seraph Prismatic Lance: aerial lunge + 5-ray shard fan stacking damage
        BossWeaponsV3Math.MotionVec lunge = BossWeaponsV3Math.computeSeraphAerialLunge(0.0, 0.4, 1.0);
        assertTrue(lunge.isFinite() && lunge.horizontalLength() > 1.4);
        assertTrue(lunge.y() >= BossWeaponsV3Math.SERAPH_LUNGE_VERT_MIN
                && lunge.y() <= BossWeaponsV3Math.SERAPH_LUNGE_VERT_MAX);
        BossWeaponsV3Math.MotionVec nanLunge = BossWeaponsV3Math.computeSeraphAerialLunge(Double.NaN, Double.NaN, Double.NaN);
        assertTrue(nanLunge.isFinite());
        assertEquals(5, BossWeaponsV3Math.SERAPH_SHARD_FAN_ANGLES_RAD.length);
        assertTrue(BossWeaponsV3Math.isTargetInShardRay(0, 0, 0, 0, 0, 1, 13.5, 0.5, 0.1, 8.0, 0.4));
        assertFalse(BossWeaponsV3Math.isTargetInShardRay(0, 0, 0, 0, 0, 1, 13.5, 4.0, 0.1, 8.0, 0.4));
        assertEquals(0.0F, BossWeaponsV3Math.computePrismaticShardDamage(0), 1e-6F);
        assertEquals(BossWeaponsV3Math.SERAPH_SHARD_FIRST_HIT_DAMAGE, BossWeaponsV3Math.computePrismaticShardDamage(1), 1e-6F);
        assertEquals(BossWeaponsV3Math.SERAPH_SHARD_MAX_DAMAGE, BossWeaponsV3Math.computePrismaticShardDamage(5), 1e-6F);

        // 6. Goo-Mother Hive Blade: 8-tendril field + max-tier goo coating (amp 4) + capped lifesteal
        assertEquals(4, BossWeaponsV3Math.GOOMOTHER_MAX_GOO_AMPLIFIER, "Must apply maximum-tier Goo Coating V (amp 4)");
        assertEquals(8, BossWeaponsV3Math.GOOMOTHER_TENDRIL_COUNT);
        for (int i = 0; i < 8; i++) {
            double tx = BossWeaponsV3Math.computeHiveTendrilX(0.0, i, 4.5);
            double tz = BossWeaponsV3Math.computeHiveTendrilZ(0.0, i, 4.5);
            assertEquals(4.5, Math.hypot(tx, tz), 1e-5);
        }
        assertEquals(0.0F, BossWeaponsV3Math.computeHiveEruptionLifesteal(0), 1e-6F);
        assertTrue(BossWeaponsV3Math.computeHiveEruptionLifesteal(2) > BossWeaponsV3Math.computeHiveEruptionLifesteal(1));
        assertEquals(BossWeaponsV3Math.GOOMOTHER_ERUPTION_LIFESTEAL_CAP,
                BossWeaponsV3Math.computeHiveEruptionLifesteal(20), 1e-6F);

        // 7. Gentle throttled SFX bounds & LatexSoundThrottle integration
        assertEquals(BossWeaponIdsV3.MAX_WEAPON_SFX_VOLUME, BossWeaponsV3Math.clampWeaponSoundVolume(2.5F), 1e-6F);
        assertEquals(0.65F, BossWeaponsV3Math.clampWeaponSoundVolume(Float.NaN), 1e-6F);
        LatexSoundThrottle.clearAll();
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(
                0xBEEFL, BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE, 100L, BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS));
        assertFalse(LatexSoundThrottle.tryAcquireEntityCooldown(
                0xBEEFL, BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE, 103L, BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS));
        assertTrue(LatexSoundThrottle.tryAcquireEntityCooldown(
                0xBEEFL, BossWeaponIdsV3.CHANNEL_BOSS_WEAPON_MELEE, 107L, BossWeaponIdsV3.MELEE_SFX_COOLDOWN_TICKS));
    }

    // -------------------------------------------------------------------------
    // 3. Dedicated-Server Side-Safety & Zero Static Leak Audits
    // -------------------------------------------------------------------------

    @Test
    void dedicatedServerSideSafetyNoClientImportsNoLeaksAndGentleVolumes() throws IOException {
        assertTrue(Files.isDirectory(javaBossWpnRoot), "Missing boss weapon package: " + javaBossWpnRoot);
        List<Path> files;
        try (Stream<Path> walk = Files.walk(javaBossWpnRoot)) {
            files = walk.filter(p -> p.toString().endsWith(".java")).sorted().toList();
        }
        assertEquals(10, files.size(), "Expected exactly 10 Java classes in com.latexcraft.v3.weapon.boss");

        for (Path file : files) {
            String src = Files.readString(file, StandardCharsets.UTF_8);
            String noComments = src.replaceAll("/\\*[\\s\\S]*?\\*/", "").replaceAll("//.*", "");
            String fn = file.getFileName().toString();
            assertFalse(noComments.contains("net.minecraft.client."), fn + " must NEVER import client classes");
            assertFalse(noComments.contains("com.mojang.blaze3d."), fn + " must NEVER import blaze3d");
            assertFalse(noComments.contains(".client."), fn + " must NEVER reference .client. packages");
            assertFalse(noComments.contains("ConcurrentHashMap"), fn + " must NOT hold static entity maps");

            Matcher volM = PLAYSOUND_VOL.matcher(noComments);
            while (volM.find()) {
                double v = Double.parseDouble(volM.group(1));
                assertTrue(v <= 0.92, fn + " playSound volume too loud: " + v);
            }
        }

        // Base item must wire LatexSoundThrottle
        String baseSrc = Files.readString(javaBossWpnRoot.resolve("BossWeaponV3BaseItem.java"), StandardCharsets.UTF_8);
        assertTrue(baseSrc.contains("LatexSoundThrottle.tryAcquireEntityCooldown"),
                "BossWeaponV3BaseItem must enforce LatexSoundThrottle cooldowns");
    }

    // -------------------------------------------------------------------------
    // 4. Sculpted 3D Item Models, MC 26.4 items/*.json & LabPBR 1.3 Textures
    // -------------------------------------------------------------------------

    @Test
    void sculpted3DModelsItemDefsAndLabPbr13TextureTriosPassZeroDefectChecks() throws IOException {
        for (String wid : BossWeaponIdsV3.ALL_WEAPON_IDS) {
            // MC 26.4 items/<id>.json
            JsonObject itemDef = parseNoBom(assetsRoot.resolve("items/" + wid + ".json"));
            assertEquals("minecraft:model", itemDef.getAsJsonObject("model").get("type").getAsString());
            assertEquals("latexcraft:item/" + wid, itemDef.getAsJsonObject("model").get("model").getAsString());

            // Sculpted 3D multi-element models/item/<id>.json
            JsonObject model = parseNoBom(assetsRoot.resolve("models/item/" + wid + ".json"));
            assertEquals("side", model.get("gui_light").getAsString());
            JsonObject display = model.getAsJsonObject("display");
            assertNotNull(display, wid + " missing display transforms");
            for (String slot : REQUIRED_DISPLAY_SLOTS) {
                assertTrue(display.has(slot), wid + " missing display slot: " + slot);
            }
            JsonArray elems = model.getAsJsonArray("elements");
            assertNotNull(elems, wid + " missing 3D elements");
            assertTrue(elems.size() >= 28, wid + " expected >= 28 3D elements, got " + elems.size());
            for (JsonElement el : elems) {
                JsonObject box = el.getAsJsonObject();
                JsonArray from = box.getAsJsonArray("from");
                JsonArray to = box.getAsJsonArray("to");
                for (int i = 0; i < 3; i++) {
                    double f = from.get(i).getAsDouble();
                    double t = to.get(i).getAsDouble();
                    assertTrue(f >= -16.0 && t <= 32.0, wid + " element out of MC [-16, 32] bounds");
                    assertTrue(t > f, wid + " degenerate/inverted box axis");
                }
                if (box.has("rotation")) {
                    double angle = box.getAsJsonObject("rotation").get("angle").getAsDouble();
                    assertTrue(VALID_MC_ANGLES.contains(angle), wid + " invalid MC angle: " + angle);
                }
            }
            JsonObject textures = model.getAsJsonObject("textures");
            assertEquals("latexcraft:item/" + wid, textures.get("weapon").getAsString());
            assertEquals("latexcraft:item/" + wid, textures.get("particle").getAsString());

            // 64x64 LabPBR 1.3 texture trio (.png, _n.png, _s.png)
            validateLabPbrTrio(assetsRoot.resolve("textures/item/" + wid + ".png"), 64);
        }
    }

    // -------------------------------------------------------------------------
    // 5. All 12 Recipes (6 latex_infusion + 6 autoclaving) & V3 Fragment Parity
    // -------------------------------------------------------------------------

    @Test
    void allTwelveRecipesAndV3FragmentSchemaEnItParityPass() throws IOException {
        for (Map.Entry<String, String> entry : BossWeaponIdsV3.WEAPON_TO_BOSS_CORE_ID.entrySet()) {
            String wid = entry.getKey();
            String core = entry.getValue();
            String shortName = wid.substring("v3_".length());

            // Primary latexcraft:latex_infusion recipe
            JsonObject inf = parseNoBom(dataRoot.resolve("recipe/v3_boss_wpn_infusion_" + shortName + ".json"));
            assertEquals("latexcraft:latex_infusion", inf.get("type").getAsString());
            assertEquals("latexcraft:infusion_chamber_weapon_blank", inf.get("base").getAsString());
            assertEquals("latexcraft:" + core, inf.get("core").getAsString());
            assertEquals("latexcraft:aether_elastomer_ingot", inf.get("catalyst").getAsString());
            assertEquals("latexcraft:" + wid, inf.getAsJsonObject("result").get("id").getAsString());
            assertTrue(inf.get("fluid_amount").getAsInt() >= 2500 && inf.get("fluid_amount").getAsInt() <= 12000);
            assertTrue(inf.get("min_pressure").getAsInt() >= 800 && inf.get("min_pressure").getAsInt() <= 1000);

            // Alternate latexcraft:autoclaving recipe
            JsonObject auto = parseNoBom(dataRoot.resolve("recipe/v3_boss_wpn_autoclave_" + shortName + ".json"));
            assertEquals("latexcraft:autoclaving", auto.get("type").getAsString());
            assertEquals("latexcraft:" + core, auto.get("primary").getAsString());
            assertEquals("latexcraft:aether_elastomer_ingot", auto.get("reagent").getAsString());
            assertEquals("latexcraft:" + wid, auto.getAsJsonObject("result").get("id").getAsString());
            assertTrue(auto.get("required_pressure").getAsInt() >= 800 && auto.get("required_pressure").getAsInt() <= 1000);
        }

        // V3 Fragment validation
        JsonObject frag = parseNoBom(projectRoot.resolve("tools/v3_fragments/lc2_wpn_boss_tier.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-wpn-boss-tier", frag.get("worker").getAsString());

        JsonArray boots = frag.getAsJsonArray("bootstrap_modules");
        assertEquals(1, boots.size());
        assertEquals("com.latexcraft.v3.weapon.boss.ModBossWeaponsV3",
                boots.get(0).getAsJsonObject().get("class").getAsString());

        JsonArray tabWeapons = frag.getAsJsonObject("creative_tab_items").getAsJsonArray("weapons");
        assertEquals(6, tabWeapons.size());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required");
        assertEquals(24, en.size(), "Expected 24 lang keys (6 item names + 18 tooltips)");

        for (String wid : BossWeaponIdsV3.ALL_WEAPON_IDS) {
            assertTrue(en.has("item.latexcraft." + wid));
            assertTrue(en.has("tooltip.latexcraft." + wid + ".lore"));
            assertTrue(en.has("tooltip.latexcraft." + wid + ".ability"));
            assertTrue(en.has("tooltip.latexcraft." + wid + ".passive"));
        }
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN: " + key);
            assertFalse(itVal.isBlank(), "Blank IT: " + key);
            assertFalse(enVal.equalsIgnoreCase(itVal), "Identical EN/IT translation forbidden: " + key);
            assertFalse(BARE_PERCENT.matcher(enVal).find(), "Bare % in EN: " + key);
            assertFalse(BARE_PERCENT.matcher(itVal).find(), "Bare % in IT: " + key);
            assertFalse(ENGLISH_STOPWORDS.matcher(itVal).find(), "English stopword leaked in IT (" + key + "): " + itVal);
            assertFalse(itVal.toLowerCase().contains("latex"), "Italian must use 'Lattice', not 'Latex' (" + key + "): " + itVal);
        }

        // Singular MC 26.4 tags only
        JsonObject tags = frag.getAsJsonObject("tags");
        assertTrue(tags.has("minecraft:item/swords"));
        assertTrue(tags.has("minecraft:item/enchantable/durability"));
        assertTrue(tags.has("latexcraft:item/v3_boss_weapons"));
        for (String tagKey : tags.keySet()) {
            assertFalse(tagKey.contains("/items/") || tagKey.contains("/blocks/"),
                    "Legacy plural tag folder forbidden: " + tagKey);
            assertEquals(6, tags.getAsJsonArray(tagKey).size());
        }
    }

    private static void validateLabPbrTrio(Path diffusePath, int expectedSize) throws IOException {
        String name = diffusePath.getFileName().toString();
        String stem = name.substring(0, name.length() - 4);
        Path normPath = diffusePath.resolveSibling(stem + "_n.png");
        Path specPath = diffusePath.resolveSibling(stem + "_s.png");

        BufferedImage diff = ImageIO.read(diffusePath.toFile());
        BufferedImage norm = ImageIO.read(normPath.toFile());
        BufferedImage spec = ImageIO.read(specPath.toFile());
        assertNotNull(diff, "Missing diffuse " + diffusePath);
        assertNotNull(norm, "Missing normal " + normPath);
        assertNotNull(spec, "Missing specular " + specPath);

        assertEquals(expectedSize, diff.getWidth());
        assertEquals(expectedSize, diff.getHeight());
        assertEquals(expectedSize, norm.getWidth());
        assertEquals(expectedSize, norm.getHeight());
        assertEquals(expectedSize, spec.getWidth());
        assertEquals(expectedSize, spec.getHeight());

        double sumNR = 0, sumNG = 0, sumNR2 = 0, sumNG2 = 0;
        double sumSR = 0, sumSG = 0, sumSR2 = 0, sumSG2 = 0;
        int n = expectedSize * expectedSize;
        int emissiveCount = 0;

        for (int y = 0; y < expectedSize; y++) {
            for (int x = 0; x < expectedSize; x++) {
                int d = diff.getRGB(x, y);
                int dA = (d >>> 24) & 0xFF;
                int dR = (d >>> 16) & 0xFF;
                int dG = (d >>> 8) & 0xFF;
                int dB = d & 0xFF;
                if (dA == 0) {
                    assertEquals(0, d & 0x00FFFFFF, name + " transparent RGB leak");
                }
                assertTrue(Math.max(dR, Math.max(dG, dB)) <= 232, name + " exceeds Bliss maxRGB=232");

                int nv = norm.getRGB(x, y);
                int nA = (nv >>> 24) & 0xFF;
                int nR = (nv >>> 16) & 0xFF;
                int nG = (nv >>> 8) & 0xFF;
                int nB = nv & 0xFF;
                assertTrue(nR >= 90 && nR <= 166, name + " _n R out of [90..166]");
                assertTrue(nG >= 90 && nG <= 166, name + " _n G out of [90..166]");
                assertTrue(nB >= 128, name + " _n B AO < 128");
                assertTrue(nA >= 1, name + " _n A < 1");
                sumNR += nR;
                sumNG += nG;
                sumNR2 += (double) nR * nR;
                sumNG2 += (double) nG * nG;

                int sv = spec.getRGB(x, y);
                int sA = (sv >>> 24) & 0xFF;
                int sR = (sv >>> 16) & 0xFF;
                int sG = (sv >>> 8) & 0xFF;
                assertTrue(sA >= 1, name + " _s A < 1");
                assertTrue(sG != 255, name + " _s G == 255 forbidden");
                if (dA == 0) {
                    assertEquals(255, sA, name + " transparent emissive leak");
                }
                if (sG >= 230) {
                    assertTrue(sR <= 210, name + " harsh metallic smoothness > 210");
                }
                if (sA < 255) {
                    emissiveCount++;
                }
                sumSR += sR;
                sumSG += sG;
                sumSR2 += (double) sR * sR;
                sumSG2 += (double) sG * sG;
            }
        }
        double meanNR = sumNR / n;
        double meanNG = sumNG / n;
        double stdNR = Math.sqrt(Math.max(0.0, (sumNR2 / n) - meanNR * meanNR));
        double stdNG = Math.sqrt(Math.max(0.0, (sumNG2 / n) - meanNG * meanNG));
        double stdSR = Math.sqrt(Math.max(0.0, (sumSR2 / n) - (sumSR / n) * (sumSR / n)));
        double stdSG = Math.sqrt(Math.max(0.0, (sumSG2 / n) - (sumSG / n) * (sumSG / n)));
        assertTrue(meanNR >= 118.0 && meanNR <= 137.0 && meanNG >= 118.0 && meanNG <= 137.0,
                name + " _n mean drifted");
        assertTrue((stdNR >= 0.8 || stdNG >= 0.8) && stdNR <= 16.0 && stdNG <= 16.0,
                name + " _n std out of [0.8..16.0]");
        assertTrue(stdSR >= 0.5 || stdSG >= 0.5, name + " _s flat specular map");
        assertTrue(emissiveCount >= 128, name + " expected >= 128 emissive pixels, got " + emissiveCount);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(
                raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
