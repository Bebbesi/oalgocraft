package com.latexcraft.v2.mob.v3;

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
import com.latexcraft.v2.mob.v3.tentacle.LatexTendrilHorrorEntity;
import com.latexcraft.v2.mob.v3.tentacle.VelvetLasherPolypEntity;
import com.latexcraft.v2.mob.v3.tentacle.client.LatexTendrilHorrorModel;
import com.latexcraft.v2.mob.v3.tentacle.client.LatexTendrilHorrorRenderState;
import com.latexcraft.v2.mob.v3.tentacle.client.VelvetLasherPolypModel;
import com.latexcraft.v2.mob.v3.tentacle.client.VelvetLasherPolypRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track E Batch 1 Tentacled Horrors:
 * {@code latex_tendril_horror} and {@code velvet_lasher_polyp}.
 *
 * <p>Verifies model baking, 18-bone articulated tentacle hierarchies, 200-tick multi-harmonic
 * animation finiteness &amp; phase distinctiveness, hostile NaN/Infinity resilience, crisp 64x64
 * diffuse &amp; Bliss-calibrated emissive textures, MC 26.4 entity loot tables, and entity API
 * contracts.
 */
class TentacleHorrorsV3Test {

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

    @Test
    void latexTendrilHorrorBakesAndAnimatesFinitelyAcross200TicksWithSixThreeSegmentTentacles() {
        assertEquals("latexcraft:latex_tendril_horror", LatexTendrilHorrorModel.LAYER_LOCATION.model().toString());
        assertEquals("main", LatexTendrilHorrorModel.LAYER_LOCATION.layer());

        ModelPart bakedRoot = LatexTendrilHorrorModel.createBodyLayer().bakeRoot();
        LatexTendrilHorrorModel model = new LatexTendrilHorrorModel(bakedRoot);

        // Verify all 6 x 3 = 18 articulated tentacle bones exist and animate distinctly
        for (int i = 0; i < 6; i++) {
            assertNotNull(model.getTentacleBase(i), "Missing tentacle base " + i);
            assertNotNull(model.getTentacleMid(i), "Missing tentacle mid " + i);
            assertNotNull(model.getTentacleTip(i), "Missing tentacle tip " + i);
        }

        // Sweep 200 ticks across idle, stalking, grab wind-up, strike lunge, and death collapse
        float minBaseX = Float.POSITIVE_INFINITY;
        float maxBaseX = Float.NEGATIVE_INFINITY;
        for (int tick = 0; tick <= 200; tick++) {
            LatexTendrilHorrorRenderState state = new LatexTendrilHorrorRenderState();
            state.ageInTicks = tick;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 40 < 20) ? 0.85F : 0.15F;
            state.yRot = -45.0F + (tick % 90);
            state.xRot = -20.0F + (tick % 40);
            state.grabProgress = (tick >= 60 && tick < 90) ? ((tick - 60) / 30.0F) : 0.0F;
            state.strikeProgress = (tick >= 90 && tick < 110) ? ((tick - 90) / 20.0F) : 0.0F;
            state.grabbing = state.grabProgress > 0.0F || state.strikeProgress > 0.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite("LatexTendrilHorror(tick=" + tick + ")", model.allParts());

            if (tick < 60) {
                float bx = model.getTentacleBase(0).xRot;
                minBaseX = Math.min(minBaseX, bx);
                maxBaseX = Math.max(maxBaseX, bx);
            }
        }
        assertTrue(maxBaseX - minBaseX > 0.25F, "Tentacle multi-harmonic wave amplitude too small");

        // Distinct grab-telegraph vs strike-constriction pose check
        LatexTendrilHorrorRenderState grabState = new LatexTendrilHorrorRenderState();
        grabState.ageInTicks = 25.0F;
        grabState.grabProgress = 1.0F;
        model.setupAnim(grabState);
        float flareBaseX = model.getTentacleBase(0).xRot;

