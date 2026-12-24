#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Curios-Suite leaked Transaction.open(null) (#3234 / #3236).

Fixes live dedicated server crash:
  java.lang.IllegalStateException: A root transaction of
  `interface top.theillusivec4.curios.api.type.inventory.IDynamicStackHandler`
  is already active on this thread Thread[...,Server thread,...]

Root cause:
  All 4 `Transaction.open(null)` callsites in `Curios-Suite-26.4.jar` passed `Transaction.open(null)`
  inline as a method argument with ZERO `commit()` and ZERO `close()` (no try/finally), leaking an
  active root transaction on the Server thread until the next `Transaction.openRoot()` crashed:
  1. `top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler#insertItem`
  2. `top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler#extractItem`
  3. `top/theillusivec4/curios/common/CuriosCommonEvents#lambda$curioRightClick$1` (simulate check)
  4. `top/theillusivec4/curios/common/capability/CurioInventoryCapability#lambda$handleInvalidStacks$0`

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + exact explicit FrameNodes):
- Emits `top/theillusivec4/curios/OalgoCuriosTx.class` with 4 static helpers (`insertCommit`,
  `extractCommit`, `extractSimulate`, `placeBackCommit`), each opening
  `Transaction.open(Transaction.getCurrentOpenedTransaction())` (safe for both root and nested
  callers!) and ALWAYS closing `tx.close()` in a `try/finally` block (committing on `insertCommit`,
  `extractCommit`, and `placeBackCommit`, and NOT committing on `extractSimulate`).
- Rewrites all 4 callsites in-place (deleting `ACONST_NULL; INVOKESTATIC Transaction.open` and
  replacing the target invoke with `INVOKESTATIC OalgoCuriosTx.<helper>`), leaving ZERO
  StackMapTable changes in existing Curios classes.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Curios-Suite-26.4.jar")
