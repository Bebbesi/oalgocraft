#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher eliminating server-side
ClientEvents references in hexerei-26.4.jar (MC 26.4 dedicated server crash fix).

Root cause:
  CrowEntity.tick() (5 sites) and OwlEntity.tick() (10 sites) directly invoke
  net/joefoxe/hexerei/event/ClientEvents.getClientTicks[WithoutPartial]()F on the
  dedicated server, triggering NoClassDefFoundError on client-only classes
  (ResolvableModel / BlockTintSource) whenever a Crow or Owl ticks near a player.
  Five additional server-reachable utility/item classes (HexereiUtil, CandleItem,
  CofferItem, MixingCauldronItem, WitchArmorItem) also invoke
  ClientEvents.getClientTicks()F for rainbow dye color cycling.

Fix:
  - CrowEntity.tick() (5 sites) & OwlEntity.tick() (10 sites):
    Replace ClientEvents.getClientTicks[WithoutPartial]()F with
    (float) this.tickCount (via private static float oalgo$entityTicks(Entity)
    or direct aload_0 / getfield tickCount / i2f).
  - HexereiUtil (5 sites), CandleItem (1), CofferItem (1),
    MixingCauldronItem (1), WitchArmorItem (1):
    Replace ClientEvents.getClientTicks()F with private static float
    oalgo$safeClientTicks() returning (float) ((System.currentTimeMillis() / 50L) & 0xFFFFFL).
  - Rebuilds constant pools cleanly without ClassReader copy so zero dead
    ClientEvents references remain in any of the 7 server-reachable classes.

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
    "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity.class",
    "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity.class",
    "net/joefoxe/hexerei/util/HexereiUtil.class",
    "net/joefoxe/hexerei/item/custom/CandleItem.class",
    "net/joefoxe/hexerei/item/custom/CofferItem.class",
    "net/joefoxe/hexerei/item/custom/MixingCauldronItem.class",
    "net/joefoxe/hexerei/item/custom/WitchArmorItem.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21HexereiServerDistPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CLIENT_EVENTS = "net/joefoxe/hexerei/event/ClientEvents";
    static final String ENTITY_HELPER = "oalgo$entityTicks";
    static final String WALL_HELPER = "oalgo$safeClientTicks";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21HexereiServerDistPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        pending += patchEntityTick(
                inDir, outDir,
                "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity.class",
                5, checkOnly);
        pending += patchEntityTick(
                inDir, outDir,
                "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity.class",
                10, checkOnly);
        pending += patchStaticTicks(
                inDir, outDir,
                "net/joefoxe/hexerei/util/HexereiUtil.class",
                "getDyeColorNamed", "(Ljava/lang/String;II)Lnet/minecraft/world/item/DyeColor;",
                5, checkOnly);
        pending += patchStaticTicks(
                inDir, outDir,
                "net/joefoxe/hexerei/item/custom/CandleItem.class",
                "getDyeColorNamed", "(Ljava/lang/String;)I",
                1, checkOnly);
        pending += patchStaticTicks(
                inDir, outDir,
                "net/joefoxe/hexerei/item/custom/CofferItem.class",
                "getDyeColorNamed", "(Ljava/lang/String;)I",
                1, checkOnly);
        pending += patchStaticTicks(
                inDir, outDir,
                "net/joefoxe/hexerei/item/custom/MixingCauldronItem.class",
                "getDyeColorNamed", "(Ljava/lang/String;)I",
                1, checkOnly);
        pending += patchStaticTicks(
                inDir, outDir,
                "net/joefoxe/hexerei/item/custom/WitchArmorItem.class",
                "getColor", "(Lnet/minecraft/world/item/ItemStack;)I",
                1, checkOnly);

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClassCleanCP(Path outDir, String rel, ClassNode cn) throws Exception {
        // Fresh ClassWriter (no ClassReader copy) strips dead ClientEvents CP entries
        // while preserving existing StackMapTable frames verbatim.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isClientTicksCall(AbstractInsnNode insn) {
        return insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals(CLIENT_EVENTS)
                && (mi.name.equals("getClientTicksWithoutPartial") || mi.name.equals("getClientTicks"))
                && mi.desc.equals("()F");
    }

    private static int patchEntityTick(
            Path inDir, Path outDir, String rel, int expectedSites, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (tick == null) {
            System.err.println("PRECOND_FAIL: " + rel + " missing tick()V");
            System.exit(RC_PRECOND_FAIL);
        }

        String helperDesc = "()F";
        boolean hasHelper = findMethod(cn, ENTITY_HELPER, helperDesc) != null;
        List<MethodInsnNode> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isClientTicksCall(insn)) {
                rawSites.add((MethodInsnNode) insn);
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(cn.name)
                    && mi.name.equals(ENTITY_HELPER)
                    && mi.desc.equals(helperDesc)) {
                patchedSites++;
            }
        }

        // Also ensure no other method in the entity class still calls ClientEvents
        for (MethodNode mn : cn.methods) {
            if (mn == tick) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi && mi.owner.equals(CLIENT_EVENTS)) {
                    System.err.println("PRECOND_FAIL: unexpected ClientEvents call in " + rel + "." + mn.name);
                    System.exit(RC_PRECOND_FAIL);
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: " + rel + " unexpected ClientEvents sites (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // private float oalgo$entityTicks() { return (float) this.tickCount; }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, ENTITY_HELPER, helperDesc, null, null);
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tickCount", "I"));
        hi.add(new InsnNode(Opcodes.I2F));
        hi.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(helper);

        for (MethodInsnNode mi : rawSites) {
            InsnList repl = new InsnList();
            repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
            repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, ENTITY_HELPER, helperDesc, false));
            tick.instructions.insertBefore(mi, repl);
            tick.instructions.remove(mi);
        }

        writeClassCleanCP(outDir, rel, cn);
        return 1;
    }

    private static int patchStaticTicks(
            Path inDir, Path outDir, String rel,
            String methodName, String methodDesc,
            int expectedSites, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: " + rel + " missing " + methodName + methodDesc);
            System.exit(RC_PRECOND_FAIL);
        }

        String helperDesc = "()F";
        boolean hasHelper = findMethod(cn, WALL_HELPER, helperDesc) != null;
        List<MethodInsnNode> rawSites = new ArrayList<>();
        int patchedSites = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (isClientTicksCall(insn)) {
                rawSites.add((MethodInsnNode) insn);
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(cn.name)
                    && mi.name.equals(WALL_HELPER)
                    && mi.desc.equals(helperDesc)) {
                patchedSites++;
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: " + rel + "." + methodName + " unexpected ClientEvents sites (raw="
                    + rawSites.size() + ", patched=" + patchedSites + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        // private static float oalgo$safeClientTicks() {
        //     return (float) ((System.currentTimeMillis() / 50L) & 0xFFFFFL);
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, WALL_HELPER, helperDesc, null, null);
        InsnList hi = helper.instructions;
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        hi.add(new LdcInsnNode(50L));
        hi.add(new InsnNode(Opcodes.LDIV));
        hi.add(new LdcInsnNode(0xFFFFFL));
        hi.add(new InsnNode(Opcodes.LAND));
        hi.add(new InsnNode(Opcodes.L2F));
        hi.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(helper);

        for (MethodInsnNode mi : rawSites) {
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, WALL_HELPER, helperDesc, false));
        }

        writeClassCleanCP(outDir, rel, cn);
        return 1;
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        jh = pathlib.Path(java_home) / "bin"
        exe = ".exe" if os.name == "nt" else ""
        javac = jh / f"javac{exe}"
        java = jh / f"java{exe}"
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("javac/java not found; set JAVA_HOME or PATH")
    return javac, java


