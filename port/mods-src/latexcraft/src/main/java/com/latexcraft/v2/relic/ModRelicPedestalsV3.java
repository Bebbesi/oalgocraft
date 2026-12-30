package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.ModBossTrophiesV3;
import com.latexcraft.v2.relic.RelicPedestalBlock.PedestalVariant;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Track G (v1.0.61) registry module for LatexCraft's 5 sculpted 3D placeable Boss Trophy
 * Pedestals.
 *
 * <p>Kept strictly standalone and common-safe (zero client-only references, zero
 * shared-file edits): call {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} from
 * mod bootstrap to wire all 5 blocks and matching {@link RelicPedestalBlockItem}s cleanly:
 * <ul>
 *   <li>{@code latexcraft:obsidian_relic_pedestal} — Blank stepped obsidian/chrome display plinth</li>
 *   <li>{@code latexcraft:sovereign_crown_pedestal} — Abyssal Sovereign Crown display pedestal</li>
 *   <li>{@code latexcraft:broodmother_heart_pedestal} — Broodmother Crystal Heart display pedestal</li>
 *   <li>{@code latexcraft:architect_core_pedestal} — Architect Prime Core display pedestal</li>
 *   <li>{@code latexcraft:seraph_halo_pedestal} — Crimson Seraph Halo display pedestal</li>
 * </ul>
 */
public final class ModRelicPedestalsV3 {
    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String OBSIDIAN_RELIC_PEDESTAL_ID = "obsidian_relic_pedestal";
    public static final String SOVEREIGN_CROWN_PEDESTAL_ID = "sovereign_crown_pedestal";
    public static final String BROODMOTHER_HEART_PEDESTAL_ID = "broodmother_heart_pedestal";
    public static final String ARCHITECT_CORE_PEDESTAL_ID = "architect_core_pedestal";
    public static final String SERAPH_HALO_PEDESTAL_ID = "seraph_halo_pedestal";

    /** Canonical ordered list of all 5 Track G pedestal block/item IDs (bootstrap-free). */
    public static final List<String> PEDESTAL_IDS = List.of(
            OBSIDIAN_RELIC_PEDESTAL_ID,
            SOVEREIGN_CROWN_PEDESTAL_ID,
            BROODMOTHER_HEART_PEDESTAL_ID,
            ARCHITECT_CORE_PEDESTAL_ID,
            SERAPH_HALO_PEDESTAL_ID
    );

    /** Canonical mapping from each mounted pedestal ID to its source Track E boss trophy ID. */
    public static final Map<String, String> PEDESTAL_TO_TROPHY_ID = Map.of(
            SOVEREIGN_CROWN_PEDESTAL_ID, ModBossTrophiesV3.SOVEREIGN_ABYSSAL_CROWN_ID,
            BROODMOTHER_HEART_PEDESTAL_ID, ModBossTrophiesV3.BROODMOTHER_CRYSTAL_HEART_ID,
            ARCHITECT_CORE_PEDESTAL_ID, ModBossTrophiesV3.ARCHITECT_PRIME_CORE_ID,
            SERAPH_HALO_PEDESTAL_ID, ModBossTrophiesV3.CRIMSON_SERAPH_HALO_ID
    );

    private static volatile RegisteredPedestals registered;

    private ModRelicPedestalsV3() {}

    /**
     * Registers all 5 sculpted 3D boss trophy pedestal blocks and matching items into the
     * caller-supplied {@link DeferredRegister.Blocks} and {@link DeferredRegister.Items}.
     */
    public static RegisteredPedestals register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<RelicPedestalBlock> obsidianBlock = registerPedestalBlock(
                blocks, OBSIDIAN_RELIC_PEDESTAL_ID, PedestalVariant.BLANK, MapColor.COLOR_BLACK
        );
        DeferredBlock<RelicPedestalBlock> sovereignBlock = registerPedestalBlock(
                blocks, SOVEREIGN_CROWN_PEDESTAL_ID, PedestalVariant.SOVEREIGN_CROWN, MapColor.COLOR_PURPLE
        );
        DeferredBlock<RelicPedestalBlock> broodmotherBlock = registerPedestalBlock(
                blocks, BROODMOTHER_HEART_PEDESTAL_ID, PedestalVariant.BROODMOTHER_HEART, MapColor.COLOR_MAGENTA
        );
        DeferredBlock<RelicPedestalBlock> architectBlock = registerPedestalBlock(
                blocks, ARCHITECT_CORE_PEDESTAL_ID, PedestalVariant.ARCHITECT_CORE, MapColor.COLOR_CYAN
        );
        DeferredBlock<RelicPedestalBlock> seraphBlock = registerPedestalBlock(
                blocks, SERAPH_HALO_PEDESTAL_ID, PedestalVariant.SERAPH_HALO, MapColor.CRIMSON_STEM
        );

