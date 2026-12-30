package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.cave.CrystalGolemCrawlerEntity;
import com.latexcraft.v2.mob.v3.cave.StalactiteLurkerEntity;
import com.latexcraft.v2.mob.v3.cave.client.CrystalGolemCrawlerModel;
import com.latexcraft.v2.mob.v3.cave.client.CrystalGolemCrawlerRenderState;
import com.latexcraft.v2.mob.v3.cave.client.CrystalGolemCrawlerRenderer;
import com.latexcraft.v2.mob.v3.cave.client.StalactiteLurkerModel;
import com.latexcraft.v2.mob.v3.cave.client.StalactiteLurkerRenderState;
import com.latexcraft.v2.mob.v3.cave.client.StalactiteLurkerRenderer;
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
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Track E Cave Monsters Pack 1
 * ({@code stalactite_lurker} and {@code crystal_golem_crawler}):
 * <ul>
 *   <li>Verifies {@code createBodyLayer().bakeRoot()} succeeds cleanly and {@code setupAnim}
 *       produces strictly finite transforms across 200+ ticks covering idle, walk, climb,
 *       ambush crouch/lunge, snapping mandibles, alternating forelimb pound, 3-phase crystal slam,
 *       death collapse, and NaN/Inf render-state defense.</li>
 *   <li>Verifies entity API contract ({@code createAttributes()} + {@code (EntityType, Level)}
 *       constructor + {@code Y < 56} spawn cap + pure combat math helpers).</li>
 *   <li>Verifies crisp 64x64 RGBA diffuse + emissive textures and valid MC 26.4 entity loot tables
 *       with zero UTF-8 BOM and valid registered item IDs.</li>
 * </ul>
 */
