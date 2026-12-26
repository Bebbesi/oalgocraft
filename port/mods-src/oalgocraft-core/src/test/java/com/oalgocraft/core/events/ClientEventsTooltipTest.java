package com.oalgocraft.core.events;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.rules.AgeLock;
import com.oalgocraft.core.rules.AgeRules;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.ChatFormatting;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.TextColor;
import net.minecraft.network.chat.contents.TranslatableContents;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ClientEventsTooltipTest {
    private static final AgeRules TEST_RULES = AgeRules.parse("""
            {
              "max_age": 16,
              "fallback_age": 16,
              "exempt_creative": true,
              "ages": [
                { "id": 1, "key": "primitive", "name": "Primitive Age", "color": "#FFFFFF" },
                { "id": 5, "key": "iron", "name": "Iron Age", "color": "#CCCCCC" }
              ]
            }
            """);

    @Test
    void preservesRealItemNameAndTooltipAndAppendsGoldAgeAndGrayHint() {
        List<Component> tooltip = new ArrayList<>();
        tooltip.add(Component.literal("Diamond Sword"));
        tooltip.add(Component.literal("Sharpness V"));

        ClientEvents.appendLockedTooltip(tooltip, TEST_RULES, 5, 1);

        assertEquals(4, tooltip.size());
        assertEquals("Diamond Sword", tooltip.get(0).getString());
        assertEquals("Sharpness V", tooltip.get(1).getString());

        Component requiresLine = tooltip.get(2);
        TranslatableContents reqContents = assertInstanceOf(TranslatableContents.class, requiresLine.getContents());
        assertEquals(AgeLock.REQUIRES_AGE_KEY, reqContents.getKey());
        assertEquals("Requires the Iron Age", requiresLine.getString());
        assertEquals(TextColor.fromLegacyFormat(ChatFormatting.GOLD), requiresLine.getStyle().getColor());

        Component hintLine = tooltip.get(3);
        TranslatableContents hintContents = assertInstanceOf(TranslatableContents.class, hintLine.getContents());
        assertEquals(AgeLock.SEALED_STORAGE_HINT_KEY, hintContents.getKey());
        assertEquals("Can be stored for later; cannot craft, equip, or use yet.", hintLine.getString());
        assertEquals(TextColor.fromLegacyFormat(ChatFormatting.GRAY), hintLine.getStyle().getColor());

        for (Component line : tooltip) {
            assertFalse(line.getString().contains("???"), "Locked tooltips must never mask names as ???");
        }
    }

    @Test
    void doesNotModifyTooltipWhenUnlockedOrCreativeExempt() {
        List<Component> tooltip = new ArrayList<>(List.of(Component.literal("Flint Hatchet")));

        ClientEvents.appendLockedTooltip(tooltip, TEST_RULES, 1, 1);
        assertEquals(1, tooltip.size());

        ClientEvents.appendLockedTooltip(tooltip, TEST_RULES, 0, 1);
        assertEquals(1, tooltip.size());

        ClientEvents.appendLockedTooltip(tooltip, TEST_RULES, 5, 5);
        assertEquals(1, tooltip.size());
    }

    @Test
    void hoverNameMixinRemovedFromMixinsJsonWhileContainerMixinStaysRegistered() throws Exception {
        try (InputStream in = ClientEventsTooltipTest.class.getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
            Set<String> commonMixins = toSet(root.getAsJsonArray("mixins"));
            Set<String> clientMixins = toSet(root.getAsJsonArray("client"));

            assertTrue(commonMixins.contains("AbstractContainerMenuMixin"));
            assertFalse(clientMixins.contains("client.ItemStackHoverNameMixin"));
            assertFalse(commonMixins.contains("client.ItemStackHoverNameMixin"));
        }
    }

    private static Set<String> toSet(JsonArray array) {
        Set<String> out = new HashSet<>();
        for (JsonElement el : array) {
            out.add(el.getAsString());
        }
        return out;
    }
}
