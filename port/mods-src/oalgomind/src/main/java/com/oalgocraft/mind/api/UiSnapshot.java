package com.oalgocraft.mind.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;

/**
 * Structured representation of the currently open Minecraft/modded Screen and container menu.
 */
public record UiSnapshot(
        boolean open,
        String screenClass,
        String title,
        int screenWidth,
        int screenHeight,
        boolean isContainer,
        int containerId,
        String menuClass,
        int guiLeft,
        int guiTop,
        int imageWidth,
        int imageHeight,
        JsonObject carriedItem,
        List<JsonObject> widgets,
        List<JsonObject> slots,
        JsonObject modExtras
) {
    public static UiSnapshot closed() {
        return new UiSnapshot(false, "", "", 0, 0, false, -1, "", 0, 0, 0, 0,
                new JsonObject(), List.of(), List.of(), new JsonObject());
    }

    public JsonObject toJson() {
        JsonObject o = new JsonObject();
        o.addProperty("open", open);
        o.addProperty("screenClass", screenClass != null ? screenClass : "");
        o.addProperty("title", title != null ? title : "");
        o.addProperty("screenWidth", screenWidth);
        o.addProperty("screenHeight", screenHeight);
        o.addProperty("isContainer", isContainer);
        o.addProperty("containerId", containerId);
        o.addProperty("menuClass", menuClass != null ? menuClass : "");
        o.addProperty("guiLeft", guiLeft);
        o.addProperty("guiTop", guiTop);
        o.addProperty("imageWidth", imageWidth);
        o.addProperty("imageHeight", imageHeight);
        o.add("carriedItem", carriedItem != null ? carriedItem.deepCopy() : new JsonObject());

        JsonArray wArr = new JsonArray();
        if (widgets != null) {
            for (JsonObject w : widgets) wArr.add(w);
        }
        o.add("widgets", wArr);

        JsonArray sArr = new JsonArray();
        if (slots != null) {
            for (JsonObject s : slots) sArr.add(s);
        }
        o.add("slots", sArr);

        o.add("modExtras", modExtras != null ? modExtras.deepCopy() : new JsonObject());
        return o;
    }
}
