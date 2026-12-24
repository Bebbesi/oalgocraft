#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen ClientWorldgen.attempt (#2917).

Fixes live multiplayer SeedGen worldgen fingerprint mismatch:
  "Seed Renderer is not sharing this world with <player>: the same mods, but different
   worldgen data (here <serverHash>, there <clientHash>); data packs missing there: none, extra there: none"

Root cause in mobius.seedrenderer.dh.ClientWorldgen.attempt(boolean, boolean):
- `ClientWorldgen.attempt` opens a `PackRepository` via `ServerPacksSource.createVanillaTrustedRepository()`,
  calls `repo.reload()`, and then blindly selects EVERY available pack via:
      repo.setSelected(repo.getAvailableIds());
- That enables all ~14 optional/feature packs that are DISABLED by default on a real server
  (e.g. `minecart_improvements`, `redstone_experiments`, `trade_rebalance`,
  `mod/aether:packs/ruined_portal`, `mod/forbidden_arcanus:data/forbidden_arcanus/datapacks/preview`,
  etc.), polluting `Registries.PLACED_FEATURE` / `BIOME` / `NOISE_SETTINGS` on the client and
  producing a different SHA-256 worldgen fingerprint than the dedicated server.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS):
Replaces:
    repo.reload();
    repo.setSelected(repo.getAvailableIds());
with:
    MinecraftServer.configurePackRepository(repo, WorldDataConfiguration.DEFAULT, false, false);
so `ClientWorldgen` selects the exact same default pack set & order as a dedicated server
(vanilla + required/auto-added mod datapacks under `FeatureFlags.DEFAULT_FLAGS`, excluding
disabled optional/feature packs). Zero new branches or stackmap frames required.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
TARGET_CLASS = "mobius/seedrenderer/dh/ClientWorldgen.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchSeedGenClientWorldgenPacks {
    private static final String TARGET_NAME = "attempt";
    private static final String TARGET_DESC = "(ZZ)Lnet/minecraft/core/RegistryAccess$Frozen;";
    private static final String REPO_OWNER = "net/minecraft/server/packs/repository/PackRepository";
    private static final String SERVER_OWNER = "net/minecraft/server/MinecraftServer";
    private static final String WDC_OWNER = "net/minecraft/world/level/WorldDataConfiguration";
    private static final String CONFIGURE_DESC =
        "(Lnet/minecraft/server/packs/repository/PackRepository;Lnet/minecraft/world/level/WorldDataConfiguration;ZZ)Lnet/minecraft/world/level/WorldDataConfiguration;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        boolean alreadyPatched = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && SERVER_OWNER.equals(mi.owner)
                    && "configurePackRepository".equals(mi.name)
                    && CONFIGURE_DESC.equals(mi.desc)) {
                alreadyPatched = true;
                break;
            }
        }

        // Match original sequence:
        //   aload repoVar
        //   invokevirtual PackRepository.reload()V
        //   aload repoVar
        //   aload repoVar
        //   invokevirtual PackRepository.getAvailableIds()Ljava/util/Collection;
        //   invokevirtual PackRepository.setSelected(Ljava/util/Collection;)V
        AbstractInsnNode seqStart = null;
        AbstractInsnNode seqEnd = null;
        int repoVar = -1;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD) {
                AbstractInsnNode n2 = nextReal(v1.getNext());
                if (!(n2 instanceof MethodInsnNode mReload)
                        || mReload.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !REPO_OWNER.equals(mReload.owner)
                        || !"reload".equals(mReload.name)
                        || !"()V".equals(mReload.desc)) continue;
                AbstractInsnNode n3 = nextReal(n2.getNext());
                if (!(n3 instanceof VarInsnNode v3) || v3.getOpcode() != Opcodes.ALOAD || v3.var != v1.var) continue;
                AbstractInsnNode n4 = nextReal(n3.getNext());
                if (!(n4 instanceof VarInsnNode v4) || v4.getOpcode() != Opcodes.ALOAD || v4.var != v1.var) continue;
                AbstractInsnNode n5 = nextReal(n4.getNext());
                if (!(n5 instanceof MethodInsnNode mAvail)
                        || mAvail.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !REPO_OWNER.equals(mAvail.owner)
                        || !"getAvailableIds".equals(mAvail.name)
                        || !"()Ljava/util/Collection;".equals(mAvail.desc)) continue;
                AbstractInsnNode n6 = nextReal(n5.getNext());
                if (!(n6 instanceof MethodInsnNode mSel)
                        || mSel.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !REPO_OWNER.equals(mSel.owner)
                        || !"setSelected".equals(mSel.name)
                        || !"(Ljava/util/Collection;)V".equals(mSel.desc)) continue;

                seqStart = v1;
                seqEnd = mSel;
                repoVar = v1.var;
                break;
            }
        }

        if (!alreadyPatched && seqStart == null) {
            System.err.println("PATTERN_NOT_FOUND");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched && seqStart == null) {
                System.out.println("ALREADY_PATCHED ClientWorldgen.attempt");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH ClientWorldgen.attempt");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched && seqStart == null) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED ClientWorldgen.attempt");
                System.exit(0);
            }

            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, repoVar));
            repl.add(new FieldInsnNode(Opcodes.GETSTATIC, WDC_OWNER, "DEFAULT", "L" + WDC_OWNER + ";"));
            repl.add(new InsnNode(Opcodes.ICONST_0));
            repl.add(new InsnNode(Opcodes.ICONST_0));
            repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SERVER_OWNER, "configurePackRepository", CONFIGURE_DESC, false));
            repl.add(new InsnNode(Opcodes.POP));

            target.instructions.insertBefore(seqStart, repl);
            AbstractInsnNode cur = seqStart;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                if (cur.getOpcode() >= 0) {
                    target.instructions.remove(cur);
                }
                if (cur == seqEnd) break;
                cur = nxt;
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED ClientWorldgen.attempt");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="sg_cw_packs_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchSeedGenClientWorldgenPacks.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSeedGenClientWorldgenPacks", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
