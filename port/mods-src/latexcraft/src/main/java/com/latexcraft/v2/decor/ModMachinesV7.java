package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Wave v1.0.65 registry for **4 Interactive Functional Dimension Machines**:
 * <ol>
 *   <li>{@code latexcraft:latex_resonance_beacon} — Toggleable Sanctuary Aura (Speed I + Night Vision + Regen I, light=15)</li>
 *   <li>{@code latexcraft:amethyst_crystal_anvil} — Zero-XP 35% durability repair for LatexCraft gear</li>
 *   <li>{@code latexcraft:obsidian_portal_waystone} — Ornate resonance anchor waystone (light=12)</li>
 *   <li>{@code latexcraft:velvet_alchemy_cauldron} — Multi-formula Latex Elixir &amp; Lotus Tea cauldron (light=10)</li>
 * </ol>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client imports, zero shared-file
 * edits): call {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during bootstrap.
 */
public final class ModMachinesV7 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String LATEX_RESONANCE_BEACON_ID = FunctionalMachineV7Math.LATEX_RESONANCE_BEACON_ID;
    public static final String AMETHYST_CRYSTAL_ANVIL_ID = FunctionalMachineV7Math.AMETHYST_CRYSTAL_ANVIL_ID;
    public static final String OBSIDIAN_PORTAL_WAYSTONE_ID = FunctionalMachineV7Math.OBSIDIAN_PORTAL_WAYSTONE_ID;
    public static final String VELVET_ALCHEMY_CAULDRON_ID = FunctionalMachineV7Math.VELVET_ALCHEMY_CAULDRON_ID;

    public static final List<String> MACHINE_BLOCK_IDS = List.of(
            LATEX_RESONANCE_BEACON_ID,
            AMETHYST_CRYSTAL_ANVIL_ID,
            OBSIDIAN_PORTAL_WAYSTONE_ID,
            VELVET_ALCHEMY_CAULDRON_ID
    );

    public static final List<String> ALL_BLOCK_IDS = MACHINE_BLOCK_IDS;

    private static volatile @Nullable RegisteredMachinesV7 registered;

    private ModMachinesV7() {}

    /**
     * Registers all 4 Functional Dimension Machine blocks and matching fire-resistant
     * {@link BlockItem}s into the caller-supplied DeferredRegisters.
     */
    public static RegisteredMachinesV7 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<LatexResonanceBeaconBlock> beacon = blocks.registerBlock(
                LATEX_RESONANCE_BEACON_ID,
                LatexResonanceBeaconBlock::new,
                props -> baseMachineProps(props, MapColor.COLOR_PINK)
                        .strength(4.5F, 24.0F)
                        .sound(BlockSoundSets.AMETHYST_BLOCK)
                        .lightLevel(state -> state.getValue(LatexResonanceBeaconBlock.ACTIVE)
                                ? FunctionalMachineV7Math.BEACON_ACTIVE_LIGHT
                                : FunctionalMachineV7Math.BEACON_STANDBY_LIGHT)
        );

        DeferredBlock<AmethystCrystalAnvilBlock> anvil = blocks.registerBlock(
                AMETHYST_CRYSTAL_ANVIL_ID,
                AmethystCrystalAnvilBlock::new,
                props -> baseMachineProps(props, MapColor.COLOR_PURPLE)
                        .strength(5.0F, 36.0F)
                        .sound(BlockSoundSets.ANVIL)
                        .lightLevel(state -> FunctionalMachineV7Math.ANVIL_LIGHT)
        );

        DeferredBlock<ObsidianPortalWaystoneBlock> waystone = blocks.registerBlock(
                OBSIDIAN_PORTAL_WAYSTONE_ID,
                ObsidianPortalWaystoneBlock::new,
                props -> baseMachineProps(props, MapColor.COLOR_BLACK)
                        .strength(4.8F, 28.0F)
                        .sound(BlockSoundSets.BASALT)
                        .lightLevel(state -> FunctionalMachineV7Math.WAYSTONE_LIGHT)
        );

        DeferredBlock<VelvetAlchemyCauldronBlock> cauldron = blocks.registerBlock(
                VELVET_ALCHEMY_CAULDRON_ID,
                VelvetAlchemyCauldronBlock::new,
                props -> baseMachineProps(props, MapColor.COLOR_MAGENTA)
                        .strength(3.8F, 18.0F)
                        .sound(BlockSoundSets.METAL)
                        .lightLevel(state -> FunctionalMachineV7Math.CAULDRON_LIGHT)
        );

        DeferredItem<BlockItem> beaconItem = items.registerSimpleBlockItem(
                beacon, props -> props.rarity(Rarity.RARE).fireResistant());
        DeferredItem<BlockItem> anvilItem = items.registerSimpleBlockItem(
                anvil, props -> props.rarity(Rarity.RARE).fireResistant());
        DeferredItem<BlockItem> waystoneItem = items.registerSimpleBlockItem(
                waystone, props -> props.rarity(Rarity.RARE).fireResistant());
        DeferredItem<BlockItem> cauldronItem = items.registerSimpleBlockItem(
                cauldron, props -> props.rarity(Rarity.RARE).fireResistant());

        RegisteredMachinesV7 result = new RegisteredMachinesV7(
                beacon, anvil, waystone, cauldron,
                beaconItem, anvilItem, waystoneItem, cauldronItem
        );
        registered = result;
        return result;
    }

    public static @Nullable RegisteredMachinesV7 getRegistered() {
        return registered;
    }

    private static BlockBehaviour.Properties baseMachineProps(BlockBehaviour.Properties props, MapColor color) {
        return props
                .mapColor(color)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .isRedstoneConductor((s, l, p) -> false)
                .isSuffocating((s, l, p) -> false)
                .isViewBlocking((s, l, p, a) -> false);
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredMachinesV7(
            DeferredBlock<LatexResonanceBeaconBlock> latexResonanceBeacon,
            DeferredBlock<AmethystCrystalAnvilBlock> amethystCrystalAnvil,
            DeferredBlock<ObsidianPortalWaystoneBlock> obsidianPortalWaystone,
            DeferredBlock<VelvetAlchemyCauldronBlock> velvetAlchemyCauldron,
            DeferredItem<BlockItem> latexResonanceBeaconItem,
            DeferredItem<BlockItem> amethystCrystalAnvilItem,
            DeferredItem<BlockItem> obsidianPortalWaystoneItem,
            DeferredItem<BlockItem> velvetAlchemyCauldronItem
    ) {
        public List<DeferredBlock<? extends Block>> blocksAsList() {
            return List.of(latexResonanceBeacon, amethystCrystalAnvil, obsidianPortalWaystone, velvetAlchemyCauldron);
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(latexResonanceBeaconItem, amethystCrystalAnvilItem,
                    obsidianPortalWaystoneItem, velvetAlchemyCauldronItem);
        }
    }
}
