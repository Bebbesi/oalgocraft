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
import com.latexcraft.v2.mob.v3.aquatic.GooJellyfishEntity;
import com.latexcraft.v2.mob.v3.aquatic.LatexMantaRayEntity;
import com.latexcraft.v2.mob.v3.aquatic.client.GooJellyfishModel;
import com.latexcraft.v2.mob.v3.aquatic.client.GooJellyfishRenderState;
import com.latexcraft.v2.mob.v3.aquatic.client.GooJellyfishRenderer;
import com.latexcraft.v2.mob.v3.aquatic.client.LatexMantaRayModel;
import com.latexcraft.v2.mob.v3.aquatic.client.LatexMantaRayRenderState;
import com.latexcraft.v2.mob.v3.aquatic.client.LatexMantaRayRenderer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track E Aquatic Species (Batch 1/2) verification suite for
 * {@code latexcraft:latex_manta_ray} and {@code latexcraft:goo_jellyfish}.
 */
class AquaticMobsV3Test {

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locatePaths() {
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
    void mantaRayModelBakesCleanlyAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "latex_manta_ray"),
                LatexMantaRayModel.LAYER_LOCATION.model()
        );
        assertEquals("main", LatexMantaRayModel.LAYER_LOCATION.layer());

        LayerDefinition def = LatexMantaRayModel.createBodyLayer();
        assertNotNull(def);
        ModelPart root = def.bakeRoot();
        LatexMantaRayModel model = new LatexMantaRayModel(root);
        assertEquals(15, model.articulatedParts().size(), "Expected 15 articulated manta ray bones");
        assertEquals(16, model.allParts().size(), "Expected root + 15 articulated manta ray parts");

        // Verify 3-segment sweeping wings and 3-segment whip tail exist
        ModelPart body = root.getChild("body");
        ModelPart wri = body.getChild("wing_right_inner");
        ModelPart wrm = wri.getChild("wing_right_mid");
        ModelPart wrt = wrm.getChild("wing_right_tip");
        ModelPart wli = body.getChild("wing_left_inner");
        ModelPart wlm = wli.getChild("wing_left_mid");
        ModelPart wlt = wlm.getChild("wing_left_tip");
        ModelPart tb = body.getChild("tail_base");
        ModelPart tm = tb.getChild("tail_mid");
        ModelPart tt = tm.getChild("tail_tip");
        assertNotNull(wrt);
        assertNotNull(wlt);
        assertNotNull(tt);

        float minWingZ = Float.POSITIVE_INFINITY;
        float maxWingZ = Float.NEGATIVE_INFINITY;
        boolean sawPhaseOffsetBetweenWingSegments = false;

        for (int tick = 0; tick <= 200; tick++) {
            LatexMantaRayRenderState st = new LatexMantaRayRenderState();
            st.ageInTicks = tick;
            st.inLiquid = (tick % 40) < 25;
            st.swimSpeed = 0.25F + (tick % 10) * 0.1F;
            st.verticalPitch = (float) Math.sin(tick * 0.1) * 0.3F;
            st.bankRoll = (float) Math.cos(tick * 0.08) * 0.3F;
            st.tailWhipProgress = (tick >= 90 && tick <= 105) ? ((tick - 90) / 15.0F) : 0.0F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("LatexMantaRayModel(tick=" + tick + ")", model.allParts());

            if (tick < 180) {
                minWingZ = Math.min(minWingZ, wri.zRot);
                maxWingZ = Math.max(maxWingZ, wri.zRot);
                if (Math.abs(wri.zRot - wrm.zRot) > 0.15F && Math.abs(wrm.zRot - wrt.zRot) > 0.15F) {
                    sawPhaseOffsetBetweenWingSegments = true;
                }
                // Mirror symmetry between left & right wings
                assertEquals(-wri.zRot, wli.zRot, 1.0E-4F, "Left/right inner wing mirror symmetry");
                assertEquals(-wrm.zRot, wlm.zRot, 1.0E-4F, "Left/right mid wing mirror symmetry");
                assertEquals(-wrt.zRot, wlt.zRot, 1.0E-4F, "Left/right tip wing mirror symmetry");
            }
        }
        assertTrue(maxWingZ - minWingZ > 0.5F, "Expected sweeping wing oscillation amplitude > 0.5 rad");
        assertTrue(sawPhaseOffsetBetweenWingSegments, "Expected travelling-wave phase lag across 3 wing segments");

        // Adversarial NaN/Infinity input resilience
        LatexMantaRayRenderState nanState = new LatexMantaRayRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.swimSpeed = Float.POSITIVE_INFINITY;
        nanState.verticalPitch = Float.NEGATIVE_INFINITY;
        nanState.bankRoll = Float.NaN;
        nanState.tailWhipProgress = Float.NaN;
        nanState.deathTime = Float.NaN;
        nanState.yRot = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("LatexMantaRayModel(NaN)", model.allParts());
    }

    @Test
    void gooJellyfishModelBakesCleanlyWithSix3SegmentTentaclesAndPhaseOffsetWavesAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "goo_jellyfish"),
                GooJellyfishModel.LAYER_LOCATION.model()
        );
        assertEquals("main", GooJellyfishModel.LAYER_LOCATION.layer());

        LayerDefinition def = GooJellyfishModel.createBodyLayer();
        assertNotNull(def);
        ModelPart root = def.bakeRoot();
        GooJellyfishModel model = new GooJellyfishModel(root);
        assertEquals(22, model.articulatedParts().size(), "Expected 4 bell/core/ring parts + 18 tentacle bones");
        assertEquals(23, model.allParts().size(), "Expected root + 22 articulated jellyfish parts");

        // Verify all 6 articulated 3-segment tentacles exist and animate with distinct phase offsets
        float[] minRadial = new float[GooJellyfishModel.TENTACLE_COUNT];
        float[] maxRadial = new float[GooJellyfishModel.TENTACLE_COUNT];
        for (int i = 0; i < GooJellyfishModel.TENTACLE_COUNT; i++) {
            minRadial[i] = Float.POSITIVE_INFINITY;
            maxRadial[i] = Float.NEGATIVE_INFINITY;
        }
        boolean sawInterTentaclePhaseDifference = false;
        boolean sawSegmentWaveLag = false;

        for (int tick = 0; tick <= 200; tick++) {
            GooJellyfishRenderState st = new GooJellyfishRenderState();
            st.ageInTicks = tick;
            st.inLiquid = (tick % 50) < 35;
            st.pulseIntensity = 0.75F + (tick % 3) * 0.2F;
            st.driftSpeed = 0.35F;
            st.stingProgress = (tick >= 100 && tick <= 115) ? ((tick - 100) / 15.0F) : 0.0F;
            st.tiltX = (float) Math.sin(tick * 0.05) * 0.2F;
            st.tiltZ = (float) Math.cos(tick * 0.05) * 0.2F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("GooJellyfishModel(tick=" + tick + ")", model.allParts());

            if (tick < 180) {
                for (int i = 0; i < GooJellyfishModel.TENTACLE_COUNT; i++) {
                    float tipZ = model.getTentacleTip(i).zRot;
                    minRadial[i] = Math.min(minRadial[i], tipZ);
                    maxRadial[i] = Math.max(maxRadial[i], tipZ);
                }
                if (Math.abs(model.getTentacleMid(0).zRot - model.getTentacleMid(2).zRot) > 0.20F) {
                    sawInterTentaclePhaseDifference = true;
                }
                if (Math.abs(model.getTentacleUpper(0).zRot - model.getTentacleTip(0).zRot) > 0.20F) {
                    sawSegmentWaveLag = true;
                }
            }
        }

        for (int i = 0; i < GooJellyfishModel.TENTACLE_COUNT; i++) {
            assertTrue(maxRadial[i] - minRadial[i] > 0.45F,
                    "Expected tentacle " + i + " to undulate smoothly across 200 ticks");
        }
        assertTrue(sawInterTentaclePhaseDifference, "Expected phase offset between tentacles");
        assertTrue(sawSegmentWaveLag, "Expected travelling sinusoidal wave down tentacle segments");

        // Adversarial NaN/Infinity input resilience
        GooJellyfishRenderState nanState = new GooJellyfishRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.pulseIntensity = Float.POSITIVE_INFINITY;
        nanState.driftSpeed = Float.NaN;
        nanState.stingProgress = Float.NaN;
        nanState.tiltX = Float.NaN;
        nanState.tiltZ = Float.NEGATIVE_INFINITY;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("GooJellyfishModel(NaN)", model.allParts());
    }

    @Test
    void bothEntitiesExposeStandardConstructorsValidAttributesAndCustomSoundsOnly() throws Exception {
        Constructor<LatexMantaRayEntity> mantaCtor =
                LatexMantaRayEntity.class.getConstructor(EntityType.class, Level.class);
        Constructor<GooJellyfishEntity> jellyCtor =
                GooJellyfishEntity.class.getConstructor(EntityType.class, Level.class);
        assertNotNull(mantaCtor);
        assertNotNull(jellyCtor);

        AttributeSupplier mantaAttrs = LatexMantaRayEntity.createAttributes().build();
        assertEquals(LatexMantaRayEntity.MAX_HEALTH, mantaAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);
        assertEquals(LatexMantaRayEntity.ATTACK_DAMAGE, mantaAttrs.getBaseValue(Attributes.ATTACK_DAMAGE), 1.0E-4);

        AttributeSupplier jellyAttrs = GooJellyfishEntity.createAttributes().build();
        assertEquals(GooJellyfishEntity.MAX_HEALTH, jellyAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);
        assertEquals(GooJellyfishEntity.ATTACK_DAMAGE, jellyAttrs.getBaseValue(Attributes.ATTACK_DAMAGE), 1.0E-4);

        // Verify dedicated-server side-safety (no net.minecraft.client imports in entity classes) & zero vanilla SoundEvents
        for (String name : List.of("LatexMantaRayEntity.java", "GooJellyfishEntity.java")) {
            Path src = projectRoot.resolve("src/main/java/com/latexcraft/v2/mob/v3/aquatic/" + name);
            String code = Files.readString(src, StandardCharsets.UTF_8);
            assertFalse(code.contains("net.minecraft.client."), "Client class leaked into server entity: " + name);
            assertFalse(code.contains("SoundEvents."), "Vanilla SoundEvents placeholder in: " + name);
        }

        // Verify renderer texture paths match textures/entity/v3/*.png contract
        assertEquals("textures/entity/v3/latex_manta_ray.png", LatexMantaRayRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v3/goo_jellyfish.png", GooJellyfishRenderer.TEXTURE.getPath());
    }

    @Test
    void texturesAreValid64x64PngsWithBlissSafeEmissivesAndLootTablesAreValidMc264() throws IOException {
        for (String mobId : List.of("latex_manta_ray", "goo_jellyfish")) {
            Path basePng = assetsRoot.resolve("textures/entity/v3/" + mobId + ".png");
            Path emPng = assetsRoot.resolve("textures/entity/v3/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(basePng), "Missing base texture: " + basePng);
            assertTrue(Files.isRegularFile(emPng), "Missing emissive texture: " + emPng);

            BufferedImage baseImg = ImageIO.read(basePng.toFile());
            assertNotNull(baseImg);
            assertEquals(64, baseImg.getWidth(), mobId + " base width");
            assertEquals(64, baseImg.getHeight(), mobId + " base height");

            BufferedImage emImg = ImageIO.read(emPng.toFile());
            assertNotNull(emImg);
            assertEquals(64, emImg.getWidth(), mobId + " emissive width");
            assertEquals(64, emImg.getHeight(), mobId + " emissive height");

            int lit = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = emImg.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    if (a == 0) {
                        continue;
                    }
                    lit++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    assertTrue(Math.max(r, Math.max(g, b)) <= 235, mobId + " emissive RGB > 235");
                    assertTrue(lum <= 210.0, mobId + " emissive luma > 210 at (" + x + "," + y + "): " + lum);
                }
            }
            assertTrue(lit >= 16, mobId + " expected >= 16 emissive pixels, got " + lit);
        }

        // Validate MC 26.4 entity loot tables
        Set<String> validIds = new HashSet<>();
        validIds.addAll(ModIds.ALL_CANONICAL_IDS);
        validIds.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        for (String mobId : List.of("latex_manta_ray", "goo_jellyfish")) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing loot table: " + ltPath);
            byte[] rawBytes = Files.readAllBytes(ltPath);
            assertFalse(
                    rawBytes.length >= 3 && rawBytes[0] == (byte) 0xEF && rawBytes[1] == (byte) 0xBB && rawBytes[2] == (byte) 0xBF,
                    "UTF-8 BOM detected in " + ltPath
            );
            String raw = new String(rawBytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seed leak in " + mobId);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    "Legacy plural loot keys in MC 26.4 loot table: " + mobId);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 4, mobId + " expected >= 4 pools");
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String name = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(name.startsWith("latexcraft:"));
                    assertTrue(validIds.contains(name.substring("latexcraft:".length())),
                            "Unknown item in " + mobId + " loot table: " + name);
                }
            }
        }
    }

    private static void assertAllPartsFinite(String label, List<ModelPart> parts) {
        for (int i = 0; i < parts.size(); i++) {
            ModelPart p = parts.get(i);
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z),
                    label + " non-finite pos on part #" + i);
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot),
                    label + " non-finite rot on part #" + i);
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale),
                    label + " non-finite scale on part #" + i);
        }
    }
}
