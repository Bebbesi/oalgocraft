#!/usr/bin/env python3
"""p3g fix: Valkyrien Skies 2 client MP->SP rejoin crash (`shipObjectWorld was not null when it should be null?`).

Root cause (client log 2026-12-21, L8867-8871):
  1. In Minecraft 26.4, disconnecting from Multiplayer (`disconnectFromWorld` -> `disconnectWithProgressScreen`)
     invokes the 3-arg `Minecraft.disconnect(Screen, boolean, boolean)` directly, bypassing the 2-arg
     `Minecraft.disconnect(Screen, boolean)` overload (which is only called by Singleplayer's
     `disconnectWithSavingScreen` and delegates to the 3-arg overload).
  2. `org.valkyrienskies.mod.mixin.client.MixinMinecraft.postDisconnect` targets
     `@Inject(method = "disconnect(Lnet/minecraft/client/gui/screens/Screen;Z)V", at = @At("RETURN"))`,
     so MP disconnects never called `deleteShipObjectWorldClient()`, leaking the client `VsiClientShipWorld`.
  3. On subsequent join (SP or MP), `ClientPacketListener.beforeHandleLogin` calls
     `Minecraft.createShipObjectWorldClient()`, which sees `this.shipObjectWorld != null` and throws
     `IllegalStateException: shipObjectWorld was not null when it should be null?`, aborting
     `ClientboundLoginPacket` and triggering 130+ cascading packet errors and fatal crashes.

Fix (idempotent, deterministic, OW2 ASM 9.x + CheckClassAdapter + BasicVerifier):
  In `org/valkyrienskies/mod/mixin/client/MixinMinecraft.class` (client-only mixin; disjoint from
  `MixinMinecraftServer`, `FQ`, `MixinPersistentEntitySectionManager`, and `valkyrienskies-common.mixins.json`):
  1. `postDisconnect`: retarget `@Inject(method = ...)` from `disconnect(Lnet/minecraft/client/gui/screens/Screen;Z)V`
     to `disconnect(Lnet/minecraft/client/gui/screens/Screen;ZZ)V` and update method descriptor/LVT to
     `(Lnet/minecraft/client/gui/screens/Screen;ZZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V`
     so BOTH MP and SP disconnects cleanly destroy `shipObjectWorld`.
  2. `createShipObjectWorldClient()`: if `this.shipObjectWorld != null`, log a warning and call
     `this.deleteShipObjectWorldClient()` before creating the new `VsiClientShipWorld` instead of throwing
     `IllegalStateException`.
  3. `deleteShipObjectWorldClient()`: if `this.shipObjectWorld == null`, return cleanly (idempotent) instead
     of throwing `IllegalStateException`.

Usage:
  python -B port/tools/patch_swarm_p3g_vs2_client_rejoin_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3g_vs2_client_rejoin_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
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

HELPER = "PatchVs2ClientRejoin"
TARGET_CLASS = "org/valkyrienskies/mod/mixin/client/MixinMinecraft.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.environ.get("USERPROFILE", ""), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchVs2ClientRejoin {
    static final String MIXIN_MC = "org/valkyrienskies/mod/mixin/client/MixinMinecraft";
    static final String VSI_CLIENT_WORLD = "org/valkyrienskies/core/internal/world/VsiClientShipWorld";
    static final String VSI_CLIENT_WORLD_D = "L" + VSI_CLIENT_WORLD + ";";
    static final String VSI_CORE_CLIENT = "org/valkyrienskies/core/internal/VsiCoreClient";
    static final String VS_MOD = "org/valkyrienskies/mod/common/ValkyrienSkiesMod";
    static final String LOGGER = "org/apache/logging/log4j/Logger";
    static final String INJECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";

    static final String OLD_DISCONNECT_TARGET = "disconnect(Lnet/minecraft/client/gui/screens/Screen;Z)V";
    static final String NEW_DISCONNECT_TARGET = "disconnect(Lnet/minecraft/client/gui/screens/Screen;ZZ)V";
    static final String OLD_POST_DISCONNECT_DESC =
        "(Lnet/minecraft/client/gui/screens/Screen;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
    static final String NEW_POST_DISCONNECT_DESC =
        "(Lnet/minecraft/client/gui/screens/Screen;ZZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    static final String CREATE_WARN_MSG =
        "shipObjectWorld was not null on createShipObjectWorldClient(); destroying stale client ship world";

    static boolean containsLdc(MethodNode m, String s) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && s.equals(ldc.cst)) {
                return true;
            }
        }
        return false;
    }

    static boolean callsMethod(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static int patchCreate(ClassNode cn, boolean apply) {
        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if ("createShipObjectWorldClient".equals(cand.name) && "()V".equals(cand.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing MixinMinecraft.createShipObjectWorldClient()V");
        }
        boolean hasOld = containsLdc(m, "shipObjectWorld was not null when it should be null?");
        boolean hasNew = callsMethod(m, MIXIN_MC, "deleteShipObjectWorldClient", "()V")
            && containsLdc(m, CREATE_WARN_MSG);
        if (!hasOld && hasNew) {
            return 0;
        }
        if (!hasOld || hasNew) {
            throw new IllegalStateException("Unexpected createShipObjectWorldClient state: old=" + hasOld + " new=" + hasNew);
        }
        if (apply) {
            InsnList il = new InsnList();
            LabelNode lCreate = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_MC, "shipObjectWorld", VSI_CLIENT_WORLD_D));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCreate));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, MIXIN_MC, "log", "L" + LOGGER + ";"));
            il.add(new LdcInsnNode(CREATE_WARN_MSG));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LOGGER, "warn", "(Ljava/lang/String;)V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_MC, "deleteShipObjectWorldClient", "()V", false));
            il.add(lCreate);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{MIXIN_MC}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VS_MOD, "getVsCoreClient", "()L" + VSI_CORE_CLIENT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_CORE_CLIENT, "newShipWorldClient", "()" + VSI_CLIENT_WORLD_D, true));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, MIXIN_MC, "shipObjectWorld", VSI_CLIENT_WORLD_D));
            il.add(new InsnNode(Opcodes.RETURN));
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            m.instructions.add(il);
        }
        return 1;
    }

    static int patchDelete(ClassNode cn, boolean apply) {
        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if ("deleteShipObjectWorldClient".equals(cand.name) && "()V".equals(cand.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing MixinMinecraft.deleteShipObjectWorldClient()V");
        }
        boolean hasOld = containsLdc(m, "shipObjectWorld was null when it should be not null?");
        boolean hasDestroy = callsMethod(m, VSI_CLIENT_WORLD, "destroyWorld", "()V");
        if (!hasOld && hasDestroy) {
            return 0;
        }
        if (!hasOld || !hasDestroy) {
            throw new IllegalStateException("Unexpected deleteShipObjectWorldClient state: old=" + hasOld + " destroy=" + hasDestroy);
        }
        if (apply) {
            InsnList il = new InsnList();
            LabelNode lDestroy = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_MC, "shipObjectWorld", VSI_CLIENT_WORLD_D));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lDestroy));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(lDestroy);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{MIXIN_MC, VSI_CLIENT_WORLD}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VSI_CLIENT_WORLD, "destroyWorld", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, MIXIN_MC, "shipObjectWorld", VSI_CLIENT_WORLD_D));
            il.add(new InsnNode(Opcodes.RETURN));
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            m.instructions.add(il);
        }
        return 1;
    }

    @SuppressWarnings("unchecked")
    static int patchPostDisconnect(ClassNode cn, boolean apply) {
        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if ("postDisconnect".equals(cand.name)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("Missing MixinMinecraft.postDisconnect");
        }
        AnnotationNode inject = null;
        if (m.visibleAnnotations != null) {
            for (AnnotationNode an : m.visibleAnnotations) {
                if (INJECT_DESC.equals(an.desc)) {
                    inject = an;
                    break;
                }
            }
        }
        if (inject == null || inject.values == null) {
            throw new IllegalStateException("Missing @Inject annotation on MixinMinecraft.postDisconnect");
        }
        List<Object> methodList = null;
        for (int i = 0; i + 1 < inject.values.size(); i += 2) {
            if ("method".equals(inject.values.get(i)) && inject.values.get(i + 1) instanceof List<?> list) {
                methodList = (List<Object>) list;
                break;
            }
        }
        if (methodList == null || methodList.size() != 1) {
            throw new IllegalStateException("Unexpected @Inject(method=...) on postDisconnect: " + methodList);
        }
        Object targetVal = methodList.get(0);
        if (NEW_DISCONNECT_TARGET.equals(targetVal) && NEW_POST_DISCONNECT_DESC.equals(m.desc)) {
            return 0;
        }
        if (!OLD_DISCONNECT_TARGET.equals(targetVal) || !OLD_POST_DISCONNECT_DESC.equals(m.desc)) {
            throw new IllegalStateException("Unexpected postDisconnect target/desc: " + targetVal + " / " + m.desc);
        }
        // Verify body only references slot 0 (this), never parameter slots 1..3.
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var != 0) {
                throw new IllegalStateException("Unexpected local var access in postDisconnect: slot " + vi.var);
            }
        }
        if (apply) {
            methodList.set(0, NEW_DISCONNECT_TARGET);
            m.desc = NEW_POST_DISCONNECT_DESC;
            m.localVariables = null;
            // Rebuild frames for the new 4-parameter descriptor (slots: this, Screen, Z, Z, CallbackInfo).
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn) {
                    fn.type = Opcodes.F_FULL;
                    fn.local = new ArrayList<>(Arrays.asList(
                        MIXIN_MC,
                        "net/minecraft/client/gui/screens/Screen",
                        Opcodes.INTEGER,
                        Opcodes.INTEGER,
                        "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"));
                    fn.stack = new ArrayList<>();
                }
            }
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String jarPath = args[0];
        Path outDir = Path.of(args[1]);
        boolean apply = args.length >= 3 && "apply".equals(args[2]);
        try (ZipFile z = new ZipFile(jarPath)) {
            ZipEntry ze = z.getEntry("org/valkyrienskies/mod/mixin/client/MixinMinecraft.class");
            if (ze == null) {
                throw new IllegalStateException("Missing MixinMinecraft.class");
            }
            byte[] raw = z.getInputStream(ze).readAllBytes();
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, ClassReader.EXPAND_FRAMES);

            int sites = 0;
            sites += patchCreate(cn, apply);
            sites += patchDelete(cn, apply);
            sites += patchPostDisconnect(cn, apply);
            System.out.println("SITES " + sites);

            if (sites > 0 && apply) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                byte[] outBytes = cw.toByteArray();
                ClassNode verifyNode = new ClassNode(Opcodes.ASM9);
                new ClassReader(outBytes).accept(verifyNode, 0);
                for (MethodNode mn : verifyNode.methods) {
                    new Analyzer<>(new BasicVerifier()).analyze(verifyNode.name, mn);
                }
                Path outPath = outDir.resolve("org/valkyrienskies/mod/mixin/client/MixinMinecraft.class");
                Files.createDirectories(outPath.getParent());
                Files.write(outPath, outBytes);
                System.out.println("M org/valkyrienskies/mod/mixin/client/MixinMinecraft.class");
            }
        }
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                parts = name.split("-", 2)
                if len(parts) >= 2:
                    key = parts[1] if parts[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
        if all(k in jars for k in ("core", "tree", "util", "analysis")):
            break
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def is_target_jar(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return TARGET_CLASS in z.namelist()
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if is_target_jar(c)]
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


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((info.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF))
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run(
        ["java", "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{HELPER} failed (rc={res.returncode}):\n{res.stderr or res.stdout}")
    tokens = res.stdout.split()
    sites = int(tokens[tokens.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} site(s))")
        return 1
    replace = {}
    for ln in res.stdout.splitlines():
        kind, _, name = ln.partition(" ")
        if kind == "M":
            replace[name] = (outd / name).read_bytes()
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({sites} site(s), {len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Valkyrien Skies jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Valkyrien Skies jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3g_vs2_cli_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
