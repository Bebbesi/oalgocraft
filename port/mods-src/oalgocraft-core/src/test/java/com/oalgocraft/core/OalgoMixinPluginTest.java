package com.oalgocraft.core;

import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class OalgoMixinPluginTest {
    private static final String[][] GATED_TARGETS = {
            {"appeng.menu.slot.CraftingTermSlot", "com.oalgocraft.core.mixin.Ae2CraftingTermSlotMixin"},
            {"com.blakebr0.mysticalagriculture.crafting.EssenceVesselColorManager",
                    "com.oalgocraft.core.mixin.EssenceVesselColorsMixin"},
            {"com.magistuarmory.block.PaviseBlockEntity", "com.oalgocraft.core.mixin.PaviseBlockEntityMixin"},
            {"committee.nova.mods.avaritia.util.ToolUtils", "com.oalgocraft.core.mixin.InfinityAxeMixin"},
            {"mcinterface261.BuilderEntityExisting", "com.oalgocraft.core.mixin.ImmersiveVehiclesEarlyDamageMixin"},
            {"dev.propulsionteam.propulsionsimulated.content.thruster.rcs_thruster.RcsThrusterBlockEntity",
                    "com.oalgocraft.core.mixin.PropulsionRcsThrusterUnloadMixin"},
            {"flaxbeard.immersivepetroleum.api.reservoir.ReservoirPolygon",
                    "com.oalgocraft.core.mixin.ReservoirScanMixin"},
            {"com.drmangotea.tfmg.content.engines.types.AbstractSmallEngineBlockEntity",
                    "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin"},
            {"com.drmangotea.tfmg.content.engines.types.turbine_engine.TurbineEngineBlockEntity",
                    "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin"},
            {"earth.terrarium.adastra.compat264.FluidCompat$Still", "com.oalgocraft.core.mixin.SourceFluidMixin"},
            {"com.hrznstudio.titanium.fluid.TitaniumFluid", "com.oalgocraft.core.mixin.TitaniumFluidMixin"},
            {"com.ninni.species.server.block.SpringlingEggBlock",
                    "com.oalgocraft.core.mixin.SpringlingEggBlockMixin"},
            {"earth.terrarium.adastra.common.entities.mob.Lunarian", "com.oalgocraft.core.mixin.AdAstraLunarianMixin"},
            {"earth.terrarium.adastra.common.entities.mob.LunarianWanderingTrader",
                    "com.oalgocraft.core.mixin.AdAstraLunarianMixin"},
            {"earth.terrarium.adastra.compat264.Pass38CommonCompat", "com.oalgocraft.core.mixin.AdAstraOffersMixin"},
            {"earth.terrarium.adastra.common.utils.ModUtils", "com.oalgocraft.core.mixin.AdAstraPlanetAgeMixin"},
            {"earth.terrarium.adastra.common.items.machines.EnergizerBlockItem",
                    "com.oalgocraft.core.mixin.AdAstraEnergizerMixin"},
            {"earth.terrarium.adastra.common.entities.mob.lunarians.LunarianWanderingTraderSpawner",
                    "com.oalgocraft.core.mixin.AdAstraTraderTimerMixin"},
            {"com.chaosthedude.explorerscompass.item.ExplorersCompassItem",
                    "com.oalgocraft.core.mixin.ExplorersCompassListMixin"},
            {"dev.shadowsoffire.fastbench.util.FastBenchUtil",
                    "com.oalgocraft.core.mixin.FastBenchUtilConflictMixin"},
            {"top.theillusivec4.curios.common.inventory.container.CuriosMenu",
                    "com.oalgocraft.core.mixin.CuriosMenuConflictMixin"},
            {"net.blay09.mods.cookingforblockheads.menu.CuttingBoardMenu",
                    "com.oalgocraft.core.mixin.CuttingBoardMenuConflictMixin"},
            {"blusunrize.immersiveengineering.common.gui.CraftingTableMenu",
                    "com.oalgocraft.core.mixin.IeCraftingTableMenuConflictMixin"},
            {"com.illusivesoulworks.polymorph.common.network.client.CPacketPlayerRecipeSelection",
                    "com.oalgocraft.core.mixin.PolymorphSelectionConflictMixin"},
            {"com.refinedmods.refinedstorage.common.grid.AbstractCraftingGridContainerMenu",
                    "com.oalgocraft.core.mixin.RefinedStorageMenuConflictMixin"},
            {"com.refinedmods.refinedstorage.common.support.RecipeMatrix",
                    "com.oalgocraft.core.mixin.RefinedStorageRecipeMatrixConflictMixin"},
            {"com.refinedmods.refinedstorage.common.grid.CraftingGridResultSlot",
                    "com.oalgocraft.core.mixin.RefinedStorageResultSlotConflictMixin"},
            {"com.lothrazar.storagenetwork.gui.ContainerNetwork",
                    "com.oalgocraft.core.mixin.StorageNetworkConflictMixin"},
            {"slimeknights.tconstruct.tables.block.entity.table.CraftingStationBlockEntity",
                    "com.oalgocraft.core.mixin.TinkersCraftingStationConflictMixin"},
            {"com.tom.storagemod.block.entity.CraftingTerminalBlockEntity",
                    "com.oalgocraft.core.mixin.TomsStorageConflictMixin"},
            {"com.tom.storagemod.menu.CraftingTerminalMenu",
                    "com.oalgocraft.core.mixin.TomsStorageMenuConflictMixin"},
            {"com.tom.storagemod.menu.CraftingTerminalMenu$Result",
                    "com.oalgocraft.core.mixin.TomsStorageResultSlotConflictMixin"},
            {"quek.undergarden.compat.jei.category.InfusingJEIRecipeCategory",
                    "com.oalgocraft.core.mixin.client.UndergardenInfusingRecipeTypeMixin"},
            {"com.niko.voicespells.client.ClientEvents",
                    "com.oalgocraft.core.mixin.client.VoiceSpellsClientEventsMixin"},
            {"com.niko.voicespells.client.VoiceController",
                    "com.oalgocraft.core.mixin.client.VoiceSpellsControllerMixin"},
            {"com.seibel.distanthorizons.core.file.fullDatafile.V2.FullDataSourceProviderV2",
                    "com.oalgocraft.core.mixin.DhSeedCacheGuardMixin"},
            {"com.ordana.spelunkery.blocks.nephrite.NephriteFountainBlock",
                    "com.oalgocraft.core.mixin.LegacyUseMixin"},
            {"cy.jdkdigital.productivebees.common.block.entity.AdvancedBeehiveBlockEntityAbstract",
                    "com.oalgocraft.core.mixin.ProductiveBeesHiveMixin"},
            {"com.hrznstudio.titanium.component.inventory.InventoryComponent",
                    "com.oalgocraft.core.mixin.TitaniumInventoryMixin"},
            {"com.hrznstudio.titanium.component.inventory.SidedInventoryComponent",
                    "com.oalgocraft.core.mixin.TitaniumPullMixin"},
            {"com.hrznstudio.titanium.component.inventory.MultiInventoryComponent$MultiInvCapabilityHandler",
                    "com.oalgocraft.core.mixin.TitaniumSidedInsertMixin"},
            {"com.hrznstudio.titanium.container.addon.UpdatableSlotItemHandler",
                    "com.oalgocraft.core.mixin.TitaniumSlotMixin"},
    };

    @Test
    void skipsOptionalMixinsWhenTargetClassIsAbsent() {
        for (String[] pair : GATED_TARGETS) {
            assertFalse(
                    OalgoMixinPlugin.shouldApplyMixin(pair[0], pair[1], ignored -> false),
                    pair[1] + " -> " + pair[0]);
        }
        assertFalse(OalgoMixinPlugin.shouldApplyMixin(null, GATED_TARGETS[0][1], ignored -> true));
    }

    @Test
    void appliesOptionalMixinsOnlyForPresentTargets() {
        String onlySmallEngine = "com.drmangotea.tfmg.content.engines.types.AbstractSmallEngineBlockEntity";
        Set<String> present = Set.of(onlySmallEngine);
        for (String[] pair : GATED_TARGETS) {
            boolean expected = present.contains(pair[0]);
            assertEquals(
                    expected,
                    OalgoMixinPlugin.shouldApplyMixin(pair[0], pair[1], present::contains),
                    pair[1] + " -> " + pair[0]);
        }
    }

    @Test
    void alwaysAppliesNonGatedMixinsWithoutProbing() {
        AtomicInteger probes = new AtomicInteger();
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(
                "net.minecraft.server.packs.resources.MultiPackResourceManager",
                "com.oalgocraft.core.mixin.MultiPackResourceManagerMixin",
                t -> {
                    probes.incrementAndGet();
                    return false;
                }));
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(
                "net.minecraft.world.entity.Entity",
                "com.oalgocraft.core.mixin.EntityMixin",
                t -> {
                    probes.incrementAndGet();
                    return false;
                }));
        assertEquals(0, probes.get());
    }

    @Test
    void targetClassExistsUsesRunTransformersTrueForNeoForge264() throws Exception {
        byte[] bytes;
        try (var in = OalgoMixinPluginTest.class.getResourceAsStream(
                "/com/oalgocraft/core/OalgoMixinPlugin.class")) {
            assertTrue(in != null, "OalgoMixinPlugin.class must be on test classpath");
            bytes = in.readAllBytes();
        }
        var node = new org.objectweb.asm.tree.ClassNode();
        new org.objectweb.asm.ClassReader(bytes).accept(node, 0);
        boolean checked = false;
        for (var m : node.methods) {
            if (!"targetClassExists".equals(m.name)) continue;
            for (var insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof org.objectweb.asm.tree.MethodInsnNode call
                        && "getClassNode".equals(call.name)) {
                    var prev = insn.getPrevious();
                    while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                    var runTxInsn = prev != null ? prev.getPrevious() : null;
                    while (runTxInsn != null && runTxInsn.getOpcode() < 0) runTxInsn = runTxInsn.getPrevious();
                    assertTrue(runTxInsn != null && runTxInsn.getOpcode() == org.objectweb.asm.Opcodes.ICONST_1,
                            "NeoForge 26.4 FMLClassBytecodeProvider rejects runTransformers=false");
                    checked = true;
                }
            }
        }
        assertTrue(checked, "Must inspect getClassNode call in targetClassExists");
    }

    @Test
    void gatesUtilIoPoolCapMixinOnlyWhenKrenoUtilVtIsActive() {
        String utilTarget = "net.minecraft.util.Util";
        String mixin = OalgoMixinPlugin.UTIL_IO_POOL_CAP_MIXIN;
        String kreno = OalgoMixinPlugin.KRENO_BOOTSTRAP_CLASS;

        assertFalse(OalgoMixinPlugin.shouldApplyMixin(utilTarget, mixin, kreno::equals, () -> true));
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(utilTarget, mixin, kreno::equals, () -> false));
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(utilTarget, mixin, ignored -> false, () -> true));
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(utilTarget, mixin, ignored -> false, () -> false));
    }

    @Test
    void parsesKrenoUtilVtFlagSafely() {
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt(null));
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt(""));
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\n  textFilterVT: true\n"));
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\r\n  utilVT: true # comment\r\n"));
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt("other:\n  utilVT: false\nmixin:\n  textFilterVT: true\n"));
        assertFalse(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\n  utilVT: false\n"));
        assertFalse(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\r\n  utilVT: \"false\" # disabled\r\n"));
        assertFalse(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\n  utilVT: 'FALSE'\n"));
        assertTrue(OalgoMixinPlugin.parseKrenoUtilVt("mixin:\n  utilVT: invalid\n"));
    }
}
