package com.latexcraft.book;

import com.latexcraft.v2.ModIdsV2;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained item registry for The Latex Codex ({@code latexcraft:latex_codex}).
 */
public final class ModBookV2 {
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredItem<LatexCodexItem> LATEX_CODEX =
            ITEMS.registerItem(
                    ModIdsV2.LATEX_CODEX,
                    LatexCodexItem::new,
                    LatexCodexItem::applyProperties
            );

    private ModBookV2() {}

    public static void register(IEventBus modEventBus) {
        ITEMS.register(modEventBus);
    }
}
