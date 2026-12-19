#!/usr/bin/env python3
"""Swarm Phase 2n (Goal Wave G7C-1) NeoForge 26.4 MenuProvider.writeClientSideData patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
In NeoForge 26.4, ServerPlayer.openMenu(MenuProvider) calls
MenuProvider.writeClientSideData(...) via FriendlyByteBufUtil.writeCustomData().
When a MenuProvider does not override writeClientSideData (0 bytes written),
NeoForge sends vanilla ClientboundOpenScreenPacket instead of
AdvancedOpenScreenPayload, causing ExtendedMenuSupplier.create(id, inv) to
invoke create(id, inv, null) and crash the client with NullPointerException on
real player right-click.

Deterministic, idempotent --apply / --check patcher using Python stdlib plus
OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) + explicit
FrameNode(F_FULL) + CheckClassAdapter(..., true)) overriding
writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf) in 4 jars
(6 MenuProvider classes):

  1. expandeddelight-0.1.4.jar:
     - JuicerBlockEntity -> buf.writeBlockPos(this.getBlockPos())
  2. FarmersDelight-26.4-1.3.0.jar:
     - CookingPotBlockEntity -> buf.writeBlockPos(this.getBlockPos())
  3. minersdelight-26.4-1.4.5.jar:
     - CopperPotBlockEntity -> buf.writeBlockPos(this.getBlockPos())
  4. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar:
     - TileFluxDevice -> delegates to existing lambda$onPlayerInteract$0(buf)
       (writeBoolean(true), writeBlockPos(worldPosition), writeNbt(tag))
     - ItemFluxConfigurator$Provider -> buf.writeBoolean(false)
     - ItemAdminConfigurator$Provider -> buf.writeBoolean(false)

Archives are written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED
entries (including any nested Jar-in-Jar archives), verified with testzip()
and full entry (file_size, CRC32, compress_type) checks plus nested-jar
testzip() before retry atomic replacement.

Usage:
  python -B port/tools/patch_swarm_p2n_menus_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2n_menus_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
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

ED_JAR = "expandeddelight-0.1.4.jar"
FD_JAR = "FarmersDelight-26.4-1.3.0.jar"
MD_JAR = "minersdelight-26.4-1.4.5.jar"
FLUX_JAR = "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"

TARGET_JARS = (ED_JAR, FD_JAR, MD_JAR, FLUX_JAR)

JAR_CLASSES: dict[str, tuple[str, ...]] = {
    ED_JAR: ("ianm1647/expandeddelight/common/block/entity/JuicerBlockEntity.class",),
    FD_JAR: ("vectorwing/farmersdelight/common/block/entity/CookingPotBlockEntity.class",),
    MD_JAR: ("com/sammy/minersdelight/content/block/copper_pot/CopperPotBlockEntity.class",),
    FLUX_JAR: (
        "sonar/fluxnetworks/common/device/TileFluxDevice.class",
        "sonar/fluxnetworks/common/item/ItemFluxConfigurator$Provider.class",
        "sonar/fluxnetworks/common/item/ItemAdminConfigurator$Provider.class",
    ),
}

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Adds MenuProvider.writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)
 * to MC 26.4 MenuProviders whose ExtendedMenuSupplier requires client-side buffer data.
 * Prints space-separated status integers: 1 = patched, 0 = already patched.
 */
public final class SwarmP2nMenus {
    private static final String MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String REG_BUF = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String FRIENDLY_BUF = "net/minecraft/network/FriendlyByteBuf";
    private static final String WRITE_DATA_NAME = "writeClientSideData";
    private static final String WRITE_DATA_DESC = "(L" + MENU + ";L" + REG_BUF + ";)V";

    private static final Set<String> BLOCK_POS_PROVIDERS = Set.of(
            "ianm1647/expandeddelight/common/block/entity/JuicerBlockEntity",
            "vectorwing/farmersdelight/common/block/entity/CookingPotBlockEntity",
            "com/sammy/minersdelight/content/block/copper_pot/CopperPotBlockEntity");

    private static final String FLUX_TILE =
            "sonar/fluxnetworks/common/device/TileFluxDevice";
    private static final String FLUX_TILE_LAMBDA = "lambda$onPlayerInteract$0";
    private static final String FLUX_TILE_LAMBDA_DESC = "(L" + REG_BUF + ";)V";

    private static final Set<String> FLUX_ITEM_PROVIDERS = Set.of(
            "sonar/fluxnetworks/common/item/ItemFluxConfigurator$Provider",
            "sonar/fluxnetworks/common/item/ItemAdminConfigurator$Provider");

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static int patchClass(ClassNode cn) {
        if (findMethod(cn, WRITE_DATA_NAME, WRITE_DATA_DESC) != null) {
            return 0;
        }

        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC, WRITE_DATA_NAME, WRITE_DATA_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        Object[] locals = new Object[] {cn.name, MENU, REG_BUF};

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        if (BLOCK_POS_PROVIDERS.contains(cn.name)) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    cn.name,
                    "getBlockPos",
                    "()Lnet/minecraft/core/BlockPos;",
                    false));
            il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    REG_BUF,
                    "writeBlockPos",
                    "(Lnet/minecraft/core/BlockPos;)L" + FRIENDLY_BUF + ";",
                    false));
            il.add(new InsnNode(Opcodes.POP));
        } else if (FLUX_TILE.equals(cn.name)) {
            if (findMethod(cn, FLUX_TILE_LAMBDA, FLUX_TILE_LAMBDA_DESC) == null) {
                throw new IllegalStateException(
                        "Missing " + FLUX_TILE_LAMBDA + " in " + cn.name);
            }
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(
                    Opcodes.INVOKESPECIAL,
                    cn.name,
                    FLUX_TILE_LAMBDA,
                    FLUX_TILE_LAMBDA_DESC,
                    false));
        } else if (FLUX_ITEM_PROVIDERS.contains(cn.name)) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    REG_BUF,
                    "writeBoolean",
                    "(Z)L" + FRIENDLY_BUF + ";",
                    false));
            il.add(new InsnNode(Opcodes.POP));
        } else {
            throw new IllegalStateException("Unexpected target class: " + cn.name);
        }

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            Path p = Path.of(args[i]);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = patchClass(cn);
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(p, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_menus_asm(class_blobs: list[bytes], asm_dir: str | None) -> list[tuple[int, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="swarm_p2n_menus_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2nMenus.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, blob in enumerate(class_blobs):
            p = tmp / f"{idx}.class"
            p.write_bytes(blob)
            cli.append(p.name)
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2nMenus.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError(
                "ASM helper failed:\n"
                + res.stdout.decode("utf-8", "replace")
                + res.stderr.decode("utf-8", "replace")
            )
        tokens = res.stdout.decode("utf-8", "replace").split()
        if len(tokens) != len(class_blobs):
            raise PatchError(
                f"ASM helper returned {len(tokens)} statuses for {len(class_blobs)} classes"
            )
        return [(int(tok), (tmp / f"{idx}.class").read_bytes()) for idx, tok in enumerate(tokens)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def plan_jar(jar_path: Path, asm_dir: str | None) -> tuple[dict[str, bytes], list[str]]:
    name = jar_path.name
    classes = JAR_CLASSES.get(name, ())
    if not classes:
        return {}, []
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {name}")
        for entry in names:
            if SIG_RE.match(entry):
                raise PatchError(f"Refusing to modify signed JAR {name} ({entry})")
        name_set = set(names)

        blobs: list[bytes] = []
        for cls in classes:
            if cls not in name_set:
                raise PatchError(f"Missing {cls} in {name}")
            blobs.append(zf.read(cls))

        results = run_menus_asm(blobs, asm_dir)
        for cls, (changed, out_bytes) in zip(classes, results):
            if changed:
                replacements[cls] = out_bytes
                notes.append(f"override writeClientSideData in {cls.rsplit('/', 1)[-1]}")

    return replacements, notes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)
                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(
                    ename, date_time=ENTRY_TIME if ename in replacements else info.date_time
                )
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra
                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(
                        zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                    )
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise PatchError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2n NeoForge 26.4 MenuProvider.writeClientSideData patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise PatchError("No matching target jars found")
        pending = 0
        for jar in targets:
            replacements, notes = plan_jar(jar, args.asm_dir)
            if not replacements:
                print(f"OK   {jar.name}")
                continue
            if apply_mode:
                rewrite_jar(jar, replacements)
                print(f"FIX  {jar.name}: {'; '.join(notes)}")
            else:
                pending += 1
                print(f"NEED {jar.name}: {'; '.join(notes)}")
        return 1 if (not apply_mode and pending > 0) else 0
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
