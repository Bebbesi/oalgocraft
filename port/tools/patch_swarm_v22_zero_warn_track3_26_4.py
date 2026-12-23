#!/usr/bin/env python3
"""Deterministic Zero-Warn Track 3 Patcher for OalgoCraft 26.4 (v22).

Eliminates startup/runtime log warnings across unlocked Track 3 JARs while
preserving all prior Wave 1/2/v5 patches, ZIP_STORED nested JiJ JARs, and
strict ASM safety (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only):

1. --target qol (QoL-Bundle-26.4.jar):
   - de/markusbordihn/easymobfarm/debug/DebugManager.checkForDebugLogging(String):
     Downgrades the 2 startup Logger.warn(...) calls ("Detected debug log level..."
     and "Adjusting log level...") to Logger.info(...) while preserving the
     enableDebugLevel(name, false) performance adjustment.
   - torchmaster.mixins.json: removes dead placeholder "refmap": "${mod_id}.refmap.json".

2. --target ae2 (AE2-Suite-26.4.jar):
   - io/github/lapis256/ae2_toggleable_view_cell/MixinPlugin.getRefMapperConfig():
     Returns null instead of "" so Sponge Mixin stops logging
     "Reference map '' for ae2_toggleable_view_cell.mixins.json could not be read".
   - gripe/_90/fulleng/mixin/Plugin.getRefMapperConfig():
     Returns null instead of "" so Sponge Mixin stops logging
     "Reference map '' for fulleng.mixins.json could not be read".
   - ae2lt.mixins.json: removes dead optional-compat entry "mmcr.PatternBatchPlanningMixin"
     (mmcr mod is not installed).
   - ae2lt.appflux.mixins.json: removes dead @Pseudo entry "EnergyHandlerTelemetryMixin"
     (EnergyHandler class was removed in MC 26.4 appflux).

3. --target alexscaves (AlexsCaves-Suite-26.4.jar):
   - alexscaves.mixins.json: removes dead optional-compat client entry
     "client.ChlorideDarknessMixin" (chloride mod is not installed).

4. --target goety (goety-3.2.3.jar):
   - goety.mixins.json: removes dead optional-compat entry
     "compat.SiphonEnchantmentMixin" (vanillatweaks mod is not installed).

5. --target arphex (arphex-26.4.jar):
   - arphex.attackbox_last_hit.mixins.json: removes dead "MobBattleStickMixin"
     (mobbattle mod is not installed).
   - arphex.gecko_pet_death_messages.mixins.json: removes dead client entry
     "IrisInsanityDimensionMixin" (targets removed 1.20 net.coderbot.iris.shaderpack.ShaderPack).

6. --target iris (iris-neoforge-1.12.5+mc26.4.1.jar):
   - mixins.iris.forge.json: removes 3 dead optional-compat client entries
     ("MixinGameClientEvents" -> cable_facades, "MixinGooBlock" -> justdirethings,
     "MixinRenderSPS" -> removed Mekanism BillboardingEffectRenderer).

Usage:
  python -B port/tools/patch_swarm_v22_zero_warn_track3_26_4.py \\
      --target <qol|ae2|alexscaves|goety|arphex|iris> (--check | --apply) <jar_path>

Exit codes: 0 ok/patched, 1 pending (--check), 2 error/wrong target.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ASM_TOOL_JAVA = r"""
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Track3AsmPatcher {
    private static final String LOG4J_LOGGER = "org/apache/logging/log4j/Logger";
    private static final String EMF_DEBUG_MGR = "de/markusbordihn/easymobfarm/debug/DebugManager";
    private static final String AE2_TVC_PLUGIN = "io/github/lapis256/ae2_toggleable_view_cell/MixinPlugin";
    private static final String FULLENG_PLUGIN = "gripe/_90/fulleng/mixin/Plugin";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Track3AsmPatcher <check|apply> <kind> <class_file>");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path path = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(path);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        if ("emf".equals(kind)) {
            if (!EMF_DEBUG_MGR.equals(cn.name)) {
                System.err.println("Unexpected class: " + cn.name);
                System.exit(2);
            }
            MethodNode target = findMethod(cn, "checkForDebugLogging", "(Ljava/lang/String;)V");
            if (target == null) {
                System.err.println("Missing checkForDebugLogging(String)V");
                System.exit(2);
            }
            int warnHits = 0;
            int infoHits = 0;
            for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode mi) {
                    if (LOG4J_LOGGER.equals(mi.owner)
                            && ("(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)
                                || "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc))) {
                        if ("warn".equals(mi.name)) {
                            warnHits++;
                            if ("apply".equals(mode)) {
                                mi.name = "info";
                            }
                        } else if ("info".equals(mi.name)) {
                            infoHits++;
                        }
                    }
                }
            }
            if ("check".equals(mode)) {
                if (warnHits == 0 && infoHits >= 2) {
                    System.out.println("PATCHED");
                    System.exit(0);
                }
                if (warnHits == 2) {
                    System.out.println("PENDING");
                    System.exit(1);
                }
                System.err.println("Unexpected DebugManager state: warnHits=" + warnHits + " infoHits=" + infoHits);
                System.exit(2);
            }
            if (warnHits == 0 && infoHits >= 2) {
                System.out.println("UNCHANGED");
                System.exit(0);
            }
            if (warnHits != 2) {
                System.err.println("Expected 2 warn calls in checkForDebugLogging, found " + warnHits);
                System.exit(2);
            }
            writeAndVerify(cn, path);
            System.out.println("APPLIED");
            System.exit(0);
        } else if ("refmap_null".equals(kind)) {
            if (!AE2_TVC_PLUGIN.equals(cn.name) && !FULLENG_PLUGIN.equals(cn.name)) {
                System.err.println("Unexpected class: " + cn.name);
                System.exit(2);
            }
            MethodNode target = findMethod(cn, "getRefMapperConfig", "()Ljava/lang/String;");
            if (target == null) {
                System.err.println("Missing getRefMapperConfig()Ljava/lang/String;");
                System.exit(2);
            }
            LdcInsnNode emptyLdc = null;
            boolean alreadyNull = false;
            for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && "".equals(ldc.cst)) {
                    emptyLdc = ldc;
                } else if (insn.getOpcode() == Opcodes.ACONST_NULL) {
                    alreadyNull = true;
                }
            }
            if ("check".equals(mode)) {
                if (emptyLdc == null && alreadyNull) {
                    System.out.println("PATCHED");
                    System.exit(0);
                }
                if (emptyLdc != null) {
                    System.out.println("PENDING");
                    System.exit(1);
                }
                System.err.println("Unexpected getRefMapperConfig body in " + cn.name);
                System.exit(2);
            }
            if (emptyLdc == null && alreadyNull) {
                System.out.println("UNCHANGED");
                System.exit(0);
            }
            if (emptyLdc == null) {
                System.err.println("Expected empty-string LDC in " + cn.name + ".getRefMapperConfig");
                System.exit(2);
            }
            target.instructions.set(emptyLdc, new InsnNode(Opcodes.ACONST_NULL));
            writeAndVerify(cn, path);
            System.out.println("APPLIED");
            System.exit(0);
        } else {
            System.err.println("Unknown kind: " + kind);
            System.exit(2);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static void writeAndVerify(ClassNode cn, Path outPath) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(outPath, out);
    }
}
"""

# Target specs:
# - class_patches: list of (entry_path, asm_kind)
# - json_remove_refmap: list of mixin_json_path (removes dead "refmap" key)
# - json_remove_entries: list of (mixin_json_path, section_key, entry_value)
TARGET_SPECS: dict[str, dict] = {
    "qol": {
        "required_entries": [
            "de/markusbordihn/easymobfarm/debug/DebugManager.class",
            "torchmaster.mixins.json",
        ],
        "class_patches": [
            ("de/markusbordihn/easymobfarm/debug/DebugManager.class", "emf"),
        ],
        "json_remove_refmap": [
            "torchmaster.mixins.json",
        ],
        "json_remove_entries": [],
    },
    "ae2": {
        "required_entries": [
            "io/github/lapis256/ae2_toggleable_view_cell/MixinPlugin.class",
            "gripe/_90/fulleng/mixin/Plugin.class",
            "ae2lt.mixins.json",
            "ae2lt.appflux.mixins.json",
        ],
        "class_patches": [
            ("io/github/lapis256/ae2_toggleable_view_cell/MixinPlugin.class", "refmap_null"),
            ("gripe/_90/fulleng/mixin/Plugin.class", "refmap_null"),
        ],
        "json_remove_refmap": [],
        "json_remove_entries": [
            ("ae2lt.mixins.json", "mixins", "mmcr.PatternBatchPlanningMixin"),
            ("ae2lt.appflux.mixins.json", "mixins", "EnergyHandlerTelemetryMixin"),
        ],
    },
    "alexscaves": {
        "required_entries": [
            "alexscaves.mixins.json",
        ],
        "class_patches": [],
        "json_remove_refmap": [],
        "json_remove_entries": [
            ("alexscaves.mixins.json", "client", "client.ChlorideDarknessMixin"),
        ],
    },
    "goety": {
        "required_entries": [
            "goety.mixins.json",
        ],
        "class_patches": [],
        "json_remove_refmap": [],
        "json_remove_entries": [
            ("goety.mixins.json", "mixins", "compat.SiphonEnchantmentMixin"),
        ],
    },
    "arphex": {
        "required_entries": [
            "arphex.attackbox_last_hit.mixins.json",
            "arphex.gecko_pet_death_messages.mixins.json",
        ],
        "class_patches": [],
        "json_remove_refmap": [],
        "json_remove_entries": [
            ("arphex.attackbox_last_hit.mixins.json", "mixins", "MobBattleStickMixin"),
            ("arphex.gecko_pet_death_messages.mixins.json", "client", "IrisInsanityDimensionMixin"),
        ],
    },
    "iris": {
        "required_entries": [
            "mixins.iris.forge.json",
        ],
        "class_patches": [],
        "json_remove_refmap": [],
        "json_remove_entries": [
            ("mixins.iris.forge.json", "client", "MixinGameClientEvents"),
            ("mixins.iris.forge.json", "client", "MixinGooBlock"),
            ("mixins.iris.forge.json", "client", "MixinRenderSPS"),
        ],
    },
}


def find_asm_jars() -> list[str]:
    roots = []
    gradle_home = os.environ.get("GRADLE_USER_HOME")
    if gradle_home:
        roots.append(Path(gradle_home) / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path(r"C:\oalgocraft\repo"))

    artifacts = ("asm", "asm-tree", "asm-util", "asm-analysis")
    found: dict[str, str] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for art in artifacts:
            if art in found:
                continue
            art_dir = root / art
            search_root = art_dir if art_dir.is_dir() else root
            pattern = str(search_root / "**" / f"{art}-9.*.jar")
            for cand in sorted(glob.glob(pattern, recursive=True), reverse=True):
                bn = os.path.basename(cand)
                prefix = f"{art}-"
                if bn.startswith(prefix) and "-sources" not in bn and "-javadoc" not in bn:
                    rest = bn[len(prefix) : -4]
                    if all(ch.isdigit() or ch == "." for ch in rest):
                        found[art] = cand
                        break
        if len(found) == len(artifacts):
            break
    if len(found) != len(artifacts):
        missing = [a for a in artifacts if a not in found]
        raise RuntimeError(f"Could not locate OW2 ASM 9.x jars: {missing}")
    return [found[a] for a in artifacts]


def compile_asm_tool(work_dir: Path, asm_jars: list[str]) -> str:
    src = work_dir / "Track3AsmPatcher.java"
    src.write_text(ASM_TOOL_JAVA, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(asm_jars + [str(work_dir)])
    res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac Track3AsmPatcher failed:\n{res.stdout}\n{res.stderr}")
    return cp


def run_asm_tool(cp: str, mode: str, kind: str, cls_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["java", "-cp", cp, "Track3AsmPatcher", mode, kind, str(cls_path)],
        capture_output=True,
        text=True,
    )


def strip_json_refmap(raw: bytes) -> tuple[bytes, bool]:
    obj = json.loads(raw.decode("utf-8-sig"))
    if "refmap" not in obj:
        return raw, False
    del obj["refmap"]
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), True


def remove_json_entries(raw: bytes, removals: list[tuple[str, str]]) -> tuple[bytes, bool]:
    obj = json.loads(raw.decode("utf-8-sig"))
    changed = False
    for section, entry in removals:
        arr = obj.get(section)
        if isinstance(arr, list) and entry in arr:
            obj[section] = [x for x in arr if x != entry]
            changed = True
    if not changed:
        return raw, False
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"), True


def rewrite_jar_preserving_structure(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".track3.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        for info in zin.infolist():
            data = replacements.get(info.filename, zin.read(info.filename))
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.external_attr = info.external_attr
            if info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                zi.compress_type = zipfile.ZIP_STORED
                zout.writestr(zi, data)
            else:
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compresslevel=6)
    os.replace(tmp_path, jar_path)


def verify_jar_basic(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"Corrupt zip entry: {bad}")
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP entries detected")
        bad_jij = [
            i.filename
            for i in infos
            if i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise ValueError(f"Nested JAR entries not ZIP_STORED: {bad_jij}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-Warn Track 3 Patcher for OalgoCraft 26.4.")
    parser.add_argument("--target", required=True, choices=sorted(TARGET_SPECS.keys()))
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    spec = TARGET_SPECS[args.target]
    try:
        with zipfile.ZipFile(args.jar, "r") as zf:
            names = set(zf.namelist())
            for req in spec["required_entries"]:
                if req not in names:
                    print(f"ERROR: {args.jar.name} missing required entry for --target {args.target}: {req}", file=sys.stderr)
                    return 2

            pending_items: list[str] = []
            replacements: dict[str, bytes] = {}

            # 1. Class bytecode patches (ASM COMPUTE_MAXS)
            if spec["class_patches"]:
                asm_jars = find_asm_jars()
                with tempfile.TemporaryDirectory() as td:
                    td_path = Path(td)
                    cp = compile_asm_tool(td_path, asm_jars)
                    for idx, (entry_path, kind) in enumerate(spec["class_patches"]):
                        cls_file = td_path / f"target_{idx}.class"
                        cls_file.write_bytes(zf.read(entry_path))
                        res = run_asm_tool(cp, "check" if args.check else "apply", kind, cls_file)
                        if args.check:
                            if res.returncode == 1:
                                pending_items.append(f"class:{entry_path}")
                            elif res.returncode != 0:
                                print(f"ERROR: ASM check failed on {entry_path}: {res.stderr.strip()}", file=sys.stderr)
                                return 2
                        else:
                            if res.returncode != 0:
                                print(f"ERROR: ASM apply failed on {entry_path}: {res.stderr.strip()}", file=sys.stderr)
                                return 2
                            if res.stdout.strip() == "APPLIED":
                                replacements[entry_path] = cls_file.read_bytes()

            # 2. Mixin JSON dead refmap removals
            for json_path in spec["json_remove_refmap"]:
                raw = replacements.get(json_path, zf.read(json_path))
                new_raw, changed = strip_json_refmap(raw)
                if changed:
                    pending_items.append(f"refmap:{json_path}")
                    replacements[json_path] = new_raw

            # 3. Mixin JSON dead optional-compat entry removals
            by_json: dict[str, list[tuple[str, str]]] = {}
            for json_path, section, entry in spec["json_remove_entries"]:
                by_json.setdefault(json_path, []).append((section, entry))
            for json_path, removals in by_json.items():
                raw = replacements.get(json_path, zf.read(json_path))
                new_raw, changed = remove_json_entries(raw, removals)
                if changed:
                    pending_items.append(f"mixin_entries:{json_path}")
                    replacements[json_path] = new_raw

        if args.check:
            if pending_items:
                print(f"PENDING [{args.target}] {args.jar.name}: {', '.join(pending_items)}")
                return 1
            print(f"PATCHED [{args.target}] {args.jar.name}")
            return 0

        if not replacements:
            print(f"ALREADY PATCHED [{args.target}] {args.jar.name}")
            return 0

        rewrite_jar_preserving_structure(args.jar, replacements)
        verify_jar_basic(args.jar)
        print(f"APPLIED [{args.target}] {args.jar.name}: updated {len(replacements)} entry(ies)")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
