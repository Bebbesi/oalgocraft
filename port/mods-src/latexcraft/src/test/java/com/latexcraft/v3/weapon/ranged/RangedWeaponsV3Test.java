package com.latexcraft.v3.weapon.ranged;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive Wave 2 JUnit 5 verification suite for all 5 Ranged, Grapple &amp; Aquatic Weapons,
 * their 5 custom projectile entities, `.client`-isolated renderers, sculpted 3D models, Studio
 * LabPBR 1.3 textures, crafting/{@code bio_synthesis}/{@code latex_infusion} recipes, and
 * {@code tools/v3_fragments/lc2_wpn_ranged.json}.
 */
class RangedWeaponsV3Test {

    private static final Set<String> REQUIRED_8_DISPLAY_SLOTS = Set.of(
            "thirdperson_righthand",
            "thirdperson_lefthand",
            "firstperson_righthand",
            "firstperson_lefthand",
            "gui",
            "head",
            "ground",
            "fixed"
    );

    private static final Set<Double> VALID_MC_ROTATIONS = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static final List<String> EXPECTED_RECIPE_FILES = List.of(
            "v3_wpn_ranged_vulcanized_rail_harpoon.json",
            "v3_wpn_ranged_vulcanized_rail_harpoon_infusion.json",
            "v3_wpn_ranged_chrome_polymer_crossbow.json",
            "v3_wpn_ranged_tendril_grapple_whip.json",
            "v3_wpn_ranged_tendril_grapple_whip_bio.json",
            "v3_wpn_ranged_molten_core_staff.json",
            "v3_wpn_ranged_molten_core_staff_infusion.json",
            "v3_wpn_ranged_abyssal_biolum_trident.json",
            "v3_wpn_ranged_abyssal_biolum_trident_bio.json"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root containing build.gradle");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void registryIdsAndStandaloneDeferredRegistersCoverAll5WeaponsAnd5Projectiles() {
        assertEquals(5, RangedWeaponsV3Ids.WEAPON_IDS.size());
        assertEquals(5, RangedWeaponsV3Ids.PROJECTILE_ENTITY_IDS.size());
        assertEquals(10, RangedWeaponsV3Ids.ALL_IDS.size());
        assertEquals(10, new HashSet<>(RangedWeaponsV3Ids.ALL_IDS).size(), "Duplicate IDs detected");

        for (String id : RangedWeaponsV3Ids.ALL_IDS) {
            assertTrue(RangedWeaponsV3Ids.isValidPath(id), "Invalid registry path: " + id);
            assertEquals("latexcraft:" + id, RangedWeaponsV3Ids.full(id));
        }

        ModRangedWeaponsV3.init();
        Set<String> registeredItems = new HashSet<>();
        ModRangedWeaponsV3.ITEMS.getEntries().forEach(h -> registeredItems.add(h.getId().getPath()));
        assertEquals(Set.copyOf(RangedWeaponsV3Ids.WEAPON_IDS), registeredItems);

        Set<String> registeredEntities = new HashSet<>();
        ModRangedWeaponsV3.ENTITY_TYPES.getEntries().forEach(h -> registeredEntities.add(h.getId().getPath()));
        assertEquals(Set.copyOf(RangedWeaponsV3Ids.PROJECTILE_ENTITY_IDS), registeredEntities);

        // Null bus invocations must remain safe no-ops
        ModRangedWeaponsV3.register(null);
        ModRangedWeaponsV3.registerGameEvents(null);
    }