        LatexTendrilHorrorRenderState strikeState = new LatexTendrilHorrorRenderState();
        strikeState.ageInTicks = 25.0F;
        strikeState.strikeProgress = 0.5F;
        model.setupAnim(strikeState);
        float constrictBaseX = model.getTentacleBase(0).xRot;
        assertTrue(constrictBaseX > flareBaseX + 1.0F,
                "Constriction strike must snap tentacles dramatically inward from grab flare");

        // Hostile NaN / Infinity safety
        LatexTendrilHorrorRenderState hostile = new LatexTendrilHorrorRenderState();
        hostile.ageInTicks = Float.NaN;
        hostile.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        hostile.yRot = Float.NEGATIVE_INFINITY;
        hostile.xRot = Float.NaN;
        hostile.grabProgress = Float.NaN;
        hostile.strikeProgress = Float.NaN;
        hostile.deathTime = Float.NaN;
        model.setupAnim(hostile);
        assertAllPartsFinite("LatexTendrilHorror(NaN)", model.allParts());
    }

    @Test
    void velvetLasherPolypBakesAndAnimatesFinitelyAcross200TicksWithCoiledAndWhipStrikePoses() {
        assertEquals("latexcraft:velvet_lasher_polyp", VelvetLasherPolypModel.LAYER_LOCATION.model().toString());
        assertEquals("main", VelvetLasherPolypModel.LAYER_LOCATION.layer());

        ModelPart bakedRoot = VelvetLasherPolypModel.createBodyLayer().bakeRoot();
        VelvetLasherPolypModel model = new VelvetLasherPolypModel(bakedRoot);

        for (int i = 0; i < 6; i++) {
            assertNotNull(model.getWhipBase(i), "Missing whip base " + i);
            assertNotNull(model.getWhipMid(i), "Missing whip mid " + i);
            assertNotNull(model.getWhipTip(i), "Missing whip tip " + i);
        }

        // Sweep 200 ticks across coiled ambush, uncoiled alert, charge wind-up, whip strike, and death
        for (int tick = 0; tick <= 200; tick++) {
            VelvetLasherPolypRenderState state = new VelvetLasherPolypRenderState();
            state.ageInTicks = tick;
            state.yRot = -40.0F + (tick % 80);
            state.xRot = -15.0F + (tick % 30);
            state.coiled = tick < 50;
            state.lashChargeProgress = (tick >= 80 && tick < 105) ? ((tick - 80) / 25.0F) : 0.0F;
            state.lashStrikeProgress = (tick >= 105 && tick < 130) ? ((tick - 105) / 25.0F) : 0.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite("VelvetLasherPolyp(tick=" + tick + ")", model.allParts());
        }

        // Distinct coiled bud vs uncoiled whip-strike pose verification
        VelvetLasherPolypRenderState coiledState = new VelvetLasherPolypRenderState();
        coiledState.ageInTicks = 20.0F;
        coiledState.coiled = true;
        model.setupAnim(coiledState);
        float coiledStalkY = model.getStalkNeck().y;
        float coiledPetalX = model.getPetal(0).xRot;
        float coiledWhipX = model.getWhipBase(0).xRot;

        VelvetLasherPolypRenderState strikeState = new VelvetLasherPolypRenderState();
        strikeState.ageInTicks = 20.0F;
        strikeState.coiled = false;
        strikeState.lashStrikeProgress = 0.45F;
        model.setupAnim(strikeState);
        assertTrue(model.getStalkNeck().y < coiledStalkY - 1.0F,
                "Uncoiled polyp stalk must extend taller than coiled ambush bud");
        assertTrue(model.getPetal(0).xRot < coiledPetalX - 1.0F,
                "Active/striking polyp must flare petal jaws wide open exposing glowing maw");
        assertTrue(model.getWhipBase(0).xRot < coiledWhipX - 1.0F,
                "Whip-tentacles must snap sharply outward during strike");

        // Hostile NaN / Infinity safety
        VelvetLasherPolypRenderState hostile = new VelvetLasherPolypRenderState();
        hostile.ageInTicks = Float.NaN;
        hostile.yRot = Float.POSITIVE_INFINITY;
        hostile.xRot = Float.NaN;
        hostile.lashChargeProgress = Float.NaN;
        hostile.lashStrikeProgress = Float.NEGATIVE_INFINITY;
        hostile.deathTime = Float.NaN;
        model.setupAnim(hostile);
        assertAllPartsFinite("VelvetLasherPolyp(NaN)", model.allParts());
    }

    @Test
    void entityClassesExposeStandardConstructorAndCreateAttributesContract() throws Exception {
        for (Class<?> cls : List.of(LatexTendrilHorrorEntity.class, VelvetLasherPolypEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertNotNull(ctor, "Missing (EntityType, Level) constructor on " + cls.getSimpleName());
            Method createAttrs = cls.getMethod("createAttributes");
            assertNotNull(createAttrs, "Missing createAttributes() on " + cls.getSimpleName());
            assertNotNull(createAttrs.invoke(null), "createAttributes() returned null on " + cls.getSimpleName());
        }
    }

    @Test
    void texturesAreValid64x64AndEmissivesStayWithinBlissAntiBloomCaps() throws IOException {
        for (String mobId : List.of("latex_tendril_horror", "velvet_lasher_polyp")) {
            Path diffPath = assetsRoot.resolve("textures/entity/v3/" + mobId + ".png");
            Path emisPath = assetsRoot.resolve("textures/entity/v3/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
            assertTrue(Files.isRegularFile(emisPath), "Missing emissive texture: " + emisPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage emis = ImageIO.read(emisPath.toFile());
            assertNotNull(diff);
            assertNotNull(emis);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, emis.getWidth());
            assertEquals(64, emis.getHeight());

            int lit = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = emis.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) == 0) {
                        continue;
                    }
                    lit++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    assertTrue(Math.max(r, Math.max(g, b)) <= 235, "Over-bright emissive pixel in " + mobId);
                    assertTrue(0.2126 * r + 0.7152 * g + 0.0722 * b <= 210.0, "Over-bloom luma in " + mobId);
                }
            }
            assertTrue(lit >= 20 && lit <= 180, "Unexpected emissive pixel count for " + mobId + ": " + lit);
        }
    }

    @Test
    void lootTablesAreValidMc264SchemaWithRealItemsAndZeroBossSeeds() throws IOException {
        Set<String> validItems = new HashSet<>();
        validItems.addAll(ModIds.ALL_CANONICAL_IDS);
        validItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        for (String mobId : List.of("latex_tendril_horror", "velvet_lasher_polyp")) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing entity loot table: " + ltPath);
            byte[] bytes = Files.readAllBytes(ltPath);
            assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                    "UTF-8 BOM found in " + ltPath);

            String raw = new String(bytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive seeds leaked into " + mobId);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy functions key in MC 26.4 loot table: " + mobId);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 4, "Expected >=4 pools in " + mobId);
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String name = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(name.startsWith("latexcraft:"), "Unexpected item namespace: " + name);
                    assertTrue(validItems.contains(name.substring("latexcraft:".length())),
                            "Unknown item '" + name + "' in " + mobId);
                }
            }
        }
    }

    private static void assertAllPartsFinite(String label, List<ModelPart> parts) {
        assertFalse(parts.isEmpty(), label + ": no model parts");
        for (ModelPart part : parts) {
            assertTrue(Float.isFinite(part.x), label + ": non-finite x");
            assertTrue(Float.isFinite(part.y), label + ": non-finite y");
            assertTrue(Float.isFinite(part.z), label + ": non-finite z");
            assertTrue(Float.isFinite(part.xRot), label + ": non-finite xRot");
            assertTrue(Float.isFinite(part.yRot), label + ": non-finite yRot");
            assertTrue(Float.isFinite(part.zRot), label + ": non-finite zRot");
            assertTrue(Float.isFinite(part.xScale), label + ": non-finite xScale");
            assertTrue(Float.isFinite(part.yScale), label + ": non-finite yScale");
            assertTrue(Float.isFinite(part.zScale), label + ": non-finite zScale");
        }
    }
}
