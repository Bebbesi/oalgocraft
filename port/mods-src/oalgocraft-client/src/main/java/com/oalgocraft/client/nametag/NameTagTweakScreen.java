package com.oalgocraft.client.nametag;

import java.util.Locale;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;

public class NameTagTweakScreen extends Screen {
    private static final Component[] THEME_TITLES;

    static {
        UiTheme[] themes = UiTheme.values();
        THEME_TITLES = new Component[themes.length];
        for (int i = 0; i < themes.length; i++) {
            THEME_TITLES[i] = Component.literal("HUD & NameTag \u2014 " + themes[i].displayName);
        }
    }

    private final Screen parent;
    private Button themeBtn, colorBtn, pillToggle, voiceToggle, shadowToggle, menuToggle, selfNameToggle;
    private FloatSlider scaleSlider, plateOpacitySlider, bgSlider, voiceXSlider, pillYSlider;

    public NameTagTweakScreen(Screen parent) {
        super(Component.literal("HUD & NameTag"));
        this.parent = parent;
    }

    @Override
    protected void init() {
        NameTagTweakConfig.triggerReloadCheck();
        int cx = this.width / 2;
        int colW = 154, gap = 8, btnH = 18, row = 20, startY = 76;
        int leftX = cx - colW - gap / 2;
        int rightX = cx + gap / 2;

        this.themeBtn = this.addRenderableWidget(Button.builder(themeLabel(), b -> {
            NameTagTweakConfig.uiTheme = NameTagTweakConfig.uiTheme.next();
            b.setMessage(themeLabel());
            NameTagTweakConfig.save();
        }).bounds(leftX, startY, colW, btnH).build());

        this.colorBtn = this.addRenderableWidget(Button.builder(colorLabel(), b -> {
            NameTagTweakConfig.textColor = NameTagTweakConfig.textColor.next();
            b.setMessage(colorLabel());
            NameTagTweakConfig.save();
        }).bounds(rightX, startY, colW, btnH).build());

        this.scaleSlider = this.addRenderableWidget(new FloatSlider(leftX, startY + row, colW, btnH, "Scala", "x", 0.25f, 1.50f, NameTagTweakConfig.scale, v -> NameTagTweakConfig.scale = v));
        this.plateOpacitySlider = this.addRenderableWidget(new FloatSlider(rightX, startY + row, colW, btnH, "Opacit\u00e0 UI", "%", 30.0f, 100.0f, NameTagTweakConfig.plateOpacity * 100.0f, v -> NameTagTweakConfig.plateOpacity = v / 100.0f));

        this.voiceXSlider = this.addRenderableWidget(new FloatSlider(leftX, startY + row * 2, colW, btnH, "Icona Voce X", "", -4.0f, 18.0f, NameTagTweakConfig.voiceIconOffsetX, v -> NameTagTweakConfig.voiceIconOffsetX = v));
        this.pillYSlider = this.addRenderableWidget(new FloatSlider(rightX, startY + row * 2, colW, btnH, "Cornice Y", "", -8.0f, 8.0f, NameTagTweakConfig.pillOffsetY, v -> NameTagTweakConfig.pillOffsetY = v));

        this.bgSlider = this.addRenderableWidget(new FloatSlider(leftX, startY + row * 3, colW, btnH, "Sfondo Vanilla", "%", 0.0f, 100.0f, NameTagTweakConfig.backgroundOpacity * 100.0f, v -> NameTagTweakConfig.backgroundOpacity = v / 100.0f));
        this.pillToggle = this.addRenderableWidget(Button.builder(pillLabel(), b -> {
            NameTagTweakConfig.vrcPillStyle = !NameTagTweakConfig.vrcPillStyle;
            b.setMessage(pillLabel());
            NameTagTweakConfig.save();
        }).bounds(rightX, startY + row * 3, colW, btnH).build());

        this.voiceToggle = this.addRenderableWidget(Button.builder(voiceLabel(), b -> {
            NameTagTweakConfig.vrcVoiceIcon = !NameTagTweakConfig.vrcVoiceIcon;
            b.setMessage(voiceLabel());
            NameTagTweakConfig.save();
        }).bounds(leftX, startY + row * 4, colW, btnH).build());
        this.shadowToggle = this.addRenderableWidget(Button.builder(shadowLabel(), b -> {
            NameTagTweakConfig.dropShadow = !NameTagTweakConfig.dropShadow;
            b.setMessage(shadowLabel());
            NameTagTweakConfig.save();
        }).bounds(rightX, startY + row * 4, colW, btnH).build());

        this.menuToggle = this.addRenderableWidget(Button.builder(menuLabel(), b -> {
            NameTagTweakConfig.showInMenu = !NameTagTweakConfig.showInMenu;
            b.setMessage(menuLabel());
            NameTagTweakConfig.save();
        }).bounds(leftX, startY + row * 5, colW, btnH).build());
        this.selfNameToggle = this.addRenderableWidget(Button.builder(selfNameLabel(), b -> {
            NameTagTweakConfig.showSelfNameTag = !NameTagTweakConfig.showSelfNameTag;
            b.setMessage(selfNameLabel());
            NameTagTweakConfig.save();
        }).bounds(rightX, startY + row * 5, colW, btnH).build());

        int bottomY = Math.min(this.height - 22, 200);
        this.addRenderableWidget(Button.builder(Component.literal("Ripristina Default"), b -> {
            NameTagTweakConfig.resetDefaults();
            refreshWidgets();
        }).bounds(leftX, bottomY, colW, btnH).build());
        this.addRenderableWidget(Button.builder(Component.literal("Fatto"), b -> onClose()).bounds(rightX, bottomY, colW, btnH).build());
    }

