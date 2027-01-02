package com.latexcraft.v3.ore.vanilla;

import com.latexcraft.ModIds;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import net.minecraft.util.valueproviders.ConstantInt;
import net.minecraft.util.valueproviders.IntProvider;
import net.minecraft.util.valueproviders.UniformInt;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.DropExperienceBlock;
import net.minecraft.world.level.block.RedStoneOreBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registers all 26 Latex Dimension underground ore blocks and matching {@link BlockItem}s:
 * <ul>
 *   <li>16 Vulcanized-Rock &amp; Abyssal-Rubberstone variants of all 8 vanilla ores
 *       (Coal, Iron, Copper, Gold, Redstone, Lapis, Diamond, Emerald).</li>
 *   <li>10 Vulcanized-Rock &amp; Abyssal-Rubberstone variants of all 5 PR #1364 Age &lt;= 9 tech ores
 *       (Zinc, Aluminum, Nickel, Silver, Platinum) so ZERO grey stone/deepslate ores ever generate
 *       inside {@code latexcraft:latex_dimension}.</li>
 * </ul>
 *
 * <p>Uses self-contained V3 {@link DeferredRegister} instances per {@code V3_FRAGMENT_SCHEMA.md}
 * so v1 {@code ModRegistries.BLOCKS/ITEMS} stay untouched. Wired by {@code ModV3Bootstrap}.
 */
public final class ModVanillaDimOresV3 {

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    private static final Map<String, DeferredBlock<Block>> BLOCK_MAP = new LinkedHashMap<>(26);
    private static final Map<String, DeferredItem<BlockItem>> ITEM_MAP = new LinkedHashMap<>(26);

    // --- 16 Vanilla Dimension Ore Blocks (Vulcanized & Abyssal) ---
    public static final DeferredBlock<Block> VULCANIZED_COAL_ORE = registerOre("vulcanized_coal_ore");
    public static final DeferredBlock<Block> ABYSSAL_COAL_ORE = registerOre("abyssal_coal_ore");
    public static final DeferredBlock<Block> VULCANIZED_IRON_ORE = registerOre("vulcanized_iron_ore");
    public static final DeferredBlock<Block> ABYSSAL_IRON_ORE = registerOre("abyssal_iron_ore");
    public static final DeferredBlock<Block> VULCANIZED_COPPER_ORE = registerOre("vulcanized_copper_ore");
    public static final DeferredBlock<Block> ABYSSAL_COPPER_ORE = registerOre("abyssal_copper_ore");
    public static final DeferredBlock<Block> VULCANIZED_GOLD_ORE = registerOre("vulcanized_gold_ore");
    public static final DeferredBlock<Block> ABYSSAL_GOLD_ORE = registerOre("abyssal_gold_ore");
    public static final DeferredBlock<Block> VULCANIZED_REDSTONE_ORE = registerOre("vulcanized_redstone_ore");
    public static final DeferredBlock<Block> ABYSSAL_REDSTONE_ORE = registerOre("abyssal_redstone_ore");
    public static final DeferredBlock<Block> VULCANIZED_LAPIS_ORE = registerOre("vulcanized_lapis_ore");
    public static final DeferredBlock<Block> ABYSSAL_LAPIS_ORE = registerOre("abyssal_lapis_ore");
    public static final DeferredBlock<Block> VULCANIZED_DIAMOND_ORE = registerOre("vulcanized_diamond_ore");
    public static final DeferredBlock<Block> ABYSSAL_DIAMOND_ORE = registerOre("abyssal_diamond_ore");
    public static final DeferredBlock<Block> VULCANIZED_EMERALD_ORE = registerOre("vulcanized_emerald_ore");
    public static final DeferredBlock<Block> ABYSSAL_EMERALD_ORE = registerOre("abyssal_emerald_ore");

    // --- 10 Age <= 9 Tech Dimension Ore Blocks (PR #1364 Replacement: Vulcanized & Abyssal) ---
    public static final DeferredBlock<Block> VULCANIZED_ZINC_ORE = registerOre("vulcanized_zinc_ore");
    public static final DeferredBlock<Block> ABYSSAL_ZINC_ORE = registerOre("abyssal_zinc_ore");
    public static final DeferredBlock<Block> VULCANIZED_ALUMINUM_ORE = registerOre("vulcanized_aluminum_ore");
    public static final DeferredBlock<Block> ABYSSAL_ALUMINUM_ORE = registerOre("abyssal_aluminum_ore");
    public static final DeferredBlock<Block> VULCANIZED_NICKEL_ORE = registerOre("vulcanized_nickel_ore");
    public static final DeferredBlock<Block> ABYSSAL_NICKEL_ORE = registerOre("abyssal_nickel_ore");
    public static final DeferredBlock<Block> VULCANIZED_SILVER_ORE = registerOre("vulcanized_silver_ore");
    public static final DeferredBlock<Block> ABYSSAL_SILVER_ORE = registerOre("abyssal_silver_ore");
    public static final DeferredBlock<Block> VULCANIZED_PLATINUM_ORE = registerOre("vulcanized_platinum_ore");
    public static final DeferredBlock<Block> ABYSSAL_PLATINUM_ORE = registerOre("abyssal_platinum_ore");

    public static final Map<String, DeferredBlock<Block>> ORE_BLOCKS =
            Collections.unmodifiableMap(BLOCK_MAP);

    public static final Map<String, DeferredItem<BlockItem>> ORE_ITEMS =
            Collections.unmodifiableMap(ITEM_MAP);

    private ModVanillaDimOresV3() {}

    /**
     * Attaches V3 Latex Dimension ore block and item registers to the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    private static DeferredBlock<Block> registerOre(String id) {
        VanillaDimOreSpec.OreDefinition def = VanillaDimOreSpec.BY_ID.get(id);
        if (def == null) {
            throw new IllegalArgumentException("Unknown Latex Dimension ore definition: " + id);
        }
        DeferredBlock<Block> block = BLOCKS.registerBlock(
                id,
                props -> createOreBlock(def, props),
                () -> buildOreProperties(def)
        );
        DeferredItem<BlockItem> item = ITEMS.registerSimpleBlockItem(block);
        BLOCK_MAP.put(id, block);
        ITEM_MAP.put(id, item);
        return block;
    }

    private static Block createOreBlock(VanillaDimOreSpec.OreDefinition def, BlockBehaviour.Properties props) {
        IntProvider xp;
        if (def.xpMax() <= 0) {
            xp = ConstantInt.of(0);
        } else {
            xp = UniformInt.of(def.xpMin(), def.xpMax());
        }
        if (def.redstoneBehavior()) {
            return new RedStoneOreBlock(xp, props);
        }
        return new DropExperienceBlock(xp, props);
    }

    private static BlockBehaviour.Properties buildOreProperties(VanillaDimOreSpec.OreDefinition def) {
        boolean abyssal = def.stratum() == VanillaDimOreSpec.RockStratum.ABYSSAL;
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(abyssal ? MapColor.COLOR_BLACK : MapColor.DEEPSLATE)
                .strength(def.hardness(), def.resistance())
                .requiresCorrectToolForDrops()
                .sound(abyssal ? BlockSoundSets.BASALT : BlockSoundSets.DEEPSLATE);

        if (def.redstoneBehavior()) {
            props = props
                    .randomTicks()
                    .lightLevel(state -> state.getValue(RedStoneOreBlock.LIT) ? 9 : 0);
        }
        return props;
    }
}
