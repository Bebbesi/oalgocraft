package com.oalgocraft.client.ui;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.JsonPrimitive;
import com.mojang.logging.LogUtils;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.List;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;

/**
 * One-shot client startup auto-migration that patches known broken Inventory Profiles Next
 * (IPN) config values in place while preserving every other user setting.
 *
 * <p>Fixes:
 * <ul>
 *   <li>{@code integrationHints/oalgocraft.json}: legacy {@code "top": -56} / {@code "bottom": -56}
 *       offsets on {@code InventoryScreen} (which pushed {@code SORT}, {@code SORT_COLUMNS},
 *       {@code SORT_ROWS}, and {@code MOVE_TO_CONTAINER} onto the bottom-right inventory slots),
 *       stale {@code top.theillusivec4.curios.client.gui.CuriosScreen} key rename to
 *       {@code .screen.CuriosScreen} with {@code "playerSideOnly": true} (preventing IPN
 *       container buttons from overlapping the "Crafting" header), and obsolete
 *       {@code cookingforblockheads...RecipeBookContainer}.</li>
 *   <li>{@code inventoryprofiles.json}: top-left {@code GuiSettings.settings_*} /
 *       {@code editor_*} positions colliding with the FTB Library sidebar ({@code y < 44}) or
 *       stacked on top of each other (e.g. legacy {@code settings_top: 52, editor_top: 52} with
 *       unset {@code *_left} defaulting both to {@code 10}), plus disabling redundant
 *       {@code enable_profiles_ui}.</li>
 * </ul>
 */
public final class IpnConfigSanitizer {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();

    static final String INVENTORY_SCREEN_CLASS = "net.minecraft.client.gui.screens.inventory.InventoryScreen";
    static final String OLD_CURIOS_SCREEN_CLASS = "top.theillusivec4.curios.client.gui.CuriosScreen";
    static final String NEW_CURIOS_SCREEN_CLASS = "top.theillusivec4.curios.client.screen.CuriosScreen";
    static final String OBSOLETE_COOKING_CLASS = "net.blay09.mods.cookingforblockheads.menu.RecipeBookContainer";
    static final List<String> INVENTORY_BUTTON_KEYS = List.of(
            "SORT", "SORT_COLUMNS", "SORT_ROWS", "MOVE_TO_CONTAINER");

    /** Legacy broken negative offset previously shipped in oalgocraft.json. */
    static final int BROKEN_INVENTORY_OFFSET = -56;

    /** IPN runtime defaults when keys are omitted in inventoryprofiles.json. */
    private static final int IPN_DEFAULT_SETTINGS_TOP = 25;
    private static final int IPN_DEFAULT_EDITOR_TOP = 10;
    private static final int IPN_DEFAULT_LEFT = 10;
    private static final int IPN_WIDGET_SIZE = 10;

    /** Audited safe coordinates clearing FTB Library top-left sidebar (0..82, 0..44). */
    static final int SAFE_TOP_OFFSET = 48;
    static final int SAFE_SETTINGS_LEFT = 4;
    static final int SAFE_EDITOR_LEFT = 18;
    static final int MIN_SAFE_TOP_OFFSET = 44;

    private IpnConfigSanitizer() {}

    public record SanitizeResult(boolean integrationHintsPatched, boolean mainConfigPatched, int fieldsChanged) {
        public boolean changedAny() {
            return this.integrationHintsPatched || this.mainConfigPatched;
        }
    }

