#!/usr/bin/env python3
"""Deterministic ASM patcher for Zero-Warn Track 8 standalone mod WARNs on MC 26.4.

Targets (--target):
  macabre        missing-mods-staged/macabre-26.4.jar (preserves #349/#353/#368):
                 Registers NoopRenderer::new for MacabreModEntities.DELETED_MOD_ELEMENT
                 in MacabreModEntityRenderers.lambda$registerEntityRenderers$0 so MC 26.4
                 EntityRenderers no longer logs
                 "No renderer registered for ResourceKey[minecraft:entity_renderer / macabre:deleted_mod_element]".

  ae2            merged-suites-v5/AE2-Suite-26.4.jar & merged-suites-v4/AE2-Suite-26.4.jar
                 (preserves #301/#314/#344/#349/#353/#365/#369):
                 1) Removes duplicate getImages()/getWidgets() methods (and unused @Shadow
                    images/widgets fields) from com.extendedae_plus.mixin.ae2.client.gui.ScreenStyleMixin
                    while keeping `implements com.extendedae_plus.api.IStyleAccessor` — those exact
                    methods are already added to appeng.client.gui.style.ScreenStyle by
                    com.glodblock.github.appflux.mixins.MixinScreenStyle in the same JAR, eliminating
                    both `[mixin/] Method overwrite conflict` WARNs regardless of mixin order.
                 2) Adds empty root model `assets/minecraft/models/builtin/entity.json` (`{}`) so
                    MC 26.4 ModelDiscovery resolves `minecraft:builtin/entity` cleanly (referenced as
                    parent by 550 mod models including appliedtacz in AE2-Suite) instead of logging
                    `Missing block model: minecraft:builtin/entity`.

  sophisticated  merged-suites-v4/Sophisticated-Suite-26.4.jar (preserves #358):
                 Downgrades the unconditional fallback LOGGER.warn(...) inside
                 ClientBackpackShapeProvider.getDefaultShapeWithWarning to LOGGER.debug(...),
                 preserving exact fallback shape behavior without boot-time WARN noise.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only.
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

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

MACABRE_CLASS = "com/curseforge/macabre/init/MacabreModEntityRenderers.class"
AE2_MIXIN_CLASS = "com/extendedae_plus/mixin/ae2/client/gui/ScreenStyleMixin.class"
AE2_APPFLUX_PREREQ = "com/glodblock/github/appflux/mixins/MixinScreenStyle.class"
AE2_BUILTIN_ENTITY_JSON = "assets/minecraft/models/builtin/entity.json"
AE2_BUILTIN_ENTITY_BYTES = b"{}\n"
SOPH_CLASS = "net/p3pp3rf1y/sophisticatedbackpacks/client/render/ClientBackpackShapeProvider.class"

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class Track8WarnPatcher implements Opcodes {
    private static final String MAC_RENDERERS = "com/curseforge/macabre/init/MacabreModEntityRenderers";
    private static final String MAC_ENTITIES = "com/curseforge/macabre/init/MacabreModEntities";
    private static final String AE2_SCREEN_STYLE_MIXIN = "com/extendedae_plus/mixin/ae2/client/gui/ScreenStyleMixin";
    private static final String SOPH_SHAPE_PROVIDER =
            "net/p3pp3rf1y/sophisticatedbackpacks/client/render/ClientBackpackShapeProvider";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: Track8WarnPatcher <macabre|ae2|sophisticated> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        switch (target) {
            case "macabre":
                pending = patchMacabre(dir, apply);
                break;
            case "ae2":
                pending = patchAe2(dir, apply);
                break;
            case "sophisticated":
                pending = patchSophisticated(dir, apply);
                break;
            default:
                System.err.println("Unknown target: " + target);
                System.exit(2);
                return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    // =========================================================================
    // Target 1: macabre-26.4.jar
    // =========================================================================
    private static boolean patchMacabre(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(MAC_RENDERERS + ".class");
        ClassNode cn = readClass(p);
        String helperDesc = "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;)V";
        MethodNode mn = requireMethod(cn, "lambda$registerEntityRenderers$0", helperDesc);

        String holderDesc = "Lnet/neoforged/neoforge/registries/DeferredHolder;";
        boolean alreadyPatched = false;
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && MAC_ENTITIES.equals(fi.owner)
                    && "DELETED_MOD_ELEMENT".equals(fi.name)
                    && holderDesc.equals(fi.desc)) {
                alreadyPatched = true;
            }
            if (n.getOpcode() == RETURN) {
                rets.add(n);
            }
        }
        if (alreadyPatched) {
            return false;
        }
        if (rets.size() != 1) {
            throw new IllegalStateException(
                    "Expected 1 RETURN in MacabreModEntityRenderers.lambda$registerEntityRenderers$0, got "
                            + rets.size());
        }
        if (!apply) {
            return true;
        }

        Handle metafactory = new Handle(
                H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                        + "Ljava/lang/invoke/CallSite;",
                false);
        Type samType = Type.getMethodType(
                "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)"
                        + "Lnet/minecraft/client/renderer/entity/EntityRenderer;");
        Handle noopCtor = new Handle(
                H_NEWINVOKESPECIAL,
                "net/minecraft/client/renderer/entity/NoopRenderer",
                "<init>",
                "(Lnet/minecraft/client/renderer/entity/EntityRendererProvider$Context;)V",
                false);

        InsnList add = new InsnList();
        add.add(new VarInsnNode(ALOAD, 0));
        add.add(new FieldInsnNode(GETSTATIC, MAC_ENTITIES, "DELETED_MOD_ELEMENT", holderDesc));
        add.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                "net/neoforged/neoforge/registries/DeferredHolder",
                "get",
                "()Ljava/lang/Object;",
                false));
        add.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/EntityType"));
        add.add(new InvokeDynamicInsnNode(
                "create",
                "()Lnet/minecraft/client/renderer/entity/EntityRendererProvider;",
                metafactory,
                samType,
                noopCtor,
                samType));
        add.add(new MethodInsnNode(
                INVOKESTATIC,
                MAC_RENDERERS,
                "reg",
                "(Lnet/neoforged/neoforge/registries/RegisterEvent$RegisterHelper;"
                        + "Lnet/minecraft/world/entity/EntityType;"
                        + "Lnet/minecraft/client/renderer/entity/EntityRendererProvider;)V",
                false));
        mn.instructions.insertBefore(rets.get(0), add);
        writeClass(p, cn);
        return true;
    }

    // =========================================================================
    // Target 2: AE2-Suite-26.4.jar (v5 & v4)
    // =========================================================================
    private static boolean patchAe2(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(AE2_SCREEN_STYLE_MIXIN + ".class");
        ClassNode cn = readClass(p);
        if ((cn.access & ACC_ABSTRACT) == 0
                || !cn.interfaces.contains("com/extendedae_plus/api/IStyleAccessor")) {
            throw new IllegalStateException("Unexpected ScreenStyleMixin declaration");
        }

        boolean hasGetImages = false;
        boolean hasGetWidgets = false;
        for (MethodNode mn : cn.methods) {
            if ("getImages".equals(mn.name) && "()Ljava/util/Map;".equals(mn.desc)) {
                hasGetImages = true;
            } else if ("getWidgets".equals(mn.name) && "()Ljava/util/Map;".equals(mn.desc)) {
                hasGetWidgets = true;
            }
        }
        boolean hasShadowFields = false;
        for (FieldNode fn : cn.fields) {
            if (("images".equals(fn.name) || "widgets".equals(fn.name)) && "Ljava/util/Map;".equals(fn.desc)) {
                hasShadowFields = true;
            }
        }

        if (!hasGetImages && !hasGetWidgets && !hasShadowFields) {
            return false;
        }
        if (!hasGetImages || !hasGetWidgets) {
            throw new IllegalStateException(
                    "Unexpected partial ScreenStyleMixin state: getImages=" + hasGetImages + " getWidgets=" + hasGetWidgets);
        }
        if (!apply) {
            return true;
        }

        Iterator<MethodNode> mit = cn.methods.iterator();
        while (mit.hasNext()) {
            MethodNode mn = mit.next();
            if (("getImages".equals(mn.name) || "getWidgets".equals(mn.name))
                    && "()Ljava/util/Map;".equals(mn.desc)) {
                mit.remove();
            }
        }
        Iterator<FieldNode> fit = cn.fields.iterator();
        while (fit.hasNext()) {
            FieldNode fn = fit.next();
            if (("images".equals(fn.name) || "widgets".equals(fn.name))
                    && "Ljava/util/Map;".equals(fn.desc)) {
                fit.remove();
            }
        }
        writeClass(p, cn);
        return true;
    }

    // =========================================================================
    // Target 3: Sophisticated-Suite-26.4.jar
    // =========================================================================
    private static boolean patchSophisticated(Path dir, boolean apply) throws IOException {
        Path p = dir.resolve(SOPH_SHAPE_PROVIDER + ".class");
        ClassNode cn = readClass(p);
        MethodNode mn = requireMethod(
                cn,
                "getDefaultShapeWithWarning",
                "(Lnet/minecraft/world/level/block/state/BlockState;Ljava/lang/Object;)"
                        + "Lnet/minecraft/world/phys/shapes/VoxelShape;");

        String msgNeedle = "does not provide shape extraction";
        boolean sawMsg = false;
        MethodInsnNode warnCall = null;
        MethodInsnNode debugCall = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains(msgNeedle)) {
                sawMsg = true;
            }
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEINTERFACE
                    && "org/apache/logging/log4j/Logger".equals(mi.owner)
                    && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)) {
                if ("warn".equals(mi.name)) {
                    warnCall = mi;
                } else if ("debug".equals(mi.name)) {
                    debugCall = mi;
                }
            }
        }
        if (!sawMsg) {
            throw new IllegalStateException("Expected shape-extraction log message in getDefaultShapeWithWarning");
        }
        if (warnCall == null && debugCall != null) {
            return false;
        }
        if (warnCall == null) {
            throw new IllegalStateException("Expected Logger.warn(String, Object) in getDefaultShapeWithWarning");
        }
        if (!apply) {
            return true;
        }

        warnCall.name = "debug";
        writeClass(p, cn);
        return true;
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
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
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
    src = work_dir / "Track8WarnPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "Track8WarnPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".track8_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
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
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_target(target: str, jar_path: pathlib.Path, apply: bool) -> int:
    if target == "macabre":
        req_classes = (MACABRE_CLASS,)
        mod_classes = (MACABRE_CLASS,)
        extra_resources: dict[str, bytes] = {}
    elif target == "ae2":
        req_classes = (AE2_MIXIN_CLASS, AE2_APPFLUX_PREREQ)
        mod_classes = (AE2_MIXIN_CLASS,)
        extra_resources = {AE2_BUILTIN_ENTITY_JSON: AE2_BUILTIN_ENTITY_BYTES}
    elif target == "sophisticated":
        req_classes = (SOPH_CLASS,)
        mod_classes = (SOPH_CLASS,)
        extra_resources = {}
    else:
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in req_classes:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing required entry {req}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in mod_classes}
        res_pending = any(
            (rname not in names or zf.read(rname) != rbytes) for rname, rbytes in extra_resources.items()
        )

    with tempfile.TemporaryDirectory(prefix=f"track8_{target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(target, "check", work_dir)
        if rc_check not in (0, 1):
            return 2

        pending = (rc_check == 1) or res_pending
        if not apply:
            if pending:
                print(f"{jar_path.name} [{target}]: pending")
                return 1
            print(f"{jar_path.name} [{target}]: up-to-date")
            return 0

        if not pending:
            print(f"{jar_path.name} [{target}]: already up-to-date")
            return 0

        if rc_check == 1:
            rc_apply = run_asm(target, "apply", work_dir)
            if rc_apply != 0:
                return 2

        replacements = {entry: (work_dir / entry).read_bytes() for entry in mod_classes}
        rewrite_jar_deterministic(jar_path, replacements, extra_resources)
        print(f"{jar_path.name} [{target}]: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Patch Zero-Warn Track 8 standalone mod WARNs (macabre, ae2, sophisticated)"
    )
    parser.add_argument("--target", required=True, choices=("macabre", "ae2", "sophisticated"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    return handle_target(args.target, args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