        // Register blank pedestal item first so mounted trophy pedestals cleanly bind it as craftRemainder
        DeferredItem<RelicPedestalBlockItem> obsidianItem = items.registerItem(
                OBSIDIAN_RELIC_PEDESTAL_ID,
                props -> new RelicPedestalBlockItem(obsidianBlock.get(), props, PedestalVariant.BLANK),
                props -> props.rarity(Rarity.RARE).fireResistant()
        );
        DeferredItem<RelicPedestalBlockItem> sovereignItem = registerMountedPedestalItem(
                items, SOVEREIGN_CROWN_PEDESTAL_ID, sovereignBlock, PedestalVariant.SOVEREIGN_CROWN, obsidianItem
        );
        DeferredItem<RelicPedestalBlockItem> broodmotherItem = registerMountedPedestalItem(
                items, BROODMOTHER_HEART_PEDESTAL_ID, broodmotherBlock, PedestalVariant.BROODMOTHER_HEART, obsidianItem
        );
        DeferredItem<RelicPedestalBlockItem> architectItem = registerMountedPedestalItem(
                items, ARCHITECT_CORE_PEDESTAL_ID, architectBlock, PedestalVariant.ARCHITECT_CORE, obsidianItem
        );
        DeferredItem<RelicPedestalBlockItem> seraphItem = registerMountedPedestalItem(
                items, SERAPH_HALO_PEDESTAL_ID, seraphBlock, PedestalVariant.SERAPH_HALO, obsidianItem
        );

