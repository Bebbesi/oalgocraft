#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for macabre-26.4.jar
Blood Moon dimension-scoped chat broadcast.

Fixes MacabreBloodMoon.set(MinecraftServer, boolean) broadcasting
"A Blood Moon rises.." / "The Blood Moon wanes.." to all players across every
dimension via PlayerList.broadcastSystemMessage, even though MacabreBloodMoon
onTick, buffMobs, and MacabreBloodMoonClient HUD tint only apply inside
macabre:the_pit.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes, ZERO COMPUTE_FRAMES):
- com/curseforge/macabrefix/MacabreBloodMoon:
  - Adds private static oalgo$broadcastToThePit(PlayerList, Component, boolean)
    which iterates playerList.getPlayers() and calls
    player.sendSystemMessage(component, overlay) only for players currently in
    THE_PIT (THE_PIT.equals(player.level().dimension())).
  - Replaces the single PlayerList.broadcastSystemMessage(Component, boolean)
    call in set(MinecraftServer, boolean) with INVOKESTATIC
    oalgo$broadcastToThePit.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/curseforge/macabrefix/MacabreBloodMoon.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21MacabreBloodMoonDimPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String BM_REL = "com/curseforge/macabrefix/MacabreBloodMoon.class";
    static final String BM_OWNER = "com/curseforge/macabrefix/MacabreBloodMoon";

    static final String PL_OWNER = "net/minecraft/server/players/PlayerList";
    static final String SP_OWNER = "net/minecraft/server/level/ServerPlayer";
    static final String SL_OWNER = "net/minecraft/server/level/ServerLevel";
    static final String LVL_OWNER = "net/minecraft/world/level/Level";
    static final String COMP_OWNER = "net/minecraft/network/chat/Component";
    static final String RK_OWNER = "net/minecraft/resources/ResourceKey";
    static final String SRV_OWNER = "net/minecraft/server/MinecraftServer";

    static final String HELPER_NAME = "oalgo$broadcastToThePit";
    static final String HELPER_DESC = "(L" + PL_OWNER + ";L" + COMP_OWNER + ";Z)V";
    static final String BROADCAST_DESC = "(L" + COMP_OWNER + ";Z)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21MacabreBloodMoonDimPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int rc = processBloodMoon(inDir, outDir, checkOnly);
        if (rc == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);
        if (checkOnly) {
            if (rc == RC_OK) {
                System.out.println("CHECK_OK: MacabreBloodMoon already patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: bm=" + rc);
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static int processBloodMoon(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inDir.resolve(BM_REL));
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!hasField(cn, "THE_PIT", "L" + RK_OWNER + ";")) {
            System.err.println("PRECOND_FAIL: MacabreBloodMoon.THE_PIT field missing");
            return RC_PRECOND_FAIL;
        }

        MethodNode setM = findMethod(cn, "set", "(L" + SRV_OWNER + ";Z)V");
        if (setM == null) {
            System.err.println("PRECOND_FAIL: MacabreBloodMoon.set(MinecraftServer, boolean) missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        List<MethodInsnNode> origCalls = new ArrayList<>();
        int patchedCalls = 0;

        for (AbstractInsnNode n = setM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && PL_OWNER.equals(mi.owner)
                    && "broadcastSystemMessage".equals(mi.name)
                    && BROADCAST_DESC.equals(mi.desc)) {
                    origCalls.add(mi);
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC
                    && BM_OWNER.equals(mi.owner)
                    && HELPER_NAME.equals(mi.name)
                    && HELPER_DESC.equals(mi.desc)) {
                    patchedCalls++;
                }
            }
        }

        if (hasHelper && patchedCalls == 1 && origCalls.isEmpty()) {
            return RC_OK;
        }
        if (hasHelper || patchedCalls > 0 || origCalls.size() != 1) {
            System.err.println("PRECOND_FAIL: unexpected MacabreBloodMoon.set state (hasHelper="
                + hasHelper + ", patchedCalls=" + patchedCalls + ", origCalls=" + origCalls.size() + ")");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        setM.instructions.set(
            origCalls.get(0),
            new MethodInsnNode(Opcodes.INVOKESTATIC, BM_OWNER, HELPER_NAME, HELPER_DESC, false)
        );
        cn.methods.add(buildBroadcastHelper());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(BM_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
    }

    static MethodNode buildBroadcastHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        InsnList ins = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (playerList == null) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // Iterator it = playerList.getPlayers().iterator();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PL_OWNER, "getPlayers", "()Ljava/util/List;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // while (it.hasNext()) {
        ins.add(lLoop);
        ins.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[]{PL_OWNER, COMP_OWNER, Opcodes.INTEGER, "java/util/Iterator"},
            0,
            new Object[]{}
        ));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // ServerPlayer player = (ServerPlayer) it.next();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, SP_OWNER));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // ServerLevel lvl = player.level();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP_OWNER, "level", "()L" + SL_OWNER + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // if (THE_PIT.equals(lvl.dimension())) player.sendSystemMessage(component, overlay);
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, BM_OWNER, "THE_PIT", "L" + RK_OWNER + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LVL_OWNER, "dimension", "()L" + RK_OWNER + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SP_OWNER, "sendSystemMessage", BROADCAST_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lRet);
        ins.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[]{PL_OWNER, COMP_OWNER, Opcodes.INTEGER},
            0,
            new Object[]{}
        ));
        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21MacabreBloodMoonDimPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch macabre-26.4.jar MacabreBloodMoon chat broadcast to scope to macabre:the_pit."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to macabre-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_macabre_bm_dim_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21MacabreBloodMoonDimPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
