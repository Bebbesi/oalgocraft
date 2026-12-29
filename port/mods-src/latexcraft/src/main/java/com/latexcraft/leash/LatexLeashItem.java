package com.latexcraft.leash;

import com.latexcraft.ModDataComponents;
import com.latexcraft.ModIds;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.decoration.ArmorStand;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.state.BlockState;

import java.util.function.Consumer;

/**
 * Glossy elastic latex leash ({@code latex_leash}).
 * <ul>
 *     <li>Right-click a collared, opted-in player OR any living mob to attach / detach.</li>
 *     <li>Right-click a {@code tether_post} or {@code #minecraft:fences} to anchor held targets,
 *     or right-click again to detach anchored targets.</li>
 *     <li>Sneak-right-click in air to release all targets currently held by you.</li>
 * </ul>
 */
public class LatexLeashItem extends Item {

    private static final Identifier TETHER_POST_ID = ModIds.id(ModIds.TETHER_POST);

    public LatexLeashItem(Properties properties) {
        super(properties);
    }

    /**
     * Resolves the ARGB cord tint from the leash stack first, falling back to the target's worn collar
     * or default glossy obsidian.
     */
    public static int resolveLeashColor(ItemStack leashStack, LivingEntity target) {
        if (leashStack != null && !leashStack.isEmpty()) {
            Integer custom = leashStack.get(ModDataComponents.LATEX_COLOR.get());
            if (custom != null) {
                return ModDataComponents.normalizeArgb(custom);
            }
            DyedItemColor dyed = leashStack.get(DataComponents.DYED_COLOR);
            if (dyed != null) {
                return ModDataComponents.normalizeArgb(dyed.rgb());
            }
        }
        if (target != null) {
            ItemStack collar = LatexCollarItem.findWornCollar(target);
            if (!collar.isEmpty()) {
                return LatexCollarItem.getCollarColor(collar);
            }
        }
        return ModDataComponents.DEFAULT_LATEX_COLOR;
    }

    /**
     * Returns true if {@code state} is a valid leash anchor ({@code latexcraft:tether_post} or {@code #minecraft:fences}).
     */
    public static boolean isTetherAnchorBlock(BlockState state) {
        if (state == null) {
            return false;
        }
        if (state.is(BlockTags.FENCES)) {
            return true;
        }
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(state.getBlock());
        return TETHER_POST_ID.equals(blockId);
    }

    /**
     * Returns true if {@code entity} is a valid living leash target (players additionally require
     * a worn collar and explicit opt-in consent, verified in {@link LeashTickHandler}).
     */
    public static boolean isEligibleTarget(Entity entity) {
        return entity instanceof LivingEntity living
                && !(living instanceof ArmorStand)
                && living.isAlive()
                && !living.isRemoved();
    }

    @Override
    public InteractionResult interactLivingEntity(
            ItemStack stack,
            Player player,
            LivingEntity interactionTarget,
            InteractionHand usedHand
    ) {
        return LeashTickHandler.handleEntityInteract(player, interactionTarget, stack, usedHand);
    }

    @Override
    public InteractionResult useOn(UseOnContext context) {
        Player player = context.getPlayer();
        if (player == null) {
            return InteractionResult.PASS;
        }
        Level level = context.getLevel();
        BlockPos pos = context.getClickedPos();
        if (!isTetherAnchorBlock(level.getBlockState(pos))) {
            return InteractionResult.PASS;
        }
        return LeashTickHandler.handleTetherBlockInteract(
                player,
                level,
                pos,
                context.getItemInHand(),
                context.getHand()
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand usedHand) {
        if (!player.isShiftKeyDown()) {
            return InteractionResult.PASS;
        }
        if (level.isClientSide()) {
            return InteractionResult.SUCCESS;
        }
        int released = LeashTickHandler.releaseAllHeldBy(player, true);
        if (released > 0) {
            ItemStack held = player.getItemInHand(usedHand);
            held.remove(ModDataComponents.LEASH_TARGET.get());
            return InteractionResult.SUCCESS_SERVER;
        }
        if (LeashTickHandler.releaseEntityBySelf(player)) {
            return InteractionResult.SUCCESS_SERVER;
        }
        return InteractionResult.PASS;
    }

    @Override
    @SuppressWarnings("deprecation")
    public void appendHoverText(
            ItemStack stack,
            TooltipContext context,
            TooltipDisplay tooltipDisplay,
            Consumer<Component> tooltipAdder,
            TooltipFlag flag
    ) {
        super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.latex_leash.use",
                "Right-click collared opt-in player or mob to attach/detach"
        ).withStyle(ChatFormatting.GRAY));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.latex_leash.anchor",
                "Right-click Tether Post or Fence to anchor; Sneak+Right-click to release"
        ).withStyle(ChatFormatting.DARK_GRAY));
        String targetMeta = stack.get(ModDataComponents.LEASH_TARGET.get());
        if (targetMeta != null && !targetMeta.isBlank()) {
            tooltipAdder.accept(Component.translatableWithFallback(
                    "tooltip.latexcraft.latex_leash.bound",
                    "Last target: %s",
                    targetMeta
            ).withStyle(ChatFormatting.LIGHT_PURPLE));
        }
    }
}
