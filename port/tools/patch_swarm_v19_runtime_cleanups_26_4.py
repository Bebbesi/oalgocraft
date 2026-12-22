#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + mixin JSON patcher for v1.0.19
runtime ERROR and WARN cleanups across 4 MC 26.4 JARs:

1. Create-Suite-26.4.jar:
   - dev/lopyluna/dndesires/DnDesires.<init>:
     Register DesiresCreativeTabs::addCreative on IEventBus at
     EventPriority.LOWEST (strictly after AbstractRegistrate at NORMAL).
   - dev/lopyluna/dndesires/register/DesiresCreativeTabs.addCreative:
     If BASE_TAB is still empty after NORMAL listeners complete, safely
     populate non-BurstPackageItem items from DnDesires.REG.getAll(Registries.ITEM)
     with duplicate/empty-stack guards; otherwise preserve original
     BurstPackageItem removal without colliding with AbstractRegistrate.
2. ImmersiveEngineering-Suite-26.4.jar:
   - com/igteam/immersivegeology/core/material/helper/material/MaterialHelper:
     Downgrade "Attempting to get a missing Item? {}" Logger.error -> debug
     (11x missing IE metal rod_*/wire_* lookups on startup/JEI).
3. Supplementaries-Suite-26.4.jar:
   - net/mehvahdjukaar/moonlight/api/resources/textures/Palette:
     Downgrade "fromAnimatedImage - Palette mask {} needs to be at least as large..."
     Logger.error -> debug (8x bloxysstructures oversized wood texture mask fallbacks).
4. AE2-Suite-26.4.jar:
   - extendedae_plus.mixins.json:
     Remove pre-MC-26.4 legacy JEI mixin entries (LegacyIngredientListRendererMixin,
     LegacyIngredientListSlotMixin) while keeping ModernIngredientList* mixins,
     eliminating 2x startup ClassNotFoundException WARNs.

Strict bytecode/resource precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

