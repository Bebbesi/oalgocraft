package com.oalgocraft.core.client;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.minecraft.ChatFormatting;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.locale.Language;
import net.minecraft.network.chat.CommonComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.FormattedText;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.network.chat.Style;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.util.FormattedCharSequence;
import org.junit.jupiter.api.Test;

import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class ItemNameFallbackTest {

    private static Language fakeLanguage(Map<String, String> entries) {
        return new Language() {
            @Override
            public String getOrDefault(String key, String defaultValue) {
                return entries.getOrDefault(key, defaultValue);
            }

            @Override
            public boolean has(String key) {
                return entries.containsKey(key);
            }

            @Override
            public boolean isDefaultRightToLeft() {
                return false;
            }

            @Override
            public FormattedCharSequence getVisualOrder(FormattedText text) {
                return FormattedCharSequence.EMPTY;
            }
        };
    }

    @Test
    void keepsTranslatedItemKeyUntouched() {
        Language lang = fakeLanguage(Map.of(
                "item.mcwdoors.oak_barn_door", "Oak Barn Door",
                "block.mcwdoors.oak_barn_door", "Different Block Name"
        ));
        Component orig = Component.translatable("item.mcwdoors.oak_barn_door");
        Component res = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang);
        assertSame(orig, res);
    }

    @Test
    void fallsBackFromMissingItemKeyToBlockKey() {
        Language lang = fakeLanguage(Map.of(
                "block.tconstruct.seared_fuel_tank", "Seared Fuel Tank"
        ));
        Component orig = Component.translatable("item.tconstruct.seared_fuel_tank")
                .withStyle(ChatFormatting.GOLD)
                .append(Component.literal(" (Full)"));
        Component res = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang);
        assertNotSame(orig, res);
        assertInstanceOf(TranslatableContents.class, res.getContents());
        TranslatableContents tc = (TranslatableContents) res.getContents();
        assertEquals("block.tconstruct.seared_fuel_tank", tc.getKey());
        assertNull(tc.getFallback());
        assertEquals(Style.EMPTY.withColor(ChatFormatting.GOLD), res.getStyle());
        assertEquals(1, res.getSiblings().size());
        assertEquals(" (Full)", res.getSiblings().getFirst().getString());
    }

    @Test
    void humanizesCompletelyMissingKeyWithTranslatableFallback() {
        Language lang = fakeLanguage(Map.of("block.minecraft.stone", "Stone"));
        Component orig = Component.translatable("item.cataclysm.blazing_bone");
        Component res = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang);
        assertNotSame(orig, res);
        TranslatableContents tc = (TranslatableContents) res.getContents();
        assertEquals("item.cataclysm.blazing_bone", tc.getKey());
        assertEquals("Blazing Bone", tc.getFallback());
    }

    @Test
    void preservesArgsOnBlockFallbackAndSkipsHumanizeWhenArgsPresent() {
        Language lang = fakeLanguage(Map.of("block.example.tinted", "Tinted %s"));
        Component orig = Component.translatable("item.example.tinted", "Red");
        Component res = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang);
        TranslatableContents tc = (TranslatableContents) res.getContents();
        assertEquals("block.example.tinted", tc.getKey());
        assertArrayEquals(new Object[]{"Red"}, tc.getArgs());

        Language emptyLang = fakeLanguage(Map.of());
        Component withArgsMissing = Component.translatable("item.example.dynamic", "Blue");
        Component untouched = ItemNameFallback.resolveWithLanguage(null, withArgsMissing, (TranslatableContents) withArgsMissing.getContents(), emptyLang);
        assertSame(withArgsMissing, untouched);
    }

    @Test
    void respectsExistingExplicitFallbackAndNonItemKeys() {
        Component withFallback = Component.translatableWithFallback("item.cataclysm.blazing_bone", "Custom Name");
        assertSame(withFallback, ItemNameFallback.resolve(null, withFallback));

        Component nonItem = Component.translatable("gui.oalgocraft.title");
        assertSame(nonItem, ItemNameFallback.resolve(null, nonItem));

        Component literal = Component.literal("item.cataclysm.blazing_bone");
        assertSame(literal, ItemNameFallback.resolve(null, literal));
    }

    @Test
    void humanizeKeyHandlesUnderscoresAndRepeatedNamespacePrefix() {
        assertEquals("Blazing Bone", ItemNameFallback.humanizeKey("item.cataclysm.blazing_bone"));
        assertEquals("Charger", ItemNameFallback.humanizeKey("item.mts.mts.charger"));
        assertEquals("Seared Fuel Tank", ItemNameFallback.humanizeKey("block.tconstruct.seared_fuel_tank"));
        assertNull(ItemNameFallback.humanizeKey("item.onlyns"));
        assertNull(ItemNameFallback.humanizeKey("item.ns."));
    }

    @Test
    void cachesResolvedTargetPerLanguageReturnsFreshMutableComponentAndInvalidatesOnLanguageSwitch() {
        ItemNameFallback.clearCacheForTesting();
        java.util.concurrent.atomic.AtomicInteger altKeyProbes = new java.util.concurrent.atomic.AtomicInteger();
        Language lang1 = new Language() {
            @Override
            public String getOrDefault(String key, String defaultValue) {
                return "block.minecraft.stone".equals(key) ? "Stone" : defaultValue;
            }

            @Override
            public boolean has(String key) {
                if ("block.cataclysm.blazing_bone".equals(key)) {
                    altKeyProbes.incrementAndGet();
                }
                return "block.minecraft.stone".equals(key);
            }

            @Override
            public boolean isDefaultRightToLeft() {
                return false;
            }

            @Override
            public FormattedCharSequence getVisualOrder(FormattedText text) {
                return FormattedCharSequence.EMPTY;
            }
        };
        Component orig = Component.translatable("item.cataclysm.blazing_bone");

        Component first = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang1);
        Component second = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang1);
        assertEquals(first, second);
        assertNotSame(first, second, "Each lookup must return a fresh MutableComponent safe to mutate");
        assertEquals(1, altKeyProbes.get(), "Fallback target must be resolved once per Language");

        // Mutating the returned component must never leak into subsequent lookups.
        ((net.minecraft.network.chat.MutableComponent) first).withStyle(ChatFormatting.RED).append(Component.literal("!"));
        Component third = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang1);
        assertEquals(Style.EMPTY, third.getStyle());
        assertTrue(third.getSiblings().isEmpty());

        Language lang2 = fakeLanguage(Map.of("item.cataclysm.blazing_bone", "Blazing Bone (Translated)"));
        Component afterReload = ItemNameFallback.resolveWithLanguage(null, orig, (TranslatableContents) orig.getContents(), lang2);
        assertSame(orig, afterReload, "Switching Language must invalidate cached fallbacks");
    }

    @Test
    void resolveAndCopyMutablePreventsMutationOfSharedItemNameSingleton() {
        // Simulate MC 26.4 Item.getName(ItemStack) reading the shared MutableComponent stored in DataComponents.ITEM_NAME.
        MutableComponent sharedItemName = Component.translatable("item.minecraft.coal");
        DataComponentMap components = DataComponentMap.builder()
                .set(DataComponents.ITEM_NAME, sharedItemName)
                .build();

        for (int i = 0; i < 1_000; i++) {
            Component stored = components.getOrDefault(DataComponents.ITEM_NAME, CommonComponents.EMPTY);
            Component returned = ItemNameFallback.resolveAndCopyMutable(null, stored);
            assertNotSame(sharedItemName, returned, "Must return a defensive copy of MutableComponent");
            assertInstanceOf(MutableComponent.class, returned);

            // Simulate a buggy mod casting (MutableComponent) stack.getHoverName() and mutating in-place.
            MutableComponent mutated = ((MutableComponent) returned)
                    .append(Component.literal(" x34"))
                    .withStyle(ChatFormatting.GREEN);
            assertEquals(1, mutated.getSiblings().size());
            assertEquals(" x34", mutated.getSiblings().getFirst().getString());
            assertEquals(Style.EMPTY.withColor(ChatFormatting.GREEN), mutated.getStyle());
        }

        // Underlying DataComponents.ITEM_NAME singleton must remain completely pristine.
        Component storedAfter = components.get(DataComponents.ITEM_NAME);
        assertSame(sharedItemName, storedAfter);
        assertTrue(sharedItemName.getSiblings().isEmpty(), "Shared ITEM_NAME must have 0 siblings");
        assertEquals(Style.EMPTY, sharedItemName.getStyle(), "Shared ITEM_NAME style must remain unmodified");
        assertEquals("item.minecraft.coal", ((TranslatableContents) sharedItemName.getContents()).getKey());
    }

    @Test
    void resolveAndCopyMutableProtectsCommonEmptyAndHandlesNull() {
        assertNull(ItemNameFallback.resolveAndCopyMutable(null, null));

        Component returned = ItemNameFallback.resolveAndCopyMutable(null, CommonComponents.EMPTY);
        assertNotSame(CommonComponents.EMPTY, returned);
        ((MutableComponent) returned).append(Component.literal(" x34")).withStyle(ChatFormatting.RED);
        assertTrue(CommonComponents.EMPTY.getSiblings().isEmpty(), "CommonComponents.EMPTY must never be mutated");
        assertEquals(Style.EMPTY, CommonComponents.EMPTY.getStyle());
    }

    @Test
    void resolveForItemStackCopiesAliasedItemNameWithoutDoubleCopyingFreshCopy() {
        MutableComponent sharedItemName = Component.translatable("item.minecraft.iron_ingot");

        // When a modded Item#getName override bypasses super.getName and returns stored ITEM_NAME directly:
        Component copied = ItemNameFallback.resolveForItemStack(null, sharedItemName, sharedItemName);
        assertNotSame(sharedItemName, copied);
        ((MutableComponent) copied).append(Component.literal(" x64")).withStyle(ChatFormatting.GREEN);
        assertTrue(sharedItemName.getSiblings().isEmpty());
        assertEquals(Style.EMPTY, sharedItemName.getStyle());

        // When Item#getName already returned a fresh copy (normal path), avoid double-copying:
        MutableComponent alreadyCopied = sharedItemName.copy();
        Component passthrough = ItemNameFallback.resolveForItemStack(null, alreadyCopied, sharedItemName);
        assertSame(alreadyCopied, passthrough, "Must not double-copy when original is already distinct from stored ITEM_NAME");

        // CommonComponents.EMPTY fallback must also be protected if returned directly:
        Component emptyCopy = ItemNameFallback.resolveForItemStack(null, CommonComponents.EMPTY, sharedItemName);
        assertNotSame(CommonComponents.EMPTY, emptyCopy);
    }

    @Test
    void mixinsRegisteredClientOnlyNotCommon() throws Exception {
        try (var stream = ItemNameFallbackTest.class.getResourceAsStream("/oalgocraft.mixins.json")) {
            assertNotNull(stream, "oalgocraft.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(stream, StandardCharsets.UTF_8)).getAsJsonObject();
            List<String> common = toStringList(root.getAsJsonArray("mixins"));
            List<String> client = toStringList(root.getAsJsonArray("client"));

            assertTrue(client.contains("client.ItemNameFallbackMixin"));
            assertTrue(client.contains("client.ItemStackNameFallbackMixin"));
            assertFalse(common.contains("client.ItemNameFallbackMixin"));
            assertFalse(common.contains("client.ItemStackNameFallbackMixin"));
        }
    }

    private static List<String> toStringList(JsonArray array) {
        List<String> out = new ArrayList<>();
        if (array != null) {
            for (JsonElement el : array) {
                out.add(el.getAsString());
            }
        }
        return out;
    }
}
