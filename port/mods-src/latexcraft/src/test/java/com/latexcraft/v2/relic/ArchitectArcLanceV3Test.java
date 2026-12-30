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
 * Standalone Track G (v1.0.61) verification suite for Signature Boss Weapon 3:
 * {@code latexcraft:architect_arc_lance} ({@link ArchitectArcLanceItem},
 * {@link ArchitectArcLanceMath}, {@link ModRelicLanceV3}).
 */
class ArchitectArcLanceV3Test {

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
    void weaponStatsPiercing14BlockCorridorAndKnockbackMathAreExactAndNanSafe() {
        // Canonical v1.0.61 Track G balance specification
        assertEquals("architect_arc_lance", ArchitectArcLanceMath.ITEM_ID);
        assertEquals(10.0F, ArchitectArcLanceMath.ATTACK_DAMAGE_TOTAL, 1.0e-5F);
        assertEquals(9.0F, ArchitectArcLanceMath.ATTACK_DAMAGE_MODIFIER, 1.0e-5F);
        assertEquals(1.5F, ArchitectArcLanceMath.ATTACK_SPEED_TOTAL, 1.0e-5F);
        assertEquals(-2.5F, ArchitectArcLanceMath.ATTACK_SPEED_MODIFIER, 1.0e-5F);
        assertEquals(1400, ArchitectArcLanceMath.DURABILITY);
        assertEquals(90, ArchitectArcLanceMath.BEAM_COOLDOWN_TICKS);
        assertEquals(4.5, ArchitectArcLanceMath.BEAM_COOLDOWN_SECONDS, 1.0e-6);
        assertEquals(14.0, ArchitectArcLanceMath.BEAM_RANGE, 1.0e-6);

        // Multi-hostile piercing along a full 14-block 3D corridor (+X direction)
        for (double dist : List.of(1.5, 4.0, 8.5, 12.0, 14.0)) {
            assertTrue(
                    ArchitectArcLanceMath.isTargetInBeamCorridor(dist, 0.2, -0.4, 1.0, 0.0, 0.0, 14.0, 0.35),
                    "Expected piercing beam hit at dist=" + dist
            );
        }
        // Angled 3D beam hit along diagonal (1, 0.5, 1)
        assertTrue(ArchitectArcLanceMath.isTargetInBeamCorridor(6.0, 3.0, 6.0, 1.0, 0.5, 1.0, 14.0, 0.4));

        // Reject targets behind player, outside corridor radius, past wall clip, or past 14 blocks
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(-2.0, 0.0, 0.0, 1.0, 0.0, 0.0, 14.0, 0.35));
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(7.0, 0.0, 3.5, 1.0, 0.0, 0.0, 14.0, 0.35));
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(10.0, 0.0, 0.0, 1.0, 0.0, 0.0, 6.5, 0.35));
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(16.0, 0.0, 0.0, 1.0, 0.0, 0.0, 14.0, 0.35));

        // NaN / Infinity / zero-direction guards
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(Double.NaN, 0.0, 0.0, 1.0, 0.0, 0.0, 14.0, 0.3));
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(5.0, 0.0, 0.0, 0.0, 0.0, 0.0, 14.0, 0.3));
        assertFalse(ArchitectArcLanceMath.isTargetInBeamCorridor(5.0, 0.0, 0.0, Double.POSITIVE_INFINITY, 0.0, 0.0, 14.0, 0.3));

        // Knockback along beam vector scales with knockback resistance and stays finite
        ArchitectArcLanceMath.Vec3d fullKb = ArchitectArcLanceMath.computeBeamKnockback(1.0, 0.0, 0.0);
        ArchitectArcLanceMath.Vec3d bossKb = ArchitectArcLanceMath.computeBeamKnockback(1.0, 0.0, 0.90);
        assertTrue(fullKb.isFinite() && bossKb.isFinite());
        assertEquals(ArchitectArcLanceMath.BEAM_KNOCKBACK_HORIZONTAL, fullKb.x(), 1.0e-6);
        assertTrue(fullKb.horizontalLength() > bossKb.horizontalLength() && bossKb.horizontalLength() > 0.2);
        assertEquals(ArchitectArcLanceMath.Vec3d.ZERO, ArchitectArcLanceMath.computeBeamKnockback(Double.NaN, 1.0, 0.0));

        // TPS-safe trail particle step cap
        assertEquals(ArchitectArcLanceMath.BEAM_MAX_PARTICLE_STEPS, ArchitectArcLanceMath.computeTrailSampleCount(14.0));
        assertEquals(1, ArchitectArcLanceMath.computeTrailSampleCount(Double.NaN));
    }

    @Test
    void itemAttributesAndStandaloneDeferredRegisterContractAreValid() {
        ItemAttributeModifiers attrs = ArchitectArcLanceItem.createAttributes();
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
        assertEquals(9.0, dmgMod, 1.0e-5, "Total attack damage must be 1.0 base + 9.0 = 10.0");
        assertEquals(-2.5, spdMod, 1.0e-5, "Total attack speed must be 4.0 base - 2.5 = 1.5");
        assertEquals(0.5, reachMod, 1.0e-5, "Lance reach bonus must be +0.5");

        // Verify standalone DeferredRegister wiring produces exact latexcraft:architect_arc_lance ID
        DeferredRegister.Items testRegister = DeferredRegister.createItems("latexcraft");
        DeferredItem<ArchitectArcLanceItem> holder = ModRelicLanceV3.register(testRegister);
        assertNotNull(holder);
        assertEquals(ModRelicLanceV3.ARCHITECT_ARC_LANCE_KEY, holder.getId());
        assertEquals(holder, ModRelicLanceV3.getRegistered());
    }

    @Test
    void sculpted3DModelHas8DisplaySlotsZeroZFightingAndCrisp32x32Texture() throws IOException {
        // 1. MC 26.4 client item definition
        Path itemDefPath = assetsRoot.resolve("items/architect_arc_lance.json");
        assertTrue(Files.isRegularFile(itemDefPath), "Missing MC 26.4 item def: " + itemDefPath);
        assertNoBom(itemDefPath);
        JsonObject itemDef = JsonParser.parseString(Files.readString(itemDefPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject modelRef = itemDef.getAsJsonObject("model");
        assertEquals("minecraft:model", modelRef.get("type").getAsString());
        assertEquals("latexcraft:item/architect_arc_lance", modelRef.get("model").getAsString());

        // 2. Sculpted 3D multi-element item model
        Path modelPath = assetsRoot.resolve("models/item/architect_arc_lance.json");
        assertTrue(Files.isRegularFile(modelPath), "Missing 3D item model: " + modelPath);
        assertNoBom(modelPath);
        JsonObject model = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8)).getAsJsonObject();

        // All 8 calibrated display slots
        JsonObject display = model.getAsJsonObject("display");
        assertNotNull(display, "Missing display block in architect_arc_lance.json");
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
        assertTrue(elements.size() >= 20, "Expected rich sculpted 3D multi-element lance (>=20 boxes), got " + elements.size());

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
            assertEquals(6, faces.size(), "Element[" + i + "] should define all 6 faces");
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

        // Strict zero Z-fighting & zero interior-overlap check across all axis-aligned boxes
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
                        "Interior overlap detected between box " + i + " and box " + j);
                for (int axis = 0; axis < 3; axis++) {
                    int o1 = (axis + 1) % 3;
                    int o2 = (axis + 2) % 3;
                    if (ov[o1] > 1.0e-4 && ov[o2] > 1.0e-4) {
                        assertTrue(Math.abs(af[axis] - bf[axis]) >= 0.02,
                                "Coplanar/near Z-fighting on min face axis=" + axis + " between " + i + " & " + j);
                        assertTrue(Math.abs(at[axis] - bt[axis]) >= 0.02,
                                "Coplanar/near Z-fighting on max face axis=" + axis + " between " + i + " & " + j);
                    }
                }
            }
        }

        // 3. Crisp 32x32 PNG texture (opaque, rich palette, Bliss-calibrated maxRGB <= 235)
        Path texPath = assetsRoot.resolve("textures/item/architect_arc_lance.png");
        assertTrue(Files.isRegularFile(texPath), "Missing 32x32 item texture: " + texPath);
        BufferedImage img = ImageIO.read(texPath.toFile());
        assertNotNull(img);
        assertEquals(32, img.getWidth());
        assertEquals(32, img.getHeight());
        int opaqueCount = 0;
        int maxRgb = 0;
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                if (a == 255) {
                    opaqueCount++;
                }
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
            }
        }
        assertEquals(32 * 32, opaqueCount, "3D material atlas texture should be 100% opaque to avoid seam fringes");
        assertTrue(maxRgb <= 235, "Bliss bloom safety violated: maxRGB=" + maxRgb);
    }

    @Test
    void recipeUsesArchitectPrimeCoreAndLangFragmentHasFullEnItParity() throws IOException {
        // 1. MC 26.4 crafting recipe
        Path recipePath = dataRoot.resolve("recipe/architect_arc_lance.json");
        assertTrue(Files.isRegularFile(recipePath), "Missing recipe: " + recipePath);
        assertNoBom(recipePath);
        JsonObject recipe = JsonParser.parseString(Files.readString(recipePath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals("minecraft:crafting_shaped", recipe.get("type").getAsString());
        assertEquals("latexcraft:architect_arc_lance", recipe.getAsJsonObject("result").get("id").getAsString());

        JsonObject keyObj = recipe.getAsJsonObject("key");
        boolean usesPrimeCore = false;
        for (Map.Entry<String, JsonElement> e : keyObj.entrySet()) {
            String ing = e.getValue().getAsString();
            if ("latexcraft:architect_prime_core".equals(ing)) {
                usesPrimeCore = true;
            }
            assertTrue(ing.startsWith("latexcraft:"), "Expected latexcraft ingredient, got " + ing);
            String stem = ing.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                    "Recipe ingredient missing item definition: " + ing);
        }
        assertTrue(usesPrimeCore, "Recipe must require latexcraft:architect_prime_core");

        // 2. EN/IT localization fragment
        Path langFragPath = testResourcesRoot.resolve("_fragments/_v61_lance_lang.json");
        assertTrue(Files.isRegularFile(langFragPath), "Missing lang fragment: " + langFragPath);
        assertNoBom(langFragPath);
        JsonObject lang = JsonParser.parseString(Files.readString(langFragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject en = lang.getAsJsonObject("en_us");
        JsonObject it = lang.getAsJsonObject("it_it");
        assertNotNull(en);
        assertNotNull(it);
        assertEquals(en.keySet(), it.keySet(), "100% EN/IT key parity required in _v61_lance_lang.json");

        for (String reqKey : List.of(
                "item.latexcraft.architect_arc_lance",
                "tooltip.latexcraft.architect_arc_lance.lore",
                "tooltip.latexcraft.architect_arc_lance.ability",
                "tooltip.latexcraft.architect_arc_lance.passive"
        )) {
            assertTrue(en.has(reqKey) && !en.get(reqKey).getAsString().isBlank(), "Missing EN key: " + reqKey);
            assertTrue(it.has(reqKey) && !it.get(reqKey).getAsString().isBlank(), "Missing IT key: " + reqKey);
        }

        // Verify zero unescaped % placeholders and zero stray client imports in our relic package
        for (JsonObject locale : List.of(en, it)) {
            for (Map.Entry<String, JsonElement> e : locale.entrySet()) {
                String val = e.getValue().getAsString();
                assertFalse(val.matches(".*(?<!%)%(?!%|s|d|\\d+\\$[sd]).*"),
                        "Unescaped '%' in lang key " + e.getKey() + ": " + val);
            }
        }
        Path relicDir = moduleRoot.resolve("src/main/java/com/latexcraft/v2/relic");
        for (String fileName : List.of("ArchitectArcLanceMath.java", "ArchitectArcLanceItem.java", "ModRelicLanceV3.java")) {
            String src = Files.readString(relicDir.resolve(fileName), StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client"), "Forbidden client import in " + fileName);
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
