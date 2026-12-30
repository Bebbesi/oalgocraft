package com.latexcraft.v2.mob.v4;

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
import com.latexcraft.v2.mob.v4.sky.ChromeHummingbirdEntity;
import com.latexcraft.v2.mob.v4.sky.VelvetGlowMothEntity;
import com.latexcraft.v2.mob.v4.sky.client.ChromeHummingbirdModel;
import com.latexcraft.v2.mob.v4.sky.client.ChromeHummingbirdRenderState;
import com.latexcraft.v2.mob.v4.sky.client.ChromeHummingbirdRenderer;
import com.latexcraft.v2.mob.v4.sky.client.VelvetGlowMothModel;
import com.latexcraft.v2.mob.v4.sky.client.VelvetGlowMothRenderState;
import com.latexcraft.v2.mob.v4.sky.client.VelvetGlowMothRenderer;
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
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Wave v1.0.62 Track K Aerial Wildlife verification suite for
 * {@code latexcraft:velvet_glow_moth} and {@code latexcraft:chrome_hummingbird}.
 */
class WildlifeSkyV4Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locatePaths() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void velvetGlowMothModelBakesWith2PairWingsAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "velvet_glow_moth"),
                VelvetGlowMothModel.LAYER_LOCATION.model()
        );
        assertEquals("main", VelvetGlowMothModel.LAYER_LOCATION.layer());

        LayerDefinition def = VelvetGlowMothModel.createBodyLayer();
        ModelPart root = def.bakeRoot();
        VelvetGlowMothModel model = new VelvetGlowMothModel(root);
        assertEquals(8, model.articulatedParts().size(), "Expected 8 articulated moth bones");

        ModelPart body = root.getChild("body");
        ModelPart fRight = body.getChild("forewing_right");
        ModelPart fLeft = body.getChild("forewing_left");
        ModelPart hRight = body.getChild("hindwing_right");
        ModelPart hLeft = body.getChild("hindwing_left");

        float minFore = Float.POSITIVE_INFINITY;
        float maxFore = Float.NEGATIVE_INFINITY;
        boolean sawForeHindPhaseLag = false;

        for (int tick = 0; tick <= 200; tick++) {
            VelvetGlowMothRenderState st = new VelvetGlowMothRenderState();
            st.ageInTicks = tick;
            st.orbitingLight = (tick % 40) < 20;
            st.flightSpeed = 0.35F;
            st.verticalPitch = (float) Math.sin(tick * 0.1) * 0.25F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("VelvetGlowMothModel(tick=" + tick + ")", model.allParts());

            if (tick < 180) {
                minFore = Math.min(minFore, fRight.zRot);
                maxFore = Math.max(maxFore, fRight.zRot);
                assertEquals(-fRight.zRot, fLeft.zRot, 1.0E-4F, "Forewing mirror symmetry");
                assertEquals(-hRight.zRot, hLeft.zRot, 1.0E-4F, "Hindwing mirror symmetry");
                if (Math.abs(fRight.zRot - hRight.zRot) > 0.18F) {
                    sawForeHindPhaseLag = true;
                }
            }
        }
        assertTrue(maxFore - minFore > 1.0F, "Expected sweeping 2-pair moth wing flutter amplitude");
        assertTrue(sawForeHindPhaseLag, "Expected aerodynamic phase lag between forewings and hindwings");

        VelvetGlowMothRenderState nanState = new VelvetGlowMothRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.flightSpeed = Float.POSITIVE_INFINITY;
        nanState.verticalPitch = Float.NEGATIVE_INFINITY;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("VelvetGlowMothModel(NaN)", model.allParts());
    }

    @Test
    void chromeHummingbirdModelBakesWithNeedleBeakAndRapidHoveringAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "chrome_hummingbird"),
                ChromeHummingbirdModel.LAYER_LOCATION.model()
        );
        assertEquals("main", ChromeHummingbirdModel.LAYER_LOCATION.layer());

        LayerDefinition def = ChromeHummingbirdModel.createBodyLayer();
        ModelPart root = def.bakeRoot();
        ChromeHummingbirdModel model = new ChromeHummingbirdModel(root);
        assertEquals(8, model.articulatedParts().size(), "Expected 8 articulated hummingbird bones");

        ModelPart body = root.getChild("body");
        ModelPart wRight = body.getChild("wing_right");
        ModelPart wLeft = body.getChild("wing_left");
        ModelPart head = body.getChild("head");
        assertNotNull(head.getChild("beak"));

        float hoverTilt = 0.0F;
        float dartTilt = 0.0F;
        float minWing = Float.POSITIVE_INFINITY;
        float maxWing = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick <= 200; tick++) {
            ChromeHummingbirdRenderState st = new ChromeHummingbirdRenderState();
            st.ageInTicks = tick;
            st.hovering = (tick % 30) < 15;
            st.sipping = (tick % 30) < 8;
            st.dartSpeed = st.hovering ? 0.05F : 1.1F;
            st.deathTime = (tick > 180) ? (tick - 180) : 0.0F;
            model.setupAnim(st);
            assertAllPartsFinite("ChromeHummingbirdModel(tick=" + tick + ")", model.allParts());

            if (tick == 10) {
                hoverTilt = body.xRot;
            } else if (tick == 22) {
                dartTilt = body.xRot;
            }
            if (tick < 180) {
                minWing = Math.min(minWing, wRight.zRot);
                maxWing = Math.max(maxWing, wRight.zRot);
                assertEquals(-wRight.zRot, wLeft.zRot, 1.0E-4F, "Hummingbird wing mirror symmetry");
            }
        }
        assertTrue(maxWing - minWing > 1.4F, "Expected rapid high-amplitude hummingbird wingbeat");
        assertTrue(hoverTilt < dartTilt - 0.15F, "Expected upright hovering posture vs streamlined darting posture");

        ChromeHummingbirdRenderState nanState = new ChromeHummingbirdRenderState();
        nanState.ageInTicks = Float.NaN;
        nanState.dartSpeed = Float.POSITIVE_INFINITY;
        nanState.yRot = Float.NaN;
        nanState.deathTime = Float.NaN;
        model.setupAnim(nanState);
        assertAllPartsFinite("ChromeHummingbirdModel(NaN)", model.allParts());
    }

    @Test
    void entitiesArePeacefulZeroGcServerSafeAndUseCustomSoundsOnly() throws Exception {
        assertTrue(PathfinderMob.class.isAssignableFrom(VelvetGlowMothEntity.class));
        assertTrue(PathfinderMob.class.isAssignableFrom(ChromeHummingbirdEntity.class));

        Constructor<VelvetGlowMothEntity> mothCtor =
                VelvetGlowMothEntity.class.getConstructor(EntityType.class, Level.class);
        Constructor<ChromeHummingbirdEntity> birdCtor =
                ChromeHummingbirdEntity.class.getConstructor(EntityType.class, Level.class);
        assertNotNull(mothCtor);
        assertNotNull(birdCtor);

        AttributeSupplier mothAttrs = VelvetGlowMothEntity.createAttributes().build();
        assertEquals(VelvetGlowMothEntity.MAX_HEALTH, mothAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);
        AttributeSupplier birdAttrs = ChromeHummingbirdEntity.createAttributes().build();
        assertEquals(ChromeHummingbirdEntity.MAX_HEALTH, birdAttrs.getBaseValue(Attributes.MAX_HEALTH), 1.0E-4);

        for (String name : List.of("VelvetGlowMothEntity.java", "ChromeHummingbirdEntity.java")) {
            String src = Files.readString(
                    moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v4/sky/" + name),
                    StandardCharsets.UTF_8
            );
            assertFalse(src.contains("net.minecraft.client."), "Client leak in " + name);
            assertFalse(src.contains("SoundEvents."), "Vanilla SoundEvents placeholder in " + name);
            assertFalse(src.contains("new Vec3("), "Per-tick Vec3 allocation in " + name);
            assertFalse(src.contains(".subtract(") || src.contains(".scale("), "Vec3 churn in " + name);
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("), "Spawn BlockPos alloc in " + name);
            assertTrue(src.contains("SPAWN_CHECK_POS"), "Missing ThreadLocal SPAWN_CHECK_POS in " + name);
        }

        assertEquals("textures/entity/v4/velvet_glow_moth.png", VelvetGlowMothRenderer.TEXTURE.getPath());
        assertEquals("textures/entity/v4/chrome_hummingbird.png", ChromeHummingbirdRenderer.TEXTURE.getPath());
    }

    @Test
    void texturesAre64x64WithBlissSafeEmissivesAndLootTablesAreValidMc264() throws IOException {
        for (String id : List.of("velvet_glow_moth", "chrome_hummingbird")) {
            Path diff = assetsRoot.resolve("textures/entity/v4/" + id + ".png");
            Path em = assetsRoot.resolve("textures/entity/v4/" + id + "_emissive.png");
            assertTrue(Files.isRegularFile(diff), "Missing diffuse PNG: " + diff);
            assertTrue(Files.isRegularFile(em), "Missing emissive PNG: " + em);

            BufferedImage di = ImageIO.read(diff.toFile());
            BufferedImage ei = ImageIO.read(em.toFile());
            assertEquals(64, di.getWidth());
            assertEquals(64, di.getHeight());
            assertEquals(64, ei.getWidth());
            assertEquals(64, ei.getHeight());

            int lit = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = ei.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) == 0) {
                        continue;
                    }
                    lit++;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                    assertTrue(Math.max(r, Math.max(g, b)) <= 232, id + " emissive RGB > 232");
                    assertTrue(lum <= 210.0, id + " emissive luma > 210");
                }
            }
            assertTrue(lit >= 12, id + " expected >= 12 emissive pixels, got " + lit);
        }

        Set<String> validModIds = new HashSet<>();
        validModIds.addAll(ModIds.ALL_CANONICAL_IDS);
        validModIds.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        for (String id : List.of("velvet_glow_moth", "chrome_hummingbird")) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            byte[] bytes = Files.readAllBytes(ltPath);
            assertFalse(
                    bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF,
                    "UTF-8 BOM detected in " + ltPath
            );
            String raw = new String(bytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seed leak in " + id);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    "Legacy plural loot keys in " + id);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3);
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String item = eEl.getAsJsonObject().get("name").getAsString();
                    if (item.startsWith("latexcraft:")) {
                        assertTrue(validModIds.contains(item.substring("latexcraft:".length())),
                                "Unknown latexcraft item in " + id + ": " + item);
                    } else {
                        assertTrue(item.startsWith("minecraft:"), "Unexpected namespace: " + item);
                    }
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
