#!/usr/bin/env python3
"""Deterministic Wave 1E patcher eliminating startup/reload WARN storms across 3 unlocked
MC 26.4 / NeoForge 26.4 suite JARs (zero modlist edits):

  --target iceandfire (IceAndFire-Suite-26.4.jar, preserves #348 & #352):
      - Copy firedragon_swim1.tbl -> firedragon_swimming.tbl and
        firedragon_swim4.tbl -> firedragon_swim5.tbl (fixes 2x missing firedragon tabula WARNs)
      - Fix 3 case-mismatched LdcInsnNode constants in LayerDragonEyes.<init>
        (*_Ground -> *_ground for firedragon, icedragon, lightningdragon)
      - Upgrade legacy forge:entity_gravity -> minecraft:gravity in
        data/iceandfire/structure/gorgon_temple/gorgon.nbt (fixes StructureTemplate WARN)

  --target ie (ImmersiveEngineering-Suite-26.4.jar, preserves #325/#333/#351):
      - PelletizerLogic.<clinit>: replace premature ChemicalEnum.BindingAgent.getFluid(FLUID)
        with null (tickServer already resolves bindingAgent lazily after fluid registration;
        fixes "Unable to find Fluid for material fluid_binding_agent" WARN)
      - GeologyMaterial#getPrimaryProduct: downgrade Logger.warn -> Logger.debug for
        derived-empty source materials (fixes 8x cryolite/lignite/silicon WARNs)
      - GraphiteElectrodeItem.<init>: stacksTo(16) -> stacksTo(1) alongside MAX_DAMAGE(10)
        (fixes MC 26.4 "Item cannot be both damageable and stackable" ItemStackTemplate WARN)
      - TagOutput#get: route rawTemplate.create() through oalgo$safeCreate(ItemStackTemplate)
        clamping oversized counts (e.g. 71 > 64) to getMaxStackSize() (fixes ItemStackTemplate WARN)

  --target ae2 (AE2-Suite-26.4.jar, preserves #301/#314/#344/#349/#353):
      - GuideME UniqueIndex conflict #1: remove duplicate extendedae_plus:assembler_matrix_upload_core
        from super_assembler_matrix.md (EN + _zh_cn; owned by assembler_matrix_upload_core.md)
      - GuideME UniqueIndex conflict #2: remove duplicate wcwt:advanced_coding_card item_ids block
        from extended_ui.md (EN + _zh_cn; owned by advanced_coding.md)
      - AE2LightningTech#onServerStarting: downgrade "[AE2LT recipe conflict scan]"
        Logger.warn -> Logger.debug (cross-mod subset-input diagnostic; preserves all recipes)

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import gzip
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

IAF_LAYER_EYES = "com/github/alexthe666/iceandfire/client/render/entity/layer/LayerDragonEyes.class"
IAF_SWIM_COPIES = [
    (
        "assets/iceandfire/models/tabula/firedragon/firedragon_swim1.tbl",
        "assets/iceandfire/models/tabula/firedragon/firedragon_swimming.tbl",
    ),
    (
        "assets/iceandfire/models/tabula/firedragon/firedragon_swim4.tbl",
        "assets/iceandfire/models/tabula/firedragon/firedragon_swim5.tbl",
    ),
]
IAF_GORGON_NBT = "data/iceandfire/structure/gorgon_temple/gorgon.nbt"
NBT_OLD_GRAVITY = b"\x00\x14forge:entity_gravity"
NBT_NEW_GRAVITY = b"\x00\x11minecraft:gravity"

IE_CLASSES = [
    "com/igteam/immersivegeology/common/block/multiblocks/logic/PelletizerLogic.class",
    "com/igteam/immersivegeology/core/material/GeologyMaterial.class",
    "blusunrize/immersiveengineering/common/items/GraphiteElectrodeItem.class",
    "blusunrize/immersiveengineering/api/crafting/TagOutput.class",
]

AE2_CLASS = "com/moakiee/ae2lt/AE2LightningTech.class"
AE2_EAP_PAGES = [
    "assets/extendedae_plus/ae2guide/introduction/devices/super_assembler_matrix.md",
    "assets/extendedae_plus/ae2guide/_zh_cn/introduction/devices/super_assembler_matrix.md",
]
AE2_WCWT_PAGES = [
    "assets/wcwt/ae2guide/wcwt/extended_ui.md",
    "assets/wcwt/ae2guide/_zh_cn/wcwt/extended_ui.md",
]

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class Wave1ESuiteWarnsPatcher implements Opcodes {
    private static final String CLS_EYES =
            "com/github/alexthe666/iceandfire/client/render/entity/layer/LayerDragonEyes";
    private static final String CLS_PELLETIZER =
            "com/igteam/immersivegeology/common/block/multiblocks/logic/PelletizerLogic";
    private static final String CLS_GEOMAT =
            "com/igteam/immersivegeology/core/material/GeologyMaterial";
    private static final String CLS_ELECTRODE =
            "blusunrize/immersiveengineering/common/items/GraphiteElectrodeItem";
    private static final String CLS_TAG_OUTPUT =
            "blusunrize/immersiveengineering/api/crafting/TagOutput";
    private static final String CLS_AE2LT =
            "com/moakiee/ae2lt/AE2LightningTech";

    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";

    private static final Map<String, String> DRAGON_GROUND_FIXES = Map.of(
            "/assets/iceandfire/models/tabula/firedragon/firedragon_Ground",
            "/assets/iceandfire/models/tabula/firedragon/firedragon_ground",
            "/assets/iceandfire/models/tabula/icedragon/icedragon_Ground",
            "/assets/iceandfire/models/tabula/icedragon/icedragon_ground",
            "/assets/iceandfire/models/tabula/lightningdragon/lightningdragon_Ground",
            "/assets/iceandfire/models/tabula/lightningdragon/lightningdragon_ground");

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Wave1ESuiteWarnsPatcher <iceandfire|ie|ae2> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = switch (target) {
            case "iceandfire" -> patchOne(dir, CLS_EYES, apply);
            case "ie" -> patchOne(dir, CLS_PELLETIZER, apply)
                    + patchOne(dir, CLS_GEOMAT, apply)
                    + patchOne(dir, CLS_ELECTRODE, apply)
                    + patchOne(dir, CLS_TAG_OUTPUT, apply);
            case "ae2" -> patchOne(dir, CLS_AE2LT, apply);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(2);
                yield 0;
            }
        };
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED=" + pending);
    }

    private static int patchOne(Path dir, String clsName, boolean apply) throws IOException {
        Path p = dir.resolve(clsName + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("Missing class: " + clsName);
            System.exit(2);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int pending = switch (clsName) {
            case CLS_EYES -> patchLayerDragonEyes(cn, apply);
            case CLS_PELLETIZER -> patchPelletizerClinit(cn, apply);
            case CLS_GEOMAT -> patchGeoMatWarn(cn, apply);
            case CLS_ELECTRODE -> patchGraphiteElectrode(cn, apply);
            case CLS_TAG_OUTPUT -> patchTagOutput(cn, apply);
            case CLS_AE2LT -> patchAe2ltScanWarn(cn, apply);
            default -> 0;
        };
        if (apply && pending > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(p, cw.toByteArray());
        }
        return pending;
    }

    private static int patchLayerDragonEyes(ClassNode cn, boolean apply) {
        int unpatched = 0;
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                    String repl = DRAGON_GROUND_FIXES.get(s);
                    if (repl != null) {
                        unpatched++;
                        if (apply) {
                            ldc.cst = repl;
                        }
                    } else if (DRAGON_GROUND_FIXES.containsValue(s)) {
                        patched++;
                    }
                }
            }
        }
        if (unpatched + patched != 3) {
            System.err.println("Precondition failed in LayerDragonEyes: unpatched=" + unpatched + " patched=" + patched);
            System.exit(2);
        }
        return unpatched;
    }

    private static int patchPelletizerClinit(ClassNode cn, boolean apply) {
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            System.err.println("Precondition failed: PelletizerLogic.<clinit> missing");
            System.exit(2);
        }
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTSTATIC
                    && CLS_PELLETIZER.equals(fi.owner)
                    && "bindingAgent".equals(fi.name)) {
                AbstractInsnNode prev1 = fi.getPrevious();
                if (prev1 != null && prev1.getOpcode() == ACONST_NULL) {
                    return 0;
                }
                if (prev1 instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && "com/igteam/immersivegeology/core/material/data/enums/ChemicalEnum".equals(mi.owner)
                        && "getFluid".equals(mi.name)) {
                    AbstractInsnNode prev2 = mi.getPrevious();
                    AbstractInsnNode prev3 = prev2 != null ? prev2.getPrevious() : null;
                    if (prev2 instanceof FieldInsnNode f2
                            && f2.getOpcode() == GETSTATIC
                            && "FLUID".equals(f2.name)
                            && prev3 instanceof FieldInsnNode f3
                            && f3.getOpcode() == GETSTATIC
                            && "BindingAgent".equals(f3.name)) {
                        if (apply) {
                            clinit.instructions.insertBefore(f3, new InsnNode(ACONST_NULL));
                            clinit.instructions.remove(f3);
                            clinit.instructions.remove(f2);
                            clinit.instructions.remove(mi);
                        }
                        return 1;
                    }
                }
            }
        }
        System.err.println("Precondition failed: expected BindingAgent.getFluid(FLUID) in PelletizerLogic.<clinit>");
        System.exit(2);
        return 0;
    }

    private static int patchGeoMatWarn(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("getPrimaryProduct".equals(mn.name)
                    && "()Lcom/igteam/immersivegeology/core/material/helper/material/MaterialInterface;".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Precondition failed: GeologyMaterial#getPrimaryProduct missing");
            System.exit(2);
        }
        boolean sawLiteral = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc
                    && "Called a Primary Use (product) Source Material with no Entry [{}]".equals(ldc.cst)) {
                sawLiteral = true;
            } else if (sawLiteral
                    && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEINTERFACE
                    && "org/slf4j/Logger".equals(mi.owner)
                    && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)) {
                if ("warn".equals(mi.name)) {
                    if (apply) {
                        mi.name = "debug";
                    }
                    return 1;
                }
                if ("debug".equals(mi.name)) {
                    return 0;
                }
            }
        }
        System.err.println("Precondition failed: Primary Use warn/debug call not found in GeologyMaterial#getPrimaryProduct");
        System.exit(2);
        return 0;
    }

    private static int patchGraphiteElectrode(ClassNode cn, boolean apply) {
        MethodNode init = null;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && "()V".equals(mn.desc)) {
                init = mn;
                break;
            }
        }
        if (init == null) {
            System.err.println("Precondition failed: GraphiteElectrodeItem.<init>()V missing");
            System.exit(2);
        }
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "net/minecraft/world/item/Item$Properties".equals(mi.owner)
                    && "stacksTo".equals(mi.name)
                    && "(I)Lnet/minecraft/world/item/Item$Properties;".equals(mi.desc)) {
                AbstractInsnNode prev = mi.getPrevious();
                if (prev != null && prev.getOpcode() == ICONST_1) {
                    return 0;
                }
                if (prev instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 16) {
                    if (apply) {
                        init.instructions.set(prev, new InsnNode(ICONST_1));
                    }
                    return 1;
                }
            }
        }
        System.err.println("Precondition failed: expected stacksTo(16) or stacksTo(1) in GraphiteElectrodeItem.<init>");
        System.exit(2);
        return 0;
    }

    private static int patchTagOutput(ClassNode cn, boolean apply) {
        MethodNode getMethod = null;
        boolean hasHelper = false;
        String helperDesc = "(L" + ITEM_TEMPLATE + ";)L" + ITEM_STACK + ";";
        for (MethodNode mn : cn.methods) {
            if ("get".equals(mn.name) && ("()L" + ITEM_STACK + ";").equals(mn.desc)) {
                getMethod = mn;
            } else if ("oalgo$safeCreate".equals(mn.name) && helperDesc.equals(mn.desc)) {
                hasHelper = true;
            }
        }
        if (getMethod == null) {
            System.err.println("Precondition failed: TagOutput#get()ItemStack missing");
            System.exit(2);
        }
        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = getMethod.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == INVOKEVIRTUAL
                        && ITEM_TEMPLATE.equals(mi.owner)
                        && "create".equals(mi.name)
                        && ("()L" + ITEM_STACK + ";").equals(mi.desc)) {
                    unpatched++;
                    if (apply) {
                        getMethod.instructions.set(
                                mi, new MethodInsnNode(INVOKESTATIC, CLS_TAG_OUTPUT, "oalgo$safeCreate", helperDesc, false));
                    }
                } else if (mi.getOpcode() == INVOKESTATIC
                        && CLS_TAG_OUTPUT.equals(mi.owner)
                        && "oalgo$safeCreate".equals(mi.name)
                        && helperDesc.equals(mi.desc)) {
                    patched++;
                }
            }
        }
        if (unpatched + patched == 0) {
            System.err.println("Precondition failed: ItemStackTemplate.create() not found in TagOutput#get");
            System.exit(2);
        }
        if (unpatched == 0 && hasHelper) {
            return 0;
        }
        if (apply && !hasHelper) {
            MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$safeCreate", helperDesc, null, null);
            LabelNode lNonNull = new LabelNode();
            LabelNode lClamp = new LabelNode();
            InsnList il = helper.instructions;
            // if (t == null) return ItemStack.EMPTY;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNONNULL, lNonNull));
            il.add(new FieldInsnNode(GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            il.add(new InsnNode(ARETURN));
            il.add(lNonNull);
            il.add(new FrameNode(F_SAME, 0, null, 0, null));
            // ItemStack probe = new ItemStack(t.item(), 1, t.components());
            il.add(new TypeInsnNode(NEW, ITEM_STACK));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_TEMPLATE, "item", "()Lnet/minecraft/core/Holder;", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(
                    INVOKEVIRTUAL, ITEM_TEMPLATE, "components", "()Lnet/minecraft/core/component/DataComponentPatch;", false));
            il.add(new MethodInsnNode(
                    INVOKESPECIAL,
                    ITEM_STACK,
                    "<init>",
                    "(Lnet/minecraft/core/Holder;ILnet/minecraft/core/component/DataComponentPatch;)V",
                    false));
            il.add(new VarInsnNode(ASTORE, 1));
            // int max = probe.getMaxStackSize();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "getMaxStackSize", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));
            // if (t.count() > max) goto lClamp; return t.create();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_TEMPLATE, "count", "()I", false));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGT, lClamp));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_TEMPLATE, "create", "()L" + ITEM_STACK + ";", false));
            il.add(new InsnNode(ARETURN));
            // lClamp: probe.setCount(max); return probe;
            il.add(lClamp);
            il.add(new FrameNode(F_APPEND, 2, new Object[] {ITEM_STACK, INTEGER}, 0, null));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "setCount", "(I)V", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(helper);
        }
        return unpatched > 0 ? unpatched : 1;
    }

    private static int patchAe2ltScanWarn(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("onServerStarting".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/event/server/ServerStartingEvent;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Precondition failed: AE2LightningTech#onServerStarting missing");
            System.exit(2);
        }
        boolean sawLiteral = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc
                    && "[AE2LT recipe conflict scan] {} matching recipe ids: {}".equals(ldc.cst)) {
                sawLiteral = true;
            } else if (sawLiteral
                    && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEINTERFACE
                    && "org/slf4j/Logger".equals(mi.owner)
                    && "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)) {
                if ("warn".equals(mi.name)) {
                    if (apply) {
                        mi.name = "debug";
                    }
                    return 1;
                }
                if ("debug".equals(mi.name)) {
                    return 0;
                }
            }
        }
        System.err.println("Precondition failed: AE2LT recipe conflict scan warn/debug call not found");
        System.exit(2);
        return 0;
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
    fd, tmp_name = tempfile.mkstemp(prefix=".wave1e_", suffix=".jar", dir=str(dst_jar.parent))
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


def run_asm(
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

    with tempfile.TemporaryDirectory(prefix="wave1e_asm_") as td:
        tdir = pathlib.Path(td)
        src_file = tdir / "Wave1ESuiteWarnsPatcher.java"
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
            [java, "-cp", f"{tdir}{cp_sep}{cp_asm}", "Wave1ESuiteWarnsPatcher", target, mode, str(cls_dir)],
            capture_output=True,
            text=True,
        )
        if run.stdout:
            sys.stdout.write(run.stdout)
        if run.stderr:
            sys.stderr.write(run.stderr)
        if not apply or run.returncode != 0:
            return run.returncode, {}
        updated = {rel: (cls_dir / rel).read_bytes() for rel in class_bytes}
        return 0, updated


def handle_iceandfire(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if IAF_LAYER_EYES not in names or IAF_GORGON_NBT not in names:
            sys.stderr.write(f"Precondition failed: missing required IceAndFire entries in {jar_path}\n")
            return 2
        for src_tbl, _ in IAF_SWIM_COPIES:
            if src_tbl not in names:
                sys.stderr.write(f"Precondition failed: missing {src_tbl}\n")
                return 2
        cls_bytes = {IAF_LAYER_EYES: z.read(IAF_LAYER_EYES)}
        additions: dict[str, bytes] = {}
        replacements: dict[str, bytes] = {}
        extra_pending = 0
        for src_tbl, dst_tbl in IAF_SWIM_COPIES:
            expected = z.read(src_tbl)
            if dst_tbl not in names:
                extra_pending += 1
                additions[dst_tbl] = expected
            elif z.read(dst_tbl) != expected:
                extra_pending += 1
                replacements[dst_tbl] = expected

        gorgon_raw = z.read(IAF_GORGON_NBT)
        try:
            gorgon_dec = gzip.decompress(gorgon_raw)
        except Exception as exc:
            sys.stderr.write(f"Precondition failed: invalid gzip in {IAF_GORGON_NBT}: {exc}\n")
            return 2
        if NBT_OLD_GRAVITY in gorgon_dec:
            extra_pending += 1
            new_dec = gorgon_dec.replace(NBT_OLD_GRAVITY, NBT_NEW_GRAVITY)
            replacements[IAF_GORGON_NBT] = gzip.compress(new_dec, compresslevel=9, mtime=0)
        elif NBT_NEW_GRAVITY not in gorgon_dec:
            sys.stderr.write(f"Precondition failed: gravity attribute not found in {IAF_GORGON_NBT}\n")
            return 2

    asm_rc, updated = run_asm("iceandfire", cls_bytes, apply=not check_only, asm_dir=asm_dir)
    if check_only:
        if asm_rc == 2:
            return 2
        return 1 if (asm_rc == 1 or extra_pending > 0) else 0
    if asm_rc != 0:
        return asm_rc
    for k, v in updated.items():
        if v != cls_bytes[k]:
            replacements[k] = v
    if replacements or additions or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements, additions)
    return 0


def handle_ie(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for e in IE_CLASSES:
            if e not in names:
                sys.stderr.write(f"Precondition failed: missing {e}\n")
                return 2
        cls_bytes = {e: z.read(e) for e in IE_CLASSES}

    asm_rc, updated = run_asm("ie", cls_bytes, apply=not check_only, asm_dir=asm_dir)
    if check_only or asm_rc != 0:
        return asm_rc
    replacements = {k: v for k, v in updated.items() if v != cls_bytes[k]}
    if replacements or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements, {})
    return 0


def strip_frontmatter_item_id(md_text: str, item_id: str, drop_block_if_empty: bool) -> tuple[str, bool]:
    """Deterministically remove a duplicate item_id from GuideME YAML frontmatter."""
    if not md_text.startswith("---"):
        raise ValueError("Missing YAML frontmatter")
    parts = md_text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("Malformed YAML frontmatter")
    fm = parts[1]
    eol = "\r\n" if "\r\n" in md_text else "\n"
    lines = fm.splitlines()
    if not any(l.strip() == f"- {item_id}" for l in lines):
        return md_text, False

    new_lines: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i].strip() == "item_ids:":
            block = [lines[i]]
            j = i + 1
            while j < len(lines) and (lines[j].startswith("  ") or lines[j].strip().startswith("-")):
                if lines[j].strip() != f"- {item_id}":
                    block.append(lines[j])
                j += 1
            if len(block) > 1 or not drop_block_if_empty:
                new_lines.extend(block)
            i = j
        else:
            if lines[i].strip() != f"- {item_id}":
                new_lines.append(lines[i])
            i += 1
    new_fm = eol.join(new_lines)
    if fm.endswith(("\n", "\r\n")) and not new_fm.endswith(("\n", "\r\n")):
        new_fm += eol
    rebuilt = "---" + new_fm + "---" + parts[2]
    return rebuilt, True


def handle_ae2(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    check_only: bool,
    asm_dir: pathlib.Path | None,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        required = [AE2_CLASS] + AE2_EAP_PAGES + AE2_WCWT_PAGES
        for e in required:
            if e not in names:
                sys.stderr.write(f"Precondition failed: missing {e}\n")
                return 2
        cls_bytes = {AE2_CLASS: z.read(AE2_CLASS)}
        replacements: dict[str, bytes] = {}
        md_pending = 0
        for p in AE2_EAP_PAGES:
            raw = z.read(p).decode("utf-8")
            try:
                updated_md, changed = strip_frontmatter_item_id(
                    raw, "extendedae_plus:assembler_matrix_upload_core", drop_block_if_empty=False
                )
            except ValueError as exc:
                sys.stderr.write(f"Precondition failed on {p}: {exc}\n")
                return 2
            if changed:
                md_pending += 1
                replacements[p] = updated_md.encode("utf-8")
        for p in AE2_WCWT_PAGES:
            raw = z.read(p).decode("utf-8")
            try:
                updated_md, changed = strip_frontmatter_item_id(
                    raw, "wcwt:advanced_coding_card", drop_block_if_empty=True
                )
            except ValueError as exc:
                sys.stderr.write(f"Precondition failed on {p}: {exc}\n")
                return 2
            if changed:
                md_pending += 1
                replacements[p] = updated_md.encode("utf-8")

    asm_rc, updated = run_asm("ae2", cls_bytes, apply=not check_only, asm_dir=asm_dir)
    if check_only:
        if asm_rc == 2:
            return 2
        return 1 if (asm_rc == 1 or md_pending > 0) else 0
    if asm_rc != 0:
        return asm_rc
    for k, v in updated.items():
        if v != cls_bytes[k]:
            replacements[k] = v
    if replacements or jar_path.resolve() != out_path.resolve():
        rewrite_jar(jar_path, out_path, replacements, {})
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Wave 1E deterministic suite WARN polish patcher.")
    parser.add_argument("--target", required=True, choices=("iceandfire", "ie", "ae2"), help="Target suite JAR")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition fail)")
    parser.add_argument("--output", type=pathlib.Path, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--asm-dir", type=pathlib.Path, help="Directory containing OW2 ASM 9.x JARs")
    parser.add_argument("jar", type=pathlib.Path, help="Input JAR path")
    args = parser.parse_args()

    if not args.jar.is_file():
        sys.stderr.write(f"Precondition failed: JAR not found: {args.jar}\n")
        return 2
    out_path = args.output if args.output else args.jar
    if args.target == "iceandfire":
        return handle_iceandfire(args.jar, out_path, args.check, args.asm_dir)
    if args.target == "ie":
        return handle_ie(args.jar, out_path, args.check, args.asm_dir)
    if args.target == "ae2":
        return handle_ae2(args.jar, out_path, args.check, args.asm_dir)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
