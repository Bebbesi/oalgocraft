#!/usr/bin/env python3
"""Deterministic Wave 1B-4 ASM patcher guarding ALL ItemAccess.forStack(ItemStack) sites
across the final 5 promoted MC 26.4 / NeoForge 26.4 JARs.

NeoForge 26.4's ItemAccess.forStack(ItemStack) throws
IllegalArgumentException("Expected stack to be non-empty.") when passed ItemStack.EMPTY.
For each target JAR, this tool injects a per-JAR package-scoped synthetic helper
`<unique_pkg>/OalgoEmptyItemAccess` implementing `ItemAccess` (zero JPMS split packages)
and rewrites every `ItemAccess.forStack(ItemStack)` callsite (and InvokeDynamic handle)
in that JAR to `<unique_pkg>/OalgoEmptyItemAccess.safeForStack(ItemStack)`:
  - non-empty stack -> delegates directly to `ItemAccess.forStack(stack)`
  - null or empty stack -> returns singleton `OalgoEmptyItemAccess.INSTANCE` whose
    `getCapability` returns `null`, `getResource` returns `ItemResource.EMPTY`,
    `getAmount`/`insert`/`extract`/`exchange` return `0`, and `oneByOne` returns `this`.

Targets:
  --target framedblocks   (FramedBlocks-12.0.0.jar)
  --target modularrouters (modular-routers-26.4.0.1.jar)
  --target sophisticated  (Sophisticated-Suite-26.4.jar)
  --target cucumber       (Cucumber-Suite-26.4.jar)
  --target draconic       (Draconic-Suite-26.4.jar)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_FIXED_DATE = (2026, 1, 1, 0, 0, 0)
SIG_EXTS = (".SF", ".RSA", ".DSA", ".EC")

TARGETS: dict[str, dict[str, object]] = {
    "framedblocks": {
        "helper": "io/github/xfacthd/framedblocks/common/data/camo/OalgoEmptyItemAccess",
        "anchors": [
            "io/github/xfacthd/framedblocks/common/data/camo/CamoContainerFactories.class",
            "io/github/xfacthd/framedblocks/api/camo/resource/ResourceCamoCraftingHandler$CraftingItemAccess.class",
        ],
    },
    "modularrouters": {
        "helper": "me/desht/modularrouters/logic/filter/matchers/OalgoEmptyItemAccess",
        "anchors": [
            "me/desht/modularrouters/logic/filter/matchers/InspectionMatcher$InspectionSubject.class",
            "me/desht/modularrouters/client/gui/ModularRouterScreen.class",
        ],
    },
    "sophisticated": {
        "helper": "net/p3pp3rf1y/sophisticatedcore/util/OalgoEmptyItemAccess",
        "anchors": [
            "net/p3pp3rf1y/sophisticatedbackpacks/init/ModItems.class",
            "net/p3pp3rf1y/sophisticatedcore/upgrades/battery/BatteryUpgradeWrapper.class",
        ],
    },
    "cucumber": {
        "helper": "com/blakebr0/cucumber/helper/OalgoEmptyItemAccess",
        "anchors": [
            "com/blakebr0/cucumber/helper/FluidHelper.class",
            "com/blakebr0/ironjetpacks/util/JetpackUtils.class",
        ],
    },
    "draconic": {
        "helper": "com/brandon3055/brandonscore/utils/OalgoEmptyItemAccess",
        "anchors": [
            "com/brandon3055/brandonscore/utils/EnergyUtils.class",
        ],
    },
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.FieldInsnNode;

public final class Wave1B4ForStackPatcher implements Opcodes {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    private static final String ITEM_CAP = "net/neoforged/neoforge/capabilities/ItemCapability";
    private static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    private static final String FOR_STACK_DESC = "(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Wave1B4ForStackPatcher <helperInternalName> <check|apply> <dir>");
            System.exit(2);
        }
        String helperName = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        byte[] expectedHelper = buildHelperClass(helperName);
        Path helperPath = dir.resolve(helperName + ".class");
        boolean helperUpToDate = Files.isRegularFile(helperPath)
                && Arrays.equals(Files.readAllBytes(helperPath), expectedHelper);

        List<Path> classFiles;
        try (Stream<Path> s = Files.walk(dir)) {
            classFiles = s.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".class"))
                    .sorted(Comparator.comparing(p -> dir.relativize(p).toString().replace('\\', '/')))
                    .toList();
        }

        int pendingSites = 0;
        int alreadyPatchedSites = 0;
        int patchedClasses = 0;

        for (Path p : classFiles) {
            String rel = dir.relativize(p).toString().replace('\\', '/');
            if (rel.equals(helperName + ".class")) {
                continue;
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            int classPending = 0;
            int classAlready = 0;
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == INVOKESTATIC
                                && ITEM_ACCESS.equals(mi.owner)
                                && "forStack".equals(mi.name)
                                && FOR_STACK_DESC.equals(mi.desc)) {
                            classPending++;
                            if (apply) {
                                mi.owner = helperName;
                                mi.name = "safeForStack";
                                mi.itf = false;
                            }
                        } else if (mi.getOpcode() == INVOKESTATIC
                                && helperName.equals(mi.owner)
                                && "safeForStack".equals(mi.name)
                                && FOR_STACK_DESC.equals(mi.desc)) {
                            classAlready++;
                        }
                    } else if (n instanceof InvokeDynamicInsnNode indy && indy.bsmArgs != null) {
                        for (int i = 0; i < indy.bsmArgs.length; i++) {
                            if (indy.bsmArgs[i] instanceof Handle h) {
                                if (h.getTag() == H_INVOKESTATIC
                                        && ITEM_ACCESS.equals(h.getOwner())
                                        && "forStack".equals(h.getName())
                                        && FOR_STACK_DESC.equals(h.getDesc())) {
                                    classPending++;
                                    if (apply) {
                                        indy.bsmArgs[i] = new Handle(
                                                H_INVOKESTATIC, helperName, "safeForStack", FOR_STACK_DESC, false);
                                    }
                                } else if (h.getTag() == H_INVOKESTATIC
                                        && helperName.equals(h.getOwner())
                                        && "safeForStack".equals(h.getName())
                                        && FOR_STACK_DESC.equals(h.getDesc())) {
                                    classAlready++;
                                }
                            }
                        }
                    }
                }
            }
            pendingSites += classPending;
            alreadyPatchedSites += classAlready;
            if (apply && classPending > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(p, cw.toByteArray());
                patchedClasses++;
            }
        }

        if (pendingSites == 0 && alreadyPatchedSites == 0) {
            System.err.println("Precondition failed: zero ItemAccess.forStack or safeForStack sites found.");
            System.exit(2);
        }

        if (!apply) {
            boolean needPatch = (pendingSites > 0) || !helperUpToDate;
            System.out.println("CHECK pending=" + pendingSites
                    + " patched=" + alreadyPatchedSites
                    + " helper_ok=" + helperUpToDate);
            System.exit(needPatch ? 1 : 0);
        }

        if (!helperUpToDate) {
            Files.createDirectories(helperPath.getParent());
            Files.write(helperPath, expectedHelper);
        }
        System.out.println("APPLY patched_sites=" + pendingSites
                + " already_patched=" + alreadyPatchedSites
                + " patched_classes=" + patchedClasses
                + " helper_written=" + (!helperUpToDate));
    }

    private static byte[] buildHelperClass(String internalName) {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = internalName;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(ITEM_ACCESS);

        String selfDesc = "L" + internalName + ";";
        cn.fields.add(new FieldNode(
                ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", selfDesc, null, null));

        // static {}
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, internalName));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, internalName, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, internalName, "INSTANCE", selfDesc));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // private <init>()
        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(ALOAD, 0));
        init.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(RETURN));
        cn.methods.add(init);

        // public static ItemAccess safeForStack(ItemStack)
        MethodNode safe = new MethodNode(ACC_PUBLIC | ACC_STATIC, "safeForStack", FOR_STACK_DESC, null, null);
        LabelNode lEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        InsnList il = safe.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNonEmpty));
        il.add(lEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, internalName, "INSTANCE", selfDesc));
        il.add(new InsnNode(ARETURN));
        il.add(lNonEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, ITEM_ACCESS, "forStack", FOR_STACK_DESC, true));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(safe);

        // public ItemAccess oneByOne() -> this
        MethodNode oneByOne = new MethodNode(ACC_PUBLIC, "oneByOne", "()L" + ITEM_ACCESS + ";", null, null);
        oneByOne.instructions.add(new VarInsnNode(ALOAD, 0));
        oneByOne.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(oneByOne);

        // public Object getCapability(ItemCapability) -> null
        MethodNode getCap = new MethodNode(
                ACC_PUBLIC, "getCapability", "(L" + ITEM_CAP + ";)Ljava/lang/Object;", null, null);
        getCap.instructions.add(new InsnNode(ACONST_NULL));
        getCap.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(getCap);

        // public ItemResource getResource() -> ItemResource.EMPTY
        MethodNode getRes = new MethodNode(ACC_PUBLIC, "getResource", "()L" + ITEM_RESOURCE + ";", null, null);
        getRes.instructions.add(new FieldInsnNode(GETSTATIC, ITEM_RESOURCE, "EMPTY", "L" + ITEM_RESOURCE + ";"));
        getRes.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(getRes);

        // public int getAmount() -> 0
        MethodNode getAmt = new MethodNode(ACC_PUBLIC, "getAmount", "()I", null, null);
        getAmt.instructions.add(new InsnNode(ICONST_0));
        getAmt.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(getAmt);

        // insert / extract / exchange -> 0
        String txDesc = "(L" + ITEM_RESOURCE + ";IL" + TX_CTX + ";)I";
        for (String name : new String[] {"insert", "extract", "exchange"}) {
            MethodNode m = new MethodNode(ACC_PUBLIC, name, txDesc, null, null);
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def _ver_key(p: pathlib.Path) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", p.stem))


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    roots: list[pathlib.Path] = []
    if asm_dir:
        roots.append(asm_dir)
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        roots.append(pathlib.Path(env_dir))
    home = pathlib.Path.home()
    roots.extend(
        [
            home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
            pathlib.Path(r"C:\oalgocraft\_build\asm"),
            pathlib.Path(r"C:\oalgocraft\port\tools\asm"),
        ]
    )
    needed = ("asm-", "asm-tree-", "asm-util-")
    found: dict[str, list[pathlib.Path]] = {k: [] for k in needed}
    for root in roots:
        if not root.exists():
            continue
        for jar in root.rglob("*.jar"):
            name = jar.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for prefix in needed:
                if name.startswith(prefix) and re.fullmatch(re.escape(prefix) + r"\d+(?:\.\d+)*\.jar", name):
                    found[prefix].append(jar)
    result: list[pathlib.Path] = []
    for prefix in needed:
        cands = sorted(set(found[prefix]), key=_ver_key, reverse=True)
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 ASM JAR matching {prefix}*.jar")
        result.append(cands[0])
    return result


def find_jdk_bin(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    adoptium = pathlib.Path(r"C:\Program Files\Eclipse Adoptium")
    if adoptium.exists():
        cands = sorted(adoptium.rglob(f"{tool}{ext}"), reverse=True)
        if cands:
            return str(cands[0])
    w = shutil.which(tool)
    if w:
        return w
    raise FileNotFoundError(f"Could not locate {tool}")


def is_signature_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith(SIG_EXTS)


def rewrite_jar(
    src_jar: pathlib.Path,
    dst_jar: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    dst_jar.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".wave1b4_", suffix=".jar", dir=str(dst_jar.parent))
    os.close(fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name, zin.read(name))
                new_info = zipfile.ZipInfo(filename=name, date_time=ZIP_FIXED_DATE)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                elif name.endswith("/"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in seen:
                    continue
                seen.add(name)
                new_info = zipfile.ZipInfo(filename=name, date_time=ZIP_FIXED_DATE)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, dst_jar)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def process_target(
    target: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    spec = TARGETS[target]
    helper_name = str(spec["helper"])
    helper_entry = f"{helper_name}.class"
    anchors: list[str] = list(spec["anchors"])  # type: ignore[arg-type]

    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for anchor in anchors:
            if anchor not in names:
                sys.stderr.write(f"Precondition failed: missing anchor {anchor} in {jar_path}\n")
                return 2
        candidate_bytes: dict[str, bytes] = {}
        helper_key_bytes = helper_name.encode("utf-8")
        for n in sorted(names):
            if not n.endswith(".class") or n == "module-info.class" or n.startswith("META-INF/versions/"):
                continue
            b = z.read(n)
            if (
                n == helper_entry
                or (b"net/neoforged/neoforge/transfer/access/ItemAccess" in b and b"forStack" in b)
                or (helper_key_bytes in b and b"safeForStack" in b)
            ):
                candidate_bytes[n] = b

    if not candidate_bytes:
        sys.stderr.write(f"Precondition failed: no candidate ItemAccess.forStack classes in {jar_path}\n")
        return 2

    asm_jars = find_asm_jars(asm_dir)
    javac = find_jdk_bin("javac")
    java = find_jdk_bin("java")
    cp_sep = ";" if os.name == "nt" else ":"
    cp_asm = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="wave1b4_asm_") as td:
        tdir = pathlib.Path(td)
        src_file = tdir / "Wave1B4ForStackPatcher.java"
        src_file.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cls_dir = tdir / "classes"
        cls_dir.mkdir()
        for rel, data in candidate_bytes.items():
            out_p = cls_dir / rel
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(data)

        comp = subprocess.run(
            [javac, "--release", "21", "-cp", cp_asm, "-d", str(tdir), str(src_file)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        mode = "apply" if not check_only else "check"
        run = subprocess.run(
            [java, "-cp", f"{tdir}{cp_sep}{cp_asm}", "Wave1B4ForStackPatcher", helper_name, mode, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if check_only or run.returncode != 0:
            return run.returncode

        replacements: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        for rel, orig in candidate_bytes.items():
            new_b = (cls_dir / rel).read_bytes()
            if new_b != orig:
                replacements[rel] = new_b
        helper_file = cls_dir / helper_entry
        if helper_file.is_file():
            h_bytes = helper_file.read_bytes()
            if helper_entry in candidate_bytes:
                if h_bytes != candidate_bytes[helper_entry]:
                    replacements[helper_entry] = h_bytes
            else:
                additions[helper_entry] = h_bytes

        if replacements or additions or jar_path.resolve() != out_path.resolve():
            rewrite_jar(jar_path, out_path, replacements, additions)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 1B-4 deterministic ItemAccess.forStack guard patcher.")
    parser.add_argument("--target", required=True, choices=tuple(TARGETS.keys()), help="Target JAR")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition fail)")
    parser.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--asm-dir", type=pathlib.Path, help="Directory containing OW2 ASM 9.x JARs")
    parser.add_argument("jar", type=pathlib.Path, help="Input JAR path")
    args = parser.parse_args()

    if not args.jar.is_file():
        sys.stderr.write(f"Precondition failed: JAR not found: {args.jar}\n")
        return 2
    out_path = args.output if args.output else args.jar
    return process_target(args.target, args.jar, out_path, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
