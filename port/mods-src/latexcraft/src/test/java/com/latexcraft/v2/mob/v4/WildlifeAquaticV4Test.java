package com.latexcraft.v2.mob.v4;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.mob.v4.aquatic.CavernCrystalWispEntity;
import com.latexcraft.v2.mob.v4.aquatic.LuminousKoiSwimmerEntity;
import com.latexcraft.v2.mob.v4.aquatic.client.CavernCrystalWispModel;
import com.latexcraft.v2.mob.v4.aquatic.client.CavernCrystalWispRenderState;
import com.latexcraft.v2.mob.v4.aquatic.client.CavernCrystalWispRenderer;
import com.latexcraft.v2.mob.v4.aquatic.client.LuminousKoiSwimmerModel;
import com.latexcraft.v2.mob.v4.aquatic.client.LuminousKoiSwimmerRenderState;
import com.latexcraft.v2.mob.v4.aquatic.client.LuminousKoiSwimmerRenderer;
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
 * Standalone verification suite for Wave v1.0.62 Track K Peaceful Aquatic &amp; Cavern Wildlife:
 * {@code luminous_koi_swimmer} and {@code cavern_crystal_wisp}.
 */
class WildlifeAquaticV4Test {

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
    void luminousKoiModelBakesAndAnimatesTravellingWaveAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "luminous_koi_swimmer"),
                LuminousKoiSwimmerModel.LAYER_LOCATION.model());
        assertEquals("main", LuminousKoiSwimmerModel.LAYER_LOCATION.layer());

        LayerDefinition def = LuminousKoiSwimmerModel.createBodyLayer();
        ModelPart root = def.bakeRoot();
        LuminousKoiSwimmerModel model = new LuminousKoiSwimmerModel(root);

        LuminousKoiSwimmerRenderState state = new LuminousKoiSwimmerRenderState();
        float minTailYaw = Float.POSITIVE_INFINITY;
        float maxTailYaw = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.inLiquid = tick < 150;
            state.swimSpeed = (tick < 150) ? 1.1F : 0.0F;
            state.verticalPitch = (float) Math.sin(tick * 0.07) * 0.35F;
            state.bankRoll = (float) Math.cos(tick * 0.06) * 0.30F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "koi tick=" + tick);

            ModelPart tail = root.getChild("body").getChild("mid_tail").getChild("tail_peduncle").getChild("caudal_fin");
            minTailYaw = Math.min(minTailYaw, tail.yRot);
            maxTailYaw = Math.max(maxTailYaw, tail.yRot);
        }

        assertTrue(maxTailYaw - minTailYaw > 0.75F, "Expected fluid 3-segment travelling-wave caudal sweep");

        // Adversarial NaN/Inf render-state defense
        state.ageInTicks = Float.NaN;
        state.swimSpeed = Float.POSITIVE_INFINITY;
        state.verticalPitch = Float.NaN;
        state.bankRoll = Float.NEGATIVE_INFINITY;
        state.deathTime = 0.0F;
        model.setupAnim(state);
        assertAllPartsFinite(root, "koi NaN defense");
    }

    @Test
    void cavernCrystalWispModelBakesAndOrbitsShardsAcross200Ticks() {
        assertEquals(
                Identifier.fromNamespaceAndPath("latexcraft", "cavern_crystal_wisp"),
                CavernCrystalWispModel.LAYER_LOCATION.model());
        assertEquals("main", CavernCrystalWispModel.LAYER_LOCATION.layer());

        LayerDefinition def = CavernCrystalWispModel.createBodyLayer();
        ModelPart root = def.bakeRoot();
        CavernCrystalWispModel model = new CavernCrystalWispModel(root);

        CavernCrystalWispRenderState state = new CavernCrystalWispRenderState();
        float minOrbitYaw = Float.POSITIVE_INFINITY;
        float maxOrbitYaw = Float.NEGATIVE_INFINITY;
        float minCoreY = Float.POSITIVE_INFINITY;
        float maxCoreY = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 200; tick++) {
            state.ageInTicks = tick + 0.5F;
            state.excited = (tick >= 80 && tick < 140);
            state.driftSpeed = (tick < 160) ? 0.8F : 0.0F;
            state.deathTime = (tick >= 175) ? (tick - 175) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "wisp tick=" + tick);

            ModelPart core = root.getChild("core");
            ModelPart orbit = core.getChild("orbit_ring");
            minOrbitYaw = Math.min(minOrbitYaw, orbit.yRot);
            maxOrbitYaw = Math.max(maxOrbitYaw, orbit.yRot);
            minCoreY = Math.min(minCoreY, core.y);
            maxCoreY = Math.max(maxCoreY, core.y);
        }

        assertTrue(maxOrbitYaw - minOrbitYaw > 6.0F, "Expected full 360+ deg crystal shard orbit rotation");
        assertTrue(maxCoreY - minCoreY > 2.0F, "Expected smooth floating lantern bob + death sink");

        // Adversarial NaN/Inf render-state defense
        state.ageInTicks = Float.NaN;
        state.driftSpeed = Float.POSITIVE_INFINITY;
        state.deathTime = 0.0F;
        model.setupAnim(state);
        assertAllPartsFinite(root, "wisp NaN defense");
    }

    @Test
    void entityContractsZeroGcHotPathsAndAltitudeRulesPass() throws ReflectiveOperationException, IOException {
        for (Class<?> entityCls : List.of(LuminousKoiSwimmerEntity.class, CavernCrystalWispEntity.class)) {
            Method createAttrs = entityCls.getMethod("createAttributes");
            assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
            assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

            Constructor<?> ctor = entityCls.getConstructor(EntityType.class, Level.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        for (Class<?> rendererCls : List.of(LuminousKoiSwimmerRenderer.class, CavernCrystalWispRenderer.class)) {
            Constructor<?> ctor = rendererCls.getConstructor(EntityRendererProvider.Context.class);
            assertTrue(Modifier.isPublic(ctor.getModifiers()));
        }

        // Cavern Crystal Wisp dry cave altitude band Y = 14..52
        assertFalse(CavernCrystalWispEntity.isWithinCavernAltitude(13));
        assertTrue(CavernCrystalWispEntity.isWithinCavernAltitude(14));
        assertTrue(CavernCrystalWispEntity.isWithinCavernAltitude(32));
        assertTrue(CavernCrystalWispEntity.isWithinCavernAltitude(52));
        assertFalse(CavernCrystalWispEntity.isWithinCavernAltitude(53));

        // Zero-GC source hygiene check on all entity + renderer files
        Path pkgRoot = moduleRoot.resolve("src/main/java/com/latexcraft/v2/mob/v4/aquatic");
        for (String name : List.of("LuminousKoiSwimmerEntity.java", "CavernCrystalWispEntity.java")) {
            String src = Files.readString(pkgRoot.resolve(name), StandardCharsets.UTF_8);
            assertFalse(src.contains("new Vec3("), name + " must not allocate Vec3 in hot paths");
            assertFalse(src.contains(".subtract("), name + " must use scalar math instead of Vec3.subtract");
            assertFalse(src.contains("pos.below(") || src.contains("pos.above("), name + " must reuse MutableBlockPos");
        }
        for (String name : List.of("LuminousKoiSwimmerRenderer.java", "CavernCrystalWispRenderer.java")) {
            String src = Files.readString(pkgRoot.resolve("client").resolve(name), StandardCharsets.UTF_8);
            assertTrue(src.contains("private static final RenderType EMISSIVE_RENDER_TYPE"),
                    name + " must cache RenderTypes.eyes(...) instead of allocating per frame");
        }
    }

    @Test
    void texturesAre64x64BlissSafeAndLootTablesAreValidMc264() throws IOException {
        for (String mobId : List.of("luminous_koi_swimmer", "cavern_crystal_wisp")) {
            for (String suffix : List.of(".png", "_emissive.png")) {
                Path tex = assetsRoot.resolve("textures/entity/v4/" + mobId + suffix);
                assertTrue(Files.isRegularFile(tex), "Missing texture: " + tex);
                BufferedImage img = ImageIO.read(tex.toFile());
                assertNotNull(img);
                assertEquals(64, img.getWidth());
                assertEquals(64, img.getHeight());

                int lit = 0;
                int maxRgb = 0;
                for (int y = 0; y < 64; y++) {
                    for (int x = 0; x < 64; x++) {
                        int argb = img.getRGB(x, y);
                        int a = (argb >>> 24) & 0xFF;
                        if (a > 0) {
                            lit++;
                            int r = (argb >>> 16) & 0xFF;
                            int g = (argb >>> 8) & 0xFF;
                            int b = argb & 0xFF;
                            maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        }
                    }
                }
                assertTrue(lit >= 24, "Texture appears empty: " + tex);
                if (suffix.contains("emissive")) {
                    assertTrue(maxRgb <= 232, "Emissive exceeds Bliss-safe maxRGB<=232: " + tex + " max=" + maxRgb);
                }
            }

            Path loot = dataRoot.resolve("loot_table/entities/" + mobId + ".json");
            byte[] raw = Files.readAllBytes(loot);
            assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                    "UTF-8 BOM forbidden in " + loot);
            JsonObject obj = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + mobId, obj.get("random_sequence").getAsString());
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3);
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String item = eEl.getAsJsonObject().get("name").getAsString();
                    assertFalse(item.contains("latex_tree_seeds"));
                    if (item.startsWith("latexcraft:")) {
                        String id = item.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(assetsRoot.resolve("items/" + id + ".json")),
                                "Unknown latexcraft loot item: " + item);
                    }
                }
            }
        }
    }

    private static void assertAllPartsFinite(ModelPart root, String ctx) {
        for (ModelPart p : root.getAllParts()) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z), ctx + ": non-finite pos");
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot), ctx + ": non-finite rot");
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale), ctx + ": non-finite scale");
        }
    }
}