        RegisteredPedestals bundle = new RegisteredPedestals(
                obsidianBlock,
                sovereignBlock,
                broodmotherBlock,
                architectBlock,
                seraphBlock,
                obsidianItem,
                sovereignItem,
                broodmotherItem,
                architectItem,
                seraphItem
        );
        registered = bundle;
        return bundle;
    }

    /** Returns the registered pedestal holder bundle, or {@code null} if not yet wired. */
    public static @Nullable RegisteredPedestals getRegistered() {
        return registered;
    }

    /** Resolves the blank {@code obsidian_relic_pedestal} block if registered. */
    static @Nullable Block resolveBlankPedestalBlock() {
        RegisteredPedestals reg = registered;
        return (reg != null && reg.obsidianRelicPedestal().isBound())
                ? reg.obsidianRelicPedestal().get()
                : null;
    }

    /** Resolves the mounted pedestal block corresponding to a held Track E boss trophy item. */
    static @Nullable Block resolveMountedPedestalForTrophy(Item heldItem) {
        RegisteredPedestals reg = registered;
        ModBossTrophiesV3.RegisteredTrophies trophies = ModBossTrophiesV3.getRegistered();
        if (reg == null || trophies == null || heldItem == null) {
            return null;
        }
        if (trophies.sovereignAbyssalCrown().isBound()
                && heldItem == trophies.sovereignAbyssalCrown().get()
                && reg.sovereignCrownPedestal().isBound()) {
            return reg.sovereignCrownPedestal().get();
        }
        if (trophies.broodmotherCrystalHeart().isBound()
                && heldItem == trophies.broodmotherCrystalHeart().get()
                && reg.broodmotherHeartPedestal().isBound()) {
            return reg.broodmotherHeartPedestal().get();
        }
        if (trophies.architectPrimeCore().isBound()
                && heldItem == trophies.architectPrimeCore().get()
                && reg.architectCorePedestal().isBound()) {
            return reg.architectCorePedestal().get();
        }
        if (trophies.crimsonSeraphHalo().isBound()
                && heldItem == trophies.crimsonSeraphHalo().get()
                && reg.seraphHaloPedestal().isBound()) {
            return reg.seraphHaloPedestal().get();
        }
        // Wave v1.0.63 Apex Boss Trophies (#5 Empress Obsidian Diadem & #6 Colossus Vulcan Heart)
        ModBossTrophiesV5.RegisteredTrophiesV5 trophiesV5 = ModBossTrophiesV5.getRegistered();
        if (trophiesV5 != null) {
            if (trophiesV5.empressObsidianDiadem().isBound()
                    && heldItem == trophiesV5.empressObsidianDiadem().get()
                    && trophiesV5.empressDiademPedestal().isBound()) {
                return trophiesV5.empressDiademPedestal().get();
            }
            if (trophiesV5.colossusVulcanHeart().isBound()
                    && heldItem == trophiesV5.colossusVulcanHeart().get()
                    && trophiesV5.colossusHeartPedestal().isBound()) {
                return trophiesV5.colossusHeartPedestal().get();
            }
        }
        // Wave v1.0.64 Centennial Boss Trophies (#7 Behemoth Abyssal Fang & #8 Matriarch Prismatic Crown)
        ModBossTrophiesV6.RegisteredTrophiesV6 trophiesV6 = ModBossTrophiesV6.getRegistered();
        if (trophiesV6 != null) {
            if (trophiesV6.behemothAbyssalFang().isBound()
                    && heldItem == trophiesV6.behemothAbyssalFang().get()
                    && trophiesV6.behemothFangPedestal().isBound()) {
                return trophiesV6.behemothFangPedestal().get();
            }
            if (trophiesV6.matriarchPrismaticCrown().isBound()
                    && heldItem == trophiesV6.matriarchPrismaticCrown().get()
                    && trophiesV6.matriarchCrownPedestal().isBound()) {
                return trophiesV6.matriarchCrownPedestal().get();
            }
        }
        // Wave v1.0.66 Grand Apotheosis Boss Trophies (#9 Archon Eclipse Halo & #10 Hydra Velvet Crown)
        ModRelicPantheonV8.RegisteredPantheonV8 pantheonV8 = ModRelicPantheonV8.getRegistered();
        if (pantheonV8 != null) {
            if (pantheonV8.archonEclipseHalo().isBound()
                    && heldItem == pantheonV8.archonEclipseHalo().get()
                    && pantheonV8.archonHaloPedestal().isBound()) {
                return pantheonV8.archonHaloPedestal().get();
            }
            if (pantheonV8.hydraVelvetCrown().isBound()
                    && heldItem == pantheonV8.hydraVelvetCrown().get()
                    && pantheonV8.hydraCrownPedestal().isBound()) {
                return pantheonV8.hydraCrownPedestal().get();
            }
        }
        return null;
    }

    /** Resolves the Track E boss trophy item returned when unmounting a placed trophy pedestal. */
    static @Nullable Item resolveTrophyItemForVariant(PedestalVariant variant) {
        ModBossTrophiesV3.RegisteredTrophies trophies = ModBossTrophiesV3.getRegistered();
        if (trophies == null || variant == null) {
            return null;
        }
        return switch (variant) {
            case SOVEREIGN_CROWN -> trophies.sovereignAbyssalCrown().isBound()
                    ? trophies.sovereignAbyssalCrown().get() : null;
            case BROODMOTHER_HEART -> trophies.broodmotherCrystalHeart().isBound()
                    ? trophies.broodmotherCrystalHeart().get() : null;
            case ARCHITECT_CORE -> trophies.architectPrimeCore().isBound()
                    ? trophies.architectPrimeCore().get() : null;
            case SERAPH_HALO -> trophies.crimsonSeraphHalo().isBound()
                    ? trophies.crimsonSeraphHalo().get() : null;
            case BLANK -> null;
        };
    }

    private static DeferredBlock<RelicPedestalBlock> registerPedestalBlock(
            DeferredRegister.Blocks blocks,
            String id,
            PedestalVariant variant,
            MapColor mapColor
    ) {
        return blocks.registerBlock(
                id,
                props -> new RelicPedestalBlock(props, variant),
                props -> applyPedestalBlockProperties(props, mapColor)
        );
    }

    private static DeferredItem<RelicPedestalBlockItem> registerMountedPedestalItem(
            DeferredRegister.Items items,
            String id,
            DeferredBlock<RelicPedestalBlock> blockHolder,
            PedestalVariant variant,
            DeferredItem<RelicPedestalBlockItem> blankPedestalItem
    ) {
        return items.registerItem(
                id,
                props -> new RelicPedestalBlockItem(blockHolder.get(), props, variant),
                props -> {
                    Item.Properties configured = props
                            .rarity(Rarity.EPIC)
                            .stacksTo(1)
                            .fireResistant();
                    if (blankPedestalItem.isBound()) {
                        configured = configured.craftRemainder(blankPedestalItem.get());
                    }
                    return configured;
                }
        );
    }

    /** Shared MC 26.4 block properties for all 5 sculpted pedestals (lightLevel = 10, non-occluding). */
    public static BlockBehaviour.Properties applyPedestalBlockProperties(
            BlockBehaviour.Properties props,
            MapColor mapColor
    ) {
        return props
                .mapColor(mapColor)
                .strength(4.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> RelicPedestalBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredPedestals(
            DeferredBlock<RelicPedestalBlock> obsidianRelicPedestal,
            DeferredBlock<RelicPedestalBlock> sovereignCrownPedestal,
            DeferredBlock<RelicPedestalBlock> broodmotherHeartPedestal,
            DeferredBlock<RelicPedestalBlock> architectCorePedestal,
            DeferredBlock<RelicPedestalBlock> seraphHaloPedestal,
            DeferredItem<RelicPedestalBlockItem> obsidianRelicPedestalItem,
            DeferredItem<RelicPedestalBlockItem> sovereignCrownPedestalItem,
            DeferredItem<RelicPedestalBlockItem> broodmotherHeartPedestalItem,
            DeferredItem<RelicPedestalBlockItem> architectCorePedestalItem,
            DeferredItem<RelicPedestalBlockItem> seraphHaloPedestalItem
    ) {
        public List<DeferredBlock<RelicPedestalBlock>> allBlocks() {
            return List.of(
                    obsidianRelicPedestal,
                    sovereignCrownPedestal,
                    broodmotherHeartPedestal,
                    architectCorePedestal,
                    seraphHaloPedestal
            );
        }

        public List<DeferredItem<RelicPedestalBlockItem>> allItems() {
            return List.of(
                    obsidianRelicPedestalItem,
                    sovereignCrownPedestalItem,
                    broodmotherHeartPedestalItem,
                    architectCorePedestalItem,
                    seraphHaloPedestalItem
            );
        }
    }
}
