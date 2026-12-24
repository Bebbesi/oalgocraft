#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Ad Astra generator external energy push-back (#3478 Wave 3A).

Root cause:
- `SolarPanelBlockEntity.getEnergy(Direction)` and `CoalGeneratorBlockEntity.getEnergy(Direction)`
  both return their raw `SimpleValueStorage` (`allowsInsertion() == true`) regardless of `Direction`.
- When placed adjacent to a bidirectional energy buffer that auto-pushes on all sides by default
  (such as `powah:energy_cell`, `SideConfig = Transfer.ALL`), the generator pushes FE into the cell
  and the cell's `extractFromSides()` immediately pushes the FE right back into the generator on
  the very same/next tick, leaving the cell stuck at `0L -> 0L`.

Fix (`AdAstra-Suite-26.4.jar`, `merged-suites-v5`):
1. Adds `earth/terrarium/adastra/common/blockentities/machines/OalgoExtractOnlyEnergyStorage.class`
   implementing `ValueStorage` + `UpdateManager<Long>`:
   - `allowsInsertion()` -> `false`, `insert(long, boolean)` -> `0L`
   - `getStoredAmount()`, `getCapacity()`, `allowsExtraction()`, `extract(long, boolean)`,
     `createSnapshot()`, `readSnapshot(Object)`, `update()` delegate to `SimpleValueStorage`.
2. Patches `SolarPanelBlockEntity` and `CoalGeneratorBlockEntity`:
   - Initializes a `private final OalgoExtractOnlyEnergyStorage oalgo$externalEnergy` field in
     `<init>` right after `putfield energy` (zero per-tick / per-query allocation).
   - Updates `getEnergy(Direction side)` to return `this.energy` when `side == null` (preserving
     internal generation, NBT save/load, self-lookup, and charge-slot paths) and
     `this.oalgo$externalEnergy` when `side != null` (external neighbor capability queries).

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit `F_FULL`
`FrameNode`s + `BasicVerifier`). Preserves `ZIP_STORED` on all nested `.jar` entries.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