    private void refreshWidgets() {
        this.themeBtn.setMessage(themeLabel());
        this.colorBtn.setMessage(colorLabel());
        this.scaleSlider.setRawValue(NameTagTweakConfig.scale);
        this.plateOpacitySlider.setRawValue(NameTagTweakConfig.plateOpacity * 100.0f);
        this.bgSlider.setRawValue(NameTagTweakConfig.backgroundOpacity * 100.0f);
        this.voiceXSlider.setRawValue(NameTagTweakConfig.voiceIconOffsetX);
        this.pillYSlider.setRawValue(NameTagTweakConfig.pillOffsetY);
        this.pillToggle.setMessage(pillLabel());
        this.voiceToggle.setMessage(voiceLabel());
        this.shadowToggle.setMessage(shadowLabel());
        this.menuToggle.setMessage(menuLabel());
        this.selfNameToggle.setMessage(selfNameLabel());
    }

    private static Component themeLabel() {
        UiTheme t = NameTagTweakConfig.uiTheme;
        return Component.literal("Stile UI: " + t.colorCode + t.displayName);
    }

    private static Component colorLabel() {
        TextColorPreset p = NameTagTweakConfig.textColor;
        return Component.literal("Colore Testo: " + p.colorCode + p.displayName);
    }

    private static Component pillLabel() { return Component.literal("Cornice UI: " + (NameTagTweakConfig.vrcPillStyle ? "\u00a7aON" : "\u00a7cOFF")); }
    private static Component voiceLabel() { return Component.literal("Icona Voce: " + (NameTagTweakConfig.vrcVoiceIcon ? "\u00a7aON" : "\u00a7cOFF")); }
    private static Component shadowLabel() { return Component.literal("Ombra Testo: " + (NameTagTweakConfig.dropShadow ? "\u00a7aON" : "\u00a7cOFF")); }
    private static Component menuLabel() { return Component.literal("Badge ESC/Opzioni: " + (NameTagTweakConfig.showInMenu ? "\u00a7aON" : "\u00a7cOFF")); }
    private static Component selfNameLabel() { return Component.literal("Mio Nome in F5: " + (NameTagTweakConfig.showSelfNameTag ? "\u00a7aON" : "\u00a7cOFF")); }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        UiTheme theme = NameTagTweakConfig.uiTheme;
        int cx = this.width / 2;
        graphics.centeredText(this.font, THEME_TITLES[theme.ordinal()], cx, 6, 0xFF000000 | theme.defaultTextRgb);
        int boxW = 316, boxH = 54, bx = cx - boxW / 2, by = 18;
        VrcHudOverlay.drawThemedPanel(graphics, this.font, bx, by, boxW, boxH, theme, true);
        VrcHudOverlay.renderCenteredPreview(graphics, this.minecraft, this.font, cx, by + boxH / 2 + 2);
    }

    @Override
    public void onClose() { NameTagTweakConfig.save(); this.minecraft.gui.setScreen(this.parent); }

    @FunctionalInterface private interface FloatConsumer { void accept(float value); }

    private static final class FloatSlider extends AbstractSliderButton {
        private final String label, suffix;
        private final float min, max;
        private final FloatConsumer onChange;
        private boolean dirty;
        FloatSlider(int x, int y, int width, int height, String label, String suffix, float min, float max, float initial, FloatConsumer onChange) {
            super(x, y, width, height, Component.empty(), toNorm(initial, min, max));
            this.label = label; this.suffix = suffix; this.min = min; this.max = max; this.onChange = onChange;
            updateMessage();
        }
        private static double toNorm(float val, float min, float max) { return Math.max(0.0, Math.min(1.0, (val - min) / (max - min))); }
        private float currentValue() { return (float) (this.min + this.value * (this.max - this.min)); }
        void setRawValue(float raw) { this.value = toNorm(raw, this.min, this.max); this.dirty = false; updateMessage(); }
        @Override protected void updateMessage() {
            float v = currentValue();
            String num = "%".equals(this.suffix) ? String.format(Locale.ROOT, "%.0f", v) : String.format(Locale.ROOT, "%.2f", v);
            this.setMessage(Component.literal(this.label + ": " + num + this.suffix));
        }
        @Override protected void applyValue() {
            this.onChange.accept(currentValue());
            NameTagTweakConfig.syncSnapshotFromFields();
            this.dirty = true;
        }
        @Override public void onRelease(MouseButtonEvent event) {
            super.onRelease(event);
            if (this.dirty) {
                this.dirty = false;
                NameTagTweakConfig.save();
            }
        }
        @Override public boolean keyPressed(KeyEvent event) {
            boolean handled = super.keyPressed(event);
            if (handled && this.dirty) {
                this.dirty = false;
                NameTagTweakConfig.save();
            }
            return handled;
        }
    }
}
