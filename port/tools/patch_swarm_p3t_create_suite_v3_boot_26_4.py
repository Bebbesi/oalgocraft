#!/usr/bin/env python3
"""p3t fix: the v1.0.16 v3 Create suite does not load (two mixins of the Deployer library, bundled with Extra Gauges).

Root cause (v3 client boot test 2026-12-22, then an offline run of the FML class transformer over every mixin target):
  1. "Mixin apply for mod create failed deployer.mixins.json:ValueSettingsScreenMixin ... Invalid descriptor on
     @Inject::mouseReleased(DDI...CallbackInfoReturnable;)V! Expected (Lnet/minecraft/client/input/MouseButtonEvent;...)".
     Two injectors kept the old arguments: Create's ValueSettingsScreen overrides mouseReleased(MouseButtonEvent) and
     keyReleased(KeyEvent) in 26.4. (mouseClicked/mouseDragged are fine: CreateAbstractSimiScreen still forwards to the old forms.)
  2. "Critical injection failure: Argument modifier method renderPath(...) in deployer.mixins.json:FactoryPanelRendererMixin
     ... (0/1) succeeded. Scanned 0 target(s)", with the suppressed "Failed to validate sugar @Local(name = "connectionSprite")
     SuperByteBuffer". The local variable in FactoryPanelRenderer.renderPath is a CreateSuperByteBuffer and MixinExtras
     compares the type exactly.
  3. Not fatal, once per mod id of the suite: "Failed to load plugin com.oierbravo...KubeJS...Plugin from source create:
     ClassNotFoundException". The 26.4 ports of Mechanicals, Create Sifter and Create Mechanical Extruder have no KubeJS
     plugin class, but kubejs.plugins.txt still lists them; KubeJS reads that file once per mod declared in the jar.

Fix (idempotent, OW2 ASM 9.x): both injectors take the 26.4 event object and use it directly (position, button and key come
  from the event); the renderPath argument modifier captures a CreateSuperByteBuffer (it implements SuperByteBuffer, the body
  is unchanged); the three plugin lines are removed only while their class is missing. Jars are found by content, not by name.

Usage:
  python -B patch_swarm_p3t_create_suite_v3_boot_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_create_suite_v3_boot_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchCreateSuiteV3Boot"
MARKERS = {
    "net/liukrast/deployer/lib/mixin/ValueSettingsScreenMixin.class",
    "net/liukrast/deployer/lib/mixin/FactoryPanelRendererMixin.class",
}
PLUGIN_LIST = "kubejs.plugins.txt"
STALE_PLUGINS = {
    "com.oierbravo.mechanicals.compat.kubejs.MechanicalsJsPlugin",
    "com.oierbravo.createsifter.compat.kubejs.KubeJSCreatesifterPlugin",
    "com.oierbravo.create_mechanical_extruder.compat.kubejs.KubeJSCreateMechanicalExtruderPlugin",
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

public final class PatchCreateSuiteV3Boot {
    static final String MIXIN = "net/liukrast/deployer/lib/mixin/";
    static final String VSS = MIXIN + "ValueSettingsScreenMixin", FPR = MIXIN + "FactoryPanelRendererMixin";
    static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    static final String MOUSE = "net/minecraft/client/input/MouseButtonEvent", KEY = "net/minecraft/client/input/KeyEvent";
    static final String SBB = "net/createmod/catnip/api/client/render/SuperByteBuffer", CSBB = "com/simibubi/create/foundation/render/CreateSuperByteBuffer";

    static RuntimeException unexpected(String what) { return new IllegalStateException("unexpected bytecode: " + what); }

    static MethodNode handler(ClassNode c, String name, String targetMethod, String annotation) {
        MethodNode hit = null;
        for (MethodNode m : c.methods) {
            if (!m.name.equals(name) || m.visibleAnnotations == null) continue;
            for (AnnotationNode a : m.visibleAnnotations) {
                if (!a.desc.equals(annotation) || !List.of(targetMethod).equals(a.values.get(a.values.indexOf("method") + 1))) continue;
                if (hit != null) throw unexpected("two handlers " + c.name + "." + name);
                hit = m;
            }
        }
        if (hit == null) throw unexpected("no handler " + c.name + "." + name);
        return hit;
    }

    /** Replaces the old unpacked arguments of an injector by the event object. accessors: old local index -> event getter. */
    static boolean takeEvent(ClassNode c, String name, String oldArgs, String event, int oldCir, Map<Integer, String> accessors) {
        MethodNode m = handler(c, name, name, "Lorg/spongepowered/asm/mixin/injection/Inject;");
        String to = "(L" + event + ";L" + CIR + ";)V";
        if (m.desc.equals(to)) return false;
        if (!m.desc.equals("(" + oldArgs + "L" + CIR + ";)V")) throw unexpected(c.name + "." + name + m.desc);
        m.desc = to;
        m.signature = null;
        m.localVariables = null;
        m.parameters = null;
        int rebuilt = 0;
        for (AbstractInsnNode i = m.instructions.getFirst(), next; i != null; i = next) {
            next = i.getNext();
            if (i instanceof FrameNode f) {
                if (!f.local.equals(oldFrame(c, oldArgs))) throw unexpected("frame " + f.local + " in " + name);
                f.local = new ArrayList<>(List.of(c.name, event, CIR));
            } else if (i.getOpcode() == Opcodes.NEW && ((TypeInsnNode) i).desc.equals(event)) {
                // "new Event(old arguments)" becomes the event itself
                AbstractInsnNode p = i;
                while (!(p instanceof MethodInsnNode x && x.owner.equals(event) && x.name.equals("<init>"))) {
                    AbstractInsnNode q = p.getNext();
                    if (q == null || p instanceof JumpInsnNode) throw unexpected("event constructor in " + name);
                    m.instructions.remove(p);
                    p = q;
                }
                next = p.getNext();
                m.instructions.set(p, new VarInsnNode(Opcodes.ALOAD, 1));
                rebuilt++;
            } else if (i instanceof VarInsnNode v && v.var != 0) {
                if (v.var == oldCir && v.getOpcode() == Opcodes.ALOAD) { v.var = 2; continue; }
                String getter = accessors.get(v.var);
                if (getter == null || v.getOpcode() >= Opcodes.ISTORE) throw unexpected("local " + v.var + " in " + name);
                m.instructions.insertBefore(v, new VarInsnNode(Opcodes.ALOAD, 1));
                m.instructions.set(v, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, event, getter, v.getOpcode() == Opcodes.DLOAD ? "()D" : "()I", false));
            }
        }
        if (rebuilt != 1) throw unexpected(rebuilt + " rebuilt events in " + name);
        return true;
    }
    static List<Object> oldFrame(ClassNode c, String args) {
        List<Object> l = new ArrayList<>(List.of(c.name));
        for (char t : args.toCharArray()) l.add(t == 'D' ? Opcodes.DOUBLE : Opcodes.INTEGER);
        l.add(CIR);
        return l;
    }

    static boolean captureCreateBuffer(ClassNode c) {
        MethodNode m = null;
        for (MethodNode x : c.methods) if (x.name.equals("renderPath") && x.desc.startsWith("(I") && x.desc.endsWith(")I")) {
            if (m != null) throw unexpected("two renderPath argument modifiers");
            m = x;
        }
        if (m == null || m != handler(c, "renderPath", "renderPath", "Lorg/spongepowered/asm/mixin/injection/ModifyArg;")) throw unexpected("renderPath argument modifier");
        if (m.desc.endsWith("L" + CSBB + ";)I")) return false;
        if (!m.desc.endsWith("L" + SBB + ";)I")) throw unexpected("renderPath" + m.desc);
        Type[] args = Type.getArgumentTypes(m.desc);
        int slot = args.length - 1;
        for (Type t : args) if (t.getSize() != 1) throw unexpected("wide argument in renderPath");
        m.desc = m.desc.substring(0, m.desc.length() - ("L" + SBB + ";)I").length()) + "L" + CSBB + ";)I";
        m.signature = null;
        for (AbstractInsnNode i : m.instructions) {
            if (i instanceof FrameNode f) { if (f.local.size() > slot && SBB.equals(f.local.get(slot))) f.local.set(slot, CSBB); }
            else if (i instanceof VarInsnNode v && v.var == slot && v.getOpcode() != Opcodes.ALOAD) throw unexpected("store to local " + slot);
        }
        if (m.localVariables != null) for (LocalVariableNode l : m.localVariables) if (l.index == slot) l.desc = "L" + CSBB + ";";
        return true;
    }

    static boolean patch(ClassNode c) {
        if (c.name.equals(FPR)) return captureCreateBuffer(c);
        boolean mouse = takeEvent(c, "mouseReleased", "DDI", MOUSE, 6, Map.of(1, "x", 3, "y", 5, "button"));
        return takeEvent(c, "keyReleased", "III", KEY, 4, Map.of()) | mouse;
    }

    // args: jar outDir [apply]   prints: "SITES n", "M entry"
    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : List.of(VSS, FPR)) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) throw unexpected("missing " + cn);
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                if (!patch(c)) continue;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                c.accept(cw);
                new ClassReader(cw.toByteArray()).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                changed.put(en.getName(), cw.toByteArray());
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent()); Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""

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
    missing = [k for k in ("core", "tree", "util", "analysis", "commons") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis", "commons"))


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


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
            def put(name, data, date_time, attr, stored):
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr,
                    info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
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


def without_stale_plugins(jar: Path) -> bytes | None:
    """The plugin list without the lines whose class is not in the jar, or None when nothing has to change."""
    with zipfile.ZipFile(jar) as z:
        names = set(z.namelist())
        if PLUGIN_LIST not in names:
            return None
        old = z.read(PLUGIN_LIST).decode("utf-8")
    keep = [ln for ln in old.splitlines(keepends=True)
            if not (ln.split() and ln.split()[0] in STALE_PLUGINS and ln.split()[0].replace(".", "/") + ".class" not in names)]
    new = "".join(keep)
    return None if new == old else new.encode("utf-8")


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True)
    if res.returncode:
        raise RuntimeError(f"{jar}: {res.stderr.strip()}")
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    plugins = without_stale_plugins(jar)
    if sites == 0 and plugins is None:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es), stale KubeJS plugin lines: {'yes' if plugins is not None else 'no'})")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    if plugins is not None:
        replace[PLUGIN_LIST] = plugins
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} entries)")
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
        print(f"ERROR: no Create suite jar with the Deployer mixins in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_create_") as td:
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
