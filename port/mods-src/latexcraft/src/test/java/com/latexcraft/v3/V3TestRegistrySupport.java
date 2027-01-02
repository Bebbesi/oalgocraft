package com.latexcraft.v3;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v3.blocks.decor.ModDecorV3;
import com.latexcraft.v3.blocks.flora.ModFloraV3;
import com.latexcraft.v3.blocks.geology.ModGeologyV3;
import com.latexcraft.v3.blocks.structure.ModStructureBlocksV3;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.ore.minerals.ModNewMineralsV3;
import com.latexcraft.v3.ore.vanilla.ModVanillaDimOresV3;
import com.latexcraft.v3.trees.ModTreesV3;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.Stream;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Shared pure-Java V3 registry & disk-biome helper for cross-wave JUnit integration tests.
 *
 * <p>Reads directly from the real V3 {@link DeferredRegister} instances (without attaching them to
 * an event bus) so legacy v1/v2 tests remain 100% strict against actual registered V3 IDs.
 */
public final class V3TestRegistrySupport {

    private static final List<DeferredRegister<?>> V3_BLOCK_REGISTERS = List.of(
            ModDecorV3.BLOCKS,
            ModFloraV3.BLOCKS,
            ModGeologyV3.BLOCKS,
            ModMoltenFluidV3.BLOCKS,
            ModFoundryLaminatorV3.BLOCKS,
            RefineryMachinesV3.BLOCKS,
            ModSynthesisMachinesV3.BLOCKS,
            ModVulcanizerExtruderV3.BLOCKS,
            ModNewMineralsV3.BLOCKS,
            ModVanillaDimOresV3.BLOCKS,
            ModTreesV3.BLOCKS
    );

    private static final List<DeferredRegister<?>> V3_ITEM_REGISTERS = List.of(
            ModDecorV3.ITEMS,
            ModFloraV3.ITEMS,
            ModGeologyV3.ITEMS,
            ModMoltenFluidV3.ITEMS,
            ModFoundryLaminatorV3.ITEMS,
            RefineryMachinesV3.ITEMS,
            ModSynthesisMachinesV3.ITEMS,
            ModVulcanizerExtruderV3.ITEMS,
            ModNewMineralsV3.ITEMS,
            ModVanillaDimOresV3.ITEMS,
            ModTreesV3.ITEMS
    );

    private static final List<DeferredRegister<?>> V3_FLUID_REGISTERS = List.of(
            ModMoltenFluidV3.FLUIDS
    );

    private static final List<DeferredRegister<?>> V3_RECIPE_REGISTERS = List.of(
            ModFoundryLaminatorV3.RECIPE_TYPES,
            ModFoundryLaminatorV3.RECIPE_SERIALIZERS,
            RefineryMachinesV3.RECIPE_TYPES,
            RefineryMachinesV3.RECIPE_SERIALIZERS,
            ModSynthesisMachinesV3.RECIPE_TYPES,
            ModSynthesisMachinesV3.RECIPE_SERIALIZERS,
            ModVulcanizerExtruderV3.RECIPE_TYPES,
            ModVulcanizerExtruderV3.RECIPE_SERIALIZERS
    );

    private static final List<DeferredRegister<?>> V3_SOUND_REGISTERS = List.of(
            ModVulcanizerExtruderV3.SOUNDS
    );

    private static final List<DeferredRegister<?>> V3_WORLDGEN_REGISTERS = List.of(
            ModTreesV3.TRUNK_PLACERS,
            ModTreesV3.FOLIAGE_PLACERS,
            ModTreesV3.ROOT_PLACERS,
            ModTreesV3.TREE_DECORATORS
    );

    private static final List<DeferredRegister<?>> V3_MISC_REGISTERS = List.of(
            ModFoundryLaminatorV3.BLOCK_ENTITIES,
            ModFoundryLaminatorV3.MENUS,
            RefineryMachinesV3.BLOCK_ENTITIES,
            RefineryMachinesV3.MENUS,
            ModSynthesisMachinesV3.BLOCK_ENTITIES,
            ModSynthesisMachinesV3.MENUS,
            ModVulcanizerExtruderV3.BLOCK_ENTITIES,
            ModVulcanizerExtruderV3.MENUS
    );

    private V3TestRegistrySupport() {}

    public static Set<String> allV3BlockIds() {
        Set<String> out = new LinkedHashSet<>(collectPaths(V3_BLOCK_REGISTERS));
        out.addAll(ModStructureBlocksV3.REGISTERED_BLOCK_IDS);
        return Set.copyOf(out);
    }

    public static Set<String> allV3ItemIds() {
        Set<String> out = new LinkedHashSet<>(collectPaths(V3_ITEM_REGISTERS));
        out.addAll(ModStructureBlocksV3.REGISTERED_BLOCK_IDS);
        return Set.copyOf(out);
    }

    public static Set<String> allV3FluidIds() {
        return collectPaths(V3_FLUID_REGISTERS);
    }

    public static Set<String> allV3RecipeIds() {
        return collectPaths(V3_RECIPE_REGISTERS);
    }

    public static Set<String> allV3SoundIds() {
        return collectPaths(V3_SOUND_REGISTERS);
    }

    public static Set<String> allV3WorldgenPlacerIds() {
        return collectPaths(V3_WORLDGEN_REGISTERS);
    }

    public static Set<String> allV3CanonicalIds() {
        Set<String> all = new LinkedHashSet<>();
        all.addAll(allV3BlockIds());
        all.addAll(allV3ItemIds());
        all.addAll(allV3FluidIds());
        all.addAll(allV3RecipeIds());
        all.addAll(allV3SoundIds());
        all.addAll(allV3WorldgenPlacerIds());
        all.addAll(collectPaths(V3_MISC_REGISTERS));
        return Set.copyOf(all);
    }

    /**
     * Returns all active {@code latexcraft:<biome>} IDs present under
     * {@code <dataRoot>/worldgen/biome/*.json}.
     */
    public static Set<String> allDiskBiomeRefs(Path dataRoot) throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        Set<String> refs = new LinkedHashSet<>();
        try (Stream<Path> walk = Files.list(biomeDir)) {
            walk.filter(p -> Files.isRegularFile(p)
                            && p.getFileName().toString().endsWith(".json")
                            && !p.getFileName().toString().startsWith("_"))
                    .sorted()
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        refs.add("latexcraft:" + fn.substring(0, fn.length() - 5));
                    });
        }
        return Set.copyOf(refs);
    }

    /**
     * Enforces both zero regression on legacy expected biomes AND zero unknown/typo biome IDs
     * against all 62 active Latex Dimension biomes on disk.
     */
    public static void assertValidExpandedBiomeTag(
            Collection<String> expectedLegacyBiomes,
            Collection<String> actualBiomes,
            Path dataRoot,
            String context
    ) throws IOException {
        assertTrue(actualBiomes.containsAll(expectedLegacyBiomes),
                context + ": missing legacy biome(s); expected all of " + expectedLegacyBiomes
                        + ", got " + actualBiomes);
        Set<String> validAll = allDiskBiomeRefs(dataRoot);
        for (String biome : actualBiomes) {
            assertTrue(validAll.contains(biome),
                    context + ": unknown biome in has_structure tag: " + biome);
        }
    }

    private static Set<String> collectPaths(List<DeferredRegister<?>> registers) {
        Set<String> out = new LinkedHashSet<>();
        for (DeferredRegister<?> reg : registers) {
            for (DeferredHolder<?, ?> holder : reg.getEntries()) {
                out.add(holder.getId().getPath());
            }
        }
        return Set.copyOf(out);
    }
}