    /**
     * Runs safely against {@code <config>/inventoryprofilesnext/}. Never throws during mod startup.
     */
    public static void sanitizeDefault() {
        try {
            Path configDir = FMLPaths.CONFIGDIR.get();
            if (configDir == null) {
                return;
            }
            SanitizeResult result = sanitizeDirectory(configDir.resolve("inventoryprofilesnext"));
            if (result.changedAny()) {
                LOGGER.info("[oalgocraft_client] IpnConfigSanitizer patched {} broken IPN config field(s) (hints={}, main={})",
                        result.fieldsChanged(), result.integrationHintsPatched(), result.mainConfigPatched());
            }
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft_client] IpnConfigSanitizer skipped due to error: {}", t.toString());
        }
    }

    public static SanitizeResult sanitizeDirectory(Path ipnConfigDir) throws IOException {
        if (ipnConfigDir == null || !Files.isDirectory(ipnConfigDir)) {
            return new SanitizeResult(false, false, 0);
        }
        int hintsChanged = sanitizeIntegrationHints(ipnConfigDir.resolve("integrationHints").resolve("oalgocraft.json"));
        int mainChanged = sanitizeMainConfig(ipnConfigDir.resolve("inventoryprofiles.json"));
        return new SanitizeResult(hintsChanged > 0, mainChanged > 0, hintsChanged + mainChanged);
    }

    public static int sanitizeIntegrationHints(Path hintsFile) throws IOException {
        if (hintsFile == null || !Files.isRegularFile(hintsFile)) {
            return 0;
        }
        JsonObject root = readJsonObject(hintsFile);
        if (root == null) {
            return 0;
        }

        int changed = 0;
        JsonObject invScreen = getObject(root, INVENTORY_SCREEN_CLASS);
        if (invScreen != null) {
            JsonObject buttonHints = getObject(invScreen, "buttonHints");
            if (buttonHints != null) {
                for (String buttonKey : INVENTORY_BUTTON_KEYS) {
                    JsonObject hint = getObject(buttonHints, buttonKey);
                    if (hint == null) {
                        continue;
                    }
                    if (isIntEqual(hint, "bottom", BROKEN_INVENTORY_OFFSET)) {
                        hint.addProperty("bottom", 0);
                        changed++;
                    }
                    if (isIntEqual(hint, "top", BROKEN_INVENTORY_OFFSET)) {
                        hint.addProperty("top", 0);
                        changed++;
                    }
                }
            }
        }

        if (root.has(OLD_CURIOS_SCREEN_CLASS)) {
            JsonElement oldCurios = root.remove(OLD_CURIOS_SCREEN_CLASS);
            if (!root.has(NEW_CURIOS_SCREEN_CLASS)) {
                root.add(NEW_CURIOS_SCREEN_CLASS, oldCurios);
            }
            changed++;
        }

        JsonObject curiosScreen = getObject(root, NEW_CURIOS_SCREEN_CLASS);
        if (curiosScreen != null) {
            JsonElement playerSideOnly = curiosScreen.get("playerSideOnly");
            if (!(playerSideOnly instanceof JsonPrimitive prim && prim.isBoolean() && prim.getAsBoolean())) {
                curiosScreen.addProperty("playerSideOnly", true);
                changed++;
            }
        }

        if (root.has(OBSOLETE_COOKING_CLASS)) {
            root.remove(OBSOLETE_COOKING_CLASS);
            changed++;
        }

        if (changed > 0) {
            writeJsonObjectAtomic(hintsFile, root);
        }
        return changed;
    }

    public static int sanitizeMainConfig(Path configFile) throws IOException {
        if (configFile == null || !Files.isRegularFile(configFile)) {
            return 0;
        }
        JsonObject root = readJsonObject(configFile);
        if (root == null) {
            return 0;
        }

        int changed = 0;
        JsonObject guiSettings = getObject(root, "GuiSettings");
        if (guiSettings == null) {
            guiSettings = new JsonObject();
            root.add("GuiSettings", guiSettings);
        }

        int settingsTop = getIntOrDefault(guiSettings, "settings_top", IPN_DEFAULT_SETTINGS_TOP);
        int editorTop = getIntOrDefault(guiSettings, "editor_top", IPN_DEFAULT_EDITOR_TOP);
        int settingsLeft = getIntOrDefault(guiSettings, "settings_left", IPN_DEFAULT_LEFT);
        int editorLeft = getIntOrDefault(guiSettings, "editor_left", IPN_DEFAULT_LEFT);

        boolean settingsCollidesFtb = settingsTop < MIN_SAFE_TOP_OFFSET && settingsLeft < 82;
        boolean editorCollidesFtb = editorTop < MIN_SAFE_TOP_OFFSET && editorLeft < 82;
        boolean stackedTogether = Math.abs(settingsTop - editorTop) < IPN_WIDGET_SIZE
                && Math.abs(settingsLeft - editorLeft) < IPN_WIDGET_SIZE;

        if (settingsCollidesFtb || editorCollidesFtb || stackedTogether) {
            changed += setIntIfChanged(guiSettings, "settings_top", SAFE_TOP_OFFSET);
            changed += setIntIfChanged(guiSettings, "settings_left", SAFE_SETTINGS_LEFT);
            changed += setIntIfChanged(guiSettings, "editor_top", SAFE_TOP_OFFSET);
            changed += setIntIfChanged(guiSettings, "editor_left", SAFE_EDITOR_LEFT);
        }

        JsonElement profilesUi = guiSettings.get("enable_profiles_ui");
        if (profilesUi == null
                || profilesUi.isJsonNull()
                || (profilesUi instanceof JsonPrimitive prim && prim.isBoolean() && prim.getAsBoolean())) {
            guiSettings.addProperty("enable_profiles_ui", false);
            changed++;
        }

        if (changed > 0) {
            writeJsonObjectAtomic(configFile, root);
        }
        return changed;
    }

    private static int getIntOrDefault(JsonObject obj, String key, int fallback) {
        JsonElement elem = obj.get(key);
        if (elem instanceof JsonPrimitive prim && prim.isNumber()) {
            return prim.getAsInt();
        }
        return fallback;
    }

    private static int setIntIfChanged(JsonObject obj, String key, int value) {
        JsonElement existing = obj.get(key);
        if (existing instanceof JsonPrimitive prim && prim.isNumber() && prim.getAsInt() == value) {
            return 0;
        }
        obj.addProperty(key, value);
        return 1;
    }

    private static boolean isIntEqual(JsonObject obj, String key, int expected) {
        JsonElement elem = obj.get(key);
        if (elem instanceof JsonPrimitive prim && prim.isNumber()) {
            return prim.getAsInt() == expected;
        }
        return false;
    }

    private static JsonObject getObject(JsonObject parent, String key) {
        JsonElement elem = parent.get(key);
        return elem != null && elem.isJsonObject() ? elem.getAsJsonObject() : null;
    }

    private static JsonObject readJsonObject(Path file) throws IOException {
        String raw = Files.readString(file, StandardCharsets.UTF_8);
        if (!raw.isEmpty() && raw.charAt(0) == '\uFEFF') {
            raw = raw.substring(1);
        }
        try {
            JsonElement parsed = JsonParser.parseString(raw);
            return parsed != null && parsed.isJsonObject() ? parsed.getAsJsonObject() : null;
        } catch (RuntimeException ex) {
            LOGGER.warn("[oalgocraft_client] Skipping malformed JSON {}: {}", file.getFileName(), ex.toString());
            return null;
        }
    }

    private static void writeJsonObjectAtomic(Path target, JsonObject root) throws IOException {
        String json = GSON.toJson(root) + System.lineSeparator();
        Path parent = target.getParent();
        if (parent == null) {
            Files.writeString(target, json, StandardCharsets.UTF_8);
            return;
        }
        Path tmp = Files.createTempFile(parent, target.getFileName().toString() + ".", ".tmp");
        try {
            Files.writeString(tmp, json, StandardCharsets.UTF_8);
            try {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(tmp);
        }
    }
}
