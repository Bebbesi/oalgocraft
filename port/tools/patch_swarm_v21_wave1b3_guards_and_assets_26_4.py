#!/usr/bin/env python3
"""Deterministic Wave 1B-3 patcher for MC 26.4 / NeoForge 26.4 JARs.

Targets:
  1. ItemAccess.forStack(EMPTY) bytecode guards (P0.2):
     - --target buildingwands (BuildingWands_3.3.5_release_neoforge_26.4.jar):
         net/nicguzzo/wands/compat/EnergyMining#getTransferEnergy -> guard null/empty -> null
     - --target undergarden (The_Undergarden-26.4-0.9.9.jar):
         quek/undergarden/item/bucket/UGBucketItem#getCraftingRemainder -> guard stack.isEmpty() before ItemAccess.forStack -> null
     - --target sliceanddice (sliceanddice-4.3.4+26.4.jar):
         com/possible_triangle/sliceanddice/compat/MixingRecipeGenerator#getFromFluidHandler -> guard null/empty -> null
     - --target occultism (occultism-26.4-neoforge-1.272.1.jar, nested JiJ META-INF/jarjar/codedefinedgui-26.4-neoforge-1.17.2.jar kept ZIP_STORED):
         com/klikli_dev/codedefinedgui/premade/filter/attribute/FluidContentsAttributeType#extractFluids -> guard null/empty -> Collections.emptySet()
         com/klikli_dev/codedefinedgui/premade/filter/attribute/StandardAttributeType$StandardAttribute#lambda$static$2 -> guard null/empty -> false
  2. Model/tag WARN fixes (P1.2):
     - --target iceandfire (IceAndFire-Suite-26.4.jar, preserves #348):
         assets/iceandfire/models/item/ancient_stone_stairs.json -> reparent broken fossil:block/ancient_stone_stairs to iceandfire:block/dread_stone_stairs
     - --target ironfurnaces (ironfurnaces-neoforge-26.4-4.4.2.jar, preserves config/ui patchers):
         data/ironfurnaces/tags/item/{allthemodium,unobtainium,vibranium}_corners.json -> mark #c:storage_blocks/<metal> optional (required: false)
     - --target crimsoncurse (crimson_curse-26.4.jar):
         assets/minecraft/models/block/custom_fence_side_{east,north,south,west}.json -> restore vanilla textures.particle="#texture" (fixes 4x bamboo_fence_side_* MaterialBaker WARNs)

Bytecode targets use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import json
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

ASM_TARGETS: dict[str, list[str]] = {
    "buildingwands": [
        "net/nicguzzo/wands/compat/EnergyMining.class",
    ],
    "undergarden": [
        "quek/undergarden/item/bucket/UGBucketItem.class",
    ],
    "sliceanddice": [
        "com/possible_triangle/sliceanddice/compat/MixingRecipeGenerator.class",
    ],
}

OCCULTISM_JIJ_ENTRY = "META-INF/jarjar/codedefinedgui-26.4-neoforge-1.17.2.jar"
OCCULTISM_JIJ_CLASSES = [
    "com/klikli_dev/codedefinedgui/premade/filter/attribute/FluidContentsAttributeType.class",
    "com/klikli_dev/codedefinedgui/premade/filter/attribute/StandardAttributeType$StandardAttribute.class",
]

IAF_STAIRS_ENTRY = "assets/iceandfire/models/item/ancient_stone_stairs.json"
IAF_STAIRS_BAD_PARENT = "fossil:block/ancient_stone_stairs"
IAF_STAIRS_GOOD_PARENT = "iceandfire:block/dread_stone_stairs"

IRONFURNACES_CORNERS = [
    ("data/ironfurnaces/tags/item/allthemodium_corners.json", "#c:storage_blocks/allthemodium"),
    ("data/ironfurnaces/tags/item/unobtainium_corners.json", "#c:storage_blocks/unobtainium"),
    ("data/ironfurnaces/tags/item/vibranium_corners.json", "#c:storage_blocks/vibranium"),
]

CRIMSONCURSE_FENCE_SIDES = [
    "assets/minecraft/models/block/custom_fence_side_east.json",
    "assets/minecraft/models/block/custom_fence_side_north.json",
    "assets/minecraft/models/block/custom_fence_side_south.json",
    "assets/minecraft/models/block/custom_fence_side_west.json",
]

ALL_TARGETS = (
    "buildingwands",
    "undergarden",
    "sliceanddice",
    "occultism",
    "iceandfire",
    "ironfurnaces",
    "crimsoncurse",
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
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

public final class Wave1B3GuardPatcher implements Opcodes {
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";

    private static final String CLS_WANDS = "net/nicguzzo/wands/compat/EnergyMining";
    private static final String CLS_UG_BUCKET = "quek/undergarden/item/bucket/UGBucketItem";
    private static final String CLS_SLICE = "com/possible_triangle/sliceanddice/compat/MixingRecipeGenerator";
    private static final String CLS_CDG_FLUID =
            "com/klikli_dev/codedefinedgui/premade/filter/attribute/FluidContentsAttributeType";
    private static final String CLS_CDG_STD =
            "com/klikli_dev/codedefinedgui/premade/filter/attribute/StandardAttributeType$StandardAttribute";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Wave1B3GuardPatcher <target> <check|apply> <dir>");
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
            case "buildingwands" -> List.of(CLS_WANDS);
            case "undergarden" -> List.of(CLS_UG_BUCKET);
            case "sliceanddice" -> List.of(CLS_SLICE);
            case "occultism" -> List.of(CLS_CDG_FLUID, CLS_CDG_STD);
            default -> throw new IllegalArgumentException("Unknown ASM target: " + target);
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
        return switch (cn.name) {
            case CLS_WANDS -> guardEntryNull(
                    cn,
                    "getTransferEnergy",
                    "(L" + ITEM_STACK + ";Lnet/minecraft/world/entity/player/Player;I)"
                            + "Lnet/neoforged/neoforge/transfer/energy/EnergyHandler;",
                    0);
            case CLS_UG_BUCKET -> guardUndergardenBucket(cn);
            case CLS_SLICE -> guardEntryNull(
                    cn,
                    "getFromFluidHandler",
                    "(L" + ITEM_STACK + ";)Lnet/neoforged/neoforge/fluids/FluidStack;",
                    1);
            case CLS_CDG_FLUID -> guardEntryEmptySet(
                    cn,
                    "extractFluids",
                    "(L" + ITEM_STACK + ";)Ljava/util/Set;",
                    1);
            case CLS_CDG_STD -> guardEntryFalse(
                    cn,
                    "lambda$static$2",
                    "(L" + ITEM_STACK + ";)Z",
                    0);
            default -> {
                System.err.println("Unexpected class: " + cn.name);
                System.exit(2);
                yield 0;
            }
        };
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

    private static int guardEntryNull(ClassNode cn, String name, String desc, int stackSlot) {
        MethodNode mn = requireMethod(cn, name, desc);
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCont));
        il.add(lEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        il.add(lCont);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(il);
        return 1;
    }

    private static int guardEntryFalse(ClassNode cn, String name, String desc, int stackSlot) {
        MethodNode mn = requireMethod(cn, name, desc);
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCont));
        il.add(lEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        il.add(lCont);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(il);
        return 1;
    }

    private static int guardEntryEmptySet(ClassNode cn, String name, String desc, int stackSlot) {
        MethodNode mn = requireMethod(cn, name, desc);
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, stackSlot));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCont));
        il.add(lEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false));
        il.add(new InsnNode(ARETURN));
        il.add(lCont);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(il);
        return 1;
    }

    private static int guardUndergardenBucket(ClassNode cn) {
        MethodNode mn = requireMethod(
                cn,
                "getCraftingRemainder",
                "(Lnet/minecraft/world/item/ItemInstance;)Lnet/minecraft/world/item/ItemStackTemplate;");
        if (hasEmptyCheckBeforeForStack(mn)) {
            return 0;
        }
        AbstractInsnNode targetLoad = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi
                    && vi.getOpcode() == ALOAD
                    && vi.var == 2
                    && vi.getNext() instanceof MethodInsnNode mi
                    && ITEM_ACCESS.equals(mi.owner)
                    && "forStack".equals(mi.name)) {
                targetLoad = vi;
                break;
            }
        }
        if (targetLoad == null) {
            System.err.println("Could not locate aload_2; invokestatic ItemAccess.forStack in UGBucketItem");
            System.exit(2);
        }
        // Locals at targetLoad are [this, ItemInstance, ItemStack]; next existing frame is F_FULL.
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, lCont));
        guard.add(new InsnNode(ACONST_NULL));
        guard.add(new InsnNode(ARETURN));
        guard.add(lCont);
        guard.add(new FrameNode(F_APPEND, 1, new Object[] {ITEM_STACK}, 0, null));
        mn.instructions.insertBefore(targetLoad, guard);
        return 1;
    }
}
"""


