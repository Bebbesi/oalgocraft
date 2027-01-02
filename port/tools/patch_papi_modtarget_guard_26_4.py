#!/usr/bin/env python3
"""Idempotent ASM + JSON patcher guarding Papi optional-mod mixins against missing target CNFE.

Target: `papi-neoforge-26.4-1.4.2.jar`

What this patcher enforces (stacking cleanly on top of `patch_mixin_startup_warns_26_4.py` and
`patch_perf_jars_log_warns_26_4.py`):
  1. `papi-modtarget.mixins.json`: ensures obsolete MC 1.21 entries (`GeckoLibArmorRendererMixin`,
     `JeiRecipeTransferButtonMixin`) are absent from `"client"` while keeping
     `OritechRefineryRendererMixin` active.
  2. `OritechRefineryRendererMixin`: ensures `@Mixin(targets = ...)` targets MC 26.4's
     `rearth.oritech.client.renderers.blocks.RefineryRenderer` (not the removed 1.21 package).
  3. `PapiMixinConfigPlugin.shouldApplyMixin(String, String)` (ASM 9, COMPUTE_MAXS):
     - Splices `oalgo$shouldApplyModTarget(String, String)` and `oalgo$targetClassExists(String)`
       compiled via `javac --release 21` (exact StackMapTable frames, zero `invokedynamic`).
     - For every `com.dipilodopilasaurus.putapluginit.mixin.modtarget.*` mixin, verifies BOTH
       `isModLoaded(requiredModId(mixinClassName))` AND that `targetClassName` actually exists via
       `MixinService.getService().getBytecodeProvider().getClassNode(targetClassName, true, 7)`
       (`runTransformers = true`, `SKIP_CODE | SKIP_DEBUG | SKIP_FRAMES = 7`), with ClassLoader
       resource fallback when MixinService is unavailable.
     - Because SpongeMixin invokes `shouldApplyMixin` BEFORE loading `ClassInfo.forName(target)`,
       any optional-mod target class moved or removed in mod updates is skipped cleanly with zero
       `Error loading class: ... (ClassNotFoundException)` warnings.

Usage:
  python port/tools/patch_papi_modtarget_guard_26_4.py --check <jar-or-mods-dir>
  python port/tools/patch_papi_modtarget_guard_26_4.py --apply <jar-or-mods-dir>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR_NAME = "papi-neoforge-26.4-1.4.2.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

PAPI_PLUGIN_CLS = "com/dipilodopilasaurus/putapluginit/mixin/PapiMixinConfigPlugin.class"
PAPI_ORITECH_CLS = "com/dipilodopilasaurus/putapluginit/mixin/modtarget/OritechRefineryRendererMixin.class"
PAPI_MODTARGET_JSON = "papi-modtarget.mixins.json"
PAPI_REMOVE_MODTARGET = ("GeckoLibArmorRendererMixin", "JeiRecipeTransferButtonMixin")

STUB_CLASS_NODE = r"""
package org.objectweb.asm.tree;
public class ClassNode {}
"""

STUB_BYTECODE_PROVIDER = r"""
package org.spongepowered.asm.service;
import java.io.IOException;
import org.objectweb.asm.tree.ClassNode;
public interface IClassBytecodeProvider {
    ClassNode getClassNode(String name, boolean runTransformers, int readerFlags)
        throws ClassNotFoundException, IOException;
}
"""

STUB_MIXIN_SERVICE_IFACE = r"""
package org.spongepowered.asm.service;
public interface IMixinService {
    IClassBytecodeProvider getBytecodeProvider();
}
"""

STUB_MIXIN_SERVICE = r"""
package org.spongepowered.asm.service;
public final class MixinService {
    public static IMixinService getService() { return null; }
}
"""

HELPER_PAPI_PLUGIN = r"""
package com.dipilodopilasaurus.putapluginit.mixin;

import java.io.IOException;
import org.spongepowered.asm.service.IClassBytecodeProvider;
import org.spongepowered.asm.service.IMixinService;
import org.spongepowered.asm.service.MixinService;

public final class PapiMixinConfigPlugin {
    private static String requiredModId(String mixinClassName) { return ""; }
    private static boolean isModLoaded(String modId) { return false; }

