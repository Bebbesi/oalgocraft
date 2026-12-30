package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.relic.SovereignAbyssalToolItem.ToolKind;
import java.util.List;
import java.util.Objects;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.ToolMaterial;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Wave v1.0.64 registry and integration contract for the 5-piece
 * {@code Sovereign Abyssal Toolset}:
 *
 * <ul>
 *   <li>{@code latexcraft:sovereign_abyssal_pickaxe} (Netherite+ tier, 2650 durability, 11.0 speed)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_axe} (Netherite+ tier, 2650 durability, 11.0 speed)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_shovel} (Netherite+ tier, 2650 durability, 11.0 speed)</li>
 *   <li>{@code latexcraft:sovereign_abyssal_hoe} (Netherite+ tier, 2650 durability, 11.0 speed)</li>
 *   <li>{@code latexcraft:sovereign_crystal_bow} (1600 durability, 1.18x arrow velocity, 3 pull stages)</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client references): invoke
 * {@link #register(DeferredRegister.Items)} during mod initialization.
 */
public final class ModSovereignToolsV6 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String SOVEREIGN_ABYSSAL_PICKAXE_ID = SovereignToolsMath.PICKAXE_ID;
    public static final String SOVEREIGN_ABYSSAL_AXE_ID = SovereignToolsMath.AXE_ID;
    public static final String SOVEREIGN_ABYSSAL_SHOVEL_ID = SovereignToolsMath.SHOVEL_ID;
    public static final String SOVEREIGN_ABYSSAL_HOE_ID = SovereignToolsMath.HOE_ID;
    public static final String SOVEREIGN_CRYSTAL_BOW_ID = SovereignToolsMath.BOW_ID;

    /** Canonical ordered list of all 5 Sovereign Abyssal Toolset item IDs. */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            SOVEREIGN_ABYSSAL_PICKAXE_ID,
            SOVEREIGN_ABYSSAL_AXE_ID,
            SOVEREIGN_ABYSSAL_SHOVEL_ID,
            SOVEREIGN_ABYSSAL_HOE_ID,
            SOVEREIGN_CRYSTAL_BOW_ID
    );

    /** Convenience alias matching {@link #REGISTERED_ITEM_IDS}. */
    public static final List<String> ALL_ITEM_IDS = REGISTERED_ITEM_IDS;

    /** Lazy holder avoids triggering Minecraft Tag/Registry bootstrap during pure-Java tests. */
    private static final class MaterialHolder {
        private static final ToolMaterial INSTANCE = new ToolMaterial(
                BlockTags.INCORRECT_FOR_NETHERITE_TOOL,
                SovereignToolsMath.TOOL_DURABILITY,
                SovereignToolsMath.TOOL_MINING_SPEED,
                SovereignToolsMath.TOOL_ATTACK_DAMAGE_BONUS,
                SovereignToolsMath.TOOL_ENCHANTABILITY,
                RubberSteelMaterial.REPAIR_ITEMS_TAG
        );
    }

    private static volatile RegisteredSovereignTools registered;

    private ModSovereignToolsV6() {}

    /** Returns the Netherite+ {@link ToolMaterial} shared by the 4 Sovereign Abyssal tools. */
    public static ToolMaterial material() {
        return MaterialHolder.INSTANCE;
    }

    /**
     * Registers all 5 fireproof {@link Rarity#EPIC} Sovereign Abyssal tools and bow into the
     * caller-supplied {@link DeferredRegister.Items}.
     */
    public static RegisteredSovereignTools register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<SovereignAbyssalToolItem> pickaxe = items.registerItem(
                SOVEREIGN_ABYSSAL_PICKAXE_ID,
                props -> new SovereignAbyssalToolItem(ToolKind.PICKAXE, props),
                props -> RubberSteelMaterial.applyRubberSteelRepairable(
                        props.pickaxe(
                                        material(),
                                        SovereignToolsMath.PICKAXE_DAMAGE_OFFSET,
                                        SovereignToolsMath.PICKAXE_ATTACK_SPEED)
                                .rarity(Rarity.EPIC)
                                .fireResistant()
                )
        );
        DeferredItem<SovereignAbyssalToolItem> axe = items.registerItem(
                SOVEREIGN_ABYSSAL_AXE_ID,
                props -> new SovereignAbyssalToolItem(ToolKind.AXE, props),
                props -> RubberSteelMaterial.applyRubberSteelRepairable(
                        props.axe(
                                        material(),
                                        SovereignToolsMath.AXE_DAMAGE_OFFSET,
                                        SovereignToolsMath.AXE_ATTACK_SPEED)
                                .rarity(Rarity.EPIC)
                                .fireResistant()
                )
        );
        DeferredItem<SovereignAbyssalToolItem> shovel = items.registerItem(
                SOVEREIGN_ABYSSAL_SHOVEL_ID,
                props -> new SovereignAbyssalToolItem(ToolKind.SHOVEL, props),
                props -> RubberSteelMaterial.applyRubberSteelRepairable(
                        props.shovel(
                                        material(),
                                        SovereignToolsMath.SHOVEL_DAMAGE_OFFSET,
                                        SovereignToolsMath.SHOVEL_ATTACK_SPEED)
                                .rarity(Rarity.EPIC)
                                .fireResistant()
                )
        );
        DeferredItem<SovereignAbyssalToolItem> hoe = items.registerItem(
                SOVEREIGN_ABYSSAL_HOE_ID,
                props -> new SovereignAbyssalToolItem(ToolKind.HOE, props),
                props -> RubberSteelMaterial.applyRubberSteelRepairable(
                        props.hoe(
                                        material(),
                                        SovereignToolsMath.HOE_DAMAGE_OFFSET,
                                        SovereignToolsMath.HOE_ATTACK_SPEED)
                                .rarity(Rarity.EPIC)
                                .fireResistant()
                )
        );
        DeferredItem<SovereignCrystalBowItem> bow = items.registerItem(
                SOVEREIGN_CRYSTAL_BOW_ID,
                SovereignCrystalBowItem::new,
                SovereignCrystalBowItem::applyProperties
        );

        RegisteredSovereignTools result = new RegisteredSovereignTools(
                pickaxe,
                axe,
                shovel,
                hoe,
                bow
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered Sovereign Abyssal tool holders, or {@code null}. */
    public static RegisteredSovereignTools getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredSovereignTools(
            DeferredItem<SovereignAbyssalToolItem> pickaxe,
            DeferredItem<SovereignAbyssalToolItem> axe,
            DeferredItem<SovereignAbyssalToolItem> shovel,
            DeferredItem<SovereignAbyssalToolItem> hoe,
            DeferredItem<SovereignCrystalBowItem> bow
    ) {
        public List<DeferredItem<? extends Item>> asList() {
            return List.of(pickaxe, axe, shovel, hoe, bow);
        }
    }
}