def _ver_key(p: pathlib.Path) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", p.stem)]
    return tuple(nums)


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
    force_store_jij: bool = True,
) -> None:
    dst_jar.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".wave1b3_", suffix=".jar", dir=str(dst_jar.parent))
    os.close(fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name, zin.read(name))
                new_info = zipfile.ZipInfo(filename=name, date_time=ZIP_FIXED_DATE)
                if force_store_jij and name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                elif name.endswith("/"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = info.compress_type
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
        os.replace(tmp_path, dst_jar)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_asm_on_classes(
    target: str,
    class_bytes: dict[str, bytes],
    apply: bool,
    asm_dir: pathlib.Path | None,
) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    javac = find_jdk_bin("javac")
    java = find_jdk_bin("java")
    cp_sep = ";" if os.name == "nt" else ":"
    cp_asm = cp_sep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="wave1b3_asm_") as td:
        tdir = pathlib.Path(td)
        src_file = tdir / "Wave1B3GuardPatcher.java"
        src_file.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cls_dir = tdir / "classes"
        cls_dir.mkdir()
        for rel, data in class_bytes.items():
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
            return 2, {}

        mode = "apply" if apply else "check"
        run = subprocess.run(
            [java, "-cp", f"{tdir}{cp_sep}{cp_asm}", "Wave1B3GuardPatcher", target, mode, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if not apply:
            return run.returncode, {}
        if run.returncode != 0:
            return run.returncode, {}
        updated = {rel: (cls_dir / rel).read_bytes() for rel in class_bytes}
        return 0, updated


def handle_direct_asm(
    target: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    entries = ASM_TARGETS[target]
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for e in entries:
            if e not in names:
                sys.stderr.write(f"Precondition failed: missing {e} in {jar_path}\n")
                return 2
        class_bytes = {e: z.read(e) for e in entries}

    rc, updated = run_asm_on_classes(target, class_bytes, apply=not check_only, asm_dir=asm_dir)
    if check_only or rc != 0:
        return rc
    changed = {k: v for k, v in updated.items() if v != class_bytes[k]}
    if changed or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, changed)
    return 0


def handle_occultism_jij(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if OCCULTISM_JIJ_ENTRY not in z.namelist():
            sys.stderr.write(f"Precondition failed: missing {OCCULTISM_JIJ_ENTRY} in {jar_path}\n")
            return 2
        jij_info = z.getinfo(OCCULTISM_JIJ_ENTRY)
        jij_bytes = z.read(OCCULTISM_JIJ_ENTRY)

    with tempfile.TemporaryDirectory(prefix="wave1b3_jij_") as td:
        tdir = pathlib.Path(td)
        jij_in = tdir / "codedefinedgui_in.jar"
        jij_out = tdir / "codedefinedgui_out.jar"
        jij_in.write_bytes(jij_bytes)
        with zipfile.ZipFile(jij_in, "r") as jz:
            jnames = set(jz.namelist())
            for e in OCCULTISM_JIJ_CLASSES:
                if e not in jnames:
                    sys.stderr.write(f"Precondition failed: missing {e} inside {OCCULTISM_JIJ_ENTRY}\n")
                    return 2
            class_bytes = {e: jz.read(e) for e in OCCULTISM_JIJ_CLASSES}

        rc, updated = run_asm_on_classes("occultism", class_bytes, apply=not check_only, asm_dir=asm_dir)
        if check_only:
            if rc == 0 and jij_info.compress_type != zipfile.ZIP_STORED:
                # Needs rewrite to ensure nested JiJ entry is ZIP_STORED
                return 1
            return rc
        if rc != 0:
            return rc

        changed = {k: v for k, v in updated.items() if v != class_bytes[k]}
        need_outer = bool(changed) or jij_info.compress_type != zipfile.ZIP_STORED or jar_path.resolve() != out_path.resolve()
        if need_outer:
            if changed:
                rewrite_jar(jij_in, jij_out, changed, force_store_jij=False)
                new_jij_bytes = jij_out.read_bytes()
            else:
                new_jij_bytes = jij_bytes
            rewrite_jar(jar_path, out_path, {OCCULTISM_JIJ_ENTRY: new_jij_bytes}, force_store_jij=True)
    return 0


def handle_iceandfire(jar_path: pathlib.Path, out_path: pathlib.Path, check_only: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if IAF_STAIRS_ENTRY not in names:
            sys.stderr.write(f"Precondition failed: missing {IAF_STAIRS_ENTRY} in {jar_path}\n")
            return 2
        if "assets/iceandfire/models/block/dread_stone_stairs.json" not in names:
            sys.stderr.write(f"Precondition failed: missing dread_stone_stairs block model in {jar_path}\n")
            return 2
        raw = z.read(IAF_STAIRS_ENTRY).decode("utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"Precondition failed: invalid JSON in {IAF_STAIRS_ENTRY}: {exc}\n")
        return 2
    parent = data.get("parent")
    if parent == IAF_STAIRS_GOOD_PARENT:
        if not check_only and jar_path.resolve() != out_path.resolve():
            rewrite_jar(jar_path, out_path, {})
        return 0
    if parent != IAF_STAIRS_BAD_PARENT:
        sys.stderr.write(f"Precondition failed: unexpected parent {parent!r} in {IAF_STAIRS_ENTRY}\n")
        return 2
    if check_only:
        return 1
    data["parent"] = IAF_STAIRS_GOOD_PARENT
    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    rewrite_jar(jar_path, out_path, {IAF_STAIRS_ENTRY: new_bytes})
    print(f"PATCHED {IAF_STAIRS_ENTRY}: {IAF_STAIRS_BAD_PARENT} -> {IAF_STAIRS_GOOD_PARENT}")
    return 0


def handle_ironfurnaces(jar_path: pathlib.Path, out_path: pathlib.Path, check_only: bool) -> int:
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry, tag_id in IRONFURNACES_CORNERS:
            if entry not in names:
                sys.stderr.write(f"Precondition failed: missing {entry} in {jar_path}\n")
                return 2
            try:
                data = json.loads(z.read(entry).decode("utf-8"))
            except json.JSONDecodeError as exc:
                sys.stderr.write(f"Precondition failed: invalid JSON in {entry}: {exc}\n")
                return 2
            values = data.get("values")
            if not isinstance(values, list):
                sys.stderr.write(f"Precondition failed: missing values list in {entry}\n")
                return 2
            found_raw = False
            found_opt = False
            new_values = []
            for item in values:
                if item == tag_id:
                    found_raw = True
                    new_values.append({"id": tag_id, "required": False})
                elif isinstance(item, dict) and item.get("id") == tag_id and item.get("required") is False:
                    found_opt = True
                    new_values.append(item)
                else:
                    new_values.append(item)
            if found_raw:
                pending += 1
                data["values"] = new_values
                replacements[entry] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
            elif not found_opt:
                sys.stderr.write(f"Precondition failed: tag {tag_id} not found in {entry}\n")
                return 2
    if check_only:
        return 1 if pending > 0 else 0
    if replacements or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements)
    print(f"PATCHED_TAGS={pending}")
    return 0


def handle_crimsoncurse(jar_path: pathlib.Path, out_path: pathlib.Path, check_only: bool) -> int:
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry in CRIMSONCURSE_FENCE_SIDES:
            if entry not in names:
                sys.stderr.write(f"Precondition failed: missing {entry} in {jar_path}\n")
                return 2
            try:
                data = json.loads(z.read(entry).decode("utf-8"))
            except json.JSONDecodeError as exc:
                sys.stderr.write(f"Precondition failed: invalid JSON in {entry}: {exc}\n")
                return 2
            if "elements" not in data or not isinstance(data["elements"], list):
                sys.stderr.write(f"Precondition failed: missing elements in {entry}\n")
                return 2
            textures = data.get("textures")
            if isinstance(textures, dict) and textures.get("particle") == "#texture":
                continue
            pending += 1
            new_textures = dict(textures) if isinstance(textures, dict) else {}
            new_textures["particle"] = "#texture"
            rebuilt = {"textures": new_textures}
            for k, v in data.items():
                if k != "textures":
                    rebuilt[k] = v
            replacements[entry] = (json.dumps(rebuilt, indent=4) + "\n").encode("utf-8")
    if check_only:
        return 1 if pending > 0 else 0
    if replacements or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements)
    print(f"PATCHED_MODELS={pending}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 1B-3 deterministic guards & asset/tag patcher.")
    parser.add_argument("--target", required=True, choices=ALL_TARGETS, help="Target mod JAR to patch")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition fail)")
    parser.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--asm-dir", type=pathlib.Path, help="Directory containing OW2 ASM 9.x JARs")
    parser.add_argument("jar", type=pathlib.Path, help="Input JAR path")
    args = parser.parse_args()

    jar_path = args.jar
    if not jar_path.is_file():
        sys.stderr.write(f"Precondition failed: JAR not found: {jar_path}\n")
        return 2
    out_path = args.output if args.output else jar_path

    if args.target in ASM_TARGETS:
        return handle_direct_asm(args.target, jar_path, out_path, args.check, args.asm_dir)
    if args.target == "occultism":
        return handle_occultism_jij(jar_path, out_path, args.check, args.asm_dir)
    if args.target == "iceandfire":
        return handle_iceandfire(jar_path, out_path, args.check)
    if args.target == "ironfurnaces":
        return handle_ironfurnaces(jar_path, out_path, args.check)
    if args.target == "crimsoncurse":
        return handle_crimsoncurse(jar_path, out_path, args.check)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
