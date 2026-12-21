#!/usr/bin/env python3
"""p3o fix for post-F3+T resource reload crashes in Mantle and LetsDo Foundation (MC 26.4).

Root causes (caught live on RTX 3070 client during in-game F3+T resource reload, #645/#647):
  1. **P0 Fatal Client Crash (`Mantle-26.4-1.11-port.5.jar`):**
     During an asynchronous in-game F3+T resource reload, `TextureAtlas.upload()` calls
     `clearTextureData()` -> `SpriteContents.close()` (freeing old `NativeImage` buffers)
     shortly before `ModelManager.apply()` swaps in the new `BlockStateModelSet` and
     `ItemModel`s. On rendered frames during that transition, Tinkers' Construct
     `MaterialBlockModel$DynamicMaterialBlockItemModel.update()` -> `bakeBlockTexture()`
     invokes `Mantle` `ColoredBlockModel.bakeModel()` ->
     `SpriteContents.computeTransparency(u0, v0, u1, v1)` -> `NativeImage.checkAllocated()`,
     throwing `IllegalStateException: Image is not allocated.` and crashing the client.
  2. **P2 Off-Thread Vulkan RenderPass Exception (`LetsDo-Suite-26.4.jar`):**
     `net.satisfy.foundation.client.armor.ArmorSetTooltips.append()` invokes
     `Minecraft.getInstance().font.getSplitter().splitLines(...)` unconditionally during
     `ItemTooltipEvent`. During F3+T, `SessionSearchTrees` fires `ItemStack.getTooltipLines()`
     on `Worker-Main-*` background threads; calling `StringSplitter.splitLines()` triggers
     `FontSet$DelayedBake.get()` -> `FrontendCommandEncoder.copyBufferToTexture()` off the
     Render thread while a Vulkan RenderPass is active, throwing
     `IllegalStateException: Close the existing render pass before performing additional commands`.

Fixes (idempotent, deterministic, content-matched, OW2 ASM 9.x + CheckClassAdapter +
BasicVerifier, strictly preserving all suite merges & EBS scopes):
  1. `slimeknights/mantle/client/model/util/ColoredBlockModel.class`:
     Adds `private static Transparency oalgo$safeComputeTransparency(SpriteContents, float, float, float, float)`
     catching `IllegalStateException` and falling back to the precomputed
     `SpriteContents.transparency()` field, and retargets `bakeModel`'s
     `SpriteContents.computeTransparency(FFFF)` call to this helper.
  2. `net/satisfy/foundation/client/armor/ArmorSetTooltips.class`:
     Adds `private static List oalgo$safeSplitBonusLines(FormattedText)` which returns
     `Collections.singletonList(bonus)` when `!Minecraft.getInstance().isSameThread()` (or
     `mc == null || mc.font == null`), and delegates to `mc.font.getSplitter().splitLines(bonus, 200, Style.EMPTY)`
     on the Render thread — preserving full search-tree tooltip indexing and identical
     in-game line-wrapped tooltips with zero off-thread font GPU baking.

Usage:
  python -B port/tools/patch_swarm_p3o_f3t_reload_safety_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3o_f3t_reload_safety_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

MANTLE_CLASS = "slimeknights/mantle/client/model/util/ColoredBlockModel.class"
LETSDO_CLASS = "net/satisfy/foundation/client/armor/ArmorSetTooltips.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchF3tReloadSafety {
    static final String MANTLE_OWNER = "slimeknights/mantle/client/model/util/ColoredBlockModel";
    static final String SPRITE_CONTENTS = "net/minecraft/client/renderer/texture/SpriteContents";
    static final String TRANSPARENCY_DESC = "Lcom/mojang/blaze3d/platform/Transparency;";
    static final String COMPUTE_TRANS_DESC = "(FFFF)" + TRANSPARENCY_DESC;
    static final String SAFE_TRANS_HELPER = "oalgo$safeComputeTransparency";
    static final String SAFE_TRANS_DESC = "(L" + SPRITE_CONTENTS + ";FFFF)" + TRANSPARENCY_DESC;

    static final String LETSDO_OWNER = "net/satisfy/foundation/client/armor/ArmorSetTooltips";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String FONT = "net/minecraft/client/gui/Font";
    static final String SPLITTER = "net/minecraft/client/StringSplitter";
    static final String FORMATTED_TEXT = "net/minecraft/network/chat/FormattedText";
    static final String STYLE = "net/minecraft/network/chat/Style";
    static final String SPLIT_LINES_DESC =
            "(L" + FORMATTED_TEXT + ";IL" + STYLE + ";)Ljava/util/List;";
    static final String SAFE_SPLIT_HELPER = "oalgo$safeSplitBonusLines";
    static final String SAFE_SPLIT_DESC = "(L" + FORMATTED_TEXT + ";)Ljava/util/List;";

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + check.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static boolean patchMantle(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        boolean hasHelper = false;
        int rawCalls = 0;
        int safeCalls = 0;
        for (MethodNode m : cn.methods) {
            if (SAFE_TRANS_HELPER.equals(m.name) && SAFE_TRANS_DESC.equals(m.desc)) {
                hasHelper = true;
                continue;
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && SPRITE_CONTENTS.equals(mi.owner)
                            && "computeTransparency".equals(mi.name)
                            && COMPUTE_TRANS_DESC.equals(mi.desc)) {
                        rawCalls++;
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                            && MANTLE_OWNER.equals(mi.owner)
                            && SAFE_TRANS_HELPER.equals(mi.name)
                            && SAFE_TRANS_DESC.equals(mi.desc)) {
                        safeCalls++;
                    }
                }
            }
        }
        if (rawCalls == 0 && hasHelper && safeCalls > 0) {
            return false;
        }
        if (rawCalls == 0) {
            throw new IllegalStateException(
                    "Unexpected ColoredBlockModel state: rawCalls=0, hasHelper=" + hasHelper + ", safeCalls=" + safeCalls);
        }
        if (!apply) {
            return true;
        }

        for (MethodNode m : cn.methods) {
            if (SAFE_TRANS_HELPER.equals(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && SPRITE_CONTENTS.equals(mi.owner)
                        && "computeTransparency".equals(mi.name)
                        && COMPUTE_TRANS_DESC.equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = MANTLE_OWNER;
                    mi.name = SAFE_TRANS_HELPER;
                    mi.desc = SAFE_TRANS_DESC;
                    mi.itf = false;
                }
            }
        }

        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    SAFE_TRANS_HELPER,
                    SAFE_TRANS_DESC,
                    null,
                    null);
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();

            helper.tryCatchBlocks.add(new TryCatchBlockNode(
                    lTryStart, lTryEnd, lCatch, "java/lang/IllegalStateException"));

            helper.instructions.add(lTryStart);
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 1));
            helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
            helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 3));
            helper.instructions.add(new VarInsnNode(Opcodes.FLOAD, 4));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, SPRITE_CONTENTS, "computeTransparency", COMPUTE_TRANS_DESC, false));
            helper.instructions.add(lTryEnd);
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));

            helper.instructions.add(lCatch);
            helper.instructions.add(new FrameNode(
                    Opcodes.F_NEW,
                    5,
                    new Object[] { SPRITE_CONTENTS, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT },
                    1,
                    new Object[] { "java/lang/IllegalStateException" }));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, SPRITE_CONTENTS, "transparency", "()" + TRANSPARENCY_DESC, false));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    static boolean patchLetsDo(Path clsPath, boolean apply) throws Exception {
        ClassNode cn = readClass(Files.readAllBytes(clsPath));
        boolean hasHelper = false;
        MethodNode append = null;
        for (MethodNode m : cn.methods) {
            if (SAFE_SPLIT_HELPER.equals(m.name) && SAFE_SPLIT_DESC.equals(m.desc)) {
                hasHelper = true;
            } else if ("append".equals(m.name)
                    && "(Lnet/satisfy/foundation/armor/ArmorSet;Ljava/util/List;)V".equals(m.desc)) {
                append = m;
            }
        }
        if (append == null) {
            throw new IllegalStateException("Missing ArmorSetTooltips.append(ArmorSet, List)V");
        }

        boolean hasSafeCall = false;
        MethodInsnNode getInstanceNode = null;
        FieldInsnNode getFontNode = null;
        MethodInsnNode getSplitterNode = null;
        IntInsnNode widthNode = null;
        FieldInsnNode emptyStyleNode = null;
        MethodInsnNode splitLinesNode = null;

        for (AbstractInsnNode n = append.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && LETSDO_OWNER.equals(mi.owner)
                        && SAFE_SPLIT_HELPER.equals(mi.name)
                        && SAFE_SPLIT_DESC.equals(mi.desc)) {
                    hasSafeCall = true;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && SPLITTER.equals(mi.owner)
                        && "splitLines".equals(mi.name)
                        && SPLIT_LINES_DESC.equals(mi.desc)) {
                    splitLinesNode = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && FONT.equals(mi.owner)
                        && "getSplitter".equals(mi.name)
                        && ("()L" + SPLITTER + ";").equals(mi.desc)) {
                    AbstractInsnNode p1 = prevReal(mi.getPrevious());
                    AbstractInsnNode p0 = (p1 != null) ? prevReal(p1.getPrevious()) : null;
                    if (p1 instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETFIELD
                            && MINECRAFT.equals(fi.owner)
                            && "font".equals(fi.name)
                            && ("L" + FONT + ";").equals(fi.desc)
                            && p0 instanceof MethodInsnNode gi
                            && gi.getOpcode() == Opcodes.INVOKESTATIC
                            && MINECRAFT.equals(gi.owner)
                            && "getInstance".equals(gi.name)
                            && ("()L" + MINECRAFT + ";").equals(gi.desc)) {
                        getInstanceNode = gi;
                        getFontNode = fi;
                        getSplitterNode = mi;
                    }
                }
            }
        }

        if (splitLinesNode == null && hasHelper && hasSafeCall) {
            return false;
        }
        if (splitLinesNode == null || getInstanceNode == null || getFontNode == null || getSplitterNode == null) {
            throw new IllegalStateException(
                    "Unexpected ArmorSetTooltips.append shape: split=" + (splitLinesNode != null)
                            + ", prefix=" + (getSplitterNode != null) + ", hasSafe=" + hasSafeCall);
        }

        AbstractInsnNode s1 = prevReal(splitLinesNode.getPrevious());
        AbstractInsnNode s0 = (s1 != null) ? prevReal(s1.getPrevious()) : null;
        if (s1 instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && STYLE.equals(fi.owner)
                && "EMPTY".equals(fi.name)
                && ("L" + STYLE + ";").equals(fi.desc)
                && s0 instanceof IntInsnNode ii
                && ii.getOpcode() == Opcodes.SIPUSH
                && ii.operand == 200) {
            widthNode = ii;
            emptyStyleNode = fi;
        } else {
            throw new IllegalStateException("Unexpected arguments before StringSplitter.splitLines in ArmorSetTooltips");
        }

        if (!apply) {
            return true;
        }

        // Remove `Minecraft.getInstance().font.getSplitter()` before translatable component
        append.instructions.remove(getInstanceNode);
        append.instructions.remove(getFontNode);
        append.instructions.remove(getSplitterNode);
        // Remove `200, Style.EMPTY` and replace `splitLines` with `oalgo$safeSplitBonusLines(FormattedText)`
        append.instructions.remove(widthNode);
        append.instructions.remove(emptyStyleNode);
        splitLinesNode.setOpcode(Opcodes.INVOKESTATIC);
        splitLinesNode.owner = LETSDO_OWNER;
        splitLinesNode.name = SAFE_SPLIT_HELPER;
        splitLinesNode.desc = SAFE_SPLIT_DESC;
        splitLinesNode.itf = false;

        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    SAFE_SPLIT_HELPER,
                    SAFE_SPLIT_DESC,
                    null,
                    null);
            LabelNode lFallback = new LabelNode();

            // Minecraft mc = Minecraft.getInstance();
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // if (mc == null || mc.font == null || !mc.isSameThread()) goto lFallback;
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "font", "L" + FONT + ";"));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isSameThread", "()Z", false));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
            // return mc.font.getSplitter().splitLines(bonus, 200, Style.EMPTY);
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "font", "L" + FONT + ";"));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, FONT, "getSplitter", "()L" + SPLITTER + ";", false));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 200));
            helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, STYLE, "EMPTY", "L" + STYLE + ";"));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, SPLITTER, "splitLines", SPLIT_LINES_DESC, false));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            // lFallback: return Collections.singletonList(bonus);
            helper.instructions.add(lFallback);
            helper.instructions.add(new FrameNode(
                    Opcodes.F_NEW,
                    2,
                    new Object[] { FORMATTED_TEXT, MINECRAFT },
                    0,
                    new Object[0]));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/Collections", "singletonList",
                    "(Ljava/lang/Object;)Ljava/util/List;", false));
            helper.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(helper);
        }

        Files.write(clsPath, writeAndVerify(cn));
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <mantle|letsdo> <check|apply> <classFile>");
        }
        String kind = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            throw new IllegalArgumentException("Mode must be check or apply");
        }
        boolean changed;
        if ("mantle".equals(kind)) {
            changed = patchMantle(Path.of(args[2]), apply);
        } else if ("letsdo".equals(kind)) {
            changed = patchLetsDo(Path.of(args[2]), apply);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
        System.out.println(changed ? "1" : "0");
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs: list[str] = []
    if explicit:
        dirs.append(explicit)
    if os.environ.get("ASM_DIR"):
        dirs.append(os.environ["ASM_DIR"])
    dirs.extend(DEFAULT_ASM_DIRS)
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        jars: dict[str, Path] = {}
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        needed = ("core", "tree", "util", "analysis")
        if all(k in jars for k in needed):
            return os.pathsep.join(str(jars[k]) for k in needed)
    raise FileNotFoundError(f"Missing OW2 ASM 9.x jars (core/tree/util/analysis) in {dirs}")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("JAVAC") or shutil.which("javac")
    java = os.environ.get("JAVA") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    roots = [Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")]
    if os.environ.get("JAVA_HOME"):
        roots.insert(0, Path(os.environ["JAVA_HOME"]))
    for root in roots:
        if not root.is_dir():
            continue
        for bin_dir in [
            root / "bin",
            *sorted(root.glob("jdk-25*/bin"), reverse=True),
            *sorted(root.glob("jdk-21*/bin"), reverse=True),
        ]:
            jc = bin_dir / ("javac.exe" if os.name == "nt" else "javac")
            jv = bin_dir / ("java.exe" if os.name == "nt" else "java")
            if jc.is_file() and jv.is_file():
                return str(jc), str(jv)
    raise FileNotFoundError("Could not locate javac/java (set JAVAC/JAVA)")


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_jdk()
    src = tmp / "PatchF3tReloadSafety.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run([javac, "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def classify_jar(jar_path: Path) -> list[tuple[str, str]]:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return []
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            hits: list[tuple[str, str]] = []
            if MANTLE_CLASS in names:
                hits.append(("mantle", MANTLE_CLASS))
            if LETSDO_CLASS in names:
                hits.append(("letsdo", LETSDO_CLASS))
            return hits
    except zipfile.BadZipFile:
        return []


def collect_targets(paths: list[str]) -> list[tuple[Path, list[tuple[str, str]]]]:
    out: list[tuple[Path, list[tuple[str, str]]]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            hits = classify_jar(c)
            if hits:
                seen.add(rc)
                out.append((c, hits))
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


def process_jar(jar_path: Path, hits: list[tuple[str, str]], java: str, cp: str, apply: bool, tmp: Path) -> int:
    tag = abs(hash(str(jar_path))) % 1000000
    notes: list[str] = []
    replacements: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as z:
        for kind, entry in hits:
            cls_file = tmp / f"{kind}_{tag}.class"
            cls_file.write_bytes(z.read(entry))
            mode = "apply" if apply else "check"
            res = subprocess.run(
                [java, "-cp", cp, "PatchF3tReloadSafety", kind, mode, str(cls_file)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"PatchF3tReloadSafety({kind}) failed on {jar_path}:\n{res.stdout}\n{res.stderr}")
            if int(res.stdout.strip()) == 1:
                notes.append(f"guard_{kind}")
                if apply:
                    replacements[entry] = cls_file.read_bytes()

    if not notes:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3o_f3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} ({', '.join(notes)})")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Mantle / LetsDo-Suite jar path(s)")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Mantle / LetsDo Foundation jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3o_f3t_") as td:
            java, cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j, hits in targets:
                r = process_jar(j, hits, java, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