    @Test
    void harpoonCrossbowWhipStaffAndTridentMathAreAccurateAndNanSafe() {
        // 1. Vulcanized Rail Harpoon: pierce scaling, +25% aquatic resonance, inward reel-in + KB damping
        float landFirst = RangedWeaponsV3Math.computeHarpoonDamage(false, 0);
        float wetFirst = RangedWeaponsV3Math.computeHarpoonDamage(true, 0);
        float landThird = RangedWeaponsV3Math.computeHarpoonDamage(false, 2);
        assertEquals(RangedWeaponsV3Math.HARPOON_BASE_DAMAGE, landFirst, 1.0E-5F);
        assertEquals(landFirst * 1.25F, wetFirst, 1.0E-4F);
        assertTrue(landThird > 0.0F && landThird < landFirst);
        assertTrue(RangedWeaponsV3Math.HARPOON_WATER_DRAG_COMPENSATION > 1.15);

        double reelX = RangedWeaponsV3Math.computeHarpoonReelVelocityX(8.0, 0.5, 0.0, 0.0);
        double bossReelX = RangedWeaponsV3Math.computeHarpoonReelVelocityX(8.0, 0.5, 0.0, 0.90);
        double reelY = RangedWeaponsV3Math.computeHarpoonReelVelocityY(8.0, 2.0, 0.0, 0.0);
        assertTrue(reelX > 0.75 && reelX <= RangedWeaponsV3Math.HARPOON_REEL_MAX_SPEED);
        assertTrue(bossReelX > 0.15 && bossReelX < reelX);
        assertTrue(reelY >= 0.08 && reelY <= 0.85);
        assertEquals(0.0, RangedWeaponsV3Math.computeHarpoonReelVelocityX(Double.NaN, 0.0, 0.0, 0.0));
        assertEquals(0.0, RangedWeaponsV3Math.computeHarpoonReelVelocityZ(0.0, 0.0, Double.POSITIVE_INFINITY, 0.0));

        // 2. Chrome-Polymer Crossbow: 3-bolt burst yaw spread, swift reload, bounded burst scheduler
        assertEquals(3, RangedWeaponsV3Math.CROSSBOW_BURST_COUNT);
        assertEquals(0.0F, RangedWeaponsV3Math.computeBurstYawOffset(0), 1.0E-5F);
        assertTrue(RangedWeaponsV3Math.computeBurstYawOffset(1) < 0.0F);
        assertTrue(RangedWeaponsV3Math.computeBurstYawOffset(2) > 0.0F);
        assertTrue(RangedWeaponsV3Math.computeSwiftReloadCooldown(true)
                < RangedWeaponsV3Math.computeSwiftReloadCooldown(false));

        RangedBurstScheduler.clearAll();
        UUID p1 = UUID.randomUUID();
        UUID p2 = UUID.randomUUID();
        assertTrue(RangedBurstScheduler.scheduleBurst(p1, 2, 1, 3, true));
        assertTrue(RangedBurstScheduler.scheduleBurst(p2, 2, 1, 3, false));
        assertEquals(2, RangedBurstScheduler.activeBurstCount());
        // Rescheduling same player replaces slot cleanly without leaking duplicates
        assertTrue(RangedBurstScheduler.scheduleBurst(p1, 2, 1, 3, true));
        assertEquals(2, RangedBurstScheduler.activeBurstCount());
        RangedBurstScheduler.cancelPlayer(p1);
        assertEquals(1, RangedBurstScheduler.activeBurstCount());
        RangedBurstScheduler.clearAll();
        assertEquals(0, RangedBurstScheduler.activeBurstCount());

        // 3. Elastic Tendril Grapple Whip: exact 7.0m reach + clamped grapple pull velocity
        assertEquals(7.0, RangedWeaponsV3Math.computeTotalWhipReach(), 1.0E-6);
        assertEquals(7.0, RangedWeaponsV3Math.WHIP_LASH_REACH, 1.0E-6);
        double gx = RangedWeaponsV3Math.computePlayerGrappleVelocityX(12.0, 4.0, 0.0);
        double gy = RangedWeaponsV3Math.computePlayerGrappleVelocityY(12.0, 4.0, 0.0);
        double gz = RangedWeaponsV3Math.computePlayerGrappleVelocityZ(12.0, 4.0, 0.0);
        assertTrue(gx > 0.60 && gx <= RangedWeaponsV3Math.GRAPPLE_PLAYER_MAX_SPEED);
        assertTrue(gy > 0.35 && gy <= 1.35);
        assertEquals(0.0, gz, 1.0E-6);
        assertEquals(0.0, RangedWeaponsV3Math.computePlayerGrappleVelocityX(Double.NaN, 1.0, 1.0));

        // 4. Molten Core Conduit Staff: exact 2.5s (50 ticks) cooldown + smooth 3.8m scorch falloff
        assertEquals(50, RangedWeaponsV3Math.STAFF_COOLDOWN_TICKS, "Molten Core Staff cooldown must be 2.5s (50 ticks)");
        assertEquals(RangedWeaponsV3Math.MOLTEN_BLAST_CORE_DAMAGE,
                RangedWeaponsV3Math.computeMoltenBlastDamage(0.0), 1.0E-5F);
        float midBlast = RangedWeaponsV3Math.computeMoltenBlastDamage(1.9);
        assertTrue(midBlast > RangedWeaponsV3Math.MOLTEN_BLAST_RIM_DAMAGE
                && midBlast < RangedWeaponsV3Math.MOLTEN_BLAST_CORE_DAMAGE);
        assertEquals(0.0F, RangedWeaponsV3Math.computeMoltenBlastDamage(4.2), 1.0E-5F);
        assertEquals(0.0F, RangedWeaponsV3Math.computeMoltenBlastDamage(Double.NaN), 1.0E-5F);

        // 5. Abyssal Bioluminescent Trident: underwater speed boost + bioluminescent lightning burst
        assertTrue(RangedWeaponsV3Math.computeUnderwaterDashSpeed(true) > 0.7);
        assertEquals(0.0, RangedWeaponsV3Math.computeUnderwaterDashSpeed(false), 1.0E-6);
        float dryTri = RangedWeaponsV3Math.computeTridentImpactDamage(false);
        float wetTri = RangedWeaponsV3Math.computeTridentImpactDamage(true);
        assertEquals(dryTri * 1.25F, wetTri, 1.0E-4F);
        float dryBolt = RangedWeaponsV3Math.computeLightningBurstDamage(2.0, false);
        float wetBolt = RangedWeaponsV3Math.computeLightningBurstDamage(2.0, true);
        assertTrue(dryBolt > RangedWeaponsV3Math.TRIDENT_LIGHTNING_RIM_DAMAGE);
        assertEquals(dryBolt * 1.25F, wetBolt, 1.0E-4F);
        assertEquals(0.0F, RangedWeaponsV3Math.computeLightningBurstDamage(6.0, true), 1.0E-5F);
        assertEquals(0.0F, RangedWeaponsV3Math.computeLightningBurstDamage(Double.NaN, true), 1.0E-5F);
    }

