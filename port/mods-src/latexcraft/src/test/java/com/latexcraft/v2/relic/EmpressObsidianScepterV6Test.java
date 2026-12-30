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
 * Standalone Wave v1.0.64 verification suite for Boss 5 Signature Weapon:
 * {@code latexcraft:empress_obsidian_scepter} ("Sovereign's Obsidian Scepter").
 */
class EmpressObsidianScepterV6Test {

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
    void combatStatsFiveTendrilCrownNovaAndVioletShardWaveMathAreExactAndNanSafe() {
        assertEquals("empress_obsidian_scepter", EmpressObsidianScepterMath.ITEM_ID);
        assertEquals("empress_obsidian_diadem", EmpressObsidianScepterMath.SOURCE_TROPHY_ID);
        assertEquals(11.5F, EmpressObsidianScepterMath.ATTACK_DAMAGE_TOTAL, 1.0e-5F);
        assertEquals(10.5F, EmpressObsidianScepterMath.ATTACK_DAMAGE_MODIFIER, 1.0e-5F);
        assertEquals(1.5F, EmpressObsidianScepterMath.ATTACK_SPEED_TOTAL, 1.0e-5F);
        assertEquals(-2.5F, EmpressObsidianScepterMath.ATTACK_SPEED_MODIFIER, 1.0e-5F);
        assertEquals(1.0, EmpressObsidianScepterMath.REACH_BONUS, 1.0e-6);
        assertEquals(1650, EmpressObsidianScepterMath.DURABILITY);
        assertEquals(90, EmpressObsidianScepterMath.NOVA_COOLDOWN_TICKS);
        assertEquals(5, EmpressObsidianScepterMath.TENDRIL_COUNT);
        assertEquals(5, EmpressObsidianScepterMath.SHARD_WAVE_LANES);

        // Inner 5.5m radial crown nova deals peak damage in all directions (including behind player)
        float centerDmg = EmpressObsidianScepterMath.computeCrownNovaDamage(1.0, 0.0, 0.0, 0.0, 0.0, 1.0);
        float rearInnerDmg = EmpressObsidianScepterMath.computeCrownNovaDamage(0.0, 0.0, -4.0, 0.0, 0.0, 1.0);
        assertTrue(centerDmg > rearInnerDmg && rearInnerDmg >= EmpressObsidianScepterMath.NOVA_INNER_RIM_DAMAGE);

        // Outer 8.5m radial crown ring still hits behind player, while 10.5m behind misses
        float rearOuterDmg = EmpressObsidianScepterMath.computeCrownNovaDamage(0.0, 0.0, -7.5, 0.0, 0.0, 1.0);
        assertTrue(rearOuterDmg >= EmpressObsidianScepterMath.NOVA_OUTER_RIM_DAMAGE);
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(0.0, 0.0, -10.5, 0.0, 0.0, 1.0));

