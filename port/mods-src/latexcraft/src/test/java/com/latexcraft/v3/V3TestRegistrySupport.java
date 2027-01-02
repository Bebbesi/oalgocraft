package com.latexcraft.v3;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v3.blocks.decor.ModDecorV3;
import com.latexcraft.v3.blocks.flora.ModFloraV3;
import com.latexcraft.v3.blocks.geology.ModGeologyV3;
import com.latexcraft.v3.blocks.structure.ModStructureBlocksV3;
import com.latexcraft.v3.boss.goomother.ModGooMotherBossV3;
import com.latexcraft.v3.boss.inquisitor.ModArchInquisitorBossV3;
import com.latexcraft.v3.boss.juggernaut.ModBossJuggernautV3;
import com.latexcraft.v3.boss.kraken.ModKrakenBossV3;
import com.latexcraft.v3.boss.leviathan.ModObsidianLeviathanV3;
import com.latexcraft.v3.boss.seraph.ModPrismaticSeraphBossV3;
import com.latexcraft.v3.fluid.ModMoltenFluidV3;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.mob.aqua.ambient.ModAquaAmbientMobsV3;
import com.latexcraft.v3.mob.aqua.benthic.ModAquaBenthicMobsV3;
import com.latexcraft.v3.mob.aqua.pelagic.ModAquaPelagicMobsV3;
import com.latexcraft.v3.mob.aqua.predators.ModAquaPredatorsV3;
import com.latexcraft.v3.mob.aqua.reef.ModAquaReefMobsV3;
import com.latexcraft.v3.mob.cavern.ModCavernMobsV3;
import com.latexcraft.v3.mob.crystal.ModCrystalMobsV3;
import com.latexcraft.v3.mob.fanatic.ModMobFanaticsV3;
import com.latexcraft.v3.mob.lush.ModLushMobsV3;
import com.latexcraft.v3.mob.volcanic.ModVolcanicMobsV3;
import com.latexcraft.v3.ore.minerals.ModNewMineralsV3;
import com.latexcraft.v3.ore.vanilla.ModVanillaDimOresV3;
import com.latexcraft.v3.trees.ModTreesV3;
import com.latexcraft.v3.weapon.boss.ModBossWeaponsV3;
import com.latexcraft.v3.weapon.melee.ModMeleeWeaponsV3;
import com.latexcraft.v3.weapon.ranged.ModRangedWeaponsV3;
import com.latexcraft.v3.weapon.tactical.ModTacticalGearV3;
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
 * Shared pure-Java V3 registry & disk-biome/structure helper for cross-wave JUnit integration tests.
 *
 * <p>Reads directly from the real V3 {@link DeferredRegister} instances (without attaching them to
 * an event bus) so legacy v1/v2 tests remain 100% strict against actual registered V3 IDs across
 * Wave 1 (blocks, ores, trees, flora, geology, machines, fluids) and Wave 2 (6 giant bosses,
 * 15 aquatic species, 18 biome/cavern/fanatic mobs, 20 weapons &amp; tactical gear, 66 structures).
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
            ModTreesV3.BLOCKS,
            // Wave 2 Boss summon altars
            ModGooMotherBossV3.BLOCKS,
            ModArchInquisitorBossV3.BLOCKS,
            ModBossJuggernautV3.BLOCKS,
            ModKrakenBossV3.BLOCKS,
            ModObsidianLeviathanV3.BLOCKS,
            ModPrismaticSeraphBossV3.BLOCKS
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
            ModTreesV3.ITEMS,
            // Wave 2 Bosses (altar block-items, spawn eggs, trophy cores)
            ModGooMotherBossV3.ITEMS,
            ModArchInquisitorBossV3.ITEMS,
            ModBossJuggernautV3.ITEMS,
            ModKrakenBossV3.ITEMS,
            ModObsidianLeviathanV3.ITEMS,
            ModPrismaticSeraphBossV3.ITEMS,
            // Wave 2 Aquatic mobs (spawn eggs + drops)
            ModAquaAmbientMobsV3.ITEMS,
            ModAquaBenthicMobsV3.ITEMS,
            ModAquaPelagicMobsV3.ITEMS,
            ModAquaPredatorsV3.ITEMS,
            ModAquaReefMobsV3.ITEMS,
            // Wave 2 Terrestrial, volcanic, fanatic, crystal & cavern mobs
            ModCavernMobsV3.ITEMS,
            ModCrystalMobsV3.ITEMS,
            ModMobFanaticsV3.ITEMS,
            ModLushMobsV3.ITEMS,
            ModVolcanicMobsV3.ITEMS,
            // Wave 2 Weapons & tactical gear
            ModBossWeaponsV3.ITEMS,
            ModMeleeWeaponsV3.ITEMS,
            ModRangedWeaponsV3.ITEMS,
            ModTacticalGearV3.ITEMS
    );

    private static final List<DeferredRegister<?>> V3_ENTITY_REGISTERS = List.of(
            // Wave 2 Giant Bosses (plus boss projectiles)
            ModGooMotherBossV3.ENTITY_TYPES,
            ModArchInquisitorBossV3.ENTITIES,
            ModBossJuggernautV3.ENTITY_TYPES,
            ModKrakenBossV3.ENTITY_TYPES,
            ModObsidianLeviathanV3.ENTITY_TYPES,
            ModPrismaticSeraphBossV3.ENTITY_TYPES,
            // Wave 2 Aquatic species (15)
            ModAquaAmbientMobsV3.ENTITY_TYPES,
            ModAquaBenthicMobsV3.ENTITY_TYPES,
            ModAquaPelagicMobsV3.ENTITY_TYPES,
            ModAquaPredatorsV3.ENTITY_TYPES,
            ModAquaReefMobsV3.ENTITY_TYPES,
            // Wave 2 Terrestrial, volcanic, fanatic, crystal & cavern species (18)
            ModCavernMobsV3.ENTITY_TYPES,
            ModCrystalMobsV3.ENTITIES,
            ModMobFanaticsV3.ENTITIES,
            ModLushMobsV3.ENTITY_TYPES,
            ModVolcanicMobsV3.ENTITIES,
            // Wave 2 Weapon & grapple projectiles
            ModRangedWeaponsV3.ENTITY_TYPES,
            ModTacticalGearV3.ENTITY_TYPES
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
            ModVulcanizerExtruderV3.SOUNDS,
            // Wave 2 Giant Bosses & Mob SFX
            ModGooMotherBossV3.SOUNDS,
            ModArchInquisitorBossV3.SOUNDS,
            ModBossJuggernautV3.SOUNDS,
            ModKrakenBossV3.SOUNDS,
            ModObsidianLeviathanV3.SOUNDS,
            ModPrismaticSeraphBossV3.SOUNDS,
            ModCavernMobsV3.SOUNDS,
            ModCrystalMobsV3.SOUNDS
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

    private static final Set<String> V3_BOSS_ENTITY_IDS = Set.of(
            "v3_obsidian_leviathan",
            "v3_arch_inquisitor",
            "v3_abyssal_kraken_empress",
            "v3_ferro_juggernaut",
            "v3_prismatic_seraph",
            "v3_primordial_goomother"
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

    public static Set<String> allV3EntityIds() {
        return collectPaths(V3_ENTITY_REGISTERS);
    }

    public static Set<String> allV3BossEntityIds() {
        return V3_BOSS_ENTITY_IDS;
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
        all.addAll(allV3EntityIds());
        all.addAll(allV3FluidIds());
        all.addAll(allV3RecipeIds());
        all.addAll(allV3SoundIds());
        all.addAll(allV3WorldgenPlacerIds());
        all.addAll(collectPaths(V3_MISC_REGISTERS));
        return Set.copyOf(all);
    }

    /**
     * Returns all active {@code worldgen/structure/*.json} structure IDs (bare paths without
     * namespace) present under {@code <dataRoot>/worldgen/structure/}.
     */
    public static Set<String> allDiskStructureIds(Path dataRoot) throws IOException {
        Path structDir = dataRoot.resolve("worldgen/structure");
        Set<String> ids = new LinkedHashSet<>();
        try (Stream<Path> walk = Files.list(structDir)) {
            walk.filter(p -> Files.isRegularFile(p)
                            && p.getFileName().toString().endsWith(".json")
                            && !p.getFileName().toString().startsWith("_"))
                    .sorted()
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        ids.add(fn.substring(0, fn.length() - 5));
                    });
        }
        return Set.copyOf(ids);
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
