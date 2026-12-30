package com.latexcraft.v2.mob.v5;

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
import com.latexcraft.v2.mob.v5.hunter.AmethystMimicSentinelEntity;
import com.latexcraft.v2.mob.v5.hunter.ObsidianSkyWyvernEntity;
import com.latexcraft.v2.mob.v5.hunter.client.AmethystMimicSentinelModel;
import com.latexcraft.v2.mob.v5.hunter.client.AmethystMimicSentinelRenderState;
import com.latexcraft.v2.mob.v5.hunter.client.ObsidianSkyWyvernModel;
import com.latexcraft.v2.mob.v5.hunter.client.ObsidianSkyWyvernRenderState;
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
 * Standalone verification suite for Wave v1.0.63 Sky/Highland &amp; Deep-Cave Predators:
 * {@code latexcraft:obsidian_sky_wyvern} and {@code latexcraft:amethyst_mimic_sentinel}.
 */
class HunterPredatorsV5Test {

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
    void obsidianSkyWyvernBakesAnimatesFinitelyAcross200TicksAndDifferentiatesCruiseFlareAndDive() {
        assertEquals("latexcraft:obsidian_sky_wyvern", ObsidianSkyWyvernModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ObsidianSkyWyvernModel.LAYER_LOCATION.layer());

        ModelPart baked = ObsidianSkyWyvernModel.createBodyLayer().bakeRoot();
        ObsidianSkyWyvernModel model = new ObsidianSkyWyvernModel(baked);

        for (int tick = 0; tick <= 200; tick++) {
            ObsidianSkyWyvernRenderState state = new ObsidianSkyWyvernRenderState();
            state.ageInTicks = tick;
            state.yRot = -45.0F + (tick % 90);
            state.xRot = -25.0F + (tick % 50);
            state.diveChargeProgress = (tick >= 50 && tick < 75) ? ((tick - 50) / 25.0F) : 0.0F;
            state.diving = tick >= 75 && tick < 110;
            state.bankRoll = (tick < 50) ? 0.34F : 0.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite("ObsidianSkyWyvern(tick=" + tick + ")", model.allParts());
        }

        // Pre-dive flare pitches nose upward; swoop-dive pitches sharply downward & sweeps wings back
        ObsidianSkyWyvernRenderState flare = new ObsidianSkyWyvernRenderState();
        flare.ageInTicks = 20.0F;
        flare.diveChargeProgress = 1.0F;
        model.setupAnim(flare);
        assertTrue(model.getBody().xRot < -0.30F, "Pre-dive flare must pitch nose upward");

        ObsidianSkyWyvernRenderState dive = new ObsidianSkyWyvernRenderState();
        dive.ageInTicks = 20.0F;
        dive.diving = true;
        model.setupAnim(dive);
        assertTrue(model.getBody().xRot > 0.55F, "Swoop dive must pitch fuselage steeply downward");
        assertTrue(model.getWingLeftInner().yRot > 0.50F, "Swoop dive must sweep wings cleanly back");

        // NaN/Infinity resilience
        ObsidianSkyWyvernRenderState hostile = new ObsidianSkyWyvernRenderState();
        hostile.ageInTicks = Float.NaN;
        hostile.yRot = Float.POSITIVE_INFINITY;
        hostile.xRot = Float.NEGATIVE_INFINITY;
        hostile.diveChargeProgress = Float.NaN;
        hostile.bankRoll = Float.NaN;
        hostile.deathTime = Float.NaN;
        model.setupAnim(hostile);
        assertAllPartsFinite("ObsidianSkyWyvern(NaN)", model.allParts());

        // Cruise altitude envelope safety
        assertEquals(76.0, ObsidianSkyWyvernEntity.clampCruiseAltitude(60.0, 70.0, 0.0, 256.0), 1.0e-6);
        assertEquals(84.0, ObsidianSkyWyvernEntity.clampCruiseAltitude(140.0, 70.0, 0.0, 256.0), 1.0e-6);
    }

    @Test
    void amethystMimicSentinelBakesAnimatesFinitelyAcross200TicksWithFourOrbitingPrismShards() {
        assertEquals("latexcraft:amethyst_mimic_sentinel", AmethystMimicSentinelModel.LAYER_LOCATION.model().toString());
        assertEquals("main", AmethystMimicSentinelModel.LAYER_LOCATION.layer());

        ModelPart baked = AmethystMimicSentinelModel.createBodyLayer().bakeRoot();
        AmethystMimicSentinelModel model = new AmethystMimicSentinelModel(baked);

        for (int i = 0; i < 4; i++) {
            assertNotNull(model.getShard(i), "Missing orbiting shard " + i);
        }

        for (int tick = 0; tick <= 200; tick++) {
            AmethystMimicSentinelRenderState state = new AmethystMimicSentinelRenderState();
            state.ageInTicks = tick;
            state.yRot = -50.0F + (tick % 100);
            state.xRot = -20.0F + (tick % 40);
            state.pulseChargeProgress = (tick >= 60 && tick < 95) ? ((tick - 60) / 35.0F) : 0.0F;
            state.pulseFlashProgress = (tick >= 95 && tick < 115) ? ((115 - tick) / 20.0F) : 0.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite("AmethystMimicSentinel(tick=" + tick + ")", model.allParts());
        }

        // Shards contract tightly during pulse charge and blast outward during discharge flash
        AmethystMimicSentinelRenderState charge = new AmethystMimicSentinelRenderState();
        charge.ageInTicks = 30.0F;
        charge.pulseChargeProgress = 1.0F;
        model.setupAnim(charge);
        float chargeRad = Math.abs(model.getShard(0).x);

        AmethystMimicSentinelRenderState flash = new AmethystMimicSentinelRenderState();
        flash.ageInTicks = 30.0F;
        flash.pulseFlashProgress = 1.0F;
        model.setupAnim(flash);
        float flashRad = Math.abs(model.getShard(0).x);
        assertTrue(flashRad > chargeRad + 5.0F, "Arcane pulse flash must blast orbiting shards sharply outward");

        // NaN/Infinity resilience
        AmethystMimicSentinelRenderState hostile = new AmethystMimicSentinelRenderState();
        hostile.ageInTicks = Float.NaN;
        hostile.yRot = Float.NaN;
        hostile.xRot = Float.POSITIVE_INFINITY;
        hostile.pulseChargeProgress = Float.NaN;
        hostile.pulseFlashProgress = Float.NEGATIVE_INFINITY;
        hostile.deathTime = Float.NaN;
        model.setupAnim(hostile);
        assertAllPartsFinite("AmethystMimicSentinel(NaN)", model.allParts());
    }

