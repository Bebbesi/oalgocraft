#!/usr/bin/env python3
"""Deterministic ASM optimizer for VS2-Suite KrunchNativePhysicsThreadPoolReference on MC 26.4.

Eliminates the idle JNI thread-spawn and G1 Eden TLAB-retirement storm
(~44,511 KrunchWorkerThread attach/detach cycles per 20s = 2,225/s across 37
dimensions x 60 phys ticks/s -> 1.8-4.3 GiB/s fake Eden churn and 5s+ safepoint
stalls on both server and singleplayer client) when dimensions have no dynamic
VS2 ships.

Preserves all prior VS2-Suite-26.4.jar patches (#322 MixinServerLevel, #329
OalgoVsInterner, and #355 MassDatapackResolver / OalgoCompactBlockStateMap):
  - Widens KrunchNativePhysicsWorldReference fields `g` (constraints) and `h`
    (rigid bodies) from private to package-private.
  - Delegates KrunchNativePhysicsThreadPoolReference.a(List<Hd$a>, double) to
    OalgoKrunchIdleSkip.simulateWorlds(pool, worlds, dt):
      * Preserves pool.d() deleted-pool check and empty-list behavior.
      * Skips native simulateMultipleWorlds(...) for any dimension whose
        KrunchNativePhysicsWorldReference has 0 constraints and either 0 rigid
        bodies or only 1 static rigid body (the ground body, Hc.f() == true),
        returning a cached completed CompletableFuture<Void> with zero array
        or thread allocations on the single-world fast path.
      * Simulates all active dimensions (any ship or constraint) identically
        through native simulateMultipleWorlds(...).

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + javac --release 21
helper class only; zero mixins added.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

REQUIRED_ENTRIES = (
    "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsThreadPoolReference.class",
    "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsWorldReference.class",
)
MODIFIED_ENTRIES = REQUIRED_ENTRIES
ADDED_ENTRIES = (
    "org/valkyrienskies/physics_api_krunch/OalgoKrunchIdleSkip.class",
)

STUB_SOURCES: dict[str, str] = {
    "it/unimi/dsi/fastutil/ints/Int2ObjectOpenHashMap.java": """
package it.unimi.dsi.fastutil.ints;
import java.util.HashMap;
public class Int2ObjectOpenHashMap<V> extends HashMap<Integer, V> {}
""",
    "org/joml/Vector3dc.java": """
package org.joml;
public interface Vector3dc {
    double x();
    double y();
    double z();
}
""",
    "org/valkyrienskies/core/impl/shadow/Hc.java": """
package org.valkyrienskies.core.impl.shadow;
public interface Hc<T> {
    boolean f();
}
""",
    "org/valkyrienskies/core/impl/shadow/He.java": """
package org.valkyrienskies.core.impl.shadow;
public interface He {}
""",
    "org/valkyrienskies/core/impl/shadow/Hd.java": """
package org.valkyrienskies.core.impl.shadow;
import org.joml.Vector3dc;
public interface Hd {
    final class a {
        public final He a;
        public final Vector3dc b;
        public a(He a, Vector3dc b) {
            this.a = a;
            this.b = b;
        }
    }
}
""",
    "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsWorldReference.java": """
package org.valkyrienskies.physics_api_krunch;
import it.unimi.dsi.fastutil.ints.Int2ObjectOpenHashMap;
import org.valkyrienskies.core.impl.shadow.Hc;
import org.valkyrienskies.core.impl.shadow.He;
public class KrunchNativePhysicsWorldReference implements He {
    long b;
    boolean c;
    final Int2ObjectOpenHashMap<Object> g = new Int2ObjectOpenHashMap<>();
    final Int2ObjectOpenHashMap<Hc<?>> h = new Int2ObjectOpenHashMap<>();
}
""",
    "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsThreadPoolReference.java": """
package org.valkyrienskies.physics_api_krunch;
import java.util.concurrent.CompletableFuture;
public class KrunchNativePhysicsThreadPoolReference {
    public long a;
    public void d() {}
    public native CompletableFuture<Void>[] simulateMultipleWorlds(long poolPtr, long[] worldPtrs, double[] gravities, double dt);
}
""",
}

HELPER_SOURCE = """
package org.valkyrienskies.physics_api_krunch;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.joml.Vector3dc;
import org.valkyrienskies.core.impl.shadow.Hc;
import org.valkyrienskies.core.impl.shadow.Hd;

public final class OalgoKrunchIdleSkip {
    private static final CompletableFuture<Void> COMPLETED = CompletableFuture.completedFuture(null);
    private static final List<CompletableFuture<Void>> SINGLETON_COMPLETED =
            Collections.singletonList(COMPLETED);

    private OalgoKrunchIdleSkip() {}

    static boolean isIdleWorld(KrunchNativePhysicsWorldReference world) {
        if (world == null || world.c) {
            return true;
        }
        Map<?, ?> constraints = world.g;
        if (constraints != null && !constraints.isEmpty()) {
            return false;
        }
        Map<?, ?> bodies = world.h;
        if (bodies == null || bodies.isEmpty()) {
            return true;
        }
        if (bodies.size() > 1) {
            return false;
        }
        for (Object obj : bodies.values()) {
            return (obj instanceof Hc) && ((Hc<?>) obj).f();
        }
        return true;
    }

