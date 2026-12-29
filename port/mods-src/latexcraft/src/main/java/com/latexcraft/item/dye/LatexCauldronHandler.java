package com.latexcraft.item.dye;

import com.latexcraft.ModDataComponents;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import net.minecraft.core.cauldron.CauldronInteraction;
import net.minecraft.core.component.DataComponents;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.ItemUtils;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.LayeredCauldronBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.player.PlayerInteractEvent;

/**
 * Water cauldron wash interaction resetting dyed or polished LatexCraft wearables back to their
 * canonical jet-black glossy defaults ({@link ModDataComponents#DEFAULT_LATEX_COLOR} and
 * {@link ModDataComponents#DEFAULT_LATEX_GLOSS}), removing {@link DataComponents#DYED_COLOR}, and
 * decrementing the water cauldron fill level by 1.
 *
 * <p>Intercepts {@link PlayerInteractEvent.RightClickBlock} ahead of vanilla
 * {@code CauldronInteraction.Dispatcher} so wearables remain washed consistently even if they are
 * also tagged {@code #minecraft:dyeable} (whose vanilla handler only strips {@code DYED_COLOR} and
 * would otherwise leave {@code LATEX_COLOR} and {@code LATEX_GLOSS} stale).
 */
public final class LatexCauldronHandler {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    /** Reusable {@link CauldronInteraction} adapter delegating to {@link #washInteraction}. */
    public static final CauldronInteraction WASH_INTERACTION = LatexCauldronHandler::washInteraction;

    private LatexCauldronHandler() {}

    /** Idempotently attaches cauldron wash handling to the game event bus ({@code NeoForge.EVENT_BUS}). */
    public static void register(IEventBus gameEventBus) {
        if (gameEventBus != null && REGISTERED.compareAndSet(false, true)) {
            gameEventBus.addListener(LatexCauldronHandler::onRightClickBlock);
        }
    }

    /**
     * Returns {@code true} if {@code stack} is a dyeable/polishable latex wearable whose color or
     * gloss finish currently differs from default jet-black glossy values.
     */
    public static boolean needsWashing(ItemStack stack) {
        if (!LatexDyeRecipe.isDyeableLatexWearable(stack)) {
            return false;
        }
        Integer color = stack.get(ModDataComponents.LATEX_COLOR.get());
        boolean hasDyed = stack.has(DataComponents.DYED_COLOR);
        Float gloss = stack.get(ModDataComponents.LATEX_GLOSS.get());
        return LatexDyeMath.needsCauldronWash(color, hasDyed, gloss);
    }

    /**
     * Resets {@code stack}'s dye and gloss components back to default jet-black
     * ({@link ModDataComponents#DEFAULT_LATEX_COLOR} + {@link ModDataComponents#DEFAULT_LATEX_GLOSS})
     * while preserving durability, enchantments, filter charge, and custom names.
     */
    public static void washStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return;
        }
        stack.remove(DataComponents.DYED_COLOR);
        stack.set(ModDataComponents.LATEX_COLOR.get(), ModDataComponents.DEFAULT_LATEX_COLOR);
        stack.set(ModDataComponents.LATEX_GLOSS.get(), ModDataComponents.DEFAULT_LATEX_GLOSS);
    }

    /**
     * Executes the water cauldron wash interaction, decrementing cauldron fill level by 1 on the
     * server when the held latex wearable has custom dye or non-default gloss.
     */
    public static InteractionResult washInteraction(
            BlockState state,
            Level level,
            BlockPos pos,
            Player player,
            InteractionHand hand,
            ItemStack itemInHand
    ) {
        if (!isWashableWaterCauldron(state) || !needsWashing(itemInHand)) {
            return InteractionResult.TRY_WITH_EMPTY_HAND;
        }

        if (!level.isClientSide()) {
            if (itemInHand.getCount() == 1) {
                washStack(itemInHand);
            } else {
                ItemStack washed = itemInHand.copyWithCount(1);
                washStack(washed);
                player.setItemInHand(hand, ItemUtils.createFilledResult(itemInHand, player, washed, false));
            }
            player.awardStat(Stats.CLEAN_ARMOR);
            LayeredCauldronBlock.lowerFillLevel(state, level, pos);
            level.playSound(null, pos, SoundEvents.GENERIC_SPLASH, SoundSource.BLOCKS, 0.55f, 1.15f);
        }

        return InteractionResult.SUCCESS;
    }

    /** Returns {@code true} if {@code state} is a water cauldron with at least 1 level of water. */
    public static boolean isWashableWaterCauldron(BlockState state) {
        return state != null
                && state.is(Blocks.WATER_CAULDRON)
                && state.hasProperty(LayeredCauldronBlock.LEVEL)
                && state.getValue(LayeredCauldronBlock.LEVEL) > 0;
    }

    private static void onRightClickBlock(PlayerInteractEvent.RightClickBlock event) {
        if (event.isCanceled()) {
            return;
        }
        Player player = event.getEntity();
        if (player == null || player.isSpectator()) {
            return;
        }
        ItemStack stack = event.getItemStack();
        if (!LatexDyeRecipe.isDyeableLatexWearable(stack)) {
            return;
        }
        Level level = event.getLevel();
        BlockPos pos = event.getPos();
        BlockState state = level.getBlockState(pos);
        if (!isWashableWaterCauldron(state) || !needsWashing(stack)) {
            return;
        }

        InteractionResult result = washInteraction(state, level, pos, player, event.getHand(), stack);
        if (result.consumesAction()) {
            event.setCanceled(true);
            event.setCancellationResult(result);
        }
    }
}
