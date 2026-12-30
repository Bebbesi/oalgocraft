package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.dim.client.LatexCelestialFxV9;
import java.io.IOException;
import java.io.InputStream;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.CodeElement;
import java.lang.classfile.CodeModel;
import java.lang.classfile.Instruction;
import java.lang.classfile.MethodModel;
import java.lang.classfile.Opcode;
import java.lang.classfile.instruction.InvokeInstruction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import net.minecraft.server.level.ParticleStatus;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Standalone JUnit 5 verification suite for Wave {@code v1.0.67}
 * {@link LatexCelestialFxV9} — including true JVM bytecode disassembly asserting
 * <b>ZERO heap-allocation opcodes</b> ({@code NEW}, {@code NEWARRAY}, {@code ANEWARRAY},
 * {@code MULTIANEWARRAY}, {@code INVOKEDYNAMIC}) and zero boxing in every tick method!
 */
class LatexCelestialFxV9Test {

    private static final Set<Opcode> FORBIDDEN_ALLOC_OPCODES = Set.of(
            Opcode.NEW,
            Opcode.NEWARRAY,
            Opcode.ANEWARRAY,
            Opcode.MULTIANEWARRAY,
            Opcode.INVOKEDYNAMIC
    );

    private static final Set<String> BOXING_OWNERS = Set.of(
            "java/lang/Integer",
            "java/lang/Long",
            "java/lang/Float",
            "java/lang/Double",
            "java/lang/Boolean",
            "java/lang/Byte",
            "java/lang/Short"
    );