def collect_asm_cp(asm_dir: pathlib.Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    asm_jars = [str(p) for p in jars if "asm" in p.name.lower()]
    if not asm_jars:
        raise RuntimeError(f"No OW2 ASM jars found under {asm_dir}")
    return os.pathsep.join(asm_jars)


def compile_java_patcher(tmp_dir: pathlib.Path, asm_cp: str, javac: str) -> None:
    src = tmp_dir / "V21HexereiServerDistPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: list[tuple[str, zipfile.ZipInfo, bytes]] = []
        seen: set[str] = set()
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements[name] if name in replacements else zin.read(name)
            entries.append((name, zi, data))
        for name, data in replacements.items():
            if name not in seen:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                entries.append((name, zi, data))
        entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for name, orig_zi, data in entries:
                out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                is_dir = name.endswith("/")
                is_nested_jar = name.startswith("META-INF/jars/") and name.endswith(".jar")
                if is_dir or is_nested_jar or orig_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                out_zi.external_attr = orig_zi.external_attr
                zout.writestr(out_zi, data)

    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"ZIP integrity check failed on {jar_path}: bad entry {bad}")
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.21 Hexerei Dedicated-Server ClientEvents Patcher (MC 26.4)")
    ap.add_argument("--asm-dir", type=pathlib.Path, required=True, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("--hexerei-jar", type=pathlib.Path, required=True, help="Path to hexerei-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0=patched, 1=needs patch, 2=precondition mismatch)")
    args = ap.parse_args()

    jar_path = args.hexerei_jar
    if not jar_path.is_file():
        print(f"[PRECOND_FAIL] missing JAR: {jar_path}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="v21_hexerei_dist_") as td:
        tmp_dir = pathlib.Path(td)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"[PRECOND_FAIL] {jar_path.name}: missing {rel}", file=sys.stderr)
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        javac, java_exe = find_java_tools()
        asm_cp = collect_asm_cp(args.asm_dir)
        compile_java_patcher(tmp_dir, asm_cp, javac)
        cp = f"{tmp_dir}{os.pathsep}{asm_cp}"

        mode = "check" if args.check else "apply"
        res = subprocess.run(
            [java_exe, "-cp", cp, "V21HexereiServerDistPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2
        if args.check:
            return res.returncode
        if res.returncode != 0:
            print(f"[ERROR] java patcher failed: rc={res.returncode}", file=sys.stderr)
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched = out_dir / rel
            if patched.is_file():
                replacements[rel] = patched.read_bytes()

        if replacements:
            rewrite_jar_deterministic(jar_path, replacements)
            print(f"[PATCHED] {jar_path.name} ({len(replacements)} class(es)) sha256={sha256_file(jar_path)}")
        else:
            print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
