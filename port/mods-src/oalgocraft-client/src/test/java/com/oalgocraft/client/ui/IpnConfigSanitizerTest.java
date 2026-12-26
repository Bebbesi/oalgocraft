package com.oalgocraft.client.ui;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class IpnConfigSanitizerTest {

    @TempDir
    Path tempDir;

    @Test
    void patchesLegacyMinus56StaleKeysAndStackedTopLeftWidgets() throws IOException {
        Path hintsDir = tempDir.resolve("integrationHints");
        Files.createDirectories(hintsDir);
        Path hintsFile = hintsDir.resolve("oalgocraft.json");
        String legacyHints = """
                {
                  "net.minecraft.client.gui.screens.inventory.InventoryScreen": {
                    "buttonHints": {
                      "SORT": { "horizontalOffset": 0, "top": -56, "bottom": -56 },
                      "SORT_COLUMNS": { "horizontalOffset": 0, "top": -56, "bottom": -56 },
                      "SORT_ROWS": { "horizontalOffset": 0, "top": -56, "bottom": -56 },
                      "MOVE_TO_CONTAINER": { "horizontalOffset": 0, "top": -56, "bottom": -56 },
                      "PROFILE_SELECTOR": { "horizontalOffset": 0, "top": 0, "bottom": 0, "hide": true }
                    }
                  },
                  "top.theillusivec4.curios.client.gui.CuriosScreen": {
                    "buttonHints": { "PROFILE_SELECTOR": { "hide": true } }
                  },
                  "net.blay09.mods.cookingforblockheads.menu.RecipeBookContainer": {
                    "ignore": true
                  },
                  "com.hrznstudio.titanium.client.screen.container.BasicContainerScreen": {
                    "playerSideOnly": true,
                    "buttonHints": { "SORT": { "horizontalOffset": 22 } }
                  }
                }
                """;
        Files.writeString(hintsFile, legacyHints, StandardCharsets.UTF_8);

        // Matches the exact shipped legacy inventoryprofiles.json (52/52 with unset *_left stacking both at 10,52).
        Path mainFile = tempDir.resolve("inventoryprofiles.json");
        String stackedMain = """
                {
                  "ModSettings": {
                    "first_run": false,
                    "custom_user_flag": true
                  },
                  "GuiSettings": {
                    "settings_top": 52,
                    "editor_top": 52,
                    "show_regular_sort_button": true
                  }
                }
                """;
        Files.writeString(mainFile, stackedMain, StandardCharsets.UTF_8);

        IpnConfigSanitizer.SanitizeResult first = IpnConfigSanitizer.sanitizeDirectory(tempDir);
        assertTrue(first.integrationHintsPatched());
        assertTrue(first.mainConfigPatched());
        assertEquals(16, first.fieldsChanged());

        JsonObject patchedHints = JsonParser.parseString(Files.readString(hintsFile, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject invButtons = patchedHints
                .getAsJsonObject(IpnConfigSanitizer.INVENTORY_SCREEN_CLASS)
                .getAsJsonObject("buttonHints");
        for (String key : IpnConfigSanitizer.INVENTORY_BUTTON_KEYS) {
            JsonObject btn = invButtons.getAsJsonObject(key);
            assertEquals(0, btn.get("top").getAsInt(), key + ".top should be reset");
            assertEquals(0, btn.get("bottom").getAsInt(), key + ".bottom should be reset");
            assertEquals(0, btn.get("horizontalOffset").getAsInt());
        }
        assertTrue(invButtons.getAsJsonObject("PROFILE_SELECTOR").get("hide").getAsBoolean());
        assertFalse(patchedHints.has(IpnConfigSanitizer.OLD_CURIOS_SCREEN_CLASS));
        assertTrue(patchedHints.has(IpnConfigSanitizer.NEW_CURIOS_SCREEN_CLASS));
        assertTrue(patchedHints.getAsJsonObject(IpnConfigSanitizer.NEW_CURIOS_SCREEN_CLASS)
                .get("playerSideOnly").getAsBoolean());
        assertFalse(patchedHints.has(IpnConfigSanitizer.OBSOLETE_COOKING_CLASS));
        assertTrue(patchedHints
                .getAsJsonObject("com.hrznstudio.titanium.client.screen.container.BasicContainerScreen")
                .get("playerSideOnly").getAsBoolean());

        JsonObject patchedMain = JsonParser.parseString(Files.readString(mainFile, StandardCharsets.UTF_8)).getAsJsonObject();
        assertTrue(patchedMain.getAsJsonObject("ModSettings").get("custom_user_flag").getAsBoolean());
        assertFalse(patchedMain.getAsJsonObject("ModSettings").get("first_run").getAsBoolean());
        JsonObject gui = patchedMain.getAsJsonObject("GuiSettings");
        assertEquals(48, gui.get("settings_top").getAsInt());
        assertEquals(4, gui.get("settings_left").getAsInt());
        assertEquals(48, gui.get("editor_top").getAsInt());
        assertEquals(18, gui.get("editor_left").getAsInt());
        assertFalse(gui.get("enable_profiles_ui").getAsBoolean());
        assertTrue(gui.get("show_regular_sort_button").getAsBoolean());

        // Second run must be completely idempotent.
        IpnConfigSanitizer.SanitizeResult second = IpnConfigSanitizer.sanitizeDirectory(tempDir);
        assertFalse(second.changedAny());
        assertEquals(0, second.fieldsChanged());
    }

    @Test
    void preservesCustomNonCollidingOffsetsAndIgnoresMalformedFiles() throws IOException {
        Path mainFile = tempDir.resolve("inventoryprofiles.json");
        Files.writeString(mainFile, """
                {
                  "GuiSettings": {
                    "settings_top": 80,
                    "settings_left": 4,
                    "editor_top": 64,
                    "editor_left": 24,
                    "enable_profiles_ui": false
                  }
                }
                """, StandardCharsets.UTF_8);

        Path hintsDir = tempDir.resolve("integrationHints");
        Files.createDirectories(hintsDir);
        Path hintsFile = hintsDir.resolve("oalgocraft.json");
        Files.writeString(hintsFile, "{ not valid json", StandardCharsets.UTF_8);

        IpnConfigSanitizer.SanitizeResult result = IpnConfigSanitizer.sanitizeDirectory(tempDir);
        assertFalse(result.changedAny());
        assertEquals("{ not valid json", Files.readString(hintsFile, StandardCharsets.UTF_8));
        JsonObject parsed = JsonParser.parseString(Files.readString(mainFile, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(80, parsed.getAsJsonObject("GuiSettings").get("settings_top").getAsInt());
        assertEquals(64, parsed.getAsJsonObject("GuiSettings").get("editor_top").getAsInt());
        assertEquals(24, parsed.getAsJsonObject("GuiSettings").get("editor_left").getAsInt());
    }

    @Test
    void fixesDefaultsCollidingWithFtbSidebar() throws IOException {
        Path mainFile = tempDir.resolve("inventoryprofiles.json");
        Files.writeString(mainFile, """
                { "GuiSettings": { "enable_profiles_ui": true } }
                """, StandardCharsets.UTF_8);

        IpnConfigSanitizer.SanitizeResult result = IpnConfigSanitizer.sanitizeDirectory(tempDir);
        assertTrue(result.mainConfigPatched());
        JsonObject gui = JsonParser.parseString(Files.readString(mainFile, StandardCharsets.UTF_8))
                .getAsJsonObject().getAsJsonObject("GuiSettings");
        assertEquals(48, gui.get("settings_top").getAsInt());
        assertEquals(4, gui.get("settings_left").getAsInt());
        assertEquals(48, gui.get("editor_top").getAsInt());
        assertEquals(18, gui.get("editor_left").getAsInt());
        assertFalse(gui.get("enable_profiles_ui").getAsBoolean());
    }

    @Test
    void handlesMissingDirectoryGracefully() throws IOException {
        IpnConfigSanitizer.SanitizeResult result = IpnConfigSanitizer.sanitizeDirectory(tempDir.resolve("absent"));
        assertFalse(result.changedAny());
    }
}
