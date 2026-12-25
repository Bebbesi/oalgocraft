#!/usr/bin/env python3
"""Find calls in patched jars to missing methods, fields and classes, and classes that Java refuses to load.

A patch that writes a call with a wrong owner, type or interface flag compiles, and its own --check passes. The game
stops only when a player reaches that code. This tool compares the jars before and after a patch, and looks up every
call of every changed class in the Minecraft, NeoForge and mod jars. It also loads each changed class without running
it, so that a wrong stack frame shows up here and not as a VerifyError in the game. Run it before a release and after
each new patch:

  python port/tools/check_jar_links.py --before <old mods> --after <new mods> --libraries <client libraries>

<client libraries> is the "libraries" folder of an installed client: it holds the patched Minecraft jar and NeoForge.
Ends with 0 when the changed classes have no new problem, else with 1. Problems from before the change are
not reported: many mods have code for other mods that are not installed. Mixin classes are checked too, but not calls
that only exist after Mixin has merged a class into its target. Needs Java 25 and the ASM 9 jars; OALGO_ASM_DIR names the folder with them.
"""

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

JAVA = r'''
import java.io.InputStream;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class CheckLinks {
    static URLClassLoader jars;
    static final Map<String, ClassNode> CACHE = new HashMap<>();

    static ClassNode shape(String name) throws Exception {
        if (CACHE.containsKey(name)) return CACHE.get(name);
        ClassNode node = null;
        InputStream in = jars.getResourceAsStream(name + ".class");
        if (in == null) in = ClassLoader.getPlatformClassLoader().getResourceAsStream(name + ".class");
        if (in == null) in = Object.class.getResourceAsStream("/" + name + ".class");
        if (in != null) {
            node = new ClassNode();
            new ClassReader(in.readAllBytes()).accept(node, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            in.close();
        }
        CACHE.put(name, node);
        return node;
    }

    /** True when the member exists, or when a parent class is missing and nobody can tell. */
    static boolean exists(String owner, String name, String desc, boolean field) throws Exception {
        Deque<String> open = new ArrayDeque<>(List.of(owner));
        Set<String> done = new HashSet<>();
        boolean unknown = false;
        while (!open.isEmpty()) {
            String next = open.poll();
            if (!done.add(next)) continue;
            ClassNode node = shape(next);
            if (node == null) { unknown = true; continue; }
            if (field) for (FieldNode f : node.fields) { if (f.name.equals(name) && f.desc.equals(desc)) return true; }
            else for (MethodNode m : node.methods) {
                boolean anyType = next.startsWith("java/lang/invoke/") && (m.access & Opcodes.ACC_NATIVE) != 0;
                if (m.name.equals(name) && (anyType || m.desc.equals(desc))) return true;
            }
            if (node.superName != null) open.add(node.superName);
            open.addAll(node.interfaces);
        }
        return unknown;
    }

    static void check(ClassNode c, Set<String> out) throws Exception {
        for (MethodNode m : c.methods) for (AbstractInsnNode n : m.instructions) {
            String owner, name, desc, from = c.name + "." + m.name + " -> ";
            boolean field;
            if (n instanceof FieldInsnNode f) { owner = f.owner; name = f.name; desc = f.desc; field = true; }
            else if (n instanceof MethodInsnNode i) { owner = i.owner; name = i.name; desc = i.desc; field = false; }
            else if (n instanceof TypeInsnNode t) {
                if (!t.desc.startsWith("[") && shape(t.desc) == null) out.add("no class: " + from + t.desc);
                continue;
            } else continue;
            if (owner.startsWith("[")) continue;
            ClassNode target = shape(owner);
            if (target == null) { out.add("no class: " + from + owner); continue; }
            if (!exists(owner, name, desc, field)) out.add((field ? "no field: " : "no method: ") + from + owner + "." + name + " " + desc);
            else if (n instanceof MethodInsnNode i && i.itf != ((target.access & Opcodes.ACC_INTERFACE) != 0))
                out.add("wrong interface flag: " + from + owner + "." + name + desc);
        }
    }

    /** Lets Java verify the class. Other errors are left alone: a missing class, or a final method an access transformer opens. */
    static void verify(String name, ClassLoader loader, Set<String> out) {
        try {
            Class.forName(name.substring(0, name.length() - 6).replace('/', '.'), false, loader).getDeclaredMethods();
        } catch (VerifyError | ClassFormatError e) {
            List<String> lines = String.valueOf(e.getMessage()).lines().map(String::strip).toList();
            int place = lines.indexOf("Location:") + 1;
            out.add("refused: " + name + " -> " + lines.getFirst() + (place > 0 ? " at " + lines.get(place) : ""));
        } catch (Throwable e) {
            // Not something the patch can be blamed for.
        }
    }

    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        for (String line : Files.readAllLines(Path.of(args[0]))) urls.add(Path.of(line).toUri().toURL());
        jars = new URLClassLoader(urls.toArray(new URL[0]), null);
        URLClassLoader loader = new URLClassLoader(jars.getURLs(), ClassLoader.getPlatformClassLoader());
        Set<String> out = new TreeSet<>();
        for (String name : Files.readAllLines(Path.of(args[1]))) {
            try (InputStream in = jars.getResourceAsStream(name)) {
                if (in == null) continue;
                ClassNode node = new ClassNode();
                new ClassReader(in.readAllBytes()).accept(node, ClassReader.SKIP_FRAMES | ClassReader.SKIP_DEBUG);
                check(node, out);
            }
            verify(name, loader, out);
        }
        out.forEach(System.out::println);
    }
}
'''


