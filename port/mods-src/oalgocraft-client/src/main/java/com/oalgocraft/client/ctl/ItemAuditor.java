package com.oalgocraft.client.ctl;

import com.google.gson.JsonObject;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.item.ItemModel;
import net.minecraft.client.renderer.item.ItemStackRenderState;
import net.minecraft.core.component.DataComponentPatch;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemDisplayContext;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.TooltipFlag;

import java.io.IOException;
import java.nio.file.Path;
import java.util.Collection;
import java.util.HashSet;
import java.util.Set;

/**
 * Live-audits 100% of registered {@link BuiltInRegistries#ITEM} entries and Creative Mode Tab stacks
 * inside a running Minecraft client for missing/broken item models, empty render states,
 * tooltip/attribute/hover-name exceptions, and raw untranslated localization keys.
 */
public final class ItemAuditor {
    private ItemAuditor() {}

    /**
     * Runs the full live item audit on the Render thread, writes the complete JSON report to disk,
     * and returns a concise JSON summary for the control socket response.
     */
    public static JsonObject runAudit(Minecraft mc, JsonObject args) {
        if (mc == null) {
            throw new IllegalStateException("Minecraft instance not initialized");
        }
        long startNanos = System.nanoTime();

        boolean includeCreativeTabs = !args.has("includeCreativeTabs")
                || !args.get("includeCreativeTabs").isJsonPrimitive()
                || args.get("includeCreativeTabs").getAsBoolean();
        int topLimit = ItemAuditReport.DEFAULT_TOP_LIMIT;
        if (args.has("topLimit") && args.get("topLimit").isJsonPrimitive()) {
            topLimit = Math.max(1, Math.min(ItemAuditReport.MAX_TOP_LIMIT, args.get("topLimit").getAsInt()));
        }
        String namespaceFilter = "";
        if (args.has("namespace") && args.get("namespace").isJsonPrimitive()) {
            namespaceFilter = args.get("namespace").getAsString().trim();
        }
        Path reportPath;
        if (args.has("path") && args.get("path").isJsonPrimitive() && !args.get("path").getAsString().isBlank()) {
            reportPath = Path.of(args.get("path").getAsString().trim()).toAbsolutePath();
        } else {
            reportPath = mc.gameDirectory.toPath().resolve("logs").resolve("oalgocraft_item_audit.json").toAbsolutePath();
        }

        ItemModel missingProbe = mc.getModelManager()
                .getItemModel(Identifier.withDefaultNamespace("__oalgo_missing_probe__"));
        Item.TooltipContext tooltipCtx = mc.level != null
                ? Item.TooltipContext.of(mc.level)
                : Item.TooltipContext.EMPTY;

        ItemAuditReport.Collector collector = new ItemAuditReport.Collector();
        Set<StackKey> seenStacks = new HashSet<>(65536);

        // 1. Audit 100% of BuiltInRegistries.ITEM
        for (Item item : BuiltInRegistries.ITEM) {
            if (item == null || item == Items.AIR) {
                continue;
            }
            Identifier itemId = BuiltInRegistries.ITEM.getKey(item);
            if (itemId == null) {
                continue;
            }
            String ns = itemId.getNamespace();
            if (!namespaceFilter.isEmpty() && !namespaceFilter.equals(ns)) {
                continue;
            }
            collector.totalRegistryItems++;
            ItemStack stack;
            try {
                stack = new ItemStack(item);
            } catch (Throwable t) {
                collector.addModelError(itemId.toString(), ns, "registry", "",
                        "new ItemStack: " + ItemAuditReport.formatThrowable(t));
                continue;
            }
            seenStacks.add(new StackKey(itemId, stack.getComponentsPatch()));
            auditSingleStack(mc, missingProbe, tooltipCtx, stack, itemId, "registry", collector);
        }

        // 2. Audit all Creative Mode Tab display stacks (deduplicated by item + DataComponentPatch)
        if (includeCreativeTabs) {
            for (CreativeModeTab tab : CreativeModeTabs.allTabs()) {
                if (tab == null) {
                    continue;
                }
                Identifier tabId = BuiltInRegistries.CREATIVE_MODE_TAB.getKey(tab);
                String source = "creative:" + (tabId != null ? tabId.toString() : "unknown");
                Collection<ItemStack> displayItems;
                try {
                    displayItems = tab.getDisplayItems();
                } catch (Throwable t) {
                    collector.addTooltipError(source, tabId != null ? tabId.getNamespace() : "unknown", source,
                            "tab.getDisplayItems: " + ItemAuditReport.formatThrowable(t));
                    continue;
                }
                if (displayItems == null) {
                    continue;
                }
                for (ItemStack stack : displayItems) {
                    if (stack == null || stack.isEmpty()) {
                        continue;
                    }
                    Identifier itemId = BuiltInRegistries.ITEM.getKey(stack.getItem());
                    if (itemId == null) {
                        continue;
                    }
                    String ns = itemId.getNamespace();
                    if (!namespaceFilter.isEmpty() && !namespaceFilter.equals(ns)) {
                        continue;
                    }
                    collector.totalCreativeStacksScanned++;
                    if (!seenStacks.add(new StackKey(itemId, stack.getComponentsPatch()))) {
                        continue;
                    }
                    collector.uniqueCreativeVariantsAudited++;
                    auditSingleStack(mc, missingProbe, tooltipCtx, stack, itemId, source, collector);
                }
            }
        }

        long elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L;
        boolean inWorld = mc.level != null && mc.player != null;

        JsonObject fullReport = ItemAuditReport.buildReportJson(
                collector, inWorld, elapsedMs, reportPath, 0L, Integer.MAX_VALUE);
        long reportBytes;
        try {
            reportBytes = ItemAuditReport.writeReportFile(reportPath, fullReport);
        } catch (IOException e) {
            throw new IllegalStateException(
                    "Failed to write item audit report to " + reportPath + ": " + e.getMessage(), e);
        }

        return ItemAuditReport.buildReportJson(collector, inWorld, elapsedMs, reportPath, reportBytes, topLimit);
    }