    @Test
    void meleeWeaponAttributeModifiersMatchExpectedReachAndCombatStats() {
        assertModifier(TendrilGrappleWhipItem.createAttributes(), Attributes.ENTITY_INTERACTION_RANGE, 4.0);
        assertModifier(TendrilGrappleWhipItem.createAttributes(), Attributes.ATTACK_DAMAGE, 7.5);
        assertModifier(TendrilGrappleWhipItem.createAttributes(), Attributes.ATTACK_SPEED, -2.3);

        assertModifier(MoltenCoreStaffItem.createAttributes(), Attributes.ATTACK_DAMAGE, 6.0);
        assertModifier(MoltenCoreStaffItem.createAttributes(), Attributes.ENTITY_INTERACTION_RANGE, 1.0);

        assertModifier(AbyssalBiolumTridentItem.createAttributes(), Attributes.ATTACK_DAMAGE, 10.0);
        assertModifier(AbyssalBiolumTridentItem.createAttributes(), Attributes.ATTACK_SPEED, -2.55);
        assertModifier(AbyssalBiolumTridentItem.createAttributes(), Attributes.ENTITY_INTERACTION_RANGE, 1.0);
    }

    @Test
    void all5Sculpted3DModelsItemDefsAndStudioLabPbrTexturesPassZeroDefectAudit() throws IOException {
        for (String wid : RangedWeaponsV3Ids.WEAPON_IDS) {
            // MC 26.4 items/<id>.json
            Path itemDefPath = assetsRoot.resolve("items/" + wid + ".json");
            assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
            assertNoBom(itemDefPath);
            JsonObject itemDef = parseJson(itemDefPath);
            JsonObject modelRef = itemDef.getAsJsonObject("model");
            assertEquals("minecraft:model", modelRef.get("type").getAsString());
            assertEquals("latexcraft:item/" + wid, modelRef.get("model").getAsString());

            // 3D Multi-Element models/item/<id>.json
            Path modelPath = assetsRoot.resolve("models/item/" + wid + ".json");
            assertTrue(Files.isRegularFile(modelPath), "Missing 3D item model: " + modelPath);
            assertNoBom(modelPath);
            JsonObject model = parseJson(modelPath);

            JsonObject display = model.getAsJsonObject("display");
            assertNotNull(display, wid + ": missing display block");
            assertEquals(REQUIRED_8_DISPLAY_SLOTS, display.keySet(), wid + ": must define all 8 display slots");

            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements, wid + ": missing 3D elements array");
            assertTrue(elements.size() >= 24, wid + ": expected rich 3D geometry (>=24 boxes), got " + elements.size());

            List<double[][]> aaBoxes = new ArrayList<>();
            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                double[] from = readVec3(el.getAsJsonArray("from"));
                double[] to = readVec3(el.getAsJsonArray("to"));
                for (int c = 0; c < 3; c++) {
                    assertTrue(from[c] >= -16.0 && from[c] < to[c] && to[c] <= 32.0,
                            wid + "[" + i + "] out of MC [-16, 32] bounds");
                }
                if (el.has("rotation")) {
                    JsonObject rot = el.getAsJsonObject("rotation");
                    assertTrue(VALID_MC_ROTATIONS.contains(rot.get("angle").getAsDouble()),
                            wid + "[" + i + "] invalid MC rotation angle");
                    assertTrue(Set.of("x", "y", "z").contains(rot.get("axis").getAsString()));
                } else {
                    aaBoxes.add(new double[][]{from, to});
                }
                JsonObject faces = el.getAsJsonObject("faces");
                assertEquals(6, faces.size(), wid + "[" + i + "] must define all 6 faces");
            }

