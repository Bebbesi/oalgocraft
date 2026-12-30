package com.latexcraft.v2.shower;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.utility.LatexShowerBlock;
import com.latexcraft.v2.utility.LatexShowerBlock.ShowerLiquid;
import com.latexcraft.v2.utility.ShowerBowlLogic;
import com.latexcraft.v2.utility.ShowerBowlLogic.ShowerLiquidType;
import com.latexcraft.v2.utility.client.LatexShowerBlockEntityRenderer;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Verification suite for v1.0.58 Bug #3: full-height dynamic falling latex/goo shower jet to the
 * resolved floor/drain/bowl/tank surface, animated floor splash puddle, zero midair static rods,
 * and complete removal of vanilla blue {@code ParticleTypes.FALLING_WATER}.
 */
class LatexShowerStreamTest {

    private static Path projectRoot;
    private static Path javaRoot;
    private static Path modelsRoot;

    @BeforeAll
    static void locateProject() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        projectRoot = candidate;
        javaRoot = projectRoot.resolve("src/main/java/com/latexcraft/v2");
        modelsRoot = projectRoot.resolve("src/main/resources/assets/latexcraft/models/block");
    }

    @Test
    void zeroVanillaBlueWaterParticlesRemainInLatexShowerBlock() throws IOException {
        String showerSrc = Files.readString(javaRoot.resolve("utility/LatexShowerBlock.java"), StandardCharsets.UTF_8);
        assertFalse(showerSrc.contains("FALLING_WATER"),
                "LatexShowerBlock must NEVER spawn vanilla blue ParticleTypes.FALLING_WATER");
        assertFalse(showerSrc.contains("ParticleTypes"),
                "LatexShowerBlock must use only color-matched latex/goo DustParticleOptions");
        assertTrue(showerSrc.contains("resolveFloorSurfaceY"),
                "LatexShowerBlock must resolve floor/drain/bowl/tank surface Y for full-height droplets and floor splashes");
        assertTrue(showerSrc.contains("DROPLET_BLACK") && showerSrc.contains("DROPLET_WHITE")
                        && showerSrc.contains("DROPLET_GOO_MAGENTA") && showerSrc.contains("DROPLET_GOO_CYAN"),
                "LatexShowerBlock must emit color-matched black/white/goo droplets");
        assertTrue(showerSrc.contains("SPLASH_BLACK") && showerSrc.contains("SPLASH_WHITE")
                        && showerSrc.contains("SPLASH_GOO_MAGENTA") && showerSrc.contains("SPLASH_GOO_CYAN"),
                "LatexShowerBlock must emit color-matched floor splash droplets");
    }

    @Test
    void activeShowerModelsContainZeroMidairStaticStreamRods() throws IOException {
        for (String modelName : List.of(
                "latex_shower_active_black",
                "latex_shower_active_white",
                "latex_shower_active_goo"
        )) {
            Path path = modelsRoot.resolve(modelName + ".json");
            assertTrue(Files.isRegularFile(path), "Missing active shower model: " + modelName);
            JsonObject model = JsonParser.parseString(Files.readString(path, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonArray elements = model.getAsJsonArray("elements");
            assertNotNull(elements);
            assertEquals(26, elements.size(), modelName + " must contain only the 26 sleek zero-overlap showerhead elements");
            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                String name = el.has("name") ? el.get("name").getAsString() : "";
                assertFalse(name.startsWith("stream_"),
                        modelName + " must not contain midair static stream rod: " + name);
                assertTrue(el.getAsJsonArray("from").get(1).getAsDouble() >= 1.0,
                        modelName + " showerhead elements must remain cleanly mounted above y=1");
            }
        }
    }

    @Test
    void floorClampingDropletColorsAndSharedLiquidTexturePathsAreExact() {
        assertEquals(6, ShowerBowlLogic.SHOWER_MAX_STREAM_SCAN_BLOCKS);
        assertEquals(3.5, ShowerBowlLogic.SHOWER_FALLBACK_STREAM_DROP, 1e-9);
        assertEquals(0.015f, ShowerBowlLogic.SHOWER_PUDDLE_Y_OFFSET, 1e-6f);

        // Floor clamping across normal floor (3b drop), close slab, void fallback, and corrupt NaN/above-nozzle inputs
        double nozzleY = 66.0 + ShowerBowlLogic.NOZZLE_STREAM_TOP_PX_Y / 16.0;
        assertEquals(64.0, ShowerBowlLogic.clampShowerFloorY(nozzleY, 64.0), 1e-9);
        assertEquals(64.375, ShowerBowlLogic.clampShowerFloorY(nozzleY, 64.375), 1e-9);
        assertEquals(nozzleY - 3.5, ShowerBowlLogic.clampShowerFloorY(nozzleY, nozzleY - 3.5), 1e-9);
        assertEquals(nozzleY - 3.5, ShowerBowlLogic.clampShowerFloorY(nozzleY, Double.NaN), 1e-9);
        assertEquals(nozzleY - ShowerBowlLogic.SHOWER_MIN_STREAM_DROP,
                ShowerBowlLogic.clampShowerFloorY(nozzleY, nozzleY + 2.0), 1e-9);
        assertEquals(nozzleY - 7.0, ShowerBowlLogic.clampShowerFloorY(nozzleY, nozzleY - 50.0), 1e-9);

        // Exact glossy droplet colors (zero blue water)
        assertEquals(0x141418, ShowerBowlLogic.dropletColorRgb(ShowerLiquidType.BLACK, false));
        assertEquals(0xEAEAEF, ShowerBowlLogic.dropletColorRgb(ShowerLiquidType.WHITE, false));
        assertEquals(0xC83CFF, ShowerBowlLogic.dropletColorRgb(ShowerLiquidType.GOO, false));
        assertEquals(0x3CE8FF, ShowerBowlLogic.dropletColorRgb(ShowerLiquidType.GOO, true));

        // Exact shared liquid texture identifiers matching LatexTankBlockEntityRenderer
        assertEquals(Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/tank_liquid_black.png"),
                LatexShowerBlockEntityRenderer.textureFor(ShowerLiquid.BLACK));
        assertEquals(Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/tank_liquid_white.png"),
                LatexShowerBlockEntityRenderer.textureFor(ShowerLiquid.WHITE));
        assertEquals(Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/tank_liquid_goo.png"),
                LatexShowerBlockEntityRenderer.textureFor(ShowerLiquid.GOO));
    }

    @Test
    void showerBlockEntityRendererIsRegisteredZeroAllocAndUsesEntitySolidWithGenerousBounds() throws Exception {
        // Verify renderer class & registration in LatexV2ClientSetup
        assertEquals(boolean.class,
                LatexShowerBlockEntityRenderer.class.getDeclaredMethod("shouldRenderOffScreen").getReturnType());
        assertEquals(int.class,
                LatexShowerBlockEntityRenderer.class.getDeclaredMethod("getViewDistance").getReturnType());

        String berSrc = Files.readString(
                javaRoot.resolve("utility/client/LatexShowerBlockEntityRenderer.java"), StandardCharsets.UTF_8);
        assertTrue(berSrc.contains("RenderTypes.entitySolid("),
                "Shower BER must use RenderTypes.entitySolid for clean Bliss Vulkan rendering");
        assertTrue(berSrc.contains("BlockPos.MutableBlockPos"),
                "Shower BER must reuse MutableBlockPos cursors (zero per-frame allocations)");
        assertTrue(berSrc.contains("SHOWER_PUDDLE_Y_OFFSET"),
                "Shower BER must render glossy puddle flush at floorY + 0.015");
        assertTrue(berSrc.contains("MICRO_DIR_X"),
                "Shower BER must render 4 outer micro-streams around central core jet");
        assertTrue(berSrc.contains("bx1, botY, bz1, u1, vBot,\n                    bx0, botY, bz0, u0, vBot")
                        || berSrc.contains("bx1, botY, bz1, u1, vBot,\r\n                    bx0, botY, bz0, u0, vBot"),
                "Shower BER cylinder quads must use outward CCW winding so entitySolid never backface-culls");
        assertFalse(berSrc.contains("FALLING_WATER"), "Shower BER must never reference blue water");

        String clientSetupSrc = Files.readString(
                javaRoot.resolve("client/LatexV2ClientSetup.java"), StandardCharsets.UTF_8);
        assertTrue(clientSetupSrc.contains("LATEX_SHOWER_BE_RENDERER"),
                "LatexV2ClientSetup must register LATEX_SHOWER_BE_RENDERER");
        assertTrue(clientSetupSrc.contains("ModUtilityV2.LATEX_SHOWER_BE"),
                "LatexV2ClientSetup must bind renderer to ModUtilityV2.LATEX_SHOWER_BE");

        // Verify LatexShowerBlockEntity remains backwards-compatible when old chunks lack NBT
        String beSrc = Files.readString(
                javaRoot.resolve("utility/LatexShowerBlockEntity.java"), StandardCharsets.UTF_8);
        assertTrue(beSrc.contains("input.getBooleanOr(KEY_TOGGLED_ON, false)"),
                "LatexShowerBlockEntity must default toggledOn safely when old chunk lacks NBT");
        assertTrue(beSrc.contains("input.getLongOr(KEY_ACTIVE_TICKS, 0L)"),
                "LatexShowerBlockEntity must default activeTicks safely when old chunk lacks NBT");
        assertNotNull(LatexShowerBlock.class);
    }
}
