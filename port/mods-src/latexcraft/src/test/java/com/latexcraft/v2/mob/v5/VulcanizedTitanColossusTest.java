package com.latexcraft.v2.mob.v5;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusEntity;
import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusMath;
import com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusModel;
import com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusRenderState;
import com.latexcraft.v2.mob.v5.boss.client.VulcanizedTitanColossusRenderer;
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
 * Standalone verification suite for Wave v1.0.63 Boss 6:
 * {@code latexcraft:vulcanized_titan_colossus}.
 */
class VulcanizedTitanColossusTest {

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
    void colossusModelBakesAnimatesAll12TendrilBonesAndSurvivesNaNsAcross220Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "vulcanized_titan_colossus"),
                VulcanizedTitanColossusModel.LAYER_LOCATION.model());
        assertEquals("main", VulcanizedTitanColossusModel.LAYER_LOCATION.layer());

        LayerDefinition def = VulcanizedTitanColossusModel.createBodyLayer();
        ModelPart root = def.bakeRoot();
        VulcanizedTitanColossusModel model = new VulcanizedTitanColossusModel(root);

        // Verify all 12 articulated magma-pipe tendril bones exist
        ModelPart torso = root.getChild("pelvis").getChild("torso");
        for (String prefix : List.of("tendril_ul", "tendril_ur", "tendril_ll", "tendril_lr")) {
            ModelPart s0 = torso.getChild(prefix + "_s0");
            ModelPart s1 = s0.getChild(prefix + "_s1");
            ModelPart s2 = s1.getChild(prefix + "_s2");
            assertNotNull(s2);
        }

        VulcanizedTitanColossusRenderState state = new VulcanizedTitanColossusRenderState();
        float minArmX = Float.POSITIVE_INFINITY;
        float maxArmX = Float.NEGATIVE_INFINITY;
        float minFistY = Float.POSITIVE_INFINITY;
        float maxFistY = Float.NEGATIVE_INFINITY;
        float minTendrilTip = Float.POSITIVE_INFINITY;
        float maxTendrilTip = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 220; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.walkAnimationPos = tick * 0.4F;
            state.walkAnimationSpeed = (tick < 50) ? 0.9F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.05) * 30.0F;
            state.xRot = (float) Math.cos(tick * 0.04) * 18.0F;
            state.bossPhase = (tick >= 120) ? VulcanizedTitanColossusMath.PHASE_2_MELTDOWN : VulcanizedTitanColossusMath.PHASE_1_SIEGE;

            if (tick >= 50 && tick < 90) {
                state.attackState = VulcanizedTitanColossusMath.ATTACK_FISSURE_SLAM;
                state.attackProgress = (tick - 50) / 40.0F;
            } else if (tick >= 90 && tick < 120) {
                state.attackState = VulcanizedTitanColossusMath.ATTACK_MOLTEN_SHOCKWAVE;
                state.attackProgress = (tick - 90) / 30.0F;
            } else if (tick >= 120 && tick < 170) {
                state.attackState = VulcanizedTitanColossusMath.ATTACK_MELTDOWN_RINGS;
                state.attackProgress = (tick - 120) / 50.0F;
            } else {
                state.attackState = VulcanizedTitanColossusMath.ATTACK_IDLE;
                state.attackProgress = 0.0F;
            }
            state.punchProgress = (tick >= 170 && tick < 190) ? (tick - 170) / 20.0F : 0.0F;
            state.punchLeft = (tick % 2 == 0);
            state.deathTime = (tick >= 195) ? (tick - 195) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "colossus tick=" + tick);

            ModelPart armL = torso.getChild("arm_left");
            ModelPart fistL = armL.getChild("forearm_left").getChild("fist_left");
            ModelPart tTip = torso.getChild("tendril_ul_s0").getChild("tendril_ul_s1").getChild("tendril_ul_s2");
            minArmX = Math.min(minArmX, armL.xRot);
            maxArmX = Math.max(maxArmX, armL.xRot);
            minFistY = Math.min(minFistY, fistL.y);
            maxFistY = Math.max(maxFistY, fistL.y);
            minTendrilTip = Math.min(minTendrilTip, tTip.xRot);
            maxTendrilTip = Math.max(maxTendrilTip, tTip.xRot);
        }

        assertTrue(maxArmX - minArmX > 2.2F, "Expected sweeping tectonic slam arm arc");
        assertTrue(maxFistY - minFistY > 2.5F, "Expected hydraulic piston fist telescoping recoil");
        assertTrue(maxTendrilTip - minTendrilTip > 0.45F, "Expected multi-harmonic magma-pipe tendril articulation");

        // Adversarial NaN/Inf render-state defense
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NEGATIVE_INFINITY;
        state.attackProgress = Float.NaN;
        state.punchProgress = Float.POSITIVE_INFINITY;
        state.deathTime = 0.0F;
        model.setupAnim(state);
        assertAllPartsFinite(root, "colossus NaN defense");
    }

    @Test
    void bossStatsPhaseMathZeroGcAndLifecycleCleanupPass() throws ReflectiveOperationException, IOException {
        assertEquals(460.0, VulcanizedTitanColossusMath.MAX_HEALTH, 0.001);
        assertEquals(14.0, VulcanizedTitanColossusMath.ARMOR, 0.001);
        assertEquals(6.0, VulcanizedTitanColossusMath.ARMOR_TOUGHNESS, 0.001);
        assertEquals(0.95, VulcanizedTitanColossusMath.KNOCKBACK_RESISTANCE, 0.001);
        assertEquals(15.0, VulcanizedTitanColossusMath.ATTACK_DAMAGE, 0.001);
        assertEquals(4.2F, VulcanizedTitanColossusMath.HITBOX_HEIGHT, 0.001F);

        assertEquals(VulcanizedTitanColossusMath.PHASE_1_SIEGE, VulcanizedTitanColossusMath.phaseForHealth(460.0F, 460.0F));
        assertEquals(VulcanizedTitanColossusMath.PHASE_1_SIEGE, VulcanizedTitanColossusMath.phaseForHealth(230.0F, 460.0F));
        assertEquals(VulcanizedTitanColossusMath.PHASE_2_MELTDOWN, VulcanizedTitanColossusMath.phaseForHealth(229.0F, 460.0F));

        assertTrue(VulcanizedTitanColossusMath.isInsideFissureCorridor(0.0, 8.0, 0.0, 1.0));
        assertFalse(VulcanizedTitanColossusMath.isInsideFissureCorridor(6.0, 8.0, 0.0, 1.0));
        assertFalse(VulcanizedTitanColossusMath.isInsideFissureCorridor(0.0, -8.0, 0.0, 1.0));
        assertTrue(VulcanizedTitanColossusMath.isInsideSeismicRingBand(6.0, VulcanizedTitanColossusMath.RING_2_RADIUS));
        assertFalse(VulcanizedTitanColossusMath.isInsideSeismicRingBand(1.0, VulcanizedTitanColossusMath.RING_2_RADIUS));

        Method createAttrs = VulcanizedTitanColossusEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Constructor<?> eCtor = VulcanizedTitanColossusEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(eCtor.getModifiers()));

        Constructor<?> rCtor = VulcanizedTitanColossusRenderer.class.getConstructor(EntityRendererProvider.Context.class);
        assertTrue(Modifier.isPublic(rCtor.getModifiers()));

        // Boss lifecycle cleanup & zero-GC hygiene
        Path bossSrcPath = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v5/boss/VulcanizedTitanColossusEntity.java");
        String src = Files.readString(bossSrcPath, StandardCharsets.UTF_8);
        assertTrue(src.contains("BossEvent.BossBarColor.RED") && src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("public boolean removeWhenFarAway("));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("stalePlayersScratch.clear()"));
        assertTrue(src.contains("this.hostileTargetPredicate"));
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocation in boss hot paths");
        assertFalse(src.contains(".subtract("), "Scalar math required instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Scalar math required instead of Vec3.scale");

        Path rendererPath = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v5/boss/client/VulcanizedTitanColossusRenderer.java");
        String rSrc = Files.readString(rendererPath, StandardCharsets.UTF_8);
        assertTrue(rSrc.contains("private static final RenderType EMISSIVE_RENDER_TYPE"),
                "Renderer must cache RenderTypes.eyes(...)");
    }

    @Test
    void textures128x128BlissSafeAndLootTableNativeMc264DroppingVulcanHeart() throws IOException {
        for (String suffix : List.of(".png", "_emissive.png")) {
            Path tex = assetsRoot.resolve("textures/entity/v5/vulcanized_titan_colossus" + suffix);
            assertTrue(Files.isRegularFile(tex), "Missing texture: " + tex);
            BufferedImage img = ImageIO.read(tex.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth());
            assertEquals(128, img.getHeight());

            int lit = 0;
            int maxRgb = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        lit++;
                        maxRgb = Math.max(maxRgb, Math.max((argb >>> 16) & 0xFF, Math.max((argb >>> 8) & 0xFF, argb & 0xFF)));
                    }
                }
            }
            assertTrue(lit >= 100);
            if (suffix.contains("emissive")) {
                assertTrue(maxRgb <= 232, "Emissive maxRGB must be <= 232, got " + maxRgb);
            }
        }

        Path loot = dataRoot.resolve("loot_table/entities/vulcanized_titan_colossus.json");
        byte[] raw = Files.readAllBytes(loot);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden");
        String txt = new String(raw, StandardCharsets.UTF_8);
        assertFalse(txt.contains("\"functions\""), "Native MC 26.4 uses singular 'modifier', never plural 'functions'");
        assertFalse(txt.contains("\"conditions\""), "Native MC 26.4 uses singular 'condition', never plural 'conditions'");
        assertFalse(txt.contains("latex_tree_seeds"), "Boss seeds forbidden outside Leviathan");

        JsonObject obj = JsonParser.parseString(txt).getAsJsonObject();
        assertEquals("minecraft:entity", obj.get("type").getAsString());
        assertEquals("latexcraft:entities/vulcanized_titan_colossus", obj.get("random_sequence").getAsString());
        boolean dropsHeart = false;
        JsonArray pools = obj.getAsJsonArray("pools");
        assertTrue(pools.size() >= 4);
        for (JsonElement pEl : pools) {
            for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                String item = eEl.getAsJsonObject().get("name").getAsString();
                if ("latexcraft:colossus_vulcan_heart".equals(item)) {
                    dropsHeart = true;
                } else if (item.startsWith("latexcraft:")) {
                    String id = item.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")),
                            "Unknown latexcraft loot item: " + item);
                }
            }
        }
        assertTrue(dropsHeart, "Boss 6 must drop latexcraft:colossus_vulcan_heart");
    }

    private static void assertAllPartsFinite(ModelPart root, String ctx) {
        for (ModelPart p : root.getAllParts()) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z), ctx + ": non-finite pos");
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot), ctx + ": non-finite rot");
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale), ctx + ": non-finite scale");
        }
    }
}
