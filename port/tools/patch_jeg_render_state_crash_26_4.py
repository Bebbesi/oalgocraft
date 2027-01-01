#!/usr/bin/env python3
"""Stop the crash when a Terror Phantom appears (Just Enough Guns, in Firearms-Suite-26.4.jar).

The game closed as soon as a Terror Phantom, a Phantom Gunner, a drone or a special explosive came into view:
    IllegalAccessException: member is private: EntityRenderState.geckolib$data/java.util.Map/getField
patch_opt_combat_guns_26_4.py had replaced Field.get with a VarHandle. Unlike Field.get, a VarHandle ignores
setAccessible(true), so it needs a lookup with access to the class that owns the private field. GeckoLib adds the field
while the game runs, so an access transformer cannot open it.

The patch changes the start of the four GeckoLibStateFieldHolder classes:
    MethodHandles.lookup().unreflectVarHandle(FIELD)
    -> MethodHandles.privateLookupIn(EntityRenderState.class, MethodHandles.lookup()).unreflectVarHandle(FIELD)

Usage: patch_jeg_render_state_crash_26_4.py --check|--apply|--self-test JAR
Exit code of --check: 0 patched, 1 not patched, 2 the jar is not what the script expects.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

TARGETS = [
    f"ttv/migami/jeg/client/render/entity/{name}GeoRenderer$RenderState$GeckoLibStateFieldHolder.class"
    for name in ("Drone", "PhantomGunner", "SpecialExplosive", "TerrorPhantom")
]

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchJegRenderState {
    static final String HANDLES = "java/lang/invoke/MethodHandles";
    static final String LOOKUP = "Ljava/lang/invoke/MethodHandles$Lookup;";
    static final String STATE = "net/minecraft/client/renderer/entity/state/EntityRenderState";

    static MethodInsnNode call(MethodNode m, String name) {
        MethodInsnNode found = null;
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof MethodInsnNode x && x.owner.equals(HANDLES) && x.name.equals(name)) {
                if (found != null) throw new IllegalStateException(name + " is called twice");
                found = x;
            }
        return found;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 2) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            MethodNode init = null;
            for (MethodNode m : c.methods) if (m.name.equals("<clinit>")) init = m;
            if (init == null || call(init, "lookup") == null) throw new IllegalStateException(c.name + " has unknown code");
            if (call(init, "privateLookupIn") != null) continue;
            MethodInsnNode lookup = call(init, "lookup");
            init.instructions.insertBefore(lookup, new LdcInsnNode(Type.getObjectType(STATE)));
            init.instructions.insert(lookup, new MethodInsnNode(Opcodes.INVOKESTATIC, HANDLES, "privateLookupIn",
                "(Ljava/lang/Class;" + LOOKUP + ")" + LOOKUP, false));
            ClassWriter w = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            c.accept(w);
            ClassNode out = new ClassNode();
            new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
            for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
            Files.write(Path.of(args[a + 1]), w.toByteArray());
        }
    }
}
"""


def patch_classes(classes: dict[str, bytes]) -> dict[str, bytes]:
    """Return the classes that still need the change, patched."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="jeg_render_state_") as td:
        tmp = Path(td)
        source = tmp / "PatchJegRenderState.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchJegRenderState", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="jeg_render_state_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and old.namelist() == new.namelist()
            ok = ok and all(n in TARGETS or old.read(n) == new.read(n) for n in old.namelist())
    print("SELF_TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()
    return self_test(args.jar) if args.self_test else run(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
