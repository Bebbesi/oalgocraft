package dev.shadowsoffire.fastbench;

import static dev.shadowsoffire.fastbench.FastBench.disableToolTip;

import java.util.concurrent.ThreadLocalRandom;

import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.components.ImageButton;
import net.minecraft.client.gui.components.Renderable;
import net.minecraft.client.gui.screens.inventory.AbstractRecipeBookScreen;
import net.minecraft.client.gui.screens.recipebook.RecipeBookComponent;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.Items;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ScreenEvent;
import net.neoforged.neoforge.event.entity.player.ItemTooltipEvent;

@EventBusSubscriber(modid = FastBench.MODID, value = Dist.CLIENT)
public class ClientHandler {

    private static final Component VERY_FAST_TOOLTIP = Component
        .translatable("info.fb.very_fast" + ThreadLocalRandom.current().nextInt(7))
        .withStyle(ChatFormatting.DARK_GRAY, ChatFormatting.ITALIC);

    @SubscribeEvent
    public static void removeButton(ScreenEvent.Init.Post e) {
        if (!FastBench.removeBookButton || !(e.getScreen() instanceof AbstractRecipeBookScreen<?>)) return;
        for (Renderable b : e.getScreen().renderables)
            if (b instanceof ImageButton ib && isBookButton(ib)) ib.setVisible(false);
    }

    @SubscribeEvent
    public static void tooltip(ItemTooltipEvent e) {
        if (!disableToolTip) {
            if (e.getItemStack().getItem() == Items.CRAFTING_TABLE) {
                e.getToolTip().add(VERY_FAST_TOOLTIP);
            }
        }
    }

    private static boolean isBookButton(ImageButton b) {
        return RecipeBookComponent.RECIPE_BUTTON_SPRITES == b.sprites;
    }

}
