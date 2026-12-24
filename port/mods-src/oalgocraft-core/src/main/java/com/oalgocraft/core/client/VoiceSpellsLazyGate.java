package com.oalgocraft.core.client;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;

/**
 * Reflection-cached gating helper for VoiceSpells ({@code incantation}) lazy Vosk model loading.
 *
 * <p>VoiceSpells normally preloads {@code vosk-model-small-en-us-0.15} eagerly during
 * {@code FMLClientSetupEvent} and immediately starts mic capture + Vosk loading on world join even
 * when {@code gatingMode} is {@code HOLD_ITEM}, {@code HOLD_KEY}, or {@code HOLD_KEY_AND_ITEM} and
 * the player is neither holding a spell focus nor pressing push-to-talk (~508 MB native private
 * commit + ~125 MB RSS + ~152k Java Strings + ~0.7 s boot).
 *
 * <p>With eager preload skipped and {@code VoiceController.captureAllowedNow()} gated here,
 * VoiceSpells loads Vosk transparently on first actual voice-casting use (holding a spell focus,
 * pressing push-to-talk, switching to {@code ALWAYS_ON}, or opening a VoiceSpells diagnostic screen).
 * Any reflection mismatch fails open ({@code true}) so mod updates never break voice casting.
 */
public final class VoiceSpellsLazyGate {
    private static volatile boolean initialized;
    private static volatile boolean reflectionOk;
    private static MethodHandle diagnosticOverrideGetter;
    private static MethodHandle sessionGetter;
    private static MethodHandle holdingFocusGetter;
    private static MethodHandle gatingModeGetter;
    private static MethodHandle pushToTalkDownHandle;

    private VoiceSpellsLazyGate() {
    }

    public static boolean shouldAllowCaptureNow() {
        if (!ensureReflection()) {
            return true;
        }
        try {
            if ((boolean) diagnosticOverrideGetter.invokeExact()) {
                return true;
            }
            Object gatingMode = gatingModeGetter.invokeExact();
            String modeName = gatingMode instanceof Enum<?> e ? e.name() : null;
            if (modeName == null || "ALWAYS_ON".equals(modeName)) {
                return true;
            }
            return switch (modeName) {
                case "HOLD_ITEM", "HOLD_KEY_AND_ITEM" -> (boolean) holdingFocusGetter.invokeExact();
                case "HOLD_KEY" -> sessionGetter.invokeExact() != null || (boolean) pushToTalkDownHandle.invokeExact();
                default -> true;
            };
        } catch (Throwable ignored) {
            return true;
        }
    }

    static boolean shouldAllowCapture(
            boolean diagnosticOverride,
            boolean sessionLoaded,
            String gatingModeName,
            boolean holdingFocus,
            boolean pushToTalkDown
    ) {
        if (diagnosticOverride) {
            return true;
        }
        if (gatingModeName == null || "ALWAYS_ON".equals(gatingModeName)) {
            return true;
        }
        return switch (gatingModeName) {
            case "HOLD_ITEM", "HOLD_KEY_AND_ITEM" -> holdingFocus;
            case "HOLD_KEY" -> sessionLoaded || pushToTalkDown;
            default -> true;
        };
    }

    private static boolean ensureReflection() {
        if (initialized) {
            return reflectionOk;
        }
        synchronized (VoiceSpellsLazyGate.class) {
            if (initialized) {
                return reflectionOk;
            }
            try {
                Class<?> controllerCls = Class.forName("com.niko.voicespells.client.VoiceController");
                Class<?> configCls = Class.forName("com.niko.voicespells.VoiceSpellsConfig");
                Class<?> clientEventsCls = Class.forName("com.niko.voicespells.client.ClientEvents");

                MethodHandles.Lookup lookup = MethodHandles.lookup();
                Field diag = controllerCls.getDeclaredField("diagnosticCaptureOverride");
                diag.setAccessible(true);
                Field sess = controllerCls.getDeclaredField("session");
                sess.setAccessible(true);
                Field focus = controllerCls.getDeclaredField("holdingFocus");
                focus.setAccessible(true);
                Field mode = configCls.getDeclaredField("cGatingMode");
                mode.setAccessible(true);
                Method ptt = clientEventsCls.getMethod("isPushToTalkDown");

                MethodType bool0 = MethodType.methodType(boolean.class);
                MethodType obj0 = MethodType.methodType(Object.class);
                diagnosticOverrideGetter = lookup.unreflectGetter(diag).asType(bool0);
                sessionGetter = lookup.unreflectGetter(sess).asType(obj0);
                holdingFocusGetter = lookup.unreflectGetter(focus).asType(bool0);
                gatingModeGetter = lookup.unreflectGetter(mode).asType(obj0);
                pushToTalkDownHandle = MethodHandles.publicLookup().unreflect(ptt).asType(bool0);
                reflectionOk = true;
            } catch (Throwable ignored) {
                reflectionOk = false;
            } finally {
                initialized = true;
            }
            return reflectionOk;
        }
    }
}
