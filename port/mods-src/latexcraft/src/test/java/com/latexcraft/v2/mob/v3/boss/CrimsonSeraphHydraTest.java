package com.latexcraft.v2.mob.v3.boss;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.boss.client.CrimsonSeraphHydraModel;
import com.latexcraft.v2.mob.v3.boss.client.CrimsonSeraphHydraRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone verification suite for Boss 4: {@code latexcraft:crimson_seraph_hydra}.
 *
 * <p>Validates 2-phase combat math, boss persistence &amp; {@code ServerBossEvent} invariants,
 * articulated 3-head + twin-feathered-wing + 6-whip-tentacle model baking &amp; 220-tick finite
 * animations, {@code 128×128} diffuse/emissive textures, and MC 26.4 loot table schema.
 */
class CrimsonSeraphHydraTest {

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModule() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void modelBakesAllThreeHeadsTwinWingsSeraphHaloAndSixThreeSegmentWhipTentacles() {
        ModelPart root = CrimsonSeraphHydraModel.createBodyLayer().bakeRoot();
        assertNotNull(root);

        CrimsonSeraphHydraModel<CrimsonSeraphHydraRenderState> model = new CrimsonSeraphHydraModel<>(root);
        assertNotNull(model.getPelvis());
        assertNotNull(model.getTorso());
        assertNotNull(model.getSeraphHalo());
        assertNotNull(model.getWingLeftBase());
        assertNotNull(model.getWingRightBase());

        // Verify all 3 articulated heads & jaws
        for (int h = 0; h < 3; h++) {
            assertNotNull(model.getHead(h), "Missing hydra head " + h);
            assertNotNull(model.getJaw(h), "Missing hydra jaw " + h);
        }

        // Verify all 6 trailing 3-segment whip-tentacles (18 whip bones)
        for (int w = 0; w < 6; w++) {
            ModelPart base = model.getWhipBase(w);
            assertNotNull(base, "Missing whip base " + w);
            ModelPart mid = base.getChild("whip_" + (w + 1) + "_mid");
            assertNotNull(mid, "Missing whip mid " + w);
            assertNotNull(mid.getChild("whip_" + (w + 1) + "_tip"), "Missing whip tip " + w);
        }
    }

    @Test
    void animationsProduceFiniteKinematicsAcross220TicksAndAllCombatStates() {
        ModelPart root = CrimsonSeraphHydraModel.createBodyLayer().bakeRoot();
        CrimsonSeraphHydraModel<CrimsonSeraphHydraRenderState> model = new CrimsonSeraphHydraModel<>(root);
        CrimsonSeraphHydraRenderState state = new CrimsonSeraphHydraRenderState();

        int[] states = {
                CrimsonSeraphHydraMath.ACTION_IDLE,
                CrimsonSeraphHydraMath.ACTION_WING_GUST,
                CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE,
                CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA,
                CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT,
                CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE
        };

        for (int tick = 0; tick < 220; tick++) {
            state.ageInTicks = tick;
            state.yRot = (tick % 80) - 40.0F;
            state.xRot = ((tick * 3) % 40) - 20.0F;
            state.walkAnimationPos = tick * 0.25F;
            state.walkAnimationSpeed = (tick % 10) / 10.0F;
            state.phaseIndex = tick >= 110 ? 1 : 0;
            state.actionState = states[tick % states.length];
            state.actionProgress = (tick % 20) / 20.0F;
            state.activeHeadSlot = (tick % 3) + 1;
            state.roarProgress = (tick % 30 < 10) ? ((tick % 30) / 10.0F) : 0.0F;
            state.hoverBlend = state.actionState >= CrimsonSeraphHydraMath.ACTION_HOVER_ASCENT ? 1.0F : 0.0F;
            state.deathTime = tick >= 200 ? (tick - 200) : 0.0F;

            model.setupAnim(state);
            assertPartFinite(model.getPelvis());
            assertPartFinite(model.getTorso());
            assertPartFinite(model.getSeraphHalo());
            assertPartFinite(model.getWingLeftBase());
            assertPartFinite(model.getWingRightBase());
            for (int h = 0; h < 3; h++) {
                assertPartFinite(model.getHead(h));
                assertPartFinite(model.getJaw(h));
            }
            for (int w = 0; w < 6; w++) {
                assertPartFinite(model.getWhipBase(w));
            }
        }

        // Verify distinct triple-bite jaw snap for active center head vs idle
        model.resetPose();
        model.setupHydraAnim(10.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0, CrimsonSeraphHydraMath.ACTION_IDLE, 0.0F, 0, 0.0F, 0.0F, 0.0F);
        float idleCenterJaw = model.getJaw(1).xRot;
        model.resetPose();
        model.setupHydraAnim(10.0F, 0.0F, 0.0F, 0.0F, 0.0F, 0, CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE, 0.50F, 2, 0.0F, 0.0F, 0.0F);
        float bitingCenterJaw = model.getJaw(1).xRot;
        assertTrue(bitingCenterJaw > idleCenterJaw + 0.4F, "Center head jaw must open sharply on active triple-bite");

        // Verify NaN/Infinity resilience
        model.resetPose();
        model.setupHydraAnim(Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY, 0.0F, Float.NaN, 1,
                CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA, Float.NaN, 2, Float.NaN, Float.NaN, Float.NaN);
        assertPartFinite(model.getTorso());
        assertPartFinite(model.getSeraphHalo());
    }

