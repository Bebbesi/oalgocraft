#!/usr/bin/env python3
"""p3g MC 26.4 patcher: fix ExtendedAE MixinAbstractContainerScreen target in AE2-Suite.

Root cause:
  `AE2-Suite-26.4.jar` (`com/glodblock/github/extendedae/mixins/MixinAbstractContainerScreen.class`,
  client-only mixin in `mixins.extendedae.json`) injects into
  `AbstractContainerScreen.renderSlotContents`, which was removed in MC 26.4 when
  slot rendering moved into `net.minecraft.client.gui.components.inventory.SlotWidget.extractWidgetRenderState`.
  As a result, Mixin logs a missing-target failure on client boot and ExtendedAE's
  `ContainerPattern$DisplayOnlySlot` ME stack-size labels never render.

Fix (`com/glodblock/github/extendedae/mixins/MixinAbstractContainerScreen.class`):
  - Retarget `@Mixin` from `AbstractContainerScreen` to `SlotWidget` (superclass `Object`).
  - Retarget `@Inject` (`require = 1`) to
    `extractWidgetRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V`
    at `INVOKE GuiGraphicsExtractor.itemDecorations(...)V` with `shift = At.Shift.AFTER`.
  - Read `self.slot()`, `(float)(self.getX() + 1)`, `(float)(self.getY() + 1)`, and
    null-guarded `Minecraft.getInstance().font`, preserving ExtendedAE's exact
    `DisplayOnlySlot.shouldUseMEText()` / `getActualAmount() > 1L` /
    `StackSizeRenderer.renderSizeLabel(...)` behavior.

Composes cleanly with PR #100 (`patch_swarm_p3f_ae2_cellmodel_reload_26_4.py`,
which only touches `appeng/api/client/StorageCellModels.class`).

Usage:
  python port/tools/patch_swarm_p3g_ae2_extendedae_slotwidget_mixin_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3g_ae2_extendedae_slotwidget_mixin_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

MIXIN_CLASS = "com/glodblock/github/extendedae/mixins/MixinAbstractContainerScreen.class"
ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchExtendedAeSlotWidgetMixin {
    private static final String OWNER = "com/glodblock/github/extendedae/mixins/MixinAbstractContainerScreen";
    private static final String OLD_TARGET = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    private static final String NEW_TARGET = "net/minecraft/client/gui/components/inventory/SlotWidget";
    private static final String GUI_GRAPHICS = "net/minecraft/client/gui/GuiGraphicsExtractor";
    private static final String CALLBACK_INFO = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    private static final String DISPLAY_SLOT = "com/glodblock/github/extendedae/container/pattern/ContainerPattern$DisplayOnlySlot";
    private static final String MC = "net/minecraft/client/Minecraft";
    private static final String FONT = "net/minecraft/client/gui/Font";
    private static final String AE_KEY_TYPE = "appeng/api/stacks/AEKeyType";
    private static final String AMOUNT_FORMAT = "appeng/api/stacks/AmountFormat";
    private static final String STACK_SIZE_RENDERER = "appeng/client/gui/me/common/StackSizeRenderer";
    private static final String TARGET_METHOD = "extractWidgetRenderState(L" + GUI_GRAPHICS + ";)V";
    private static final String ITEM_DECORATIONS_TARGET =
            "L" + GUI_GRAPHICS + ";itemDecorations(L" + FONT + ";Lnet/minecraft/world/item/ItemStack;IILjava/lang/String;)V";
    private static final String NEW_HANDLER_DESC = "(L" + GUI_GRAPHICS + ";L" + CALLBACK_INFO + ";)V";

    private static String getMixinTargetInternalName(ClassNode cn) {
        if (cn.invisibleAnnotations == null) {
            return null;
        }
        for (AnnotationNode an : cn.invisibleAnnotations) {
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("value".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list && list.size() == 1) {
                        if (list.get(0) instanceof Type t) {
                            return t.getInternalName();
                        }
                    }
                }
            }
        }
        return null;
    }

    private static boolean hasPatchedHandler(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("renderMESizeText".equals(m.name) && NEW_HANDLER_DESC.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, 0);

        String target = getMixinTargetInternalName(cn);
        if (NEW_TARGET.equals(target) && hasPatchedHandler(cn)) {
            System.out.println("0");
            return;
        }
        if (!OLD_TARGET.equals(target)) {
            throw new IllegalStateException("Unexpected @Mixin target on MixinAbstractContainerScreen: " + target);
        }

        // 1. Retarget @Mixin to SlotWidget and superclass to java/lang/Object
        cn.superName = "java/lang/Object";
        for (AnnotationNode an : cn.invisibleAnnotations) {
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("value".equals(an.values.get(i))) {
                        List<Type> vals = new ArrayList<>();
                        vals.add(Type.getObjectType(NEW_TARGET));
                        an.values.set(i + 1, vals);
                    }
                }
            }
        }

        // 2. Rebuild methods cleanly: private <init>()V + renderMESizeText(GuiGraphicsExtractor, CallbackInfo)V
        cn.methods.clear();

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        init.maxStack = 1;
        init.maxLocals = 1;
        cn.methods.add(init);

        MethodNode handler = new MethodNode(Opcodes.ACC_PRIVATE, "renderMESizeText", NEW_HANDLER_DESC, null, null);
        AnnotationNode inject = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/Inject;");
        AnnotationNode at = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        at.values = new ArrayList<>();
        at.values.add("value");
        at.values.add("INVOKE");
        at.values.add("target");
        at.values.add(ITEM_DECORATIONS_TARGET);
        at.values.add("shift");
        at.values.add(new String[] { "Lorg/spongepowered/asm/mixin/injection/At$Shift;", "AFTER" });

        inject.values = new ArrayList<>();
        inject.values.add("method");
        inject.values.add(List.of(TARGET_METHOD));
        inject.values.add("at");
        inject.values.add(List.of(at));
        inject.values.add("require");
        inject.values.add(1);
        handler.visibleAnnotations = new ArrayList<>();
        handler.visibleAnnotations.add(inject);

        // locals: 0=this, 1=graphics, 2=ci, 3=self(SlotWidget), 4=slot, 5=dpSlot, 6..7=size(long), 8=mc
        InsnList il = handler.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, NEW_TARGET));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NEW_TARGET, "slot", "()Lnet/minecraft/world/inventory/Slot;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, DISPLAY_SLOT));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DISPLAY_SLOT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DISPLAY_SLOT, "shouldUseMEText", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DISPLAY_SLOT, "getActualAmount", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 6));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new InsnNode(Opcodes.LCONST_1));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "font", "L" + FONT + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "font", "L" + FONT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NEW_TARGET, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NEW_TARGET, "getY", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AE_KEY_TYPE, "items", "()L" + AE_KEY_TYPE + ";", false));
        il.add(new VarInsnNode(Opcodes.LLOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, AMOUNT_FORMAT, "SLOT", "L" + AMOUNT_FORMAT + ";"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                AE_KEY_TYPE,
                "formatAmount",
                "(JL" + AMOUNT_FORMAT + ";)Ljava/lang/String;",
                false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                STACK_SIZE_RENDERER,
                "renderSizeLabel",
                "(L" + GUI_GRAPHICS + ";L" + FONT + ";FFLjava/lang/String;)V",
                false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        handler.maxStack = 8;
        handler.maxLocals = 9;
        cn.methods.add(handler);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.extend([
        Path(r"F:\oalgo_cli_test\libraries\org\ow2\asm"),
        Path(r"C:\Users\ludov\Documents\OalgoCraft Server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft-boot\server-w22-jdk26\libraries\org\ow2\asm"),
    ])
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchExtendedAeSlotWidgetMixin.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        if MIXIN_CLASS not in z.namelist():
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if MIXIN_CLASS not in z.namelist():
            raise RuntimeError(f"{MIXIN_CLASS} not found in {jar_path}")
        raw = z.read(MIXIN_CLASS)

    cls_file = tmp / "MixinAbstractContainerScreen.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        [java, "-cp", cp, "PatchExtendedAeSlotWidgetMixin", str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (MixinAbstractContainerScreen)")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_ae2mix_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes if info.filename == MIXIN_CLASS else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (MixinAbstractContainerScreen.class {len(raw)} -> {len(new_bytes)} B)")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or AE2-Suite jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No jar containing {MIXIN_CLASS} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3g_ae2mix_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
