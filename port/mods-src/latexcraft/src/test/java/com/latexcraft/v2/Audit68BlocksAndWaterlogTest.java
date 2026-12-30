package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.relic.ModBossAltarsV5;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone regression suite for Wave v1.0.68 Audit Phase 2 (`fix68/blocks-machines-waterlog`),
 * locking all Java block, machine, fluid, waterlogging, seat-entity, comparator, shower, altar,
 * portal, anvil, tank, and tree-leaves fixes from `#1383` and `#1384`.
 */
class Audit68BlocksAndWaterlogTest {

    private static final Pattern BAD_WATERLOG = Pattern.compile("\\.getType\\(\\)\\s*==\\s*Fluids\\.WATER");

    private static Path javaMainRoot;

    @BeforeAll
    static void locateJavaMainRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isDirectory(cursor.resolve("src/main/java/com/latexcraft"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        javaMainRoot = cursor.resolve("src/main/java/com/latexcraft");
    }

    @Test
    void zeroWaterloggingSourceDupeBugsRemainAcrossEntireCodebase() throws IOException {
        List<String> violations = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(javaMainRoot)) {
            for (Path p : walk.filter(f -> f.toString().endsWith(".java")).sorted().toList()) {
                String src = Files.readString(p, StandardCharsets.UTF_8);
                if (BAD_WATERLOG.matcher(src).find()) {
                    violations.add(javaMainRoot.relativize(p).toString().replace('\\', '/'));
                }
            }
        }
        assertTrue(
                violations.isEmpty(),
                "MC 26.4 waterlogging bug (*.getType() == Fluids.WATER) must be 0, found: " + violations
        );
    }

    @Test
    void allTenComparatorBlocksUpdateNeighbourOutputSignalOnRemoval() throws IOException {
        List<String> comparatorBlocks = List.of(
                "v2/tank/LatexTankBlock.java",
                "fluid/LatexVatBlock.java",
                "fluid/LatexTapBlock.java",
                "v2/utility/PetBowlBlock.java",
                "v2/arch/LatexValveWheelBlock.java",
                "v2/decor/LatexResonanceBeaconBlock.java",
                "v2/decor/VelvetAlchemyCauldronBlock.java",
                "v2/decor/InteractiveDecorV6Block.java",
                "v2/decor/DecorV8Block.java",
                "v2/decor/GrandDecorV9Block.java"
        );
        for (String rel : comparatorBlocks) {
            String src = readSrc(rel);
            assertTrue(src.contains("affectNeighborsAfterRemoval"), rel + " must override affectNeighborsAfterRemoval");
            assertTrue(
                    src.contains("updateNeighbourForOutputSignal"),
                    rel + " must call level.updateNeighbourForOutputSignal on removal"
            );
        }
    }

    @Test
    void gooImmunityVulcanizerDrainVatMatchesAndShowerFloorClampingAreHardened() throws IOException {
        // P0-1: V2LiquidBlock protects mount riders & all native latexcraft living mobs/bosses
        String liquidSrc = readSrc("v2/fluid/V2LiquidBlock.java");
        assertTrue(liquidSrc.contains("AbyssalMantaMountEntity"), "V2LiquidBlock must protect manta riders");
        assertTrue(liquidSrc.contains("ObsidianVelvetSteedEntity"), "V2LiquidBlock must protect steed riders");
        assertTrue(liquidSrc.contains("entity instanceof LivingEntity"), "V2LiquidBlock must protect all native latexcraft mobs/bosses");

        // P0-2 & P2-1: Vulcanizer uses Capabilities.Fluid.ITEM + BucketItem-only fallback + BE update sync + CONSUME
        String vulcBeSrc = readSrc("machine/VulcanizerBlockEntity.java");
        assertTrue(vulcBeSrc.contains("Capabilities.Fluid.ITEM"), "Vulcanizer must drain slot 0 via Capabilities.Fluid.ITEM");
        assertTrue(vulcBeSrc.contains("ItemAccess.forHandlerIndex"), "Vulcanizer must use ItemAccess.forHandlerIndex");
        assertTrue(vulcBeSrc.contains("instanceof BucketItem"), "Vulcanizer fallback must be restricted to BucketItem");
        assertTrue(vulcBeSrc.contains("getUpdateTag(") && vulcBeSrc.contains("getUpdatePacket()"),
                "VulcanizerBlockEntity must sync fluid state via getUpdateTag/getUpdatePacket");

        String vulcBlockSrc = readSrc("machine/VulcanizerBlock.java");
        assertTrue(vulcBlockSrc.contains("InteractionResult.CONSUME"), "VulcanizerBlock must return CONSUME on full tank");

        // Vat #c:latex matches + full-vat CONSUME
        String vatBeSrc = readSrc("fluid/LatexVatBlockEntity.java");
        assertTrue(vatBeSrc.contains("public boolean matches(FluidStack stack, FluidResource resource)"),
                "LatexVatBlockEntity tank must override matches for #c:latex equivalence");
        String vatBlockSrc = readSrc("fluid/LatexVatBlock.java");
        assertTrue(vatBlockSrc.contains("InteractionResult.CONSUME"), "LatexVatBlock must return CONSUME on full-vat bucket click");

        // Shower floor clamping
        String showerBeSrc = readSrc("v2/utility/LatexShowerBlockEntity.java");
        assertTrue(showerBeSrc.contains("LatexShowerBlock.resolveFloorSurfaceY"),
                "LatexShowerBlockEntity must clamp spray AABB minY via resolveFloorSurfaceY");
    }

