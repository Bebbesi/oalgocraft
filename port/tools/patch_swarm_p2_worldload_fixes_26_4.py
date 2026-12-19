#!/usr/bin/env python3
"""Swarm Phase 2b (#312) world-load freeze ASM patcher for MC 26.4.

Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.11
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames) covering ONLY these 2
jars (2 v69 classes):

  1. pneumaticcraft-repressurized-8.2.25+mc26.4.jar
     - me/desht/pneumaticcraft/common/amadron/AmadronOfferManager:
       On every world load, AmadronEventListener.amadronHousekeeping calls
       discoverVillagerTrades() synchronously on Server thread, invoking
       VillagerTrade.getOffer(dummyLootContext) on every VillagerProfession
       trade set (including 8 synchronous Cartographer structure-map searches
       freezing the Server thread for 192-283s per affected world load).
       VillagerTrade.givenItemModifier is private in the named `minecraft` JPMS
       module (no public getter; reflection would risk InaccessibleObjectException).
       Across all 1,146 villager_trade JSONs in MC 26.4 + 324 mods, all 21
       `minecraft:exploration_map` / `supplementaries:random_adventurer_map`
       trades are matched with 100% recall and 0 false positives by their
       registered Holder ID ending in `_map` / `_maps` or containing `_map_`
       (excluding `minecraft:cartographer/1/emerald_map`, the empty map trade;
       keeps `maple_log`/`maple_sapling`, all `nova_structures` static
       `*_chart` trades, all non-map Cartographer trades, and leaves real
       Cartographer villagers 100% intact).
       Fix: in lambda$discoverVillagerTrades$1, replace
       `((VillagerTrade) holder.value()).getOffer(ctx)` with a call to
       private static synthetic `oalgo$safeGetOffer(Holder, LootContext)` which
       returns `null` for matching exploration-map trade IDs (reusing the
       existing `ifnull` continue at pc 82).

  2. SimpleBackups-26.4.1-zstd.jar
     - de/melanx/simplebackups/BackupData::lambda$type$0():
       With `useTickCounter = false` (required because `useTickCounter = true`
       has 3 upstream bugs including a 13.69-year timer multiplication bug),
       newly created worlds instantiate BackupData with `lastSaved = 0L`, so
       BackupThread.shouldRunBackup() (`now - timer > lastSaved`) triggers a
       59-75s backup immediately on tick 20 of every brand-new world.
       Fix: in `lambda$type$0()`, replace the first `lconst_0` (`lastSaved`)
       with `System.currentTimeMillis()`, leaving `lastFullBackup = 0L` (so the
       first backup at t=120 min is still a FULL baseline), and invoke
       `setDirty()` before returning so `SavedDataStorage` persists `lastSaved`
       even if the player exits before the first backup. Existing worlds with
       persisted `lastSaved` are loaded via `CODEC` (`lambda$static$2`) and are
       unaffected. Preserves nested `META-INF/jarjar/zstd-jni-1.5.7-29.jar` and
       `xz-1.12.jar` exact bytes, size, CRC32, and `compress_type` (DEFLATED L6).

Usage:
  python port/tools/patch_swarm_p2_worldload_fixes_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_p2_worldload_fixes_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
SB_JAR = "SimpleBackups-26.4.1-zstd.jar"

TARGETS: tuple[tuple[str, str, str], ...] = (
    ("pnc", PNC_JAR, "me/desht/pneumaticcraft/common/amadron/AmadronOfferManager.class"),
    ("sb", SB_JAR, "de/melanx/simplebackups/BackupData.class"),
)
OWNED_JARS = frozenset(jar for _, jar, _ in TARGETS)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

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
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class SwarmP2WorldloadAsmPatcher {
    public static void main(String[] args) throws IOException {
        if (args.length != 3) {
            System.err.println("Usage: SwarmP2WorldloadAsmPatcher (--check|--apply) <key> <classFile>");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }
        String key = args[1];
        Path clsPath = Path.of(args[2]);
        byte[] orig = Files.readAllBytes(clsPath);

        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed;
        if ("pnc".equals(key)) {
            changed = patchAmadron(cn);
        } else if ("sb".equals(key)) {
            changed = patchBackupData(cn);
        } else {
            throw new IllegalArgumentException("Unknown patch key: " + key);
        }

        if (!changed) {
            System.out.println("ALREADY_PATCHED " + key);
            return;
        }
        if (!apply) {
            System.out.println("NEEDS_PATCH " + key);
            System.exit(10);
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader verifyCr = new ClassReader(out);
        verifyCr.accept(new ClassNode(Opcodes.ASM9), ClassReader.EXPAND_FRAMES);

        Files.write(clsPath, out);
        System.out.println("PATCHED " + key + " " + orig.length + " -> " + out.length);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    // 1. PneumaticCraft AmadronOfferManager: skip exploration-map trades in discoverVillagerTrades
    private static boolean patchAmadron(ClassNode cn) {
        String owner = "me/desht/pneumaticcraft/common/amadron/AmadronOfferManager";
        String helperName = "oalgo$safeGetOffer";
        String helperDesc = "(Lnet/minecraft/core/Holder;"
                + "Lnet/minecraft/world/level/storage/loot/LootContext;)"
                + "Lnet/minecraft/world/item/trading/MerchantOffer;";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }

        boolean hasHelper = false;
        for (MethodNode m : cn.methods) {
            if (helperName.equals(m.name) && helperDesc.equals(m.desc)) {
                hasHelper = true;
                break;
            }
        }

        String lambdaDesc = "(Lnet/minecraft/core/Registry;"
                + "Lnet/minecraft/server/level/ServerLevel;"
                + "Lnet/minecraft/core/BlockPos;"
                + "Lnet/minecraft/core/Holder$Reference;"
                + "Ljava/util/Set;I"
                + "Lnet/minecraft/resources/ResourceKey;)V";
        MethodNode mn = findMethod(cn, "lambda$discoverVillagerTrades$1", lambdaDesc);

        boolean hasCall = false;
        MethodInsnNode holderValue = null;
        TypeInsnNode castVt = null;
        VarInsnNode loadCtx = null;
        MethodInsnNode getOffer = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    hasCall = true;
                }
                if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "net/minecraft/core/Holder".equals(mi.owner)
                        && "value".equals(mi.name)
                        && "()Ljava/lang/Object;".equals(mi.desc)) {
                    AbstractInsnNode a1 = nextReal(mi);
                    AbstractInsnNode a2 = nextReal(a1);
                    AbstractInsnNode a3 = nextReal(a2);
                    if (a1 instanceof TypeInsnNode
                            && a1.getOpcode() == Opcodes.CHECKCAST
                            && "net/minecraft/world/item/trading/VillagerTrade".equals(((TypeInsnNode) a1).desc)
                            && a2 instanceof VarInsnNode
                            && a2.getOpcode() == Opcodes.ALOAD
                            && a3 instanceof MethodInsnNode
                            && a3.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && "net/minecraft/world/item/trading/VillagerTrade".equals(((MethodInsnNode) a3).owner)
                            && "getOffer".equals(((MethodInsnNode) a3).name)) {
                        holderValue = mi;
                        castVt = (TypeInsnNode) a1;
                        loadCtx = (VarInsnNode) a2;
                        getOffer = (MethodInsnNode) a3;
                    }
                }
            }
        }
        if (hasHelper && hasCall) {
            return false;
        }
        if (hasHelper || hasCall) {
            throw new IllegalStateException("Partially patched AmadronOfferManager (helper=" + hasHelper + ", call=" + hasCall + ")");
        }
        if (holderValue == null || castVt == null || loadCtx == null || getOffer == null) {
            throw new IllegalStateException("Missing Holder.value -> VillagerTrade.getOffer pattern in lambda$discoverVillagerTrades$1");
        }

        // Remove Holder.value() and checkcast VillagerTrade; replace VillagerTrade.getOffer(ctx) with oalgo$safeGetOffer(holder, ctx)
        mn.instructions.remove(holderValue);
        mn.instructions.remove(castVt);
        mn.instructions.set(getOffer, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, helperDesc, false));

        // private static synthetic MerchantOffer oalgo$safeGetOffer(Holder<?> holder, LootContext ctx) {
        //   String id = holder.getRegisteredName();
        //   if (id != null && !"minecraft:cartographer/1/emerald_map".equals(id)
        //       && (id.endsWith("_map") || id.endsWith("_maps") || id.contains("_map_"))) {
        //     return null;
        //   }
        //   return ((VillagerTrade) holder.value()).getOffer(ctx);
        // }
        MethodNode helper = new MethodNode(
                Opcodes.ASM9, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helperName, helperDesc, null, null);
        InsnList ins = helper.instructions;
        LabelNode skipLabel = new LabelNode();
        LabelNode callLabel = new LabelNode();
        Object[] locals = new Object[] {
            "net/minecraft/core/Holder",
            "net/minecraft/world/level/storage/loot/LootContext",
            "java/lang/String"
        };

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "getRegisteredName", "()Ljava/lang/String;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, callLabel));

        ins.add(new LdcInsnNode("minecraft:cartographer/1/emerald_map"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, callLabel));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("_map"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("_maps"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, skipLabel));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new LdcInsnNode("_map_"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, callLabel));

        ins.add(skipLabel);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, locals, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(callLabel);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, locals, 0, new Object[0]));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/trading/VillagerTrade"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/trading/VillagerTrade",
                "getOffer",
                "(Lnet/minecraft/world/level/storage/loot/LootContext;)Lnet/minecraft/world/item/trading/MerchantOffer;",
                false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);
        return true;
    }

    // 2. SimpleBackups BackupData.lambda$type$0(): lastSaved = System.currentTimeMillis(); setDirty();
    private static boolean patchBackupData(ClassNode cn) {
        String owner = "de/melanx/simplebackups/BackupData";
        String desc = "()Lde/melanx/simplebackups/BackupData;";
        if (!owner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "lambda$type$0", desc);

        boolean hasCurrentTime = false;
        boolean hasSetDirty = false;
        AbstractInsnNode firstLconst0 = null;
        AbstractInsnNode secondLconst0 = null;
        AbstractInsnNode areturn = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if ("java/lang/System".equals(mi.owner) && "currentTimeMillis".equals(mi.name) && "()J".equals(mi.desc)) {
                    hasCurrentTime = true;
                }
                if (owner.equals(mi.owner) && "setDirty".equals(mi.name) && "()V".equals(mi.desc)) {
                    hasSetDirty = true;
                }
            } else if (n.getOpcode() == Opcodes.LCONST_0) {
                if (firstLconst0 == null) {
                    firstLconst0 = n;
                } else if (secondLconst0 == null) {
                    secondLconst0 = n;
                }
            } else if (n.getOpcode() == Opcodes.ARETURN) {
                areturn = n;
            }
        }
        if (hasCurrentTime && hasSetDirty && firstLconst0 != null && secondLconst0 == null) {
            return false;
        }
        if (hasCurrentTime || hasSetDirty) {
            throw new IllegalStateException("Partially patched BackupData.lambda$type$0");
        }
        if (firstLconst0 == null || secondLconst0 == null || areturn == null) {
            throw new IllegalStateException("Unexpected BackupData.lambda$type$0 bytecode");
        }

        // Replace ONLY first LCONST_0 (lastSaved); keep second LCONST_0 (lastFullBackup = 0L)
        mn.instructions.set(
                firstLconst0,
                new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));

        InsnList dirty = new InsnList();
        dirty.add(new InsnNode(Opcodes.DUP));
        dirty.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "setDirty", "()V", false));
        mn.instructions.insertBefore(areturn, dirty);
        return true;
    }
}
"""


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2WorldloadAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def rewrite_jar_entry(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        replaced = False
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name == entry_name:
                    replaced = True
                    zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                    zinfo.compress_type = ctype
                    zinfo.external_attr = zi.external_attr
                    if ctype == zipfile.ZIP_STORED:
                        zinfo.file_size = len(new_bytes)
                        zinfo.CRC = zlib.crc32(new_bytes) & 0xFFFFFFFF
                        zout.writestr(zinfo, new_bytes)
                    else:
                        zout.writestr(zinfo, new_bytes, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                else:
                    payload = zin.read(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=zi.date_time)
                    zinfo.compress_type = zi.compress_type
                    zinfo.external_attr = zi.external_attr
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                        zout.writestr(zinfo, payload)
                    else:
                        zout.writestr(zinfo, payload, compress_type=zi.compress_type, compresslevel=6)
        if not replaced:
            raise RuntimeError(f"Entry {entry_name} not found in {jar_path.name}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    missing_jars = [jar for _, jar, _ in TARGETS if not (mods_dir / jar).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 1

    problems = 0
    patched = 0
    with tempfile.TemporaryDirectory(prefix="swarm_p2_wl_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        for key, jar_name, entry_name in TARGETS:
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                if entry_name not in zf.namelist():
                    print(f"[FAIL] {jar_name}: missing {entry_name}")
                    problems += 1
                    continue
                orig_bytes = zf.read(entry_name)

            tmp_cls = work_dir / f"{key}.class"
            tmp_cls.write_bytes(orig_bytes)
            mode_flag = "--apply" if apply else "--check"
            res = subprocess.run(
                [str(java_exe), "-cp", cp, "SwarmP2WorldloadAsmPatcher", mode_flag, key, str(tmp_cls)],
                capture_output=True,
            )
            out = (res.stdout + res.stderr).decode("utf-8", "replace").strip()

            if res.returncode == 0:
                if apply and out.startswith("PATCHED "):
                    rewrite_jar_entry(jar_path, entry_name, tmp_cls.read_bytes())
                    patched += 1
                    print(f"[PATCH] {jar_name} :: {entry_name} ({out})")
                elif apply:
                    print(f"[SKIP]  {jar_name} :: {entry_name} (already patched)")
                else:
                    print(f"[OK]    {jar_name} :: {entry_name}")
            elif not apply and res.returncode == 10:
                print(f"[FAIL]  {jar_name} :: {entry_name} ({out})")
                problems += 1
            else:
                raise RuntimeError(f"ASM helper failed on {jar_name}::{entry_name} (rc={res.returncode}): {out}")

    if apply:
        print(f"SUMMARY: applied to {patched}/{len(TARGETS)} jar(s) in {mods_dir}")
        return 0 if problems == 0 else 1
    print(f"Checked {len(TARGETS)} jar(s): {problems} problem(s).")
    return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2b (#312) world-load freeze ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(DEFAULT_JAVA), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(DEFAULT_JAVAC), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 1
    return run_patcher(
        mods_dir=mods_dir,
        apply=args.apply,
        asm_dir=Path(args.asm_dir),
        java_exe=Path(args.java),
        javac_exe=Path(args.javac),
    )


if __name__ == "__main__":
    raise SystemExit(main())