CREATE_CLASSES = (
    "dev/lopyluna/dndesires/DnDesires.class",
    "dev/lopyluna/dndesires/register/DesiresCreativeTabs.class",
)
IE_MATERIAL_HELPER_CLASS = "com/igteam/immersivegeology/core/material/helper/material/MaterialHelper.class"
MOONLIGHT_PALETTE_CLASS = "net/mehvahdjukaar/moonlight/api/resources/textures/Palette.class"
EXTENDEDAE_MIXINS_JSON = "extendedae_plus.mixins.json"
LEGACY_JEI_MIXINS = (
    "jei.LegacyIngredientListRendererMixin",
    "jei.accessor.LegacyIngredientListSlotMixin",
)
MODERN_JEI_MIXINS = (
    "jei.ModernIngredientListRendererMixin",
    "jei.accessor.ModernIngredientListSlotMixin",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V19RuntimeCleanupsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V19RuntimeCleanupsPatcher <check|apply> <target> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "create" -> patchCreateDnDesires(inDir, outDir, checkOnly);
            case "ie" -> patchIgMaterialHelper(inDir, outDir, checkOnly);
            case "supplementaries" -> patchMoonlightPalette(inDir, outDir, checkOnly);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel, int readFlags) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.exists(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(p)).accept(cn, readFlags);
        return cn;
    }

    private static void writeClass(Path inDir, Path outDir, String rel, ClassNode cn, int writerFlags) throws Exception {
        Path inFile = inDir.resolve(rel);
        ClassReader cr = new ClassReader(Files.readAllBytes(inFile));
        ClassWriter cw = (writerFlags == 0)
            ? new ClassWriter(cr, 0)
            : new SafeClassWriter(cr, writerFlags);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        System.err.println("PRECOND_FAIL: missing method " + cn.name + "." + name + desc);
        System.exit(RC_PRECOND_FAIL);
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    // 1a. Create-Suite: DnDesires.<init> register DesiresCreativeTabs::addCreative at EventPriority.LOWEST
    // 1b. Create-Suite: DesiresCreativeTabs.addCreative safely populates BASE_TAB only if still empty at LOWEST
    static int patchCreateDnDesires(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchDnDesiresPriority(inDir, outDir, checkOnly);
        pending += patchDnDesiresTabFallback(inDir, outDir, checkOnly);
        return pending;
    }

    private static int patchDnDesiresPriority(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "dev/lopyluna/dndesires/DnDesires.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode ctor = requireMethod(cn, "<init>",
            "(Lnet/neoforged/bus/api/IEventBus;Lnet/neoforged/fml/ModContainer;)V");

        InvokeDynamicInsnNode targetIndy = null;
        MethodInsnNode targetCall = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                boolean isAddCreative = false;
                for (Object arg : indy.bsmArgs) {
                    if (arg instanceof Handle h
                        && "dev/lopyluna/dndesires/register/DesiresCreativeTabs".equals(h.getOwner())
                        && "addCreative".equals(h.getName())) {
                        isAddCreative = true;
                        break;
                    }
                }
                if (isAddCreative) {
                    AbstractInsnNode next = nextReal(indy);
                    if (next instanceof MethodInsnNode mi
                        && "net/neoforged/bus/api/IEventBus".equals(mi.owner)
                        && "addListener".equals(mi.name)) {
                        targetIndy = indy;
                        targetCall = mi;
                        break;
                    }
                }
            }
        }
        if (targetIndy == null || targetCall == null) {
            System.err.println("PRECOND_FAIL [DnDesires]: could not locate addListener(DesiresCreativeTabs::addCreative)");
            System.exit(RC_PRECOND_FAIL);
        }

        String origDesc = "(Ljava/util/function/Consumer;)V";
        String fixedDesc = "(Lnet/neoforged/bus/api/EventPriority;Ljava/util/function/Consumer;)V";
        AbstractInsnNode prev = prevReal(targetIndy);
        boolean isAlreadyLowest = fixedDesc.equals(targetCall.desc)
            && prev instanceof FieldInsnNode fi
            && fi.getOpcode() == Opcodes.GETSTATIC
            && "net/neoforged/bus/api/EventPriority".equals(fi.owner)
            && "LOWEST".equals(fi.name);

        if (isAlreadyLowest) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!origDesc.equals(targetCall.desc)) {
            System.err.println("PRECOND_FAIL [DnDesires]: unexpected addListener desc " + targetCall.desc);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        ctor.instructions.insertBefore(targetIndy, new FieldInsnNode(
            Opcodes.GETSTATIC,
            "net/neoforged/bus/api/EventPriority",
            "LOWEST",
            "Lnet/neoforged/bus/api/EventPriority;"
        ));
        targetCall.desc = fixedDesc;
        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    private static int patchDnDesiresTabFallback(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "dev/lopyluna/dndesires/register/DesiresCreativeTabs.class";
        ClassNode cn = readClass(inDir, rel, ClassReader.SKIP_FRAMES);
        MethodNode mn = requireMethod(cn, "addCreative",
            "(Lnet/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent;)V");

        boolean callsRemove = false;
        boolean callsAccept = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent".equals(mi.owner)) {
                if ("remove".equals(mi.name)) callsRemove = true;
                if ("accept".equals(mi.name)) callsAccept = true;
            }
        }
        if (callsAccept) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!callsRemove) {
            System.err.println("PRECOND_FAIL [DesiresCreativeTabs]: addCreative lacks expected remove() call");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        String ev = "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent";
        String tabVis = "net/minecraft/world/item/CreativeModeTab$TabVisibility";
        InsnList insns = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lPopFalse = new LabelNode();
        LabelNode lAfterPop = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNotBurst = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getTabKey",
            "()Lnet/minecraft/resources/ResourceKey;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BASE_TAB",
            "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/registries/DeferredHolder", "key",
            "()Lnet/minecraft/resources/ResourceKey;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals",
            "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // local 1: boolean populate = event.getParentEntries().isEmpty() && event.getSearchEntries().isEmpty();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getParentEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lPopFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getSearchEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lPopFalse));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterPop));
        insns.add(lPopFalse);
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(lAfterPop);
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/lopyluna/dndesires/DnDesires", "REG",
            "Lcom/simibubi/create/foundation/data/CreateRegistrate;"));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ITEM",
            "Lnet/minecraft/resources/ResourceKey;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/simibubi/create/foundation/data/CreateRegistrate", "getAll",
            "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Collection;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator",
            "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(lLoop);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next",
            "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tterrag/registrate/util/entry/RegistryEntry"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/tterrag/registrate/util/entry/RegistryEntry", "get", "()Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNotBurst));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem", "getDefaultInstance",
            "()Lnet/minecraft/world/item/ItemStack;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, tabVis, "PARENT_AND_SEARCH_TABS", "L" + tabVis + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "remove",
            "(Lnet/minecraft/world/item/ItemStack;L" + tabVis + ";)V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lNotBurst);
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/Item"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item",
            "getDefaultInstance", "()Lnet/minecraft/world/item/ItemStack;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getParentEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "contains",
            "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, tabVis, "PARENT_AND_SEARCH_TABS", "L" + tabVis + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "accept",
            "(Lnet/minecraft/world/item/ItemStack;L" + tabVis + ";)V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lRet);
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 2. ImmersiveEngineering-Suite: MaterialHelper.getItem downgrade missing-item Logger.error -> debug
    static int patchIgMaterialHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/igteam/immersivegeology/core/material/helper/material/MaterialHelper.class";
        return downgradeLoggerErrorAfterLdc(
            inDir, outDir, rel,
            "getItem", "(Lcom/igteam/immersivegeology/core/material/helper/flags/ItemCategoryFlags;)Lnet/minecraft/world/item/Item;",
            "Attempting to get a missing Item?",
            "org/slf4j/Logger",
            checkOnly
        );
    }

    // 3. Supplementaries-Suite: Moonlight Palette.fromAnimatedImage downgrade mask-size Logger.error -> debug
    static int patchMoonlightPalette(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "net/mehvahdjukaar/moonlight/api/resources/textures/Palette.class";
        return downgradeLoggerErrorAfterLdc(
            inDir, outDir, rel,
            "fromAnimatedImage",
            "(Lnet/mehvahdjukaar/moonlight/api/resources/textures/TextureImage;Lnet/mehvahdjukaar/moonlight/api/resources/textures/TextureImage;F)Ljava/util/List;",
            "fromAnimatedImage - Palette mask",
            "org/apache/logging/log4j/Logger",
            checkOnly
        );
    }

    private static int downgradeLoggerErrorAfterLdc(
        Path inDir, Path outDir, String rel,
        String methodName, String methodDesc,
        String msgPrefix, String loggerOwner,
        boolean checkOnly
    ) throws Exception {
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mn = requireMethod(cn, methodName, methodDesc);

        MethodInsnNode logCall = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.startsWith(msgPrefix)) {
                int steps = 0;
                for (AbstractInsnNode c = n.getNext(); c != null && steps < 30; c = c.getNext()) {
                    if (c.getOpcode() < 0) continue;
                    steps++;
                    if (c instanceof MethodInsnNode mi && loggerOwner.equals(mi.owner)
                        && ("error".equals(mi.name) || "debug".equals(mi.name))) {
                        logCall = mi;
                        break;
                    }
                }
                if (logCall != null) break;
            }
        }
        if (logCall == null) {
            System.err.println("PRECOND_FAIL [" + rel + "]: could not locate logger call after '" + msgPrefix + "'");
            System.exit(RC_PRECOND_FAIL);
        }
        if ("debug".equals(logCall.name)) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        logCall.name = "debug";
        writeClass(inDir, outDir, rel, cn, 0);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = pathlib.Path(java_home) / "bin" / f"{tool}{ext}"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    required = ("asm-", "asm-tree-")
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    gradle_cache = pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_cache.is_dir():
        search_roots.append(gradle_cache)

    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar")):
            name = p.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            if name.startswith("asm-9.") and "asm-" not in found:
                found["asm-"] = p
            elif name.startswith("asm-tree-9.") and "asm-tree-" not in found:
                found["asm-tree-"] = p
        if len(found) == len(required):
            break

    missing = [r for r in required if r not in found]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x JARs ({missing}); pass --asm-dir")
    return [str(found[r]) for r in required]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(
    src_jar: pathlib.Path,
    dst_jar: pathlib.Path,
    replacements: dict[str, bytes],
) -> None:
    tmp_out = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries: dict[str, tuple[int, bytes]] = {}
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                entries[name] = (info.compress_type, replacements[name])
            else:
                entries[name] = (info.compress_type, zin.read(name))
        for name, data in replacements.items():
            if name not in entries:
                entries[name] = (zipfile.ZIP_DEFLATED, data)

    with zipfile.ZipFile(tmp_out, "w") as zout:
        for name in sorted(entries.keys()):
            ctype, data = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
            zi.compress_type = ctype
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data)

    os.replace(tmp_out, dst_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[str]) -> str:
    javac = find_java_tool("javac")
    src_file = work_dir / "V19RuntimeCleanupsPatcher.java"
    src_file.write_text(JAVA_PATCHER_SRC.lstrip("\n"), encoding="utf-8", newline="\n")
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "-cp", cp, "-d", str(work_dir), str(src_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with rc={res.returncode}")
    return os.pathsep.join([str(work_dir)] + asm_jars)


def run_asm_target(
    jar_path: pathlib.Path,
    target: str,
    class_entries: tuple[str, ...],
    work_dir: pathlib.Path,
    run_cp: str,
    check_only: bool,
) -> tuple[int, dict[str, bytes]]:
    tdir = work_dir / f"asm_{target}"
    in_dir = tdir / "in"
    out_dir = tdir / "out"
    if tdir.exists():
        shutil.rmtree(tdir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_entries:
            if rel not in names:
                print(f"PRECOND_FAIL [{jar_path.name}]: missing {rel}", file=sys.stderr)
                return 2, {}
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))

    java = find_java_tool("java")
    mode = "check" if check_only else "apply"
    res = subprocess.run(
        [java, "-cp", run_cp, "V19RuntimeCleanupsPatcher", mode, target, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    if res.returncode not in (0, 1):
        return 2, {}
    if check_only:
        return res.returncode, {}

    replacements: dict[str, bytes] = {}
    for rel in class_entries:
        p = out_dir / rel
        if p.is_file():
            replacements[rel] = p.read_bytes()
    return 0, replacements


def process_ae2_legacy_jei_mixins(jar_path: pathlib.Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if EXTENDEDAE_MIXINS_JSON not in zf.namelist():
            print(f"PRECOND_FAIL [{jar_path.name}]: missing {EXTENDEDAE_MIXINS_JSON}", file=sys.stderr)
            return 2, {}
        raw = zf.read(EXTENDEDAE_MIXINS_JSON).decode("utf-8")

    try:
        data = json.loads(raw)
    except Exception as exc:
        print(f"PRECOND_FAIL [{jar_path.name}]: invalid JSON in {EXTENDEDAE_MIXINS_JSON}: {exc}", file=sys.stderr)
        return 2, {}

    client = data.get("client")
    if not isinstance(client, list):
        print(f"PRECOND_FAIL [{jar_path.name}]: missing client list in {EXTENDEDAE_MIXINS_JSON}", file=sys.stderr)
        return 2, {}

    for req in MODERN_JEI_MIXINS:
        if req not in client:
            print(f"PRECOND_FAIL [{jar_path.name}]: missing required modern mixin {req}", file=sys.stderr)
            return 2, {}

    legacy_present = [m for m in LEGACY_JEI_MIXINS if m in client]
    if not legacy_present:
        print(f"OK_DATA {jar_path.name} :: {EXTENDEDAE_MIXINS_JSON}")
        return 0, {}
    if check_only:
        print(f"PENDING_DATA {jar_path.name} :: {EXTENDEDAE_MIXINS_JSON} (remove={len(legacy_present)})")
        return 1, {}

    data["client"] = [m for m in client if m not in LEGACY_JEI_MIXINS]
    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    print(f"PATCHED_DATA {jar_path.name} :: {EXTENDEDAE_MIXINS_JSON} (removed={len(legacy_present)})")
    return 0, {EXTENDEDAE_MIXINS_JSON: new_bytes}


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.19 Runtime Error & JEI Mixin Cleanups Patcher (MC 26.4)")
    ap.add_argument("--create", type=pathlib.Path)
    ap.add_argument("--ie", type=pathlib.Path)
    ap.add_argument("--supplementaries", type=pathlib.Path)
    ap.add_argument("--ae2", type=pathlib.Path)
    ap.add_argument("--asm-dir", type=str, default=None)
    ap.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=needs patch, 2=precondition fail")
    args = ap.parse_args()

    asm_targets = [
        ("create", args.create, CREATE_CLASSES),
        ("ie", args.ie, (IE_MATERIAL_HELPER_CLASS,)),
        ("supplementaries", args.supplementaries, (MOONLIGHT_PALETTE_CLASS,)),
    ]
    active_asm = [(t, p, c) for (t, p, c) in asm_targets if p is not None]
    if not active_asm and args.ae2 is None:
        print("ERROR: specify at least one target JAR flag", file=sys.stderr)
        return 2

    overall_pending = False

    with tempfile.TemporaryDirectory(prefix="v19_cleanups_") as tmp:
        work_dir = pathlib.Path(tmp)
        run_cp = ""
        if active_asm:
            asm_jars = find_asm_jars(args.asm_dir)
            run_cp = compile_java_patcher(work_dir, asm_jars)

        for target, jar_path, classes in active_asm:
            if not jar_path.is_file():
                print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
                return 2
            rc, repl = run_asm_target(jar_path, target, classes, work_dir, run_cp, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_pending = True
            elif not args.check and repl:
                rewrite_jar_deterministic(jar_path, jar_path, repl)
                print(f"SHA256 {jar_path.name} = {sha256_file(jar_path)}")

        if args.ae2 is not None:
            if not args.ae2.is_file():
                print(f"PRECOND_FAIL: JAR not found: {args.ae2}", file=sys.stderr)
                return 2
            rc, repl = process_ae2_legacy_jei_mixins(args.ae2, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_pending = True
            elif not args.check and repl:
                rewrite_jar_deterministic(args.ae2, args.ae2, repl)
                print(f"SHA256 {args.ae2.name} = {sha256_file(args.ae2)}")

    if args.check:
        return 1 if overall_pending else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
