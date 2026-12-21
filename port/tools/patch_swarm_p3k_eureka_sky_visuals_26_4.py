#!/usr/bin/env python3
"""p3k: Fix MC 26.4 GUI AbstractMethodErrors (Eureka, Sky Aesthetics) & 6 missing model textures.

Fixes (strictly commutative with all other swarm patchers — zero entry overlap with
p3h_deeperdarker_fossil_height, p3i_deeperdarker_trims, or any other p3* tool):

  1. ``eureka-26.4-ported.jar`` (ASM, 1 class):
     - ``org/valkyrienskies/eureka/gui/shiphelm/ShipHelmButton`` defines legacy 4-arg
       ``extractWidgetRenderState(GuiGraphicsExtractor, int, int, float)V`` but misses MC 26.4's
       abstract 1-arg ``AbstractWidget.extractWidgetRenderState(GuiGraphicsExtractor)V``.
     - Adds 1-arg bridge delegating to ``this.extractWidgetRenderState(extractor, 0, 0, 0.0f)``.

  2. ``sky_aesthetics-neoforge-26.4-2.1.4.jar`` (ASM, 3 classes):
     - ``ColorButton``: adds 1-arg ``extractContents(GuiGraphicsExtractor)V`` -> ``(g, 0, 0, 0.0f)``.
     - ``ColorSwatchWidget``: adds 1-arg ``extractWidgetRenderState(GuiGraphicsExtractor)V`` -> ``(g, 0, 0, 0.0f)``.
     - ``FormList$Row``: adds 2-arg ``extractContent(GuiGraphicsExtractor, boolean)V`` -> ``(g, 0, 0, hovered, 0.0f)``.

  3. ``deeperdarker-neoforge-26.4-1.4.1.jar`` (data-only, 1 model):
     - ``assets/deeperdarker/models/item/gloomslate_pot.json``: updates ``"particle"`` from
       off-atlas ``deeperdarker:entity/gloomslate_pot/gloomslate_pot_side`` (on custom
       ``gloomslate_pot`` atlas) to block-atlas ``deeperdarker:block/gloomslate``.

  4. ``AdvancedAE-26.4.0.jar`` (data-only, 5 models):
     - ``assets/advanced_ae/models/part/quantum_crafter_terminal_on.json``: adds missing
       ``"particle": "advanced_ae:part/quantum_crafter_terminal_medium"``.
     - ``assets/advanced_ae/models/block/{reaction_chamber,reaction_chamber_on}.json``:
       replaces ``"#missing"`` face texture references with ``"#5"`` (``reaction_chamber_sides``).
     - ``assets/advanced_ae/models/block/crafting/{quantum_core,quantum_core_formed_on}.json``:
       replaces ``"#missing"`` face texture references with ``"#0"`` (``crafting/quantum_core``).

Usage:
  python -B patch_swarm_p3k_eureka_sky_visuals_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3k_eureka_sky_visuals_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

EUREKA_CLS = "org/valkyrienskies/eureka/gui/shiphelm/ShipHelmButton.class"
SKY_COLOR_BUTTON_CLS = "fr/tathan/sky_aesthetics/client/screens/editor/widgets/ColorButton.class"
SKY_COLOR_SWATCH_CLS = "fr/tathan/sky_aesthetics/client/screens/editor/widgets/ColorSwatchWidget.class"
SKY_FORM_ROW_CLS = "fr/tathan/sky_aesthetics/client/screens/editor/widgets/FormList$Row.class"

DD_POT_MODEL = "assets/deeperdarker/models/item/gloomslate_pot.json"
DD_OLD_PARTICLE = "deeperdarker:entity/gloomslate_pot/gloomslate_pot_side"
DD_NEW_PARTICLE = "deeperdarker:block/gloomslate"
DD_NEW_PNG = "assets/deeperdarker/textures/block/gloomslate.png"

AAE_TERMINAL_ON = "assets/advanced_ae/models/part/quantum_crafter_terminal_on.json"
AAE_TERMINAL_PARTICLE = "advanced_ae:part/quantum_crafter_terminal_medium"
AAE_TERMINAL_PNG = "assets/advanced_ae/textures/part/quantum_crafter_terminal_medium.png"
AAE_MISSING_FIXES = {
    "assets/advanced_ae/models/block/reaction_chamber.json": "#5",
    "assets/advanced_ae/models/block/reaction_chamber_on.json": "#5",
    "assets/advanced_ae/models/block/crafting/quantum_core.json": "#0",
    "assets/advanced_ae/models/block/crafting/quantum_core_formed_on.json": "#0",
}

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchGuiBridges implements Opcodes {
    private static final String GGE = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;";

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, false), 0);
        for (MethodNode mn : check.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(check.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path p = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        String methodName;
        String newDesc;
        String oldDesc;
        int access;
        boolean hasHoveredBool = false;

        switch (mode) {
            case "widget1" -> {
                methodName = "extractWidgetRenderState";
                newDesc = "(" + GGE + ")V";
                oldDesc = "(" + GGE + "IIF)V";
                access = ACC_PROTECTED;
            }
            case "button1" -> {
                methodName = "extractContents";
                newDesc = "(" + GGE + ")V";
                oldDesc = "(" + GGE + "IIF)V";
                access = ACC_PROTECTED;
            }
            case "row2" -> {
                methodName = "extractContent";
                newDesc = "(" + GGE + "Z)V";
                oldDesc = "(" + GGE + "IIZF)V";
                access = ACC_PUBLIC;
                hasHoveredBool = true;
            }
            default -> throw new IllegalArgumentException("unknown mode: " + mode);
        }

        if (hasMethod(cn, methodName, newDesc)) {
            System.out.println("0");
            return;
        }
        if (!hasMethod(cn, methodName, oldDesc)) {
            throw new IllegalStateException("legacy method " + methodName + oldDesc + " not found in " + cn.name);
        }

        MethodNode bridge = new MethodNode(access, methodName, newDesc, null, null);
        InsnList il = bridge.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_0));
        if (hasHoveredBool) {
            il.add(new VarInsnNode(ILOAD, 2));
        }
        il.add(new InsnNode(FCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, methodName, oldDesc, false));
        il.add(new InsnNode(RETURN));
        bridge.maxStack = hasHoveredBool ? 6 : 5;
        bridge.maxLocals = hasHoveredBool ? 3 : 2;
        cn.methods.add(bridge);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(p, out);
        System.out.println("1");
    }
}
"""


def dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def run_asm_bridge(cp: str, tmp: Path, z: zipfile.ZipFile, cls_path: str, mode: str) -> bytes | None:
    if cls_path not in z.namelist():
        raise RuntimeError(f"expected class missing: {cls_path}")
    fname = cls_path.replace("/", "_")
    cfile = tmp / fname
    cfile.write_bytes(z.read(cls_path))
    res = subprocess.run(
        ["java", "-cp", cp, "PatchGuiBridges", mode, str(cfile)],
        capture_output=True,
        text=True,
        check=True,
    )
    if res.stdout.strip() == "1":
        return cfile.read_bytes()
    return None


def plan_eureka(z: zipfile.ZipFile, cp: str, tmp: Path) -> dict[str, bytes]:
    patched = run_asm_bridge(cp, tmp, z, EUREKA_CLS, "widget1")
    return {EUREKA_CLS: patched} if patched is not None else {}


def plan_sky_aesthetics(z: zipfile.ZipFile, cp: str, tmp: Path) -> dict[str, bytes]:
    changes: dict[str, bytes] = {}
    for cls_path, mode in (
        (SKY_COLOR_BUTTON_CLS, "button1"),
        (SKY_COLOR_SWATCH_CLS, "widget1"),
        (SKY_FORM_ROW_CLS, "row2"),
    ):
        patched = run_asm_bridge(cp, tmp, z, cls_path, mode)
        if patched is not None:
            changes[cls_path] = patched
    return changes


