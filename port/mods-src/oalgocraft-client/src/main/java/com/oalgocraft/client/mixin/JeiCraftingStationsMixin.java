package com.oalgocraft.client.mixin;

import java.util.List;
import mezz.jei.common.util.ImmutableRect2i;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Keeps the panel with the crafting stations on the screen.
 *
 * <p>JEI adds a column to the left until every station fits. The pack has several hundred crafting tables, so the panel
 * of a crafting recipe covered everything beside the recipe and went over the edge. Show only as many as there is room
 * for; the first ones are the most common.
 */
@Pseudo
@Mixin(targets = "mezz.jei.gui.recipes.CraftingStations")
public abstract class JeiCraftingStationsMixin {
    /** The sizes that JEI uses in {@code calculateLayout}. */
    private static final int SLOT = 16;
    private static final int BORDERS = 12;
    private static final int OVERLAP = 6;
    private static final int MARGIN = 8;
    /** More columns help nobody to find a station. */
    private static final int MAX_COLUMNS = 6;

    @ModifyVariable(method = "updateLayout", at = @At("HEAD"), argsOnly = true, remap = false)
    private List<?> oalgocraft$onlyWhatFits(List<?> stations, List<?> all, ImmutableRect2i recipes,
            ImmutableRect2i options) {
        int rows = Math.max(1, (recipes.getHeight() - options.getHeight() - MARGIN - BORDERS) / SLOT);
        int columns = Math.clamp((recipes.getX() + OVERLAP - BORDERS) / SLOT, 1, MAX_COLUMNS);
        int room = rows * columns;
        return stations.size() > room ? stations.subList(0, room) : stations;
    }
}