    private static Path moduleRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root");
        moduleRoot = cur;
    }

    @Test
    void compiledTickMethodsContainZeroHeapAllocationOpcodesAndZeroBoxingInBytecode() throws IOException {
        byte[] classBytes;
        try (InputStream in = LatexCelestialFxV9.class.getResourceAsStream("LatexCelestialFxV9.class")) {
            assertNotNull(in, "Could not load compiled LatexCelestialFxV9.class bytecode");
            classBytes = in.readAllBytes();
        }

        ClassModel classModel = ClassFile.of().parse(classBytes);
        List<String> violations = new ArrayList<>();
        int verifiedTickMethods = 0;

        for (MethodModel method : classModel.methods()) {
            String name = method.methodName().stringValue();
            // Skip static initializer, constructor, and one-time NeoForge event-bus registration
            if ("<clinit>".equals(name) || "<init>".equals(name) || "register".equals(name)) {
                continue;
            }
            CodeModel code = method.code().orElse(null);
            if (code == null) {
                continue;
            }
            verifiedTickMethods++;

            for (CodeElement elem : code) {
                if (elem instanceof Instruction inst) {
                    Opcode op = inst.opcode();
                    if (FORBIDDEN_ALLOC_OPCODES.contains(op)) {
                        violations.add(name + ": forbidden allocation opcode " + op);
                    }
                    if (inst instanceof InvokeInstruction inv
                            && "valueOf".equals(inv.name().stringValue())
                            && BOXING_OWNERS.contains(inv.owner().asInternalName())) {
                        violations.add(name + ": forbidden primitive boxing " + inv.owner().asInternalName() + ".valueOf");
                    }
                }
            }
        }

        assertTrue(verifiedTickMethods >= 14,
                "Expected >= 14 compiled tick/helper methods verified, got " + verifiedTickMethods);
        assertTrue(violations.isEmpty(),
                "Bytecode zero-GC violations in LatexCelestialFxV9:\n  " + String.join("\n  ", violations));
    }

    @Test
    void nightSkyIntensityBudgetsCavernGatingAndPaletteCapsAreMathematicallySound() {
        // Daylight ticks produce 0.0 night intensity; midnight produces 1.0; dusk/dawn smoothly ramp
        assertEquals(0.0f, LatexCelestialFxV9.computeNightSkyIntensity(0L), 1.0E-6f);
        assertEquals(0.0f, LatexCelestialFxV9.computeNightSkyIntensity(6000L), 1.0E-6f);
        assertEquals(0.0f, LatexCelestialFxV9.computeNightSkyIntensity(12499L), 1.0E-6f);
        assertEquals(0.5f, LatexCelestialFxV9.computeNightSkyIntensity(13000L), 1.0E-4f);
        assertEquals(1.0f, LatexCelestialFxV9.computeNightSkyIntensity(18000L), 1.0E-6f);
        assertEquals(0.5f, LatexCelestialFxV9.computeNightSkyIntensity(23000L), 1.0E-4f);
        assertEquals(0.0f, LatexCelestialFxV9.computeNightSkyIntensity(23500L), 1.0E-6f);
        // Wraps cleanly across multiple in-game days
        assertEquals(1.0f, LatexCelestialFxV9.computeNightSkyIntensity(24000L * 5 + 18000L), 1.0E-6f);

        // Hard particle budgets respect ParticleStatus
        assertEquals(20, LatexCelestialFxV9.budgetForStatus(ParticleStatus.ALL));
        assertEquals(10, LatexCelestialFxV9.budgetForStatus(ParticleStatus.DECREASED));
        assertEquals(3, LatexCelestialFxV9.budgetForStatus(ParticleStatus.MINIMAL));

        // Shooting-star interval stays bounded & NaN-safe
        assertEquals(240, LatexCelestialFxV9.computeStarSpawnIntervalTicks(0.0f, ParticleStatus.ALL));
        assertEquals(240, LatexCelestialFxV9.computeStarSpawnIntervalTicks(Float.NaN, ParticleStatus.ALL));
        int midnightAll = LatexCelestialFxV9.computeStarSpawnIntervalTicks(1.0f, ParticleStatus.ALL);
        int midnightMin = LatexCelestialFxV9.computeStarSpawnIntervalTicks(1.0f, ParticleStatus.MINIMAL);
        assertTrue(midnightAll >= 24 && midnightAll < midnightMin);

        // Underground cavern mote gating strictly enforces Y < 50
        assertEquals(0, LatexCelestialFxV9.computeCavernMoteBudget(
                LatexCelestialFxV9.CAVERN_KIND_GEODE_PRIMARY, 50.0, ParticleStatus.ALL, 0L));
        assertEquals(0, LatexCelestialFxV9.computeCavernMoteBudget(
                LatexCelestialFxV9.CAVERN_KIND_MAGMA_PRIMARY, Double.NaN, ParticleStatus.ALL, 0L));
        assertTrue(LatexCelestialFxV9.computeCavernMoteBudget(
                LatexCelestialFxV9.CAVERN_KIND_GEODE_PRIMARY, 28.0, ParticleStatus.ALL, 0L) > 0);
        assertTrue(LatexCelestialFxV9.computeCavernMoteBudget(
                LatexCelestialFxV9.CAVERN_KIND_MAGMA_PRIMARY, 18.0, ParticleStatus.ALL, 0L) > 0);
        assertEquals(LatexCelestialFxV9.CAVERN_KIND_NONE, LatexCelestialFxV9.classifyDeepCavernBiome(null));

        // Verify canonical dimension & new v1.0.67 deep-cavern biome keys
        assertEquals("latexcraft:latex_dimension", LatexCelestialFxV9.LATEX_DIMENSION_KEY.identifier().toString());
        assertEquals("latexcraft:bioluminescent_geode_caverns",
                LatexCelestialFxV9.BIOLUMINESCENT_GEODE_CAVERNS_KEY.identifier().toString());
        assertEquals("latexcraft:obsidian_magma_abyss",
                LatexCelestialFxV9.OBSIDIAN_MAGMA_ABYSS_KEY.identifier().toString());

        // Verify Bliss-safe RGB anti-bloom cap (<= 232 per channel) across all 10 FX color constants
        int[] palette = {
                LatexCelestialFxV9.STAR_ROSE_HEAD_RGB,
                LatexCelestialFxV9.STAR_VIOLET_TAIL_RGB,
                LatexCelestialFxV9.STAR_CYAN_TAIL_RGB,
                LatexCelestialFxV9.GOO_DROP_ROSE_RGB,
                LatexCelestialFxV9.GOO_DROP_VIOLET_RGB,
                LatexCelestialFxV9.GOO_DROP_CYAN_RGB,
                LatexCelestialFxV9.GEODE_AMETHYST_SPORE_RGB,
                LatexCelestialFxV9.GEODE_ROSE_SPORE_RGB,
                LatexCelestialFxV9.MAGMA_EMBER_AMBER_RGB,
                LatexCelestialFxV9.MAGMA_EMBER_CRIMSON_RGB
        };
        for (int rgb : palette) {
            int r = (rgb >>> 16) & 0xFF;
            int g = (rgb >>> 8) & 0xFF;
            int b = rgb & 0xFF;
            assertTrue(r <= 232 && g <= 232 && b <= 232,
                    "Bliss anti-bloom cap (<=232) exceeded on RGB 0x" + Integer.toHexString(rgb));
        }
    }

    @Test
    void lifecycleNullGuardsResetCleanlyAndSourceIsClientIsolatedWithoutBom() throws IOException {
        LatexCelestialFxV9.tick(null, null, ParticleStatus.ALL);
        LatexCelestialFxV9.reset();
        assertEquals(0, LatexCelestialFxV9.activeStarCount());
        assertEquals(0, LatexCelestialFxV9.activeDropletCount());
        assertEquals(0, LatexCelestialFxV9.activeSplashRingCount());

        Path srcPath = moduleRoot.resolve(
                "src/main/java/com/latexcraft/v2/dim/client/LatexCelestialFxV9.java");
        assertTrue(Files.isRegularFile(srcPath));
        byte[] raw = Files.readAllBytes(srcPath);
        assertFalse(raw.length >= 3 && raw[0] == (byte) 0xEF && raw[1] == (byte) 0xBB && raw[2] == (byte) 0xBF,
                "UTF-8 BOM detected");
        String src = new String(raw, StandardCharsets.UTF_8);
        assertTrue(src.contains("package com.latexcraft.v2.dim.client;"));
        assertTrue(src.contains("BlockPos.MutableBlockPos SCRATCH_POS"));
        assertFalse(src.contains("SoundEvents."), "Must use custom LatexCraft SFX only");
    }
}
