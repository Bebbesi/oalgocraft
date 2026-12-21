#!/usr/bin/env python3
"""p3i: Fix Mantle LootTableInjection pool "main" -> "pool0" fallback on MC 26.4.

Root cause:
  In Forge 1.20.1, unnamed loot pools were named ``"main"``, ``"pool1"``, ``"pool2"``, ...
  regardless of pool count. In NeoForge 1.21+ / 26.4 (``CommonHooks.lootPoolsCodec``),
  single-pool tables still name pool 0 ``"main"``, but multi-pool tables name unnamed
  pools ``"pool0"``, ``"pool1"``, ``"pool2"``, ... instead of ``"main"``.
  Mantle's ``LootTableInjection$LootPoolInjection.inject(LootTable)`` only calls
  ``table.getPool(this.name)``, so all 12 Tinkers' Construct vanilla multi-pool chest
  injections targeting ``"main"`` fail to inject (``bastion_bridge``, ``bastion_treasure``,
  ``igloo_chest``, ``abandoned_mineshaft``, ``simple_dungeon``, ``spawn_bonus_chest``,
  ``pillager_outpost``, ``woodland_mansion``, ``end_city_treasure``, ``ruined_portal``,
  ``shipwreck_treasure``, ``nether_bridge``).

Fix (OW2 ASM + CheckClassAdapter + Analyzer<BasicVerifier>, content-matched, idempotent):
  Targets ``slimeknights/mantle/loot/LootTableInjection$LootPoolInjection.class``:
  1. Adds ``private static LootPool oalgo$resolvePool(LootTable table, String name)``:
     first calls ``table.getPool(name)``; only if that returns ``null`` AND
     ``"main".equals(name)``, falls back to ``table.getPool("pool0")``.
  2. In ``inject(Lnet/minecraft/world/level/storage/loot/LootTable;)V``, replaces the
     single ``invokevirtual LootTable.getPool(Ljava/lang/String;)LLootPool;`` call with
     ``invokestatic LootTableInjection$LootPoolInjection.oalgo$resolvePool(...)``
     (preserving exact stack height, local slots, and StackMapTable in ``inject``).

  Disjoint from ``patch_swarm_p3d_tcon_icon_atlas_26_4.py`` (which only touches
  ``SpriteElement.class``) — strictly commutative in both orders.

Usage:
  python -B patch_swarm_p3i_mantle_chest_loot_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3i_mantle_chest_loot_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TARGET_CLASS = "slimeknights/mantle/loot/LootTableInjection$LootPoolInjection.class"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMantleLootPoolMain implements Opcodes {
    private static final String OWNER = "slimeknights/mantle/loot/LootTableInjection$LootPoolInjection";
    private static final String LOOT_TABLE = "net/minecraft/world/level/storage/loot/LootTable";
    private static final String LOOT_POOL = "net/minecraft/world/level/storage/loot/LootPool";
    private static final String INJECT_DESC = "(L" + LOOT_TABLE + ";)V";
    private static final String GET_POOL_DESC = "(Ljava/lang/String;)L" + LOOT_POOL + ";";
    private static final String HELPER_NAME = "oalgo$resolvePool";
    private static final String HELPER_DESC = "(L" + LOOT_TABLE + ";Ljava/lang/String;)L" + LOOT_POOL + ";";

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path clsPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(clsPath);

        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }

        MethodNode injectMethod = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if ("inject".equals(mn.name) && INJECT_DESC.equals(mn.desc)) {
                injectMethod = mn;
            } else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (injectMethod == null) {
            throw new IllegalStateException("inject(LootTable)V not found in " + cn.name);
        }

        int unpatchedCalls = 0;
        int patchedCalls = 0;
        for (AbstractInsnNode insn = injectMethod.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == INVOKEVIRTUAL
                        && LOOT_TABLE.equals(min.owner)
                        && "getPool".equals(min.name)
                        && GET_POOL_DESC.equals(min.desc)) {
                    unpatchedCalls++;
                } else if (min.getOpcode() == INVOKESTATIC
                        && OWNER.equals(min.owner)
                        && HELPER_NAME.equals(min.name)
                        && HELPER_DESC.equals(min.desc)) {
                    patchedCalls++;
                }
            }
        }

        if (unpatchedCalls == 0 && patchedCalls == 1 && hasHelper) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (unpatchedCalls != 1) {
            throw new IllegalStateException(
                    "Unexpected LootTable.getPool call count in inject: unpatched="
                            + unpatchedCalls + " patched=" + patchedCalls + " hasHelper=" + hasHelper);
        }

        if (checkOnly) {
            System.out.println("NEEDS_PATCH:1");
            return;
        }

        // 1. Rewrite the single invokevirtual LootTable.getPool -> invokestatic oalgo$resolvePool
        for (AbstractInsnNode insn = injectMethod.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && min.getOpcode() == INVOKEVIRTUAL
                    && LOOT_TABLE.equals(min.owner)
                    && "getPool".equals(min.name)
                    && GET_POOL_DESC.equals(min.desc)) {
                min.setOpcode(INVOKESTATIC);
                min.owner = OWNER;
                min.name = HELPER_NAME;
                min.desc = HELPER_DESC;
                min.itf = false;
                break;
            }
        }

        // 2. Add private static LootPool oalgo$resolvePool(LootTable table, String name)
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    HELPER_NAME,
                    HELPER_DESC,
                    null,
                    null);
            InsnList il = helper.instructions;
            LabelNode lRet = new LabelNode();

            // LootPool pool = table.getPool(name);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LOOT_TABLE, "getPool", GET_POOL_DESC, false));
            il.add(new VarInsnNode(ASTORE, 2));

            // if (pool != null) return pool;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lRet));

            // if (!"main".equals(name)) return null;
            il.add(new LdcInsnNode("main"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            // pool = table.getPool("pool0");
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new LdcInsnNode("pool0"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LOOT_TABLE, "getPool", GET_POOL_DESC, false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lRet);
            il.add(new FrameNode(F_APPEND, 1, new Object[] { LOOT_POOL }, 0, null));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            helper.maxStack = 2;
            helper.maxLocals = 3;
            cn.methods.add(helper);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Self-verify with CheckClassAdapter + Analyzer<BasicVerifier>
        verifyClass(out);

        Files.write(clsPath, out);
        System.out.println("PATCHED:1");
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vcn = new ClassNode();
        cr.accept(vcn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def find_asm_classpath(explicit_dir: str | None) -> str:
    dirs: list[Path] = []
    if explicit_dir:
        dirs.append(Path(explicit_dir))
    for d in DEFAULT_ASM_DIRS:
        if d:
            dirs.append(Path(d))

    needed = ("asm-", "asm-tree-", "asm-analysis-", "asm-util-", "asm-commons-")
    for base in dirs:
        if not base.is_dir():
            continue
        jars: list[Path] = []
        for jar in sorted(base.rglob("*.jar")):
            name = jar.name.lower()
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            if any(name.startswith(pref) for pref in needed):
                jars.append(jar)
        if len(jars) >= 4:
            return os.pathsep.join(str(j) for j in jars)
    raise RuntimeError(
        "Could not locate OW2 ASM jars (asm, asm-tree, asm-analysis, asm-util). Pass --asm-dir."
    )


def compile_patcher(asm_cp: str, tmp: Path) -> str:
    src = tmp / "PatchMantleLootPoolMain.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        ["javac", "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return f"{tmp}{os.pathsep}{asm_cp}"


def is_mantle_jar(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path, "r") as z:
            return TARGET_CLASS in z.namelist()
    except zipfile.BadZipFile:
        return False


def discover_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            candidates = sorted(p.glob("*.jar"))
        elif p.is_file():
            candidates = [p]
        else:
            raise FileNotFoundError(f"Path not found: {raw}")
        for c in candidates:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_mantle_jar(rc):
                seen.add(rc)
                found.append(rc)
    return found


def rewrite_jar(jar_path: Path, new_class_bytes: bytes) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".p3i_mantle_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if SIG_RE.match(name):
                    continue
                if name == TARGET_CLASS:
                    zi = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, new_class_bytes)
                else:
                    data = zin.read(name)
                    zi = zipfile.ZipInfo(name, date_time=info.date_time)
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="p3i Mantle LootPoolInjection 'main' -> 'pool0' fallback patcher")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether Mantle jar needs patching")
    mode.add_argument("--apply", action="store_true", help="Apply bytecode patch in place")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM jars")
    ap.add_argument("paths", nargs="+", help="Mods directory or jar path(s)")
    args = ap.parse_args(argv)

    try:
        jars = discover_jars(args.paths)
        if not jars:
            print("ERROR: No Mantle jar containing LootTableInjection$LootPoolInjection found", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    pending = 0
    with tempfile.TemporaryDirectory(prefix="p3i_mantle_") as td:
        tmp = Path(td)
        try:
            cp = compile_patcher(asm_cp, tmp)
        except Exception as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2

        for jar in jars:
            cls_file = tmp / "LootPoolInjection.class"
            try:
                with zipfile.ZipFile(jar, "r") as z:
                    cls_file.write_bytes(z.read(TARGET_CLASS))
                flag = "--check" if args.check else "--apply"
                res = subprocess.run(
                    ["java", "-cp", cp, "PatchMantleLootPoolMain", flag, str(cls_file)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    raise RuntimeError(res.stderr.strip() or res.stdout.strip())
                out = res.stdout.strip()
            except Exception as e:
                print(f"ERROR: {jar.name}: {e}", file=sys.stderr)
                return 2

            if out == "ALREADY_PATCHED":
                print(f"ALREADY_PATCHED: {jar}")
            elif out.startswith("NEEDS_PATCH"):
                print(f"NEEDS_PATCH: {jar} ({out})")
                pending += 1
            elif out.startswith("PATCHED"):
                try:
                    rewrite_jar(jar, cls_file.read_bytes())
                except Exception as e:
                    print(f"ERROR: failed rewriting {jar}: {e}", file=sys.stderr)
                    return 2
                print(f"PATCHED: {jar} ({out})")
            else:
                print(f"ERROR: unexpected patcher output: {out}", file=sys.stderr)
                return 2

    return 1 if (args.check and pending > 0) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
