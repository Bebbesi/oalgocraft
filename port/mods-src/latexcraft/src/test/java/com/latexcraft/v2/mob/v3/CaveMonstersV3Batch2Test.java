package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.cave.BasaltBurrowerEntity;
import com.latexcraft.v2.mob.v3.cave.CavernSporeStalkerEntity;
import com.latexcraft.v2.mob.v3.cave.client.BasaltBurrowerModel;
import com.latexcraft.v2.mob.v3.cave.client.BasaltBurrowerRenderState;
import com.latexcraft.v2.mob.v3.cave.client.BasaltBurrowerRenderer;
import com.latexcraft.v2.mob.v3.cave.client.CavernSporeStalkerModel;
import com.latexcraft.v2.mob.v3.cave.client.CavernSporeStalkerRenderState;
import com.latexcraft.v2.mob.v3.cave.client.CavernSporeStalkerRenderer;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track-E Batch 1/2 verification suite for {@code cavern_spore_stalker} and
 * {@code basalt_burrower} ({@code com.latexcraft.v2.mob.v3.cave}).
 */
class CaveMonstersV3Batch2Test {

    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void cavernSporeStalkerModelBakesAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "cavern_spore_stalker"),
                CavernSporeStalkerModel.LAYER_LOCATION.model());
        assertEquals("main", CavernSporeStalkerModel.LAYER_LOCATION.layer());

        ModelPart root = CavernSporeStalkerModel.createBodyLayer().bakeRoot();
        CavernSporeStalkerModel model = new CavernSporeStalkerModel(root);
        CavernSporeStalkerRenderState state = new CavernSporeStalkerRenderState();

        int[] cubeCount = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> cubeCount[0]++);
        assertTrue(cubeCount[0] >= 16, "Expected articulated multi-bone spore stalker model (>=16 cubes), got " + cubeCount[0]);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.35F;
            state.walkAnimationSpeed = (tick % 40 < 25) ? 0.85F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.1) * 45.0F;
            state.xRot = (float) Math.cos(tick * 0.08) * 20.0F;
            state.burstCharge = (tick >= 40 && tick < 60) ? (tick - 40) / 20.0F : 0.0F;
            state.burstProgress = (tick >= 60 && tick < 75) ? (tick - 60) / 15.0F : 0.0F;
            state.slashProgress = (tick >= 100 && tick < 112) ? (tick - 100) / 12.0F : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "cavern_spore_stalker tick=" + tick);
        }

        // Edge-case NaN/Infinity guard verification
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NaN;
        state.burstCharge = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "cavern_spore_stalker NaN-guard");
    }

    @Test
    void basaltBurrowerFiveSegmentModelBakesAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "basalt_burrower"),
                BasaltBurrowerModel.LAYER_LOCATION.model());
        assertEquals("main", BasaltBurrowerModel.LAYER_LOCATION.layer());

        ModelPart root = BasaltBurrowerModel.createBodyLayer().bakeRoot();
        BasaltBurrowerModel model = new BasaltBurrowerModel(root);
        BasaltBurrowerRenderState state = new BasaltBurrowerRenderState();

        // Confirm all 5 articulated wyrm segments exist in hierarchy
        ModelPart seg2 = root.getChild("seg2_thorax");
        assertNotNull(seg2.getChild("seg1_head"));
        ModelPart seg3 = seg2.getChild("seg3_mid");
        ModelPart seg4 = seg3.getChild("seg4_rear");
        assertNotNull(seg4.getChild("seg5_tail"));

        int[] cubeCount = {0};
        root.visit(new PoseStack(), (pose, path, idx, cube) -> cubeCount[0]++);
        assertTrue(cubeCount[0] >= 18, "Expected 5-segment armored wyrm-beetle (>=18 cubes), got " + cubeCount[0]);

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.42F;
            state.walkAnimationSpeed = (tick % 50 < 35) ? 0.90F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.12) * 40.0F;
            state.xRot = (float) Math.cos(tick * 0.07) * 18.0F;
            state.drilling = (tick >= 50 && tick < 70);
            state.drillCharge = state.drilling ? (tick - 50) / 20.0F : 0.0F;
            state.lungeProgress = (tick >= 70 && tick < 86) ? (tick - 70) / 16.0F : 0.0F;
            state.biteProgress = (tick >= 120 && tick < 132) ? (tick - 120) / 12.0F : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "basalt_burrower tick=" + tick);
        }

        // Edge-case NaN/Infinity guard verification
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NEGATIVE_INFINITY;
        state.drillCharge = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "basalt_burrower NaN-guard");
    }

    @Test
    void entityContractsAttributesConstructorsAndCaveSpawnThresholdAreValid() throws Exception {
        for (Class<?> cls : List.of(CavernSporeStalkerEntity.class, BasaltBurrowerEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " constructor must be public");

            Method createAttr = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttr.getModifiers()) && Modifier.isStatic(createAttr.getModifiers()),
                    cls.getSimpleName() + ".createAttributes() must be public static");
            assertEquals(AttributeSupplier.Builder.class, createAttr.getReturnType());
            Object builder = createAttr.invoke(null);
            assertNotNull(builder, cls.getSimpleName() + ".createAttributes() returned null");
        }
        assertEquals(56, CavernSporeStalkerEntity.MAX_CAVE_SPAWN_Y);
        assertEquals(56, BasaltBurrowerEntity.MAX_CAVE_SPAWN_Y);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/cavern_spore_stalker.png"),
                CavernSporeStalkerRenderer.TEXTURE);
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/basalt_burrower.png"),
                BasaltBurrowerRenderer.TEXTURE);
    }

    @Test
    void texturesAreCrisp64x64PngsAndLootTablesAreValidMc264WithoutBossSeeds() throws IOException {
        for (String mobId : List.of("cavern_spore_stalker", "basalt_burrower")) {
            Path diffPath = assetsRoot.resolve("textures/entity/v3/" + mobId + ".png");
            Path emPath = assetsRoot.resolve("textures/entity/v3/" + mobId + "_emissive.png");
            assertTrue(Files.isRegularFile(diffPath), "Missing entity texture: " + diffPath);
            assertTrue(Files.isRegularFile(emPath), "Missing emissive texture: " + emPath);

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage em = ImageIO.read(emPath.toFile());
            assertNotNull(diff);
            assertNotNull(em);
            assertEquals(64, diff.getWidth());
            assertEquals(64, diff.getHeight());
            assertEquals(64, em.getWidth());
            assertEquals(64, em.getHeight());

            // Verify non-empty painted pixels & emissive glow accents
            int painted = 0;
            int glowing = 0;
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    if (((diff.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        painted++;
                    }
                    if (((em.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                        glowing++;
                    }
                }
            }
            assertTrue(painted >= 1200, mobId + " diffuse texture under-painted: " + painted);
            assertTrue(glowing >= 20, mobId + " emissive glow layer too sparse: " + glowing);

            Path lootPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing entity loot table: " + lootPath);
            byte[] rawBytes = Files.readAllBytes(lootPath);
            assertFalse(rawBytes.length >= 3
                            && rawBytes[0] == (byte) 0xEF
                            && rawBytes[1] == (byte) 0xBB
                            && rawBytes[2] == (byte) 0xBF,
                    "UTF-8 BOM found in " + lootPath);
            String raw = new String(rawBytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss seeds forbidden in " + mobId + " loot table");
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    "Legacy functions key forbidden in MC 26.4 loot table: " + mobId);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            assertTrue(obj.getAsJsonArray("pools").size() >= 3);
            for (JsonElement pEl : obj.getAsJsonArray("pools")) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemRef = eEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemRef.startsWith("latexcraft:"), "Unexpected loot item ref: " + itemRef);
                    String stem = itemRef.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + stem + ".json")),
                            "Loot table references missing latexcraft item: " + itemRef);
                }
            }
        }
    }

    private static void assertAllPartsFinite(ModelPart part, String ctx) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                ctx + ": non-finite translation");
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                ctx + ": non-finite rotation");
        assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                ctx + ": non-finite scale");
        for (ModelPart child : part.getAllParts()) {
            assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z),
                    ctx + ": non-finite child translation");
            assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot),
                    ctx + ": non-finite child rotation");
        }
    }
}