    @Test
    void entitiesExposeContractsEnforceZeroGcHotPathsAndCacheRendererEmissiveRenderTypes() throws Exception {
        for (Class<?> cls : List.of(ObsidianSkyWyvernEntity.class, AmethystMimicSentinelEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertNotNull(ctor);
            Method attrs = cls.getMethod("createAttributes");
            assertNotNull(attrs.invoke(null));
        }
        assertEquals(48.0, ObsidianSkyWyvernEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(40.0, AmethystMimicSentinelEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(56, AmethystMimicSentinelEntity.MAX_CAVE_SPAWN_Y);

        Path hunterDir = projectRoot.resolve("src/main/java/com/latexcraft/v2/mob/v5/hunter");
        for (String entityFile : List.of("ObsidianSkyWyvernEntity.java", "AmethystMimicSentinelEntity.java")) {
            String src = Files.readString(hunterDir.resolve(entityFile), StandardCharsets.UTF_8);
            assertFalse(src.contains("new Vec3("), entityFile + " must not allocate per-tick Vec3");
            assertFalse(src.contains(".subtract("), entityFile + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains(".scale("), entityFile + " must use scalar math instead of Vec3.scale");
            assertFalse(src.contains("distanceTo("), entityFile + " must use distanceToSqr instead of distanceTo");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("),
                    entityFile + " must reuse ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("SPAWN_CHECK_POS"), entityFile + " missing ThreadLocal SPAWN_CHECK_POS");
            assertTrue(src.contains("removeWhenFarAway("), entityFile + " missing removeWhenFarAway");
        }

        // Constructor-cached RenderTypes.eyes(...) in both renderers
        for (String rend : List.of("ObsidianSkyWyvernRenderer.java", "AmethystMimicSentinelRenderer.java")) {
            String src = Files.readString(hunterDir.resolve("client/" + rend), StandardCharsets.UTF_8);
            assertTrue(src.contains("private final RenderType emissiveRenderType;"),
                    rend + " must cache emissive RenderType in constructor");
            assertTrue(src.contains("return this.emissiveRenderType;"),
                    rend + " renderType() must return cached RenderType without per-frame allocations");
        }
    }

    @Test
    void texturesAre64x64BlissSafeAndLootTablesUseSingularMc264Schema() throws IOException {
        Set<String> validItems = new HashSet<>();
        validItems.addAll(ModIds.ALL_CANONICAL_IDS);
        validItems.addAll(ModIdsV2.ALL_V2_CANONICAL_IDS);

        for (String mobId : List.of("obsidian_sky_wyvern", "amethyst_mimic_sentinel")) {
            BufferedImage diff = ImageIO.read(assetsRoot.resolve("textures/entity/v5/" + mobId + ".png").toFile());
            BufferedImage emis = ImageIO.read(assetsRoot.resolve("textures/entity/v5/" + mobId + "_emissive.png").toFile());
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
                    assertTrue(Math.max(r, Math.max(g, b)) <= 232, "Emissive RGB > 232 in " + mobId);
                    assertTrue(0.2126 * r + 0.7152 * g + 0.0722 * b <= 210.0, "Emissive luma > 210 in " + mobId);
                }
            }
            assertTrue(lit >= 16 && lit <= 180, "Unexpected emissive pixel count in " + mobId + ": " + lit);

            Path ltPath = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            byte[] bytes = Files.readAllBytes(ltPath);
            assertFalse(bytes.length >= 3 && bytes[0] == (byte) 0xEF && bytes[1] == (byte) 0xBB && bytes[2] == (byte) 0xBF);
            String raw = new String(bytes, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"));
            assertFalse(raw.contains("\"conditions\"") || raw.contains("\"functions\"") || raw.contains("\"function\""));

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertEquals(4, pools.size());
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String name = eEl.getAsJsonObject().get("name").getAsString();
                    if (name.startsWith("latexcraft:")) {
                        assertTrue(validItems.contains(name.substring("latexcraft:".length())), "Unknown item: " + name);
                    }
                }
            }
        }
    }

    private static void assertAllPartsFinite(String label, List<ModelPart> parts) {
        assertFalse(parts.isEmpty());
        for (ModelPart p : parts) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z), label + ": non-finite pos");
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot), label + ": non-finite rot");
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale), label + ": non-finite scale");
        }
    }
}