    private static boolean oalgo$shouldApplyModTarget(String targetClassName, String mixinClassName) {
        if (!isModLoaded(requiredModId(mixinClassName))) {
            return false;
        }
        return oalgo$targetClassExists(targetClassName);
    }

    private static boolean oalgo$targetClassExists(String targetClassName) {
        if (targetClassName == null || targetClassName.isEmpty()) {
            return false;
        }
        try {
            IMixinService service = MixinService.getService();
            if (service != null) {
                IClassBytecodeProvider provider = service.getBytecodeProvider();
                if (provider != null) {
                    return provider.getClassNode(targetClassName, true, 7) != null;
                }
            }
        } catch (ClassNotFoundException | IOException e) {
            return false;
        } catch (Throwable ignored) {
        }
        try {
            String res = targetClassName.replace('.', '/').concat(".class");
            ClassLoader cl = PapiMixinConfigPlugin.class.getClassLoader();
            return cl != null && cl.getResource(res) != null;
        } catch (Throwable ignored) {
            return false;
        }
    }
}
"""

JAVA_ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchPapiModtargetGuard26_4 {
    static final String PLUGIN_OWNER = "com/dipilodopilasaurus/putapluginit/mixin/PapiMixinConfigPlugin";
    static final String ORITECH_OWNER = "com/dipilodopilasaurus/putapluginit/mixin/modtarget/OritechRefineryRendererMixin";
    static final String OLD_ORITECH_TARGET = "rearth.oritech.client.renderers.RefineryRenderer";
    static final String NEW_ORITECH_TARGET = "rearth.oritech.client.renderers.blocks.RefineryRenderer";

    static final String HELPER_APPLY = "oalgo$shouldApplyModTarget";
    static final String HELPER_APPLY_DESC = "(Ljava/lang/String;Ljava/lang/String;)Z";
    static final String HELPER_EXISTS = "oalgo$targetClassExists";
    static final String HELPER_EXISTS_DESC = "(Ljava/lang/String;)Z";

    static void verifyClass(byte[] bytes, String label) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        if (vn.version > Opcodes.V25) {
            throw new IllegalStateException("Class major > JAVA_25 in " + label + ": " + vn.version);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode extractCompiledMethod(Path classPath, String name, String desc) throws Exception {
        ClassNode src = new ClassNode();
        new ClassReader(Files.readAllBytes(classPath)).accept(src, 0);
        for (MethodNode m : src.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof InvokeDynamicInsnNode) {
                        throw new IllegalStateException("Unexpected InvokeDynamic in helper " + name + desc);
                    }
                }
                return m;
            }
        }
        throw new IllegalStateException("Missing compiled helper " + name + desc + " in " + classPath);
    }

    static boolean isPluginGuarded(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!hasMethod(cn, HELPER_APPLY, HELPER_APPLY_DESC) || !hasMethod(cn, HELPER_EXISTS, HELPER_EXISTS_DESC)) {
            return false;
        }
        for (MethodNode m : cn.methods) {
            if ("shouldApplyMixin".equals(m.name) && HELPER_APPLY_DESC.equals(m.desc)) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && PLUGIN_OWNER.equals(mi.owner)
                        && HELPER_APPLY.equals(mi.name)
                        && HELPER_APPLY_DESC.equals(mi.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    static byte[] patchPlugin(byte[] raw, Path helperClassPath) throws Exception {
        if (isPluginGuarded(raw)) {
            return null;
        }
        MethodNode applyMn = extractCompiledMethod(helperClassPath, HELPER_APPLY, HELPER_APPLY_DESC);
        MethodNode existsMn = extractCompiledMethod(helperClassPath, HELPER_EXISTS, HELPER_EXISTS_DESC);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"shouldApplyMixin".equals(mn.name) || !HELPER_APPLY_DESC.equals(mn.desc)) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (!(n instanceof VarInsnNode vi) || vi.getOpcode() != Opcodes.ALOAD || vi.var != 2) {
                    continue;
                }
                AbstractInsnNode n2 = nextReal(n);
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                if (n2 instanceof MethodInsnNode mi2
                    && mi2.getOpcode() == Opcodes.INVOKESTATIC
                    && PLUGIN_OWNER.equals(mi2.owner)
                    && "requiredModId".equals(mi2.name)
                    && "(Ljava/lang/String;)Ljava/lang/String;".equals(mi2.desc)
                    && n3 instanceof MethodInsnNode mi3
                    && mi3.getOpcode() == Opcodes.INVOKESTATIC
                    && PLUGIN_OWNER.equals(mi3.owner)
                    && "isModLoaded".equals(mi3.name)
                    && "(Ljava/lang/String;)Z".equals(mi3.desc)
                    && n4 != null
                    && n4.getOpcode() == Opcodes.IRETURN) {
                    // Replace: ALOAD 2; INVOKESTATIC requiredModId; INVOKESTATIC isModLoaded; IRETURN
                    // With:    ALOAD 1; ALOAD 2; INVOKESTATIC oalgo$shouldApplyModTarget; IRETURN
                    mn.instructions.insertBefore(vi, new VarInsnNode(Opcodes.ALOAD, 1));
                    mn.instructions.set(mi2, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, PLUGIN_OWNER, HELPER_APPLY, HELPER_APPLY_DESC, false));
                    mn.instructions.remove(mi3);
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException(
                "Expected 1 modtarget guard rewrite in " + PLUGIN_OWNER + ".shouldApplyMixin, got " + replaced);
        }
        if (!hasMethod(cn, HELPER_APPLY, HELPER_APPLY_DESC)) {
            cn.methods.add(applyMn);
        }
        if (!hasMethod(cn, HELPER_EXISTS, HELPER_EXISTS_DESC)) {
            cn.methods.add(existsMn);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, PLUGIN_OWNER);
        if (!isPluginGuarded(out)) {
            throw new IllegalStateException("Post-check failed for " + PLUGIN_OWNER);
        }
        return out;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null) {
            int t = cur.getType();
            if (t != AbstractInsnNode.LABEL && t != AbstractInsnNode.LINE && t != AbstractInsnNode.FRAME) {
                return cur;
            }
            cur = cur.getNext();
        }
        return null;
    }

    static List<String> readMixinTargets(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        List<String> targets = new ArrayList<>();
        List<AnnotationNode> all = new ArrayList<>();
        if (cn.invisibleAnnotations != null) all.addAll(cn.invisibleAnnotations);
        if (cn.visibleAnnotations != null) all.addAll(cn.visibleAnnotations);
        for (AnnotationNode an : all) {
            if ("Lorg/spongepowered/asm/mixin/Mixin;".equals(an.desc) && an.values != null) {
                for (int i = 0; i + 1 < an.values.size(); i += 2) {
                    if ("targets".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                        for (Object o : list) {
                            if (o instanceof String s) targets.add(s);
                        }
                    }
                }
            }
        }
        return targets;
    }

    static boolean isOritechRetargeted(byte[] raw) {
        List<String> targets = readMixinTargets(raw);
        return targets.contains(NEW_ORITECH_TARGET) && !targets.contains(OLD_ORITECH_TARGET);
    }

    static byte[] patchOritech(byte[] raw) {
        if (isOritechRetargeted(raw)) {
            return null;
        }
        final int[] replaced = { 0 };
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                AnnotationVisitor av = super.visitAnnotation(desc, visible);
                if (!"Lorg/spongepowered/asm/mixin/Mixin;".equals(desc) || av == null) {
                    return av;
                }
                return new AnnotationVisitor(Opcodes.ASM9, av) {
                    @Override
                    public AnnotationVisitor visitArray(String name) {
                        AnnotationVisitor arrAv = super.visitArray(name);
                        if (!"targets".equals(name) || arrAv == null) {
                            return arrAv;
                        }
                        return new AnnotationVisitor(Opcodes.ASM9, arrAv) {
                            @Override
                            public void visit(String elemName, Object value) {
                                if (OLD_ORITECH_TARGET.equals(value)) {
                                    replaced[0]++;
                                    super.visit(elemName, NEW_ORITECH_TARGET);
                                } else {
                                    super.visit(elemName, value);
                                }
                            }
                        };
                    }
                };
            }
        };
        cr.accept(cv, 0);
        if (replaced[0] != 1) {
            throw new IllegalStateException("Expected 1 target replacement in " + ORITECH_OWNER + ", got " + replaced[0]);
        }
        byte[] out = cw.toByteArray();
        verifyClass(out, ORITECH_OWNER);
        if (!isOritechRetargeted(out)) {
            throw new IllegalStateException("Post-check failed for " + ORITECH_OWNER);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String op = args[0];
        Path pluginIn = Path.of(args[1]);
        Path oritechIn = Path.of(args[2]);
        byte[] pluginRaw = Files.readAllBytes(pluginIn);
        byte[] oritechRaw = Files.readAllBytes(oritechIn);

        if ("check".equals(op)) {
            boolean pluginOk = isPluginGuarded(pluginRaw);
            boolean oritechOk = isOritechRetargeted(oritechRaw);
            if (pluginOk && oritechOk) {
                System.out.println("CHECK_OK plugin_target_guard=true oritech_retarget=true");
                System.exit(0);
            } else {
                System.out.println("CHECK_PENDING plugin_target_guard=" + pluginOk + " oritech_retarget=" + oritechOk);
                System.exit(1);
            }
            return;
        }
        if ("apply".equals(op)) {
            Path helperCls = Path.of(args[3]);
            Path pluginOut = Path.of(args[4]);
            Path oritechOut = Path.of(args[5]);
            int changed = 0;
            byte[] pNew = patchPlugin(pluginRaw, helperCls);
            if (pNew != null) {
                Files.createDirectories(pluginOut.getParent());
                Files.write(pluginOut, pNew);
                changed++;
            }
            byte[] oNew = patchOritech(oritechRaw);
            if (oNew != null) {
                Files.createDirectories(oritechOut.getParent());
                Files.write(oritechOut, oNew);
                changed++;
            }
            System.out.println("APPLY_DONE changed=" + changed);
            return;
        }
        throw new IllegalArgumentException("Unknown op: " + op);
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / DEFAULT_JAR_NAME
    return path


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, data: bytes) -> None:
    low = zi.filename.lower()
    is_jij = low.startswith("meta-inf/jarjar/") and low.endswith(".jar")
    comp = (
        zipfile.ZIP_STORED
        if (zi.is_dir() or is_jij or zi.compress_type == zipfile.ZIP_STORED)
        else zipfile.ZIP_DEFLATED
    )
    out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
    out_zi.compress_type = comp
    out_zi.external_attr = zi.external_attr
    out_zi.create_system = zi.create_system
    out_zi.comment = zi.comment
    out_zi.extra = b""
    if comp == zipfile.ZIP_STORED:
        out_zi.file_size = len(data)
        out_zi.compress_size = len(data)
        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                if zi.filename in seen:
                    raise RuntimeError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                _write_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
            bad_jij = [
                i.filename
                for i in zchk.infolist()
                if i.filename.lower().startswith("meta-inf/jarjar/")
                and i.filename.lower().endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Non-ZIP_STORED JiJ entries in {jar_path.name}: {bad_jij}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _check_modtarget_json(raw: bytes) -> tuple[bool, bytes | None, list[str]]:
    cfg = json.loads(raw.decode("utf-8"))
    client_list = cfg.get("client", [])
    stale = [m for m in PAPI_REMOVE_MODTARGET if m in client_list]
    has_oritech = "OritechRefineryRendererMixin" in client_list
    if not stale and has_oritech:
        return True, None, []
    new_client = [m for m in client_list if m not in PAPI_REMOVE_MODTARGET]
    if "OritechRefineryRendererMixin" not in new_client:
        new_client.append("OritechRefineryRendererMixin")
    cfg["client"] = new_client
    return False, (json.dumps(cfg, indent=2) + "\n").encode("utf-8"), stale


def run_patch(jar_path: Path, op: str, asm_dir: str | None) -> tuple[int, dict[str, bytes], str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    with tempfile.TemporaryDirectory(prefix="papi_modtarget_guard_") as td:
        wd = Path(td)
        asm_src = wd / "PatchPapiModtargetGuard26_4.java"
        asm_src.write_text(JAVA_ASM_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(asm_src)], check=True)

        plugin_in = wd / "in" / PAPI_PLUGIN_CLS
        oritech_in = wd / "in" / PAPI_ORITECH_CLS
        plugin_in.parent.mkdir(parents=True, exist_ok=True)
        oritech_in.parent.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (PAPI_PLUGIN_CLS, PAPI_ORITECH_CLS, PAPI_MODTARGET_JSON):
                if req not in names:
                    raise RuntimeError(f"{jar_path.name}: missing {req}")
            plugin_in.write_bytes(zf.read(PAPI_PLUGIN_CLS))
            oritech_in.write_bytes(zf.read(PAPI_ORITECH_CLS))
            json_ok, new_json_bytes, stale = _check_modtarget_json(zf.read(PAPI_MODTARGET_JSON))

        if op == "check":
            res = subprocess.run(
                [java, "-cp", f"{wd}{sep}{asm_cp}", "PatchPapiModtargetGuard26_4", "check", str(plugin_in), str(oritech_in)],
                capture_output=True,
                text=True,
            )
            asm_msg = (res.stdout + res.stderr).strip()
            ok = (res.returncode == 0) and json_ok
            return (0 if ok else 1), {}, f"{asm_msg} modtarget_json={json_ok}(stale={stale})"

        # Compile helper methods with javac --release 21 for exact StackMapTable frames
        stubs_src = wd / "helpers_src"
        helpers_out = wd / "helpers_bin"
        helpers_out.mkdir(parents=True, exist_ok=True)
        files = {
            "org/objectweb/asm/tree/ClassNode.java": STUB_CLASS_NODE,
            "org/spongepowered/asm/service/IClassBytecodeProvider.java": STUB_BYTECODE_PROVIDER,
            "org/spongepowered/asm/service/IMixinService.java": STUB_MIXIN_SERVICE_IFACE,
            "org/spongepowered/asm/service/MixinService.java": STUB_MIXIN_SERVICE,
            "com/dipilodopilasaurus/putapluginit/mixin/PapiMixinConfigPlugin.java": HELPER_PAPI_PLUGIN,
        }
        src_paths: list[str] = []
        for rel, content in files.items():
            p = stubs_src / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            src_paths.append(str(p))
        subprocess.run([javac, "--release", "21", "-d", str(helpers_out), *src_paths], check=True)

        helper_cls = helpers_out / PAPI_PLUGIN_CLS
        plugin_out = wd / "out" / PAPI_PLUGIN_CLS
        oritech_out = wd / "out" / PAPI_ORITECH_CLS

        res = subprocess.run(
            [
                java,
                "-cp",
                f"{wd}{sep}{asm_cp}",
                "PatchPapiModtargetGuard26_4",
                "apply",
                str(plugin_in),
                str(oritech_in),
                str(helper_cls),
                str(plugin_out),
                str(oritech_out),
            ],
            capture_output=True,
            text=True,
        )
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM apply failed (rc={res.returncode}): {msg}")

        replacements: dict[str, bytes] = {}
        if plugin_out.is_file():
            replacements[PAPI_PLUGIN_CLS] = plugin_out.read_bytes()
        if oritech_out.is_file():
            replacements[PAPI_ORITECH_CLS] = oritech_out.read_bytes()
        if new_json_bytes is not None:
            replacements[PAPI_MODTARGET_JSON] = new_json_bytes
        return 0, replacements, msg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff Papi modtarget guard is applied")
    mode.add_argument("--apply", action="store_true", help="Apply Papi modtarget guard in place")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    ap.add_argument("target", type=Path, help="Path to papi-neoforge-26.4-1.4.2.jar or mods directory")
    ns = ap.parse_args()

    jar_path = resolve_jar(ns.target)
    if not jar_path.is_file():
        print(f"MISSING {jar_path}", file=sys.stderr)
        return 1

    if ns.check:
        rc, _, msg = run_patch(jar_path, "check", ns.asm_dir)
        print(f"CHECK {jar_path.name}: {msg}")
        return 0 if rc == 0 else 1

    _, replacements, msg = run_patch(jar_path, "apply", ns.asm_dir)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}: {msg}")
        return 0
    _rewrite_jar(jar_path, replacements)
    print(f"PATCHED {jar_path.name}: {len(replacements)} entries updated ({msg})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