    public static List<CompletableFuture<Void>> simulateWorlds(
            KrunchNativePhysicsThreadPoolReference pool,
            List<Hd.a> worlds,
            double dt) {
        pool.d();
        if (worlds == null || worlds.isEmpty()) {
            return Collections.emptyList();
        }
        int n = worlds.size();
        if (n == 1) {
            Hd.a entry = worlds.get(0);
            KrunchNativePhysicsWorldReference world = (KrunchNativePhysicsWorldReference) entry.a;
            if (isIdleWorld(world)) {
                return SINGLETON_COMPLETED;
            }
            Vector3dc grav = entry.b;
            long[] ptrs = new long[] { world.b };
            double[] gravs = new double[] { grav.x(), grav.y(), grav.z() };
            return Arrays.asList(pool.simulateMultipleWorlds(pool.a, ptrs, gravs, dt));
        }

        int activeCount = 0;
        boolean[] activeMask = new boolean[n];
        for (int i = 0; i < n; i++) {
            KrunchNativePhysicsWorldReference world = (KrunchNativePhysicsWorldReference) worlds.get(i).a;
            if (!isIdleWorld(world)) {
                activeMask[i] = true;
                activeCount++;
            }
        }
        if (activeCount == 0) {
            @SuppressWarnings("unchecked")
            CompletableFuture<Void>[] done = new CompletableFuture[n];
            Arrays.fill(done, COMPLETED);
            return Arrays.asList(done);
        }

        long[] ptrs = new long[activeCount];
        double[] gravs = new double[activeCount * 3];
        int idx = 0;
        for (int i = 0; i < n; i++) {
            if (!activeMask[i]) {
                continue;
            }
            Hd.a entry = worlds.get(i);
            KrunchNativePhysicsWorldReference world = (KrunchNativePhysicsWorldReference) entry.a;
            Vector3dc grav = entry.b;
            ptrs[idx] = world.b;
            int gIdx = idx * 3;
            gravs[gIdx] = grav.x();
            gravs[gIdx + 1] = grav.y();
            gravs[gIdx + 2] = grav.z();
            idx++;
        }

        CompletableFuture<Void>[] activeFutures = pool.simulateMultipleWorlds(pool.a, ptrs, gravs, dt);
        if (activeCount == n) {
            return Arrays.asList(activeFutures);
        }
        @SuppressWarnings("unchecked")
        CompletableFuture<Void>[] result = new CompletableFuture[n];
        int aIdx = 0;
        for (int i = 0; i < n; i++) {
            result[i] = activeMask[i] ? activeFutures[aIdx++] : COMPLETED;
        }
        return Arrays.asList(result);
    }
}
"""

JAVA_ASM_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class KrunchIdleSkipPatcher implements Opcodes {
    private static final String POOL = "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsThreadPoolReference";
    private static final String WORLD = "org/valkyrienskies/physics_api_krunch/KrunchNativePhysicsWorldReference";
    private static final String HELPER = "org/valkyrienskies/physics_api_krunch/OalgoKrunchIdleSkip";
    private static final String MAP_DESC = "Lit/unimi/dsi/fastutil/ints/Int2ObjectOpenHashMap;";
    private static final String SIM_DESC = "(Ljava/util/List;D)Ljava/util/List;";
    private static final String HELPER_DESC = "(L" + POOL + ";Ljava/util/List;D)Ljava/util/List;";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: KrunchIdleSkipPatcher <check|apply> <dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path dir = Path.of(args[1]);
        boolean pending = patch(dir, apply);
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path p) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path p, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(p.getParent());
        Files.write(p, cw.toByteArray());
    }

    private static FieldNode requireField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return fn;
            }
        }
        throw new IllegalStateException("Missing field " + cn.name + "." + name + ":" + desc);
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean patch(Path dir, boolean apply) throws IOException {
        Path pWorld = dir.resolve(WORLD + ".class");
        Path pPool = dir.resolve(POOL + ".class");
        Path pHelper = dir.resolve(HELPER + ".class");

        ClassNode cnWorld = readClass(pWorld);
        ClassNode cnPool = readClass(pPool);

        FieldNode fG = requireField(cnWorld, "g", MAP_DESC);
        FieldNode fH = requireField(cnWorld, "h", MAP_DESC);
        MethodNode mSim = requireMethod(cnPool, "a", SIM_DESC);

        boolean gOpen = (fG.access & ACC_PRIVATE) == 0;
        boolean hOpen = (fH.access & ACC_PRIVATE) == 0;
        boolean simHooked = hasCall(mSim, INVOKESTATIC, HELPER, "simulateWorlds", HELPER_DESC);
        boolean helperExists = Files.isRegularFile(pHelper);

        if (gOpen && hOpen && simHooked && helperExists) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!gOpen || !hOpen) {
            fG.access &= ~(ACC_PRIVATE | ACC_PROTECTED | ACC_PUBLIC);
            fH.access &= ~(ACC_PRIVATE | ACC_PROTECTED | ACC_PUBLIC);
            writeClass(pWorld, cnWorld);
        }

        if (!simHooked) {
            mSim.instructions.clear();
            if (mSim.tryCatchBlocks != null) {
                mSim.tryCatchBlocks.clear();
            }
            if (mSim.localVariables != null) {
                mSim.localVariables.clear();
            }
            InsnList il = mSim.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(DLOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "simulateWorlds", HELPER_DESC, false));
            il.add(new InsnNode(ARETURN));
            writeClass(pPool, cnPool);
        }
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    bundled = repo_root.parent / "_build" / "jdk25" / "bin"
    javac_b = bundled / ("javac.exe" if os.name == "nt" else "javac")
    java_b = bundled / ("java.exe" if os.name == "nt" else "java")
    if javac_b.is_file() and java_b.is_file():
        return str(javac_b), str(java_b)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def compile_helper(work_dir: pathlib.Path, javac: str) -> dict[str, bytes]:
    stub_src = work_dir / "_stubs_src"
    stub_cls = work_dir / "_stubs_cls"
    helper_src = work_dir / "_helper_src"
    helper_cls = work_dir / "_helper_cls"
    for d in (stub_src, stub_cls, helper_src, helper_cls):
        d.mkdir(parents=True, exist_ok=True)

    stub_files: list[str] = []
    for rel, code in sorted(STUB_SOURCES.items()):
        p = stub_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip("\n"), encoding="utf-8", newline="\n")
        stub_files.append(str(p))

    res_stub = subprocess.run(
        [javac, "--release", "21", "-g:none", "-d", str(stub_cls), *stub_files],
        capture_output=True,
        text=True,
    )
    if res_stub.returncode != 0:
        sys.stderr.write("Stub javac failed:\n" + res_stub.stdout + res_stub.stderr)
        raise RuntimeError(f"Stub javac failed with rc={res_stub.returncode}")

    hlp_file = helper_src / "org/valkyrienskies/physics_api_krunch/OalgoKrunchIdleSkip.java"
    hlp_file.parent.mkdir(parents=True, exist_ok=True)
    hlp_file.write_text(HELPER_SOURCE.lstrip("\n"), encoding="utf-8", newline="\n")

    res_hlp = subprocess.run(
        [javac, "--release", "21", "-g:none", "-cp", str(stub_cls), "-d", str(helper_cls), str(hlp_file)],
        capture_output=True,
        text=True,
    )
    if res_hlp.returncode != 0:
        sys.stderr.write("Helper javac failed:\n" + res_hlp.stdout + res_hlp.stderr)
        raise RuntimeError(f"Helper javac failed with rc={res_hlp.returncode}")

    compiled: dict[str, bytes] = {}
    for cls_path in sorted(helper_cls.rglob("*.class")):
        rel = cls_path.relative_to(helper_cls).as_posix()
        compiled[rel] = cls_path.read_bytes()

    if set(compiled.keys()) != set(ADDED_ENTRIES):
        raise RuntimeError(f"Compiled helpers mismatch: got={sorted(compiled)} expected={sorted(ADDED_ENTRIES)}")
    return compiled


def run_asm(mode: str, work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac: str, java: str) -> int:
    tool_dir = work_dir / "_asm_tool"
    tool_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = tool_dir / "KrunchIdleSkipPatcher.java"
    src.write_text(JAVA_ASM_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, "-d", str(tool_dir), str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(tool_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "KrunchIdleSkipPatcher", mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".krunch_idle_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_jar(jar_path: pathlib.Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in REQUIRED_ENTRIES:
                if entry not in names:
                    print(f"ERROR: {jar_path.name} missing required entry {entry}", file=sys.stderr)
                    return 2
            extracted = {entry: zf.read(entry) for entry in MODIFIED_ENTRIES}
            for entry in ADDED_ENTRIES:
                if entry in names:
                    extracted[entry] = zf.read(entry)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()

    with tempfile.TemporaryDirectory(prefix="oalgo_krunch_idle_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm("check", work_dir, asm_jars, javac, java)
        missing_helpers = [e for e in ADDED_ENTRIES if not (work_dir / e).is_file()]
        if not apply:
            if rc_check == 0 and not missing_helpers:
                print(f"{jar_path.name} [krunch_idle_skip]: up-to-date")
                return 0
            if rc_check in (0, 1):
                print(f"{jar_path.name} [krunch_idle_skip]: pending")
                return 1
            return 2

        if rc_check == 0 and not missing_helpers:
            print(f"{jar_path.name} [krunch_idle_skip]: already up-to-date")
            return 0
        if rc_check not in (0, 1):
            return 2

        if rc_check == 1:
            rc_apply = run_asm("apply", work_dir, asm_jars, javac, java)
            if rc_apply != 0:
                return 2

        additions = compile_helper(work_dir, javac)
        replacements = {entry: (work_dir / entry).read_bytes() for entry in MODIFIED_ENTRIES}
        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name} [krunch_idle_skip]: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Skip VS2 Krunch native simulateMultipleWorlds on ship-free dimensions"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target VS2-Suite JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    return handle_jar(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