            // Strict zero interior overlap & zero coplanar Z-fighting across all axis-aligned elements
            for (int i = 0; i < aaBoxes.size(); i++) {
                double[] af = aaBoxes.get(i)[0];
                double[] at = aaBoxes.get(i)[1];
                for (int j = i + 1; j < aaBoxes.size(); j++) {
                    double[] bf = aaBoxes.get(j)[0];
                    double[] bt = aaBoxes.get(j)[1];
                    double[] ov = {
                            Math.min(at[0], bt[0]) - Math.max(af[0], bf[0]),
                            Math.min(at[1], bt[1]) - Math.max(af[1], bf[1]),
                            Math.min(at[2], bt[2]) - Math.max(af[2], bf[2])
                    };
                    assertFalse(ov[0] > 1.0E-4 && ov[1] > 1.0E-4 && ov[2] > 1.0E-4,
                            wid + ": interior overlap between element " + i + " and " + j);
                    for (int axis = 0; axis < 3; axis++) {
                        int o1 = (axis + 1) % 3;
                        int o2 = (axis + 2) % 3;
                        if (ov[o1] > 1.0E-4 && ov[o2] > 1.0E-4) {
                            assertTrue(Math.abs(af[axis] - bf[axis]) >= 0.02,
                                    wid + ": Z-fighting min axis=" + axis + " between " + i + " & " + j);
                            assertTrue(Math.abs(at[axis] - bt[axis]) >= 0.02,
                                    wid + ": Z-fighting max axis=" + axis + " between " + i + " & " + j);
                        }
                    }
                }
            }

