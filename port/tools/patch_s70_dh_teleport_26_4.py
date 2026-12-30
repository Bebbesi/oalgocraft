#!/usr/bin/env python3
"""Reproducible, idempotent OW2 ASM 9.x patcher for Distant Horizons 3.4.1 teleport cleanup
and CompactMachines 7.0.89 cancelled dimension-travel event guard (MC 26.4 / Java 25).

Root causes fixed:
  1. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (also compatible with fused DistantHorizons-Suite-26.4.jar):
     - com/seibel/distanthorizons/neoforge/mixins/server/MixinServerPlayer.class
       (field: distantHorizons$dimensionChangeDestination)
     - com/seibel/distanthorizons/fabric/mixins/server/MixinServerPlayer.class
       (field: dimensionChangeDestination)
     Problem:
       MixinServerPlayer.changeDimension (@Inject(at=@At("HEAD"), method="teleport"))
       sets the destination ServerLevel field on entry to ServerPlayer.teleport(TeleportTransition),
       while clearing it to null only occurs in @Inject(at=@At("RETURN"), method="setServerLevel").
       When EntityTravelToDimensionEvent is cancelled (e.g. progression Age gate), when the player
       is removed, or on a same-dimension teleport, ServerPlayer.teleport returns without invoking
       setServerLevel, leaving the destination field permanently stale. ServerPlayerWrapper.getLevel()
       prefers this field over player.level(), causing AbstractDhServerLevel to see 0 players in
       the Overworld and LodRequestModule.tick() to tear down WorldGenerationQueue.
     Fix:
       Add private @Inject(at=@At("RETURN"), method={"teleport"}) callback
       oalgo$clearDimensionChangeDestinationOnTeleportReturn(TeleportTransition, CallbackInfoReturnable<ServerPlayer>)
       clearing the destination field to null on every return path of ServerPlayer.teleport.
       Reuses the existing "teleport" refmap entry in both neoforge and fabric mixin refmaps
       (verified before patching). Pure additive @Inject (no overwrite, redirect, or superclass shadow).

  2. compactmachines-neoforge-7.0.89.jar (also compatible with fused TechPower-Suite-26.4.jar):
     - dev/compactmods/machines/room/RoomEventHandler.class
     Problem:
       RoomEventHandler.entityChangedDimensions(EntityTravelToDimensionEvent) resets player room
       history without checking dimensionEvent.isCanceled() at method entry.
     Fix:
       Prepend `if (dimensionEvent.isCanceled()) return;` with an explicit F_SAME FrameNode
       at entry to entityChangedDimensions before calling getEntity().

Invariants enforced:
  - Strict ClassReader(bytes) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
  - Internal CheckClassAdapter + BasicVerifier + duplicate (name, desc) member + major <= 69 checks
  - Strips META-INF/*.{SF,RSA,DSA,EC} signatures and preserves ZIP_STORED for directories,
    META-INF/jarjar/*.jar, and pre-existing ZIP_STORED entries
  - Atomic JAR replacement + ZIP integrity verification (testzip() is None, zero duplicate entries)
  - Idempotent --apply and read-only --check (exit 0 = applied, 1 = pending, 2 = error)

Usage:
  py -3.14 port/tools/patch_s70_dh_teleport_26_4.py --check <jar-or-dir> [<jar-or-dir> ...]
  py -3.14 port/tools/patch_s70_dh_teleport_26_4.py --apply <jar-or-dir> [<jar-or-dir> ...]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DH_NEOFORGE_MIXIN = "com/seibel/distanthorizons/neoforge/mixins/server/MixinServerPlayer.class"
DH_FABRIC_MIXIN = "com/seibel/distanthorizons/fabric/mixins/server/MixinServerPlayer.class"
DH_CLASSES: tuple[str, ...] = (DH_NEOFORGE_MIXIN, DH_FABRIC_MIXIN)

DH_REFMAPS: tuple[tuple[str, str], ...] = (
    (
        "DistantHorizons.neoforge.mixins-refmap.json",
        "com/seibel/distanthorizons/neoforge/mixins/server/MixinServerPlayer",
    ),
    (
        "DistantHorizons.fabric.mixins-refmap.json",
        "com/seibel/distanthorizons/fabric/mixins/server/MixinServerPlayer",
    ),
)

CM_ROOM_HANDLER = "dev/compactmods/machines/room/RoomEventHandler.class"
CM_CLASSES: tuple[str, ...] = (CM_ROOM_HANDLER,)

DIR_SCAN_PREFIXES: tuple[str, ...] = (
    "DistantHorizons-",
    "compactmachines-",
    "TechPower-Suite-",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70DhTeleportPatcher implements Opcodes {
    private static final String DH_NEOFORGE_CLS =
        "com/seibel/distanthorizons/neoforge/mixins/server/MixinServerPlayer";
    private static final String DH_NEOFORGE_FIELD = "distantHorizons$dimensionChangeDestination";

    private static final String DH_FABRIC_CLS =
        "com/seibel/distanthorizons/fabric/mixins/server/MixinServerPlayer";
    private static final String DH_FABRIC_FIELD = "dimensionChangeDestination";

    private static final String SERVER_LEVEL_DESC = "Lnet/minecraft/server/level/ServerLevel;";
    private static final String TELEPORT_METHOD_NAME =
        "oalgo$clearDimensionChangeDestinationOnTeleportReturn";
    private static final String TELEPORT_METHOD_DESC =
        "(Lnet/minecraft/world/level/portal/TeleportTransition;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
    private static final String TELEPORT_METHOD_SIG =
        "(Lnet/minecraft/world/level/portal/TeleportTransition;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        + "<Lnet/minecraft/server/level/ServerPlayer;>;)V";

    private static final String INJECT_ANN = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String AT_ANN = "Lorg/spongepowered/asm/mixin/injection/At;";

    private static final String CM_ROOM_HANDLER_CLS =
        "dev/compactmods/machines/room/RoomEventHandler";
    private static final String TRAVEL_EVENT_CLS =
        "net/neoforged/neoforge/event/entity/EntityTravelToDimensionEvent";
    private static final String ICANCELLABLE_CLS =
        "net/neoforged/bus/api/ICancellableEvent";
    private static final String ENTITY_CHANGED_DESC =
        "(L" + TRAVEL_EVENT_CLS + ";)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: S70DhTeleportPatcher <dh|cm> <check|apply> <extractDir>");
            System.exit(2);
        }
        String suite = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = 0;

        if ("dh".equals(suite)) {
            pending += patchMixinServerPlayer(dir, DH_NEOFORGE_CLS, DH_NEOFORGE_FIELD, apply);
            pending += patchMixinServerPlayer(dir, DH_FABRIC_CLS, DH_FABRIC_FIELD, apply);
        } else if ("cm".equals(suite)) {
            pending += patchRoomEventHandler(dir, apply);
        } else {
            System.err.println("Unknown suite: " + suite);
            System.exit(2);
        }

        if (!apply) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    private static ClassReader readClass(Path path, ClassNode outNode) throws Exception {
        byte[] raw = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(raw);
        cr.accept(outNode, 0);
        return cr;
    }

    private static void verifyAndWrite(Path path, ClassReader cr, ClassNode cn) throws Exception {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
        if (cn.version > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + cn.version);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Throwable t) {
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vcn.name + "." + m.name + m.desc + ":\n" + sw, t);
            }
        }
        Files.write(path, out);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static Object getAnnotationValue(AnnotationNode ann, String key) {
        if (ann.values == null) {
            return null;
        }
        for (int i = 0; i + 1 < ann.values.size(); i += 2) {
            if (key.equals(ann.values.get(i))) {
                return ann.values.get(i + 1);
            }
        }
        return null;
    }

    private static boolean hasInjectTeleportReturn(MethodNode m) {
        if (m.visibleAnnotations == null) {
            return false;
        }
        for (AnnotationNode ann : m.visibleAnnotations) {
            if (!INJECT_ANN.equals(ann.desc)) {
                continue;
            }
            Object methodObj = getAnnotationValue(ann, "method");
            boolean targetsTeleport = false;
            if (methodObj instanceof List<?> list) {
                for (Object item : list) {
                    if ("teleport".equals(item)) {
                        targetsTeleport = true;
                        break;
                    }
                }
            }
            if (!targetsTeleport) {
                continue;
            }
            Object atObj = getAnnotationValue(ann, "at");
            if (atObj instanceof List<?> atList) {
                for (Object item : atList) {
                    if (item instanceof AnnotationNode atNode && AT_ANN.equals(atNode.desc)) {
                        if ("RETURN".equals(getAnnotationValue(atNode, "value"))) {
                            return true;
                        }
                    }
                }
            }
        }
        return false;
    }

    private static boolean clearsFieldToNull(MethodNode m, String owner, String fieldName) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == PUTFIELD
                && fi.owner.equals(owner)
                && fi.name.equals(fieldName)
                && fi.desc.equals(SERVER_LEVEL_DESC)) {
                AbstractInsnNode prev = fi.getPrevious();
                while (prev != null && prev.getOpcode() < 0) {
                    prev = prev.getPrevious();
                }
                if (prev != null && prev.getOpcode() == ACONST_NULL) {
                    return true;
                }
            }
        }
        return false;
    }

    private static int patchMixinServerPlayer(Path dir, String clsName, String fieldName, boolean apply)
            throws Exception {
        Path clsPath = dir.resolve(clsName + ".class");
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(clsPath, cn);

        if (!hasField(cn, fieldName, SERVER_LEVEL_DESC)) {
            throw new IllegalStateException(
                "Missing expected field " + fieldName + ":" + SERVER_LEVEL_DESC + " in " + clsName);
        }

        boolean hasChangeDim = false;
        boolean hasSetServerLevel = false;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("changeDimension") && m.desc.equals(TELEPORT_METHOD_DESC)) {
                hasChangeDim = true;
            }
            if (m.name.equals("setServerLevel")
                && m.desc.equals("(Lnet/minecraft/server/level/ServerLevel;"
                    + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V")) {
                hasSetServerLevel = true;
            }
            if (hasInjectTeleportReturn(m) && clearsFieldToNull(m, clsName, fieldName)) {
                return 0;
            }
        }
        if (!hasChangeDim || !hasSetServerLevel) {
            throw new IllegalStateException(
                "Unexpected MixinServerPlayer structure in " + clsName
                + " (hasChangeDim=" + hasChangeDim + ", hasSetServerLevel=" + hasSetServerLevel + ")");
        }
        if (!apply) {
            return 1;
        }

        for (MethodNode m : cn.methods) {
            if (m.name.equals(TELEPORT_METHOD_NAME) && m.desc.equals(TELEPORT_METHOD_DESC)) {
                throw new IllegalStateException("Conflicting method " + TELEPORT_METHOD_NAME + " in " + clsName);
            }
        }

        MethodNode m = new MethodNode(
            ACC_PRIVATE,
            TELEPORT_METHOD_NAME,
            TELEPORT_METHOD_DESC,
            TELEPORT_METHOD_SIG,
            null
        );

        AnnotationNode injectAnn = new AnnotationNode(INJECT_ANN);
        AnnotationVisitor atArr = injectAnn.visitArray("at");
        AnnotationVisitor atAnn = atArr.visitAnnotation(null, AT_ANN);
        atAnn.visit("value", "RETURN");
        atAnn.visitEnd();
        atArr.visitEnd();
        AnnotationVisitor methodArr = injectAnn.visitArray("method");
        methodArr.visit(null, "teleport");
        methodArr.visitEnd();
        injectAnn.visitEnd();
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(injectAnn);

        InsnList il = m.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new FieldInsnNode(PUTFIELD, clsName, fieldName, SERVER_LEVEL_DESC));
        il.add(new InsnNode(RETURN));

        cn.methods.add(m);
        verifyAndWrite(clsPath, cr, cn);
        return 1;
    }

    private static boolean hasIsCanceledGuardBeforeGetEntity(MethodNode m) {
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if ("isCanceled".equals(mi.name) && "()Z".equals(mi.desc)
                    && (TRAVEL_EVENT_CLS.equals(mi.owner) || ICANCELLABLE_CLS.equals(mi.owner))) {
                    return true;
                }
                if ("getEntity".equals(mi.name) && TRAVEL_EVENT_CLS.equals(mi.owner)) {
                    return false;
                }
            }
        }
        return false;
    }

    private static int patchRoomEventHandler(Path dir, boolean apply) throws Exception {
        Path clsPath = dir.resolve(CM_ROOM_HANDLER_CLS + ".class");
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(clsPath, cn);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("entityChangedDimensions".equals(m.name) && ENTITY_CHANGED_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException(
                "Missing entityChangedDimensions" + ENTITY_CHANGED_DESC + " in " + CM_ROOM_HANDLER_CLS);
        }

        if (hasIsCanceledGuardBeforeGetEntity(target)) {
            return 0;
        }
        if (!apply) {
            return 1;
        }

        // Insert right before the first real opcode so entry LabelNode / LocalVariableTable
        // slot 0 (dimensionEvent) continues to start at bytecode offset 0.
        AbstractInsnNode firstReal = target.instructions.getFirst();
        while (firstReal != null && (firstReal instanceof LabelNode || firstReal instanceof LineNumberNode)) {
            firstReal = firstReal.getNext();
        }
        if (firstReal == null) {
            throw new IllegalStateException("Empty body in " + CM_ROOM_HANDLER_CLS + ".entityChangedDimensions");
        }

        LabelNode notCanceled = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, TRAVEL_EVENT_CLS, "isCanceled", "()Z", false));
        guard.add(new JumpInsnNode(IFEQ, notCanceled));
        guard.add(new InsnNode(RETURN));
        guard.add(notCanceled);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));

        target.instructions.insertBefore(firstReal, guard);
        verifyAndWrite(clsPath, cr, cn);
        return 1;
    }
}
"""


