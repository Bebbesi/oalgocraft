package com.techoptimizer.detection;

import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TechModAdapter;
import java.util.Set;
import net.minecraft.world.level.block.entity.BlockEntityType;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ModDetectionManagerTest {
    private interface FakeEnergyStorage {}

    private static final class CustomMachineEntity implements FakeEnergyStorage {}

    private static final class PlainSignEntity {}

    @Test
    void registersAllSeventeenBuiltInTechModAdaptersAndPackAddons() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));
        assertEquals(17, manager.getRegisteredAdapters().size());

        Set<String> expectedMods = Set.of(
            "create", "mekanism", "ae2", "refinedstorage", "thermal",
            "immersiveengineering", "industrialforegoing", "gtceu",
            "modern_industrialization", "powah", "enderio",
            "pneumaticcraft", "fluxnetworks", "rftoolsbase",
            "oritech", "nuclearcraftneohaul", "pipez"
        );
        for (String modId : expectedMods) {
            assertTrue(manager.findAdapter(modId).isPresent(), "Missing adapter for " + modId);
        }
        // Alias lookups across OalgoCraft 26.4 suites
        assertTrue(manager.findAdapter("rftoolsutility").isPresent());
        assertTrue(manager.findAdapter("xnet").isPresent());
        assertTrue(manager.findAdapter("thermal_expansion").isPresent());
        assertTrue(manager.findAdapter("gregtech").isPresent());
        assertTrue(manager.findAdapter("createcasing").isPresent());
        assertTrue(manager.findAdapter("createdieselgenerators").isPresent());
        assertTrue(manager.findAdapter("createnuclear").isPresent());
        assertTrue(manager.findAdapter("extendedae").isPresent());
        assertTrue(manager.findAdapter("megacells").isPresent());
        assertTrue(manager.findAdapter("mekanism_extras").isPresent());
        assertTrue(manager.findAdapter("immersivepetroleum").isPresent());
        assertTrue(manager.findAdapter("immersivetechnology").isPresent());
        assertTrue(manager.findAdapter("endercore").isPresent());
        assertTrue(manager.findAdapter("modularrouters").isPresent());
        assertTrue(manager.findAdapter("toms_storage").isPresent());
    }

    @Test
    void classifiesOritechNuclearCraftPowahCreateAndAe2FlagsAccurately() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));

        DetectionResult oritechDrill = manager.detectByMetadata("oritech:deep_drill", "oritech", Object.class, true);
        assertTrue(oritechDrill.techMachine());
        assertEquals(TechMachineCategory.MULTIBLOCK, oritechDrill.category());
        assertTrue(oritechDrill.criticalVisual());
        assertEquals("oritech", oritechDrill.adapterId());

        DetectionResult ncFission = manager.detectByMetadata("nuclearcraftneohaul:fission_controller", "nuclearcraftneohaul", Object.class, false);
        assertTrue(ncFission.techMachine());
        assertEquals(TechMachineCategory.MULTIBLOCK, ncFission.category());
        assertTrue(ncFission.criticalVisual());

        DetectionResult ncManu = manager.detectByMetadata("nuclearcraftneohaul:manufactory", "nuclearcraftneohaul", Object.class, false);
        assertEquals(TechMachineCategory.PROCESSING_MACHINE, ncManu.category());

        DetectionResult powahRod = manager.detectByMetadata("powah:energizing_rod", "powah", Object.class, true);
        assertTrue(powahRod.criticalVisual(), "Powah energizing_rod beams must be marked critical");

        DetectionResult createArm = manager.detectByMetadata("create:mechanical_arm", "create", Object.class, true);
        assertEquals(TechMachineCategory.ITEM_CONDUIT, createArm.category());
        assertTrue(createArm.dynamicCacheUnsafe(), "Dynamic Create BER must bypass RenderStateCache");

        DetectionResult createAlarm = manager.detectByMetadata("create:alarm_block", "create", Object.class, false);
        assertFalse(createAlarm.category() == TechMachineCategory.ITEM_CONDUIT,
            "\"arm\" substring must not misclassify alarm blocks");

        DetectionResult ae2Monitor = manager.detectByMetadata("ae2:storage_monitor", "ae2", Object.class, true);
        assertTrue(ae2Monitor.dynamicCacheUnsafe(), "AE2 live monitors must bypass RenderStateCache");

        DetectionResult ieCoke = manager.detectByMetadata("immersiveengineering:coke_oven", "immersiveengineering", Object.class, false);
        assertEquals(TechMachineCategory.MULTIBLOCK, ieCoke.category());

        DetectionResult botaniaDecor = manager.detectByMetadata("botania:floating_flower", "botania", PlainSignEntity.class, false);
        assertFalse(botaniaDecor.techMachine(), "Magic mods must not trigger generic tech fallback");

        DetectionResult upperCaseCache = manager.detectByMetadata("CREATE:SHAFT", "CREATE", Object.class, true);
        assertEquals("create", upperCaseCache.adapterId());
        assertTrue(manager.findAdapterOrNull("CREATE") != null);
    }

    @Test
    void detectsKnownAdapterAndClassifiesCategory() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));

        DetectionResult createBelt = manager.detectByMetadata("create:belt", "create", Object.class, true);
        assertTrue(createBelt.techMachine());
        assertEquals(TechMachineCategory.ITEM_CONDUIT, createBelt.category());
        assertEquals("create", createBelt.adapterId());

        DetectionResult mekTurbine = manager.detectByMetadata("mekanismgenerators:turbine_casing", "mekanismgenerators", Object.class, false);
        assertTrue(mekTurbine.techMachine());
        assertEquals(TechMachineCategory.MULTIBLOCK, mekTurbine.category());
        assertEquals("mekanism", mekTurbine.adapterId());
    }

    @Test
    void fallbackDetectsViaNamespaceHierarchyAndCustomRenderer() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));

        DetectionResult modHeuristic = manager.detectByMetadata("supertech:ore_washer", "supertech", Object.class, false);
        assertTrue(modHeuristic.techMachine());
        assertEquals("fallback", modHeuristic.adapterId());

        DetectionResult hierarchyMatch = manager.detectByMetadata("somemod:widget", "somemod", CustomMachineEntity.class, false);
        assertTrue(hierarchyMatch.techMachine());
        assertEquals("class_hierarchy", hierarchyMatch.reason());

        DetectionResult customBerKeyword = manager.detectByMetadata("somemod:kinetic_pump", "somemod", PlainSignEntity.class, true);
        assertTrue(customBerKeyword.techMachine());
        assertEquals(TechMachineCategory.FLUID_PIPE, customBerKeyword.category());

        DetectionResult vanillaSign = manager.detectByMetadata("minecraft:sign", "minecraft", PlainSignEntity.class, true);
        assertFalse(vanillaSign.techMachine());
        assertFalse(vanillaSign.shouldTrack());
    }

    @Test
    void respectsWhitelistBlacklistAndExcludedMods() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(
            Set.of("minecraft:beacon"),
            Set.of("create:cogwheel"),
            Set.of("mekanism")
        ));

        DetectionResult whitelisted = manager.detectByMetadata("minecraft:beacon", "minecraft", PlainSignEntity.class, true);
        assertTrue(whitelisted.whitelisted());
        assertTrue(whitelisted.shouldTrack());

        DetectionResult blacklisted = manager.detectByMetadata("create:cogwheel", "create", Object.class, true);
        assertTrue(blacklisted.blacklisted());
        assertTrue(blacklisted.shouldTrack());

        DetectionResult excluded = manager.detectByMetadata("mekanism:enrichment_chamber", "mekanism", Object.class, true);
        assertTrue(excluded.modExcluded());
        assertFalse(excluded.shouldTrack());
    }

    @Test
    void clearCacheResetsCachedTypeCount() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));
        assertEquals(0, manager.getCachedTypeCount());
        manager.clearCache();
        assertEquals(0, manager.getCachedTypeCount());
    }

    @Test
    void findAdapterCachesLookupsAndInvalidatesOnRegister() {
        ModDetectionManager manager = new ModDetectionManager(simplePolicy(Set.of(), Set.of(), Set.of()));
        assertTrue(manager.findAdapter("customtech").isEmpty());
        assertTrue(manager.findAdapter("CUSTOMTECH").isEmpty());

        TechModAdapter adapter = new TechModAdapter() {
            @Override
            public String getModId() {
                return "customtech";
            }

            @Override
            public boolean isAvailable() {
                return true;
            }

            @Override
            public TechMachineCategory classify(net.minecraft.world.level.block.entity.BlockEntity be) {
                return TechMachineCategory.PROCESSING_MACHINE;
            }
        };
        manager.registerAdapter(adapter);
        assertEquals("customtech", manager.findAdapter("CUSTOMTECH").orElseThrow().getModId());
        assertEquals("create", manager.findAdapter("CREATE").orElseThrow().getModId());
        manager.clearCache();
        assertEquals("customtech", manager.findAdapter("customtech").orElseThrow().getModId());
    }

    private static DetectionPolicy simplePolicy(Set<String> whitelist, Set<String> blacklist, Set<String> excludedMods) {
        return new DetectionPolicy() {
            @Override
            public boolean isWhitelisted(String blockEntityId) {
                return whitelist.contains(blockEntityId);
            }

            @Override
            public boolean isBlacklisted(String blockEntityId) {
                return blacklist.contains(blockEntityId);
            }

            @Override
            public boolean isModExcluded(String modId) {
                return excludedMods.contains(modId);
            }

            @Override
            public boolean hasCustomRenderer(BlockEntityType<?> type) {
                return false;
            }
        };
    }
}
