#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen ClientWorldgen (#2947).

Fixes live multiplayer SeedGen worldgen data fingerprint mismatch (server 6241255f2081b8c9
vs client 98738a539fbfb4b0):

Root cause:
- `Lithostitched` (`Worldgen-Suite-26.4.jar`, used by Tectonic/Terralith/etc.) applies its
  `worldgen_modifier`s (which mutate `Registries.NOISE_SETTINGS` / `DENSITY_FUNCTION` in-place)
  inside `DedicatedServerMixin` / `IntegratedServerMixin` ->
  `LithostitchedInternalHooks.onServerAboutToStart` -> `ModifierManager.applyModifiers(RegistryAccess, Registry<LevelStem>)`.
- On a client joining a multiplayer server, `ClientWorldgen.attempt` loads registries directly
  via `RegistryDataLoader.load(...)` without a `MinecraftServer`, so `ModifierManager.applyModifiers`
  never runs on the client registries. Consequently, `SeedSharing.fingerprintOf` hashes unmodified
  `NOISE_SETTINGS` on the client vs Lithostitched-modified `NOISE_SETTINGS` on the dedicated server.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Adds private static helper `ClientWorldgen.oalgo$applyLithostitchedModifiers(RegistryAccess, Registry)`
  that reflectively invokes `dev.worldgen.lithostitched.impl.worldgen.modifier.internal.ModifierManager.applyModifiers(RegistryAccess, Registry)`
  (gracefully ignoring `ClassNotFoundException` if Lithostitched is absent).
- Calls `oalgo$applyLithostitchedModifiers(loaded, ClientWorldgen.stems)` right before returning
  from `ClientWorldgen.attempt(boolean, boolean)` (zero stackmap changes in `attempt`).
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

public class PatchSeedGenLithostitched {
    private static final String OWNER = "mobius/seedrenderer/dh/ClientWorldgen";
    private static final String TARGET_NAME = "attempt";
    private static final String TARGET_DESC = "(ZZ)Lnet/minecraft/core/RegistryAccess$Frozen;";
    private static final String HELPER_NAME = "oalgo$applyLithostitchedModifiers";
    private static final String HELPER_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;)V";
    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String LOGGER_OWNER = "mobius/seedrenderer/SeedRenderer";

    private static MethodNode buildHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchCnf = new LabelNode();
        LabelNode catchAny = new LabelNode();
        LabelNode retLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchCnf, "java/lang/ClassNotFoundException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAny, "java/lang/Throwable"));

        InsnList insns = mn.instructions;
        // if (access == null) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

        insns.add(tryStart);
        // Class<?> cls = Class.forName("dev.worldgen.lithostitched.impl.worldgen.modifier.internal.ModifierManager");
        insns.add(new LdcInsnNode("dev.worldgen.lithostitched.impl.worldgen.modifier.internal.ModifierManager"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        // Method m = cls.getMethod("applyModifiers", RegistryAccess.class, Registry.class);
        insns.add(new LdcInsnNode("applyModifiers"));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new LdcInsnNode(Type.getObjectType(REG_ACCESS)));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new LdcInsnNode(Type.getObjectType(REGISTRY)));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        // m.invoke(null, access, stems);
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(tryEnd);
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchCnf);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/ClassNotFoundException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchAny);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer could not apply Lithostitched worldgen modifiers: {}"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
            } else if (HELPER_NAME.equals(mn.name) && HELPER_DESC.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        boolean callsHelper = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OWNER.equals(mi.owner)
                    && HELPER_NAME.equals(mi.name)
                    && HELPER_DESC.equals(mi.desc)) {
                callsHelper = true;
                break;
            }
        }

        boolean alreadyPatched = hasHelper && callsHelper;

        // Locate the successful non-null ARETURN inside attempt(boolean, boolean):
        //   aload 17
        //   areturn
        // (preceded by CloseableResourceManager.close()V)
        AbstractInsnNode returnNode = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode prev = insn.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    returnNode = insn;
                    break;
                }
            }
        }
        if (!alreadyPatched && returnNode == null) {
            System.err.println("PATTERN_NOT_FOUND non-null ARETURN");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED ClientWorldgen.attempt (Lithostitched)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH ClientWorldgen.attempt (Lithostitched)");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED ClientWorldgen.attempt (Lithostitched)");
                System.exit(0);
            }
            if (!hasHelper) {
                cn.methods.add(buildHelper());
            }
            if (!callsHelper) {
                InsnList hook = new InsnList();
                hook.add(new InsnNode(Opcodes.DUP));
                hook.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "stems", "L" + REGISTRY + ";"));
                hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
                target.instructions.insertBefore(returnNode, hook);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED ClientWorldgen.attempt (Lithostitched)");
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

    with tempfile.TemporaryDirectory(prefix="sg_litho_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchSeedGenLithostitched.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSeedGenLithostitched", mode, str(in_file)]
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
