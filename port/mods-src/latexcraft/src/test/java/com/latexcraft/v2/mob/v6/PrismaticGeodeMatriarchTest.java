package com.latexcraft.v2.mob.v6;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchEntity;
import com.latexcraft.v2.mob.v6.boss.PrismaticGeodeMatriarchMath;
import com.latexcraft.v2.mob.v6.boss.client.PrismaticGeodeMatriarchModel;
import com.latexcraft.v2.mob.v6.boss.client.PrismaticGeodeMatriarchRenderState;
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
 * Standalone JUnit 5 verification suite for Boss 8:
 * {@code latexcraft:prismatic_geode_matriarch} ("Prismatic Geode Matriarch").
 */
class PrismaticGeodeMatriarchTest {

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
    void combatStatsHitboxPhase2ThresholdsSpikeZoneBeamCorridorAndNovaMathAreValid() {
        assertEquals("prismatic_geode_matriarch", PrismaticGeodeMatriarchEntity.ENTITY_ID);
        assertEquals(450.0, PrismaticGeodeMatriarchMath.MAX_HEALTH, 1.0E-6);
        assertEquals(2.2F, PrismaticGeodeMatriarchMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(3.2F, PrismaticGeodeMatriarchMath.HITBOX_HEIGHT, 1.0E-6F);
        assertEquals(13.0, PrismaticGeodeMatriarchMath.ARMOR, 1.0E-6);
        assertEquals(5.0, PrismaticGeodeMatriarchMath.ARMOR_TOUGHNESS, 1.0E-6);
        assertEquals(0.92, PrismaticGeodeMatriarchMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(14.0, PrismaticGeodeMatriarchMath.ATTACK_DAMAGE, 1.0E-6);

        // Phase 2 transition strictly below 50% HP
        assertFalse(PrismaticGeodeMatriarchMath.isPhase2ThresholdReached(0.50F));
        assertTrue(PrismaticGeodeMatriarchMath.isPhase2ThresholdReached(0.499F));
        assertFalse(PrismaticGeodeMatriarchMath.isPhase2ThresholdReached(0.0F));
        assertFalse(PrismaticGeodeMatriarchMath.isPhase2ThresholdReached(Float.NaN));

        // Crystal-spike ground eruption zone checks
        assertTrue(PrismaticGeodeMatriarchMath.isInCrystalSpikeZone(3.0, 4.0, 5.2));
        assertFalse(PrismaticGeodeMatriarchMath.isInCrystalSpikeZone(4.0, 4.0, 5.2));
        assertFalse(PrismaticGeodeMatriarchMath.isInCrystalSpikeZone(Double.NaN, 0.0, 5.2));

        // 3D Prismatic Beam Corridor hit & dodge geometry
        assertTrue(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                0.0, 0.0, 10.0, 0.0, 0.0, 1.0, 18.0, 1.65));
        assertTrue(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                1.2, 0.5, 12.0, 0.0, 0.0, 1.0, 18.0, 1.65));
        assertFalse(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                2.5, 0.0, 10.0, 0.0, 0.0, 1.0, 18.0, 1.65), "Sidestepped player must dodge beam");
        assertFalse(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                0.0, 0.0, -2.0, 0.0, 0.0, 1.0, 18.0, 1.65), "Behind origin must not hit");
        assertFalse(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                0.0, 0.0, 20.0, 0.0, 0.0, 1.0, 18.0, 1.65), "Beyond max range must not hit");
        assertFalse(PrismaticGeodeMatriarchMath.isInPrismaticBeamCorridor(
                Double.NaN, 0.0, 5.0, 0.0, 0.0, 1.0, 18.0, 1.65));

        // Concentric Geode Shatter Nova: inner hits, annular safe gap = 0, outer hits, far = 0
        assertTrue(PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(2.0) > 12.0F);
        assertEquals(0.0F, PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(5.0));
        assertTrue(PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(7.8) > 10.0F);
        assertEquals(0.0F, PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(12.0));
        assertEquals(0.0F, PrismaticGeodeMatriarchMath.computeGeodeNovaDamage(Double.NaN));

        // Resistance-scaled knockback
        double kbLight = PrismaticGeodeMatriarchMath.computeKnockbackSpeed(1.0, 0.0);
        double kbHeavy = PrismaticGeodeMatriarchMath.computeKnockbackSpeed(1.0, 0.9);
        assertTrue(kbLight > kbHeavy && kbHeavy > 0.0);
        assertEquals(0.0, PrismaticGeodeMatriarchMath.computeKnockbackSpeed(Double.NaN, 0.0));
    }

    @Test
    void modelBakes27ArticulatedBonesAndAnimatesWingsLegsAnd6OrbitingShardsAcross240Ticks() {
        assertEquals("latexcraft:prismatic_geode_matriarch", PrismaticGeodeMatriarchModel.LAYER_LOCATION.model().toString());
        assertEquals("main", PrismaticGeodeMatriarchModel.LAYER_LOCATION.layer());
        assertEquals(6, PrismaticGeodeMatriarchModel.LEG_COUNT);
        assertEquals(6, PrismaticGeodeMatriarchModel.PRISM_SHARD_COUNT);

        ModelPart root = PrismaticGeodeMatriarchModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        PrismaticGeodeMatriarchModel model = new PrismaticGeodeMatriarchModel(root);

        PrismaticGeodeMatriarchRenderState state = new PrismaticGeodeMatriarchRenderState();
        float minWingY = Float.POSITIVE_INFINITY;
        float maxWingY = Float.NEGATIVE_INFINITY;
        float maxOrbitYaw = 0.0F;
        float[] legMinZ = new float[PrismaticGeodeMatriarchModel.LEG_COUNT];
        float[] legMaxZ = new float[PrismaticGeodeMatriarchModel.LEG_COUNT];
        float[] shardMinY = new float[PrismaticGeodeMatriarchModel.PRISM_SHARD_COUNT];
        float[] shardMaxY = new float[PrismaticGeodeMatriarchModel.PRISM_SHARD_COUNT];
        for (int i = 0; i < 6; i++) {
            legMinZ[i] = Float.POSITIVE_INFINITY;
            legMaxZ[i] = Float.NEGATIVE_INFINITY;
            shardMinY[i] = Float.POSITIVE_INFINITY;
            shardMaxY[i] = Float.NEGATIVE_INFINITY;
        }

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.35F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 60 < 35) ? 0.85F : 0.15F;
            state.phase2Ascendant = (tick >= 100);
            state.beamTelegraphing = (tick >= 60 && tick < 80);
            state.windupProgress = (tick >= 20 && tick < 36) ? (tick - 20) / 16.0F : 0.0F;
            state.spikeProgress = (tick >= 36 && tick < 60) ? (tick - 36) / 24.0F : 0.0F;
            state.beamProgress = (tick >= 80 && tick < 108) ? (tick - 80) / 28.0F : 0.0F;
            state.roarProgress = (tick >= 110 && tick < 142) ? (tick - 110) / 32.0F : 0.0F;
            state.novaProgress = (tick >= 165 && tick < 191) ? (tick - 165) / 26.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.07) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 16.0F;
            state.deathTime = (tick >= 215) ? (tick - 215) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "matriarch tick=" + tick);

            if (tick < 215) {
                minWingY = Math.min(minWingY, model.getWingUpperLeft().yRot);
                maxWingY = Math.max(maxWingY, model.getWingUpperLeft().yRot);
                maxOrbitYaw = Math.max(maxOrbitYaw, Math.abs(model.getPrismOrbitRing().yRot));
                for (int i = 0; i < 6; i++) {
                    float lz = model.getLegUpper(i).zRot;
                    legMinZ[i] = Math.min(legMinZ[i], lz);
                    legMaxZ[i] = Math.max(legMaxZ[i], lz);
                    float sy = model.getPrismShard(i).y;
                    shardMinY[i] = Math.min(shardMinY[i], sy);
                    shardMaxY[i] = Math.max(shardMaxY[i], sy);
                }
            }
        }

        assertTrue((maxWingY - minWingY) > 0.85F, "Seraph wings must flap and flare dynamically");
        assertTrue(maxOrbitYaw > 6.0F, "Orbital prism shard ring must rotate smoothly");
        for (int i = 0; i < 6; i++) {
            assertTrue((legMaxZ[i] - legMinZ[i]) > 0.45F, "Arachnid leg " + i + " failed to animate");
            assertTrue((shardMaxY[i] - shardMinY[i]) > 2.5F, "Orbiting prism shard " + i + " failed to bob");
        }

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.spikeProgress = Float.NEGATIVE_INFINITY;
        state.beamProgress = Float.NaN;
        state.novaProgress = Float.POSITIVE_INFINITY;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "matriarch NaN resilience");
    }

    @Test
    void entityAndClientEnforceZeroGcBossBarCleanupAndConstructorCachedEmissiveRenderType() throws Exception {
        Constructor<?> ctor = PrismaticGeodeMatriarchEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = PrismaticGeodeMatriarchEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());
        Method createType = PrismaticGeodeMatriarchEntity.class.getMethod("createEntityTypeBuilder");
        assertTrue(Modifier.isPublic(createType.getModifiers()) && Modifier.isStatic(createType.getModifiers()));

        Path entitySrcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/PrismaticGeodeMatriarchEntity.java");
        assertNoBom(entitySrcPath);
        String src = Files.readString(entitySrcPath, StandardCharsets.UTF_8);

        assertFalse(src.contains("net.minecraft.client."), "Boss entity must remain dedicated-server safe");
        assertFalse(src.contains("SoundEvents."), "Boss entity must use ModSoundsV2 SFX only");
        assertFalse(src.contains("new Vec3("), "Zero Vec3 allocations in boss hot paths");
        assertFalse(src.contains(".subtract("), "Use scalar math instead of Vec3.subtract");
        assertFalse(src.contains(".scale("), "Use scalar math instead of Vec3.scale");
        assertTrue(src.contains("BossEvent.BossBarColor.PINK"));
        assertTrue(src.contains("BossEvent.BossBarOverlay.NOTCHED_12"));
        assertTrue(src.contains("stalePlayersScratch"));
        assertTrue(src.contains("validTargetPredicate"));
        assertTrue(src.contains("clearBossBar()"));
        assertTrue(src.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(src.contains("public void die(DamageSource"));
        assertTrue(src.contains("public void remove(Entity.RemovalReason"));

        Path layerPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/client/PrismaticGeodeMatriarchEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        Path modelPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/mob/v6/boss/client/PrismaticGeodeMatriarchModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void textures128x128BlissAntiBloomAndMc264EntityLootTableAreValid() throws IOException {
        Path v6TexDir = assetsRoot.resolve("textures/entity/v6");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = v6TexDir.resolve("prismatic_geode_matriarch" + suf);
            assertTrue(Files.isRegularFile(p), "Missing boss texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth(), p.getFileName() + " width must be 128");
            assertEquals(128, img.getHeight(), p.getFileName() + " height must be 128");

            int lit = 0;
            int maxRgb = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    if (((argb >>> 24) & 0xFF) > 0) {
                        lit++;
                        int r = (argb >>> 16) & 0xFF;
                        int g = (argb >>> 8) & 0xFF;
                        int b = argb & 0xFF;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    }
                }
            }
            assertTrue(lit > 300, p.getFileName() + " must have rich painted coverage");
            if (suf.equals("_emissive.png")) {
                assertTrue(maxRgb <= 232,
                        p.getFileName() + " emissive maxRGB=" + maxRgb + " exceeds Bliss cap 232");
            }
        }

        // Native MC 26.4 Boss Entity Loot Table verification
        Path ltPath = dataRoot.resolve("loot_table/entities/prismatic_geode_matriarch.json");
        assertTrue(Files.isRegularFile(ltPath), "Missing boss loot table: " + ltPath);
        assertNoBom(ltPath);
        String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
        assertFalse(raw.contains("latex_tree_seeds"), "Boss 8 loot must never drop latex_tree_seeds");
        assertFalse(raw.contains("\"functions\""), "MC 26.4 loot must use singular 'modifier'");
        assertFalse(raw.contains("\"conditions\""), "MC 26.4 loot must use singular 'condition'");

        JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
        assertEquals("minecraft:entity", root.get("type").getAsString());
        assertEquals("latexcraft:entities/prismatic_geode_matriarch", root.get("random_sequence").getAsString());

        boolean dropsTrophy = false;
        for (JsonElement pe : root.getAsJsonArray("pools")) {
            JsonObject pool = pe.getAsJsonObject();
            for (JsonElement ee : pool.getAsJsonArray("entries")) {
                JsonObject entry = ee.getAsJsonObject();
                assertTrue(entry.has("modifier"), "Each loot entry must use MC 26.4 singular 'modifier'");
                if ("latexcraft:matriarch_prismatic_crown".equals(entry.get("name").getAsString())) {
                    dropsTrophy = true;
                }
            }
        }
        assertTrue(dropsTrophy, "Boss 8 loot table must guarantee latexcraft:matriarch_prismatic_crown");
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        root.getAllParts().forEach(part -> {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    "Non-finite position in " + context);
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    "Non-finite rotation in " + context);
        });
    }

    private static void assertNoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
    }
}
