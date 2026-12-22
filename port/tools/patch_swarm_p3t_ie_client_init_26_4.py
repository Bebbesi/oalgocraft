#!/usr/bin/env python3
"""p3t fix: Immersive Engineering client init, ManualInstance reload, and early resource fallback on MC 26.4.

Root cause (v3 client boot tests on nerv 2026-12-22):
  1. In MC 26.4 / NeoForge 26.4.0.32, ClientModLoader.begin() constructs mods before Minecraft.<init>
     assigns Minecraft.instance, so Minecraft.getInstance() returns null during modConstruction().
     ClientProxy.modConstruction() guarded initWithMC() with `if (Minecraft.getInstance() != null)`,
     skipping initWithMC() -> populateAPI() -> IEManual.initManual() and crashing FMLClientSetupEvent
     in SetRestrictedField.get().
  2. Once initWithMC() runs during modConstruction(), ManualInstance.<init> calls
     `((ReloadableResourceManager) Minecraft.getInstance().getResourceManager()).registerReloadListener(this)`,
     which NPEs while Minecraft.getInstance() is still null during mod construction.
  3. During FMLClientSetupEvent (Minecraft.<init>:728), ClientModLoader.finish() runs BEFORE mod
     resource packs are mounted into ReloadableResourceManager, so ResourceManager.getResource(loc)
     returns Optional.empty() for mod assets and ManualEntryBuilder.readFromFile() / IEManual
     (changelog.json) crash with NoSuchElementException in Optional.orElseThrow().

Fix (idempotent, OW2 ASM 9.x):
  1. ClientProxy.modConstruction(): replace `Minecraft.getInstance() != null` before `initWithMC()`
     with `!DatagenModLoader.isRunningDataGen()`.
  2. ManualInstance.<init>(Identifier, int, int, Identifier): null-guard `Minecraft.getInstance()`
     around `getResourceManager().registerReloadListener(this)`.
  3. ClientProxy.addReloadListeners(AddClientReloadListenersEvent): register `ManualHelper.getManual()`
     under `immersiveengineering:manual` (guarded by `ManualHelper.IE_MANUAL_INSTANCE.isInitialized()`).
  4. ManualUtils.oalgo$getResource(ResourceManager, Identifier): try `rm.getResource(loc)` first
     (preserving resource-pack overrides once mounted), falling back to
     `ManualUtils.class.getClassLoader().getResource("assets/<ns>/<path>")` wrapped in
     `new Resource(null, url::openStream)`. Redirect `ResourceManager.getResource(Identifier)` calls
     in `ManualEntry$ManualEntryBuilder`, `IEManual`, and `ManualInstance` to `oalgo$getResource`.
  5. ImmersiveGeology.clientSetup(FMLClientSetupEvent): defer `IGContent.initializeManualEntries()`
     (which builds ItemStacks before MC 26.4 default components are bound) via client-only
     `IGClientRenderHandler.oalgo$deferManualInit()` -> `NeoForge.EVENT_BUS.addListener(
     ClientPlayerNetworkEvent.LoggingIn.class, ...)` with a synchronized once-guard (zero client
     types added to common `ImmersiveGeology.class`).
  6. ImmersiveConvergence & ImmersiveTechnology `ClientProxy.onClientSetup(FMLClientSetupEvent)`:
     redirect `FMLClientSetupEvent.enqueueWork(Runnable)` (which constructs `ItemStack`s for
     `ICManual` entries before MC 26.4 default components are bound) to a synchronized once-guarded
     `ClientPlayerNetworkEvent.LoggingIn` listener on `NeoForge.EVENT_BUS`.
  Preserves all META-INF/jarjar/*.jar entries as ZIP_STORED.

Usage:
  python -B patch_swarm_p3t_ie_client_init_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_ie_client_init_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchIEClientInit"
MARKERS = {
    "blusunrize/immersiveengineering/client/ClientProxy.class",
    "blusunrize/lib/manual/ManualInstance.class",
    "blusunrize/lib/manual/ManualUtils.class",
    "blusunrize/lib/manual/ManualEntry$ManualEntryBuilder.class",
    "blusunrize/immersiveengineering/client/IEManual.class",
    "com/igteam/immersivegeology/ImmersiveGeology.class",
    "com/igteam/immersivegeology/client/IGClientRenderHandler.class",
    "com/immersiveconvergence/core/proxy/ClientProxy.class",
    "mctmods/immersivetechnology/core/proxy/ClientProxy.class",
}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIEClientInit {
    static final String CP = "blusunrize/immersiveengineering/client/ClientProxy";
    static final String IE = "blusunrize/immersiveengineering/ImmersiveEngineering";
    static final String IEM = "blusunrize/immersiveengineering/client/IEManual";
    static final String MH = "blusunrize/immersiveengineering/api/ManualHelper";
    static final String SRF = "blusunrize/immersiveengineering/api/utils/SetRestrictedField";
    static final String MI = "blusunrize/lib/manual/ManualInstance";
    static final String MU = "blusunrize/lib/manual/ManualUtils";
    static final String MEB = "blusunrize/lib/manual/ManualEntry$ManualEntryBuilder";
    static final String IG = "com/igteam/immersivegeology/ImmersiveGeology";
    static final String IGC = "com/igteam/immersivegeology/core/registration/IGContent";
    static final String IGR = "com/igteam/immersivegeology/client/IGClientRenderHandler";
    static final String IC_CP = "com/immersiveconvergence/core/proxy/ClientProxy";
    static final String IT_CP = "mctmods/immersivetechnology/core/proxy/ClientProxy";
    static final String FCSE = "net/neoforged/fml/event/lifecycle/FMLClientSetupEvent";
    static final String CF = "java/util/concurrent/CompletableFuture";
    static final String RUN = "java/lang/Runnable";
    static final String ENQUEUE_DESC = "(L" + RUN + ";)L" + CF + ";";
    static final String DEFER_WORK_DESC = "(L" + FCSE + ";L" + RUN + ";)L" + CF + ";";
    static final String WORK_DONE_FIELD = "oalgo$manualInitDone";
    static final String WORK_TASK_FIELD = "oalgo$manualInitTask";
    static final String NF = "net/neoforged/neoforge/common/NeoForge";
    static final String IEB = "net/neoforged/bus/api/IEventBus";
    static final String LOGIN = "net/neoforged/neoforge/client/event/ClientPlayerNetworkEvent$LoggingIn";
    static final String DEFER_NAME = "oalgo$deferManualInit";
    static final String LOGIN_HANDLER = "oalgo$onClientLogin";
    static final String DONE_FIELD = "oalgo$igManualDone";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String RM = "net/minecraft/server/packs/resources/ResourceManager";
    static final String RRM = "net/minecraft/server/packs/resources/ReloadableResourceManager";
    static final String PRL = "net/minecraft/server/packs/resources/PreparableReloadListener";
    static final String RES = "net/minecraft/server/packs/resources/Resource";
    static final String PR = "net/minecraft/server/packs/PackResources";
    static final String IOS = "net/minecraft/server/packs/resources/IoSupplier";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String DGL = "net/neoforged/neoforge/data/loading/DatagenModLoader";
    static final String ACRL = "net/neoforged/neoforge/client/event/AddClientReloadListenersEvent";
    static final String OPT = "java/util/Optional";
    static final String STR = "java/lang/String";
    static final String SB = "java/lang/StringBuilder";
    static final String CL = "java/lang/ClassLoader";
    static final String URL = "java/net/URL";
    static final String GET_RES_DESC = "(L" + ID + ";)L" + OPT + ";";
    static final String HELPER_NAME = "oalgo$getResource";
    static final String HELPER_DESC = "(L" + RM + ";L" + ID + ";)L" + OPT + ";";

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getPrevious() : null;
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getNext() : null;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static boolean patchModConstruction(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("modConstruction") || !m.desc.equals("()V")) continue;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode call)
                        || call.getOpcode() != Opcodes.INVOKESTATIC
                        || !call.owner.equals(CP)
                        || !call.name.equals("initWithMC")
                        || !call.desc.equals("()V")) {
                    continue;
                }
                AbstractInsnNode br = prevReal(call);
                AbstractInsnNode chk = prevReal(br);
                if (br instanceof JumpInsnNode j
                        && j.getOpcode() == Opcodes.IFNE
                        && chk instanceof MethodInsnNode dm
                        && dm.getOpcode() == Opcodes.INVOKESTATIC
                        && dm.owner.equals(DGL)
                        && dm.name.equals("isRunningDataGen")
                        && dm.desc.equals("()Z")) {
                    return false;
                }
                if (br instanceof JumpInsnNode j
                        && j.getOpcode() == Opcodes.IFNULL
                        && chk instanceof MethodInsnNode mc
                        && mc.getOpcode() == Opcodes.INVOKESTATIC
                        && mc.owner.equals(MC)
                        && mc.name.equals("getInstance")
                        && mc.desc.equals("()L" + MC + ";")) {
                    m.instructions.set(mc, new MethodInsnNode(Opcodes.INVOKESTATIC, DGL, "isRunningDataGen", "()Z", false));
                    j.setOpcode(Opcodes.IFNE);
                    return true;
                }
                throw new IllegalStateException("unexpected guard before ClientProxy.initWithMC()");
            }
            throw new IllegalStateException("ClientProxy.initWithMC() call not found in modConstruction()");
        }
        throw new IllegalStateException("ClientProxy.modConstruction()V not found");
    }

    static boolean patchAddReloadListeners(ClassNode c) {
        String desc = "(L" + ACRL + ";)V";
        for (MethodNode m : c.methods) {
            if (!m.name.equals("addReloadListeners") || !m.desc.equals(desc)) continue;
            for (AbstractInsnNode i : m.instructions) {
                if (i instanceof MethodInsnNode call
                        && call.owner.equals(MH)
                        && call.name.equals("getManual")) {
                    return false;
                }
            }
            AbstractInsnNode ret = null;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i.getOpcode() == Opcodes.RETURN) ret = i;
            }
            if (ret == null) throw new IllegalStateException("RETURN not found in addReloadListeners");

            LabelNode lDone = new LabelNode();
            InsnList add = new InsnList();
            add.add(new FieldInsnNode(Opcodes.GETSTATIC, MH, "IE_MANUAL_INSTANCE", "L" + SRF + ";"));
            add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SRF, "isInitialized", "()Z", false));
            add.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            add.add(new VarInsnNode(Opcodes.ALOAD, 0));
            add.add(new LdcInsnNode("manual"));
            add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IE, "rl", "(Ljava/lang/String;)L" + ID + ";", false));
            add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MH, "getManual", "()L" + MI + ";", false));
            add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ACRL, "addListener", "(L" + ID + ";L" + PRL + ";)V", false));
            add.add(lDone);
            add.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ACRL}, 0, new Object[0]));
            m.instructions.insertBefore(ret, add);
            return true;
        }
        throw new IllegalStateException("ClientProxy.addReloadListeners not found");
    }

    static boolean patchManualInstanceCtor(ClassNode c) {
        String ctorDesc = "(L" + ID + ";IIL" + ID + ";)V";
        for (MethodNode m : c.methods) {
            if (!m.name.equals("<init>") || !m.desc.equals(ctorDesc)) continue;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode mc)
                        || mc.getOpcode() != Opcodes.INVOKESTATIC
                        || !mc.owner.equals(MC)
                        || !mc.name.equals("getInstance")
                        || !mc.desc.equals("()L" + MC + ";")) {
                    continue;
                }
                AbstractInsnNode n1 = nextReal(mc);
                if (n1 != null && n1.getOpcode() == Opcodes.DUP) {
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                        return false;
                    }
                }
                AbstractInsnNode getRm = n1;
                AbstractInsnNode cast = nextReal(getRm);
                AbstractInsnNode aload0 = nextReal(cast);
                AbstractInsnNode reg = nextReal(aload0);
                if (!(getRm instanceof MethodInsnNode gm && gm.owner.equals(MC) && gm.name.equals("getResourceManager") && gm.desc.equals("()L" + RM + ";"))
                        || !(cast instanceof TypeInsnNode tn && tn.getOpcode() == Opcodes.CHECKCAST && tn.desc.equals(RRM))
                        || !(aload0 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0)
                        || !(reg instanceof MethodInsnNode rg && rg.owner.equals(RRM) && rg.name.equals("registerReloadListener") && rg.desc.equals("(L" + PRL + ";)V"))) {
                    throw new IllegalStateException("unexpected registerReloadListener sequence in ManualInstance.<init>");
                }
                Object[] locals = new Object[]{MI, ID, Opcodes.INTEGER, Opcodes.INTEGER, ID};
                LabelNode lSkip = new LabelNode();
                LabelNode lAfter = new LabelNode();

                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                m.instructions.insert(mc, guard);

                InsnList tail = new InsnList();
                tail.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
                tail.add(lSkip);
                tail.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 1, new Object[]{MC}));
                tail.add(new InsnNode(Opcodes.POP));
                tail.add(lAfter);
                tail.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
                m.instructions.insert(reg, tail);
                return true;
            }
            throw new IllegalStateException("Minecraft.getInstance() not found in ManualInstance.<init>");
        }
        throw new IllegalStateException("ManualInstance.<init>" + ctorDesc + " not found");
    }

    static boolean patchManualUtils(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (m.name.equals(HELPER_NAME) && m.desc.equals(HELPER_DESC)) return false;
        }
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lFallback = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        InsnList ins = m.instructions;

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RM, "getResource", GET_RES_DESC, true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lFallback);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{RM, ID, OPT}, 0, new Object[0]));
        ins.add(new TypeInsnNode(Opcodes.NEW, SB));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new LdcInsnNode("assets/"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SB, "<init>", "(L" + STR + ";)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getNamespace", "()L" + STR + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        ins.add(new LdcInsnNode("/"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getPath", "()L" + STR + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "append", "(L" + STR + ";)L" + SB + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SB, "toString", "()L" + STR + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        ins.add(new LdcInsnNode(Type.getObjectType(MU)));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()L" + CL + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CL, "getResource", "(L" + STR + ";)L" + URL + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));

        ins.add(new TypeInsnNode(Opcodes.NEW, RES));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InvokeDynamicInsnNode("get", "(L" + URL + ";)L" + IOS + ";",
                new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                Type.getMethodType("()Ljava/lang/Object;"),
                new Handle(Opcodes.H_INVOKEVIRTUAL, URL, "openStream", "()Ljava/io/InputStream;", false),
                Type.getMethodType("()Ljava/io/InputStream;")));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RES, "<init>", "(L" + PR + ";L" + IOS + ";)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "of", "(Ljava/lang/Object;)L" + OPT + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lEmpty);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{RM, ID, OPT, STR, CL}, 0, new Object[0]));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        c.methods.add(m);
        return true;
    }

    static boolean redirectGetResource(ClassNode c, boolean required) {
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i instanceof MethodInsnNode x) {
                    if (x.getOpcode() == Opcodes.INVOKEINTERFACE
                            && x.owner.equals(RM)
                            && x.name.equals("getResource")
                            && x.desc.equals(GET_RES_DESC)) {
                        m.instructions.set(x, new MethodInsnNode(Opcodes.INVOKESTATIC, MU, HELPER_NAME, HELPER_DESC, false));
                        replaced++;
                    } else if (x.getOpcode() == Opcodes.INVOKESTATIC
                            && x.owner.equals(MU)
                            && x.name.equals(HELPER_NAME)
                            && x.desc.equals(HELPER_DESC)) {
                        already++;
                    }
                }
            }
        }
        if (required && replaced == 0 && already == 0) {
            throw new IllegalStateException("ResourceManager.getResource(Identifier) not found in " + c.name);
        }
        return replaced > 0;
    }

    static boolean patchImmersiveGeology(ClassNode c) {
        int replaced = 0;
        int already = 0;
        for (MethodNode m : c.methods) {
            if (!m.name.equals("clientSetup")) continue;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i instanceof MethodInsnNode x && x.getOpcode() == Opcodes.INVOKESTATIC && x.desc.equals("()V")) {
                    if (x.owner.equals(IGC) && x.name.equals("initializeManualEntries")) {
                        m.instructions.set(x, new MethodInsnNode(Opcodes.INVOKESTATIC, IGR, DEFER_NAME, "()V", false));
                        replaced++;
                    } else if (x.owner.equals(IGR) && x.name.equals(DEFER_NAME)) {
                        already++;
                    }
                }
            }
        }
        if (replaced == 0 && already == 0) {
            throw new IllegalStateException("IGContent.initializeManualEntries() not found in ImmersiveGeology.clientSetup");
        }
        return replaced > 0;
    }

    static boolean patchIGClientRenderHandler(ClassNode c) {
        boolean hasField = c.fields.stream().anyMatch(f -> f.name.equals(DONE_FIELD));
        boolean hasDefer = c.methods.stream().anyMatch(m -> m.name.equals(DEFER_NAME) && m.desc.equals("()V"));
        boolean hasHandler = c.methods.stream().anyMatch(m -> m.name.equals(LOGIN_HANDLER) && m.desc.equals("(L" + LOGIN + ";)V"));
        if (hasField && hasDefer && hasHandler) return false;

        if (!hasField) {
            c.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, DONE_FIELD, "Z", null, null));
        }
        if (!hasDefer) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, DEFER_NAME, "()V", null, null);
            InsnList ins = m.instructions;
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, NF, "EVENT_BUS", "L" + IEB + ";"));
            ins.add(new LdcInsnNode(Type.getObjectType(LOGIN)));
            ins.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getMethodType("(Ljava/lang/Object;)V"),
                    new Handle(Opcodes.H_INVOKESTATIC, IGR, LOGIN_HANDLER, "(L" + LOGIN + ";)V", false),
                    Type.getMethodType("(L" + LOGIN + ";)V")));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IEB, "addListener", "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            ins.add(new InsnNode(Opcodes.RETURN));
            c.methods.add(m);
        }
        if (!hasHandler) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    LOGIN_HANDLER, "(L" + LOGIN + ";)V", null, null);
            LabelNode lDone = new LabelNode();
            InsnList ins = m.instructions;
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, IGR, DONE_FIELD, "Z"));
            ins.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, IGR, DONE_FIELD, "Z"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IGC, "initializeManualEntries", "()V", false));
            ins.add(lDone);
            ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LOGIN}, 0, new Object[0]));
            ins.add(new InsnNode(Opcodes.RETURN));
            c.methods.add(m);
        }
        return true;
    }

    static boolean patchDeferredClientSetupManual(ClassNode c) {
        String setupDesc = "(L" + FCSE + ";)V";
        int replaced = 0;
        int already = 0;
        boolean foundSetup = false;
        for (MethodNode m : c.methods) {
            if (!m.name.equals("onClientSetup") || !m.desc.equals(setupDesc)) continue;
            foundSetup = true;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (i instanceof MethodInsnNode x) {
                    if (x.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && x.owner.equals(FCSE)
                            && x.name.equals("enqueueWork")
                            && x.desc.equals(ENQUEUE_DESC)) {
                        m.instructions.set(x, new MethodInsnNode(Opcodes.INVOKESTATIC, c.name, DEFER_NAME, DEFER_WORK_DESC, false));
                        replaced++;
                    } else if (x.getOpcode() == Opcodes.INVOKESTATIC
                            && x.owner.equals(c.name)
                            && x.name.equals(DEFER_NAME)
                            && x.desc.equals(DEFER_WORK_DESC)) {
                        already++;
                    }
                }
            }
        }
        if (!foundSetup) {
            throw new IllegalStateException("onClientSetup(FMLClientSetupEvent) not found in " + c.name);
        }
        if (replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 enqueueWork call in " + c.name + ".onClientSetup, found replaced=" + replaced + " already=" + already);
        }
        boolean hasDone = c.fields.stream().anyMatch(f -> f.name.equals(WORK_DONE_FIELD));
        boolean hasTask = c.fields.stream().anyMatch(f -> f.name.equals(WORK_TASK_FIELD));
        boolean hasDefer = c.methods.stream().anyMatch(m -> m.name.equals(DEFER_NAME) && m.desc.equals(DEFER_WORK_DESC));
        boolean hasHandler = c.methods.stream().anyMatch(m -> m.name.equals(LOGIN_HANDLER) && m.desc.equals("(L" + LOGIN + ";)V"));
        if (replaced == 0 && hasDone && hasTask && hasDefer && hasHandler) return false;

        if (!hasDone) {
            c.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, WORK_DONE_FIELD, "Z", null, null));
        }
        if (!hasTask) {
            c.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, WORK_TASK_FIELD, "L" + RUN + ";", null, null));
        }
        if (!hasDefer) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    DEFER_NAME, DEFER_WORK_DESC, null, null);
            InsnList ins = m.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, c.name, WORK_TASK_FIELD, "L" + RUN + ";"));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, NF, "EVENT_BUS", "L" + IEB + ";"));
            ins.add(new LdcInsnNode(Type.getObjectType(LOGIN)));
            ins.add(new InvokeDynamicInsnNode("accept", "()Ljava/util/function/Consumer;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getMethodType("(Ljava/lang/Object;)V"),
                    new Handle(Opcodes.H_INVOKESTATIC, c.name, LOGIN_HANDLER, "(L" + LOGIN + ";)V", false),
                    Type.getMethodType("(L" + LOGIN + ";)V")));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IEB, "addListener", "(Ljava/lang/Class;Ljava/util/function/Consumer;)V", true));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new InsnNode(Opcodes.ARETURN));
            c.methods.add(m);
        }
        if (!hasHandler) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
                    LOGIN_HANDLER, "(L" + LOGIN + ";)V", null, null);
            LabelNode lDone = new LabelNode();
            InsnList ins = m.instructions;
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, c.name, WORK_DONE_FIELD, "Z"));
            ins.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, c.name, WORK_DONE_FIELD, "Z"));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, c.name, WORK_TASK_FIELD, "L" + RUN + ";"));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, c.name, WORK_TASK_FIELD, "L" + RUN + ";"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RUN, "run", "()V", true));
            ins.add(lDone);
            ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{LOGIN}, 0, new Object[0]));
            ins.add(new InsnNode(Opcodes.RETURN));
            c.methods.add(m);
        }
        return true;
    }

    static boolean patch(ClassNode c) {
        if (c.name.equals(CP)) {
            boolean a = patchModConstruction(c);
            boolean b = patchAddReloadListeners(c);
            return a || b;
        }
        if (c.name.equals(MI)) {
            boolean a = patchManualInstanceCtor(c);
            boolean b = redirectGetResource(c, false);
            return a || b;
        }
        if (c.name.equals(MU)) return patchManualUtils(c);
        if (c.name.equals(MEB)) return redirectGetResource(c, true);
        if (c.name.equals(IEM)) return redirectGetResource(c, true);
        if (c.name.equals(IG)) return patchImmersiveGeology(c);
        if (c.name.equals(IGR)) return patchIGClientRenderHandler(c);
        if (c.name.equals(IC_CP)) return patchDeferredClientSetupManual(c);
        if (c.name.equals(IT_CP)) return patchDeferredClientSetupManual(c);
        return false;
    }

    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : List.of(CP, MI, MU, MEB, IEM, IG, IGR, IC_CP, IT_CP)) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) continue;
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                if (!patch(c)) continue;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                c.accept(cw);
                byte[] out = cw.toByteArray();
                new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                changed.put(en.getName(), out);
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True, check=True)
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Immersive Engineering jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_ie_init_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
