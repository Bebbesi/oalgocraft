package com.latexcraft.v2.mob.v8.boss;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v8.boss.client.ObsidianEclipseArchonModel;
import com.latexcraft.v2.mob.v8.boss.client.ObsidianEclipseArchonRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Pattern;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Boss 9: {@code latexcraft:obsidian_eclipse_archon}.
 */
class ObsidianEclipseArchonTest {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void combatStatsPhase2ThresholdSlashArcVortexPullAndMeteorSplashPassWithNaNSafety() {
        assertEquals("obsidian_eclipse_archon", ObsidianEclipseArchonEntity.ENTITY_ID);
        assertEquals("archon_eclipse_halo", ObsidianEclipseArchonMath.TROPHY_ID);
        assertEquals(500.0, ObsidianEclipseArchonMath.MAX_HEALTH, 1.0E-6);
        assertEquals(14.0, ObsidianEclipseArchonMath.ARMOR, 1.0E-6);
        assertEquals(6.0, ObsidianEclipseArchonMath.ARMOR_TOUGHNESS, 1.0E-6);
        assertEquals(0.92, ObsidianEclipseArchonMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(15.0, ObsidianEclipseArchonMath.ATTACK_DAMAGE, 1.0E-6);
        assertEquals(2.0F, ObsidianEclipseArchonMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(3.4F, ObsidianEclipseArchonMath.HITBOX_HEIGHT, 1.0E-6F);

        assertFalse(ObsidianEclipseArchonMath.isPhase2ThresholdReached(0.51F));
        assertTrue(ObsidianEclipseArchonMath.isPhase2ThresholdReached(0.50F));
        assertFalse(ObsidianEclipseArchonMath.isPhase2ThresholdReached(0.0F));
        assertFalse(ObsidianEclipseArchonMath.isPhase2ThresholdReached(Float.NaN));

        // Twin Solar-Rose Scythe Slash 150-degree arc along +Z forward
        assertTrue(ObsidianEclipseArchonMath.isInSolarRoseSlashArc(0.0, 5.5, 0.0, 1.0, 9.0));
        assertTrue(ObsidianEclipseArchonMath.isInSolarRoseSlashArc(4.8, 5.0, 0.0, 1.0, 9.0));
        assertFalse(ObsidianEclipseArchonMath.isInSolarRoseSlashArc(0.0, -5.0, 0.0, 1.0, 9.0));
        assertFalse(ObsidianEclipseArchonMath.isInSolarRoseSlashArc(0.0, 10.5, 0.0, 1.0, 9.0));
        assertFalse(ObsidianEclipseArchonMath.isInSolarRoseSlashArc(Double.NaN, 3.0, 0.0, 1.0, 9.0));
        assertTrue(ObsidianEclipseArchonMath.computeSolarRoseSlashDamage(true)
                > ObsidianEclipseArchonMath.computeSolarRoseSlashDamage(false));

        // Eclipse Gravity Vortex pull scales with distance & KB resistance, zero outside 14m
        double pullLight = ObsidianEclipseArchonMath.computeEclipseVortexPullSpeed(6.0, 0.0);
        double pullHeavy = ObsidianEclipseArchonMath.computeEclipseVortexPullSpeed(6.0, 0.90);
        assertTrue(pullLight > pullHeavy && pullHeavy > 0.05);
        assertEquals(0.0, ObsidianEclipseArchonMath.computeEclipseVortexPullSpeed(16.0, 0.0));
        assertEquals(0.0, ObsidianEclipseArchonMath.computeEclipseVortexPullSpeed(Double.NaN, 0.0));

        // Twilight Meteor Barrage radial splash
        float meteorCenter = ObsidianEclipseArchonMath.computeMeteorSplashDamage(0.5);
        float meteorEdge = ObsidianEclipseArchonMath.computeMeteorSplashDamage(4.0);
        assertTrue(meteorCenter > meteorEdge && meteorEdge >= ObsidianEclipseArchonMath.METEOR_MIN_DAMAGE);
        assertEquals(0.0F, ObsidianEclipseArchonMath.computeMeteorSplashDamage(5.0));
        assertEquals(0.0F, ObsidianEclipseArchonMath.computeMeteorSplashDamage(Double.POSITIVE_INFINITY));
        assertEquals(ObsidianEclipseArchonMath.METEOR_WAVE_COUNT, ObsidianEclipseArchonMath.METEOR_OFFSET_X.length);
        assertEquals(ObsidianEclipseArchonMath.METEOR_WAVE_COUNT, ObsidianEclipseArchonMath.METEOR_OFFSET_Z.length);
    }

    @Test
    void modelBakes29ArticulatedBonesAndAnimatesWingsHaloBladesAndStreamersAcross240Ticks() {
        assertEquals("latexcraft:obsidian_eclipse_archon", ObsidianEclipseArchonModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ObsidianEclipseArchonModel.LAYER_LOCATION.layer());
        assertTrue(ObsidianEclipseArchonModel.ARTICULATED_BONE_COUNT >= 26);

        ModelPart root = ObsidianEclipseArchonModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        // root + 29 articulated bones = 30 total ModelParts
        int articulatedBones = root.getAllParts().size() - 1;
        assertEquals(ObsidianEclipseArchonModel.ARTICULATED_BONE_COUNT, articulatedBones,
                "Expected exact 29 articulated bones (excluding synthetic root)");

        ObsidianEclipseArchonModel model = new ObsidianEclipseArchonModel(root);
        ObsidianEclipseArchonRenderState state = new ObsidianEclipseArchonRenderState();

        float minArm = Float.POSITIVE_INFINITY, maxArm = Float.NEGATIVE_INFINITY;
        float minWing = Float.POSITIVE_INFINITY, maxWing = Float.NEGATIVE_INFINITY;
        float minBlade = Float.POSITIVE_INFINITY, maxBlade = Float.NEGATIVE_INFINITY;
        float maxHaloSpin = 0.0F;
        float[] streamerMin = {Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY, Float.POSITIVE_INFINITY};
        float[] streamerMax = {Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY, Float.NEGATIVE_INFINITY};

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.42F;
            state.walkAnimationSpeed = (tick % 60 < 35) ? 0.90F : 0.15F;
            state.phase2Eclipse = (tick >= 100);
            state.vortexActive = (tick >= 125 && tick < 175);
            state.windupProgress = (tick >= 28 && tick < 40) ? (tick - 28) / 12.0F : 0.0F;
            state.slashProgress = (tick >= 40 && tick < 62) ? (tick - 40) / 22.0F : 0.0F;
            state.roarProgress = (tick >= 100 && tick < 134) ? (tick - 100) / 34.0F : 0.0F;
            state.meteorProgress = (tick >= 180 && tick < 206) ? (tick - 180) / 26.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.08) * 40.0F;
            state.xRot = (float) Math.cos(tick * 0.07) * 18.0F;
            state.deathTime = (tick >= 216) ? (tick - 216) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "archon tick=" + tick);