    @Test
    void bossMathAttributesPhasesAndHoverEnvelopeHold() {
        assertEquals(350.0, CrimsonSeraphHydraMath.MAX_HEALTH, 1.0e-6);
        assertEquals(0.85, CrimsonSeraphHydraMath.KNOCKBACK_RESISTANCE, 1.0e-6);
        assertEquals("crimson_seraph_hydra", CrimsonSeraphHydraMath.ENTITY_ID);
        assertEquals("latexcraft:crimson_seraph_halo", CrimsonSeraphHydraMath.TROPHY_ITEM_ID);

        // Phase threshold strictly < 50% HP
        assertEquals(0, CrimsonSeraphHydraMath.phaseIndexForHealth(350.0F, 350.0F));
        assertEquals(0, CrimsonSeraphHydraMath.phaseIndexForHealth(175.0F, 350.0F));
        assertEquals(1, CrimsonSeraphHydraMath.phaseIndexForHealth(174.9F, 350.0F));
        assertTrue(CrimsonSeraphHydraMath.didEscalateToPhase2(0, 1));
        assertFalse(CrimsonSeraphHydraMath.didEscalateToPhase2(1, 1));

        // Triple-bite head sequence: Left (1) -> Right (3) -> Center Alpha (2)
        assertEquals(1, CrimsonSeraphHydraMath.activeHeadForTripleBiteTick(0));
        assertEquals(3, CrimsonSeraphHydraMath.activeHeadForTripleBiteTick(7));
        assertEquals(2, CrimsonSeraphHydraMath.activeHeadForTripleBiteTick(14));
        assertTrue(CrimsonSeraphHydraMath.tripleBiteDamage(1, 2) > CrimsonSeraphHydraMath.tripleBiteDamage(0, 1));

        // Radial falloff & safe hover clamping
        assertEquals(15.0F, CrimsonSeraphHydraMath.radialFalloffDamage(15.0F, 0.0, 10.0), 1.0e-5F);
        assertTrue(CrimsonSeraphHydraMath.radialFalloffDamage(15.0F, 10.0, 10.0) > 5.0F);
        assertEquals(0.0F, CrimsonSeraphHydraMath.radialFalloffDamage(15.0F, 10.5, 10.0), 1.0e-5F);

        double hovered = CrimsonSeraphHydraMath.clampHoverTargetY(70.0, 0.0, 256.0);
        assertTrue(hovered >= 72.5 && hovered <= 80.0, "Hover target Y out of band: " + hovered);
        double clampedCeiling = CrimsonSeraphHydraMath.clampHoverTargetY(252.0, 0.0, 256.0);
        assertTrue(clampedCeiling <= 252.0, "Hover must never exceed world build ceiling: " + clampedCeiling);
    }