def tool(name):
    home = os.environ.get("JAVA_HOME")
    return str(Path(home, "bin", name)) if home else (shutil.which(name) or name)


def asm_classpath():
    folder = os.environ.get("OALGO_ASM_DIR")
    roots = [Path(folder)] if folder else [Path.home() / ".gradle" / "caches", Path.home() / ".m2"]
    found = {}
    for root in roots:
        for jar in sorted(root.rglob("asm*-9.*.jar")):
            if "sources" not in jar.name and "javadoc" not in jar.name:
                found[jar.name.rsplit("-", 1)[0]] = str(jar)
    if "asm" not in found or "asm-tree" not in found:
        sys.exit("ASM 9 jars not found. Set OALGO_ASM_DIR to the folder with asm and asm-tree.")
    return os.pathsep.join((found["asm"], found["asm-tree"]))


def scan(archive, classes, nested):
    """Collects the checksums of the classes and writes the jars inside the jar to a folder."""
    for info in archive.infolist():
        name = info.filename
        if name.endswith(".jar"):
            data = archive.read(info)
            path = nested / f"{hashlib.sha256(data).hexdigest()}.jar"
            if not path.exists():
                path.write_bytes(data)
            with zipfile.ZipFile(io.BytesIO(data)) as inner:
                scan(inner, classes, nested)
        elif name.endswith(".class") and not name.startswith("META-INF/"):
            classes[name] = info.CRC


def load(mods, nested):
    nested.mkdir()
    found = {}
    for jar in sorted(mods.glob("*.jar")):
        classes = found.setdefault(jar.name, {})
        with zipfile.ZipFile(jar) as archive:
            scan(archive, classes, nested)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--before", type=Path, required=True, help="folder with the jars before the change")
    parser.add_argument("--after", type=Path, required=True, help="folder with the jars after the change")
    parser.add_argument("--libraries", type=Path, required=True, help="libraries folder of an installed client")
    args = parser.parse_args()
    libraries = [str(jar) for jar in sorted(args.libraries.rglob("*.jar"))]
    if not any("minecraft-client-patched" in jar for jar in libraries):
        sys.exit(f"{args.libraries}: no minecraft-client-patched jar")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "CheckLinks.java").write_text(JAVA, encoding="utf-8")
        classpath = asm_classpath()
        subprocess.run([tool("javac"), "-encoding", "UTF-8", "-cp", classpath, "-d", folder, str(root / "CheckLinks.java")], check=True)
        before, after = load(args.before, root / "before"), load(args.after, root / "after")
        changed = sorted({name for jar, classes in after.items() for name, crc in classes.items() if before.get(jar, {}).get(name) != crc})
        (root / "changed.txt").write_text("\n".join(changed), encoding="utf-8")
        problems = []
        for mods, nested in ((args.before, root / "before"), (args.after, root / "after")):
            jars = libraries + [str(jar.resolve()) for place in (mods, nested) for jar in sorted(place.glob("*.jar"))]
            (root / "jars.txt").write_text("\n".join(jars), encoding="utf-8")
            done = subprocess.run([tool("java"), "-Xmx2G", "-cp", folder + os.pathsep + classpath, "CheckLinks",
                                   str(root / "jars.txt"), str(root / "changed.txt")], capture_output=True, text=True, encoding="utf-8")
            if done.returncode:
                sys.exit(done.stderr)
            problems.append(set(done.stdout.splitlines()))
    new = sorted(problems[1] - problems[0])
    print("\n".join(new + [f"{len(changed)} changed classes, {len(new)} new problems"]))
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