            if (tick < 216) {
                minArm = Math.min(minArm, model.getArmLeftUpper().xRot);
                maxArm = Math.max(maxArm, model.getArmLeftUpper().xRot);
                minWing = Math.min(minWing, model.getWingLeftRoot().yRot);
                maxWing = Math.max(maxWing, model.getWingLeftRoot().yRot);
                minBlade = Math.min(minBlade, model.getBladeLeft().xRot);
                maxBlade = Math.max(maxBlade, model.getBladeLeft().xRot);
                maxHaloSpin = Math.max(maxHaloSpin, Math.abs(model.getEclipseHalo().zRot));
                for (int i = 0; i < ObsidianEclipseArchonModel.STREAMER_COUNT; i++) {
                    float sx = model.getStreamer(i).xRot;
                    streamerMin[i] = Math.min(streamerMin[i], sx);
                    streamerMax[i] = Math.max(streamerMax[i], sx);
                }
            }
        }

        assertTrue((maxArm - minArm) > 1.8F, "Scythe arms must execute wide slashes & meteor casts");
        assertTrue((maxWing - minWing) > 0.7F, "Articulated eclipse wings must flap and flare cleanly");
        assertTrue((maxBlade - minBlade) > 0.9F, "Twin crescent blades must swing dynamically");
        assertTrue(maxHaloSpin > 1.5F, "Floating eclipse halo must rotate smoothly");
        for (int i = 0; i < ObsidianEclipseArchonModel.STREAMER_COUNT; i++) {
            assertTrue((streamerMax[i] - streamerMin[i]) > 0.5F, "Streamer " + i + " must ripple");
        }

