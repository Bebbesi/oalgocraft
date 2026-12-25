package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import com.oalgocraft.client.util.LegacyKeys;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Gives these screens the key codes they were written for; see {@link LegacyKeys}.
 *
 * <p>Once a jar patch or an update gives a screen the new codes, take it off this list. Until then nothing is required
 * to match, so that such a change cannot stop the game from starting.
 */
@Pseudo
@Mixin(targets = {
        "ca.teamdman.sfm.client.screen.LabelGunScreen",
        "ca.teamdman.sfm.client.screen.ManagerScreen",
        "ca.teamdman.sfm.client.screen.SFMCommandDraftScreen",
        "ca.teamdman.sfm.client.screen.SFMCommandPaletteScreen",
        "ca.teamdman.sfm.client.screen.SFMDrawCanvasScreen",
        "ca.teamdman.sfm.client.screen.SFMDrawCanvasScreen$CanvasFocusTarget",
        "ca.teamdman.sfm.client.screen.SFMKeyBindingDetailsScreen",
        "ca.teamdman.sfm.client.screen.SFMKeyBindingScreen",
        "ca.teamdman.sfm.client.screen.file_explorer.SFMFileExplorerScreen",
        "ca.teamdman.sfm.client.screen.item_picker.SFMItemPickerScreen",
        "ca.teamdman.sfm.client.screen.text_editor.SFMTextEditScreenV1",
        "ca.teamdman.sfm.client.screen.text_editor.SFMTextEditScreenV2",
        "ca.teamdman.sfm.client.screen.workspace.SFMScreenMultiplexer",
        "ca.teamdman.sfm.client.text_editor.action.DeleteSelectionOrCharacterToTheLeftForEachCursorAction",
        "ca.teamdman.sfm.client.text_editor.action.DeleteSelectionOrCharacterToTheRightForEachCursorAction",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorHeadsLeftOneCharacter",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorHeadsRightOneCharacter",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorsDownOneLine",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorsLeftOneCharacter",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorsRightOneCharacter",
        "ca.teamdman.sfm.client.text_editor.action.MoveCursorsUpOneLine",
        "ca.teamdman.sfm.client.text_editor.action.SwapCursorHeadsAndTailsAction",
        "com.hollingsworth.nuggets.client.gui.CopyEditBox",
        "dev.latvian.mods.kubejs.client.KubeJSErrorScreen$ErrorList",
        "mcinterface261.BuilderGUI",
        "net.satisfy.farm_and_charm.client.gui.PetBowlEditGui"})
public abstract class LegacyKeyEventMixin {
    @ModifyExpressionValue(method = "*", remap = false, require = 0, at = @At(value = "INVOKE",
            target = "Lnet/minecraft/client/input/KeyEvent;key()I"))
    private int oalgocraft$legacyKey(int key) {
        return LegacyKeys.toGlfw(key);
    }
}
