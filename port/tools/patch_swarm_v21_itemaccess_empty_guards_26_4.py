#!/usr/bin/env python3
"""Deterministic ASM patcher guarding ItemAccess.forStack(ItemStack) against null/empty
ItemStacks across 6 MC 26.4 / NeoForge 26.4 JARs.

NeoForge 26.4's ItemAccess.forStack(ItemStack) throws
IllegalArgumentException("Expected stack to be non-empty.") when passed ItemStack.EMPTY.
This tool adds early `if (stack == null || stack.isEmpty()) return <default>;` guards to
all high-risk unguarded callsites identified outside Create-Suite and ArsNouveau-Suite:

  --target enderio         (EnderIO-Suite-26.4.jar):
      - com/enderio/core/common/energy/ItemStackEnergy:
          getMaxEnergyStored, getEnergyStored, hasEnergy, setFull, setEmpty, set,
          insertEnergy, extractEnergy (8 methods)
      - com/enderio/enderio/content/machines/wired_charger/WiredChargerBlockEntity:
          acceptItem, chargeItem (2 methods)
  --target flux            (FluxNetworks-26.4-8.1.0-SNAPSHOT.jar):
      - sonar/fluxnetworks/common/util/FluxUtils: get (1 method)
  --target powah           (Powah-26.4.0-alpha.jar):
      - owmii/powah/util/ChargeUtil: isChargeableItem, getStored (2 methods)
  --target storagenetwork  (StorageNetwork-Suite-26.4.jar):
      - com/lothrazar/library/util/CapabilityUtil: energy, fluid, item (3 methods)
  --target supermartijn642 (SuperMartijn642-Suite-26.4.jar):
      - com/supermartijn642/trashcans/TrashCanResourceHandlers:
          doesItemContainFluid, doesItemHaveFluidHandler,
          doesItemContainEnergy, doesItemHaveEnergyHandler (4 methods)
  --target ae2             (AE2-Suite-26.4.jar, preserves #301 + #314):
      - appeng/api/features/P2PTunnelAttunement:
          lambda$registerItemAccessAttunementApi$0 (1 method)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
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

TARGETS: dict[str, list[str]] = {
    "enderio": [
        "com/enderio/core/common/energy/ItemStackEnergy.class",
        "com/enderio/enderio/content/machines/wired_charger/WiredChargerBlockEntity.class",
    ],
    "flux": [
        "sonar/fluxnetworks/common/util/FluxUtils.class",
    ],
    "powah": [
        "owmii/powah/util/ChargeUtil.class",
    ],
    "storagenetwork": [
        "com/lothrazar/library/util/CapabilityUtil.class",
    ],
    "supermartijn642": [
        "com/supermartijn642/trashcans/TrashCanResourceHandlers.class",
    ],
    "ae2": [
        "appeng/api/features/P2PTunnelAttunement.class",
    ],
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class ItemAccessEmptyGuardPatcher implements Opcodes {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String ENERGY_HANDLER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";

    private static final String CLS_EIO_ENERGY = "com/enderio/core/common/energy/ItemStackEnergy";
    private static final String CLS_EIO_CHARGER =
            "com/enderio/enderio/content/machines/wired_charger/WiredChargerBlockEntity";
    private static final String CLS_FLUX = "sonar/fluxnetworks/common/util/FluxUtils";
    private static final String CLS_POWAH = "owmii/powah/util/ChargeUtil";
    private static final String CLS_STORAGENET = "com/lothrazar/library/util/CapabilityUtil";
    private static final String CLS_TRASH = "com/supermartijn642/trashcans/TrashCanResourceHandlers";
    private static final String CLS_AE2 = "appeng/api/features/P2PTunnelAttunement";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: ItemAccessEmptyGuardPatcher <target> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = processTarget(target, dir, apply);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED_METHODS=" + pending);
    }

    private static int processTarget(String target, Path dir, boolean apply) throws IOException {
        List<String> classes = switch (target) {
            case "enderio" -> List.of(CLS_EIO_ENERGY, CLS_EIO_CHARGER);
            case "flux" -> List.of(CLS_FLUX);
            case "powah" -> List.of(CLS_POWAH);
            case "storagenetwork" -> List.of(CLS_STORAGENET);
            case "supermartijn642" -> List.of(CLS_TRASH);
            case "ae2" -> List.of(CLS_AE2);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };
        int totalPatched = 0;
        for (String internalName : classes) {
            Path p = dir.resolve(internalName + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing class: " + internalName);
                System.exit(2);
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            int n = patchClass(cn);
            totalPatched += n;
            if (apply && n > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(p, cw.toByteArray());
            }
        }
        return totalPatched;
    }

    private static int patchClass(ClassNode cn) {
        int patched = 0;
        switch (cn.name) {
            case CLS_EIO_ENERGY -> {
                patched += guardEntry(cn, "getMaxEnergyStored", "(L" + ITEM_STACK + ";)I", 0);
                patched += guardEntry(cn, "getEnergyStored", "(L" + ITEM_STACK + ";)I", 0);
                patched += guardEntry(cn, "hasEnergy", "(L" + ITEM_STACK + ";I)Z", 0);
                patched += guardEntry(cn, "setFull", "(L" + ITEM_STACK + ";)V", 0);
                patched += guardEntry(cn, "setEmpty", "(L" + ITEM_STACK + ";)V", 0);
                patched += guardEntry(cn, "set", "(L" + ITEM_STACK + ";I)V", 0);
                patched += guardEntry(
                        cn,
                        "insertEnergy",
                        "(L" + ITEM_STACK + ";ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I",
                        0);
                patched += guardEntry(
                        cn,
                        "extractEnergy",
                        "(L" + ITEM_STACK + ";ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I",
                        0);
            }
            case CLS_EIO_CHARGER -> {
                patched += guardEntry(cn, "acceptItem", "(L" + ITEM_STACK + ";)Z", 1);
                patched += guardWiredChargerChargeItem(cn);
            }
            case CLS_FLUX -> {
                patched += guardEntry(
                        cn,
                        "get",
                        "(L" + ITEM_STACK + ";Lnet/neoforged/neoforge/capabilities/ItemCapability;)Ljava/lang/Object;",
                        0);
            }
            case CLS_POWAH -> {
                patched += guardEntry(cn, "isChargeableItem", "(L" + ITEM_STACK + ";)Z", 0);
                patched += guardEntry(cn, "getStored", "(L" + ITEM_STACK + ";)J", 0);
            }
            case CLS_STORAGENET -> {
                patched += guardEntry(
                        cn, "energy", "(L" + ITEM_STACK + ";)Lcom/lothrazar/library/cap/compat/IEnergyStorage;", 0);
                patched += guardEntry(
                        cn, "fluid", "(L" + ITEM_STACK + ";)Lcom/lothrazar/library/cap/compat/IFluidHandler;", 0);
                patched += guardEntry(
                        cn, "item", "(L" + ITEM_STACK + ";)Lcom/lothrazar/library/cap/compat/IItemHandler;", 0);
            }
            case CLS_TRASH -> {
                patched += guardEntry(cn, "doesItemContainFluid", "(L" + ITEM_STACK + ";)Z", 0);
                patched += guardEntry(cn, "doesItemHaveFluidHandler", "(L" + ITEM_STACK + ";)Z", 0);
                patched += guardEntry(cn, "doesItemContainEnergy", "(L" + ITEM_STACK + ";)Z", 0);
                patched += guardEntry(cn, "doesItemHaveEnergyHandler", "(L" + ITEM_STACK + ";)Z", 0);
            }
            case CLS_AE2 -> {
                patched += guardEntry(
                        cn,
                        "lambda$registerItemAccessAttunementApi$0",
                        "(Lnet/neoforged/neoforge/capabilities/ItemCapability;L" + ITEM_STACK + ";)Z",
                        1);
            }
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        return patched;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        System.err.println("Missing method: " + cn.name + "#" + name + desc);
        System.exit(2);
        return null;
    }

    private static boolean hasEmptyCheckBeforeForStack(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (ITEM_STACK.equals(mi.owner) && "isEmpty".equals(mi.name) && "()Z".equals(mi.desc)) {
                    return true;
                }
                if (ITEM_ACCESS.equals(mi.owner) && "forStack".equals(mi.name)) {
                    return false;
                }
            }
        }
        System.err.println("Expected ItemAccess.forStack in " + mn.name + mn.desc);
        System.exit(2);
        return false;
    }

    private static void addDefaultReturn(InsnList il, Type retType) {
        switch (retType.getSort()) {
            case Type.VOID -> il.add(new InsnNode(RETURN));
            case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> {
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(IRETURN));
            }
            case Type.LONG -> {
                il.add(new InsnNode(LCONST_0));
                il.add(new InsnNode(LRETURN));
            }
            case Type.FLOAT -> {
                il.add(new InsnNode(FCONST_0));
                il.add(new InsnNode(FRETURN));
            }
            case Type.DOUBLE -> {
                il.add(new InsnNode(DCONST_0));
                il.add(new InsnNode(DRETURN));
            }
            case Type.OBJECT, Type.ARRAY -> {
                il.add(new InsnNode(ACONST_NULL));
                il.add(new InsnNode(ARETURN));
            }
            default -> throw new IllegalStateException("Unsupported return type: " + retType);
        }
    }

    private static int guardEntry(ClassNode cn, String name, String desc, int stackSlot) {
        MethodNode mn = requireMethod(cn, name, desc);
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        Type retType = Type.getReturnType(desc);
        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new JumpInsnNode(IFNULL, lEmpty));
        guard.add(new VarInsnNode(ALOAD, stackSlot));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, lCont));
        guard.add(lEmpty);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        addDefaultReturn(guard, retType);
        guard.add(lCont);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(guard);
        return 1;
    }

    private static int guardWiredChargerChargeItem(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "chargeItem", "()V");
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        VarInsnNode storeStack = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 1) {
                storeStack = vi;
                break;
            }
        }
        if (storeStack == null) {
            System.err.println("Could not locate astore_1 in WiredChargerBlockEntity.chargeItem");
            System.exit(2);
        }
        // Adjust the first subsequent F_APPEND [ItemStack, EnergyHandler] frame to F_APPEND [EnergyHandler]
        // because our inserted L_empty/L_cont frames already append ItemStack to local slot 1.
        FrameNode firstAppend = null;
        for (AbstractInsnNode n = storeStack.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type == F_APPEND
                        && fn.local != null
                        && fn.local.size() == 2
                        && ITEM_STACK.equals(fn.local.get(0))
                        && ENERGY_HANDLER.equals(fn.local.get(1))) {
                    firstAppend = fn;
                }
                break;
            }
        }
        if (firstAppend == null) {
            System.err.println("Unexpected first StackMapTable frame in WiredChargerBlockEntity.chargeItem");
            System.exit(2);
        }
        List<Object> reduced = new ArrayList<>();
        reduced.add(ENERGY_HANDLER);
        firstAppend.local = reduced;

        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new JumpInsnNode(IFNULL, lEmpty));
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, lCont));
        guard.add(lEmpty);
        guard.add(new FrameNode(F_APPEND, 1, new Object[] {ITEM_STACK}, 0, null));
        guard.add(new InsnNode(RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(storeStack, guard);
        return 1;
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
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        repo_root.parent / "_build",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        candidates = sorted(
            root.rglob("asm-*.jar"),
            key=lambda p: tuple(int(x) for x in p.stem.rsplit("-", 1)[-1].split(".") if x.isdigit()),
            reverse=True,
        )
        for candidate in candidates:
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif (
                name.startswith("asm-")
                and not any(
                    name.startswith(p)
                    for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
                )
                and asm_core is None
            ):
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
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(target: str, mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "ItemAccessEmptyGuardPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "ItemAccessEmptyGuardPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ia_guard_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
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
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Guard ItemAccess.forStack(ItemStack) against null/empty ItemStacks"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply guards deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    required_entries = TARGETS[args.target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in required_entries:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req} for target {args.target}", file=sys.stderr)
                return 2
        extracted = {req: zf.read(req) for req in required_entries}

    with tempfile.TemporaryDirectory(prefix=f"ia_guard_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(args.target, "check", work_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            status = "pending" if pending else "up-to-date"
            print(f"{jar_path.name} [{args.target}]: {status}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name} [{args.target}]: already up-to-date")
            return 0

        rc_apply = run_asm(args.target, "apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry, orig in extracted.items():
            updated = (work_dir / entry).read_bytes()
            if updated != orig:
                replacements[entry] = updated

        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name} [{args.target}]: guarded {len(replacements)} class(es)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