        // NaN / Infinity resilience check
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.slashProgress = Float.NEGATIVE_INFINITY;
        state.meteorProgress = Float.NaN;
        state.roarProgress = Float.POSITIVE_INFINITY;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "archon NaN resilience");
    }

    @Test
    void entityAndClientEnforceBossBarCleanupChunkGuardsZeroGcAndCachedEmissiveRenderType() throws Exception {
        Constructor<?> ctor = ObsidianEclipseArchonEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = ObsidianEclipseArchonEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path entitySrcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/ObsidianEclipseArchonEntity.java");
        assertNoBom(entitySrcPath);
        String src = Files.readString(entitySrcPath, StandardCharsets.UTF_8);

        assertFalse(src.contains("net.minecraft.client."), "Boss entity must remain dedicated-server safe");
        assertFalse(src.contains("SoundEvents."), "Boss entity must use custom ModSoundsV2 SFX only");
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocations in boss hot paths");
        assertFalse(src.contains(".subtract("), "Use scalar math instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Use scalar math instead of Vec3.scale");
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("stalePlayersScratch"));
        assertTrue(src.contains("validTargetPredicate"));
        assertTrue(src.contains("scratchMeteorPos"));
        assertTrue(src.contains("hasChunk("));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));

        Path layerPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/client/ObsidianEclipseArchonEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("),
                "RenderTypes.eyes(...) must be cached in constructor, never allocated per frame");

        Path modelPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v8/boss/client/ObsidianEclipseArchonModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void textures128x128BlissAntiBloomAndMc264BossLootTableAreValid() throws IOException {
        Path v8TexDir = assetsRoot.resolve("textures/entity/v8");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = v8TexDir.resolve("obsidian_eclipse_archon" + suf);
            assertTrue(Files.isRegularFile(p), "Missing boss texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth(), p.getFileName() + " width must be 128");
            assertEquals(128, img.getHeight(), p.getFileName() + " height must be 128");

            int lit = 0;
            int maxRgb = 0;
            int transparentRgbLeaks = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a == 0) {
                        if (r != 0 || g != 0 || b != 0) {
                            transparentRgbLeaks++;
                        }
                    } else {
                        lit++;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertEquals(0, transparentRgbLeaks, "Transparent RGB leaks in " + p.getFileName());
            assertTrue(lit >= (suf.equals(".png") ? 3500 : 400),
                    "Too few lit pixels in " + p.getFileName() + ": " + lit);
            assertTrue(maxRgb <= 232, "Bliss bloom safety violated in " + p.getFileName() + ": maxRGB=" + maxRgb);
        }

        // Native MC 26.4 singular loot table dropping latexcraft:archon_eclipse_halo
        Path lootPath = dataRoot.resolve("loot_table/entities/obsidian_eclipse_archon.json");
        assertTrue(Files.isRegularFile(lootPath), "Missing Boss 9 loot table: " + lootPath);
        assertNoBom(lootPath);
        String lootRaw = Files.readString(lootPath, StandardCharsets.UTF_8);
        assertFalse(lootRaw.contains("\"functions\""), "MC 26.4 forbids plural 'functions'");
        assertFalse(lootRaw.contains("\"conditions\""), "MC 26.4 forbids plural 'conditions'");
        assertFalse(lootRaw.contains("latex_tree_seeds"), "Boss loot must never contain latex_tree_seeds");

        JsonObject loot = JsonParser.parseString(lootRaw).getAsJsonObject();
        assertEquals("minecraft:entity", loot.get("type").getAsString());
        assertEquals("latexcraft:entities/obsidian_eclipse_archon", loot.get("random_sequence").getAsString());

        boolean dropsTrophy = false;
        for (JsonElement poolEl : loot.getAsJsonArray("pools")) {
            for (JsonElement entryEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                if ("latexcraft:archon_eclipse_halo".equals(entryEl.getAsJsonObject().get("name").getAsString())) {
                    dropsTrophy = true;
                }
            }
        }
        assertTrue(dropsTrophy, "Boss 9 loot table must drop latexcraft:archon_eclipse_halo");
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    context + ": non-finite translation on part");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    context + ": non-finite rotation on part");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    context + ": non-finite scale on part");
        }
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
