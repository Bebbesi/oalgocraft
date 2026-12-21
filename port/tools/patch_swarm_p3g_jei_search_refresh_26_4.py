#!/usr/bin/env python3
"""p3g MC 26.4 patcher: fix JEI name search for Age-locked items restored at runtime.

Root cause:
  `ItemStackHoverNameMixin` masks `ItemStack.getHoverName()` to `"???"` on the
  render thread while `AgeLock.isLocked(player, stack)` is true. When a player
  joins in Survival Age 1, JEI's `JeiGuiStarter` builds `ListElementInfo` and
  its Lucene `NAMES_AND_ALIASES` index while Age 2+ items are still locked,
  indexing every higher-Age item under `"???"`.
  Later, when the player advances Ages or switches to `/gamemode creative`
  (PR #99), `AgeJeiPlugin.applyVisibility()` calls
  `IIngredientManager.addIngredientsAtRuntime(VanillaTypes.ITEM_STACK, show)`,
  which makes the existing `IListElement` visible again (`element.visible = true`)
  for unfiltered browsing and `@mod` search, but JEI's
  `IngredientFilter.onIngredientsAdded()` does NOT rebuild `ListElementInfo` or
  re-index `LuceneSearchStorage` for already-known elements.
  Additionally, on multiplayer join `ClientState.age` defaults to `1` until
  `AgeSyncPacket(age > 1)` arrives; if the sync packet or Creative flag flips
  between `JeiGuiStarter` index build and `onRuntimeAvailable` (or before a
  deferred `mc.execute` tick), currently-unlocked Age > 1 items are never hidden
  or restored and would stay indexed as `"???"` for the whole session.

Fix (`oalgocraft-core-1.0.0-mc26.4.jar` -> `com/oalgocraft/core/jei/AgeJeiPlugin.class`):
  1. In the restore callback (`lambda$applyVisibility$1`), invoke
     `IIngredientManager.refreshIngredientsAtRuntime(VanillaTypes.ITEM_STACK, stacks)`
     immediately after `addIngredientsAtRuntime(...)`, triggering JEI's
     `IngredientFilter.onIngredientsUpdated()` -> `refreshSearch()` so restored
     items are re-indexed under their real display names.
  2. In `onRuntimeAvailable(IJeiRuntime)`, invoke `oalgo$applyOrScheduleVisibility()`
     which runs `applyVisibility()` synchronously when already on the render
     thread (`mc.isSameThread()`), falling back to `refreshVisibility()` otherwise.
  3. Track `oalgo$initialRefreshPending` (set in `onRuntimeAvailable`, cleared in
     `onRuntimeUnavailable` and on the first active `applyVisibility()`): if the
     player is already Creative or `ClientState.age() > 1` on that first pass,
     refresh all currently-visible unlocked Age > 1 stacks via
     `refreshIngredientsAtRuntime(...)` once to purge any pre-sync `"???"` entries.

Composes cleanly with PR #99 (`patch_swarm_p3f_jei_agelock_gamemode_26_4.py`,
which only touches `ClientState.class` and `ClientEvents.class`) and
`patch_swarm_p3g_block_item_name_fallback_26_4.py`.

Usage:
  python port/tools/patch_swarm_p3g_jei_search_refresh_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3g_jei_search_refresh_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
PLUGIN_CLASS = "com/oalgocraft/core/jei/AgeJeiPlugin.class"
ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAgeJeiSearchRefresh {
    private static final String OWNER = "com/oalgocraft/core/jei/AgeJeiPlugin";
    private static final String VISIBILITY = "com/oalgocraft/core/jei/AgeJeiVisibility";
    private static final String ING_MGR = "mezz/jei/api/runtime/IIngredientManager";
    private static final String VANILLA_TYPES = "mezz/jei/api/constants/VanillaTypes";
    private static final String ING_SUBTYPES = "Lmezz/jei/api/ingredients/IIngredientTypeWithSubtypes;";
    private static final String ADD_DESC = "(Lmezz/jei/api/ingredients/IIngredientType;Ljava/util/Collection;)V";
    private static final String VIS_REFRESH_6 =
            "(ZZLjava/util/function/Supplier;Ljava/util/function/Predicate;Ljava/util/function/Consumer;Ljava/util/function/Consumer;)V";
    private static final String VIS_REFRESH_8 =
            "(ZZLjava/util/function/Supplier;Ljava/util/function/Predicate;Ljava/util/function/Predicate;"
                    + "Ljava/util/function/Consumer;Ljava/util/function/Consumer;Ljava/util/function/Consumer;)V";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String CLIENT_STATE = "com/oalgocraft/core/sync/ClientState";
    private static final String RULES_MANAGER = "com/oalgocraft/core/rules/RulesManager";
    private static final String ITEM_AGES = "com/oalgocraft/core/rules/ItemAges";
    private static final String SYNC_HELPER = "oalgo$applyOrScheduleVisibility";
    private static final String INIT_FIELD = "oalgo$initialRefreshPending";
    private static final String INIT_HELPER = "oalgo$refreshInitiallyUnlocked";
    private static final String INIT_HELPER_DESC = "(L" + ING_MGR + ";L" + PLAYER + ";)V";

    private static boolean hasRefreshCall(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && ING_MGR.equals(mi.owner)
                        && "refreshIngredientsAtRuntime".equals(mi.name)
                        && ADD_DESC.equals(mi.desc)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean onRuntimeAvailableUsesSyncCheck(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (!"onRuntimeAvailable".equals(m.name)) {
                continue;
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (OWNER.equals(mi.owner) && SYNC_HELPER.equals(mi.name) && "()V".equals(mi.desc)) {
                        return true;
                    }
                    if (MC.equals(mi.owner) && "isSameThread".equals(mi.name) && "()Z".equals(mi.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean hasInitialPoisonRefresh(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (!"applyVisibility".equals(m.name)) {
                continue;
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (OWNER.equals(mi.owner) && INIT_HELPER.equals(mi.name) && INIT_HELPER_DESC.equals(mi.desc)) {
                        return true;
                    }
                    if (VISIBILITY.equals(mi.owner) && "refresh".equals(mi.name) && VIS_REFRESH_8.equals(mi.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildSyncHelper() {
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SYNC_HELPER,
                "()V",
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lFallback = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "isSameThread", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "applyVisibility", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { MC }, 0, null));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "refreshVisibility", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 2;
        m.maxLocals = 1;
        return m;
    }

    private static MethodNode buildInitialRefreshHelper() {
        // locals: 0=manager, 1=player, 2=ages, 3=toRefresh, 4=iter, 5=stack
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                INIT_HELPER,
                INIT_HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lDoScan = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (!oalgo$initialRefreshPending) return;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, INIT_FIELD, "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        // oalgo$initialRefreshPending = false;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, INIT_FIELD, "Z"));
        // if (manager == null || player == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // if (!player.isCreative() && ClientState.age() <= 1) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "isCreative", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDoScan));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_STATE, "age", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));

        il.add(lDoScan);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // ItemAges ages = RulesManager.forSide(true); if (ages == null) return;
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RULES_MANAGER, "forSide", "(Z)L" + ITEM_AGES + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // ArrayList toRefresh = new ArrayList();
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Iterator iter = manager.getAllItemStacks().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ING_MGR, "getAllItemStacks", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(
                Opcodes.F_APPEND,
                3,
                new Object[] { ITEM_AGES, "java/util/ArrayList", "java/util/Iterator" },
                0,
                null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_AGES, "age", "(L" + ITEM_STACK + ";)I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", ING_SUBTYPES));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ING_MGR, "refreshIngredientsAtRuntime", ADD_DESC, true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { ING_MGR, PLAYER }, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 3;
        m.maxLocals = 6;
        return m;
    }

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean changed = false;

        if (!hasRefreshCall(cn)) {
            int patched = 0;
            for (MethodNode m : cn.methods) {
                if ((m.access & Opcodes.ACC_STATIC) == 0
                        || !"(Lmezz/jei/api/runtime/IIngredientManager;Ljava/util/List;)V".equals(m.desc)) {
                    continue;
                }
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && ING_MGR.equals(mi.owner)
                            && "addIngredientsAtRuntime".equals(mi.name)
                            && ADD_DESC.equals(mi.desc)) {
                        InsnList add = new InsnList();
                        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        add.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", ING_SUBTYPES));
                        add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        add.add(new MethodInsnNode(
                                Opcodes.INVOKEINTERFACE,
                                ING_MGR,
                                "refreshIngredientsAtRuntime",
                                ADD_DESC,
                                true));
                        m.instructions.insert(mi, add);
                        patched++;
                        break;
                    }
                }
            }
            if (patched != 1) {
                throw new IllegalStateException(
                        "Expected exactly 1 addIngredientsAtRuntime restore lambda in AgeJeiPlugin, found " + patched);
            }
            changed = true;
        }

        if (!onRuntimeAvailableUsesSyncCheck(cn)) {
            int replaced = 0;
            for (MethodNode m : cn.methods) {
                if (!"onRuntimeAvailable".equals(m.name) || !"(Lmezz/jei/api/runtime/IJeiRuntime;)V".equals(m.desc)) {
                    continue;
                }
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.getOpcode() == Opcodes.INVOKESTATIC
                            && OWNER.equals(mi.owner)
                            && "refreshVisibility".equals(mi.name)
                            && "()V".equals(mi.desc)) {
                        mi.name = SYNC_HELPER;
                        replaced++;
                    }
                }
            }
            if (replaced != 1) {
                throw new IllegalStateException(
                        "Expected exactly 1 refreshVisibility() call in AgeJeiPlugin.onRuntimeAvailable, found "
                                + replaced);
            }
            if (!hasMethod(cn, SYNC_HELPER, "()V")) {
                cn.methods.add(buildSyncHelper());
            }
            changed = true;
        }

        if (!hasInitialPoisonRefresh(cn)) {
            if (!hasField(cn, INIT_FIELD, "Z")) {
                cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                        INIT_FIELD,
                        "Z",
                        null,
                        null));
            }
            int availSet = 0;
            int unavailSet = 0;
            int applyHooked = 0;
            for (MethodNode m : cn.methods) {
                if ("onRuntimeAvailable".equals(m.name) && "(Lmezz/jei/api/runtime/IJeiRuntime;)V".equals(m.desc)) {
                    InsnList setTrue = new InsnList();
                    setTrue.add(new InsnNode(Opcodes.ICONST_1));
                    setTrue.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, INIT_FIELD, "Z"));
                    m.instructions.insert(setTrue);
                    availSet++;
                } else if ("onRuntimeUnavailable".equals(m.name) && "()V".equals(m.desc)) {
                    InsnList setFalse = new InsnList();
                    setFalse.add(new InsnNode(Opcodes.ICONST_0));
                    setFalse.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, INIT_FIELD, "Z"));
                    m.instructions.insert(setFalse);
                    unavailSet++;
                } else if ("applyVisibility".equals(m.name) && "()V".equals(m.desc)) {
                    for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                                && VISIBILITY.equals(mi.owner)
                                && "refresh".equals(mi.name)
                                && VIS_REFRESH_6.equals(mi.desc)) {
                            InsnList call = new InsnList();
                            call.add(new VarInsnNode(Opcodes.ALOAD, 3));
                            call.add(new VarInsnNode(Opcodes.ALOAD, 2));
                            call.add(new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, OWNER, INIT_HELPER, INIT_HELPER_DESC, false));
                            m.instructions.insert(mi, call);
                            applyHooked++;
                            break;
                        }
                    }
                }
            }
            if (availSet != 1 || unavailSet != 1 || applyHooked != 1) {
                throw new IllegalStateException(
                        "Unexpected AgeJeiPlugin initial-refresh hooks: avail=" + availSet
                                + " unavail=" + unavailSet + " apply=" + applyHooked);
            }
            if (!hasMethod(cn, INIT_HELPER, INIT_HELPER_DESC)) {
                cn.methods.add(buildInitialRefreshHelper());
            }
            changed = true;
        }

        if (changed) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(new CheckClassAdapter(cw, true));
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            Files.write(p, out);
        }
        System.out.println(changed ? "1" : "0");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchAgeJeiSearchRefresh.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        if PLUGIN_CLASS not in z.namelist():
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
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


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if PLUGIN_CLASS not in z.namelist():
            raise RuntimeError(f"{PLUGIN_CLASS} not found in {jar_path}")
        raw = z.read(PLUGIN_CLASS)

    cls_file = tmp / "AgeJeiPlugin.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        [java, "-cp", cp, "PatchAgeJeiSearchRefresh", str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (AgeJeiPlugin)")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_jei_ref_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes if info.filename == PLUGIN_CLASS else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (AgeJeiPlugin.class {len(raw)} -> {len(new_bytes)} B)")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or oalgocraft-core jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3g_jei_ref_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
