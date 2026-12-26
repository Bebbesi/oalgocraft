#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher: return ItemStack.EMPTY when ClientLevel is null
in SophisticatedCore ClientRecipeHelper.getResultItem(Recipe).

Prevents 200+ shutdown NullPointerExceptions ("level must not be null.") on 4-core PCs
when JEI-AsyncStart is still registering recipes while the player disconnects or closes
the client.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero new branch
targets, verified with `Analyzer(new BasicVerifier())`). Preserves `ZIP_STORED` on
directories and nested `*.jar`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Sophisticated-Suite-26.4.jar")
TARGET_CLS = "net/p3pp3rf1y/sophisticatedcore/compat/recipeviewers/common/ClientRecipeHelper.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchSophisticatedNullLevel {
    private static final String METHOD_NAME = "getResultItem";
    private static final String METHOD_DESC = "(Lnet/minecraft/world/item/crafting/Recipe;)Lnet/minecraft/world/item/ItemStack;";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "--check".equals(args[0]);
        Path clsPath = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(clsPath);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Method not found: " + METHOD_NAME + METHOD_DESC);
        }

        // Check if already patched: IFNONNULL followed by GETSTATIC ItemStack.EMPTY + ARETURN
        boolean alreadyPatched = false;
        TypeInsnNode newNpe = null;
        InsnNode athrowNode = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IFNONNULL) {
                AbstractInsnNode nxt = n.getNext();
                while (nxt != null && (nxt.getType() == AbstractInsnNode.LINE || nxt.getType() == AbstractInsnNode.LABEL)) {
                    nxt = nxt.getNext();
                }
                if (nxt instanceof FieldInsnNode fin
                        && fin.getOpcode() == Opcodes.GETSTATIC
                        && ITEM_STACK.equals(fin.owner)
                        && "EMPTY".equals(fin.name)) {
                    alreadyPatched = true;
                    break;
                }
                if (nxt instanceof TypeInsnNode tin
                        && tin.getOpcode() == Opcodes.NEW
                        && "java/lang/NullPointerException".equals(tin.desc)) {
                    newNpe = tin;
                    AbstractInsnNode cur = tin.getNext();
                    while (cur != null) {
                        if (cur.getOpcode() == Opcodes.ATHROW) {
                            athrowNode = (InsnNode) cur;
                            break;
                        }
                        cur = cur.getNext();
                    }
                    break;
                }
            }
        }

        if (checkOnly) {
            if (alreadyPatched) {
                System.out.println("CHECK_PASS");
                return;
            }
            System.out.println("CHECK_NEEDS_PATCH");
            System.exit(1);
        }

        if (alreadyPatched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (newNpe == null || athrowNode == null) {
            throw new IllegalStateException("Expected NPE throw sequence not found in " + METHOD_NAME);
        }

        // Replace NEW..ATHROW with GETSTATIC ItemStack.EMPTY; ARETURN
        InsnList repl = new InsnList();
        repl.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        repl.add(new InsnNode(Opcodes.ARETURN));
        target.instructions.insertBefore(newNpe, repl);

        AbstractInsnNode cur = newNpe;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            target.instructions.remove(cur);
            if (cur == athrowNode) {
                break;
            }
            cur = next;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(clsPath, out);
        System.out.println("PATCHED_OK");
    }
}
"""


def _find_asm_cp() -> str:
    gradle_modules = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    patterns = {
        "asm": re.compile(r"^asm-9\.\d+(?:\.\d+)?\.jar$"),
        "asm-tree": re.compile(r"^asm-tree-9\.\d+(?:\.\d+)?\.jar$"),
        "asm-analysis": re.compile(r"^asm-analysis-9\.\d+(?:\.\d+)?\.jar$"),
    }
    found: dict[str, Path] = {}
    if gradle_modules.is_dir():
        for root, _, files in os.walk(gradle_modules):
            for fn in files:
                for key, pat in patterns.items():
                    if key not in found and pat.match(fn):
                        found[key] = Path(root) / fn
    if len(found) != 3:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars (found: {found})")
    return os.pathsep.join(str(found[k]) for k in ("asm", "asm-tree", "asm-analysis"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify patch is applied")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR), help="Target Sophisticated-Suite JAR")
    args = ap.parse_args()

    jar_path = Path(args.jar)
    if not jar_path.exists():
        raise FileNotFoundError(jar_path)

    cp = _find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="patch_soph_null_") as td:
        td_path = Path(td)
        java_file = td_path / "PatchSophisticatedNullLevel.java"
        java_file.write_text(JAVA_HELPER, encoding="utf-8")
        c = subprocess.run(["javac", "-cp", cp, str(java_file)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}")

        cls_file = td_path / "ClientRecipeHelper.class"
        with zipfile.ZipFile(jar_path, "r") as zin:
            cls_file.write_bytes(zin.read(TARGET_CLS))

        mode = "--check" if args.check else "--patch"
        r = subprocess.run(
            ["java", "-cp", f"{td_path}{os.pathsep}{cp}", "PatchSophisticatedNullLevel", mode, str(cls_file)],
            capture_output=True, text=True,
        )
        if args.check:
            print(r.stdout.strip() or r.stderr.strip())
            return r.returncode
        if r.returncode != 0:
            raise RuntimeError(f"ASM patch failed:\n{r.stdout}\n{r.stderr}")

        status = r.stdout.strip()
        if status == "ALREADY_PATCHED":
            print(f"[SKIP] {jar_path.name} already patched")
            return 0

        patched_bytes = cls_file.read_bytes()
        fd, tmp_path = tempfile.mkstemp(prefix=".patch_soph_", suffix=".jar", dir=str(jar_path.parent))
        os.close(fd)
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
                for info in zin.infolist():
                    data = patched_bytes if info.filename == TARGET_CLS else zin.read(info.filename)
                    new_info = zipfile.ZipInfo(info.filename)
                    new_info.date_time = FIXED_ZIP_TIME if info.filename == TARGET_CLS else info.date_time
                    new_info.external_attr = info.external_attr
                    if info.is_dir() or info.filename.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    zout.writestr(new_info, data)
            with zipfile.ZipFile(tmp_path, "r") as zverify:
                bad = zverify.testzip()
                if bad is not None:
                    raise RuntimeError(f"Corrupt zip entry {bad}")
            os.replace(tmp_path, jar_path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise
        print(f"[PATCHED] {jar_path.name}: {TARGET_CLS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
