package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.client.settings.KeyConflictContext;

/**
 * Client-only keybindings for OalgoMind AI Companions.
 * <p>
 * Default keys deliberately avoid modpack conflicts:
 * {@code H} opens the Companion Hub and {@code F9} acts as fallback Push-to-Talk STT trigger.
 * Never binds {@code V} (Simple Voice Chat), {@code J} (Nourished), {@code K} (Skills), or
 * {@code F8} (Bliss shader toggle).
 */
public final class CompanionKeybinds {
    public static final int DEFAULT_HUB_KEY = InputConstants.KEY_H;
    public static final int DEFAULT_PTT_KEY = InputConstants.KEY_F9;

    public static final KeyMapping.Category CATEGORY = new KeyMapping.Category(
            Identifier.fromNamespaceAndPath("oalgomind", "companions")
    );

    public static final KeyMapping KEY_OPEN_HUB = new KeyMapping(
            "key.oalgomind.companion_hub",
            KeyConflictContext.IN_GAME,
            InputConstants.Type.KEYBOARD,
            DEFAULT_HUB_KEY,
            CATEGORY
    );

    public static final KeyMapping KEY_VOICE_PTT = new KeyMapping(
            "key.oalgomind.voice_ptt",
            KeyConflictContext.IN_GAME,
            InputConstants.Type.KEYBOARD,
            DEFAULT_PTT_KEY,
            CATEGORY
    );

    /** Pure-Java Push-to-Talk state transition result for deterministic zero-GC tick handling. */
    public enum PttEdge {
        NONE,
        START,
        STOP
    }

    private static boolean pttWasDown = false;

    private CompanionKeybinds() {
    }

    public static void register(RegisterKeyMappingsEvent event) {
        if (event == null) {
            return;
        }
        event.registerCategory(CATEGORY);
        event.register(KEY_OPEN_HUB);
        event.register(KEY_VOICE_PTT);
    }

    public static void onClientTick(Minecraft mc) {
        if (mc == null) {
            return;
        }
        boolean screenOpen = mc.gui != null && mc.gui.screen() != null;
        while (KEY_OPEN_HUB.consumeClick()) {
            if (mc.player != null && mc.gui != null && !screenOpen) {
                CompanionClientBridge.requestRosterRefresh();
                mc.gui.setScreen(new CompanionHubScreen());
                screenOpen = true;
            }
        }

        boolean inGame = mc.player != null && mc.level != null;
        boolean keyDown = inGame && KEY_VOICE_PTT.isDown();
        PttEdge edge = evaluatePttTransition(pttWasDown, inGame, screenOpen, keyDown);
        if (edge != PttEdge.NONE) {
            boolean nextDown = (edge == PttEdge.START);
            pttWasDown = nextDown;
            CompanionClientBridge.setPttActive(nextDown);
            JsonObject payload = new JsonObject();
            payload.addProperty("state", nextDown ? "start" : "stop");
            payload.addProperty("active", nextDown);
            payload.addProperty("key", KEY_VOICE_PTT.getTranslatedKeyMessage().getString());
            payload.addProperty("playerName", mc.player != null ? mc.player.getName().getString() : "");
            payload.addProperty("timestampMs", System.currentTimeMillis());
            CompanionClientBridge.publishLocalEvent("companion.voice_ptt", payload);
        }
    }

    /**
     * Pure-Java Push-to-Talk state machine: starts PTT only in-game without an open screen, and
     * cleanly releases PTT if the key is released, a GUI screen opens, or the player leaves world.
     */
    public static PttEdge evaluatePttTransition(
            boolean wasDown,
            boolean inGame,
            boolean screenOpen,
            boolean keyDown
    ) {
        boolean nextDown = inGame && !screenOpen && keyDown;
        if (nextDown == wasDown) {
            return PttEdge.NONE;
        }
        return nextDown ? PttEdge.START : PttEdge.STOP;
    }

    /**
     * Pure-Java guardrail verifying that a default keycode does not collide with reserved modpack
     * bindings ({@code V} Simple Voice Chat, {@code J} Nourished, {@code K} Skills, {@code F8} Bliss).
     */
    public static boolean isReservedModpackKey(int keyCode) {
        return keyCode == InputConstants.KEY_V
                || keyCode == InputConstants.KEY_J
                || keyCode == InputConstants.KEY_K
                || keyCode == InputConstants.KEY_F8;
    }

    public static void resetState() {
        if (pttWasDown) {
            pttWasDown = false;
            CompanionClientBridge.setPttActive(false);
        }
    }
}
