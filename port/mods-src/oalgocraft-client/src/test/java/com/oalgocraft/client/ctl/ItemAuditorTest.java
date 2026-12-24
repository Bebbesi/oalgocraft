package com.oalgocraft.client.ctl;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.junit.jupiter.api.Assertions.*;

class ItemAuditorTest {

    @Test
    void detectsRawTranslationKeysAndRejectsNormalNames() {
        assertTrue(ItemAuditReport.looksRawTranslationKey("item.createfood.bun"));
        assertTrue(ItemAuditReport.looksRawTranslationKey("block.enderio.painted_slab"));
        assertTrue(ItemAuditReport.looksRawTranslationKey("entity.alexsmobs.grizzly_bear"));
        assertTrue(ItemAuditReport.looksRawTranslationKey("item.my-mod.sub.item_2"));
        assertTrue(ItemAuditReport.looksRawTranslationKey("  block.minecraft.stone  "));

        assertFalse(ItemAuditReport.looksRawTranslationKey(null));
        assertFalse(ItemAuditReport.looksRawTranslationKey(""));
        assertFalse(ItemAuditReport.looksRawTranslationKey("   "));
        assertFalse(ItemAuditReport.looksRawTranslationKey("Diamond Sword"));
        assertFalse(ItemAuditReport.looksRawTranslationKey("item.onlyonepart"));
        assertFalse(ItemAuditReport.looksRawTranslationKey("item.mod.has space"));
        assertFalse(ItemAuditReport.looksRawTranslationKey("Item.minecraft.stone"));
        assertFalse(ItemAuditReport.looksRawTranslationKey("custom.mod.key"));
    }

    @Test
    void formatsThrowableConciselyWithTopFrame() {
        IllegalStateException ex = new IllegalStateException("Cannot get config value before config is loaded.");
        String formatted = ItemAuditReport.formatThrowable(ex);
        assertTrue(formatted.startsWith("IllegalStateException: Cannot get config value before config is loaded. @ "));
        assertTrue(formatted.contains("ItemAuditorTest.formatsThrowableConciselyWithTopFrame"));
        assertEquals("null", ItemAuditReport.formatThrowable(null));
    }

    @Test
    void buildsFullAndTruncatedReportsAndWritesToDisk(@TempDir Path tempDir) throws Exception {
        ItemAuditReport.Collector c = new ItemAuditReport.Collector();
        c.totalRegistryItems = 49657;
        c.totalCreativeStacksScanned = 56867;
        c.uniqueCreativeVariantsAudited = 7210;
        c.totalAudited = 56867;

        c.addMissingModel("oritech:creative_tank", "oritech", "registry", "oritech:creative_tank", "missing_item_model");
        c.addMissingModel("oritech:portable_tank", "oritech", "registry", "oritech:portable_tank", "missing_item_model");
        c.addMissingModel("enderio:painted_slab", "enderio", "registry", "enderio:painted_slab", "missing_item_model");
        c.addEmptyModel("create:empty_widget", "create", "creative:create:base", "create:empty_widget");
        c.addModelError("brokenmod:bad_model", "brokenmod", "registry", "brokenmod:bad_model", "NullPointerException");
        c.addTooltipError("goety:cursed_axe", "goety", "registry", "IllegalStateException: config not loaded");
        c.addAttributeError("goety:cursed_axe", "goety", "registry", "IllegalStateException: config not loaded");
        c.addHoverNameError("badlang:broken", "badlang", "registry", "RuntimeException");
        c.addRawName("createfood:mystery_bun", "createfood", "registry", "item.createfood.mystery_bun");

        Path outPath = tempDir.resolve("nested/oalgocraft_item_audit.json");
        JsonObject full = ItemAuditReport.buildReportJson(c, true, 1234L, outPath, 0L, Integer.MAX_VALUE);
        long bytes = ItemAuditReport.writeReportFile(outPath, full);

        assertTrue(Files.isRegularFile(outPath));
        assertTrue(bytes > 0);
        JsonObject parsed = JsonParser.parseString(Files.readString(outPath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(3, parsed.getAsJsonArray("missingModels").size());
        assertEquals(9, parsed.get("totalIssues").getAsInt());

        // Concise summary truncates lists to topLimit=2 while preserving full counts and namespace ordering
        JsonObject summary = ItemAuditReport.buildReportJson(c, true, 1234L, outPath, bytes, 2);
        assertEquals(49657, summary.get("totalRegistryItems").getAsInt());
        assertEquals(56867, summary.get("totalAudited").getAsInt());
        assertEquals(3, summary.get("missingModelCount").getAsInt());
        assertEquals(2, summary.getAsJsonArray("missingModels").size());
        assertEquals(1, summary.get("tooltipErrorCount").getAsInt());
        assertEquals(1, summary.get("attributeErrorCount").getAsInt());
        assertEquals(1, summary.get("rawNameCount").getAsInt());
        assertEquals(bytes, summary.get("reportBytes").getAsLong());

        JsonArray byNs = summary.getAsJsonArray("byNamespace");
        assertTrue(byNs.size() >= 6);
        // goety (2 issues) and oritech (2 issues) tie at top; alphabetical tie-break puts goety first
        assertEquals("goety", byNs.get(0).getAsJsonObject().get("namespace").getAsString());
        assertEquals(2, byNs.get(0).getAsJsonObject().get("total").getAsInt());
        assertEquals("oritech", byNs.get(1).getAsJsonObject().get("namespace").getAsString());
        assertEquals(2, byNs.get(1).getAsJsonObject().get("total").getAsInt());
    }
}
