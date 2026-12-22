package com.oalgocraft.core.compat;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.io.IOException;
import java.io.Reader;
import java.util.HashMap;
import java.util.Map;
import net.minecraft.resources.FileToIdConverter;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import net.minecraft.server.packs.resources.ResourceManager;
import net.minecraft.util.StrictJsonParser;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Feeds Productive Bees' {@code productivebees:bee_exists} recipe condition before recipes are parsed.
 *
 * <p>The condition looks bees up in {@code BeeReloadListener}, which is filled by a resource reload listener. MC 26.4
 * parses recipes earlier, in {@code ReloadableServerRegistries.reload}, so the first world of a session saw no bees and
 * silently dropped every recipe with the condition, and each later load used the bees of the previous one.
 */
public final class ProductiveBeesConditions {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft");
    private static final String LISTENER = "cy.jdkdigital.productivebees.setup.BeeReloadListener";
    private static final FileToIdConverter BEE_FILES = FileToIdConverter.json("productivebees");

    private ProductiveBeesConditions() {
    }

    /** Implemented by {@code BeeReloadListenerMixin}. */
    public interface BeeDefinitionHolder {
        void oalgocraft$setBeeDefinitions(Map<String, JsonObject> definitions);
    }

    /** Replaces the listener's bees with those of {@code resources}. Does nothing without Productive Bees. */
    public static void refresh(ResourceManager resources) {
        if (listener() instanceof BeeDefinitionHolder holder) {
            Map<String, JsonObject> definitions = index(readDefinitions(resources));
            holder.oalgocraft$setBeeDefinitions(definitions);
            LOGGER.debug("[oalgocraft] {} Productive Bees definitions ready for recipe conditions", definitions.size());
        }
    }

    private static Object listener() {
        try {
            return Class.forName(LISTENER).getField("INSTANCE").get(null);
        } catch (ClassNotFoundException absent) {
            return null;
        } catch (ReflectiveOperationException e) {
            LOGGER.error("[oalgocraft] {} changed: bee recipes may be missing", LISTENER, e);
            return null;
        }
    }

    private static Map<Identifier, JsonObject> readDefinitions(ResourceManager resources) {
        Map<Identifier, JsonObject> definitions = new HashMap<>();
        for (Map.Entry<Identifier, Resource> entry : BEE_FILES.listMatchingResources(resources).entrySet()) {
            try (Reader reader = entry.getValue().openAsReader()) {
                JsonElement json = StrictJsonParser.parse(reader);
                definitions.put(BEE_FILES.fileToId(entry.getKey()), json.getAsJsonObject());
            } catch (IOException | RuntimeException e) {
                LOGGER.warn("[oalgocraft] Unreadable bee definition {}", entry.getKey(), e);
            }
        }
        return definitions;
    }

    /** Same keys as {@code BeeReloadListener.prepare}: the full id, and the id without the folders bees are sorted in. */
    static Map<String, JsonObject> index(Map<Identifier, JsonObject> definitions) {
        Map<String, JsonObject> indexed = new HashMap<>();
        definitions.forEach((id, json) -> {
            String path = id.getPath();
            indexed.put(id.toString(), json);
            indexed.put(id.getNamespace() + ":" + path.substring(path.lastIndexOf('/') + 1), json);
        });
        return indexed;
    }
}
