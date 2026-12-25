#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher: synchronize JEGN GunItem spread WeakHashMaps.

In `jegn-1.8.5+neoforge26.4.jar`, both:
  - `ttv/migami/jeg/item/GunItem.SPREAD_TRACKERS` (initialized in `<clinit>`)
  - `ttv/migami/jeg/item/GunItem$SpreadTrackerState.byGun` (initialized in `<init>`)
are plain unsynchronized `java.util.WeakHashMap` instances accessed concurrently in
singleplayer by:
  - the IntegratedServer thread (`GunItem.updateSpreadTracker`, `GunItem.getSpreadMultiplier`)
  - the Client thread (`GunClientEvents -> recordClientShotSpread -> updateSpreadTracker`,
    `CrosshairHandler -> getClientSpreadDegrees -> getSpreadMultiplier`).

Concurrent read/write/expungeStaleEntries on an unsynchronized `WeakHashMap` can throw
`ConcurrentModificationException`, `NullPointerException`, or corrupt bucket chains.

Fix:
  Wrap both `new WeakHashMap<>()` allocations with `Collections.synchronizedMap(...)`
  (preserving weak-key GC eviction semantics; JDK 25 `SynchronizedMap` synchronizes
  `get`, `put`, `remove`, and `computeIfAbsent` on the wrapper mutex).

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero new branches,
no `COMPUTE_FRAMES`). Preserves `ZIP_STORED` on directories and nested `*.jar`.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\jegn-1.8.5+neoforge26.4.jar")
GUN_ITEM_CLS = "ttv/migami/jeg/item/GunItem.class"
STATE_CLS = "ttv/migami/jeg/item/GunItem$SpreadTrackerState.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchJegnSpreadSync {
    private static final String GUN_ITEM = "ttv/migami/jeg/item/GunItem";
    private static final String STATE = "ttv/migami/jeg/item/GunItem$SpreadTrackerState";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String SYNC_MAP_NAME = "synchronizedMap";
    private static final String SYNC_MAP_DESC = "(Ljava/util/Map;)Ljava/util/Map;";
    private static final String WEAK_MAP = "java/util/WeakHashMap";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean isSyncMapCall(AbstractInsnNode insn) {
        return insn instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESTATIC
            && !m.itf
            && COLLECTIONS.equals(m.owner)
            && SYNC_MAP_NAME.equals(m.name)
            && SYNC_MAP_DESC.equals(m.desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static int processFieldInit(
            ClassNode cn, String methodName, String methodDesc,
            int fieldOpcode, String owner, String fieldName, boolean apply) {
        for (MethodNode mn : cn.methods) {
            if (!methodName.equals(mn.name) || !methodDesc.equals(mn.desc)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == fieldOpcode
                        && owner.equals(fi.owner)
                        && fieldName.equals(fi.name)
                        && "Ljava/util/Map;".equals(fi.desc)) {
                    AbstractInsnNode prev = prevReal(fi);
                    if (isSyncMapCall(prev)) {
                        return 0; // already patched
                    }
                    if (prev instanceof MethodInsnNode ctor
                            && ctor.getOpcode() == Opcodes.INVOKESPECIAL
                            && WEAK_MAP.equals(ctor.owner)
                            && "<init>".equals(ctor.name)
                            && "()V".equals(ctor.desc)) {
                        if (apply) {
                            mn.instructions.insertBefore(
                                fi,
                                new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, COLLECTIONS, SYNC_MAP_NAME, SYNC_MAP_DESC, false
                                )
                            );
                        }
                        return 1;
                    }
                    throw new IllegalStateException(
                        "Unexpected instruction before " + owner + "." + fieldName + ": " + prev
                    );
                }
            }
        }
        throw new IllegalStateException("Field init not found: " + owner + "." + fieldName);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchJegnSpreadSync <check|apply> <GunItem.class> <SpreadTrackerState.class> [outGun.class outState.class]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        byte[] gunBytes = Files.readAllBytes(Path.of(args[1]));
        byte[] stateBytes = Files.readAllBytes(Path.of(args[2]));

        ClassNode gunCn = new ClassNode();
        new ClassReader(gunBytes).accept(gunCn, 0);
        int gunNeeds = processFieldInit(
            gunCn, "<clinit>", "()V", Opcodes.PUTSTATIC, GUN_ITEM, "SPREAD_TRACKERS", apply
        );

        ClassNode stateCn = new ClassNode();
        new ClassReader(stateBytes).accept(stateCn, 0);
        int stateNeeds = processFieldInit(
            stateCn, "<init>", "()V", Opcodes.PUTFIELD, STATE, "byGun", apply
        );

        int total = gunNeeds + stateNeeds;
        if (!apply) {
            if (total == 0) {
                System.out.println("[OK] already patched (0 pending)");
                System.exit(0);
            } else {
                System.out.println("[NEEDS-PATCH] pending=" + total + " (gun=" + gunNeeds + ", state=" + stateNeeds + ")");
                System.exit(1);
            }
        }

        if (gunNeeds > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            gunCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out);
            Files.write(Path.of(args[3]), out);
        } else {
            Files.write(Path.of(args[3]), gunBytes);
        }

        if (stateNeeds > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            stateCn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out);
            Files.write(Path.of(args[4]), out);
        } else {
            Files.write(Path.of(args[4]), stateBytes);
        }
        System.out.println("[PATCHED] gun=" + gunNeeds + " state=" + stateNeeds);
    }
}
"""


def _find_asm_cp() -> str:
    env_dir = os.environ.get("OALGO_ASM_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"))
    gradle_modules = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    pat_jar = {
        "asm": re.compile(r"^asm-9\.\d+(?:\.\d+)?\.jar$"),
        "asm-tree": re.compile(r"^asm-tree-9\.\d+(?:\.\d+)?\.jar$"),
        "asm-analysis": re.compile(r"^asm-analysis-9\.\d+(?:\.\d+)?\.jar$"),
    }
    found: dict[str, Path] = {}
    for root in candidates:
        if root.is_dir():
            for p in sorted(root.iterdir()):
                if not p.is_file():
                    continue
                for k, rx in pat_jar.items():
                    if k not in found and rx.match(p.name):
                        found[k] = p
    if len(found) < 3 and gradle_modules.is_dir():
        for k, rx in pat_jar.items():
            if k in found:
                continue
            mod_dir = gradle_modules / k
            if mod_dir.is_dir():
                matches = sorted(
                    (p for p in mod_dir.rglob("*.jar") if rx.match(p.name)),
                    reverse=True,
                )
                if matches:
                    found[k] = matches[0]
    if len(found) < 3:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars (found: {found})")
    return os.pathsep.join(str(found[k]) for k in ("asm", "asm-tree", "asm-analysis"))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> tuple[object, int, list[str]]:
    with zipfile.ZipFile(path, "r") as z:
        bad = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij: list[str] = []
        for n in names:
            if n.startswith(("META-INF/jarjar/", "META-INF/jars/")) and n.endswith(".jar"):
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:
                        if inner.testzip() is not None:
                            bad_jij.append(n)
                except Exception as ex:
                    bad_jij.append(f"{n}:{ex}")
        return bad, dups, bad_jij


def _rewrite_zip(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_suffix(jar.suffix + ".s32tmp")
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                name = info.filename
                if name.upper().startswith("META-INF/") and name.upper().endswith((".SF", ".RSA", ".DSA", ".EC")):
                    continue
                data = replacements.get(name, zin.read(name))
                new_info = zipfile.ZipInfo(name, date_time=info.date_time)
                new_info.external_attr = info.external_attr
                if name.endswith("/") or name.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                zout.writestr(new_info, data)
        bad, dups, bad_jij = _verify_zip(tmp)
        if bad is not None or dups != 0 or bad_jij:
            raise RuntimeError(f"Archive check failed: testzip={bad} dups={dups} bad_jij={bad_jij}")
        os.replace(tmp, jar)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _run_helper(mode: str, jar: Path) -> subprocess.CompletedProcess[str]:
    cp = _find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="jegn_spread_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchJegnSpreadSync.java"
        java_file.write_text(JAVA_HELPER, encoding="utf-8")
        c = subprocess.run(["javac", "-cp", cp, str(java_file)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}")
        gun_in = tdir / "GunItem.class"
        state_in = tdir / "SpreadTrackerState.class"
        with zipfile.ZipFile(jar, "r") as z:
            gun_in.write_bytes(z.read(GUN_ITEM_CLS))
            state_in.write_bytes(z.read(STATE_CLS))
        if mode == "check":
            return subprocess.run(
                ["java", "-cp", cp + os.pathsep + str(tdir), "PatchJegnSpreadSync", "check", str(gun_in), str(state_in)],
                capture_output=True,
                text=True,
            )
        gun_out = tdir / "GunItem.out.class"
        state_out = tdir / "SpreadTrackerState.out.class"
        r = subprocess.run(
            [
                "java", "-cp", cp + os.pathsep + str(tdir), "PatchJegnSpreadSync",
                "apply", str(gun_in), str(state_in), str(gun_out), str(state_out),
            ],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"java apply failed:\n{r.stdout}\n{r.stderr}")
        if "[PATCHED] gun=0 state=0" not in r.stdout:
            _rewrite_zip(jar, {GUN_ITEM_CLS: gun_out.read_bytes(), STATE_CLS: state_out.read_bytes()})
        return r


def _run_self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="jegn_selftest_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar, a)
        shutil.copy2(jar, b)
        ra = _run_helper("apply", a)
        sha_a1 = _sha256(a)
        _run_helper("apply", a)
        sha_a2 = _sha256(a)
        idem = sha_a1 == sha_a2 and _run_helper("check", a).returncode == 0
        _run_helper("apply", b)
        det = sha_a1 == _sha256(b)

        # Negative test: strip synchronizedMap call from GunItem.<clinit> or re-insert raw WeakHashMap
        neg = tdir / "neg.jar"
        cp = _find_asm_cp()
        strip_java = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
public class StripSync {
    public static void main(String[] args) throws Exception {
        byte[] b = Files.readAllBytes(Path.of(args[0]));
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nx = n.getNext();
                    if (n instanceof MethodInsnNode m && "java/util/Collections".equals(m.owner) && "synchronizedMap".equals(m.name)) {
                        mn.instructions.remove(n);
                    }
                    n = nx;
                }
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Path.of(args[1]), cw.toByteArray());
    }
}
"""
        sj = tdir / "StripSync.java"
        sj.write_text(strip_java, encoding="utf-8")
        subprocess.run(["javac", "-cp", cp, str(sj)], check=True)
        gi = tdir / "g_in.class"
        go = tdir / "g_out.class"
        with zipfile.ZipFile(a, "r") as z:
            gi.write_bytes(z.read(GUN_ITEM_CLS))
        subprocess.run(["java", "-cp", cp + os.pathsep + str(tdir), "StripSync", str(gi), str(go)], check=True)
        shutil.copy2(a, neg)
        _rewrite_zip(neg, {GUN_ITEM_CLS: go.read_bytes()})
        neg_rc = _run_helper("check", neg).returncode
        neg_ok = neg_rc == 1
        bad, dups, bad_jij = _verify_zip(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} dups={dups} bad_jij={bad_jij}")
        print(f"  first_apply={ra.stdout.strip()} neg_rc={neg_rc}")
        return 0 if (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return _run_self_test(args.jar)
    r = _run_helper("check" if args.check else "apply", args.jar)
    if r.stdout:
        print(r.stdout.strip())
    if r.stderr:
        print(r.stderr.strip(), file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
