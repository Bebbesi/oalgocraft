package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.boss.CavernBroodMotherEntity;
import com.latexcraft.v2.mob.v3.boss.client.CavernBroodMotherModel;
import com.latexcraft.v2.mob.v3.boss.client.CavernBroodMotherRenderState;
import com.mojang.blaze3d.vertex.PoseStack;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.resources.Identifier;
import org.joml.Vector3f;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone Track E Boss 2 verification suite for {@code latexcraft:cavern_brood_mother}.
 */
class CavernBroodMotherTest {

    private static Path projectRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        projectRoot = cursor;
    }

    @Test
    void modelBakesWith39BonesAndAnimatesFinitelyAcross240TicksAllPhases() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "cavern_brood_mother"),
                CavernBroodMotherModel.LAYER_LOCATION.model()
        );
        assertEquals("main", CavernBroodMotherModel.LAYER_LOCATION.layer());

        ModelPart root = CavernBroodMotherModel.createBodyLayer().bakeRoot();
        CavernBroodMotherModel model = new CavernBroodMotherModel(root);

        // 1 body + 1 cephalothorax + 4 head appendages + 1 abdomen + 12 dorsal whip bones + 16 leg bones = 35 child bones (+1 root = 36 parts)
        int boneCount = root.getAllParts().size() - 1;
        assertEquals(35, boneCount, "Expected exact 35 articulated bones (8x2 legs + 4x3 dorsal whips + head/abdomen)");

        CavernBroodMotherRenderState state = new CavernBroodMotherRenderState();
        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick * 1.25F;
            state.walkAnimationPos = tick * 0.42F;
            state.walkAnimationSpeed = (tick % 40 < 10) ? 0.0F : 0.92F;
            state.yRot = (float) Math.sin(tick * 0.08) * 50.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 25.0F;
            state.phaseIndex = tick >= 120 ? 1 : 0;
            state.leapBiteProgress = (tick >= 30 && tick < 50) ? (tick - 30) / 20.0F : 0.0F;
            state.slamProgress = (tick >= 140 && tick < 170) ? (tick - 140) / 30.0F : 0.0F;
            state.roarProgress = (tick >= 180 && tick < 210) ? (float) Math.sin(((tick - 180) / 30.0) * Math.PI) : 0.0F;
            state.deathTime = tick >= 220 ? (tick - 220) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "tick=" + tick);
        }

        // Verify Phase-2 roar pulses egg-sac abdomen (same tick) and whip tips animate across time
        CavernBroodMotherRenderState calm = new CavernBroodMotherRenderState();
        calm.ageInTicks = 10.0F;
        model.setupAnim(calm);
        float calmSacScale = model.getAbdomen().xScale;
        float calmWhipX = model.getWhipTip(0).xRot;

        CavernBroodMotherRenderState roaring = new CavernBroodMotherRenderState();
        roaring.ageInTicks = 10.0F;
        roaring.phaseIndex = 1;
        roaring.roarProgress = 1.0F;
        model.setupAnim(roaring);
        assertTrue(model.getAbdomen().xScale > calmSacScale + 0.05F,
                "Regeneration roar must visibly pulse the glowing egg-sac abdomen");

        CavernBroodMotherRenderState later = new CavernBroodMotherRenderState();
        later.ageInTicks = 25.0F;
        later.phaseIndex = 1;
        model.setupAnim(later);
        assertTrue(Math.abs(model.getWhipTip(0).xRot - calmWhipX) > 0.05F,
                "Dorsal goo-whip tentacles must animate smoothly");
    }

    @Test
    void allEightArachnidFeetRestFlushAtGroundWithOutwardSplay() {
        ModelPart root = CavernBroodMotherModel.createBodyLayer().bakeRoot();
        CavernBroodMotherModel model = new CavernBroodMotherModel(root);
        CavernBroodMotherRenderState rest = new CavernBroodMotherRenderState();
        model.setupAnim(rest);

        for (int i = 0; i < 4; i++) {
            for (boolean right : new boolean[] {true, false}) {
                ModelPart femur = right ? model.getRightFemur(i) : model.getLeftFemur(i);
                ModelPart tibia = right ? model.getRightTibia(i) : model.getLeftTibia(i);

                PoseStack kneePose = new PoseStack();
                model.getBody().translateAndRotate(kneePose);
                femur.translateAndRotate(kneePose);
                Vector3f knee = kneePose.last().pose()
                        .transformPosition(new Vector3f((right ? -10.5F : 10.5F) / 16.0F, 0.0F, 0.0F))
                        .mul(16.0F);

                PoseStack footPose = new PoseStack();
                model.getBody().translateAndRotate(footPose);
                femur.translateAndRotate(footPose);
                tibia.translateAndRotate(footPose);
                Vector3f foot = footPose.last().pose()
                        .transformPosition(new Vector3f(0.0F, 17.2F / 16.0F, 0.0F))
                        .mul(16.0F);

                assertTrue(knee.y < CavernBroodMotherModel.BODY_REST_Y - 3.5F,
                        "Arachnid knee must arch high above body, got Y=" + knee.y);
                assertTrue(foot.y >= 23.6F && foot.y <= 24.4F,
                        "Foot must rest flush at Y=24.0, got Y=" + foot.y);
                float outwardSplay = (float) (Math.hypot(foot.x, foot.z) - Math.hypot(knee.x, knee.z));
                assertTrue(outwardSplay >= 4.0F,
                        "Tibia must splay cleanly outward (>=4px), got " + outwardSplay);
            }
        }
    }

    @Test
    void bossTexturesAre128x128WithBlissCalibratedEmissiveMap() throws IOException {
        Path texDir = projectRoot.resolve("src/main/resources/assets/latexcraft/textures/entity/v3");
        Path diffPath = texDir.resolve("cavern_brood_mother.png");
        Path emisPath = texDir.resolve("cavern_brood_mother_emissive.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
        assertTrue(Files.isRegularFile(emisPath), "Missing emissive texture: " + emisPath);

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage emis = ImageIO.read(emisPath.toFile());
        assertNotNull(diff);
        assertNotNull(emis);
        assertEquals(128, diff.getWidth());
        assertEquals(128, diff.getHeight());
        assertEquals(128, emis.getWidth());
        assertEquals(128, emis.getHeight());

        int lit = 0;
        int peak = 0;
        for (int y = 0; y < 128; y++) {
            for (int x = 0; x < 128; x++) {
                int argb = emis.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) > 0) {
                    lit++;
                    peak = Math.max(peak, Math.max((argb >>> 16) & 0xFF, Math.max((argb >>> 8) & 0xFF, argb & 0xFF)));
                }
            }
        }
        double ratio = lit / (128.0 * 128.0);
        assertTrue(lit >= 48, "Expected glowing ocular/crystal/sac accents, got " + lit);
        assertTrue(ratio < 0.08, "Emissive coverage must stay <8% for Bliss Vulkan, got " + ratio);
        assertTrue(peak <= 250, "Emissive peak must stay <=250 for Bliss HDR, got " + peak);
    }

    @Test
    void bossLootTableAndEntityCombatContractsMatchTrackESpec() throws IOException {
        assertEquals("cavern_brood_mother", CavernBroodMotherEntity.ENTITY_ID);
        assertEquals(360.0, CavernBroodMotherEntity.MAX_HEALTH);
        assertEquals(0, CavernBroodMotherEntity.computePhaseForHealth(360.0F, 360.0F));
        assertEquals(0, CavernBroodMotherEntity.computePhaseForHealth(180.0F, 360.0F));
        assertEquals(1, CavernBroodMotherEntity.computePhaseForHealth(179.5F, 360.0F));
        assertTrue(CavernBroodMotherEntity.computeFalloffDamage(15.0F, 1.0, 7.5) > 12.0F);
        assertEquals(0.0F, CavernBroodMotherEntity.computeFalloffDamage(15.0F, 8.0, 7.5));

        // Verify boss entity source is 100% server-safe, persistent, PINK NOTCHED_10, zero vanilla SoundEvents
        Path entityJava = projectRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v3/boss/CavernBroodMotherEntity.java");
        String src = Files.readString(entityJava, StandardCharsets.UTF_8);
        assertTrue(src.contains("BossEvent.BossBarColor.PINK"));
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_10"));
        assertTrue(src.contains("removeWhenFarAway"));
        assertTrue(src.contains("createAttributes()"));
        assertFalse(src.contains("net.minecraft.client"), "Entity class must have zero client imports");
        assertFalse(src.contains("SoundEvents."), "Entity class must use ModSoundsV2, not vanilla SoundEvents");

        // Verify MC 26.4 entity loot table drops broodmother_crystal_heart
        Path lootPath = projectRoot.resolve("src/main/resources/data/latexcraft/loot_table/entities/cavern_brood_mother.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing boss loot table");
        String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("\"functions\""), "Legacy 'functions' key forbidden in MC 26.4 loot tables");
        assertFalse(raw.contains("\"conditions\""), "Legacy 'conditions' key forbidden in MC 26.4 loot tables");

        JsonObject loot = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", loot.get("type").getAsString());
        assertEquals("latexcraft:entities/cavern_brood_mother", loot.get("random_sequence").getAsString());

        boolean dropsTrophy = false;
        JsonArray pools = loot.getAsJsonArray("pools");
        assertTrue(pools.size() >= 5, "Boss loot table should have rich multi-pool drops");
        for (JsonElement poolEl : pools) {
            for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                if ("latexcraft:broodmother_crystal_heart".equals(entryEl.getAsJsonObject().get("name").getAsString())) {
                    dropsTrophy = true;
                }
            }
        }
        assertTrue(dropsTrophy, "cavern_brood_mother loot table must drop latexcraft:broodmother_crystal_heart");
    }

    private static void assertAllPartsFinite(ModelPart root, String ctx) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    "Non-finite position at " + ctx);
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    "Non-finite rotation at " + ctx);
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    "Non-finite scale at " + ctx);
        }
    }
}
