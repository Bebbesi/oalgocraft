#!/usr/bin/env python3
"""p3t fix: JEED MC 26.4 ABI compatibility (ResourceManager$Selector, Hud.getMobEffectSprite, Component.visitUnbounded).

Root cause (v3 client boot run7 on nerv 2026-12-22):
  JEED inside `JEI-Suite-26.4.jar` was compiled against an earlier 26.x snapshot and still
  references three MC APIs that changed signature or owner in MC 26.4 (`26.4.0.32-beta`):
    1. `net/mehvahdjukaar/jeed/data/JEEDProviderManager.prepare(ResourceManager, ProfilerFiller)`
       calls `ResourceManager.listResources(String, Predicate)Map` via a `Predicate<Identifier>`
       lambda (`lambda$prepare$0`), throwing `NoSuchMethodError` during initial client resource
       reload and causing Minecraft to strip all resource packs and hang on a black screen.
       In MC 26.4, `ResourceManager.listResources` takes `ResourceManager$Selector` whose SAM is
       `boolean isIncluded(Identifier)`.
    2. `net/mehvahdjukaar/jeed/common/EffectRenderer.render(GuiGraphicsExtractor, MobEffectInstance,
       int, int, int, int)` calls `Gui.getMobEffectSprite(Holder)Identifier`.
       In MC 26.4, `getMobEffectSprite(Holder)` moved to `net/minecraft/client/gui/Hud`.
    3. `net/mehvahdjukaar/jeed/plugin/jei/display/EffectInfoRecipe.expandNewlines(Component)`
       calls `Component.visit(FormattedText$StyledContentConsumer, Style)Optional`.
       In MC 26.4, `FormattedText.visit(StyledContentConsumer, Style)` was renamed to
       `visitUnbounded(StyledContentConsumer, Style)`.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  1. In `JEEDProviderManager.prepare`, retarget the `LambdaMetafactory.metafactory`
     `InvokeDynamicInsnNode` from `test()Ljava/util/function/Predicate;` (erased SAM
     `(Ljava/lang/Object;)Z`) to `isIncluded()Lnet/minecraft/server/packs/resources/ResourceManager$Selector;`
     (SAM `(Lnet/minecraft/resources/Identifier;)Z`), update the following `ResourceManager.listResources`
     `INVOKEINTERFACE` descriptor to accept `ResourceManager$Selector`, and ensure the
     `ResourceManager$Selector` `InnerClassNode` entry is present.
  2. In `EffectRenderer.render`, redirect `INVOKESTATIC net/minecraft/client/gui/Gui.getMobEffectSprite`
     to `net/minecraft/client/gui/Hud.getMobEffectSprite`.
  3. In `EffectInfoRecipe.expandNewlines`, rename `INVOKEINTERFACE net/minecraft/network/chat/Component.visit`
     to `visitUnbounded`.
  Enforces strict bytecode preconditions (exit code 2 on mismatch), validates every patched class
  with `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves all
  `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_jeed_abi_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_jeed_abi_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchJeedAbi"
TARGETS = (
    "net/mehvahdjukaar/jeed/data/JEEDProviderManager",
    "net/mehvahdjukaar/jeed/common/EffectRenderer",
    "net/mehvahdjukaar/jeed/plugin/jei/display/EffectInfoRecipe",
)
MARKERS = {t + ".class" for t in TARGETS}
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
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJeedAbi {
    static final String JEED_PM = "net/mehvahdjukaar/jeed/data/JEEDProviderManager";
    static final String EFFECT_RENDERER = "net/mehvahdjukaar/jeed/common/EffectRenderer";
    static final String EFFECT_INFO_RECIPE = "net/mehvahdjukaar/jeed/plugin/jei/display/EffectInfoRecipe";

    static final String RM = "net/minecraft/server/packs/resources/ResourceManager";
    static final String SELECTOR = "net/minecraft/server/packs/resources/ResourceManager$Selector";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String PROFILER = "net/minecraft/util/profiling/ProfilerFiller";

    static final String PREPARE_DESC = "(L" + RM + ";L" + PROFILER + ";)Ljava/util/Map;";
    static final String OLD_LIST_DESC = "(Ljava/lang/String;Ljava/util/function/Predicate;)Ljava/util/Map;";
    static final String NEW_LIST_DESC = "(Ljava/lang/String;L" + SELECTOR + ";)Ljava/util/Map;";
    static final String OLD_INDY_DESC = "()Ljava/util/function/Predicate;";
    static final String NEW_INDY_DESC = "()L" + SELECTOR + ";";
    static final Type OBJ_PRED_TYPE = Type.getMethodType("(Ljava/lang/Object;)Z");
    static final Type ID_PRED_TYPE = Type.getMethodType("(L" + IDENTIFIER + ";)Z");
    static final String LMF_OWNER = "java/lang/invoke/LambdaMetafactory";

    static final String RENDER_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/world/effect/MobEffectInstance;IIII)V";
    static final String GUI = "net/minecraft/client/gui/Gui";
    static final String HUD = "net/minecraft/client/gui/Hud";
    static final String SPRITE_DESC = "(Lnet/minecraft/core/Holder;)L" + IDENTIFIER + ";";

    static final String EXPAND_DESC = "(Lnet/minecraft/network/chat/Component;)Ljava/util/List;";
    static final String COMPONENT = "net/minecraft/network/chat/Component";
    static final String VISIT_DESC = "(Lnet/minecraft/network/chat/FormattedText$StyledContentConsumer;Lnet/minecraft/network/chat/Style;)Ljava/util/Optional;";

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getPrevious() : null;
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static boolean isExpectedLambdaHandle(Object arg) {
        if (!(arg instanceof Handle h)) return false;
        return h.getTag() == Opcodes.H_INVOKESTATIC
                && h.getOwner().equals(JEED_PM)
                && h.getName().equals("lambda$prepare$0")
                && h.getDesc().equals(ID_PRED_TYPE.getDescriptor())
                && !h.isInterface();
    }

    static boolean isLmf(InvokeDynamicInsnNode indy) {
        return indy.bsm != null
                && indy.bsm.getTag() == Opcodes.H_INVOKESTATIC
                && indy.bsm.getOwner().equals(LMF_OWNER)
                && indy.bsm.getName().equals("metafactory")
                && indy.bsmArgs != null
                && indy.bsmArgs.length == 3
                && isExpectedLambdaHandle(indy.bsmArgs[1])
                && ID_PRED_TYPE.equals(indy.bsmArgs[2]);
    }

    static void ensureSelectorInnerClass(ClassNode c) {
        if (c.innerClasses == null) c.innerClasses = new ArrayList<>();
        for (InnerClassNode ic : c.innerClasses) {
            if (SELECTOR.equals(ic.name)) return;
        }
        c.innerClasses.add(new InnerClassNode(
                SELECTOR,
                RM,
                "Selector",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
    }

    static boolean patchProviderManager(ClassNode c) {
        int replaced = 0;
        int already = 0;
        boolean foundMethod = false;
        for (MethodNode m : c.methods) {
            if (!m.name.equals("prepare") || !m.desc.equals(PREPARE_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode x)
                        || x.getOpcode() != Opcodes.INVOKEINTERFACE
                        || !x.owner.equals(RM)
                        || !x.name.equals("listResources")) {
                    continue;
                }
                AbstractInsnNode prev = prevReal(x);
                if (x.desc.equals(OLD_LIST_DESC)) {
                    if (!(prev instanceof InvokeDynamicInsnNode indy)
                            || !indy.name.equals("test")
                            || !indy.desc.equals(OLD_INDY_DESC)
                            || !isLmf(indy)
                            || !OBJ_PRED_TYPE.equals(indy.bsmArgs[0])) {
                        throw new IllegalStateException("unexpected bytecode before Predicate listResources in " + c.name + "." + m.name);
                    }
                    indy.name = "isIncluded";
                    indy.desc = NEW_INDY_DESC;
                    indy.bsmArgs[0] = ID_PRED_TYPE;
                    x.desc = NEW_LIST_DESC;
                    ensureSelectorInnerClass(c);
                    replaced++;
                } else if (x.desc.equals(NEW_LIST_DESC)) {
                    if (!(prev instanceof InvokeDynamicInsnNode indy)
                            || !indy.name.equals("isIncluded")
                            || !indy.desc.equals(NEW_INDY_DESC)
                            || !isLmf(indy)
                            || !ID_PRED_TYPE.equals(indy.bsmArgs[0])) {
                        throw new IllegalStateException("unexpected bytecode before Selector listResources in " + c.name + "." + m.name);
                    }
                    already++;
                } else {
                    throw new IllegalStateException("unexpected listResources desc " + x.desc + " in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 listResources call in " + c.name + ".prepare, foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        return replaced > 0;
    }

    static boolean patchEffectRenderer(ClassNode c) {
        int replaced = 0;
        int already = 0;
        boolean foundMethod = false;
        for (MethodNode m : c.methods) {
            if (!m.name.equals("render") || !m.desc.equals(RENDER_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode x)
                        || x.getOpcode() != Opcodes.INVOKESTATIC
                        || !x.name.equals("getMobEffectSprite")
                        || !x.desc.equals(SPRITE_DESC)) {
                    continue;
                }
                if (x.owner.equals(GUI)) {
                    x.owner = HUD;
                    replaced++;
                } else if (x.owner.equals(HUD)) {
                    already++;
                } else {
                    throw new IllegalStateException("unexpected getMobEffectSprite owner " + x.owner + " in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 getMobEffectSprite call in " + c.name + ".render, foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        return replaced > 0;
    }

    static boolean patchEffectInfoRecipe(ClassNode c) {
        int replaced = 0;
        int already = 0;
        boolean foundMethod = false;
        for (MethodNode m : c.methods) {
            if (!m.name.equals("expandNewlines") || !m.desc.equals(EXPAND_DESC)) continue;
            foundMethod = true;
            for (AbstractInsnNode i : m.instructions.toArray()) {
                if (!(i instanceof MethodInsnNode x)
                        || x.getOpcode() != Opcodes.INVOKEINTERFACE
                        || !x.owner.equals(COMPONENT)
                        || !x.desc.equals(VISIT_DESC)) {
                    continue;
                }
                if (x.name.equals("visit")) {
                    x.name = "visitUnbounded";
                    replaced++;
                } else if (x.name.equals("visitUnbounded")) {
                    already++;
                } else {
                    throw new IllegalStateException("unexpected Component visit method " + x.name + " in " + c.name + "." + m.name);
                }
            }
        }
        if (!foundMethod || replaced + already != 1) {
            throw new IllegalStateException("expected exactly 1 Component.visit/visitUnbounded call in " + c.name + ".expandNewlines, foundMethod=" + foundMethod + " replaced=" + replaced + " already=" + already);
        }
        return replaced > 0;
    }

    static byte[] verifyAndWrite(ClassNode c) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        c.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checked = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checked, true), 0);
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(checked.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        List<String> targets = List.of(JEED_PM, EFFECT_RENDERER, EFFECT_INFO_RECIPE);
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : targets) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) {
                    throw new IllegalStateException("missing expected JEED target class " + cn + ".class in " + args[0]);
                }
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                boolean mod = switch (cn) {
                    case JEED_PM -> patchProviderManager(c);
                    case EFFECT_RENDERER -> patchEffectRenderer(c);
                    case EFFECT_INFO_RECIPE -> patchEffectInfoRecipe(c);
                    default -> throw new IllegalStateException("unexpected target " + cn);
                };
                if (!mod) continue;
                changed.put(en.getName(), verifyAndWrite(c));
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
                         capture_output=True, text=True)
    if res.returncode != 0:
        detail = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        raise RuntimeError(f"{HELPER} failed on {jar}: {detail}")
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
        print(f"ERROR: no JEED jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_jeed_") as td:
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
