#!/usr/bin/env python3
"""
v23 Non-Blocking Async JEI Startup patcher for JEI-Suite-26.4.jar (MC 26.4).

Replaces PR #449's lazy-on-first-inventory-open deferral (which shifted the JEI freeze onto
the first press of `E`) with **truly non-blocking background JEI startup** immediately after
World Join:

1. `StartEventObserver`: starts JEI immediately when `LoggingIn` + `RecipesReceivedEvent` arrive
   (and on `/reload` / `F3+T` restarts), returning in `<1 ms` because `JeiStarter.start()` now
   dispatches heavy work asynchronously. Pressing `E` while JEI is still warming up sees
   `state == JEI_STARTED` and opens the inventory IMMEDIATELY (`<50 ms`, ZERO freeze!).
2. `JeiStarter` + `OalgoJeiAsyncStart`:
   - Runs fast Render-thread preamble (`mc.level != null`, `RegistryUtil.setRegistryAccess`,
     fallback recipes if needed) and spawns daemon thread `JEI-AsyncStart` (priority 4,
     below Render thread so chunk meshing stays silky smooth).
   - `oalgo$runAsyncPrepare` executes ALL pure-CPU JEI startup phases on `JEI-AsyncStart`
     (Configuring JEI, Subtypes, Ingredients, Categories, Vanilla Extensions, Catalysts,
     Advanced Plugins, Recipes, RecipeTransfer, GuiScreenHelper, `JeiGuiStarter.start`
     ingredient list + Lucene search filter, `new JeiRuntime(...)`), collecting stop callbacks
     into a thread-private `ArrayList`.
   - When ready, dispatches `oalgo$commitOnMain` onto the Render thread via `Minecraft.execute()`,
     guarded by an `AtomicLong oalgo$generation` token (so disconnect or `/reload` mid-load
     cleanly discards stale results with zero leak).
   - `oalgo$commitOnMain` commits stop callbacks, registers NeoForge GUI event listeners,
     runs `Sending Runtime` (`onRuntimeAvailable`), sets `Internal.setRuntime(runtime)`, and
     marks `running = true`.
3. `NeoForgeGuiPlugin`:
   - When `registerRuntime` runs on `JEI-AsyncStart` (`!Minecraft.getInstance().isSameThread()`),
     stashes `JeiEventHandlers` in `oalgo$pendingHandlers` instead of mutating `NeoForge.EVENT_BUS`
     off-thread.
   - `oalgo$commitPendingEvents()` runs on the Render thread during commit, registers the
     NeoForge GUI event listeners, and if the player ALREADY has a screen/inventory open, calls
     `handlers.guiEventHandler().onGuiInit(currentScreen)` so the JEI overlay pops in seamlessly!

Preserves `patch_swarm_v21_jei_speed_memory_26_4.py` (`--check` UP_TO_DATE) and all JER/JEED patches.
Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tools

TARGET_JAR = "JEI-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchJeiAsyncStart {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String OBSERVER_CLASS = "mezz/jei/neoforge/startup/StartEventObserver.class";
    private static final String STARTER_CLASS = "mezz/jei/library/startup/JeiStarter.class";
    private static final String GUI_PLUGIN_CLASS = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin.class";
    private static final String ERROR_UTIL_CLASS = "mezz/jei/common/util/ErrorUtil.class";
    private static final String PLUGIN_CALLER_CLASS = "mezz/jei/library/load/PluginCaller.class";
    private static final String HELPER_CLASS = "mezz/jei/library/startup/OalgoJeiAsyncStart.class";

    private static final String OBSERVER = "mezz/jei/neoforge/startup/StartEventObserver";
    private static final String STATE = "mezz/jei/neoforge/startup/StartEventObserver$State";
    private static final String STATE_DESC = "L" + STATE + ";";
    private static final String STARTER = "mezz/jei/library/startup/JeiStarter";
    private static final String GUI_PLUGIN = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin";
    private static final String HELPER = "mezz/jei/library/startup/OalgoJeiAsyncStart";

    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String CONTEXT_MAP = "net/minecraft/util/context/ContextMap";
    private static final String GUI = "net/minecraft/client/gui/Gui";
    private static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    private static final String CONTAINER_SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String SCREEN_INIT_PRE = "net/neoforged/neoforge/client/event/ScreenEvent$Init$Pre";
    private static final String JEI_RUNTIME = "mezz/jei/library/runtime/JeiRuntime";
    private static final String I_JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    private static final String LOGGED_TIMER = "mezz/jei/common/util/LoggedTimer";
    private static final String STOP_CB = "mezz/jei/library/startup/IStopCallback";
    private static final String INTERNAL = "mezz/jei/common/Internal";
    private static final String PLUGIN_CALLER = "mezz/jei/library/load/PluginCaller";
    private static final String I_MOD_PLUGIN = "mezz/jei/api/IModPlugin";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String CONSUMER = "java/util/function/Consumer";
    private static final String COMP_FUTURE = "java/util/concurrent/CompletableFuture";
    private static final String REG_UTIL = "mezz/jei/common/util/RegistryUtil";
    private static final String SLOT_CTX = "net/minecraft/world/item/crafting/display/SlotDisplayContext";
    private static final String VANILLA_LOADER = "mezz/jei/common/recipes/VanillaClientRecipeLoader";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String EVENT_HANDLERS = "mezz/jei/gui/startup/JeiEventHandlers";
    private static final String GUI_EVENT_HANDLER = "mezz/jei/gui/events/GuiEventHandler";
    private static final String RES_RELOAD = "mezz/jei/gui/startup/ResourceReloadHandler";
    private static final String RUNTIME_SUBS = "mezz/jei/neoforge/events/RuntimeEventSubscriptions";
    private static final String EVENT_REG = "mezz/jei/neoforge/startup/EventRegistration";
    private static final String RUNTIME_REG = "mezz/jei/api/registration/IRuntimeRegistration";
    private static final String GUI_STARTER = "mezz/jei/gui/startup/JeiGuiStarter";
    private static final String SORT_CFG = "mezz/jei/gui/config/JeiGuiSortingConfigData";
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String ATOMIC_LONG = "java/util/concurrent/atomic/AtomicLong";
    private static final String LIST = "java/util/List";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String ITER = "java/util/Iterator";
    private static final String COLL = "java/util/Collection";
    private static final String THREAD = "java/lang/Thread";
    private static final String OBJ = "java/lang/Object";
    private static final String THROWABLE = "java/lang/Throwable";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    // 1. Restore StartEventObserver to immediate non-blocking transitionState(JEI_STARTED)
    private static byte[] patchStartEventObserver(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode startIfReady = findMethod(cn, "startIfReady", "()V");
        MethodNode restart = findMethod(cn, "restart", "()V");
        MethodNode clearEvents = findMethod(cn, "clearObservedStartEvents", "()V");
        MethodNode onScreenInit = null;
        for (MethodNode mn : cn.methods) {
            if (mn.desc.equals("(L" + SCREEN_INIT_PRE + ";)V")) {
                onScreenInit = mn;
                break;
            }
        }
        if (startIfReady == null || restart == null || clearEvents == null || onScreenInit == null) {
            throw new IllegalStateException("Missing expected StartEventObserver methods");
        }

        boolean hasDeferred = hasField(cn, "oalgo$deferredStart");
        if (!hasDeferred) {
            return null; // Already immediate (vanilla or already restored)
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: StartEventObserver still has lazy-on-E oalgo$deferredStart");
        }

        cn.fields.removeIf(fn -> fn.name.equals("oalgo$deferredStart"));

        // clearObservedStartEvents()
        {
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OBSERVER, "observedLogin", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OBSERVER, "observedRecipeSync", "Z"));
            il.add(new InsnNode(Opcodes.RETURN));
            clearEvents.instructions = il;
            clearEvents.tryCatchBlocks = new ArrayList<>();
            clearEvents.localVariables = null;
        }

        // startIfReady(): immediately call transitionState(JEI_STARTED) -> async start in <1ms
        {
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lGo = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSERVER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSERVER, "observedLogin", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "shouldWaitForRecipes", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lGo));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSERVER, "observedRecipeSync", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(lGo);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OBSERVER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OBSERVER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            startIfReady.instructions = il;
            startIfReady.tryCatchBlocks = new ArrayList<>();
            startIfReady.localVariables = null;
        }

        // restart(): stop + immediately launch new async start
        {
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSERVER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{OBSERVER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            restart.instructions = il;
            restart.tryCatchBlocks = new ArrayList<>();
            restart.localVariables = null;
        }

        // onScreenInit: original fallback only (state is already JEI_STARTED after login -> returns in 0.001ms!)
        {
            InsnList il = new InsnList();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OBSERVER, "state", STATE_DESC));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCREEN_INIT_PRE, "getScreen", "()L" + SCREEN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCREEN, "getMinecraft", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_SCREEN));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OBSERVER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("A Screen is opening but JEI hasn't started yet.\nNormally, JEI is started after these events have fired: {}.\nSomething has caused one or more of these events to fail, so JEI is starting very late.\nMissing events: {}"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "getRequiredStartEventsString", "()Ljava/lang/String;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "getMissingStartEventsString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "LISTENING", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, "JEI_STARTED", STATE_DESC));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVER, "transitionState", "(" + STATE_DESC + ")V", false));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OBSERVER, SCREEN_INIT_PRE}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            onScreenInit.instructions = il;
            onScreenInit.tryCatchBlocks = new ArrayList<>();
            onScreenInit.localVariables = null;
        }

        return writeAndVerify(cn);
    }

    // 2. Patch NeoForgeGuiPlugin to defer EventRegistration.registerEvents to Render thread + attach to open screen
    private static byte[] patchNeoForgeGuiPlugin(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        if (findMethod(cn, "oalgo$commitPendingEvents", "()V") != null) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: NeoForgeGuiPlugin async event commit");
        }

        MethodNode init = findMethod(cn, "<init>", "()V");
        MethodNode regRuntime = findMethod(cn, "registerRuntime", "(L" + RUNTIME_REG + ";)V");
        MethodNode unavail = findMethod(cn, "onRuntimeUnavailable", "()V");
        if (init == null || regRuntime == null || unavail == null) {
            throw new IllegalStateException("Missing expected NeoForgeGuiPlugin methods");
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$INSTANCE", "L" + GUI_PLUGIN + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE,
                "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";", null, null));

        // In <init>: record oalgo$INSTANCE = this before RETURN
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                InsnList setInst = new InsnList();
                setInst.add(new VarInsnNode(Opcodes.ALOAD, 0));
                setInst.add(new FieldInsnNode(Opcodes.PUTSTATIC, GUI_PLUGIN, "oalgo$INSTANCE", "L" + GUI_PLUGIN + ";"));
                init.instructions.insertBefore(insn, setInst);
                break;
            }
        }

        // Rewrite registerRuntime(IRuntimeRegistration)
        {
            InsnList il = new InsnList();
            LabelNode lEnabled = new LabelNode();
            LabelNode lSubsOk = new LabelNode();
            LabelNode lOnMain = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_PLUGIN, "isJeiGuiEnabled", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEnabled));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lEnabled);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GUI_PLUGIN, RUNTIME_REG}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "runtimeSubscriptions", "L" + RUNTIME_SUBS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RUNTIME_SUBS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lSubsOk));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PLUGIN, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("JEI GUI is already running."));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "runtimeSubscriptions", "L" + RUNTIME_SUBS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RUNTIME_SUBS, "clear", "()V", false));

            il.add(lSubsOk);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GUI_PLUGIN, RUNTIME_REG}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "sortingConfigData", "L" + SORT_CFG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_STARTER, "start",
                    "(L" + RUNTIME_REG + ";L" + SORT_CFG + ";)L" + EVENT_HANDLERS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // If off Render thread, stash pending handlers for Render-thread commit
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "isSameThread", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lOnMain));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lOnMain);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{GUI_PLUGIN, RUNTIME_REG, EVENT_HANDLERS}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLERS, "resourceReloadHandler", "()L" + RES_RELOAD + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, GUI_PLUGIN, "resourceReloadHandler", "L" + RES_RELOAD + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "runtimeSubscriptions", "L" + RUNTIME_SUBS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EVENT_REG, "registerEvents",
                    "(L" + RUNTIME_SUBS + ";L" + EVENT_HANDLERS + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            regRuntime.instructions = il;
            regRuntime.tryCatchBlocks = new ArrayList<>();
            regRuntime.localVariables = null;
        }

        // In onRuntimeUnavailable(): also clear oalgo$pendingHandlers = null
        {
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new InsnNode(Opcodes.ACONST_NULL));
            pre.add(new FieldInsnNode(Opcodes.PUTFIELD, GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            unavail.instructions.insert(pre);
        }

        // public static void oalgo$discardPendingEvents()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$discardPendingEvents", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PLUGIN, "oalgo$INSTANCE", "L" + GUI_PLUGIN + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{GUI_PLUGIN}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static void oalgo$commitPendingEvents()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$commitPendingEvents", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, GUI_PLUGIN, "oalgo$INSTANCE", "L" + GUI_PLUGIN + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLERS, "resourceReloadHandler", "()L" + RES_RELOAD + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, GUI_PLUGIN, "resourceReloadHandler", "L" + RES_RELOAD + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, GUI_PLUGIN, "runtimeSubscriptions", "L" + RUNTIME_SUBS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EVENT_REG, "registerEvents",
                    "(L" + RUNTIME_SUBS + ";L" + EVENT_HANDLERS + ";)V", false));

            // If player already has a screen open, attach JEI overlay immediately!
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "screen", "()L" + SCREEN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT_HANDLERS, "guiEventHandler", "()L" + GUI_EVENT_HANDLER + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_EVENT_HANDLER, "onGuiInit", "(L" + SCREEN + ";)V", false));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{GUI_PLUGIN}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    // 3. Build OalgoJeiAsyncStart helper Runnable (mode 0 = worker thread, mode 1 = Render-thread commit)
    private static byte[] buildHelperClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = OBJ;
        cn.interfaces = List.of("java/lang/Runnable");

        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "ACTIVE_THREAD", "L" + THREAD + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "mode", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "starter", "L" + STARTER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "gen", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "mc", "L" + MC + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "level", "L" + CLIENT_LEVEL + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "reg", "L" + REG_ACCESS + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "ctx", "L" + CONTEXT_MAP + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "result", "[L" + OBJ + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "pluginConsumer", "L" + CONSUMER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "plugin", "L" + I_MOD_PLUGIN + ";", null, null));

        // Mode 0 ctor: (JeiStarter, long, Minecraft, ClientLevel, RegistryAccess, ContextMap)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "<init>",
                    "(L" + STARTER + ";JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "gen", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "reg", "L" + REG_ACCESS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "ctx", "L" + CONTEXT_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "result", "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "pluginConsumer", "L" + CONSUMER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "plugin", "L" + I_MOD_PLUGIN + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Mode 1 ctor: (JeiStarter, long, Minecraft, Object[])V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>",
                    "(L" + STARTER + ";JL" + MC + ";[L" + OBJ + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "gen", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "reg", "L" + REG_ACCESS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "ctx", "L" + CONTEXT_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "result", "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "pluginConsumer", "L" + CONSUMER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "plugin", "L" + I_MOD_PLUGIN + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // Mode 2 ctor: (Consumer, IModPlugin)V
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>",
                    "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OBJ, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mode", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "gen", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "reg", "L" + REG_ACCESS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "ctx", "L" + CONTEXT_MAP + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "result", "[L" + OBJ + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "pluginConsumer", "L" + CONSUMER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER, "plugin", "L" + I_MOD_PLUGIN + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static void invokePlugin(Consumer, IModPlugin)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "invokePlugin",
                    "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", null, null);
            InsnList il = m.instructions;
            LabelNode lDirect = new LabelNode();
            LabelNode lRunAsync = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatchIse = new LabelNode();

            // Fast path when not on JEI-AsyncStart
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ACTIVE_THREAD", "L" + THREAD + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lDirect));

            // Always run jeed on Render thread (Font/StringSplitter triggers lazy glyph copyBufferToTexture)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, I_MOD_PLUGIN, "getPluginUid", "()L" + IDENTIFIER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRunAsync));
            il.add(new LdcInsnNode("jeed"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENTIFIER, "getNamespace", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRunAsync));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "submit", "(Ljava/lang/Runnable;)L" + COMP_FUTURE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMP_FUTURE, "join", "()L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            // Try on JEI-AsyncStart; on IllegalStateException (e.g. GPU/RenderSystem check), retry once on Render thread
            il.add(lRunAsync);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{CONSUMER, I_MOD_PLUGIN, IDENTIFIER}, 0, new Object[0]));
            il.add(lTryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(L" + OBJ + ";)V", true));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatchIse);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{CONSUMER, I_MOD_PLUGIN, IDENTIFIER}, 1, new Object[]{"java/lang/IllegalStateException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "submit", "(Ljava/lang/Runnable;)L" + COMP_FUTURE + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMP_FUTURE, "join", "()L" + OBJ + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lDirect);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{CONSUMER, I_MOD_PLUGIN}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(L" + OBJ + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            m.tryCatchBlocks = new ArrayList<>();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatchIse, "java/lang/IllegalStateException"));
            cn.methods.add(m);
        }

        // public static void launch(JeiStarter, long, Minecraft, ClientLevel, RegistryAccess, ContextMap)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "launch",
                    "(L" + STARTER + ";JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)V", null, null);
            InsnList il = m.instructions;
            il.add(new TypeInsnNode(Opcodes.NEW, THREAD));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>",
                    "(L" + STARTER + ";JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)V", false));
            il.add(new LdcInsnNode("JEI-AsyncStart"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, THREAD, "<init>", "(Ljava/lang/Runnable;Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "setDaemon", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_4)); // priority 4 (< NORM_PRIORITY 5)
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "setPriority", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, THREAD, "start", "()V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public void run()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "run", "()V", null, null);
            InsnList il = m.instructions;
            LabelNode lMode1 = new LabelNode();
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mode", "I"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lMode1));

            // Mode 0: background thread
            il.add(lTryStart);
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ACTIVE_THREAD", "L" + THREAD + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "reg", "L" + REG_ACCESS + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "ctx", "L" + CONTEXT_MAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STARTER, "oalgo$runAsyncPrepare",
                    "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)[L" + OBJ + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ACTIVE_THREAD", "L" + THREAD + ";"));

            // Dispatch Mode 1 commit onto Render thread
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "gen", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>",
                    "(L" + STARTER + ";JL" + MC + ";[L" + OBJ + ";)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(lTryEnd);
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 1, new Object[]{THROWABLE}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HELPER, "ACTIVE_THREAD", "L" + THREAD + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STARTER, "oalgo$onAsyncError", "(L" + THROWABLE + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Mode 1 / Mode 2: Render-thread commit or single-plugin dispatch
            LabelNode lMode2 = new LabelNode();
            il.add(lMode1);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mode", "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMode2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "starter", "L" + STARTER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "gen", "J"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "mc", "L" + MC + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "result", "[L" + OBJ + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STARTER, "oalgo$commitOnMain",
                    "(JL" + MC + ";[L" + OBJ + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Mode 2: Run single GPU/Font-sensitive plugin on Render thread
            il.add(lMode2);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{HELPER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "pluginConsumer", "L" + CONSUMER + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER, "plugin", "L" + I_MOD_PLUGIN + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(L" + OBJ + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            m.tryCatchBlocks = new ArrayList<>();
            m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, THROWABLE));
            cn.methods.add(m);
        }

        return writeAndVerify(cn);
    }

    // 4. Patch JeiStarter: split start() into async prepare + Render-thread commit
    private static byte[] patchJeiStarter(byte[] raw, boolean hasHelperEntry, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode init = findMethod(cn, "<init>", "(Lmezz/jei/library/startup/StartData;)V");
        MethodNode start = findMethod(cn, "start", "()V");
        MethodNode stop = findMethod(cn, "stop", "()V");
        if (init == null || start == null || stop == null) {
            throw new IllegalStateException("Missing expected JeiStarter methods");
        }

        boolean alreadyPatched = hasField(cn, "oalgo$generation")
                && findMethod(cn, "oalgo$commitOnMain", "(JL" + MC + ";[L" + OBJ + ";)V") != null;
        if (alreadyPatched) {
            MethodNode commit = findMethod(cn, "oalgo$commitOnMain", "(JL" + MC + ";[L" + OBJ + ";)V");
            AbstractInsnNode commitEventsInsn = null;
            AbstractInsnNode setRuntimeInsn = null;
            AbstractInsnNode putRunningInsn = null;
            int idx = 0, commitEventsIdx = -1, setRuntimeIdx = -1, putRunningIdx = -1;
            for (AbstractInsnNode insn = commit.instructions.getFirst(); insn != null; insn = insn.getNext(), idx++) {
                if (commitEventsInsn == null && insn instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESTATIC
                        && min.owner.equals(GUI_PLUGIN)
                        && min.name.equals("oalgo$commitPendingEvents")
                        && min.desc.equals("()V")) {
                    commitEventsInsn = min;
                    commitEventsIdx = idx;
                }
                if (setRuntimeInsn == null && insn instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKESTATIC
                        && min.owner.equals(INTERNAL)
                        && min.name.equals("setRuntime")) {
                    setRuntimeInsn = min;
                    setRuntimeIdx = idx;
                }
                if (putRunningInsn == null && insn instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.PUTFIELD
                        && fin.owner.equals(STARTER)
                        && fin.name.equals("running")
                        && fin.desc.equals("Z")) {
                    putRunningInsn = fin;
                    putRunningIdx = idx;
                }
            }
            if (commitEventsInsn == null || setRuntimeInsn == null || putRunningInsn == null) {
                throw new IllegalStateException("Missing expected instructions in JeiStarter.oalgo$commitOnMain");
            }
            if (commitEventsIdx > setRuntimeIdx && commitEventsIdx > putRunningIdx) {
                return null;
            }
            if (checkOnly) {
                throw new IllegalStateException("UNPATCHED: JeiStarter.oalgo$commitOnMain calls oalgo$commitPendingEvents before setRuntime/running");
            }
            commit.instructions.remove(commitEventsInsn);
            commit.instructions.insert(putRunningInsn, commitEventsInsn);
            return writeAndVerify(cn);
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: JeiStarter async startup");
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "oalgo$generation", "L" + ATOMIC_LONG + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE,
                "oalgo$asyncActive", "Z", null, null));

        // Initialize oalgo$generation in <init> right after super.<init>()
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESPECIAL
                    && min.owner.equals(OBJ) && min.name.equals("<init>")) {
                InsnList genInit = new InsnList();
                genInit.add(new VarInsnNode(Opcodes.ALOAD, 0));
                genInit.add(new TypeInsnNode(Opcodes.NEW, ATOMIC_LONG));
                genInit.add(new InsnNode(Opcodes.DUP));
                genInit.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ATOMIC_LONG, "<init>", "()V", false));
                genInit.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "oalgo$generation", "L" + ATOMIC_LONG + ";"));
                init.instructions.insert(insn, genInit);
                break;
            }
        }

        // Find anchors in original start():
        //   anchorStart = NEW LoggedTimer (just before "Starting JEI")
        //   anchorSend  = LDC "Sending Runtime"
        //   anchorAfterSend = INVOKESTATIC Internal.setRuntime (just after Sending Runtime callOnPlugins)
        AbstractInsnNode anchorStart = null;
        AbstractInsnNode anchorSend = null;
        AbstractInsnNode anchorSetRuntime = null;
        for (AbstractInsnNode insn = start.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (anchorStart == null && insn instanceof TypeInsnNode tin
                    && tin.getOpcode() == Opcodes.NEW && tin.desc.equals(LOGGED_TIMER)) {
                anchorStart = tin;
            }
            if (anchorSend == null && insn instanceof LdcInsnNode ldc && "Sending Runtime".equals(ldc.cst)) {
                anchorSend = ldc;
            }
            if (anchorSetRuntime == null && insn instanceof MethodInsnNode min
                    && min.owner.equals(INTERNAL) && min.name.equals("setRuntime")) {
                anchorSetRuntime = min;
            }
        }
        if (anchorStart == null || anchorSend == null || anchorSetRuntime == null) {
            throw new IllegalStateException("Missing anchors in JeiStarter.start()");
        }

        // Capture the invokedynamic node used for "Sending Runtime" (right before PluginCaller.callOnPlugins)
        InvokeDynamicInsnNode sendRuntimeIndy = null;
        for (AbstractInsnNode p = anchorSend; p != null && p != anchorSetRuntime; p = p.getNext()) {
            if (p instanceof InvokeDynamicInsnNode idy) {
                sendRuntimeIndy = idy;
                break;
            }
        }
        if (sendRuntimeIndy == null) {
            throw new IllegalStateException("Missing Sending Runtime InvokeDynamic in JeiStarter.start()");
        }

        // Build oalgo$runAsyncPrepare(Minecraft, ClientLevel, RegistryAccess, ContextMap) -> Object[3] {runtime, localStops, timer}
        // Locals 0..22 match original start() 100%; slot 23 = localStops (ArrayList)
        {
            MethodNode prep = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$runAsyncPrepare",
                    "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)[L" + OBJ + ";", null, null);
            InsnList il = prep.instructions;
            // Create localStops at slot 23
            il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 23));

            Map<LabelNode, LabelNode> labelMap = new HashMap<>();
            for (AbstractInsnNode p = anchorStart; p != null && p != anchorSend; p = p.getNext()) {
                if (p instanceof LabelNode ln) {
                    labelMap.put(ln, new LabelNode());
                }
            }
            for (AbstractInsnNode p = anchorStart; p != null && p != anchorSend; p = p.getNext()) {
                if (p instanceof LineNumberNode) continue;
                // Replace `aload 0; getfield JeiStarter.stopCallbacks` with `aload 23`
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    AbstractInsnNode nx = p.getNext();
                    while (nx instanceof LineNumberNode) nx = nx.getNext();
                    if (nx instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETFIELD
                            && fin.owner.equals(STARTER) && fin.name.equals("stopCallbacks")) {
                        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
                        p = nx;
                        continue;
                    }
                }
                il.add(p.clone(labelMap));
            }
            // Return new Object[]{ jeiRuntime (slot 22), localStops (slot 23), timer (slot 5) }
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, OBJ));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 22));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 23));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(prep);
        }

        // Build oalgo$onAsyncError(Throwable)
        {
            MethodNode err = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$onAsyncError", "(L" + THROWABLE + ";)V", null, null);
            InsnList il = err.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "oalgo$asyncActive", "Z"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_PLUGIN, "oalgo$discardPendingEvents", "()V", false));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STARTER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("JEI-AsyncStart failed unexpectedly:"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;L" + THROWABLE + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(err);
        }

        // Build oalgo$commitOnMain(long gen, Minecraft mc, Object[] result)
        // Locals: 0=this, 1..2=gen, 3=mc, 4=result, 5=jeiRuntime, 6=localStops, 7=timer, 8=iter
        {
            MethodNode commit = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$commitOnMain",
                    "(JL" + MC + ";[L" + OBJ + ";)V", null, null);
            InsnList il = commit.instructions;
            LabelNode lDiscard = new LabelNode();
            LabelNode lDiscLoop = new LabelNode();
            LabelNode lDiscDone = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_RUNTIME));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LIST));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, LOGGED_TIMER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            // Check generation + running + mc.level != null + mc.player != null
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "oalgo$generation", "L" + ATOMIC_LONG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "get", "()J", false));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDiscard));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "oalgo$asyncActive", "Z"));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "running", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDiscard));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDiscard));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDiscard));

            // Commit stopCallbacks
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "stopCallbacks", "L" + LIST + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "clear", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "stopCallbacks", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "addAll", "(L" + COLL + ";)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            // Sending Runtime (onRuntimeAvailable on Render thread)
            il.add(new LdcInsnNode("Sending Runtime"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "plugins", "L" + LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(sendRuntimeIndy.clone(Collections.emptyMap()));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PLUGIN_CALLER, "callOnPlugins",
                    "(Ljava/lang/String;Ljava/util/List;Ljava/util/function/Consumer;)V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INTERNAL, "setRuntime", "(L" + I_JEI_RUNTIME + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "running", "Z"));

            // Register NeoForge GUI events & attach to any open container screen
            // MUST run AFTER Internal.setRuntime(runtime) and running = true so open screens
            // with Recipe Bookmarks (RecipeBookmarkIcon.<init> -> Internal.getJeiRuntime()) succeed.
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_PLUGIN, "oalgo$commitPendingEvents", "()V", false));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOGGED_TIMER, "stop", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STARTER, "verifyClientRecipes", "(L" + MC + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            // Discard stale async build cleanly
            il.add(lDiscard);
            il.add(new FrameNode(Opcodes.F_FULL, 7,
                    new Object[]{STARTER, Opcodes.LONG, MC, "[Ljava/lang/Object;", JEI_RUNTIME, LIST, LOGGED_TIMER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_PLUGIN, "oalgo$discardPendingEvents", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(lDiscLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 8,
                    new Object[]{STARTER, Opcodes.LONG, MC, "[Ljava/lang/Object;", JEI_RUNTIME, LIST, LOGGED_TIMER, ITER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDiscDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, STOP_CB));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STOP_CB, "onRuntimeStopped", "()V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDiscLoop));
            il.add(lDiscDone);
            il.add(new FrameNode(Opcodes.F_FULL, 8,
                    new Object[]{STARTER, Opcodes.LONG, MC, "[Ljava/lang/Object;", JEI_RUNTIME, LIST, LOGGED_TIMER, ITER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));

            cn.methods.add(commit);
        }

        // Rewrite start(): fast Render-thread preamble + OalgoJeiAsyncStart.launch(...)
        {
            InsnList il = new InsnList();
            LabelNode lNotRunning = new LabelNode();
            LabelNode lHaveLevel = new LabelNode();
            LabelNode lRecipesReady = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "running", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNotRunning)); // wait: if running -> error
            // Actually handle running || oalgo$asyncActive cleanly:
            LabelNode lAlready = new LabelNode();
            il.clear();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "running", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAlready));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "oalgo$asyncActive", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotRunning));

            il.add(lAlready);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{STARTER}, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STARTER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("JEI startup is already running or active."));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "info", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lNotRunning);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{STARTER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveLevel));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, STARTER, "LOGGER", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode("Failed to start JEI, there is no Minecraft client level."));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(Opcodes.RETURN));

            il.add(lHaveLevel);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{STARTER, MC, CLIENT_LEVEL}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "registryAccess", "()L" + REG_ACCESS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_UTIL, "setRegistryAccess", "(L" + REG_ACCESS + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLOT_CTX, "fromLevel", "(Lnet/minecraft/world/level/Level;)L" + CONTEXT_MAP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INTERNAL, "hasClientRecipes", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRecipesReady));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VANILLA_LOADER, "getVanillaRecipes", "(L" + REG_ACCESS + ";)L" + RECIPE_MAP + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "values", "()L" + COLL + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRecipesReady));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INTERNAL, "setClientFallbackRecipes", "(L" + RECIPE_MAP + ";)V", false));

            il.add(lRecipesReady);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{STARTER, MC, CLIENT_LEVEL, REG_ACCESS, CONTEXT_MAP}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "oalgo$generation", "L" + ATOMIC_LONG + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "oalgo$asyncActive", "Z"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "launch",
                    "(L" + STARTER + ";JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONTEXT_MAP + ";)V", false));
            il.add(new InsnNode(Opcodes.RETURN));

            start.instructions = il;
            start.tryCatchBlocks = new ArrayList<>();
            start.localVariables = null;
        }

        // In stop(): prepend generation bump + asyncActive=false + discardPendingEvents
        {
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new FieldInsnNode(Opcodes.GETFIELD, STARTER, "oalgo$generation", "L" + ATOMIC_LONG + ";"));
            pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATOMIC_LONG, "incrementAndGet", "()J", false));
            pre.add(new InsnNode(Opcodes.POP2));
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new InsnNode(Opcodes.ICONST_0));
            pre.add(new FieldInsnNode(Opcodes.PUTFIELD, STARTER, "oalgo$asyncActive", "Z"));
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GUI_PLUGIN, "oalgo$discardPendingEvents", "()V", false));
            stop.instructions.insert(pre);
        }

        return writeAndVerify(cn);
    }

    // 5. Patch ErrorUtil.assertMainThread() to allow active JEI-AsyncStart prepare thread
    private static byte[] patchErrorUtil(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mn = findMethod(cn, "assertMainThread", "()V");
        if (mn == null) {
            throw new IllegalStateException("Missing ErrorUtil.assertMainThread()V");
        }
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.owner.equals(HELPER) && fin.name.equals("ACTIVE_THREAD")) {
                return null;
            }
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: ErrorUtil.assertMainThread JEI-AsyncStart allowlist");
        }

        InsnList pre = new InsnList();
        LabelNode lContinue = new LabelNode();
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, THREAD, "currentThread", "()L" + THREAD + ";", false));
        pre.add(new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "ACTIVE_THREAD", "L" + THREAD + ";"));
        pre.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lContinue));
        pre.add(new InsnNode(Opcodes.RETURN));
        pre.add(lContinue);
        pre.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        mn.instructions.insert(pre);
        return writeAndVerify(cn);
    }

    // 6. Patch PluginCaller.callOnPlugins to route jeed / IllegalStateException plugins via OalgoJeiAsyncStart.invokePlugin
    private static byte[] patchPluginCaller(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode mn = findMethod(cn, "callOnPlugins", "(Ljava/lang/String;Ljava/util/List;Ljava/util/function/Consumer;)V");
        if (mn == null) {
            throw new IllegalStateException("Missing PluginCaller.callOnPlugins");
        }
        if (hasMethodCall(mn, HELPER, "invokePlugin")) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: PluginCaller.callOnPlugins GPU-safe fallback");
        }

        MethodInsnNode target = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEINTERFACE
                    && min.owner.equals(CONSUMER) && min.name.equals("accept")) {
                target = min;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing Consumer.accept in PluginCaller.callOnPlugins");
        }
        mn.instructions.set(target, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "invokePlugin",
                "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V", false));
        return writeAndVerify(cn);
    }

    private static boolean helperHasCurrentVersion(byte[] rawHelper) {
        if (rawHelper == null) return false;
        ClassNode cn = new ClassNode();
        new ClassReader(rawHelper).accept(cn, 0);
        return hasField(cn, "ACTIVE_THREAD") && findMethod(cn, "invokePlugin", "(L" + CONSUMER + ";L" + I_MOD_PLUGIN + ";)V") != null;
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
            if (!entries.containsKey(e.getKey())) {
                entries.put(e.getKey(), e.getValue());
                storedFlags.put(e.getKey(), Boolean.FALSE);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_jei_async_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: PatchJeiAsyncStart <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] rawObs, rawStarter, rawGuiPlugin, rawErrorUtil, rawPluginCaller, rawHelper = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry zeObs = zf.getEntry(OBSERVER_CLASS);
            ZipEntry zeStarter = zf.getEntry(STARTER_CLASS);
            ZipEntry zeGui = zf.getEntry(GUI_PLUGIN_CLASS);
            ZipEntry zeErr = zf.getEntry(ERROR_UTIL_CLASS);
            ZipEntry zeCaller = zf.getEntry(PLUGIN_CALLER_CLASS);
            if (zeObs == null || zeStarter == null || zeGui == null || zeErr == null || zeCaller == null) {
                System.err.println("ERROR: Missing JEI startup classes in " + jarPath);
                System.exit(2);
                return;
            }
            ZipEntry zeHelp = zf.getEntry(HELPER_CLASS);
            if (zeHelp != null) {
                try (InputStream is = zf.getInputStream(zeHelp)) { rawHelper = readAll(is); }
            }
            try (InputStream is = zf.getInputStream(zeObs)) { rawObs = readAll(is); }
            try (InputStream is = zf.getInputStream(zeStarter)) { rawStarter = readAll(is); }
            try (InputStream is = zf.getInputStream(zeGui)) { rawGuiPlugin = readAll(is); }
            try (InputStream is = zf.getInputStream(zeErr)) { rawErrorUtil = readAll(is); }
            try (InputStream is = zf.getInputStream(zeCaller)) { rawPluginCaller = readAll(is); }
        }

        boolean hasCurrentHelper = helperHasCurrentVersion(rawHelper);
        byte[] patchedObs, patchedStarter, patchedGui, patchedErr, patchedCaller;
        try {
            patchedObs = patchStartEventObserver(rawObs, checkOnly);
            patchedGui = patchNeoForgeGuiPlugin(rawGuiPlugin, checkOnly);
            patchedStarter = patchJeiStarter(rawStarter, hasCurrentHelper, checkOnly);
            patchedErr = patchErrorUtil(rawErrorUtil, checkOnly);
            patchedCaller = patchPluginCaller(rawPluginCaller, checkOnly);
            if (checkOnly && !hasCurrentHelper) {
                throw new IllegalStateException("UNPATCHED: OalgoJeiAsyncStart.invokePlugin");
            }
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [jei-async-start]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patchedObs == null && patchedGui == null && patchedStarter == null && patchedErr == null && patchedCaller == null && hasCurrentHelper) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        if (patchedObs != null) replacements.put(OBSERVER_CLASS, patchedObs);
        if (patchedGui != null) replacements.put(GUI_PLUGIN_CLASS, patchedGui);
        if (patchedStarter != null) replacements.put(STARTER_CLASS, patchedStarter);
        if (patchedErr != null) replacements.put(ERROR_UTIL_CLASS, patchedErr);
        if (patchedCaller != null) replacements.put(PLUGIN_CALLER_CLASS, patchedCaller);
        if (!hasCurrentHelper) replacements.put(HELPER_CLASS, buildHelperClass());
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes)");
    }
}
"""


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def self_test(asm_dir: str | None = None) -> int:
    import hashlib
    import zipfile

    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    synth_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class MakeSynthJei {
    private static byte[] makeObs() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "mezz/jei/neoforge/startup/StartEventObserver", null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE, "state", "Lmezz/jei/neoforge/startup/StartEventObserver$State;", null, null).visitEnd();
        for (String n : new String[]{"startIfReady", "restart", "clearObservedStartEvents"}) {
            MethodVisitor m = cw.visitMethod(Opcodes.ACC_PUBLIC, n, "()V", null, null);
            m.visitCode(); m.visitInsn(Opcodes.RETURN); m.visitMaxs(0, 1); m.visitEnd();
        }
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "oalgo$onScreenInitPre", "(Lnet/neoforged/neoforge/client/event/ScreenEvent$Init$Pre;)V", null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(1, 2);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    private static byte[] makeGuiPlugin() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$commitPendingEvents", "()V", null, null);
        mv.visitCode(); mv.visitInsn(Opcodes.RETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    private static byte[] makeErrUtil() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "mezz/jei/common/util/ErrorUtil", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "assertMainThread", "()V", null, null);
        mv.visitCode();
        mv.visitFieldInsn(Opcodes.GETSTATIC, "mezz/jei/library/startup/OalgoJeiAsyncStart", "ACTIVE_THREAD", "Ljava/lang/Thread;");
        mv.visitInsn(Opcodes.POP);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(1, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    private static byte[] makePluginCaller() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "mezz/jei/library/load/PluginCaller", null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "callOnPlugins", "(Ljava/lang/String;Ljava/util/List;Ljava/util/function/Consumer;)V", null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "mezz/jei/library/startup/OalgoJeiAsyncStart", "invokePlugin", "(Ljava/util/function/Consumer;Lmezz/jei/api/IModPlugin;)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(2, 3);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    private static byte[] makeHelper() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, "mezz/jei/library/startup/OalgoJeiAsyncStart", null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "ACTIVE_THREAD", "Ljava/lang/Thread;", null, null).visitEnd();
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "invokePlugin", "(Ljava/util/function/Consumer;Lmezz/jei/api/IModPlugin;)V", null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 2);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    private static byte[] makeOldStarter() {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, "mezz/jei/library/startup/JeiStarter", null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE, "running", "Z", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "oalgo$generation", "Ljava/util/concurrent/atomic/AtomicLong;", null, null).visitEnd();
        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(Lmezz/jei/library/startup/StartData;)V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(1, 2);
        init.visitEnd();
        MethodVisitor st = cw.visitMethod(Opcodes.ACC_PUBLIC, "start", "()V", null, null);
        st.visitCode(); st.visitInsn(Opcodes.RETURN); st.visitMaxs(0, 1); st.visitEnd();
        MethodVisitor sp = cw.visitMethod(Opcodes.ACC_PUBLIC, "stop", "()V", null, null);
        sp.visitCode(); sp.visitInsn(Opcodes.RETURN); sp.visitMaxs(0, 1); sp.visitEnd();
        // Old ordering: oalgo$commitPendingEvents BEFORE setRuntime and running = true
        MethodVisitor cm = cw.visitMethod(Opcodes.ACC_PUBLIC, "oalgo$commitOnMain", "(JLnet/minecraft/client/Minecraft;[Ljava/lang/Object;)V", null, null);
        cm.visitCode();
        cm.visitMethodInsn(Opcodes.INVOKESTATIC, "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin", "oalgo$commitPendingEvents", "()V", false);
        cm.visitInsn(Opcodes.ACONST_NULL);
        cm.visitMethodInsn(Opcodes.INVOKESTATIC, "mezz/jei/common/Internal", "setRuntime", "(Lmezz/jei/api/runtime/IJeiRuntime;)V", false);
        cm.visitVarInsn(Opcodes.ALOAD, 0);
        cm.visitInsn(Opcodes.ICONST_1);
        cm.visitFieldInsn(Opcodes.PUTFIELD, "mezz/jei/library/startup/JeiStarter", "running", "Z");
        cm.visitInsn(Opcodes.RETURN);
        cm.visitMaxs(2, 5);
        cm.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
    public static void main(String[] args) throws Exception {
        Path dir = Path.of(args[0]);
        Files.write(dir.resolve("obs.class"), makeObs());
        Files.write(dir.resolve("gui.class"), makeGuiPlugin());
        Files.write(dir.resolve("err.class"), makeErrUtil());
        Files.write(dir.resolve("caller.class"), makePluginCaller());
        Files.write(dir.resolve("helper.class"), makeHelper());
        Files.write(dir.resolve("starter.class"), makeOldStarter());
    }
}
"""

    with tempfile.TemporaryDirectory(prefix="v23_jei_selftest_") as td:
        tdir = Path(td)
        (tdir / "PatchJeiAsyncStart.java").write_text(JAVA_SRC, encoding="utf-8")
        (tdir / "MakeSynthJei.java").write_text(synth_src, encoding="utf-8")
        c = subprocess.run(
            [javac, "-cp", cp, "-d", td, str(tdir / "PatchJeiAsyncStart.java"), str(tdir / "MakeSynthJei.java")],
            capture_output=True,
        )
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2

        full_cp = td + os.pathsep + cp
        r = subprocess.run([java, "-cp", full_cp, "MakeSynthJei", td], capture_output=True)
        if r.returncode != 0:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
            return 2

        entries = {
            "mezz/jei/neoforge/startup/StartEventObserver.class": (tdir / "obs.class").read_bytes(),
            "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin.class": (tdir / "gui.class").read_bytes(),
            "mezz/jei/common/util/ErrorUtil.class": (tdir / "err.class").read_bytes(),
            "mezz/jei/library/load/PluginCaller.class": (tdir / "caller.class").read_bytes(),
            "mezz/jei/library/startup/OalgoJeiAsyncStart.class": (tdir / "helper.class").read_bytes(),
            "mezz/jei/library/startup/JeiStarter.class": (tdir / "starter.class").read_bytes(),
        }
        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        for j in (jar1, jar2):
            with zipfile.ZipFile(j, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for k, v in sorted(entries.items()):
                    zf.writestr(zipfile.ZipInfo(k, date_time=(1980, 1, 1, 0, 0, 0)), v)

        def run_patcher(mode: str, jar: Path) -> subprocess.CompletedProcess:
            return subprocess.run([java, "-cp", full_cp, "PatchJeiAsyncStart", mode, str(jar)], capture_output=True)

        def sha256(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        r_neg = run_patcher("check", jar1)
        assert r_neg.returncode == 1, f"old ordering must fail check (rc=1), got {r_neg.returncode}: {r_neg.stderr.decode()}"
        r_ap1 = run_patcher("apply", jar1)
        assert r_ap1.returncode == 0, f"apply1 failed: {r_ap1.stderr.decode()}"
        h1 = sha256(jar1)
        r_chk = run_patcher("check", jar1)
        assert r_chk.returncode == 0, f"patched jar must pass check (rc=0), got {r_chk.returncode}: {r_chk.stderr.decode()}"
        r_idem = run_patcher("apply", jar1)
        assert r_idem.returncode == 0, f"idempotent apply failed: {r_idem.stderr.decode()}"
        assert sha256(jar1) == h1, "not idempotent"
        r_ap2 = run_patcher("apply", jar2)
        assert r_ap2.returncode == 0, f"apply2 failed: {r_ap2.stderr.decode()}"
        assert sha256(jar2) == h1, "not deterministic"
        print(f"SELF_TEST_PASS IDEM=True DET=True NEG=True sha256={h1}")
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 non-blocking async JEI startup patcher for JEI-Suite-26.4.jar."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or JEI-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or JEI-Suite-26.4.jar to verify.")
    g.add_argument("--self-test", action="store_true", help="Run synthetic unit tests (upgrade, idempotency, determinism).")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test(args.asm_dir)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_jei_async_") as td:
        src = Path(td) / "PatchJeiAsyncStart.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchJeiAsyncStart", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
