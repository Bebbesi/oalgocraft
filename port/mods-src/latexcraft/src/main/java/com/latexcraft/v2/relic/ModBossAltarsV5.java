package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.relic.SovereignSummonAltarBlock.BossSummonTarget;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave v1.0.63 registry module for the Replayable Boss Summoning Altar
 * ({@code latexcraft:sovereign_summon_altar}) and all 6 craftable Boss Summoning Catalysts:
 * <ul>
 *   <li>{@code latexcraft:abyssal_sovereign_idol} -&gt; {@code latexcraft:abyssal_tentacle_sovereign}</li>
 *   <li>{@code latexcraft:broodmother_egg_catalyst} -&gt; {@code latexcraft:cavern_brood_mother}</li>
 *   <li>{@code latexcraft:architect_override_key} -&gt; {@code latexcraft:chrome_architect_warden}</li>
 *   <li>{@code latexcraft:seraph_crimson_chalice} -&gt; {@code latexcraft:crimson_seraph_hydra}</li>
 *   <li>{@code latexcraft:empress_obsidian_seal} -&gt; {@code latexcraft:abyssal_obsidian_empress}</li>
 *   <li>{@code latexcraft:colossus_vulcan_core} -&gt; {@code latexcraft:vulcanized_titan_colossus}</li>
 * </ul>
 *
 * <p>Kept strictly standalone and server-safe (zero client-only references, zero shared-file edits).
 */
public final class ModBossAltarsV5 {
    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String SOVEREIGN_SUMMON_ALTAR_ID = "sovereign_summon_altar";

    public static final String ABYSSAL_SOVEREIGN_IDOL_ID = "abyssal_sovereign_idol";
    public static final String BROODMOTHER_EGG_CATALYST_ID = "broodmother_egg_catalyst";
    public static final String ARCHITECT_OVERRIDE_KEY_ID = "architect_override_key";
    public static final String SERAPH_CRIMSON_CHALICE_ID = "seraph_crimson_chalice";
    public static final String EMPRESS_OBSIDIAN_SEAL_ID = "empress_obsidian_seal";
    public static final String COLOSSUS_VULCAN_CORE_ID = "colossus_vulcan_core";

    public static final List<String> CATALYST_IDS = List.of(
            ABYSSAL_SOVEREIGN_IDOL_ID,
            BROODMOTHER_EGG_CATALYST_ID,
            ARCHITECT_OVERRIDE_KEY_ID,
            SERAPH_CRIMSON_CHALICE_ID,
            EMPRESS_OBSIDIAN_SEAL_ID,
            COLOSSUS_VULCAN_CORE_ID
    );

    public static final Map<String, String> CATALYST_TO_BOSS_ID = Map.of(
            ABYSSAL_SOVEREIGN_IDOL_ID, "abyssal_tentacle_sovereign",
            BROODMOTHER_EGG_CATALYST_ID, "cavern_brood_mother",
            ARCHITECT_OVERRIDE_KEY_ID, "chrome_architect_warden",
            SERAPH_CRIMSON_CHALICE_ID, "crimson_seraph_hydra",
            EMPRESS_OBSIDIAN_SEAL_ID, "abyssal_obsidian_empress",
            COLOSSUS_VULCAN_CORE_ID, "vulcanized_titan_colossus"
    );

    private static volatile RegisteredAltars registered;

    private ModBossAltarsV5() {}

    /**
     * Registers {@code sovereign_summon_altar} and all 6 craftable Boss Summoning Catalysts into
     * the caller-supplied {@link DeferredRegister.Blocks} and {@link DeferredRegister.Items}.
     */
    public static RegisteredAltars register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<SovereignSummonAltarBlock> altarBlock = blocks.registerBlock(
                SOVEREIGN_SUMMON_ALTAR_ID,
                SovereignSummonAltarBlock::new,
                ModBossAltarsV5::applyAltarBlockProperties
        );

        DeferredItem<BlockItem> altarItem = items.registerItem(
                SOVEREIGN_SUMMON_ALTAR_ID,
                props -> new SummonAltarBlockItem(altarBlock.get(), props),
                props -> props.rarity(Rarity.EPIC).fireResistant()
        );