    @Test
    void crossDropsSeatsAtOriginAltarsPeacefulAndP2BlockFixesAreHardened() throws IOException {
        // StAndrewsCrossBlock mirrors DoorBlock.playerWillDestroy + UPDATE_SUPPRESS_DROPS
        String crossSrc = readSrc("v2/cross/StAndrewsCrossBlock.java");
        assertTrue(crossSrc.contains("player.preventsBlockDrops()"), "StAndrewsCrossBlock must mirror DoorBlock Creative guard");
        assertTrue(crossSrc.contains("Block.UPDATE_ALL | Block.UPDATE_SUPPRESS_DROPS"),
                "StAndrewsCrossBlock.affectNeighborsAfterRemoval must pass UPDATE_SUPPRESS_DROPS");

        // All 3 seat entities use explicit configured boolean instead of BlockPos.ZERO sentinel
        for (String seatRel : List.of(
                "v2/cross/CrossSeatEntity.java",
                "v2/vacbed/VacbedSeatEntity.java",
                "v2/decor/DecorSeatEntity.java"
        )) {
            String src = readSrc(seatRel);
            assertTrue(src.contains("private boolean configured"), seatRel + " must track explicit configured boolean");
            assertFalse(src.contains("equals(BlockPos.ZERO)"), seatRel + " must NOT reject valid anchor at (0,0,0)");
        }

        // Boss Altars block Peaceful difficulty & SovereignSummonAltarBlock wires ServerStoppedEvent
        String sovAltarSrc = readSrc("v2/relic/SovereignSummonAltarBlock.java");
        assertTrue(sovAltarSrc.contains("Difficulty.PEACEFUL"), "SovereignSummonAltarBlock must block Peaceful summoning");
        assertTrue(sovAltarSrc.contains("ServerStoppedEvent"), "SovereignSummonAltarBlock must wire ServerStoppedEvent cleanup");
        assertTrue(sovAltarSrc.contains("gameTime < recorded"), "SovereignSummonAltarBlock must prune negative tick deltas");

        DeferredRegister.Blocks b = DeferredRegister.createBlocks(ModBossAltarsV5.MOD_ID);
        DeferredRegister.Items i = DeferredRegister.createItems(ModBossAltarsV5.MOD_ID);
        ModBossAltarsV5.register(b, i);
        assertTrue(SovereignSummonAltarBlock.isEventsRegistered(),
                "ModBossAltarsV5.register must wire SovereignSummonAltarBlock ServerStoppedEvent cleanup");

        String levAltarSrc = readSrc("v2/prison/LeviathanAltarBlock.java");
        assertTrue(levAltarSrc.contains("Difficulty.PEACEFUL"), "LeviathanAltarBlock must block Peaceful summoning");

        // P2 fixes: PetBowl CONSUME, PortalFrame bucket emptying, Anvil BlockItem PASS, Tank WHITE_LATEX, Leaves isLoaded
        assertTrue(readSrc("v2/utility/PetBowlBlock.java").contains("InteractionResult.CONSUME"));
        String portalSrc = readSrc("v2/prison/VulcanizedPortalFrameBlock.java");
        assertTrue(portalSrc.contains("ItemUtils.createFilledResult") && portalSrc.contains("BLACK_LATEX_BUCKET_ID"));
        String anvilSrc = readSrc("v2/decor/AmethystCrystalAnvilBlock.java");
        assertTrue(anvilSrc.contains("stack.getItem() instanceof BlockItem"));
        String tankBlockSrc = readSrc("v2/tank/LatexTankBlock.java");
        assertTrue(tankBlockSrc.contains("RAW_LATEX_BOTTLE_ID.equals(key) ? TankLiquidType.WHITE_LATEX"));
        assertTrue(tankBlockSrc.contains("WHITE_BUCKET_ID.equals(key) || V1_LATEX_BUCKET_ID.equals(key)"));
        String tankBeSrc = readSrc("v2/tank/LatexTankBlockEntity.java");
        assertTrue(tankBeSrc.contains("if (FluidRegistry.isLatexFluid(fluid)) {\r\n            return TankLiquidType.WHITE_LATEX;")
                || tankBeSrc.contains("if (FluidRegistry.isLatexFluid(fluid)) {\n            return TankLiquidType.WHITE_LATEX;"));
        String leavesSrc = readSrc("v2/tree/LatexTreeLeavesBlock.java");
        assertTrue(leavesSrc.contains("level.isLoaded(north)") && leavesSrc.contains("level.isLoaded(west)"));

        // Smoke-check cooldown helper still returns 0 on rewound clock
        assertEquals(0L, SovereignSummonAltarBlock.computeRemainingCooldownSeconds(5000L, 100L));
    }

    private static String readSrc(String relPath) throws IOException {
        return Files.readString(javaMainRoot.resolve(relPath), StandardCharsets.UTF_8);
    }
}