HELPER_CLASS = "top/theillusivec4/curios/OalgoCuriosTx.class"
TARGET_CLASSES = (
    "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler.class",
    "top/theillusivec4/curios/common/CuriosCommonEvents.class",
    "top/theillusivec4/curios/common/capability/CurioInventoryCapability.class",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchCuriosTxLeak {
    private static final String HELPER = "top/theillusivec4/curios/OalgoCuriosTx";
    private static final String DYN_HANDLER = "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler";
    private static final String EVENTS = "top/theillusivec4/curios/common/CuriosCommonEvents";
    private static final String CAP = "top/theillusivec4/curios/common/capability/CurioInventoryCapability";
    private static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String RESOURCE = "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String ITEM_RES = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String PLAYER_WRAP = "net/neoforged/neoforge/transfer/item/PlayerInventoryWrapper";

    private static final String INSERT_COMMIT_DESC = "(L" + DYN_HANDLER + ";IL" + RESOURCE + ";I)I";
    private static final String EXTRACT_COMMIT_DESC = "(L" + DYN_HANDLER + ";IL" + RESOURCE + ";I)I";
    private static final String EXTRACT_SIM_DESC = "(L" + DYN_HANDLER + ";IL" + RESOURCE + ";I)I";
    private static final String PLACE_BACK_DESC = "(L" + PLAYER_WRAP + ";L" + ITEM_RES + ";I)V";

    private static MethodNode buildIntHandlerMethod(String name, String opName, boolean commit) {
        // (IDynamicStackHandler 0, int slot 1, Resource res 2, int amount 3) -> int
        // local 4 = Transaction tx, local 5 = int moved, local 6 = Throwable ex
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, INSERT_COMMIT_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();
        LabelNode noCommit = new LabelNode();

        Object[] catchLocals = new Object[]{DYN_HANDLER, Opcodes.INTEGER, RESOURCE, Opcodes.INTEGER, TX};
        Object[] commitLocals = new Object[]{DYN_HANDLER, Opcodes.INTEGER, RESOURCE, Opcodes.INTEGER, TX, Opcodes.INTEGER};

        InsnList insns = mn.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        insns.add(tryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DYN_HANDLER, opName,
                "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I", true));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 5));
        if (commit) {
            insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
            insns.add(new JumpInsnNode(Opcodes.IFLE, noCommit));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
            insns.add(noCommit);
            insns.add(new FrameNode(Opcodes.F_FULL, commitLocals.length, commitLocals, 0, new Object[]{}));
        }
        insns.add(tryEnd);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(catchHandler);
        insns.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));
        return mn;
    }

    private static MethodNode buildPlaceBackCommit() {
        // (PlayerInventoryWrapper 0, ItemResource 1, int amount 2) -> void
        // local 3 = Transaction tx, local 4 = Throwable ex
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "placeBackCommit", PLACE_BACK_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        Object[] catchLocals = new Object[]{PLAYER_WRAP, ITEM_RES, Opcodes.INTEGER, TX};

        InsnList insns = mn.instructions;
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "open", "(L" + TX_CTX + ";)L" + TX + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(tryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER_WRAP, "placeItemBackInInventory",
                "(L" + ITEM_RES + ";IL" + TX_CTX + ";)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
        insns.add(tryEnd);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(catchHandler);
        insns.add(new FrameNode(Opcodes.F_FULL, catchLocals.length, catchLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, null));
        return mn;
    }

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        cn.methods.add(buildIntHandlerMethod("insertCommit", "insert", true));
        cn.methods.add(buildIntHandlerMethod("extractCommit", "extract", true));
        cn.methods.add(buildIntHandlerMethod("extractSimulate", "extract", false));
        cn.methods.add(buildPlaceBackCommit());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static int rewriteCallsite(MethodNode mn, String targetOwner, String targetName, String targetDesc,
                                       String helperName, String helperDesc, boolean apply) {
        // Returns: 1 = unpatched found (and patched if apply), 2 = already patched, 0 = not found
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKESTATIC
                    && HELPER.equals(m.owner)
                    && helperName.equals(m.name)
                    && helperDesc.equals(m.desc)) {
                return 2;
            }
            if (insn instanceof MethodInsnNode m
                    && targetOwner.equals(m.owner)
                    && targetName.equals(m.name)
                    && targetDesc.equals(m.desc)) {
                AbstractInsnNode prev1 = prevReal(m.getPrevious());
                AbstractInsnNode prev2 = prev1 != null ? prevReal(prev1.getPrevious()) : null;
                if (prev1 instanceof MethodInsnNode openCall
                        && openCall.getOpcode() == Opcodes.INVOKESTATIC
                        && TX.equals(openCall.owner)
                        && "open".equals(openCall.name)
                        && ("(L" + TX_CTX + ";)L" + TX + ";").equals(openCall.desc)
                        && prev2 != null && prev2.getOpcode() == Opcodes.ACONST_NULL) {
                    if (apply) {
                        mn.instructions.remove(prev2);
                        mn.instructions.remove(prev1);
                        mn.instructions.set(m, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, helperName, helperDesc, false));
                    }
                    return 1;
                }
            }
        }
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        boolean apply = "--apply".equals(mode);

        byte[] expectedHelper = buildHelperClass();
        Path inHelper = inDir.resolve(HELPER + ".class");
        boolean helperOk = Files.isRegularFile(inHelper) && Arrays.equals(Files.readAllBytes(inHelper), expectedHelper);

        int unpatched = 0;
        int patched = 0;
        int missing = 0;

        // 1. IDynamicStackHandler
        {
            String rel = DYN_HANDLER + ".class";
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inDir.resolve(rel))).accept(cn, 0);
            boolean mod = false;
            int rIns = 0, rExt = 0;
            for (MethodNode mn : cn.methods) {
                if ("insertItem".equals(mn.name) && "(ILnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;".equals(mn.desc)) {
                    rIns = rewriteCallsite(mn, DYN_HANDLER, "insert", "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I", "insertCommit", INSERT_COMMIT_DESC, apply);
                    if (rIns == 1) mod = true;
                } else if ("extractItem".equals(mn.name) && "(IIZ)Lnet/minecraft/world/item/ItemStack;".equals(mn.desc)) {
                    rExt = rewriteCallsite(mn, DYN_HANDLER, "extract", "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I", "extractCommit", EXTRACT_COMMIT_DESC, apply);
                    if (rExt == 1) mod = true;
                }
            }
            for (int r : new int[]{rIns, rExt}) {
                if (r == 1) unpatched++; else if (r == 2) patched++; else missing++;
            }
            if (apply && mod) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
            }
        }

        // 2. CuriosCommonEvents
        {
            String rel = EVENTS + ".class";
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inDir.resolve(rel))).accept(cn, 0);
            boolean mod = false;
            int rSim = 0;
            for (MethodNode mn : cn.methods) {
                if ("lambda$curioRightClick$1".equals(mn.name)) {
                    rSim = rewriteCallsite(mn, DYN_HANDLER, "extract", "(IL" + RESOURCE + ";IL" + TX_CTX + ";)I", "extractSimulate", EXTRACT_SIM_DESC, apply);
                    if (rSim == 1) mod = true;
                }
            }
            if (rSim == 1) unpatched++; else if (rSim == 2) patched++; else missing++;
            if (apply && mod) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
            }
        }

        // 3. CurioInventoryCapability
        {
            String rel = CAP + ".class";
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(inDir.resolve(rel))).accept(cn, 0);
            boolean mod = false;
            int rPb = 0;
            for (MethodNode mn : cn.methods) {
                if ("lambda$handleInvalidStacks$0".equals(mn.name)) {
                    rPb = rewriteCallsite(mn, PLAYER_WRAP, "placeItemBackInInventory", "(L" + ITEM_RES + ";IL" + TX_CTX + ";)V", "placeBackCommit", PLACE_BACK_DESC, apply);
                    if (rPb == 1) mod = true;
                }
            }
            if (rPb == 1) unpatched++; else if (rPb == 2) patched++; else missing++;
            if (apply && mod) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
            }
        }

        if (missing > 0) {
            System.err.println("MISSING_TARGETS (missing=" + missing + ", unpatched=" + unpatched + ", patched=" + patched + ")");
            System.exit(2);
        }

        if ("--check".equals(mode)) {
            if (helperOk && unpatched == 0 && patched == 4) {
                System.out.println("ALREADY_PATCHED Curios-Suite Transaction leaks (4/4)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH Curios-Suite Transaction leaks (unpatched=" + unpatched + ", patched=" + patched + ", helperOk=" + helperOk + ")");
            System.exit(1);
        }

        if (apply) {
            if (helperOk && unpatched == 0 && patched == 4) {
                System.out.println("NOOP_ALREADY_PATCHED Curios-Suite Transaction leaks (4/4)");
                System.exit(0);
            }
            Path dst = outDir.resolve(HELPER + ".class");
            Files.createDirectories(dst.getParent());
            Files.write(dst, expectedHelper);
            System.out.println("PATCHED Curios-Suite Transaction leaks (rewritten=" + unpatched + ", total=4)");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_asm_cp() -> str:
    candidates = [
        Path(r"C:\oalgocraft\_qa_museum\srv_after_v5_test\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    for base in candidates:
        if not base.is_dir():
            continue
        jars = sorted(base.rglob("asm*.jar"))
        asm_core = [str(j) for j in jars if j.name.startswith(("asm-9.", "asm-tree-9."))]
        if len(asm_core) >= 2:
            return os.pathsep.join(asm_core)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm + asm-tree)")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for zi in zin.infolist():
            if zi.filename in updates:
                nzi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[zi.filename])
                written.add(zi.filename)
            else:
                data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if (zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"))
                    else zi.compress_type
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
        for name in sorted(updates.keys()):
            if name not in written:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[name])
    os.replace(tmp_jar, jar_path)


def run_patch(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for tc in TARGET_CLASSES:
            if tc not in names:
                print(f"ERROR: {tc} not found in {jar_path}", file=sys.stderr)
                return 2

        with tempfile.TemporaryDirectory(prefix="curios_tx_") as td:
            td_path = Path(td)
            in_dir = td_path / "in"
            out_dir = td_path / "out"
            in_dir.mkdir()
            for entry in (*TARGET_CLASSES, HELPER_CLASS):
                if entry in names:
                    dst = in_dir / entry
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(entry))

            java_src = td_path / "PatchCuriosTxLeak.java"
            java_src.write_text(JAVA_HELPER, encoding="utf-8")
            cp = find_asm_cp()

            c = subprocess.run(["javac", "-cp", cp, str(java_src)], capture_output=True, text=True)
            if c.returncode != 0:
                print(c.stderr, file=sys.stderr)
                return 2

            r = subprocess.run(
                ["java", "-cp", f"{td_path}{os.pathsep}{cp}", "PatchCuriosTxLeak", mode, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if r.stdout:
                print(r.stdout.strip())
            if r.stderr:
                print(r.stderr.strip(), file=sys.stderr)
            if r.returncode != 0 or mode == "--check":
                return r.returncode

            updates: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                updates[rel] = p.read_bytes()

    if updates:
        rewrite_jar(jar_path, updates)
        print(f"WROTE {len(updates)} entries -> {jar_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    return run_patch(args.jar, "--apply" if args.apply else "--check")


if __name__ == "__main__":
    sys.exit(main())