        DeferredItem<BossCatalystItem> sovereignIdol = registerCatalyst(
                items, ABYSSAL_SOVEREIGN_IDOL_ID, BossSummonTarget.ABYSSAL_SOVEREIGN
        );
        DeferredItem<BossCatalystItem> broodmotherEgg = registerCatalyst(
                items, BROODMOTHER_EGG_CATALYST_ID, BossSummonTarget.CAVERN_BROODMOTHER
        );
        DeferredItem<BossCatalystItem> architectKey = registerCatalyst(
                items, ARCHITECT_OVERRIDE_KEY_ID, BossSummonTarget.CHROME_ARCHITECT
        );
        DeferredItem<BossCatalystItem> seraphChalice = registerCatalyst(
                items, SERAPH_CRIMSON_CHALICE_ID, BossSummonTarget.CRIMSON_SERAPH
        );
        DeferredItem<BossCatalystItem> empressSeal = registerCatalyst(
                items, EMPRESS_OBSIDIAN_SEAL_ID, BossSummonTarget.OBSIDIAN_EMPRESS
        );
        DeferredItem<BossCatalystItem> colossusCore = registerCatalyst(
                items, COLOSSUS_VULCAN_CORE_ID, BossSummonTarget.TITAN_COLOSSUS
        );

        RegisteredAltars bundle = new RegisteredAltars(
                altarBlock,
                altarItem,
                sovereignIdol,
                broodmotherEgg,
                architectKey,
                seraphChalice,
                empressSeal,
                colossusCore
        );
        SovereignSummonAltarBlock.registerEvents(NeoForge.EVENT_BUS);
        registered = bundle;
        return bundle;
    }

    public static @Nullable RegisteredAltars getRegistered() {
        return registered;
    }

    public static BlockBehaviour.Properties applyAltarBlockProperties(BlockBehaviour.Properties props) {
        return props
                .mapColor(MapColor.COLOR_PURPLE)
                .strength(8.0F, 60.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> SovereignSummonAltarBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    private static DeferredItem<BossCatalystItem> registerCatalyst(
            DeferredRegister.Items items,
            String id,
            BossSummonTarget target
    ) {
        return items.registerItem(
                id,
                props -> new BossCatalystItem(props, target),
                props -> props.rarity(Rarity.EPIC).stacksTo(16).fireResistant()
        );
    }

    /** Fire-resistant BlockItem for {@code sovereign_summon_altar} with localized lore/usage tooltips. */
    public static final class SummonAltarBlockItem extends BlockItem {
        public SummonAltarBlockItem(Block block, Item.Properties properties) {
            super(block, properties);
        }

        @Override
        public void appendHoverText(
                ItemStack stack,
                TooltipContext context,
                TooltipDisplay tooltipDisplay,
                Consumer<Component> tooltipAdder,
                TooltipFlag flag
        ) {
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.sovereign_summon_altar.lore")
                            .withStyle(ChatFormatting.LIGHT_PURPLE)
            );
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.sovereign_summon_altar.usage")
                            .withStyle(ChatFormatting.GRAY)
            );
        }
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredAltars(
            DeferredBlock<SovereignSummonAltarBlock> sovereignSummonAltar,
            DeferredItem<BlockItem> sovereignSummonAltarItem,
            DeferredItem<BossCatalystItem> abyssalSovereignIdol,
            DeferredItem<BossCatalystItem> broodmotherEggCatalyst,
            DeferredItem<BossCatalystItem> architectOverrideKey,
            DeferredItem<BossCatalystItem> seraphCrimsonChalice,
            DeferredItem<BossCatalystItem> empressObsidianSeal,
            DeferredItem<BossCatalystItem> colossusVulcanCore
    ) {
        public List<DeferredItem<BossCatalystItem>> allCatalysts() {
            return List.of(
                    abyssalSovereignIdol,
                    broodmotherEggCatalyst,
                    architectOverrideKey,
                    seraphCrimsonChalice,
                    empressObsidianSeal,
                    colossusVulcanCore
            );
        }

        public List<DeferredItem<? extends Item>> allItems() {
            return List.of(
                    sovereignSummonAltarItem,
                    abyssalSovereignIdol,
                    broodmotherEggCatalyst,
                    architectOverrideKey,
                    seraphCrimsonChalice,
                    empressObsidianSeal,
                    colossusVulcanCore
            );
        }
    }
}
