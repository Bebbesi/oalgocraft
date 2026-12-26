#!/usr/bin/env python3
"""Logfix Batch C: Supplementaries-Suite-26.4.jar MobContainer.load + Lithium 0.27.0 options (KAY-04, DRK-05a/KAY-06a).

Root causes:
  1. KAY-04: net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer$MobData.CODEC
     maps "MobHolder" -> MobData$Bucket.CODEC and "BucketHolder" -> MobData$Entity.CODEC.
     (Supplementaries' own galleon/orlop_room01.nbt stores EntityData under "BucketHolder", so
     MobData.CODEC MUST keep its canonical encoding!)
     However, older worldgen structures (e.g. dungeons_arise / ctov) store EntityData under
     "MobHolder" without a "BucketHolder" key. This bypasses P3h's guard (`MobHolder.isEmpty() &&
     BucketHolder.isEmpty()`) and logs:
       [Warning] Failed to decode from map: No key BucketHolder in MapLike[{MobHolder:{EntityData:...}}]
  2. DRK-05a / KAY-06a: META-INF/neoforge.mods.toml declared 3 nested TOML tables under
     ["lithium:options"] (.block, .mixin.block, .mixins.block). Lithium 0.27.0 expects a flat
     Map<String, Boolean>, emitting 18 invalid-override stderr warnings across the 6 mods in
     this suite (amendments, moonlight, spelunkery, codecui, supplementaries, suppsquared) and
     ignoring `mixin.block.moving_block_shapes = false`.

Fix:
  1. Replace the nested ["lithium:options"] tables in META-INF/neoforge.mods.toml with:
       ["lithium:options"]
       "mixin.block.moving_block_shapes" = false
  2. Patch MobContainer.load(ValueInput)V (ClassReader.EXPAND_FRAMES + ClassWriter(0), explicit
     frames, NO COMPUTE_FRAMES; preserves P3h `--check` signatures `"MobHolder"`, `"BucketHolder"`,
     `ValueInput.child`, `MobData.CODEC`, `ValueInput.read`):
     - If `BucketHolder` is absent:
       - If `MobHolder` is absent -> return (same as P3h).
       - If `MobHolder.child("Bucket")` is absent:
         - If `MobHolder` has `EntityData`, `Name`, `Scale`, and `UUID`, decode it cleanly with
           lazily cached `MobData$Entity.CODEC.fieldOf("MobHolder")` and call `this.setData(...)`.
         - Return without triggering `No key BucketHolder` on `MobData.CODEC`.
     - Otherwise proceed to `input.read(MobData.CODEC).ifPresent(this::setData)`.

Verified with CheckClassAdapter, BasicVerifier, tomllib, testzip() is None, IDEM=True, DET=True.

Usage:
  python -B patch_logfix_c_supp_mobcontainer_and_lithium_26_4.py --check <jar_or_mods_dir>...
  python -B patch_logfix_c_supp_mobcontainer_and_lithium_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_logfix_c_supp_mobcontainer_and_lithium_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "Supplementaries-Suite-26.4.jar"
TOML_ENTRY = "META-INF/neoforge.mods.toml"
MOB_CONTAINER_ENTRY = "net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer.class"

OLD_TOML_RE = re.compile(
    r'\["lithium:options"\]\s*'
    r'\["lithium:options"\.block\]\s*'
    r'moving_block_shapes\s*=\s*false\s*'
    r'\["lithium:options"\.mixin\]\s*'
    r'\["lithium:options"\.mixin\.block\]\s*'
    r'moving_block_shapes\s*=\s*false\s*'
    r'\["lithium:options"\.mixins\]\s*'
    r'\["lithium:options"\.mixins\.block\]\s*'
    r'moving_block_shapes\s*=\s*false[ \t]*(?:\r?\n|$)'
)
NEW_TOML_BLOCK = '["lithium:options"]\n"mixin.block.moving_block_shapes" = false\n'

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchSuppMobContainer {
    private static final String OWNER = "net/mehvahdjukaar/supplementaries/common/misc/mob_container/MobContainer";
    private static final String MOB_DATA = OWNER + "$MobData";
    private static final String MOB_ENTITY = MOB_DATA + "$Entity";
    private static final String VALUE_INPUT = "net/minecraft/world/level/storage/ValueInput";
    private static final String OPTIONAL = "java/util/Optional";
    private static final String CODEC = "com/mojang/serialization/Codec";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String MAP_CODEC_DESC = "L" + MAP_CODEC + ";";
    private static final String LOAD_DESC = "(L" + VALUE_INPUT + ";)V";
    private static final String MARKER_FIELD = "oalgo$legacyEntityCodec";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path clsPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(clsPath);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean already = hasField(cn, MARKER_FIELD);
        if ("check".equals(mode)) {
            if (already) {
                verify(orig);
                System.out.println("ALREADY_PATCHED");
                return;
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (already) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        patch(cn);
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] updated = cw.toByteArray();
        verify(updated);
        Files.write(clsPath, updated);
        System.out.println("PATCHED");
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Method not found: " + name + desc);
    }

    private static void patch(ClassNode cn) {
        // Lazily cached Codec.fieldOf("MobHolder") for legacy MobHolder:{EntityData:...} cages.
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            MARKER_FIELD,
            MAP_CODEC_DESC,
            null,
            null
        ));

        // Add helper: private static void oalgo$tryLoadLegacyEntity(MobContainer, ValueInput, ValueInput)
        // Wait: uses existing lambda$load$0(MobData) or direct setData via lambda metafactory.
        // We locate the exact InvokeDynamic call inside MobContainer.load(ValueInput)V so we reuse it cleanly!
        MethodNode load = findMethod(cn, "load", LOAD_DESC);
        InvokeDynamicInsnNode setDataIndy = null;
        for (var in = load.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof InvokeDynamicInsnNode indy
                    && "accept".equals(indy.name)
                    && ("(L" + OWNER + ";)Ljava/util/function/Consumer;").equals(indy.desc)) {
                setDataIndy = indy;
                break;
            }
        }
        if (setDataIndy == null) {
            throw new IllegalStateException("Could not find setData Consumer InvokeDynamic in MobContainer.load");
        }

        // Helper method: private void oalgo$loadLegacyEntity(ValueInput root, ValueInput mobHolder)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE,
            "oalgo$loadLegacyEntity",
            "(L" + VALUE_INPUT + ";L" + VALUE_INPUT + ";)V",
            null,
            null
        );
        {
            LabelNode lDone = new LabelNode();
            LabelNode lHaveCodec = new LabelNode();
            InsnList il = helper.instructions;
            // Check EntityData, Name, Scale, UUID are all present on mobHolder (slot 2)
            for (String key : new String[] { "EntityData", "Name", "Scale", "UUID" }) {
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new LdcInsnNode(key));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
            }
            // MapCodec codec = oalgo$legacyEntityCodec;
            // if (codec == null) { codec = MobData$Entity.CODEC.fieldOf("MobHolder"); oalgo$legacyEntityCodec = codec; }
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, MARKER_FIELD, MAP_CODEC_DESC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveCodec));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_ENTITY, "CODEC", "L" + CODEC + ";"));
            il.add(new LdcInsnNode("MobHolder"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CODEC, "fieldOf", "(Ljava/lang/String;)" + MAP_CODEC_DESC, true));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, MARKER_FIELD, MAP_CODEC_DESC));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lHaveCodec);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[] { OWNER, VALUE_INPUT, VALUE_INPUT, MAP_CODEC }, 0, new Object[0]));
            // root.read(codec).ifPresent(this::setData)
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "read", "(" + MAP_CODEC_DESC + ")Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InvokeDynamicInsnNode(setDataIndy.name, setDataIndy.desc, setDataIndy.bsm, setDataIndy.bsmArgs));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "ifPresent", "(Ljava/util/function/Consumer;)V", false));

            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[] { OWNER, VALUE_INPUT, VALUE_INPUT }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            helper.maxStack = 2;
            helper.maxLocals = 4;
        }
        cn.methods.add(helper);

        // Rebuild MobContainer.load(ValueInput)V preserving all P3h detection signatures:
        //   if (input.child("BucketHolder").isEmpty()) {
        //       Optional<ValueInput> mh = input.child("MobHolder");
        //       if (mh.isEmpty()) return;
        //       ValueInput mhVal = mh.get();
        //       if (mhVal.child("Bucket").isEmpty()) {
        //           this.oalgo$loadLegacyEntity(input, mhVal);
        //           return;
        //       }
        //   }
        //   input.read(MobData.CODEC).ifPresent(this::setData);
        load.instructions.clear();
        load.tryCatchBlocks.clear();
        load.localVariables = null;
        load.visibleLocalVariableAnnotations = null;
        load.invisibleLocalVariableAnnotations = null;

        LabelNode lNormal = new LabelNode();
        LabelNode lReturn = new LabelNode();
        InsnList il = load.instructions;

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("BucketHolder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("MobHolder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lReturn));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, VALUE_INPUT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode("Bucket"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "child", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNormal));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "oalgo$loadLegacyEntity",
            "(L" + VALUE_INPUT + ";L" + VALUE_INPUT + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNormal);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { OWNER, VALUE_INPUT }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MOB_DATA, "CODEC", MAP_CODEC_DESC));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VALUE_INPUT, "read", "(" + MAP_CODEC_DESC + ")Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InvokeDynamicInsnNode(setDataIndy.name, setDataIndy.desc, setDataIndy.bsm, setDataIndy.bsmArgs));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "ifPresent", "(Ljava/util/function/Consumer;)V", false));

        il.add(lReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] { OWNER, VALUE_INPUT }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        load.maxStack = 3;
        load.maxLocals = 4;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, true), 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
        }
    }
}
"""


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="surrogateescape")
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def patch_toml_bytes(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8")
    parsed = tomllib.loads(text)
    opts = parsed.get("lithium:options")
    if isinstance(opts, dict) and opts == {"mixin.block.moving_block_shapes": False}:
        return raw, False
    newline = "\r\n" if "\r\n" in text else "\n"
    updated, count = OLD_TOML_RE.subn(NEW_TOML_BLOCK.replace("\n", newline), text, count=1)
    if count != 1:
        raise RuntimeError(f"Expected 1 nested lithium:options block in {TOML_ENTRY}, matched {count}")
    after = tomllib.loads(updated).get("lithium:options")
    if after != {"mixin.block.moving_block_shapes": False}:
        raise RuntimeError(f"Unexpected lithium:options after patch: {after!r}")
    return updated.encode("utf-8"), True


def resolve_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            rp = p.resolve()
            if rp not in seen and has_target(p):
                seen.add(rp)
                jars.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    jars.append(cand)
        else:
            raise FileNotFoundError(f"Not found: {p}")
    return jars


def has_target(jar: Path) -> bool:
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            names = set(zf.namelist())
            return TOML_ENTRY in names and MOB_CONTAINER_ENTRY in names
    except zipfile.BadZipFile:
        return False


def compile_patcher(td: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = td / "PatchSuppMobContainer.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = td / "out"
    out.mkdir()
    r = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(out), str(src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return out


def rewrite_jar(jar: Path, new_toml: bytes | None, new_cls: bytes | None) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".logfix_supp_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename == TOML_ENTRY and new_toml is not None:
                    data = new_toml
                elif info.filename == MOB_CONTAINER_ENTRY and new_cls is not None:
                    data = new_cls
                elif info.filename.upper() == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def process_jar(jar: Path, apply: bool, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    _, java = find_java_tools()
    with zipfile.ZipFile(jar, "r") as zf:
        raw_toml = zf.read(TOML_ENTRY)
        raw_cls = zf.read(MOB_CONTAINER_ENTRY)
    new_toml, toml_changed = patch_toml_bytes(raw_toml)

    with tempfile.TemporaryDirectory(prefix="logfix_supp_") as td_str:
        td = Path(td_str)
        patcher_out = compile_patcher(td, asm_cp)
        cls_file = td / "MobContainer.class"
        cls_file.write_bytes(raw_cls)
        mode = "apply" if apply else "check"
        r = subprocess.run(
            [java, "-cp", f"{patcher_out}{os.pathsep}{asm_cp}", "PatchSuppMobContainer", mode, str(cls_file)],
            capture_output=True, text=True,
        )
        cls_status = (r.stdout or "").strip()
        if r.returncode not in (0, 1):
            raise RuntimeError(f"PatchSuppMobContainer failed ({r.returncode}): {cls_status}\n{r.stderr}")
        cls_changed = (cls_status in ("UNPATCHED", "PATCHED"))
        if not apply:
            if toml_changed or cls_changed:
                print(f"PENDING {jar.name}: toml_pending={toml_changed} cls={cls_status}")
                return 1
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        if not toml_changed and not cls_changed:
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        pre = sha256_file(jar)
        rewrite_jar(
            jar,
            new_toml if toml_changed else None,
            cls_file.read_bytes() if cls_changed else None,
        )
        post = sha256_file(jar)
        verify_zip_integrity(jar)
        print(f"PATCHED {jar.name}: toml={toml_changed} cls={cls_changed} pre={pre} post={post}")
        return 0


def self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_supp_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, True, asm_dir) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, True, asm_dir) == 0
        h1_idem = sha256_file(c1)
        assert process_jar(c1, False, asm_dir) == 0
        assert process_jar(c2, True, asm_dir) == 0
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem)
        det = (h1 == h2)
        with zipfile.ZipFile(c1, "r") as zf:
            bad = zf.testzip()
            opts = tomllib.loads(zf.read(TOML_ENTRY).decode("utf-8")).get("lithium:options")
        print(f"SELF_TEST IDEM={idem} DET={det} testzip={bad} opts={opts}")
        return 0 if idem and det and bad is None and opts == {"mixin.block.moving_block_shapes": False} else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0], args.asm_dir)
    rc = 0
    for jar in jars:
        r = process_jar(jar, args.apply, args.asm_dir)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
