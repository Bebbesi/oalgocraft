package com.oalgocraft.client.mixin;

import com.oalgocraft.client.nametag.NameTagTweakConfig;
import com.oalgocraft.client.nametag.NameTagTweakScreen;
import com.oalgocraft.client.nametag.VrcIconHelper;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.Tooltip;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.options.OptionsScreen;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(value = OptionsScreen.class, priority = 1200)
public abstract class OptionsScreenNameTagButtonMixin extends Screen {
    @Unique private Button oalgo$vrcHudButton;
    protected OptionsScreenNameTagButtonMixin(Component title) { super(title); }

    @Inject(method = "init()V", at = @At("TAIL"))
    private void oalgo$addVrcHudButton(CallbackInfo ci) {
        NameTagTweakConfig.triggerReloadCheck();
        this.oalgo$vrcHudButton = new Button.Plain(
            0, 0, 20, 20, Component.empty(),
            btn -> this.minecraft.gui.setScreen(new NameTagTweakScreen(this)),
            d -> d.get()
        ) {
            @Override protected void extractContents(GuiGraphicsExtractor graphics) {
                this.extractDefaultSprite(graphics);
                graphics.blitSprite(GuiPipeline.TEXTURED, VrcIconHelper.currentTalkSprite(), this.getX() + 2, this.getY() + 2, 16, 16);
            }
        };
        this.oalgo$vrcHudButton.setTooltip(Tooltip.create(Component.literal("HUD & NameTag Style")));
        this.addRenderableWidget(this.oalgo$vrcHudButton);
        this.oalgo$positionVrcHudButton();
    }

    @Inject(method = "repositionElements()V", at = @At("TAIL"))
    private void oalgo$repositionVrcHudButton(CallbackInfo ci) { this.oalgo$positionVrcHudButton(); }

    @Unique
    private void oalgo$positionVrcHudButton() {
        if (this.oalgo$vrcHudButton == null) return;
        AbstractWidget dhButton = null;
        for (GuiEventListener child : this.children()) {
            if (child instanceof AbstractWidget widget && widget != this.oalgo$vrcHudButton
                && widget.getClass().getName().contains("distanthorizons")) {
                dhButton = widget;
                break;
            }
        }
        if (dhButton != null) {
            this.oalgo$vrcHudButton.setX(dhButton.getX());
            this.oalgo$vrcHudButton.setY(dhButton.getY() + dhButton.getHeight() + 4);
        } else {
            this.oalgo$vrcHudButton.setX(this.width / 2 - 179);
            this.oalgo$vrcHudButton.setY(66);
        }
    }
}