def classify_jar(jar_path: pathlib.Path) -> list[str]:
    suites: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if DH_NEOFORGE_MIXIN in names and DH_FABRIC_MIXIN in names:
            suites.append("dh")
        if CM_ROOM_HANDLER in names:
            suites.append("cm")
    return suites


def locate_targets(paths: list[pathlib.Path]) -> list[tuple[str, pathlib.Path]]:
    found: list[tuple[str, pathlib.Path]] = []
    seen: set[tuple[str, pathlib.Path]] = set()
    for target in paths:
        if target.is_file():
            if not target.name.lower().endswith(".jar"):
                raise ValueError(f"Not a JAR file: {target}")
            suites = classify_jar(target)
            if not suites:
                raise ValueError(f"JAR does not contain DH MixinServerPlayer or CompactMachines RoomEventHandler: {target}")
            for suite in suites:
                key = (suite, target.resolve())
                if key not in seen:
                    seen.add(key)
                    found.append((suite, target))
        elif target.is_dir():
            for p in sorted(target.glob("*.jar")):
                if not p.name.startswith(DIR_SCAN_PREFIXES):
                    continue
                for suite in classify_jar(p):
                    key = (suite, p.resolve())
                    if key not in seen:
                        seen.add(key)
                        found.append((suite, p))
        else:
            raise FileNotFoundError(f"Target path not found: {target}")
    if not found:
        raise FileNotFoundError("No matching DistantHorizons or CompactMachines JARs found")
    return found


