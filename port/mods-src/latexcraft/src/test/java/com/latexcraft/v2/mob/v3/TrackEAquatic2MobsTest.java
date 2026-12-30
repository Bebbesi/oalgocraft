package com.latexcraft.v2.mob.v3;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import com.latexcraft.v2.mob.v3.aquatic.client.ObsidianEelSerpentModel;
import com.latexcraft.v2.mob.v3.aquatic.client.ObsidianEelSerpentRenderState;
import com.latexcraft.v2.mob.v3.aquatic.client.PearlescentNautilusModel;
import com.latexcraft.v2.mob.v3.aquatic.client.PearlescentNautilusRenderState;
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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Track E Aquatic Batch 2 species:
 * {@code obsidian_eel_serpent} (7-segment sinuous serpent) and {@code pearlescent_nautilus}
 * (spiral-chambered shell + 6 articulated 2-segment tentacles).
 */
class TrackEAquatic2MobsTest {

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
    void obsidianEelSerpentModelBakesCleanlyAndAnimatesFiniteTravellingWaveAcross200Ticks() {
        assertEquals("latexcraft:obsidian_eel_serpent", ObsidianEelSerpentModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ObsidianEelSerpentModel.LAYER_LOCATION.layer());

        ModelPart root = ObsidianEelSerpentModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        ObsidianEelSerpentModel model = new ObsidianEelSerpentModel(root);

        ObsidianEelSerpentRenderState state = new ObsidianEelSerpentRenderState();
        float[] segMaxAbsYaw = new float[ObsidianEelSerpentModel.SEGMENT_COUNT];

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 40 < 20) ? 0.9F : 0.35F;
            state.lunging = (tick >= 80 && tick < 120);
            state.submerged = (tick < 150);
            state.biteProgress = (tick >= 95 && tick <= 105) ? (tick - 95) / 10.0F : 0.0F;
            state.verticalPitch = (float) Math.sin(tick * 0.1) * 0.35F;
            state.yRot = (float) Math.sin(tick * 0.07) * 28.0F;
            state.xRot = (float) Math.cos(tick * 0.09) * 14.0F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "obsidian_eel_serpent tick=" + tick);

            if (tick < 180) {
                for (int s = 0; s < ObsidianEelSerpentModel.SEGMENT_COUNT; s++) {
                    segMaxAbsYaw[s] = Math.max(segMaxAbsYaw[s], Math.abs(model.getSegment(s).yRot));
                }
            }
        }

        // Progressive travelling wave builds cleanly from front segment toward sweeping tail!
        for (int s = 0; s < ObsidianEelSerpentModel.SEGMENT_COUNT; s++) {
            assertTrue(segMaxAbsYaw[s] > 0.08F, "Segment " + (s + 1) + " failed to animate");
        }
        assertTrue(segMaxAbsYaw[6] > segMaxAbsYaw[0],
                "Tail segment should sweep wider than front torso segment");

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.biteProgress = Float.NaN;
        state.verticalPitch = Float.NEGATIVE_INFINITY;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "obsidian_eel_serpent NaN resilience");
    }

    @Test
    void pearlescentNautilusModelBakesCleanlyAndAnimatesSixArticulatedTentaclesAcross200Ticks() {
        assertEquals("latexcraft:pearlescent_nautilus", PearlescentNautilusModel.LAYER_LOCATION.model().toString());
        assertEquals("main", PearlescentNautilusModel.LAYER_LOCATION.layer());

        ModelPart root = PearlescentNautilusModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        PearlescentNautilusModel model = new PearlescentNautilusModel(root);

        PearlescentNautilusRenderState state = new PearlescentNautilusRenderState();
        float[] baseMotion = new float[PearlescentNautilusModel.TENTACLE_COUNT];
        float[] tipMotion = new float[PearlescentNautilusModel.TENTACLE_COUNT];

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.jetPulse = (tick % 32 < 10) ? (float) Math.sin((tick % 32) / 10.0 * Math.PI) : 0.0F;
            state.startled = (tick >= 100 && tick < 140);
            state.verticalPitch = (float) Math.sin(tick * 0.08) * 0.25F;
            state.deathTime = (tick >= 180) ? (tick - 180) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "pearlescent_nautilus tick=" + tick);

            if (tick < 180) {
                for (int i = 0; i < PearlescentNautilusModel.TENTACLE_COUNT; i++) {
                    baseMotion[i] = Math.max(baseMotion[i], Math.abs(model.getTentacleBase(i).xRot));
                    tipMotion[i] = Math.max(tipMotion[i], Math.abs(model.getTentacleTip(i).xRot));
                }
            }
        }

        for (int i = 0; i < PearlescentNautilusModel.TENTACLE_COUNT; i++) {
            assertTrue(baseMotion[i] > 0.10F, "Tentacle base " + i + " failed to wave");
            assertTrue(tipMotion[i] > 0.20F, "Tentacle tip " + i + " failed to curl");
        }

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.jetPulse = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "pearlescent_nautilus NaN resilience");
    }

    @Test
    void bothEntitiesExposeStandardConstructorCreateAttributesAndZeroVanillaSoundPlaceholders() throws Exception {
        for (Class<?> cls : List.of(ObsidianEelSerpentEntity.class, PearlescentNautilusEntity.class)) {
            Constructor<?> ctor = cls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()), cls.getSimpleName() + " needs public (EntityType, Level) ctor");

            Method createAttrs = cls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

            Path srcPath = moduleRoot.resolve(
                    "src/main/java/com/latexcraft/v2/mob/v3/aquatic/" + cls.getSimpleName() + ".java");
            String src = Files.readString(srcPath, StandardCharsets.UTF_8);
            assertFalse(src.contains("SoundEvents."), cls.getSimpleName() + " must not use vanilla SoundEvents.*");
            assertFalse(src.contains("net.minecraft.client."), cls.getSimpleName() + " must remain dedicated-server safe");
        }
    }

    @Test
    void texturesAndMc264EntityLootTablesAreValidAndBossSeedFree() throws IOException {
        Path v3TexDir = assetsRoot.resolve("textures/entity/v3");
        for (String id : List.of("obsidian_eel_serpent", "pearlescent_nautilus")) {
            for (String suf : List.of(".png", "_emissive.png")) {
                Path p = v3TexDir.resolve(id + suf);
                assertTrue(Files.isRegularFile(p), "Missing texture: " + p);
                BufferedImage img = ImageIO.read(p.toFile());
                assertNotNull(img);
                assertEquals(64, img.getWidth(), p.getFileName() + " width must be 64");
                assertEquals(64, img.getHeight(), p.getFileName() + " height must be 64");
                boolean sawOpaque = false;
                int maxRgb = 0;
                for (int y = 0; y < 64; y++) {
                    for (int x = 0; x < 64; x++) {
                        int argb = img.getRGB(x, y);
                        if (((argb >>> 24) & 0xFF) > 0) {
                            sawOpaque = true;
                            int r = (argb >>> 16) & 0xFF;
                            int g = (argb >>> 8) & 0xFF;
                            int b = argb & 0xFF;
                            maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        }
                    }
                }
                assertTrue(sawOpaque, p.getFileName() + " must have visible painted pixels");
                if (suf.equals("_emissive.png")) {
                    assertTrue(maxRgb <= 232,
                            p.getFileName() + " emissive maxRGB=" + maxRgb + " exceeds Bliss anti-bloom cap 232");
                }
            }

            // MC 26.4 Entity Loot Table validation
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            assertTrue(Files.isRegularFile(ltPath), "Missing entity loot table: " + ltPath);
            String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), "Boss-exclusive seeds leaked into " + id);
            assertFalse(raw.contains("\"functions\""), "Legacy 'functions' found in MC 26.4 loot table: " + id);

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, obj.get("random_sequence").getAsString());
            assertTrue(obj.getAsJsonArray("pools").size() >= 3);
            for (JsonElement poolEl : obj.getAsJsonArray("pools")) {
                for (JsonElement entEl : poolEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String itemId = entEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemId.startsWith("latexcraft:"));
                    String itemPath = itemId.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + itemPath + ".json")),
                            "Loot table " + id + " references missing item: " + itemId);
                }
            }
        }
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
}