        // Forward Violet Shard Wave cone reaches out to 11.5m along look vector (+Z), misses far off-axis
        float fwdWaveDmg = EmpressObsidianScepterMath.computeCrownNovaDamage(1.5, 0.2, 10.5, 0.0, 0.0, 1.0);
        assertTrue(fwdWaveDmg >= EmpressObsidianScepterMath.SHARD_WAVE_FAR_DAMAGE,
                "Expected forward Violet Shard Wave hit at 10.6m, got " + fwdWaveDmg);
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(9.5, 0.0, 2.0, 0.0, 0.0, 1.0));

        // Vertical ceiling & beyond-range rejection + NaN / Inf guards
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(2.0, 6.0, 0.0, 1.0, 0.0, 0.0));
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(12.5, 0.0, 0.0, 1.0, 0.0, 0.0));
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(Double.NaN, 0.0, 1.0, 0.0, 0.0, 1.0));
        assertEquals(0.0F, EmpressObsidianScepterMath.computeCrownNovaDamage(2.0, Double.POSITIVE_INFINITY, 0.0, 1.0, 0.0, 0.0));

        // Radial knockback scales with knockback resistance and distance, zero-NaN
        double kbMob = EmpressObsidianScepterMath.computeKnockbackHorizontalMagnitude(2.0, 0.0);
        double kbBoss = EmpressObsidianScepterMath.computeKnockbackHorizontalMagnitude(2.0, 0.90);
        assertTrue(kbMob > kbBoss && kbBoss > 0.20);
        assertEquals(0.0, EmpressObsidianScepterMath.computeKnockbackHorizontalMagnitude(Double.NaN, 0.0));
        assertTrue(EmpressObsidianScepterMath.computeKnockbackVertical(0.0)
                > EmpressObsidianScepterMath.computeKnockbackVertical(0.90));

        // Verify 5 distinct symmetric tendril arms & 5 distinct forward violet shard fan lanes
        for (int arm = 0; arm < EmpressObsidianScepterMath.TENDRIL_COUNT; arm++) {
            double tx = EmpressObsidianScepterMath.sampleTendrilX(0.0, arm, 1.0, 0.0);
            double ty = EmpressObsidianScepterMath.sampleTendrilY(0.0, 0.5);
            double tz = EmpressObsidianScepterMath.sampleTendrilZ(0.0, arm, 1.0, 0.0);
            assertTrue(Double.isFinite(tx) && Double.isFinite(ty) && Double.isFinite(tz));
            assertEquals(EmpressObsidianScepterMath.NOVA_OUTER_RADIUS, Math.hypot(tx, tz), 1.0e-5);
            assertTrue(ty > 1.5, "Tendril crown arch should lift cleanly at midpoint");
        }
        for (int lane = 0; lane < EmpressObsidianScepterMath.SHARD_WAVE_LANES; lane++) {
            double sx = EmpressObsidianScepterMath.sampleShardWaveX(0.0, 0.0, 1.0, lane, 1.0);
            double sz = EmpressObsidianScepterMath.sampleShardWaveZ(0.0, 0.0, 1.0, lane, 1.0);
            assertEquals(EmpressObsidianScepterMath.SHARD_WAVE_RANGE, Math.hypot(sx, sz), 1.0e-5);
        }
    }

    @Test
    void itemAttributesAndStandaloneDeferredRegisterContractAreValid() {
        ItemAttributeModifiers attrs = EmpressObsidianScepterItem.createAttributes();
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
        assertEquals(10.5, dmgMod, 1.0e-5, "Total attack damage must be 1.0 base + 10.5 = 11.5");
        assertEquals(-2.5, spdMod, 1.0e-5, "Total attack speed must be 4.0 base - 2.5 = 1.5");
        assertEquals(1.0, reachMod, 1.0e-5, "Royal scepter reach bonus must be +1.0");

        // Verify standalone DeferredRegister hook produces exact latexcraft:empress_obsidian_scepter ID
        DeferredRegister.Items testRegister = DeferredRegister.createItems("latexcraft");
        DeferredItem<EmpressObsidianScepterItem> holder = ModRelicScepterV6.register(testRegister);
        assertNotNull(holder);
        assertEquals(ModRelicScepterV6.EMPRESS_OBSIDIAN_SCEPTER_KEY, holder.getId());
        assertEquals(holder, ModRelicScepterV6.getRegistered());
    }

    @Test
    void sculpted3DModelAndStudioLabPbr13TexturesPassZeroZFightingAndBlissSafety() throws IOException {
        // 1. MC 26.4 client item definition
        Path itemDefPath = assetsRoot.resolve("items/empress_obsidian_scepter.json");
        assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject modelRef = itemDef.getAsJsonObject("model");
        assertEquals("minecraft:model", modelRef.get("type").getAsString());
        assertEquals("latexcraft:item/empress_obsidian_scepter", modelRef.get("model").getAsString());

        // 2. Sculpted 3D multi-element item model
        Path modelPath = assetsRoot.resolve("models/item/empress_obsidian_scepter.json");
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
        assertTrue(elements.size() >= 30, "Expected rich sculpted 3D scepter (>=30 boxes), got " + elements.size());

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

        // 3. Studio LabPBR 1.3 64x64 Texture Set (diffuse + _n + _s)
        Path diffPath = assetsRoot.resolve("textures/item/empress_obsidian_scepter.png");
        Path normPath = assetsRoot.resolve("textures/item/empress_obsidian_scepter_n.png");
        Path specPath = assetsRoot.resolve("textures/item/empress_obsidian_scepter_s.png");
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
                assertEquals(255, da, "3D material atlas must be 100% opaque to avoid transparent emissive/seam leaks");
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
        assertTrue(emissivePixels >= 500, "Expected luminous crystal/rune LabPBR emissive texels");
        assertTrue(metallicPixels >= 500, "Expected metallic rose-gold LabPBR texels");
    }

    @Test
    void recipeLangFragmentDedicatedServerSafetyAndZeroGcAuditPass() throws IOException {
        // 1. MC 26.4 crafting recipe uses empress_obsidian_diadem + real existing dimension mats
        Path recipePath = dataRoot.resolve("recipe/v64_empress_obsidian_scepter.json");
        assertTrue(Files.isRegularFile(recipePath), "Missing recipe: " + recipePath);
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:empress_obsidian_scepter", recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject keyObj = recipe.getAsJsonObject("key");
        boolean usesEmpressDiadem = false;
        for (Map.Entry<String, JsonElement> e : keyObj.entrySet()) {
            String ing = e.getValue().getAsString();
            if ("latexcraft:empress_obsidian_diadem".equals(ing)) {
                usesEmpressDiadem = true;
            }
            assertTrue(ing.startsWith("latexcraft:"), "Expected latexcraft ingredient, got " + ing);
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe ingredient missing item definition: " + ing);
        }
        assertTrue(usesEmpressDiadem, "Recipe must require latexcraft:empress_obsidian_diadem");

        // 2. Conflict-free EN/IT lang fragment in src/test/resources/_fragments/
        Path langFragPath = testResourcesRoot.resolve("_fragments/_v64_scepter_lang.json");
        assertTrue(Files.isRegularFile(langFragPath), "Missing lang fragment: " + langFragPath);
        assertNoBom(langFragPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langFragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required in _v64_scepter_lang.json");

        for (String reqKey : List.of(
                "item.latexcraft.empress_obsidian_scepter",
                "tooltip.latexcraft.empress_obsidian_scepter.lore",
                "tooltip.latexcraft.empress_obsidian_scepter.ability",
                "tooltip.latexcraft.empress_obsidian_scepter.passive"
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

        // 3. Dedicated-server safety & zero-GC source audit on all 3 new Java files
        Path relicDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String fileName : List.of(
                "EmpressObsidianScepterMath.java",
                "EmpressObsidianScepterItem.java",
                "ModRelicScepterV6.java"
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