def verify_dh_refmaps(jar_path: pathlib.Path) -> None:
    expected_teleport = (
        "Lnet/minecraft/server/level/ServerPlayer;"
        "teleport(Lnet/minecraft/world/level/portal/TeleportTransition;)"
        "Lnet/minecraft/server/level/ServerPlayer;"
    )
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for refmap_name, mixin_key in DH_REFMAPS:
            if refmap_name not in names:
                raise FileNotFoundError(f"Missing DH refmap {refmap_name} in {jar_path.name}")
            data = json.loads(zf.read(refmap_name).decode("utf-8"))
            mapping = data.get("mappings", {}).get(mixin_key, {})
            actual = mapping.get("teleport")
            if actual != expected_teleport:
                raise ValueError(
                    f"Unexpected refmap entry in {refmap_name} for {mixin_key}.teleport: {actual!r}"
                )


def compile_patcher(work_dir: pathlib.Path) -> tuple[str, str]:
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    asm_cp = sep.join(str(j) for j in asm_jars)
    src = work_dir / "S70DhTeleportPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java_exe, f"{work_dir}{sep}{asm_cp}"


def rewrite_jar_with_classes(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s70tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    fn_low = info.filename.lower()
                    if (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                    ):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_suite(
    suite: str,
    jar_path: pathlib.Path,
    apply: bool,
    java_exe: str,
    cp: str,
    work_dir: pathlib.Path,
) -> int:
    if suite == "dh":
        verify_dh_refmaps(jar_path)
        classes = DH_CLASSES
    else:
        classes = CM_CLASSES

    extract_dir = work_dir / f"ex_{suite}_{jar_path.stem}"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in classes:
            if rel not in names:
                raise FileNotFoundError(f"Missing required class {rel} in {jar_path.name}")
            dst = extract_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "S70DhTeleportPatcher", suite, mode, str(extract_dir)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.stdout.strip():
        print(f"[{suite.upper()}] {jar_path.name}: {proc.stdout.strip()}")
    if proc.stderr.strip():
        print(f"[{suite.upper()}] {jar_path.name} STDERR: {proc.stderr.strip()}", file=sys.stderr)

    if not apply:
        return proc.returncode

    if proc.returncode != 0:
        raise RuntimeError(f"Patcher failed for {jar_path.name} (rc={proc.returncode})")

    applied_count = 0
    for line in proc.stdout.splitlines():
        if line.startswith("APPLIED="):
            applied_count = int(line.split("=", 1)[1])
    if applied_count == 0:
        print(f"[{suite.upper()}] {jar_path.name}: ALREADY_APPLIED (sha256={sha256_file(jar_path)})")
        return 0

    replacements = {rel: (extract_dir / rel).read_bytes() for rel in classes}
    rewrite_jar_with_classes(jar_path, replacements)
    print(f"[{suite.upper()}] {jar_path.name}: PATCHED {applied_count} class(es) (sha256={sha256_file(jar_path)})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Reproducible ASM patcher for DH 3.4.1 MixinServerPlayer teleport return cleanup "
            "and CompactMachines 7.0.89 RoomEventHandler.entityChangedDimensions isCanceled() guard."
        )
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        nargs="+",
        metavar="PATH",
        help="Read-only check on JAR(s) or mods directory (exit 0=patched, 1=pending)",
    )
    mode.add_argument(
        "--apply",
        nargs="+",
        metavar="PATH",
        help="Apply patch idempotently in place to JAR(s) or mods directory",
    )
    args = parser.parse_args()

    apply = args.apply is not None
    raw_paths = args.apply if apply else args.check
    paths = [pathlib.Path(p) for p in raw_paths]
    try:
        targets = locate_targets(paths)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="s70_dh_teleport_") as td:
        work_dir = pathlib.Path(td)
        try:
            java_exe, cp = compile_patcher(work_dir)
            worst_rc = 0
            for suite, jar_path in targets:
                rc = run_suite(suite, jar_path, apply, java_exe, cp, work_dir)
                if rc == 2:
                    return 2
                if rc != 0:
                    worst_rc = 1
            return worst_rc
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2


if __name__ == "__main__":
    raise SystemExit(main())
