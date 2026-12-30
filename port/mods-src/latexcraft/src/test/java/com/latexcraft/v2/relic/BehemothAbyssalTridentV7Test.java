package com.latexcraft.v2.relic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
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
import java.util.List;
import java.util.Map;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.65 verification suite for Boss 7 Signature Weapon:
 * {@code latexcraft:behemoth_abyssal_trident} ("Trench Behemoth's Abyssal Trident").
 */
class BehemothAbyssalTridentV7Test {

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

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path testResourcesRoot;

    @BeforeAll
    static void locateModuleDirectories() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        moduleRoot = candidate;
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
        testResourcesRoot = candidate.resolve("src/test/resources");
    }

    @Test
    void combatStatsHadalSonarConeWhirlpoolPullAndAquaticBonusAreExactAndNanSafe() {
        assertEquals("behemoth_abyssal_trident", BehemothAbyssalTridentMath.ITEM_ID);
        assertEquals("behemoth_abyssal_fang", BehemothAbyssalTridentMath.SOURCE_TROPHY_ID);
        assertEquals(12.0F, BehemothAbyssalTridentMath.ATTACK_DAMAGE_TOTAL, 1.0e-5F);
        assertEquals(11.0F, BehemothAbyssalTridentMath.ATTACK_DAMAGE_MODIFIER, 1.0e-5F);
        assertEquals(1.4F, BehemothAbyssalTridentMath.ATTACK_SPEED_TOTAL, 1.0e-5F);
        assertEquals(-2.6F, BehemothAbyssalTridentMath.ATTACK_SPEED_MODIFIER, 1.0e-5F);
        assertEquals(1.25, BehemothAbyssalTridentMath.REACH_BONUS, 1.0e-6);
        assertEquals(1750, BehemothAbyssalTridentMath.DURABILITY);
        assertEquals(90, BehemothAbyssalTridentMath.SURGE_COOLDOWN_TICKS);

        // 360-degree Whirlpool undertow hits enemies behind the player up to 8.5m, misses at 10.5m behind
        float rearCoreDmg = BehemothAbyssalTridentMath.computeSurgeDamage(0.0, 0.0, -4.0, 0.0, 0.0, 1.0, false);
        float rearRimDmg = BehemothAbyssalTridentMath.computeSurgeDamage(0.0, 0.0, -7.8, 0.0, 0.0, 1.0, false);
        assertEquals(BehemothAbyssalTridentMath.WHIRLPOOL_CORE_DAMAGE, rearCoreDmg, 1.0e-5F);
        assertTrue(rearRimDmg >= BehemothAbyssalTridentMath.WHIRLPOOL_RIM_DAMAGE && rearRimDmg < rearCoreDmg);
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(0.0, 0.0, -10.5, 0.0, 0.0, 1.0, false));

        // Forward Hydro-Sonic Cone reaches 13m along look (+Z), misses far off-axis, scales +20% submerged
        float dryConeDmg = BehemothAbyssalTridentMath.computeSurgeDamage(1.5, 0.0, 11.5, 0.0, 0.0, 1.0, false);
        float wetConeDmg = BehemothAbyssalTridentMath.computeSurgeDamage(1.5, 0.0, 11.5, 0.0, 0.0, 1.0, true);
        assertTrue(dryConeDmg >= BehemothAbyssalTridentMath.SONAR_FAR_DAMAGE);
        assertEquals(dryConeDmg * BehemothAbyssalTridentMath.AQUATIC_EMPOWERED_MULTIPLIER, wetConeDmg, 1.0e-4F);
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(10.0, 0.0, 2.0, 0.0, 0.0, 1.0, true));

        // Vertical ceiling, past-max range, and NaN / Infinity rejection
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(2.0, 6.0, 0.0, 1.0, 0.0, 0.0, false));
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(14.0, 0.0, 0.0, 1.0, 0.0, 0.0, false));
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(Double.NaN, 0.0, 2.0, 0.0, 0.0, 1.0, false));
        assertEquals(0.0F, BehemothAbyssalTridentMath.computeSurgeDamage(2.0, Double.POSITIVE_INFINITY, 0.0, 1.0, 0.0, 0.0, true));

        // Whirlpool pull vector draws target at (+6, 0) inward (-X) with tangential swirl (+Z), damped by KB resist
        double pullX = BehemothAbyssalTridentMath.computeWhirlpoolPullX(6.0, 0.0, 0.0);
        double pullZ = BehemothAbyssalTridentMath.computeWhirlpoolPullZ(6.0, 0.0, 0.0);
        double bossPullX = BehemothAbyssalTridentMath.computeWhirlpoolPullX(6.0, 0.0, 0.90);
        assertTrue(pullX < -0.4, "Expected strong inward pull along -X, got " + pullX);
        assertTrue(pullZ > 0.15, "Expected tangential swirl along +Z, got " + pullZ);
        assertTrue(Math.abs(pullX) > Math.abs(bossPullX) && Math.abs(bossPullX) > 0.15);
        assertEquals(0.0, BehemothAbyssalTridentMath.computeWhirlpoolPullX(Double.NaN, 0.0, 0.0));
        assertTrue(BehemothAbyssalTridentMath.computeWhirlpoolLift(0.0)
                > BehemothAbyssalTridentMath.computeWhirlpoolLift(0.90));

        // Aquatic buff extension when submerged
        assertTrue(BehemothAbyssalTridentMath.computeAquaticBuffTicks(true)
                > BehemothAbyssalTridentMath.computeAquaticBuffTicks(false));
        assertTrue(BehemothAbyssalTridentMath.computeSpeedBurstTicks(true)
                > BehemothAbyssalTridentMath.computeSpeedBurstTicks(false));

        // Verify 3-arm whirlpool spiral and 4 expanding sonar rings stay finite & monotonic
        for (int arm = 0; arm < BehemothAbyssalTridentMath.WHIRLPOOL_ARMS; arm++) {
            double outerR = Math.hypot(
                    BehemothAbyssalTridentMath.sampleWhirlpoolX(0.0, arm, 0.0, 0.0),
                    BehemothAbyssalTridentMath.sampleWhirlpoolZ(0.0, arm, 0.0, 0.0)
            );
            double innerR = Math.hypot(
                    BehemothAbyssalTridentMath.sampleWhirlpoolX(0.0, arm, 1.0, 0.0),
                    BehemothAbyssalTridentMath.sampleWhirlpoolZ(0.0, arm, 1.0, 0.0)
            );
            assertEquals(BehemothAbyssalTridentMath.WHIRLPOOL_RADIUS, outerR, 1.0e-5);
            assertTrue(innerR < outerR && innerR >= 0.99);
        }
        for (int r = 1; r < BehemothAbyssalTridentMath.SONAR_RING_COUNT; r++) {
            assertTrue(BehemothAbyssalTridentMath.computeSonarRingRadius(r)
                    > BehemothAbyssalTridentMath.computeSonarRingRadius(r - 1));
            assertTrue(BehemothAbyssalTridentMath.computeSonarRingDistance(r)
                    > BehemothAbyssalTridentMath.computeSonarRingDistance(r - 1));
        }
    }

    @Test
    void itemAttributesAndStandaloneDeferredRegisterContractAreValid() {
        ItemAttributeModifiers attrs = BehemothAbyssalTridentItem.createAttributes();
        double dmgMod = Double.NaN;
        double spdMod = Double.NaN;
        double reachMod = Double.NaN;

        for (ItemAttributeModifiers.Entry entry : attrs.modifiers()) {
            assertEquals(EquipmentSlotGroup.MAINHAND, entry.slot());
            assertEquals(AttributeModifier.Operation.ADD_VALUE, entry.modifier().operation());
            if (entry.attribute().equals(Attributes.ATTACK_DAMAGE)) {
                dmgMod = entry.modifier().amount();
            } else if (entry.attribute().equals(Attributes.ATTACK_SPEED)) {
                spdMod = entry.modifier().amount();
            } else if (entry.attribute().equals(Attributes.ENTITY_INTERACTION_RANGE)) {
                reachMod = entry.modifier().amount();
            }
        }
        assertEquals(11.0, dmgMod, 1.0e-5, "Total attack damage must be 1.0 base + 11.0 = 12.0");
        assertEquals(-2.6, spdMod, 1.0e-5, "Total attack speed must be 4.0 base - 2.6 = 1.4");
        assertEquals(1.25, reachMod, 1.0e-5, "Abyssal harpoon-trident reach bonus must be +1.25");

        DeferredRegister.Items testRegister = DeferredRegister.createItems("latexcraft");
        DeferredItem<BehemothAbyssalTridentItem> holder = ModRelicTridentV7.register(testRegister);
        assertNotNull(holder);
        assertEquals(ModRelicTridentV7.BEHEMOTH_ABYSSAL_TRIDENT_KEY, holder.getId());
        assertEquals(holder, ModRelicTridentV7.getRegistered());
    }

    @Test
    void sculpted3DModelAndStudioLabPbr13TexturesPassZeroZFightingAndBlissSafety() throws IOException {
        Path itemDefPath = assetsRoot.resolve("items/behemoth_abyssal_trident.json");
        assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject modelRef = itemDef.getAsJsonObject("model");
        assertEquals("minecraft:model", modelRef.get("type").getAsString());
        assertEquals("latexcraft:item/behemoth_abyssal_trident", modelRef.get("model").getAsString());

        Path modelPath = assetsRoot.resolve("models/item/behemoth_abyssal_trident.json");
        assertTrue(Files.isRegularFile(modelPath), "Missing 3D item model: " + modelPath);
        assertNoBom(modelPath);
        JsonObject model = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8)).getAsJsonObject();

        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, "Missing display block");
        assertEquals(REQUIRED_8_DISPLAY_SLOTS, display.keySet(), "Model must define all 8 display slots");
        for (String slot : REQUIRED_8_DISPLAY_SLOTS) {
            JsonObject tf = display.getAsJsonObject(slot);
            for (String vecKey : List.of("rotation", "translation", "scale")) {
                JsonArray vec = tf.getAsJsonArray(vecKey);
                assertEquals(3, vec.size(), "Display " + slot + "." + vecKey + " must have 3 components");
                for (JsonElement v : vec) {
                    assertTrue(Double.isFinite(v.getAsDouble()), "Non-finite display value in " + slot);
                }
            }
        }

        JsonArray elements = model.getAsJsonArray("elements");
        assertNotNull(elements, "Missing sculpted 3D elements array");
        assertTrue(elements.size() >= 30, "Expected rich sculpted 3D trident (>=30 boxes), got " + elements.size());

        List<double[][]> axisAlignedBoxes = new ArrayList<>();
        for (int i = 0; i < elements.size(); i++) {
            JsonObject el = elements.get(i).getAsJsonObject();
            double[] from = readVec3(el.getAsJsonArray("from"));
            double[] to = readVec3(el.getAsJsonArray("to"));
            for (int c = 0; c < 3; c++) {
                assertTrue(from[c] >= -16.0 && from[c] < to[c] && to[c] <= 32.0,
                        "Element[" + i + "] out of MC [-16, 32] bounds");
            }
            if (el.has("rotation")) {
                JsonObject rot = el.getAsJsonObject("rotation");
                assertTrue(VALID_MC_ROTATIONS.contains(rot.get("angle").getAsDouble()),
                        "Invalid MC rotation angle in element[" + i + "]");
                assertTrue(Set.of("x", "y", "z").contains(rot.get("axis").getAsString()),
                        "Invalid rotation axis in element[" + i + "]");
            } else {
                axisAlignedBoxes.add(new double[][]{from, to});
            }
            JsonObject faces = el.getAsJsonObject("faces");
            assertEquals(6, faces.size(), "Element[" + i + "] must define all 6 faces");
            for (Map.Entry<String, JsonElement> fEntry : faces.entrySet()) {
                JsonArray uv = fEntry.getValue().getAsJsonObject().getAsJsonArray("uv");
                assertEquals(4, uv.size());
                double u0 = uv.get(0).getAsDouble();
                double v0 = uv.get(1).getAsDouble();
                double u1 = uv.get(2).getAsDouble();
                double v1 = uv.get(3).getAsDouble();
                assertTrue(u0 >= 0.0 && u0 < u1 && u1 <= 16.0 && v0 >= 0.0 && v0 < v1 && v1 <= 16.0,
                        "Invalid UV rect in element[" + i + "]." + fEntry.getKey());
            }
        }

        // Strict zero interior overlap & zero coplanar Z-fighting across all axis-aligned elements
        for (int i = 0; i < axisAlignedBoxes.size(); i++) {
            double[] af = axisAlignedBoxes.get(i)[0];
            double[] at = axisAlignedBoxes.get(i)[1];
            for (int j = i + 1; j < axisAlignedBoxes.size(); j++) {
                double[] bf = axisAlignedBoxes.get(j)[0];
                double[] bt = axisAlignedBoxes.get(j)[1];
                double[] ov = {
                        Math.min(at[0], bt[0]) - Math.max(af[0], bf[0]),
                        Math.min(at[1], bt[1]) - Math.max(af[1], bf[1]),
                        Math.min(at[2], bt[2]) - Math.max(af[2], bf[2])
                };
                assertFalse(ov[0] > 1.0e-4 && ov[1] > 1.0e-4 && ov[2] > 1.0e-4,
                        "Interior overlap between element " + i + " and " + j);
                for (int axis = 0; axis < 3; axis++) {
                    int o1 = (axis + 1) % 3;
                    int o2 = (axis + 2) % 3;
                    if (ov[o1] > 1.0e-4 && ov[o2] > 1.0e-4) {
                        assertTrue(Math.abs(af[axis] - bf[axis]) >= 0.02,
                                "Coplanar/near Z-fighting min axis=" + axis + " between " + i + " & " + j);
                        assertTrue(Math.abs(at[axis] - bt[axis]) >= 0.02,
                                "Coplanar/near Z-fighting max axis=" + axis + " between " + i + " & " + j);
                    }
                }
            }
        }

        // Studio LabPBR 1.3 64x64 Texture Set (diffuse + _n + _s)
        Path diffPath = assetsRoot.resolve("textures/item/behemoth_abyssal_trident.png");
        Path normPath = assetsRoot.resolve("textures/item/behemoth_abyssal_trident_n.png");
        Path specPath = assetsRoot.resolve("textures/item/behemoth_abyssal_trident_s.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture");
        assertTrue(Files.isRegularFile(normPath), "Missing LabPBR _n normal map");
        assertTrue(Files.isRegularFile(specPath), "Missing LabPBR _s specular map");

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage norm = ImageIO.read(normPath.toFile());
        BufferedImage spec = ImageIO.read(specPath.toFile());
        assertEquals(64, diff.getWidth());
        assertEquals(64, diff.getHeight());
        assertEquals(64, norm.getWidth());
        assertEquals(64, norm.getHeight());
        assertEquals(64, spec.getWidth());
        assertEquals(64, spec.getHeight());

        double sumNR = 0.0, sumNG = 0.0, sumNR2 = 0.0, sumNG2 = 0.0;
        int minNR = 255, maxNR = 0, minNG = 255, maxNG = 0, minNA = 255;
        int maxMetalR = 0, maxDielR = 0, minSA = 255;
        int maxDiffRgb = 0;
        int emissivePixels = 0;
        int metallicPixels = 0;

        for (int y = 0; y < 64; y++) {
            for (int x = 0; x < 64; x++) {
                int dArgb = diff.getRGB(x, y);
                int da = (dArgb >>> 24) & 0xFF;
                int dr = (dArgb >>> 16) & 0xFF;
                int dg = (dArgb >>> 8) & 0xFF;
                int db = dArgb & 0xFF;
                assertEquals(255, da, "3D material atlas must be 100% opaque (0 transparent emissive leaks)");
                maxDiffRgb = Math.max(maxDiffRgb, Math.max(dr, Math.max(dg, db)));

                int nArgb = norm.getRGB(x, y);
                int na = (nArgb >>> 24) & 0xFF;
                int nr = (nArgb >>> 16) & 0xFF;
                int ng = (nArgb >>> 8) & 0xFF;
                sumNR += nr;
                sumNG += ng;
                sumNR2 += (double) nr * nr;
                sumNG2 += (double) ng * ng;
                minNR = Math.min(minNR, nr);
                maxNR = Math.max(maxNR, nr);
                minNG = Math.min(minNG, ng);
                maxNG = Math.max(maxNG, ng);
                minNA = Math.min(minNA, na);

                int sArgb = spec.getRGB(x, y);
                int sa = (sArgb >>> 24) & 0xFF;
                int sr = (sArgb >>> 16) & 0xFF;
                int sg = (sArgb >>> 8) & 0xFF;
                minSA = Math.min(minSA, sa);
                if (da < 255) {
                    assertEquals(255, sa, "LabPBR transparent emissive leak");
                }
                if (sa >= 1 && sa <= 254) {
                    emissivePixels++;
                }
                if (sg >= 230) {
                    metallicPixels++;
                    maxMetalR = Math.max(maxMetalR, sr);
                } else {
                    maxDielR = Math.max(maxDielR, sr);
                }
            }
        }

        double count = 64.0 * 64.0;
        double stdNR = Math.sqrt(Math.max(0.0, sumNR2 / count - (sumNR / count) * (sumNR / count)));
        double stdNG = Math.sqrt(Math.max(0.0, sumNG2 / count - (sumNG / count) * (sumNG / count)));
        assertTrue(stdNR <= 16.0 && stdNG <= 16.0, "Normal map exceeds Studio calmness: std=(" + stdNR + "," + stdNG + ")");
        assertTrue(minNR >= 90 && maxNR <= 166, "Normal R out of [90..166]: [" + minNR + "," + maxNR + "]");
        assertTrue(minNG >= 90 && maxNG <= 166, "Normal G out of [90..166]: [" + minNG + "," + maxNG + "]");
        assertTrue(minNA >= 1 && minSA >= 1, "Invalid LabPBR alpha");
        assertTrue(maxMetalR <= 210, "Metallic smoothness exceeds LabPBR satin cap: " + maxMetalR);
        assertTrue(maxDielR <= 245, "Dielectric smoothness exceeds cap: " + maxDielR);
        assertTrue(maxDiffRgb <= 232, "Diffuse maxRGB exceeds Bliss bloom safety: " + maxDiffRgb);
        assertTrue(emissivePixels >= 500, "Expected luminous bioluminescent LabPBR emissive texels");
        assertTrue(metallicPixels >= 500, "Expected metallic trench-alloy LabPBR texels");
    }

    @Test
    void recipeLangFragmentDedicatedServerSafetyAndZeroGcAuditPass() throws IOException {
        Path recipePath = dataRoot.resolve("recipe/v65_behemoth_abyssal_trident.json");
        assertTrue(Files.isRegularFile(recipePath), "Missing recipe: " + recipePath);
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:behemoth_abyssal_trident", recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject keyObj = recipe.getAsJsonObject("key");
        boolean usesBehemothFang = false;
        for (Map.Entry<String, JsonElement> e : keyObj.entrySet()) {
            String ing = e.getValue().getAsString();
            if ("latexcraft:behemoth_abyssal_fang".equals(ing)) {
                usesBehemothFang = true;
            }
            assertTrue(ing.startsWith("latexcraft:"), "Expected latexcraft ingredient, got " + ing);
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe ingredient missing item definition: " + ing);
        }
        assertTrue(usesBehemothFang, "Recipe must require latexcraft:behemoth_abyssal_fang");

        Path langFragPath = testResourcesRoot.resolve("_fragments/_v65_trident_lang.json");
        assertTrue(Files.isRegularFile(langFragPath), "Missing lang fragment: " + langFragPath);
        assertNoBom(langFragPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langFragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required in _v65_trident_lang.json");

        for (String reqKey : List.of(
                "item.latexcraft.behemoth_abyssal_trident",
                "tooltip.latexcraft.behemoth_abyssal_trident.lore",
                "tooltip.latexcraft.behemoth_abyssal_trident.ability",
                "tooltip.latexcraft.behemoth_abyssal_trident.passive"
        )) {
            assertTrue(en.has(reqKey) && !en.get(reqKey).getAsString().isBlank(), "Missing EN key: " + reqKey);
            assertTrue(it.has(reqKey) && !it.get(reqKey).getAsString().isBlank(), "Missing IT key: " + reqKey);
        }
        for (JsonObject locale : List.of(en, it)) {
            for (Map.Entry<String, JsonElement> e : locale.entrySet()) {
                String val = e.getValue().getAsString();
                assertFalse(val.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"),
                        "Unescaped '%' in lang key " + e.getKey() + ": " + val);
            }
        }

        // Dedicated-server safety & zero-GC source audit on all 3 new Java files
        Path relicDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String fileName : List.of(
                "BehemothAbyssalTridentMath.java",
                "BehemothAbyssalTridentItem.java",
                "ModRelicTridentV7.java"
        )) {
            Path srcPath = relicDir.resolve(fileName);
            assertNoBom(srcPath);
            String src = Files.readString(srcPath, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), "Forbidden client reference in " + fileName);
            assertFalse(src.contains("new Vec3("), "Zero-GC violation: avoid allocating new Vec3 in " + fileName);
        }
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