def plan_deeperdarker(z: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(z.namelist())
    if DD_POT_MODEL not in names:
        raise RuntimeError(f"missing {DD_POT_MODEL}")
    if DD_NEW_PNG not in names:
        raise RuntimeError(f"missing {DD_NEW_PNG}")
    obj = json.loads(z.read(DD_POT_MODEL).decode("utf-8-sig"))
    tex = obj.get("textures")
    if isinstance(tex, dict) and tex.get("particle") == DD_OLD_PARTICLE:
        obj["textures"] = {**tex, "particle": DD_NEW_PARTICLE}
        return {DD_POT_MODEL: dump_json(obj)}
    return {}


def plan_advanced_ae(z: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}

    if AAE_TERMINAL_ON not in names:
        raise RuntimeError(f"missing {AAE_TERMINAL_ON}")
    if AAE_TERMINAL_PNG not in names:
        raise RuntimeError(f"missing {AAE_TERMINAL_PNG}")
    term = json.loads(z.read(AAE_TERMINAL_ON).decode("utf-8-sig"))
    tex = term.get("textures") or {}
    if "particle" not in tex:
        term["textures"] = {**tex, "particle": AAE_TERMINAL_PARTICLE}
        changes[AAE_TERMINAL_ON] = dump_json(term)

    for mpath, replacement in AAE_MISSING_FIXES.items():
        if mpath not in names:
            raise RuntimeError(f"missing {mpath}")
        obj = json.loads(z.read(mpath).decode("utf-8-sig"))
        key = replacement[1:]
        if key not in (obj.get("textures") or {}):
            raise RuntimeError(f"replacement texture slot {replacement} missing in {mpath}")
        changed = False
        for el in obj.get("elements") or []:
            faces = el.get("faces")
            if not isinstance(faces, dict):
                continue
            for fd in faces.values():
                if isinstance(fd, dict) and fd.get("texture") == "#missing":
                    fd["texture"] = replacement
                    changed = True
        if changed:
            changes[mpath] = dump_json(obj)

    return changes


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        names = [os.path.basename(j) for j in jars]
        has_core = any(n.startswith("asm-") and "tree" not in n and "util" not in n and "analysis" not in n for n in names)
        has_tree = any(n.startswith("asm-tree-") for n in names)
        has_util = any(n.startswith("asm-util-") for n in names)
        has_analysis = any(n.startswith("asm-analysis-") for n in names)
        if has_core and has_tree and has_util and has_analysis:
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm, asm-tree, asm-util, asm-analysis) not found; pass --asm-dir (searched {dirs})")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3k_vis_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            for path in sorted(set(changes) - seen):
                zi = zipfile.ZipInfo(path, date_time=ENTRY_TIME)
                zi.external_attr = 0o644 << 16
                put(zout, zi, changes[path], zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def detect_kind(jar: Path) -> str | None:
    try:
        with zipfile.ZipFile(jar) as z:
            ns = set(z.namelist())
    except zipfile.BadZipFile:
        return None
    if EUREKA_CLS in ns:
        return "eureka"
    if SKY_COLOR_BUTTON_CLS in ns and SKY_COLOR_SWATCH_CLS in ns and SKY_FORM_ROW_CLS in ns:
        return "sky_aesthetics"
    if DD_POT_MODEL in ns:
        return "deeperdarker"
    if AAE_TERMINAL_ON in ns:
        return "advanced_ae"
    return None


def collect_targets(paths: list[str]) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for cand in cands:
            resolved = cand.resolve()
            if resolved in seen:
                continue
            kind = detect_kind(cand)
            if kind is not None:
                seen.add(resolved)
                out.append((kind, cand))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or target jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: no p3k target jars found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        with tempfile.TemporaryDirectory(prefix="p3k_vis_") as td:
            tmp = Path(td)
            asm_cp_full: str | None = None
            if any(kind in ("eureka", "sky_aesthetics") for kind, _ in targets):
                asm_cp = find_asm_cp(args.asm_dir)
                src = tmp / "PatchGuiBridges.java"
                src.write_text(ASM_HELPER, encoding="utf-8")
                subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
                asm_cp_full = f"{tmp}{os.pathsep}{asm_cp}"

            for kind, jar in targets:
                with zipfile.ZipFile(jar) as z:
                    if kind == "eureka":
                        assert asm_cp_full is not None
                        changes = plan_eureka(z, asm_cp_full, tmp)
                    elif kind == "sky_aesthetics":
                        assert asm_cp_full is not None
                        changes = plan_sky_aesthetics(z, asm_cp_full, tmp)
                    elif kind == "deeperdarker":
                        changes = plan_deeperdarker(z)
                    else:
                        changes = plan_advanced_ae(z)

                for path, data in changes.items():
                    if path.endswith(".json"):
                        json.loads(data)

                if not changes:
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} ({len(changes)} entries pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, changes)
                    print(f"PATCHED: {jar} ({len(changes)} entries)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