            // Studio LabPBR 1.3 64x64 texture set (diffuse + _n + _s)
            Path diffPath = assetsRoot.resolve("textures/item/" + wid + ".png");
            Path normPath = assetsRoot.resolve("textures/item/" + wid + "_n.png");
            Path specPath = assetsRoot.resolve("textures/item/" + wid + "_s.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(normPath), "Missing normal map: " + normPath);
            assertTrue(Files.isRegularFile(specPath), "Missing specular map: " + specPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, norm.getWidth());
            assertEquals(64, norm.getHeight());
            assertEquals(64, spec.getWidth());
            assertEquals(64, spec.getHeight());

            int maxDiffRgb = 0;
            double sumNR = 0, sumNG = 0, sumNR2 = 0, sumNG2 = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int d = diff.getRGB(x, y);
                    int da = (d >>> 24) & 0xFF;
                    int dr = (d >>> 16) & 0xFF;
                    int dg = (d >>> 8) & 0xFF;
                    int db = d & 0xFF;
                    if (da == 0) {
                        assertEquals(0, d & 0x00FFFFFF, wid + ": transparent RGB leak");
                    }
                    maxDiffRgb = Math.max(maxDiffRgb, Math.max(dr, Math.max(dg, db)));

                    int n = norm.getRGB(x, y);
                    int na = (n >>> 24) & 0xFF;
                    int nr = (n >>> 16) & 0xFF;
                    int ng = (n >>> 8) & 0xFF;
                    int nb = n & 0xFF;
                    sumNR += nr;
                    sumNG += ng;
                    sumNR2 += (double) nr * nr;
                    sumNG2 += (double) ng * ng;
                    assertTrue(nb >= 128 && na >= 1, wid + ": invalid normal AO/POM");

                    int s = spec.getRGB(x, y);
                    int sa = (s >>> 24) & 0xFF;
                    int sr = (s >>> 16) & 0xFF;
                    int sg = (s >>> 8) & 0xFF;
                    assertTrue(sa >= 1 && sg < 255, wid + ": invalid LabPBR _s values");
                    assertFalse(sg >= 230 && sr > 210, wid + ": metallic satin cap exceeded");
                    if (da == 0) {
                        assertEquals(255, sa, wid + ": transparent emissive leak");
                    }
                }
            }
            assertTrue(maxDiffRgb <= 232, wid + ": diffuse exceeds Bliss anti-bloom cap: " + maxDiffRgb);
            double cnt = 64.0 * 64.0;
            double stdNR = Math.sqrt(Math.max(0.0, sumNR2 / cnt - (sumNR / cnt) * (sumNR / cnt)));
            double stdNG = Math.sqrt(Math.max(0.0, sumNG2 / cnt - (sumNG / cnt) * (sumNG / cnt)));
            assertTrue(stdNR >= 0.8 && stdNR <= 16.0 && stdNG >= 0.8 && stdNG <= 16.0,
                    wid + ": normal std out of [0.8, 16.0]: " + stdNR + ", " + stdNG);
        }
    }

    @Test
    void all9RecipesCoverCraftingBioSynthesisAndLatexInfusionWithValidIngredients() throws IOException {
        Set<String> seenTypes = new HashSet<>();
        Set<String> craftedWeapons = new HashSet<>();

        for (String recipeFile : EXPECTED_RECIPE_FILES) {
            Path rp = dataRoot.resolve("recipe/" + recipeFile);
            assertTrue(Files.isRegularFile(rp), "Missing recipe file: " + rp);
            assertNoBom(rp);
            JsonObject obj = parseJson(rp);
            String type = obj.get("type").getAsString();
            seenTypes.add(type);

            String resultId = obj.getAsJsonObject("result").get("id").getAsString();
            assertTrue(resultId.startsWith("latexcraft:"), "Expected latexcraft result in " + recipeFile);
            String stem = resultId.substring("latexcraft:".length());
            assertTrue(RangedWeaponsV3Ids.WEAPON_IDS.contains(stem), "Unexpected result " + resultId);
            craftedWeapons.add(stem);

            switch (type) {
                case "minecraft:crafting_shaped" -> {
                    JsonObject key = obj.getAsJsonObject("key");
                    assertNotNull(key);
                    for (Map.Entry<String, JsonElement> e : key.entrySet()) {
                        assertIngredientExists(e.getValue().getAsString(), recipeFile);
                    }
                }
                case "latexcraft:bio_synthesis" -> {
                    assertIngredientExists(obj.get("primary").getAsString(), recipeFile);
                    if (obj.has("secondary")) {
                        assertIngredientExists(obj.get("secondary").getAsString(), recipeFile);
                    }
                    assertTrue(obj.get("fluid_amount").getAsInt() >= 250);
                }
                case "latexcraft:latex_infusion" -> {
                    assertIngredientExists(obj.get("base").getAsString(), recipeFile);
                    assertIngredientExists(obj.get("core").getAsString(), recipeFile);
                    if (obj.has("catalyst")) {
                        assertIngredientExists(obj.get("catalyst").getAsString(), recipeFile);
                    }
                    assertTrue(obj.get("fluid_amount").getAsInt() >= 500);
                    assertTrue(obj.get("min_pressure").getAsInt() >= 100);
                }
                default -> throw new AssertionError("Unexpected recipe type " + type + " in " + recipeFile);
            }
        }

        assertEquals(Set.of("minecraft:crafting_shaped", "latexcraft:bio_synthesis", "latexcraft:latex_infusion"),
                seenTypes, "Expected all 3 recipe types (crafting_shaped, bio_synthesis, latex_infusion)");
        assertEquals(Set.copyOf(RangedWeaponsV3Ids.WEAPON_IDS), craftedWeapons,
                "All 5 ranged weapons must have survival recipes");
    }

    @Test
    void v3FragmentSchemaLangParityItalianLatticeAndServerSideSafetyPass() throws IOException {
        Path fragPath = moduleRoot.resolve("tools/v3_fragments/lc2_wpn_ranged.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        assertNoBom(fragPath);
        JsonObject frag = parseJson(fragPath);

        assertEquals("lc2-wpn-ranged", frag.get("worker").getAsString());
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "100% EN/IT key parity required");
        assertTrue(langEn.size() >= 25, "Expected >= 25 lang keys (5 items + 5 entities + 15 tooltips)");

        for (String wid : RangedWeaponsV3Ids.WEAPON_IDS) {
            assertTrue(langEn.has("item.latexcraft." + wid));
            assertTrue(langEn.has("tooltip.latexcraft." + wid + ".lore"));
            assertTrue(langEn.has("tooltip.latexcraft." + wid + ".ability"));
            assertTrue(langEn.has("tooltip.latexcraft." + wid + ".passive"));
        }
        for (String eid : RangedWeaponsV3Ids.PROJECTILE_ENTITY_IDS) {
            assertTrue(langEn.has("entity.latexcraft." + eid));
        }

        boolean mentionsLatticeInItalian = false;
        for (String key : langEn.keySet()) {
            String enVal = langEn.get(key).getAsString();
            String itVal = langIt.get(key).getAsString();
            assertFalse(enVal.isBlank() || itVal.isBlank(), "Blank lang value for " + key);
            assertNotEquals(enVal, itVal, "EN and IT strings must not be identical for " + key);
            assertFalse(itVal.toLowerCase().contains("latex"),
                    "Italian localization must use 'Lattice', never 'Latex': " + key + " -> " + itVal);
            if (itVal.toLowerCase().contains("lattice")) {
                mentionsLatticeInItalian = true;
            }
            assertFalse(enVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in EN " + key);
            assertFalse(itVal.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"), "Unescaped % in IT " + key);
        }
        assertTrue(mentionsLatticeInItalian, "Italian translations must use 'Lattice'");

        // Dedicated-server side safety: zero client imports/refs in common package
        Path commonDir = moduleRoot.resolve("src/main/java/com/latexcraft/v3/weapon/ranged");
        try (Stream<Path> walk = Files.list(commonDir)) {
            List<Path> commonFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).toList();
            assertTrue(commonFiles.size() >= 14, "Expected all common ranged weapon classes, found " + commonFiles.size());
            for (Path src : commonFiles) {
                assertNoBom(src);
                String code = Files.readString(src, StandardCharsets.UTF_8);
                assertFalse(code.contains("net.minecraft.client"), "Client import in common file: " + src.getFileName());
                assertFalse(code.contains("com.mojang.blaze3d"), "Blaze3D import in common file: " + src.getFileName());
                assertFalse(code.contains("weapon.ranged.client"), "Client package ref in common file: " + src.getFileName());
            }
        }

        // Verify all 5 projectile renderers + client bootstrap live strictly inside .client
        Path clientDir = commonDir.resolve("client");
        for (String clientFile : List.of(
                "ModRangedWeaponsV3Client.java",
                "RangedProjectileGeometry.java",
                "RailHarpoonProjectileRenderer.java",
                "PressurizedBoltProjectileRenderer.java",
                "TendrilGrappleProjectileRenderer.java",
                "MoltenCoreGlobProjectileRenderer.java",
                "AbyssalBiolumTridentRenderer.java"
        )) {
            Path p = clientDir.resolve(clientFile);
            assertTrue(Files.isRegularFile(p), "Missing client renderer file: " + clientFile);
            assertNoBom(p);
        }
    }

    private static void assertIngredientExists(String ing, String recipeFile) {
        if (ing.startsWith("latexcraft:")) {
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe " + recipeFile + " references missing latexcraft item: " + ing);
        } else {
            assertTrue(ing.startsWith("minecraft:"), "Unexpected ingredient namespace in " + recipeFile + ": " + ing);
        }
    }

    private static void assertModifier(
            ItemAttributeModifiers attrs,
            net.minecraft.core.Holder<net.minecraft.world.entity.ai.attributes.Attribute> target,
            double expected
    ) {
        double found = Double.NaN;
        for (ItemAttributeModifiers.Entry entry : attrs.modifiers()) {
            assertEquals(EquipmentSlotGroup.MAINHAND, entry.slot());
            assertEquals(AttributeModifier.Operation.ADD_VALUE, entry.modifier().operation());
            if (entry.attribute().equals(target)) {
                found = entry.modifier().amount();
            }
        }
        assertEquals(expected, found, 1.0E-5, "Unexpected attribute modifier for " + target);
    }

    private static JsonObject parseJson(Path path) throws IOException {
        return JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static double[] readVec3(JsonArray arr) {
        assertEquals(3, arr.size());
        return new double[]{arr.get(0).getAsDouble(), arr.get(1).getAsDouble(), arr.get(2).getAsDouble()};
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }
}