    private static void auditSingleStack(
            Minecraft mc,
            ItemModel missingProbe,
            Item.TooltipContext tooltipCtx,
            ItemStack stack,
            Identifier itemId,
            String source,
            ItemAuditReport.Collector collector
    ) {
        String idStr = itemId.toString();
        String ns = itemId.getNamespace();
        collector.totalAudited++;

        // 1. Model lookup + ItemModelResolver.updateForTopItem
        boolean flaggedMissing = false;
        String modelIdStr = "";
        try {
            Identifier modelId = stack.get(DataComponents.ITEM_MODEL);
            if (modelId == null) {
                collector.addMissingModel(idStr, ns, source, "", "null_item_model_component");
                flaggedMissing = true;
            } else {
                modelIdStr = modelId.toString();
                ItemModel model = mc.getModelManager().getItemModel(modelId);
                if (model == null || model == missingProbe) {
                    collector.addMissingModel(idStr, ns, source, modelIdStr, "missing_item_model");
                    flaggedMissing = true;
                }
            }
        } catch (Throwable t) {
            collector.addModelError(idStr, ns, source, modelIdStr,
                    "getItemModel: " + ItemAuditReport.formatThrowable(t));
        }

        try {
            ItemStackRenderState renderState = new ItemStackRenderState();
            mc.getItemModelResolver().updateForTopItem(
                    renderState, stack, ItemDisplayContext.GUI, mc.level, mc.player, 0);
            if (!flaggedMissing && renderState.isEmpty()) {
                collector.addEmptyModel(idStr, ns, source, modelIdStr);
            }
        } catch (Throwable t) {
            collector.addModelError(idStr, ns, source, modelIdStr, ItemAuditReport.formatThrowable(t));
        }

        // 2. Hover name + raw translation key check
        try {
            Component hover = stack.getHoverName();
            String name = hover != null ? hover.getString() : "";
            if (ItemAuditReport.looksRawTranslationKey(name)) {
                collector.addRawName(idStr, ns, source, name);
            }
        } catch (Throwable t) {
            collector.addHoverNameError(idStr, ns, source, ItemAuditReport.formatThrowable(t));
        }

        // 3. Tooltip lines check (catches latent ItemTooltipEvent / DataComponent tooltip CTDs)
        try {
            stack.getTooltipLines(tooltipCtx, mc.player, TooltipFlag.NORMAL);
        } catch (Throwable t) {
            collector.addTooltipError(idStr, ns, source, ItemAuditReport.formatThrowable(t));
        }

        // 4. Attribute modifiers check (catches latent ItemAttributeModifierEvent CTDs)
        try {
            stack.getAttributeModifiers();
        } catch (Throwable t) {
            collector.addAttributeError(idStr, ns, source, ItemAuditReport.formatThrowable(t));
        }
    }

    private record StackKey(Identifier id, DataComponentPatch patch) {}
}