    @Test
    void bossEntitySourceEnforcesBossBarPersistenceSyncGuardsAndServerSafety() throws IOException {
        Path entitySrc = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v3/boss/CrimsonSeraphHydraEntity.java");
        String code = Files.readString(entitySrc, StandardCharsets.UTF_8);

        assertFalse(code.contains("net.minecraft.client"), "Entity class must be 100% dedicated-server safe");
        assertTrue(code.contains("BossEvent.BossBarColor.RED"), "Must use RED boss bar color");
        assertTrue(code.contains("BossEvent.BossBarOverlay.NOTCHED_10"), "Must use NOTCHED_10 boss bar overlay");
        assertTrue(code.contains("public boolean removeWhenFarAway(double"), "Must override removeWhenFarAway -> false");
        assertTrue(code.contains("clearBossBar()"), "Must clear boss bar on death/removal");
        assertTrue(code.contains("ValueOutput") && code.contains("ValueInput"), "Must persist boss state via MC 26.4 codecs");
        assertTrue(code.contains("if (this.entityData.get(key) != value)"), "All entityData writes must be change-guarded");
    }

    @Test
    void texturesAre128x128WithRichContrastAndBlissCalibratedEmissive() throws IOException {
        Path diffPath = assetsRoot.resolve("textures/entity/v3/crimson_seraph_hydra.png");
        Path emisPath = assetsRoot.resolve("textures/entity/v3/crimson_seraph_hydra_emissive.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing diffuse texture: " + diffPath);
        assertTrue(Files.isRegularFile(emisPath), "Missing emissive texture: " + emisPath);

        BufferedImage diff = ImageIO.read(diffPath.toFile());
        BufferedImage emis = ImageIO.read(emisPath.toFile());
        assertEquals(128, diff.getWidth());
        assertEquals(128, diff.getHeight());
        assertEquals(128, emis.getWidth());
        assertEquals(128, emis.getHeight());

        int litPx = 0;
        int maxChannel = 0;
        for (int y = 0; y < 128; y++) {
            for (int x = 0; x < 128; x++) {
                int argb = emis.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                if (a > 0) {
                    litPx++;
                    maxChannel = Math.max(maxChannel, Math.max((argb >>> 16) & 0xFF, Math.max((argb >>> 8) & 0xFF, argb & 0xFF)));
                }
            }
        }
        assertTrue(litPx >= 20 && litPx <= 600, "Emissive pixel budget should be crisp and sparse (20..600 px), got " + litPx);
        assertTrue(maxChannel <= 252, "Emissive peak channel must stay <= 252 for Bliss bloom safety, got " + maxChannel);
    }

    @Test
    void lootTableIsValidMc264DropsCrimsonSeraphHaloAndExcludesBossSeeds() throws IOException {
        Path lootPath = dataRoot.resolve("loot_table/entities/crimson_seraph_hydra.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing loot table: " + lootPath);
        String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
        assertFalse(raw.startsWith("\uFEFF"), "Unexpected UTF-8 BOM in loot table");
        assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive latex_tree_seeds must not leak into hydra loot");
        assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                "MC 26.4 loot tables must use singular 'modifier'/'condition', never legacy 'functions'/'conditions'");

        JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", obj.get("type").getAsString());
        assertEquals("latexcraft:entities/crimson_seraph_hydra", obj.get("random_sequence").getAsString());

        boolean dropsHalo = false;
        JsonArray pools = obj.getAsJsonArray("pools");
        assertTrue(pools.size() >= 4, "Expected rich multi-pool boss loot table");
        for (JsonElement pEl : pools) {
            for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                if ("latexcraft:crimson_seraph_halo".equals(eEl.getAsJsonObject().get("name").getAsString())) {
                    dropsHalo = true;
                }
            }
        }
        assertTrue(dropsHalo, "Loot table must guarantee latexcraft:crimson_seraph_halo trophy drop");
    }

    private static void assertPartFinite(ModelPart part) {
        for (float v : List.of(part.x, part.y, part.z, part.xRot, part.yRot, part.zRot, part.xScale, part.yScale, part.zScale)) {
            assertTrue(Float.isFinite(v), "Non-finite ModelPart transform value: " + v);
        }
    }
}
