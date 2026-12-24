#!/usr/bin/env python3
"""
Dual-target OW2 ASM 9.x patcher for #2881:
1. JEI-Suite-26.4.jar (mezz/jei/library/load/PluginCallerTimerRunnable.class):
   Downgrades benign slow-plugin heartbeat in check() from LOGGER.error to
   LOGGER.debug so background JEI-AsyncStart produces 0 mod ERRORs in client
   logs (stop() still logs LOGGER.info completion time).
2. Darkhax-Suite-26.4.jar (net/darkhax/bookshelf/common/impl/data/ingredient/BlockTagIngredient.class):
   Overrides IngredientLogic.getMatchingItems() (eliminating the O(50,000 * |tag|)
   BuiltInRegistries.ITEM full scan on every recipe!) and caches an IdentityHashMap
   Set<Item> for O(1) zero-alloc test(ItemStack).

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS with
explicit F_FULL FrameNodes (never COMPUTE_FRAMES). Deterministic & idempotent.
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

JEI_CLASS = "mezz/jei/library/load/PluginCallerTimerRunnable.class"
BOOKSHELF_CLASS = "net/darkhax/bookshelf/common/impl/data/ingredient/BlockTagIngredient.class"

ASM_PATCHER_JAVA = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class JeiTimerBookshelfAsm {
    private static final String LOGGER = "org/apache/logging/log4j/Logger";
    private static final String LOGGER_DESC = "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)V";

    private static final String BTI = "net/darkhax/bookshelf/common/impl/data/ingredient/BlockTagIngredient";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String FIELD_ITEMS = "oalgo$matchingItems";
    private static final String FIELD_SET = "oalgo$itemSet";
    private static final String BUILD_METHOD = "oalgo$buildCaches";

    public static void main(String[] args) throws Exception {
        String kind = args[0]; // "jei" or "bookshelf"
        String mode = args[1]; // "check" or "apply"
        Path inPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if ("jei".equals(kind)) {
            handleJei(cn, mode, args.length > 3 ? Path.of(args[3]) : null);
        } else if ("bookshelf".equals(kind)) {
            handleBookshelf(cn, mode, args.length > 3 ? Path.of(args[3]) : null);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
    }

    private static void handleJei(ClassNode cn, String mode, Path outPath) throws Exception {
        MethodNode check = null;
        for (MethodNode m : cn.methods) {
            if ("check".equals(m.name) && "()V".equals(m.desc)) {
                check = m;
                break;
            }
        }
        if (check == null) {
            throw new IllegalStateException("check()V not found in PluginCallerTimerRunnable");
        }

        int errorCalls = 0;
        int debugCalls = 0;
        for (AbstractInsnNode insn = check.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode mi) {
                if (LOGGER.equals(mi.owner) && LOGGER_DESC.equals(mi.desc)) {
                    if ("error".equals(mi.name)) {
                        errorCalls++;
                    } else if ("debug".equals(mi.name)) {
                        debugCalls++;
                    }
                }
            }
        }

        boolean alreadyPatched = (errorCalls == 0 && debugCalls == 1);
        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (alreadyPatched) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (errorCalls != 1) {
            throw new IllegalStateException("Expected 1 Logger.error call in check(), found " + errorCalls);
        }

        for (AbstractInsnNode insn = check.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEINTERFACE && insn instanceof MethodInsnNode mi) {
                if (LOGGER.equals(mi.owner) && "error".equals(mi.name) && LOGGER_DESC.equals(mi.desc)) {
                    mi.name = "debug";
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED_OK");
    }

    private static void handleBookshelf(ClassNode cn, String mode, Path outPath) throws Exception {
        boolean hasField = false;
        for (FieldNode f : cn.fields) {
            if (FIELD_ITEMS.equals(f.name)) {
                hasField = true;
                break;
            }
        }

        if ("check".equals(mode)) {
            System.out.println(hasField ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (hasField) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode testMethod = null;
        for (MethodNode m : cn.methods) {
            if ("test".equals(m.name) && ("(L" + ITEM_STACK + ";)Z").equals(m.desc)) {
                testMethod = m;
                break;
            }
        }
        if (testMethod == null) {
            throw new IllegalStateException("test(ItemStack)Z not found in " + BTI);
        }

        // Add volatile transient cache fields
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_TRANSIENT,
                FIELD_ITEMS,
                "Ljava/util/List;",
                null,
                null
        ));
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE | Opcodes.ACC_TRANSIENT,
                FIELD_SET,
                "Ljava/util/Set;",
                null,
                null
        ));

        // Add private void oalgo$buildCaches()
        MethodNode build = new MethodNode(Opcodes.ACC_PRIVATE, BUILD_METHOD, "()V", null, null);
        InsnList bi = build.instructions;
        LabelNode loopHead = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        Object[] loopLocals = new Object[]{
                BTI, "java/util/List", Opcodes.INTEGER, "java/util/Set", "java/util/List", Opcodes.INTEGER
        };

        // List stacks = this.getAllMatchingStacks();
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BTI, "getAllMatchingStacks", "()Ljava/util/List;", false));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // int n = stacks.size();
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        bi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // Set set = Collections.newSetFromMap(new IdentityHashMap(n * 2 + 1));
        bi.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        bi.add(new InsnNode(Opcodes.DUP));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bi.add(new InsnNode(Opcodes.ICONST_2));
        bi.add(new InsnNode(Opcodes.IMUL));
        bi.add(new InsnNode(Opcodes.ICONST_1));
        bi.add(new InsnNode(Opcodes.IADD));
        bi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        bi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // List items = new ArrayList(n);
        bi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        bi.add(new InsnNode(Opcodes.DUP));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // int i = 0;
        bi.add(new InsnNode(Opcodes.ICONST_0));
        bi.add(new VarInsnNode(Opcodes.ISTORE, 5));

        bi.add(loopHead);
        bi.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        bi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));

        // Item item = ((ItemStack) stacks.get(i)).getItem();
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        bi.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        bi.add(new InsnNode(Opcodes.DUP));
        // if (set.add(item)) items.add(item);
        bi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bi.add(new InsnNode(Opcodes.SWAP));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        bi.add(new JumpInsnNode(Opcodes.IFEQ, loopNext));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bi.add(new InsnNode(Opcodes.SWAP));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        bi.add(new InsnNode(Opcodes.POP));
        bi.add(new IincInsnNode(5, 1));
        bi.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        bi.add(loopNext);
        bi.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 1, new Object[]{ITEM}));
        bi.add(new InsnNode(Opcodes.POP));
        bi.add(new IincInsnNode(5, 1));
        bi.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        bi.add(loopEnd);
        bi.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bi.add(new FieldInsnNode(Opcodes.PUTFIELD, BTI, FIELD_SET, "Ljava/util/Set;"));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bi.add(new FieldInsnNode(Opcodes.PUTFIELD, BTI, FIELD_ITEMS, "Ljava/util/List;"));
        bi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(build);

        // Add public List<Item> getMatchingItems() overriding IngredientLogic default O(50,000 * |tag|) scan
        MethodNode gmi = new MethodNode(Opcodes.ACC_PUBLIC, "getMatchingItems", "()Ljava/util/List;", null, null);
        InsnList gi = gmi.instructions;
        LabelNode gmiReady = new LabelNode();
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, BTI, FIELD_ITEMS, "Ljava/util/List;"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new JumpInsnNode(Opcodes.IFNONNULL, gmiReady));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BTI, BUILD_METHOD, "()V", false));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new FieldInsnNode(Opcodes.GETFIELD, BTI, FIELD_ITEMS, "Ljava/util/List;"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gi.add(gmiReady);
        gi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{BTI, "java/util/List"}, 0, new Object[0]));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gmi);

        // Rewrite test(ItemStack)Z to O(1) IdentityHashMap lookup
        testMethod.instructions.clear();
        testMethod.tryCatchBlocks.clear();
        testMethod.localVariables = null;
        InsnList ti = testMethod.instructions;
        LabelNode retFalse = new LabelNode();
        LabelNode nonEmpty = new LabelNode();
        LabelNode haveSet = new LabelNode();

        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        ti.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));

        ti.add(retFalse);
        ti.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{BTI, ITEM_STACK}, 0, new Object[0]));
        ti.add(new InsnNode(Opcodes.ICONST_0));
        ti.add(new InsnNode(Opcodes.IRETURN));

        ti.add(nonEmpty);
        ti.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{BTI, ITEM_STACK}, 0, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, BTI, FIELD_SET, "Ljava/util/Set;"));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new JumpInsnNode(Opcodes.IFNONNULL, haveSet));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BTI, BUILD_METHOD, "()V", false));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new FieldInsnNode(Opcodes.GETFIELD, BTI, FIELD_SET, "Ljava/util/Set;"));
        ti.add(new VarInsnNode(Opcodes.ASTORE, 2));

        ti.add(haveSet);
        ti.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{BTI, ITEM_STACK, "java/util/Set"}, 0, new Object[0]));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        ti.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        ti.add(new InsnNode(Opcodes.IRETURN));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
        System.out.println("PATCHED_OK");
    }
}
'''


def _find_jdk() -> tuple[str, str]:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) if os.environ.get("JAVA_HOME") else None,
        Path(r"C:\oalgocraft\_build\jdk25"),
    ]
    for base in candidates:
        if base and (base / "bin" / "javac.exe").exists():
            return str(base / "bin" / "javac.exe"), str(base / "bin" / "java.exe")
        if base and (base / "bin" / "javac").exists():
            return str(base / "bin" / "javac"), str(base / "bin" / "java")
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    raise RuntimeError("JDK not found (set JAVA_HOME or install JDK 25)")


def _find_asm_cp() -> str:
    env_cp = os.environ.get("OALGO_ASM_CP")
    if env_cp:
        return env_cp
    roots = [
        Path(r"C:\oalgocraft\_build\asm-libs"),
        Path(r"C:\oalgocraft\_build\asm"),
        Path(r"C:\oalgocraft\_tools\asm"),
    ]
    for root in roots:
        if root.exists():
            jars = sorted(str(p) for p in root.glob("asm*.jar"))
            if len(jars) >= 2:
                return os.pathsep.join(jars)
    gradle_cache = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_cache.exists():
        needed = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            matches = sorted((gradle_cache / art).rglob(f"{art}-9.*.jar"))
            if matches:
                needed.append(str(matches[-1]))
        if len(needed) >= 2:
            return os.pathsep.join(needed)
    raise RuntimeError("OW2 ASM 9.x JARs not found")


def _compile_helper(tmp: Path, javac: str, asm_cp: str) -> Path:
    src = tmp / "JeiTimerBookshelfAsm.java"
    src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")
    return tmp


def _rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.create_system = info.create_system
            if info.filename in replacements:
                zout.writestr(new_info, replacements[info.filename])
            else:
                zout.writestr(new_info, zin.read(info.filename))
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch JEI PluginCallerTimerRunnable and Bookshelf BlockTagIngredient.")
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Check if JAR is already patched (0=patched, 1=unpatched, 2=invalid)")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patch idempotently to JAR")
    ap.add_argument("--target", choices=("auto", "jei", "bookshelf"), default="auto", help="Target class family")
    ap.add_argument("jar", type=Path, help="Path to JEI-Suite-26.4.jar or Darkhax-Suite-26.4.jar")
    args = ap.parse_args()

    jar_path: Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if args.target == "jei" or (args.target == "auto" and JEI_CLASS in names):
            kind, target_cls = "jei", JEI_CLASS
        elif args.target == "bookshelf" or (args.target == "auto" and BOOKSHELF_CLASS in names):
            kind, target_cls = "bookshelf", BOOKSHELF_CLASS
        else:
            print(f"ERROR: Missing target classes in {jar_path}", file=sys.stderr)
            return 2
        if target_cls not in names:
            print(f"ERROR: Missing {target_cls} in {jar_path}", file=sys.stderr)
            return 2
        orig_bytes = zf.read(target_cls)

    javac, java = _find_jdk()
    asm_cp = _find_asm_cp()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, javac, asm_cp)
        in_cls = tmp / "Target.class"
        out_cls = tmp / "Target.out.class"
        in_cls.write_bytes(orig_bytes)

        cp = f"{tmp}{os.pathsep}{asm_cp}"
        sub_mode = "check" if args.check else "apply"
        res = subprocess.run(
            [java, "-cp", cp, "JeiTimerBookshelfAsm", kind, sub_mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"ERROR: ASM tool failed:\n{res.stderr}\n{res.stdout}", file=sys.stderr)
            return 2

        status = res.stdout.strip()
        if args.check:
            if status == "PATCHED":
                print(f"OK (already patched, {kind}): {jar_path.name}")
                return 0
            print(f"UNPATCHED ({kind}): {jar_path.name}")
            return 1

        if status == "ALREADY_PATCHED":
            print(f"NOOP (already patched, {kind}): {jar_path.name}")
            return 0
        if status != "PATCHED_OK":
            print(f"ERROR: Unexpected ASM output: {status}", file=sys.stderr)
            return 2

        _rewrite_jar_atomic(jar_path, {target_cls: out_cls.read_bytes()})
        print(f"PATCHED ({kind}): {jar_path.name} (1 class)")
        return 0


if __name__ == "__main__":
    sys.exit(main())