HELPER_ENTRY = "earth/terrarium/adastra/common/blockentities/machines/OalgoExtractOnlyEnergyStorage.class"
TARGET_ENTRIES = [
    "earth/terrarium/adastra/common/blockentities/machines/SolarPanelBlockEntity.class",
    "earth/terrarium/adastra/common/blockentities/machines/CoalGeneratorBlockEntity.class",
]

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchAdAstraGenExtractOnly {
    private static final String HELPER =
        "earth/terrarium/adastra/common/blockentities/machines/OalgoExtractOnlyEnergyStorage";
    private static final String HELPER_DESC = "L" + HELPER + ";";
    private static final String SIMPLE_STORAGE =
        "earth/terrarium/common_storage_lib/energy/impl/SimpleValueStorage";
    private static final String SIMPLE_STORAGE_DESC = "L" + SIMPLE_STORAGE + ";";
    private static final String VALUE_STORAGE =
        "earth/terrarium/common_storage_lib/storage/base/ValueStorage";
    private static final String UPDATE_MANAGER =
        "earth/terrarium/common_storage_lib/storage/base/UpdateManager";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String EXT_FIELD = "oalgo$externalEnergy";
    private static final String GET_ENERGY_DESC =
        "(L" + DIRECTION + ";)L" + VALUE_STORAGE + ";";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static byte[] buildHelperClass() throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(
            Opcodes.V21,
            Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            HELPER,
            "Ljava/lang/Object;L" + VALUE_STORAGE + ";L" + UPDATE_MANAGER + "<Ljava/lang/Long;>;",
            "java/lang/Object",
            new String[] { VALUE_STORAGE, UPDATE_MANAGER }
        );

        cw.visitField(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            "delegate",
            SIMPLE_STORAGE_DESC,
            null,
            null
        ).visitEnd();

        // <init>(SimpleValueStorage)
        MethodVisitor mv = cw.visitMethod(
            Opcodes.ACC_PUBLIC, "<init>", "(" + SIMPLE_STORAGE_DESC + ")V", null, null
        );
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.PUTFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // getStoredAmount()J
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "getStoredAmount", "()J", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "getStoredAmount", "()J", false);
        mv.visitInsn(Opcodes.LRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // getCapacity()J
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "getCapacity", "()J", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "getCapacity", "()J", false);
        mv.visitInsn(Opcodes.LRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // allowsInsertion()Z -> false
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "allowsInsertion", "()Z", null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // allowsExtraction()Z
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "allowsExtraction", "()Z", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "allowsExtraction", "()Z", false);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // insert(JZ)J -> 0L
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "insert", "(JZ)J", null, null);
        mv.visitCode();
        mv.visitInsn(Opcodes.LCONST_0);
        mv.visitInsn(Opcodes.LRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // extract(JZ)J
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "extract", "(JZ)J", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitVarInsn(Opcodes.LLOAD, 1);
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "extract", "(JZ)J", false);
        mv.visitInsn(Opcodes.LRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // createSnapshot()Ljava/lang/Object;
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "createSnapshot", "()Ljava/lang/Object;", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "createSnapshot", "()Ljava/lang/Long;", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // readSnapshot(Ljava/lang/Object;)V
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "readSnapshot", "(Ljava/lang/Object;)V", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "readSnapshot", "(Ljava/lang/Object;)V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // update()V
        mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "update", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, HELPER, "delegate", SIMPLE_STORAGE_DESC);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SIMPLE_STORAGE, "update", "()V", false);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static int checkGenerator(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (!hasField(cn, "energy")) {
            throw new IllegalStateException("Missing 'energy' field in " + cn.name);
        }
        MethodNode getEnergy = findMethod(cn, "getEnergy", GET_ENERGY_DESC);
        if (getEnergy == null) {
            throw new IllegalStateException("Missing getEnergy(Direction) in " + cn.name);
        }
        return hasField(cn, EXT_FIELD) ? 1 : 0;
    }

    private static byte[] patchGenerator(byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        if (!hasField(cn, "energy")) {
            throw new IllegalStateException("Missing 'energy' field in " + cn.name);
        }
        if (hasField(cn, EXT_FIELD)) {
            return raw;
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            EXT_FIELD,
            HELPER_DESC,
            null,
            null
        ));

        int ctorPatched = 0;
        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name)) continue;
            AbstractInsnNode target = null;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn.getOpcode() == Opcodes.PUTFIELD) {
                    FieldInsnNode fin = (FieldInsnNode) insn;
                    if (cn.name.equals(fin.owner) && "energy".equals(fin.name) && SIMPLE_STORAGE_DESC.equals(fin.desc)) {
                        target = insn;
                        break;
                    }
                }
            }
            if (target == null) {
                throw new IllegalStateException("Missing PUTFIELD energy in " + cn.name + ".<init>" + mn.desc);
            }
            InsnList initInsns = new InsnList();
            initInsns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            initInsns.add(new TypeInsnNode(Opcodes.NEW, HELPER));
            initInsns.add(new InsnNode(Opcodes.DUP));
            initInsns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            initInsns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "energy", SIMPLE_STORAGE_DESC));
            initInsns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER, "<init>", "(" + SIMPLE_STORAGE_DESC + ")V", false));
            initInsns.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, EXT_FIELD, HELPER_DESC));
            mn.instructions.insert(target, initInsns);
            ctorPatched++;
        }
        if (ctorPatched == 0) {
            throw new IllegalStateException("No constructors patched in " + cn.name);
        }

        MethodNode getEnergy = findMethod(cn, "getEnergy", GET_ENERGY_DESC);
        if (getEnergy == null) {
            throw new IllegalStateException("Missing getEnergy(Direction) in " + cn.name);
        }
        InsnList body = new InsnList();
        LabelNode extLabel = new LabelNode();
        body.add(new VarInsnNode(Opcodes.ALOAD, 1));
        body.add(new JumpInsnNode(Opcodes.IFNONNULL, extLabel));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "energy", SIMPLE_STORAGE_DESC));
        body.add(new InsnNode(Opcodes.ARETURN));
        body.add(extLabel);
        body.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { cn.name, DIRECTION },
            0,
            new Object[0]
        ));
        body.add(new VarInsnNode(Opcodes.ALOAD, 0));
        body.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, EXT_FIELD, HELPER_DESC));
        body.add(new InsnNode(Opcodes.ARETURN));

        getEnergy.instructions.clear();
        getEnergy.instructions.add(body);
        getEnergy.tryCatchBlocks.clear();
        getEnergy.localVariables = null;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("build-helper".equals(mode)) {
            Files.write(Paths.get(args[1]), buildHelperClass());
            System.out.println("HELPER_BUILT");
            return;
        }
        if ("check".equals(mode)) {
            byte[] raw = Files.readAllBytes(Paths.get(args[1]));
            System.out.println(checkGenerator(raw) == 1 ? "PATCHED" : "NEEDS_PATCH");
            return;
        }
        if ("patch".equals(mode)) {
            byte[] raw = Files.readAllBytes(Paths.get(args[1]));
            if (checkGenerator(raw) == 1) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            byte[] out = patchGenerator(raw);
            Files.write(Paths.get(args[2]), out);
            System.out.println("PATCHED");
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

RUNTIME_TEST_JAVA = r"""
import earth.terrarium.common_storage_lib.energy.impl.SimpleValueStorage;
import earth.terrarium.common_storage_lib.storage.base.UpdateManager;
import earth.terrarium.common_storage_lib.storage.base.ValueStorage;
import earth.terrarium.adastra.common.blockentities.machines.OalgoExtractOnlyEnergyStorage;

public class RuntimeVerify {
    public static void main(String[] args) {
        SimpleValueStorage internal = new SimpleValueStorage(50000L);
        long gen = internal.insert(50000L, false);
        if (gen != 50000L || internal.getStoredAmount() != 50000L) {
            throw new AssertionError("Internal insert failed: " + gen);
        }
        ValueStorage external = new OalgoExtractOnlyEnergyStorage(internal);
        if (external.allowsInsertion()) {
            throw new AssertionError("External storage must disallow insertion");
        }
        if (!external.allowsExtraction()) {
            throw new AssertionError("External storage must allow extraction");
        }
        if (external.getStoredAmount() != 50000L || external.getCapacity() != 50000L) {
            throw new AssertionError("Stored/capacity mismatch");
        }
        if (external.insert(250L, false) != 0L || external.insert(250L, true) != 0L) {
            throw new AssertionError("External insert must return 0");
        }
        long simExt = external.extract(250L, true);
        if (simExt != 250L || internal.getStoredAmount() != 50000L) {
            throw new AssertionError("Simulated extract failed");
        }
        long realExt = external.extract(250L, false);
        if (realExt != 250L || internal.getStoredAmount() != 49750L) {
            throw new AssertionError("Real extract failed");
        }
        // Push-back from Powah EnergyCell while generator is non-full MUST still return 0!
        if (external.insert(250L, false) != 0L || internal.getStoredAmount() != 49750L) {
            throw new AssertionError("Push-back was accepted when generator not full!");
        }
        if (!(external instanceof UpdateManager<?>)) {
            throw new AssertionError("Must implement UpdateManager");
        }
        UpdateManager.batch(external);
        System.out.println("RUNTIME_OK");
    }
}
"""


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\tools\asm"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path.home() / ".gradle" / "caches",
    ]
    jars: dict[str, Path] = {}
    needed = ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-commons-9.", "asm-util-9.")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            for pref in needed:
                if name.startswith(pref):
                    if pref not in jars or name > jars[pref].name:
                        jars[pref] = p
    missing = [k for k in ("asm-9.", "asm-tree-9.", "asm-analysis-9.") if k not in jars]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return os.pathsep.join(str(p) for p in jars.values())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compile_helper(workdir: Path, asm_cp: str) -> None:
    src = workdir / "PatchAdAstraGenExtractOnly.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    subprocess.run(
        ["javac", "-cp", asm_cp, str(src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def run_helper(workdir: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(workdir), asm_cp])
    res = subprocess.run(
        ["java", "-cp", cp, "PatchAdAstraGenExtractOnly", *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return res.stdout.strip()


def check_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        helper_present = HELPER_ENTRY in names
        statuses = []
        for entry in TARGET_ENTRIES:
            if entry not in names:
                raise RuntimeError(f"Missing expected entry {entry} in {jar_path}")
            tmp = workdir / Path(entry).name
            tmp.write_bytes(zf.read(entry))
            statuses.append(run_helper(workdir, asm_cp, "check", str(tmp)))
    if helper_present and all(s == "PATCHED" for s in statuses):
        return "PATCHED"
    if not helper_present and all(s == "NEEDS_PATCH" for s in statuses):
        return "NEEDS_PATCH"
    return f"PARTIAL(helper={helper_present},targets={statuses})"


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def apply_jar(jar_path: Path, workdir: Path, asm_cp: str) -> str:
    status = check_jar(jar_path, workdir, asm_cp)
    if status == "PATCHED":
        return "ALREADY_PATCHED"

    helper_path = workdir / "OalgoExtractOnlyEnergyStorage.class"
    run_helper(workdir, asm_cp, "build-helper", str(helper_path))
    helper_bytes = helper_path.read_bytes()

    patched_map: dict[str, bytes] = {HELPER_ENTRY: helper_bytes}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry in TARGET_ENTRIES:
            in_cls = workdir / f"in_{Path(entry).name}"
            out_cls = workdir / f"out_{Path(entry).name}"
            in_cls.write_bytes(zf.read(entry))
            res = run_helper(workdir, asm_cp, "patch", str(in_cls), str(out_cls))
            if res == "PATCHED":
                patched_map[entry] = out_cls.read_bytes()

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = patched_map.get(info.filename, zin.read(info.filename))
            written.add(info.filename)
            new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
            new_info.compress_type = (
                zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            )
            new_info.external_attr = info.external_attr
            if info.filename in patched_map:
                new_info.date_time = FIXED_ZIP_TIME
            zout.writestr(new_info, data)
        for name in sorted(patched_map):
            if name not in written:
                new_info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, patched_map[name])

    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity check failed: testzip={bad}, bad_jij={bad_jij}")

    os.replace(tmp_jar, jar_path)
    return "PATCHED"


def run_javap_check(jar_path: Path) -> None:
    classes = [
        HELPER_ENTRY[:-6].replace("/", "."),
        *(e[:-6].replace("/", ".") for e in TARGET_ENTRIES),
    ]
    res = subprocess.run(
        ["javap", "-cp", str(jar_path), "-p", "-c", "-v", *classes],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "Error:" in res.stdout:
        raise RuntimeError(f"javap reported Error in {jar_path}")


def run_runtime_test(jar_path: Path, workdir: Path) -> None:
    rt_src = workdir / "RuntimeVerify.java"
    rt_src.write_text(RUNTIME_TEST_JAVA, encoding="utf-8")
    subprocess.run(
        ["javac", "-cp", str(jar_path), str(rt_src)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    res = subprocess.run(
        ["java", "-cp", os.pathsep.join([str(workdir), str(jar_path)]), "RuntimeVerify"],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if "RUNTIME_OK" not in res.stdout:
        raise RuntimeError(f"Runtime test failed: {res.stdout}")


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="adastra_gen_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)

        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r1_idem = apply_jar(s1, wd, asm_cp)
        h1_idem = sha256_file(s1)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)

        apply_jar(s2, wd, asm_cp)
        h2 = sha256_file(s2)
        det = h1 == h2

        bad, bad_jij = verify_jar_integrity(s1)
        run_javap_check(s1)
        run_runtime_test(s1, wd)

        # Negative test: class without 'energy' field must fail cleanly
        neg_ok = False
        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read("earth/terrarium/adastra/AdAstra.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg_cls))
        except subprocess.CalledProcessError:
            neg_ok = True

        print(
            f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} bad_jij={len(bad_jij)} javap_err=0 runtime=OK sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        self_test(args.jar)
        return 0

    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="adastra_gen_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        run_javap_check(args.jar)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
