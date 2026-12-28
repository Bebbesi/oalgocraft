package com.oalgocraft.client.mixin;

import java.util.List;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.inventory.SlotGroup;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.core.NonNullList;
import net.minecraft.network.chat.Component;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.Slot;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Universally keeps MC 26.4 {@code SlotWidget} positions synchronized with
 * {@code AbstractContainerScreen} bounds and {@code Slot} coordinates.
 *
 * <p>MC 26.4 bakes every {@link Slot} into a {@code SlotWidget} inside
 * {@code AbstractContainerScreen.init()} via {@link #updateSlotWidgets()}. Many ported
 * mod screens (Create's {@code AbstractSimiContainerScreen}, AE2, McJty, Tinkers'
 * Construct, Sophisticated, Oritech, Tom's Storage, Waystones, Ad Astra, etc.) mutate
 * {@code leftPos}, {@code topPos}, {@code imageWidth}, {@code imageHeight}, or
 * {@link Slot#x}/{@link Slot#y} after {@code super.init()} or on tab/layout switches
 * without re-calling {@link #updateSlotWidgets()}, leaving slot widgets offset or stale.
 *
 * <p>This mixin snapshots the layout state and re-invokes {@link #updateSlotWidgets()}
 * only when a mismatch is detected, preserving keyboard focus during normal frames.
 */
@Mixin(AbstractContainerScreen.class)
public abstract class AbstractContainerScreenMixin<T extends AbstractContainerMenu> extends Screen {
    protected AbstractContainerScreenMixin(Component title) {
        super(title);
    }

    @Shadow
    protected int leftPos;

    @Shadow
    protected int topPos;

    @Shadow
    @Final
    protected int imageWidth;

    @Shadow
    @Final
    protected int imageHeight;

    @Shadow
    @Final
    protected T menu;

    @Shadow
    @Final
    private List<SlotGroup> slotGroups;

    @Shadow
    protected abstract void updateSlotWidgets();

    @Unique
    private boolean oalgocraft$hasSlotSyncSnapshot;

    @Unique
    private int oalgocraft$syncedLeftPos;

    @Unique
    private int oalgocraft$syncedTopPos;

    @Unique
    private int oalgocraft$syncedImageWidth;

    @Unique
    private int oalgocraft$syncedImageHeight;

    @Unique
    private int oalgocraft$syncedSlotCount;

    @Unique
    private int oalgocraft$syncedSlotCoordHash;

    @Unique
    private boolean oalgocraft$retriedEmptyGroups;

    @Inject(method = "init", at = @At("RETURN"))
    private void oalgocraft$syncSlotWidgetsAfterInit(CallbackInfo ci) {
        this.oalgocraft$recordSnapshot();
    }

    @Inject(method = "extractRenderState", at = @At("HEAD"))
    private void oalgocraft$syncSlotWidgetsBeforeRender(GuiGraphicsExtractor guiGraphics, CallbackInfo ci) {
        this.oalgocraft$ensureSlotWidgetsSynced();
    }

    @Inject(method = "mouseClicked", at = @At("HEAD"))
    private void oalgocraft$syncSlotWidgetsBeforeClick(MouseButtonEvent event, boolean doubleClick, CallbackInfoReturnable<Boolean> cir) {
        this.oalgocraft$ensureSlotWidgetsSynced();
    }

    @Unique
    private void oalgocraft$ensureSlotWidgetsSynced() {
        if (this.menu == null || this.minecraft == null) {
            return;
        }
        NonNullList<Slot> slots = this.menu.slots;
        int slotCount = slots.size();
        int coordHash = oalgocraft$computeSlotCoordHash(slots);
        boolean snapshotChanged = !this.oalgocraft$hasSlotSyncSnapshot
                || this.oalgocraft$syncedLeftPos != this.leftPos
                || this.oalgocraft$syncedTopPos != this.topPos
                || this.oalgocraft$syncedImageWidth != this.imageWidth
                || this.oalgocraft$syncedImageHeight != this.imageHeight
                || this.oalgocraft$syncedSlotCount != slotCount
                || this.oalgocraft$syncedSlotCoordHash != coordHash;

        if (snapshotChanged) {
            this.oalgocraft$retriedEmptyGroups = false;
        }

        boolean emptyMismatch = slotCount > 0
                && (this.slotGroups == null || this.slotGroups.isEmpty())
                && !this.oalgocraft$retriedEmptyGroups;

        if (!snapshotChanged && !emptyMismatch) {
            return;
        }

        this.updateSlotWidgets();
        this.oalgocraft$syncedLeftPos = this.leftPos;
        this.oalgocraft$syncedTopPos = this.topPos;
        this.oalgocraft$syncedImageWidth = this.imageWidth;
        this.oalgocraft$syncedImageHeight = this.imageHeight;
        this.oalgocraft$syncedSlotCount = slotCount;
        this.oalgocraft$syncedSlotCoordHash = coordHash;
        this.oalgocraft$hasSlotSyncSnapshot = true;
        this.oalgocraft$retriedEmptyGroups = slotCount > 0
                && (this.slotGroups == null || this.slotGroups.isEmpty());
    }

    @Unique
    private void oalgocraft$recordSnapshot() {
        if (this.menu == null) {
            this.oalgocraft$hasSlotSyncSnapshot = false;
            this.oalgocraft$retriedEmptyGroups = false;
            return;
        }
        NonNullList<Slot> slots = this.menu.slots;
        this.oalgocraft$syncedLeftPos = this.leftPos;
        this.oalgocraft$syncedTopPos = this.topPos;
        this.oalgocraft$syncedImageWidth = this.imageWidth;
        this.oalgocraft$syncedImageHeight = this.imageHeight;
        this.oalgocraft$syncedSlotCount = slots.size();
        this.oalgocraft$syncedSlotCoordHash = oalgocraft$computeSlotCoordHash(slots);
        this.oalgocraft$hasSlotSyncSnapshot = true;
        this.oalgocraft$retriedEmptyGroups = false;
    }

    @Unique
    private static int oalgocraft$computeSlotCoordHash(List<Slot> slots) {
        int hash = 1;
        for (int i = 0, size = slots.size(); i < size; i++) {
            Slot slot = slots.get(i);
            hash = 31 * hash + slot.x;
            hash = 31 * hash + slot.y;
            hash = 31 * hash + (slot.isActive() ? 1 : 0);
            hash = 31 * hash + System.identityHashCode(slot);
        }
        return hash;
    }
}