class CaveMonstersPack1Test {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void stalactiteLurkerModelBakesAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "stalactite_lurker"),
                StalactiteLurkerModel.LAYER_LOCATION.model());
        assertEquals("main", StalactiteLurkerModel.LAYER_LOCATION.layer());

        LayerDefinition layerDef = StalactiteLurkerModel.createBodyLayer();
        assertNotNull(layerDef);
        ModelPart root = layerDef.bakeRoot();
        assertNotNull(root);
        StalactiteLurkerModel model = new StalactiteLurkerModel(root);

        StalactiteLurkerRenderState state = new StalactiteLurkerRenderState();
        float minMandibleY = Float.POSITIVE_INFINITY;
        float maxMandibleY = Float.NEGATIVE_INFINITY;
        float minBodyY = Float.POSITIVE_INFINITY;
        float maxBodyY = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 40 < 25) ? 0.85F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.08) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 20.0F;
            state.climbing = (tick >= 40 && tick < 80);
            state.ambushProgress = (tick >= 80 && tick < 120) ? (tick - 80) / 40.0F : 0.0F;
            state.snapProgress = (tick >= 120 && tick < 150) ? (tick - 120) / 30.0F : 0.0F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "stalactite_lurker tick=" + tick);

            ModelPart body = root.getChild("body");
            ModelPart mandibleL = body.getChild("head").getChild("mandible_left");
            minBodyY = Math.min(minBodyY, body.y);
            maxBodyY = Math.max(maxBodyY, body.y);
            minMandibleY = Math.min(minMandibleY, mandibleL.yRot);
            maxMandibleY = Math.max(maxMandibleY, mandibleL.yRot);
        }

        assertTrue(maxBodyY - minBodyY > 2.5F, "Expected expressive crouch/climb/death body Y range");
        assertTrue(maxMandibleY - minMandibleY > 0.65F, "Expected expressive snapping mandible jaw sweep");

        // Adversarial NaN/Inf render-state defense
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NEGATIVE_INFINITY;
        state.ambushProgress = Float.NaN;
        state.snapProgress = Float.POSITIVE_INFINITY;
        state.deathTime = 0.0F;
        model.setupAnim(state);
        assertAllPartsFinite(root, "stalactite_lurker NaN defense");
    }

    @Test
    void crystalGolemCrawlerModelBakesAndAnimatesFinitelyAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "crystal_golem_crawler"),
                CrystalGolemCrawlerModel.LAYER_LOCATION.model());
        assertEquals("main", CrystalGolemCrawlerModel.LAYER_LOCATION.layer());

        LayerDefinition layerDef = CrystalGolemCrawlerModel.createBodyLayer();
        assertNotNull(layerDef);
        ModelPart root = layerDef.bakeRoot();
        assertNotNull(root);
        CrystalGolemCrawlerModel model = new CrystalGolemCrawlerModel(root);

        CrystalGolemCrawlerRenderState state = new CrystalGolemCrawlerRenderState();
        float minArmX = Float.POSITIVE_INFINITY;
        float maxArmX = Float.NEGATIVE_INFINITY;
        float minTorsoY = Float.POSITIVE_INFINITY;
        float maxTorsoY = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.35F;
            state.walkAnimationSpeed = (tick < 60) ? 0.9F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.05) * 30.0F;
            state.xRot = (float) Math.cos(tick * 0.05) * 15.0F;
            state.poundProgress = (tick >= 60 && tick < 100) ? ((tick - 60) % 20) / 20.0F : 0.0F;
            state.poundLeft = (tick < 80);
            state.slamProgress = (tick >= 100 && tick < 160) ? (tick - 100) / 60.0F : 0.0F;
            state.crystalCharged = (tick >= 100 && tick < 170);
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "crystal_golem_crawler tick=" + tick);

            ModelPart torso = root.getChild("torso");
            ModelPart armL = torso.getChild("arm_left");
            minArmX = Math.min(minArmX, armL.xRot);
            maxArmX = Math.max(maxArmX, armL.xRot);
            minTorsoY = Math.min(minTorsoY, torso.y);
            maxTorsoY = Math.max(maxTorsoY, torso.y);
        }

        assertTrue(maxArmX - minArmX > 2.0F, "Expected wide overhead slam + pound arm sweep");
        assertTrue(maxTorsoY - minTorsoY > 3.5F, "Expected dramatic slam rear-up/smash + death torso Y range");

        // Adversarial NaN/Inf render-state defense
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.slamProgress = Float.NaN;
        state.poundProgress = Float.NEGATIVE_INFINITY;
        state.deathTime = 0.0F;
        model.setupAnim(state);
        assertAllPartsFinite(root, "crystal_golem_crawler NaN defense");
    }

    @Test
    void entityAndRendererContractsAndCombatHelpersAreValid() throws ReflectiveOperationException {
        for (Class<?> entityCls : List.of(StalactiteLurkerEntity.class, CrystalGolemCrawlerEntity.class)) {
            Method createAttrs = entityCls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

            Constructor<?> ctor = entityCls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        for (Class<?> rendererCls : List.of(StalactiteLurkerRenderer.class, CrystalGolemCrawlerRenderer.class)) {
            Constructor<?> ctor = rendererCls.getConstructor(EntityRendererProvider.Context.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        assertEquals(56, StalactiteLurkerEntity.MAX_SPAWN_Y);
        assertEquals(56, CrystalGolemCrawlerEntity.MAX_SPAWN_Y);

        // Ambush range helper sanity
        assertFalse(StalactiteLurkerEntity.isWithinAmbushRange(4.0));
        assertTrue(StalactiteLurkerEntity.isWithinAmbushRange(36.0));
        assertFalse(StalactiteLurkerEntity.isWithinAmbushRange(200.0));
        assertFalse(StalactiteLurkerEntity.isWithinAmbushRange(Double.NaN));

        // Crystal slam falloff sanity
        assertEquals(CrystalGolemCrawlerEntity.SLAM_BASE_DAMAGE, CrystalGolemCrawlerEntity.computeSlamDamage(0.0), 0.001F);
        assertTrue(CrystalGolemCrawlerEntity.computeSlamDamage(3.0) > 4.0F);
        assertEquals(0.0F, CrystalGolemCrawlerEntity.computeSlamDamage(10.0), 0.001F);
        assertEquals(0.0F, CrystalGolemCrawlerEntity.computeSlamDamage(Double.NaN), 0.001F);
    }

    @Test
    void texturesAreCrisp64x64RgbaAndLootTablesAreValidMc264WithZeroBom() throws IOException {
        for (String mobId : List.of("stalactite_lurker", "crystal_golem_crawler")) {
            for (String suffix : List.of(".png", "_emissive.png")) {
                Path texPath = assetsRoot.resolve("textures/entity/v3/" + mobId + suffix);
                assertTrue(Files.isRegularFile(texPath), "Missing texture: " + texPath);
                BufferedImage img = ImageIO.read(texPath.toFile());
                assertNotNull(img, "Unreadable PNG: " + texPath);
                assertEquals(64, img.getWidth(), "Expected 64px width: " + texPath);
                assertEquals(64, img.getHeight(), "Expected 64px height: " + texPath);

                int nonTransparent = 0;
                for (int y = 0; y < 64; y++) {
                    for (int x = 0; x < 64; x++) {
                        if (((img.getRGB(x, y) >>> 24) & 0xFF) > 0) {
                            nonTransparent++;
                        }
                    }
                }
                assertTrue(nonTransparent >= 16, "Texture appears empty: " + texPath);
            }

            Path lootPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + lootPath);
            byte[] raw = Files.readAllBytes(lootPath);
            assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                    "UTF-8 BOM forbidden in " + lootPath);

            JsonObject obj = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());

            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, "Expected >=3 loot pools for " + mobId);
            for (JsonElement poolEl : pools) {
                JsonObject pool = poolEl.getAsJsonObject();
                for (JsonElement entryEl : pool.getAsJsonArray("entries")) {
                    String itemName = entryEl.getAsJsonObject().get("name").getAsString();
                    assertFalse(itemName.contains("latex_tree_seeds"), "Boss seeds forbidden in mob loot");
                    if (itemName.startsWith("latexcraft:")) {
                        String id = itemName.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")),
                                "Unknown latexcraft loot item '" + itemName + "' in " + mobId);
                    }
                }
            }
        }
    }

    private static void assertAllPartsFinite(ModelPart part, String ctx) {
        assertTrue(Float.isFinite(part.x), ctx + ": non-finite x");
        assertTrue(Float.isFinite(part.y), ctx + ": non-finite y");
        assertTrue(Float.isFinite(part.z), ctx + ": non-finite z");
        assertTrue(Float.isFinite(part.xRot), ctx + ": non-finite xRot");
        assertTrue(Float.isFinite(part.yRot), ctx + ": non-finite yRot");
        assertTrue(Float.isFinite(part.zRot), ctx + ": non-finite zRot");
        assertTrue(Float.isFinite(part.xScale), ctx + ": non-finite xScale");
        assertTrue(Float.isFinite(part.yScale), ctx + ": non-finite yScale");
        assertTrue(Float.isFinite(part.zScale), ctx + ": non-finite zScale");
        for (ModelPart child : part.getAllParts()) {
            if (child != part) {
                assertTrue(Float.isFinite(child.x) && Float.isFinite(child.y) && Float.isFinite(child.z),
                        ctx + ": non-finite child pos");
                assertTrue(Float.isFinite(child.xRot) && Float.isFinite(child.yRot) && Float.isFinite(child.zRot),
                        ctx + ": non-finite child rot");
            }
        }
    }
}
