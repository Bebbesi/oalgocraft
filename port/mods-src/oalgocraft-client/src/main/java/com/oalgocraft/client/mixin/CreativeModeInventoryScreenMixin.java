package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.platform.cursor.CursorTypes;
import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import java.util.Collection;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.inventory.CreativeModeInventoryScreen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Renders and handles the scrollable left-edge sub-tab sidebar for all unified
 * Creative Mode master tabs registered in {@link CreateUnifiedTabRegistry},
 * matching Let's Do's left-tab aesthetic while supporting pagination (▲ / ▼
 * buttons + mouse wheel) and keeping zero mixin collision with Let's Do.
 */
@Mixin(CreativeModeInventoryScreen.class)
public abstract class CreativeModeInventoryScreenMixin
        extends AbstractContainerScreen<CreativeModeInventoryScreen.ItemPickerMenu> {

    @Unique
    private static final Identifier OALGOCRAFT$TAB_SPRITE =
            Identifier.withDefaultNamespace("advancements/tab_left_middle");

    @Unique
    private static final Identifier OALGOCRAFT$SELECTED_TAB_SPRITE =
            Identifier.withDefaultNamespace("advancements/tab_left_middle_selected");

    @Unique
    private static final Identifier OALGOCRAFT$BUTTON_SPRITE =
            Identifier.withDefaultNamespace("widget/button");

    @Unique
    private static final Identifier OALGOCRAFT$BUTTON_HIGHLIGHTED_SPRITE =
            Identifier.withDefaultNamespace("widget/button_highlighted");

    @Unique
    private static final Identifier OALGOCRAFT$BUTTON_DISABLED_SPRITE =
            Identifier.withDefaultNamespace("widget/button_disabled");

    @Unique
    private static final int OALGOCRAFT$TAB_WIDTH = 32;

    @Unique
    private static final int OALGOCRAFT$TAB_HEIGHT = 28;

    @Unique
    private static final int OALGOCRAFT$VISIBLE_TAB_PROTRUSION = 28;

    @Unique
    private static final int OALGOCRAFT$MAX_VISIBLE_TABS = 4;

    @Unique
    private static final int OALGOCRAFT$NAV_BTN_WIDTH = 28;

    @Unique
    private static final int OALGOCRAFT$NAV_BTN_HEIGHT = 11;

    @Unique
    private static final int OALGOCRAFT$NAV_UP_OFFSET_Y = 1;

    @Unique
    private static final int OALGOCRAFT$PAGINATED_TABS_START_Y = 12;

    @Unique
    private static final int OALGOCRAFT$UNPAGINATED_TABS_START_Y = 4;

    @Unique
    private static final int OALGOCRAFT$NAV_DOWN_OFFSET_Y = 124;

    @Unique
    private static final int OALGOCRAFT$MAX_HEADER_TITLE_WIDTH = 162;

    @Unique
    private static final String OALGOCRAFT$ELLIPSIS = "...";

    @Unique
    private final Map<String, Component> oalgocraft$navTitleCache = new HashMap<>();

    @Unique
    private final Map<CreateUnifiedTabRegistry.SideTab, List<Component>> oalgocraft$sideTabTooltipCache =
            new IdentityHashMap<>();

    @Unique
    private Component oalgocraft$lastHeaderSource;

    @Unique
    private Component oalgocraft$lastBlankHeaderSource;

    @Unique
    private Component oalgocraft$lastHeaderClipped;

    @Unique
    private Component oalgocraft$lastNavKeySource;

    @Unique
    private int oalgocraft$lastNavFirst = -1;

    @Unique
    private int oalgocraft$lastNavLast = -1;

    @Unique
    private int oalgocraft$lastNavTotal = -1;

    @Unique
    private List<Component> oalgocraft$lastNavTooltip;

    @Shadow
    private static CreativeModeTab selectedTab;

    @Shadow
    private float scrollOffs;

    @Shadow
    private boolean hasClickedOutside;

    private CreativeModeInventoryScreenMixin(
            CreativeModeInventoryScreen.ItemPickerMenu menu,
            Inventory inventory,
            Component title) {
        super(menu, inventory, title);
    }

    @Inject(method = "showTab", at = @At("TAIL"))
    private void oalgocraft$onShowTab(CreativeModeTab tab, CallbackInfo ci) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group != null) {
            group.ensureSelectedVisible(OALGOCRAFT$MAX_VISIBLE_TABS);
            this.oalgocraft$applySelectedSubTab(group, true);
        }
    }

    @Inject(method = "refreshCurrentTabContents", at = @At("TAIL"))
    private void oalgocraft$onRefreshCurrentTabContents(Collection<ItemStack> displayList, CallbackInfo ci) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group != null) {
            group.ensureSelectedVisible(OALGOCRAFT$MAX_VISIBLE_TABS);
            this.oalgocraft$applySelectedSubTab(group, false);
        }
    }

    /**
     * Prevents long Creative tab titles (such as "Industrial Foregoing: Agriculture &amp; Husbandry"
     * or long localized titles) from overflowing past the scrollbar/right border, and reflects
     * the active left-edge sub-tab title when browsing a unified family.
     */
    @Redirect(
            method = "extractLabels",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;text(Lnet/minecraft/client/gui/Font;Lnet/minecraft/network/chat/Component;IIIZ)V"
            )
    )
    private void oalgocraft$drawClippedTabHeader(
            GuiGraphicsExtractor graphics,
            Font font,
            Component originalTitle,
            int x,
            int y,
            int color,
            boolean dropShadow) {
        Component title = originalTitle;
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group != null) {
            CreateUnifiedTabRegistry.SideTab activeSubTab = group.getSelectedTab();
            if (activeSubTab != null && activeSubTab.title() != null) {
                Component subTitle = activeSubTab.title();
                if (subTitle == this.oalgocraft$lastHeaderSource) {
                    title = subTitle;
                } else if (subTitle != this.oalgocraft$lastBlankHeaderSource) {
                    if (!subTitle.getString().isBlank()) {
                        title = subTitle;
                    } else {
                        this.oalgocraft$lastBlankHeaderSource = subTitle;
                    }
                }
            }
        }
        if (title != null) {
            if (title == this.oalgocraft$lastHeaderSource && this.oalgocraft$lastHeaderClipped != null) {
                title = this.oalgocraft$lastHeaderClipped;
            } else {
                Component source = title;
                if (font.width(title) > OALGOCRAFT$MAX_HEADER_TITLE_WIDTH) {
                    int budget = Math.max(0, OALGOCRAFT$MAX_HEADER_TITLE_WIDTH - font.width(OALGOCRAFT$ELLIPSIS));
                    String trimmed = font.plainSubstrByWidth(title.getString(), budget);
                    title = Component.literal(trimmed + OALGOCRAFT$ELLIPSIS).withStyle(title.getStyle());
                }
                this.oalgocraft$lastHeaderSource = source;
                this.oalgocraft$lastHeaderClipped = title;
            }
        }
        graphics.text(font, title, x, y, color, dropShadow);
    }

    /**
     * Draws unselected left-edge sub-tabs immediately after vanilla draws
     * unselected top/bottom tabs so their right 4px tuck cleanly behind the
     * main Creative container border.
     */
    @Inject(
            method = "extractBackground",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/inventory/CreativeModeInventoryScreen;extractUnselectedTabButtons(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V",
                    shift = At.Shift.AFTER
            )
    )
    private void oalgocraft$extractUnselectedCreateSideTabs(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group == null) {
            return;
        }
        List<CreateUnifiedTabRegistry.SideTab> tabs = group.getSideTabs();
        int selected = group.getSelectedIndex();
        boolean paginated = tabs.size() > OALGOCRAFT$MAX_VISIBLE_TABS;
        int visibleCount = Math.min(tabs.size(), OALGOCRAFT$MAX_VISIBLE_TABS);
        int offset = paginated ? group.getScrollOffset(OALGOCRAFT$MAX_VISIBLE_TABS) : 0;

        int tabX = this.oalgocraft$tabX();
        for (int slot = 0; slot < visibleCount; slot++) {
            int idx = offset + slot;
            if (idx == selected || idx >= tabs.size()) {
                continue;
            }
            int tabY = this.oalgocraft$tabY(slot, paginated);
            graphics.blitSprite(
                    GuiPipeline.TEXTURED,
                    OALGOCRAFT$TAB_SPRITE,
                    tabX,
                    tabY,
                    OALGOCRAFT$TAB_WIDTH,
                    OALGOCRAFT$TAB_HEIGHT);
            graphics.item(tabs.get(idx).icon(), tabX + 10, tabY + 6);
        }
    }

    /**
     * Draws the selected left-edge sub-tab on top of the Creative container's
     * left border (merging seamlessly into the GUI interior) plus the compact
     * ▲ / ▼ scroll buttons when more than 4 sub-tabs exist.
     */
    @Inject(method = "extractBackground", at = @At("TAIL"))
    private void oalgocraft$extractSelectedCreateSideTabAndNav(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group == null) {
            return;
        }
        List<CreateUnifiedTabRegistry.SideTab> tabs = group.getSideTabs();
        int selected = group.getSelectedIndex();
        boolean paginated = tabs.size() > OALGOCRAFT$MAX_VISIBLE_TABS;
        int visibleCount = Math.min(tabs.size(), OALGOCRAFT$MAX_VISIBLE_TABS);
        int offset = paginated ? group.getScrollOffset(OALGOCRAFT$MAX_VISIBLE_TABS) : 0;

        int tabX = this.oalgocraft$tabX();
        if (selected >= offset && selected < offset + visibleCount) {
            int slot = selected - offset;
            int tabY = this.oalgocraft$tabY(slot, paginated);
            graphics.blitSprite(
                    GuiPipeline.TEXTURED,
                    OALGOCRAFT$SELECTED_TAB_SPRITE,
                    tabX,
                    tabY,
                    OALGOCRAFT$TAB_WIDTH,
                    OALGOCRAFT$TAB_HEIGHT);
            graphics.item(tabs.get(selected).icon(), tabX + 10, tabY + 6);
        }

        if (paginated) {
            int mouseX = graphics.mouseX();
            int mouseY = graphics.mouseY();
            boolean canUp = offset > 0;
            boolean canDown = offset + OALGOCRAFT$MAX_VISIBLE_TABS < tabs.size();

            this.oalgocraft$renderNavButton(
                    graphics,
                    tabX,
                    this.oalgocraft$navUpY(),
                    "\u25B2",
                    canUp,
                    this.oalgocraft$isOverNavUp(mouseX, mouseY));
            this.oalgocraft$renderNavButton(
                    graphics,
                    tabX,
                    this.oalgocraft$navDownY(),
                    "\u25BC",
                    canDown,
                    this.oalgocraft$isOverNavDown(mouseX, mouseY));
        }
    }

    /**
     * Emits hover cursor hints and tooltips for visible side-tabs and
     * pagination buttons.
     */
    @Inject(method = "extractRenderState", at = @At("TAIL"))
    private void oalgocraft$extractCreateSideTabTooltips(GuiGraphicsExtractor graphics, CallbackInfo ci) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group == null) {
            return;
        }
        List<CreateUnifiedTabRegistry.SideTab> tabs = group.getSideTabs();
        boolean paginated = tabs.size() > OALGOCRAFT$MAX_VISIBLE_TABS;
        int visibleCount = Math.min(tabs.size(), OALGOCRAFT$MAX_VISIBLE_TABS);
        int offset = paginated ? group.getScrollOffset(OALGOCRAFT$MAX_VISIBLE_TABS) : 0;
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();

        if (paginated) {
            int firstShown = offset + 1;
            int lastShown = Math.min(tabs.size(), offset + OALGOCRAFT$MAX_VISIBLE_TABS);
            if (this.oalgocraft$isOverNavUp(mouseX, mouseY)) {
                boolean canUp = offset > 0;
                graphics.requestCursor(canUp ? CursorTypes.POINTING_HAND : CursorTypes.NOT_ALLOWED);
                Component prevTitle = this.oalgocraft$navTitleCache.computeIfAbsent(
                        group.prevTitleKey(), Component::translatable);
                graphics.setTooltipForNextFrame(
                        this.font,
                        this.oalgocraft$navTooltip(prevTitle, firstShown, lastShown, tabs.size()),
                        Optional.empty(),
                        mouseX,
                        mouseY);
                return;
            }
            if (this.oalgocraft$isOverNavDown(mouseX, mouseY)) {
                boolean canDown = offset + OALGOCRAFT$MAX_VISIBLE_TABS < tabs.size();
                graphics.requestCursor(canDown ? CursorTypes.POINTING_HAND : CursorTypes.NOT_ALLOWED);
                Component nextTitle = this.oalgocraft$navTitleCache.computeIfAbsent(
                        group.nextTitleKey(), Component::translatable);
                graphics.setTooltipForNextFrame(
                        this.font,
                        this.oalgocraft$navTooltip(nextTitle, firstShown, lastShown, tabs.size()),
                        Optional.empty(),
                        mouseX,
                        mouseY);
                return;
            }
        }

        for (int slot = 0; slot < visibleCount; slot++) {
            int idx = offset + slot;
            if (idx >= tabs.size()) {
                break;
            }
            if (this.oalgocraft$isOverTab(slot, paginated, mouseX, mouseY)) {
                CreateUnifiedTabRegistry.SideTab sideTab = tabs.get(idx);
                graphics.requestCursor(CursorTypes.POINTING_HAND);
                List<Component> tooltip = this.oalgocraft$sideTabTooltipCache.computeIfAbsent(
                        sideTab,
                        st -> List.of(
                                st.title(),
                                Component.translatable(
                                                "oalgocraft_client.create_tab.item_count",
                                                st.items().size())
                                        .withStyle(ChatFormatting.GRAY)));
                graphics.setTooltipForNextFrame(
                        this.font,
                        tooltip,
                        Optional.empty(),
                        mouseX,
                        mouseY);
                return;
            }
        }
    }

    @Inject(method = "mouseClicked", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$onMouseClicked(
            MouseButtonEvent event,
            boolean doubleClick,
            CallbackInfoReturnable<Boolean> cir) {
        if (!event.isLeftMouse()) {
            return;
        }
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group == null) {
            return;
        }
        List<CreateUnifiedTabRegistry.SideTab> tabs = group.getSideTabs();
        boolean paginated = tabs.size() > OALGOCRAFT$MAX_VISIBLE_TABS;
        int visibleCount = Math.min(tabs.size(), OALGOCRAFT$MAX_VISIBLE_TABS);
        int offset = paginated ? group.getScrollOffset(OALGOCRAFT$MAX_VISIBLE_TABS) : 0;
        double mx = event.x();
        double my = event.y();

        if (paginated) {
            if (this.oalgocraft$isOverNavUp(mx, my)) {
                if (group.scrollBy(-1, OALGOCRAFT$MAX_VISIBLE_TABS)) {
                    this.oalgocraft$playClickSound();
                }
                cir.setReturnValue(true);
                return;
            }
            if (this.oalgocraft$isOverNavDown(mx, my)) {
                if (group.scrollBy(1, OALGOCRAFT$MAX_VISIBLE_TABS)) {
                    this.oalgocraft$playClickSound();
                }
                cir.setReturnValue(true);
                return;
            }
        }

        for (int slot = 0; slot < visibleCount; slot++) {
            int idx = offset + slot;
            if (idx >= tabs.size()) {
                break;
            }
            if (this.oalgocraft$isOverTab(slot, paginated, mx, my)) {
                if (group.getSelectedIndex() != idx) {
                    group.setSelectedIndex(idx);
                    this.oalgocraft$applySelectedSubTab(group, true);
                    this.oalgocraft$playClickSound();
                }
                cir.setReturnValue(true);
                return;
            }
        }
    }

    @Inject(method = "mouseScrolled", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$onMouseScrolled(
            double x,
            double y,
            double scrollX,
            double scrollY,
            CallbackInfoReturnable<Boolean> cir) {
        CreateUnifiedTabRegistry.TabGroup group = CreateUnifiedTabRegistry.getGroup(selectedTab);
        if (group == null) {
            return;
        }
        if (!this.oalgocraft$isOverSidebar(x, y)) {
            return;
        }
        List<CreateUnifiedTabRegistry.SideTab> tabs = group.getSideTabs();
        if (tabs.size() > OALGOCRAFT$MAX_VISIBLE_TABS && scrollY != 0.0D) {
            int delta = scrollY > 0.0D ? -1 : 1;
            group.scrollBy(delta, OALGOCRAFT$MAX_VISIBLE_TABS);
        }
        // Always consume wheel events over the sidebar so the main item grid doesn't scroll unexpectedly.
        cir.setReturnValue(true);
    }

    @Inject(method = "hasClickedOutside", at = @At("RETURN"), cancellable = true)
    private void oalgocraft$onHasClickedOutside(double mx, double my, CallbackInfoReturnable<Boolean> cir) {
        if (cir.getReturnValueZ()
                && CreateUnifiedTabRegistry.isMasterTab(selectedTab)
                && this.oalgocraft$isOverSidebar(mx, my)) {
            this.hasClickedOutside = false;
            cir.setReturnValue(false);
        }
    }

    @Unique
    private void oalgocraft$applySelectedSubTab(CreateUnifiedTabRegistry.TabGroup group, boolean resetScroll) {
        CreateUnifiedTabRegistry.SideTab sideTab = group.getSelectedTab();
        if (sideTab == null) {
            return;
        }
        this.menu.items.clear();
        this.menu.items.addAll(sideTab.items());
        this.scrollOffs = resetScroll ? 0.0F : Math.clamp(this.scrollOffs, 0.0F, 1.0F);
        this.menu.scrollTo(this.scrollOffs);
    }

    @Unique
    private void oalgocraft$renderNavButton(
            GuiGraphicsExtractor graphics,
            int x,
            int y,
            String glyph,
            boolean enabled,
            boolean hovered) {
        Identifier sprite = !enabled
                ? OALGOCRAFT$BUTTON_DISABLED_SPRITE
                : (hovered ? OALGOCRAFT$BUTTON_HIGHLIGHTED_SPRITE : OALGOCRAFT$BUTTON_SPRITE);
        graphics.blitSprite(
                GuiPipeline.TEXTURED,
                sprite,
                x,
                y,
                OALGOCRAFT$NAV_BTN_WIDTH,
                OALGOCRAFT$NAV_BTN_HEIGHT);
        int textColor = !enabled ? 0xFF8A8A8A : (hovered ? 0xFFFFFFA0 : 0xFFFFFFFF);
        graphics.centeredText(
                this.font,
                glyph,
                x + (OALGOCRAFT$NAV_BTN_WIDTH / 2),
                y + 2,
                textColor);
    }

    @Unique
    private List<Component> oalgocraft$navTooltip(Component title, int firstShown, int lastShown, int total) {
        if (title == this.oalgocraft$lastNavKeySource
                && firstShown == this.oalgocraft$lastNavFirst
                && lastShown == this.oalgocraft$lastNavLast
                && total == this.oalgocraft$lastNavTotal
                && this.oalgocraft$lastNavTooltip != null) {
            return this.oalgocraft$lastNavTooltip;
        }
        List<Component> tip = List.of(
                title,
                Component.literal(firstShown + "-" + lastShown + " / " + total)
                        .withStyle(ChatFormatting.GRAY));
        this.oalgocraft$lastNavKeySource = title;
        this.oalgocraft$lastNavFirst = firstShown;
        this.oalgocraft$lastNavLast = lastShown;
        this.oalgocraft$lastNavTotal = total;
        this.oalgocraft$lastNavTooltip = tip;
        return tip;
    }

    @Unique
    private void oalgocraft$playClickSound() {
        if (this.minecraft != null) {
            this.minecraft.getSoundManager().play(SimpleSoundInstance.forUI(SoundEvents.UI_BUTTON_CLICK));
        }
    }

    @Unique
    private int oalgocraft$tabX() {
        return this.leftPos - OALGOCRAFT$VISIBLE_TAB_PROTRUSION;
    }

    @Unique
    private int oalgocraft$tabY(int visibleSlot, boolean paginated) {
        int baseY = paginated ? OALGOCRAFT$PAGINATED_TABS_START_Y : OALGOCRAFT$UNPAGINATED_TABS_START_Y;
        return this.topPos + baseY + (visibleSlot * OALGOCRAFT$TAB_HEIGHT);
    }

    @Unique
    private int oalgocraft$navUpY() {
        return this.topPos + OALGOCRAFT$NAV_UP_OFFSET_Y;
    }

    @Unique
    private int oalgocraft$navDownY() {
        return this.topPos + OALGOCRAFT$NAV_DOWN_OFFSET_Y;
    }

    @Unique
    private boolean oalgocraft$isOverTab(int visibleSlot, boolean paginated, double mx, double my) {
        int x = this.oalgocraft$tabX();
        int y = this.oalgocraft$tabY(visibleSlot, paginated);
        return mx >= x
                && mx < x + OALGOCRAFT$VISIBLE_TAB_PROTRUSION
                && my >= y
                && my < y + OALGOCRAFT$TAB_HEIGHT;
    }

    @Unique
    private boolean oalgocraft$isOverNavUp(double mx, double my) {
        int x = this.oalgocraft$tabX();
        int y = this.oalgocraft$navUpY();
        return mx >= x
                && mx < x + OALGOCRAFT$NAV_BTN_WIDTH
                && my >= y
                && my < y + OALGOCRAFT$NAV_BTN_HEIGHT;
    }

    @Unique
    private boolean oalgocraft$isOverNavDown(double mx, double my) {
        int x = this.oalgocraft$tabX();
        int y = this.oalgocraft$navDownY();
        return mx >= x
                && mx < x + OALGOCRAFT$NAV_BTN_WIDTH
                && my >= y
                && my < y + OALGOCRAFT$NAV_BTN_HEIGHT;
    }

    @Unique
    private boolean oalgocraft$isOverSidebar(double mx, double my) {
        int x = this.oalgocraft$tabX();
        return mx >= x
                && mx < this.leftPos
                && my >= this.topPos
                && my < this.topPos + this.imageHeight;
    }
}
