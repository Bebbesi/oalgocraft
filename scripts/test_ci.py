"""Tests of the CI checkers (scripts/ci_coverage.py) and the Age resolver of the registry snapshot (scripts/ci_registry.py).
Each checker must reject a broken file, or CI would pass on it."""
import contextlib, gzip, io, json, os, shutil, struct, sys, tempfile, unittest, zipfile, zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_log  # noqa: E402
import check_ore_tags  # noqa: E402
import check_quest_content  # noqa: E402
import ci_checks  # noqa: E402
import ci_coverage as cov  # noqa: E402
import ci_generated as gen  # noqa: E402
import ci_registry as reg  # noqa: E402
import check_deps as deps  # noqa: E402
import gen_unify  # noqa: E402
import validate_ages  # noqa: E402


class JarToolsTests(unittest.TestCase):
    """port/tools/jar_tools.py, which most scripts for mod jars use."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "port" / "tools"))
        self.addCleanup(sys.path.pop, 0)
        import jar_tools
        self.tools = jar_tools
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.jar = Path(folder.name) / "mod.jar"
        with zipfile.ZipFile(self.jar, "w") as jar:
            for name in ("META-INF/MANIFEST.MF", "a.class", "b.class"):
                jar.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), name)

    def test_rewrite_replaces_only_the_given_entry(self):
        self.tools.rewrite_jar_atomic(self.jar, {"a.class": b"new"})
        with zipfile.ZipFile(self.jar) as jar:
            self.assertEqual(["META-INF/MANIFEST.MF", "a.class", "b.class"], jar.namelist())
            self.assertEqual([b"new", b"b.class"], [jar.read("a.class"), jar.read("b.class")])
            self.assertEqual((2026, 1, 1, 0, 0, 0), jar.getinfo("a.class").date_time)
        self.tools.verify_zip_integrity(self.jar)
        self.assertEqual([self.jar], list(self.jar.parent.iterdir()))

    def test_atomic_replace_and_hash(self):
        copy = self.jar.with_name("copy.jar")
        copy.write_bytes(b"abc")
        self.tools.atomic_replace(copy, self.jar)
        self.assertFalse(copy.exists())
        self.assertEqual("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
                         self.tools.sha256_file(self.jar))

    def jdk(self, name, version):
        folder = self.jar.parent / name / "bin"
        folder.mkdir(parents=True)
        for tool in ("javac", "java"):
            (folder / (f"{tool}.exe" if os.name == "nt" else tool)).touch(mode=0o755)
        (folder.parent / "release").write_text(f'JAVA_VERSION="{version}"\n', encoding="utf-8")
        return folder

    def test_finds_a_jdk_with_java_25(self):
        old, new = self.jdk("jdk-21", "21.0.10"), self.jdk("jdk-25", "25.0.5")
        with mock.patch.object(self.tools, "_jdk_folders", return_value=[self.jar.parent / "none", old, new]), \
                mock.patch.dict(os.environ, clear=True):
            self.assertEqual(new, self.tools.find_jdk_bin())
            os.environ["JAVAC"] = str(next(old.glob("javac*")))
            self.assertEqual(old, self.tools.find_jdk_bin())
            self.assertEqual(["javac", "java"], [Path(tool).stem for tool in self.tools.find_java_tools()])

    def test_an_old_jdk_is_better_than_none(self):
        old = self.jdk("jdk-21", "21.0.10")
        with mock.patch.dict(os.environ, clear=True):
            with mock.patch.object(self.tools, "_jdk_folders", return_value=[old]):
                self.assertEqual(old, self.tools.find_jdk_bin())
            with mock.patch.object(self.tools, "_jdk_folders", return_value=[]):
                for error in (FileNotFoundError, RuntimeError):
                    self.assertRaises(error, self.tools.find_java_tool, "javac")

    def test_signature_entries(self):
        self.assertTrue(self.tools.is_signature_entry("META-INF/mod.rsa"))
        self.assertFalse(self.tools.is_signature_entry("META-INF/MANIFEST.MF"))
        self.assertFalse(self.tools.is_signature_entry("data/key.rsa"))

    def _asm_folder(self, versions):
        """Make a folder with empty ASM jars, for example {"9.8": ["asm", "asm-tree"]}."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for version, parts in versions.items():
            for part in parts:
                (Path(folder.name) / f"{part}-{version}.jar").touch()
        return Path(folder.name)

    def test_game_classpath_needs_an_installed_game(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"OALGO_GAME_LIBRARIES": folder}):
            (Path(folder) / "gson.jar").touch()
            with self.assertRaises(FileNotFoundError):
                self.tools.find_game_classpath()
            (Path(folder) / "minecraft-client-patched-1.jar").touch()
            self.assertEqual(2, len(self.tools.find_game_classpath().split(os.pathsep)))

    def test_asm_jars_are_all_of_the_newest_version(self):
        folder = self._asm_folder({"9.8": self.tools.ASM_PARTS, "9.11": self.tools.ASM_PARTS, "9.12": ["asm"]})
        (folder / "asm-9.13-sources.jar").touch()
        self.assertEqual([f"{part}-9.11.jar" for part in self.tools.ASM_PARTS],
                         [jar.name for jar in self.tools.find_asm_jars(folder)])

    def test_the_given_asm_folder_wins(self):
        given = self._asm_folder({"9.8": ["asm", "asm-tree"]})
        usual = self._asm_folder({"9.11": self.tools.ASM_PARTS})
        with mock.patch.dict(os.environ, {"ASM_LIB_DIR": str(usual), "OALGO_ASM_CP": "ready.jar"}):
            self.assertEqual({given}, {jar.parent for jar in self.tools.find_asm_jars(given)})
            self.assertNotEqual("ready.jar", self.tools.find_asm_classpath(given))
            self.assertEqual("ready.jar", self.tools.find_asm_classpath())

    def test_no_asm_fails_in_both_ways_scripts_expect(self):
        with mock.patch.object(self.tools, "_asm_folders", return_value=[]):
            for error in (FileNotFoundError, RuntimeError):
                with self.assertRaises(error):
                    self.tools.find_asm_jars()


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def file(self, name, data):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(data, bytes) else "w", **({} if isinstance(data, bytes) else {"encoding": "utf-8"})) as f:
            f.write(data)
        return path

    def ok(self, check, name, data):
        check(self.file(name, data))

    def bad(self, check, name, data):
        with self.assertRaises((cov.Bad, ValueError, SyntaxError, zlib.error, struct.error)):
            check(self.file(name, data))

    def test_json_with_line_comments(self):
        self.ok(cov.check_json, "journeymap.core.config", "// header\n{\"enabled\": \"false\"}\n")
        self.bad(cov.check_json, "broken.config", "// header\n{\"enabled\": }\n")

    def test_json5(self):
        self.ok(cov.check_json5, "a.json5", "// c\n{a: 1, 'b': [0x1F, Infinity,], /* x */ \"c\": {d: null},}")
        self.bad(cov.check_json5, "b.json5", "{a: 1 b: 2}")
        self.bad(cov.check_json5, "c.json5", "{a: undefinedWord}")
        self.bad(cov.check_json5, "d.json5", "{a: [1, 2}")

    def test_snbt(self):
        self.ok(cov.check_snbt, "a.snbt", '# comment\n{\n\tid: "1A"\n\tx: 1.5d\n\tlist: [I; 1, 2]\n\tq: [{a: 1b}]\n}\n')
        self.bad(cov.check_snbt, "b.snbt", "{\n\tid: \"1A\"\n")
        self.bad(cov.check_snbt, "c.snbt", "{ id \"1A\" }")

    def test_toml_template(self):
        self.ok(cov.check_toml, "a.toml", '[[dependencies.${mod_id}]]\nmodId = "x"\n')
        self.bad(cov.check_toml, "b.toml", "a = = 1\n")
        self.bad(cov.check_toml, "bom.toml", b"\xef\xbb\xbfkey = 1\n")

    def test_forge_cfg(self):
        self.ok(cov.check_forge_cfg, "a.cfg", "general {\n    B:x=true\n    S:list <\n        a\n     >\n}\n")
        self.bad(cov.check_forge_cfg, "b.cfg", "general {\n    B:x=true\n")

    def test_png(self):
        def chunk(kind, body):
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(b"\0\0")) + chunk(b"IEND", b""))
        self.ok(cov.check_png, "a.png", png)
        broken = bytearray(png)
        broken[40] ^= 0xFF
        self.bad(cov.check_png, "b.png", bytes(broken))

    def test_nbt(self):
        nbt = b"\x0a\x00\x00\x00"
        self.ok(cov.check_nbt, "a.nbt", gzip.compress(nbt))
        self.ok(cov.check_nbt, "raw.nbt", nbt)
        self.bad(cov.check_nbt, "bad.nbt", b"not nbt at all")
        self.bad(cov.check_nbt, "badgz.nbt", b"\x1f\x8bcorrupt")
        self.bad(cov.check_nbt, "trunc.nbt", gzip.compress(b"\x0a\x00\x05ab"))

    def test_markdown_and_html_links(self):
        self.file("there.md", "x")
        self.ok(cov.check_markdown, "a.md", "[ok](there.md) [web](https://example.com) `[not](a-link.md)`")
        self.bad(cov.check_markdown, "b.md", "[gone](missing.md)")
        self.ok(cov.check_html, "a.html", '<html><body><a href="there.md">x</a><img src="https://x/y.png"></body></html>')
        self.bad(cov.check_html, "b.html", '<html><body><script src="missing.js"></script></body></html>')
        self.bad(cov.check_html, "c.html", "<html><body><div></body></html>")

    def test_python_undefined_name(self):
        self.ok(cov.check_python, "a.py", "import os\nX = 1\ndef f():\n    return os.sep, X, len\n")
        self.bad(cov.check_python, "b.py", "def f():\n    return undefined_thing\n")
        self.bad(cov.check_python, "c.py", "def f(:\n")

    def test_batch_needs_crlf(self):
        self.ok(cov.check_batch, "a.bat", b"@echo off\r\necho hi\r\n")
        self.bad(cov.check_batch, "b.bat", b"@echo off\necho hi\n")

    def test_properties_and_lang(self):
        self.ok(cov.check_properties, "a.properties", "# c\nscreen = \\\n  a b\n")
        self.bad(cov.check_properties, "b.properties", "not_a_pair\n")
        self.ok(cov.check_lang, "a.lang", "// divider\nkey.a=Value \\\n  continued\n")
        self.bad(cov.check_lang, "b.lang", "missing_equals\n")

    def test_glsl(self):
        self.file("sub.glsl", "float f() { return 1.0; }\n")
        self.ok(cov.check_glsl, "ok.fsh",
                '//* inline comment\n/* block */\n#include "sub.glsl"\n#include "/sub.glsl"\n'
                '#ifdef FOO\nvoid main() {}\n#endif\n')
        self.bad(cov.check_glsl, "unclosed_cmt.fsh", "/* unclosed\nvoid main() {}\n")
        self.bad(cov.check_glsl, "stray_endif.fsh", "#endif\nvoid main() {}\n")
        self.bad(cov.check_glsl, "unclosed_if.fsh", "#ifdef FOO\nvoid main() {}\n")
        self.bad(cov.check_glsl, "bad_inc.fsh", '#include "missing.glsl"\nvoid main() {}\n')
        self.bad(cov.check_glsl, "bad_brace.fsh", "void main() {\n")

    def test_every_rule_applies_and_unknown_files_fail(self):
        self.assertIsNone(cov.rule_for("some/file.unknownext")[1])
        self.assertIs(cov.rule_for("kubejs/data/a.json")[1], cov.check_json)
        self.assertIs(cov.rule_for("config/defaultoptions/extra/journeymap/config/6.0/journeymap.core.config")[1], cov.check_json)
        self.assertIsNone(cov.rule_for("config/other/unrelated.config")[1])
        self.assertIs(cov.rule_for("config/voicespells/models/x/final.mdl")[1], cov.check_pinned)
        self.assertIs(cov.rule_for("shaders/dimensions/final.fsh")[1], cov.check_glsl)
        self.assertIs(cov.rule_for("shaders/lang/en_us.lang")[1], cov.check_lang)
        self.assertIs(cov.rule_for("kubejs/data/incendium/function/clocks/main.mcfunction")[1], cov.check_text)

    def test_workflow_expressions_do_not_use_zero_as_a_true_value(self):
        # "cond && 0 || 1" is always 1: 0 is false in a GitHub expression. The scope check then had no origin/main.
        import re
        for path in sorted((Path(__file__).resolve().parent.parent / ".github" / "workflows").glob("*.yml")):
            self.assertNotRegex(path.read_text(encoding="utf-8"), re.compile(r"&&\s*(0|false|'')\s*\|\|"), path.name)

    def test_workflow_rules_match_26_4_mods_and_age_books(self):
        for mod in cov.MODS_26_4_CI:
            for rel in (f"port/mods-src/{mod}/src/main/java/A.java", f"port/mods-src/{mod}/build.gradle"):
                pattern, check = cov.rule_for(rel)
                self.assertTrue(pattern.startswith(f"port/mods-src/{mod}/"), rel)
                check(os.path.join(cov.ROOT, rel))
            wrapper_rel = f"port/mods-src/{mod}/gradle/wrapper/gradle-wrapper.properties"
            pattern, check = cov.rule_for(wrapper_rel)
            self.assertEqual(pattern, wrapper_rel)
            wrapper_path = os.path.join(cov.ROOT, wrapper_rel)
            if os.path.exists(wrapper_path):
                check(wrapper_path)
        for rel in (
            "port/mods-src/fastworkbench/src/main/java/A.java",
            "port/mods-src/oalgocraft-port-compat/src/main/java/A.java",
            "port/tools/playtest-mod/src/main/java/A.java",
            "port/tools/GuiTextAlpha.java",
            "port/docs/create-aeronautics-addons/TEMPLATE_BUILD_26_4.gradle",
            "port/platform/client-harness/build.gradle",
        ):
            pattern, check = cov.rule_for(rel)
            self.assertNotIn(pattern, ("*.java", "*.gradle"), rel)
            self.assertIs(check, cov.check_text, rel)
        self.assertEqual(cov.rule_for("modsrc/oalgocraft-core/src/main/java/A.java")[0], "*.java")
        for rel in (
            "kubejs/assets/oalgocraft/guideme_guides/age_01.json",
            "kubejs/assets/oalgocraft/guides/oalgocraft/age_01/index.md",
            "kubejs/server_scripts/oalgocraft_age_books.js",
        ):
            pattern, check = cov.rule_for(rel)
            self.assertNotIn(pattern, ("*.json", "*.md", "*.js"), rel)
            full = os.path.join(cov.ROOT, rel)
            if os.path.exists(full):
                check(full)


class GeneratedTests(unittest.TestCase):
    def test_find_stale_reports_deleted_untracked_and_renamed(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(
                gen.find_stale([" D docs/gone.md", "?? docs/new.md", "R  old.md -> docs/missing.md"], root=d),
                ["docs/gone.md (deleted)", "docs/new.md (new file, not committed)", "docs/missing.md (deleted)"],
            )


class Dependencies(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
    def missing(self, *args, **tomls):
        """What check_deps.py reports for jars with these neoforge.mods.toml files, and its exit code."""
        for name, toml in tomls.items():
            with zipfile.ZipFile(os.path.join(self.dir, name + ".jar"), "w") as jar:
                jar.writestr("META-INF/neoforge.mods.toml", toml)
        with contextlib.redirect_stdout(io.StringIO()):
            code = deps.main([self.dir, *args])
            return deps.find_missing(self.dir, "SERVER" if args else "CLIENT")[1], code

    def test_missing_dependency_fails_and_names_who_needs_it(self):
        for header in ("[[dependencies.a]]", "[dependencies.a]", "[[dependencies]]"):
            with self.subTest(header):
                found = self.missing(a=f'[[mods]]\nmodId="a"\n{header}\nmodId="lib"\nversionRange="[2,)"\n')
                self.assertEqual(found, ({"lib": ["a [2,)"]}, 1))

    def test_satisfied_dependencies_pass(self):
        a = '[[mods]]\nmodId="a"\n[[dependencies.a]]\nmodId="lib"\n[[dependencies.a]]\nmodId="minecraft"\n'
        self.assertEqual(self.missing(a=a, lib='[[mods]]\nmodId="lib"\n'), ({}, 0))

    def test_optional_and_other_side_are_not_missing(self):
        toml = ('[[mods]]\nmodId="a"\n[[dependencies.a]]\nmodId="x"\ntype="optional"\n'
                '[[dependencies.a]]\nmodId="y"\nside="SERVER"\n')
        self.assertEqual(self.missing(a=toml), ({}, 0))
        self.assertEqual(self.missing("--server", a=toml), ({"y": ["a"]}, 1))

    def test_jar_inside_a_jar_counts_wherever_it_is(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as jar:
            jar.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="lib"\n')
        with zipfile.ZipFile(os.path.join(self.dir, "a.jar"), "w") as jar:
            jar.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="a"\n[[dependencies.a]]\nmodId="lib"\n')
            jar.writestr("META-INF/jarjar/metadata.json", '{"jars": [{"path": "META-INF/jars/lib.jar"}]}')
            jar.writestr("META-INF/jars/lib.jar", inner.getvalue())
        self.assertEqual(self.missing(), ({}, 0))


class StructureTemplates(unittest.TestCase):
    """port/tools/upgrade_structure_templates_26_4.py: which templates it converts, and what it leaves alone."""

    def test_only_old_templates_without_mod_fixes_are_converted(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "port", "tools"))
        import upgrade_structure_templates_26_4 as tool
        old = b"\x03\x00\x0bDataVersion" + struct.pack(">i", 3465)
        new = b"\x03\x00\x0bDataVersion" + struct.pack(">i", tool.TARGET_VERSION)
        with tempfile.TemporaryDirectory() as d:
            jar, converted = Path(d) / "mod.jar", Path(d) / "out"
            with zipfile.ZipFile(jar, "w") as z:
                z.writestr("data/a/structure/old.nbt", gzip.compress(old + b"minecraft:stone"))
                z.writestr("data/a/structures/unversioned.nbt", gzip.compress(b"minecraft:stone"))
                z.writestr("data/a/structure/new.nbt", gzip.compress(new))
                z.writestr("data/a/structure/create.nbt", gzip.compress(old + b"create:shaft"))
                z.writestr("data/a/structure/curios_empty.nbt", gzip.compress(old + tool.EMPTY_CURIOS))
                z.writestr("data/a/structure/curios_item.nbt", gzip.compress(old + b"curios:inventory" + b"minecraft:a"))
                z.writestr("assets/a/structure/old.nbt", gzip.compress(old))
            names, left = tool.find_old_templates(jar)
            self.assertEqual(names, ["data/a/structure/old.nbt", "data/a/structures/unversioned.nbt",
                                     "data/a/structure/curios_empty.nbt"])
            self.assertEqual(left, 2)
            for name in names:
                (converted / name).parent.mkdir(parents=True, exist_ok=True)
                (converted / name).write_bytes(gzip.compress(new))
            tool.rewrite_jar(jar, set(names), converted)
            self.assertEqual(tool.find_old_templates(jar), ([], 2))
            with zipfile.ZipFile(jar) as z:
                self.assertEqual(len(z.namelist()), 7)
                self.assertEqual(gzip.decompress(z.read("data/a/structure/create.nbt")), old + b"create:shaft")


class StructureItems(unittest.TestCase):
    """port/tools/patch_swarm_v23_structure_items_26_4.py: what it converts, and what it leaves byte for byte."""

    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "port", "tools"))
        import patch_swarm_v23_structure_items_26_4 as tool
        self.tool = tool

    def template(self, block_entity, version=5136):
        tool = self.tool
        block = {b"nbt": [tool.COMPOUND, block_entity], b"state": [tool.INT, 0]}
        root = {b"DataVersion": [tool.INT, version], b"blocks": [tool.LIST, [tool.COMPOUND, [block]]]}
        return tool.write_root([tool.COMPOUND, root])

    def item(self, name, amount=1, slot=0, tag=None):
        tool = self.tool
        item = {b"id": [tool.STRING, name], b"Count": [tool.BYTE, amount], b"Slot": [tool.BYTE, slot]}
        if tag is not None:
            item[b"tag"] = [tool.COMPOUND, tag]
        return item

    def convert(self, block_entity):
        nbt, changes = self.tool.convert_template(self.template(block_entity))
        self.assertEqual(self.tool.convert_template(nbt), (nbt, 0))
        return self.tool.Nbt(nbt).root()[1][b"blocks"][1][1][0][b"nbt"][1], changes

    def test_enchanted_book_keeps_its_enchantment(self):
        tool = self.tool
        enchantment = {b"id": [tool.STRING, b"sweeping"], b"lvl": [tool.SHORT, 3]}
        book = self.item(b"minecraft:enchanted_book",
                         tag={b"StoredEnchantments": [tool.LIST, [tool.COMPOUND, [enchantment]]]})
        pile, changes = self.convert({b"id": [tool.STRING, b"supplementaries:book_pile"],
                                      b"Items": [tool.LIST, [tool.COMPOUND, [book]]]})
        converted = pile[b"Items"][1][1][0]
        self.assertEqual(changes, 1)
        self.assertEqual(converted[b"count"], [tool.INT, 1])
        self.assertEqual(converted[b"Slot"], [tool.BYTE, 0])
        self.assertEqual(converted[b"components"][1][b"minecraft:stored_enchantments"][1],
                         {b"minecraft:sweeping_edge": [tool.INT, 3]})
        self.assertNotIn(b"tag", converted)

    def test_inventory_and_fluid_become_stacks(self):
        tool = self.tool
        items = [self.item(b"minecraft:lava_bucket", 1, 2), self.item(b"minecraft:air", 0, 0)]
        vault, _ = self.convert({b"id": [tool.STRING, b"create:item_vault"], b"Inventory": [tool.COMPOUND, {
            b"Items": [tool.LIST, [tool.COMPOUND, items]], b"Size": [tool.INT, 4]}]})
        self.assertEqual(vault[b"Inventory"][1], {b"stacks": [tool.LIST, [tool.COMPOUND, [
            {}, {}, {b"id": [tool.STRING, b"minecraft:lava_bucket"], b"count": [tool.INT, 1]}, {}]]]})
        tank, _ = self.convert({b"id": [tool.STRING, b"create:fluid_tank"], b"TankContent": [tool.COMPOUND, {
            b"FluidName": [tool.STRING, b"minecraft:water"], b"Amount": [tool.INT, 4000]}]})
        self.assertEqual(tank[b"TankContent"][1][b"stacks"][1][1],
                         [{b"id": [tool.STRING, b"minecraft:water"], b"amount": [tool.INT, 4000]}])

    def test_what_the_game_converts_or_the_script_does_not_know_is_left_alone(self):
        tool = self.tool
        items = [tool.LIST, [tool.COMPOUND, [self.item(b"minecraft:bucket", 16)]]]
        potion = [tool.LIST, [tool.COMPOUND, [self.item(b"minecraft:potion", 1, 0, {b"Potion": [tool.STRING, b"x"]})]]]
        for block_entity in ({b"id": [tool.STRING, b"minecraft:chest"], b"Items": items},
                             {b"id": [tool.STRING, b"a:spawner"], b"SpawnData": [tool.COMPOUND, {b"HandItems": items}]},
                             {b"id": [tool.STRING, b"supplementaries:jar"], b"Items": potion}):
            nbt = self.template(block_entity)
            self.assertEqual(tool.convert_template(nbt), (nbt, 0))
        old = self.template({b"id": [tool.STRING, b"supplementaries:book_pile"], b"Items": items}, version=3465)
        self.assertEqual(tool.convert_template(old), (old, 0))


class Resolver(unittest.TestCase):
    def test_resolution_order(self):
        config = {"exempt_items": ["a:book", "a:free_*"], "items": {"a:sword": 3},
                  "patterns": [{"pattern": "a:iron_*", "age": 5}, {"pattern": "a:*", "age": 9}],
                  "tags": {"#c:ingots/tin": 3, "c:ingots/bronze": 4}, "namespaces": {"b": 2}, "fallback_age": 16}
        items = ["minecraft:air", "a:book", "a:free_x", "a:sword", "a:iron_bar", "a:other", "b:tin", "b:bronze_tin",
                 "b:plain", "z:thing"]
        tags = {"b:tin": {"c:ingots/tin"}, "b:bronze_tin": {"c:ingots/bronze", "c:ingots/tin"}}
        got = {k: v[0] for k, v in reg.resolve_ages(config, items, tags).items()}
        self.assertEqual(got, {"minecraft:air": 0, "a:book": 0, "a:free_x": 0, "a:sword": 3, "a:iron_bar": 5,
                               "a:other": 9, "b:tin": 3, "b:bronze_tin": 3, "b:plain": 2, "z:thing": 16})

    def test_pack_refuses_missing_dump_without_wiping_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "snap")
            os.makedirs(snap)
            sentinel = os.path.join(snap, "STAMP")
            with open(sentinel, "w", encoding="utf-8") as fh:
                fh.write("keep\n")
            missing_dump = os.path.join(d, "missing")
            with self.assertRaises(FileNotFoundError):
                reg.pack(dump=missing_dump, snap=snap)
            self.assertTrue(os.path.isfile(sentinel))
            empty_dump = os.path.join(d, "empty")
            os.makedirs(empty_dump)
            with self.assertRaises(FileNotFoundError):
                reg.pack(dump=empty_dump, snap=snap)
            self.assertTrue(os.path.isfile(sentinel))


class JarPatchesTests(unittest.TestCase):
    """port/tools/jar_patches.py, which keeps the list of patches for the mod jars."""

    # A patch script like the real ones: it adds its own name to the "jar".
    SCRIPT = """import sys, pathlib
action, jar = sys.argv[1], pathlib.Path(sys.argv[2])
name = pathlib.Path(__file__).stem
print("output of", action)
if action == "--apply" and name != "patch_broken":
    jar.write_text(jar.read_text() + name + " ")
sys.exit(0 if name in jar.read_text() or action == "--apply" else 1)
"""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "port" / "tools"))
        self.addCleanup(sys.path.pop, 0)
        import jar_patches
        self.tool = jar_patches
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.jar = self.folder / "Mod.jar"
        self.jar.write_text("")
        patcher = mock.patch.object(jar_patches, "TOOLS", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def patch(self, name, jar="Mod.jar"):
        (self.folder / f"{name}.py").write_text(self.SCRIPT)
        return {"script": f"{name}.py", "jars": [jar],
                "check": ["--check", "{mods}/" + jar], "apply": ["--apply", "{mods}/" + jar]}

    def run_quietly(self, patches, apply):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            return self.tool.verify(patches, self.folder, apply), output.getvalue()

    def test_missing_patches_are_applied_once_and_in_order(self):
        patches = [self.patch("patch_b"), self.patch("patch_a")]
        self.assertEqual(2, self.run_quietly(patches, apply=False)[0])
        self.assertEqual("", self.jar.read_text())
        for _ in range(2):
            self.assertEqual(0, self.run_quietly(patches, apply=True)[0])
            self.assertEqual("patch_b patch_a ", self.jar.read_text())

    def test_a_patch_that_fails_stops_the_later_ones(self):
        missing, output = self.run_quietly([self.patch("patch_broken"), self.patch("patch_a")], apply=True)
        self.assertEqual(1, missing)
        for text in ("NOT OK   patch_broken.py", "output of --apply", "output of --check"):
            self.assertIn(text, output)
        self.assertEqual("", self.jar.read_text())

    def test_a_jar_that_is_not_there_counts_as_missing(self):
        self.assertEqual(1, self.run_quietly([self.patch("patch_a", "Other.jar")], apply=False)[0])

    def test_the_list_finds_new_scripts_and_wrong_entries(self):
        good = self.patch("patch_a")
        manifest = {"patches": [good], "old": ["patch_old.py"]}
        scripts = {"patch_a.py", "patch_old.py", "patch_new.py"}
        self.assertEqual(([], ["patch_new.py"]), self.tool.problems(manifest, scripts))
        other_jar = {**good, "check": ["--check", "{mods}/Other.jar"]}
        self.assertEqual(([], ["patch_new.py"]), self.tool.problems({**manifest, "patches": [good, other_jar]}, scripts))
        for patches, old in (([good, good], []), ([good], ["patch_a.py"]), ([good], ["patch_gone.py"]),
                             ([{**good, "jars": []}], []), ([{"script": "patch_a.py"}], []),
                             ([{**good, "script": "patch_gone.py"}], [])):
            with self.subTest(patches=patches, old=old):
                self.assertTrue(self.tool.problems({"patches": patches, "old": old}, scripts)[0])


class ValidatorHardeningTests(unittest.TestCase):
    def test_config_local_common_catches_mismatch_and_missing_local_mirror(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            cfg = root / "config"
            cfg.mkdir()
            (cfg / "create_dragons_plus-common.toml").write_text(
                '[features.recipe]\n"fluid/fragile_fluid_tank" = false\n', encoding="utf-8"
            )
            # Missing -local.toml: warning in non-strict mode, hard error in strict mode.
            errs, warns = ci_checks.check_local_common_configs(d, strict_missing=False)
            self.assertEqual(errs, [])
            self.assertEqual(len(warns), 1)
            self.assertIn("create_dragons_plus-local.toml", warns[0])

            strict_errs, _ = ci_checks.check_local_common_configs(d, strict_missing=True)
            self.assertEqual(len(strict_errs), 1)
            self.assertIn("create_dragons_plus-local.toml", strict_errs[0])

            # Present -local.toml with conflicting value: ALWAYS hard error.
            (cfg / "create_dragons_plus-local.toml").write_text(
                '[features.recipe]\n"fluid/fragile_fluid_tank" = true\n', encoding="utf-8"
            )
            errs2, warns2 = ci_checks.check_local_common_configs(d, strict_missing=False)
            self.assertEqual(len(errs2), 1)
            self.assertIn("disagrees", errs2[0])
            self.assertEqual(warns2, [])

            # Matching -local.toml: 0 errors, 0 warnings.
            (cfg / "create_dragons_plus-local.toml").write_text(
                '[features.recipe]\n"fluid/fragile_fluid_tank" = false\n', encoding="utf-8"
            )
            self.assertEqual(ci_checks.check_local_common_configs(d, strict_missing=True), ([], []))

    def test_ci_checks_strict_catches_unregistered_patch_script(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tools = root / "port" / "tools"
            tools.mkdir(parents=True)
            (root / "port" / "jar-patches.json").write_text('{"patches":[],"old":[]}\n', encoding="utf-8")
            (tools / "patch_unlisted_test.py").write_text("# test\n", encoding="utf-8")

            errs, warns = ci_checks.run_checks(d, strict=False)
            self.assertEqual(errs, [])
            self.assertEqual(len(warns), 1)

            strict_errs, _ = ci_checks.run_checks(d, strict=True)
            self.assertTrue(any("patch_unlisted_test.py" in e for e in strict_errs))

    def test_ci_checks_catches_indented_unreferenced_shader_menu_option(self):
        with tempfile.TemporaryDirectory() as d:
            shaders = Path(d) / "shaders"
            (shaders / "lib").mkdir(parents=True)
            (shaders / "lib" / "settings.glsl").write_text(
                "\n\t#define TRANSLUCENT_ENTITIES\n\t#define ORPHAN_MENU_OPT\n", encoding="utf-8"
            )
            (shaders / "shaders.properties").write_text("screen = ORPHAN_MENU_OPT\n", encoding="utf-8")
            errs, _ = ci_checks.run_checks(d)
            self.assertTrue(any("ORPHAN_MENU_OPT" in e for e in errs), errs)

    def test_check_ore_tags_catches_stone_deepslate_conflicts_and_respects_replace(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mods = root / "mods"
            mods.mkdir()
            jar_path = mods / "Create-Suite-26.4.jar"
            with zipfile.ZipFile(jar_path, "w") as zf:
                zf.writestr(
                    "data/c/tags/block/ores_in_ground/stone.json",
                    '{"values":["creatingspace:nickel_ore","creatingspace:deepslate_nickel_ore"]}',
                )
                zf.writestr(
                    "data/c/tags/block/ores_in_ground/deepslate.json",
                    '{"values":["creatingspace:deepslate_nickel_ore"]}',
                )

            conflicts = check_ore_tags.find_conflicts(mods_dir=mods, kubejs_data_dir=root / "kubejs" / "data")
            self.assertEqual(len(conflicts), 1)
            self.assertIn("creatingspace:deepslate_nickel_ore", conflicts[0])

            # KubeJS override with replace=true resolves the conflict cleanly.
            tag_dir = root / "kubejs" / "data" / "c" / "tags" / "block" / "ores_in_ground"
            tag_dir.mkdir(parents=True)
            (tag_dir / "stone.json").write_text(
                '{"replace":true,"values":["creatingspace:nickel_ore"]}', encoding="utf-8"
            )
            self.assertEqual(check_ore_tags.find_conflicts(mods_dir=mods, kubejs_data_dir=root / "kubejs" / "data"), [])

            # Single-tag naming mismatch (deepslate ore in stone.json alone) is also caught.
            (tag_dir / "stone.json").write_text(
                '{"replace":true,"values":["creatingspace:deepslate_cobalt_ore"]}', encoding="utf-8"
            )
            mismatches = check_ore_tags.find_conflicts(mods_dir=None, kubejs_data_dir=root / "kubejs" / "data")
            self.assertEqual(len(mismatches), 1)
            self.assertIn("deepslate_cobalt_ore", mismatches[0])

            # Known upstream dual-ground ores (not unified by Almost Unified) are allowlisted.
            (tag_dir / "stone.json").write_text(
                '{"replace":true,"values":["forbidden_arcanus:stella_arcanum"]}', encoding="utf-8"
            )
            (tag_dir / "deepslate.json").write_text(
                '{"replace":true,"values":["forbidden_arcanus:stella_arcanum"]}', encoding="utf-8"
            )
            self.assertEqual(check_ore_tags.find_conflicts(mods_dir=None, kubejs_data_dir=root / "kubejs" / "data"), [])

    def test_validate_ages_catches_fallback_rows_unmapped_dims_and_log_regressions(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tsv = root / "item_ages.tsv"
            tsv.write_text(
                "item\tage\tsource\n"
                "minecraft:stone\t1\tnamespace minecraft\n"
                "creatingspace:nickel_ore\t16\tfallback_age\n",
                encoding="utf-8",
            )
            fb_errs = validate_ages.check_item_ages_fallback(tsv)
            self.assertEqual(len(fb_errs), 1)
            self.assertIn("creatingspace=1", fb_errs[0])

            dims_txt = root / "dimensions.txt"
            dims_txt.write_text("minecraft:overworld\ncreatingspace:the_moon\n", encoding="utf-8")
            dim_errs = validate_ages.check_dimensions_coverage({"dimensions": {"minecraft:overworld": 1}}, dims_txt)
            self.assertEqual(len(dim_errs), 1)
            self.assertIn("creatingspace:the_moon", dim_errs[0])

            log = root / "latest.log"
            log.write_text(
                "[Server thread/WARN] [com.oalgocraft.core.OalgoCraft/]: "
                "[oalgocraft] 533 items in 19 namespaces fall back to fallback_age=16: creatingspace=173\n",
                encoding="utf-8",
            )
            log_errs = validate_ages.check_server_log_fallbacks(log)
            self.assertEqual(len(log_errs), 1)
            self.assertIn("533 items", log_errs[0])

    def test_audit_log_surfaces_fallback_age_ore_tags_and_registry_fatals(self):
        lines = [
            "[Server thread/WARN] [com.oalgocraft.core.OalgoCraft/]: [oalgocraft] 533 items in 19 namespaces fall back to fallback_age=16",
            "[Almost Unified/ERROR]: creatingspace:deepslate_nickel_ore is bound to multiple stone variant tags: stone and deepslate",
            "java.lang.IllegalStateException: Unbound values in registry ResourceKey[minecraft:root / minecraft:recipe]: [create_dragons_plus:crafting/fragile_fluid_tank]",
        ]
        groups = audit_log.analyze_lines(lines, {"minecraft", "creatingspace"}, set())
        self.assertIn(("age_fallback", "REVIEW"), groups)
        self.assertIn(("ore_tags", "REVIEW"), groups)
        self.assertIn(("registry", "REVIEW"), groups)

    def test_server_boot_log_regressions(self):
        root = Path(__file__).resolve().parent.parent

        # 1. Sophisticated Storage Controller override must keep original recipe ID so
        # ServerRecipeBook and controller advancement do not fail with unrecognized recipe ERRORs.
        ctrl_script = (root / "kubejs" / "server_scripts" / "oalgocraft_storage_controller_recipe.js").read_text(
            encoding="utf-8"
        )
        self.assertIn(".id('sophisticatedstorage:controller')", ctrl_script)
        self.assertIn("'minecraft:repeater'", ctrl_script)

        # 2. Malum KubeJS schemas must use kubejs:resource_key (RegistryFixedCodec is unavailable in MC 26.4)
        # and spirit_repair.validItems must allow min=0 for regex-only recipes.
        for schema_name in ("soul_binding.json", "spirit_repair.json"):
            raw = (root / "kubejs" / "data" / "malum" / "kubejs" / "recipe_schema" / schema_name).read_text(
                encoding="utf-8"
            )
            self.assertNotIn("kubejs:registry_element", raw)
            self.assertIn("kubejs:resource_key", raw)
        spirit_repair = json.loads(
            (root / "kubejs" / "data" / "malum" / "kubejs" / "recipe_schema" / "spirit_repair.json").read_text(
                encoding="utf-8"
            )
        )
        valid_items = next(k for k in spirit_repair["keys"] if k["name"] == "validItems")
        self.assertEqual(valid_items["type"].get("min"), 0)

        # 3. KubeJS minecraft:shapeless schema must allow optional_ingredient so barrier-disabled recipes
        # do not spam 101 RecipeComponentValue#103 WARNs on boot.
        shapeless = json.loads(
            (root / "kubejs" / "data" / "minecraft" / "kubejs" / "recipe_schema" / "shapeless.json").read_text(
                encoding="utf-8"
            )
        )
        ing = next(k for k in shapeless["keys"] if k["name"] == "ingredients")
        self.assertEqual(ing["type"]["component"], "optional_ingredient")

        # 4. Create PonderLevel server guard and crafting remainder null guard patchers
        # must both be registered in port/jar-patches.json.
        manifest = json.loads((root / "port" / "jar-patches.json").read_text(encoding="utf-8"))
        for script_name in (
            "patch_create_ponderlevel_server_guard_26_4.py",
            "patch_create_crafting_remainder_null_guard_26_4.py",
        ):
            entries = [p for p in manifest.get("patches", []) if p.get("script") == script_name]
            self.assertEqual(len(entries), 1, f"Missing jar-patches entry for {script_name}")
            self.assertEqual(entries[0]["jars"], ["Create-Suite-26.4.jar"])
            self.assertTrue((root / "port" / "tools" / script_name).is_file())

    def test_check_quest_content_validates_italian_fields_and_codex_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ages_json = root / "ages.json"
            ages_json.write_text(
                json.dumps({
                    "fallback_age": 16,
                    "namespaces": {"minecraft": 1, "demo": 10},
                    "items": {"minecraft:stone": 1, "demo:late_gem": 10},
                    "patterns": [],
                    "tags": {},
                    "exempt_items": [],
                }),
                encoding="utf-8",
            )
            resolver = check_quest_content.AgeResolver(ages_json=ages_json, item_ages=root / "missing.tsv")

            # Minimal Index with no external files required.
            idx = object.__new__(check_quest_content.Index)
            idx.contract = {}
            idx.items = {"minecraft:stone", "minecraft:oak_log"}
            idx.kubejs_manifest = set()
            idx.entities = set()
            idx.dimensions = {"minecraft:overworld"}
            idx.biomes = set()
            idx.blocks = set()
            idx.structures = set()
            idx.advancements = set()
            idx.missing_dumps = []

            bad_chapters = {
                1: {
                    "age": 1,
                    "chapter_title": "Age 1: Primitive",
                    "chapter_title_it": "Età 1: Primitiva & Rotto",
                    "chapter_subtitle": "Start",
                    "chapter_subtitle_it": "Inizio & Rotto",
                    "quests": [
                        {
                            "key": "a01_start",
                            "title": "Welcome",
                            "title_it": "   ",
                            "description": ["Line one.", "Line two."],
                            "description_it": ["Linea uno.", ""],
                            "category": "milestone",
                            "mandatory": True,
                            "icon": "minecraft:stone",
                            "depends_on": [],
                            "tasks": [{"type": "checkmark", "title": "Begin", "title_it": "Inizia & Ora"}],
                            "rewards": [{"type": "xp", "amount": 5}],
                        },
                        {
                            "key": "a01_complete",
                            "title": "Done",
                            "title_it": "Fatto",
                            "description": ["All done.", "Move on."],
                            "description_it": ["Fatto tutto.", "Avanti."],
                            "category": "milestone",
                            "mandatory": True,
                            "icon": "minecraft:stone",
                            "depends_on": ["a01_start"],
                            "tasks": [{"type": "item", "item": "minecraft:stone", "count": 1}],
                            "rewards": [{"type": "xp", "amount": 10}],
                        },
                    ],
                }
            }
            errs, _, _ = check_quest_content.validate(bad_chapters, idx, resolver, allow_missing_ages=True)
            joined = "\n".join(errs)
            self.assertIn("chapter_title_it", joined)
            self.assertIn("chapter_subtitle_it", joined)
            self.assertIn("'title_it' must be a non-empty string", joined)
            self.assertIn("'description_it' must be a list of 2-4 non-empty strings", joined)
            self.assertIn("bare '&'", joined)

            # check_codex_sources catches over-age chapter icon, over-age task item, unknown dep, and later-Age dep.
            codex_dir = root / "codex"
            codex_dir.mkdir()
            (codex_dir / "codex_01.json").write_text(
                json.dumps({
                    "age": 1,
                    "chapters": [{
                        "slug": "w_demo_0",
                        "icon": "demo:late_gem",
                        "quests": [
                            {
                                "key": "cx_a01_entry",
                                "icon": "minecraft:stone",
                                "depends_on": ["a01_start"],
                                "tasks": [{"type": "checkmark"}],
                            },
                            {
                                "key": "cx_bad_item",
                                "icon": "minecraft:stone",
                                "depends_on": ["cx_a01_entry", "cx_later_age", "cx_missing"],
                                "tasks": [{"type": "item", "item": "demo:late_gem", "count": 1}],
                            },
                        ],
                    }],
                }),
                encoding="utf-8",
            )
            (codex_dir / "codex_10.json").write_text(
                json.dumps({
                    "age": 10,
                    "chapters": [{
                        "slug": "w_demo_0",
                        "icon": "demo:late_gem",
                        "quests": [{
                            "key": "cx_later_age",
                            "icon": "demo:late_gem",
                            "depends_on": ["a10_start"],
                            "tasks": [{"type": "item", "item": "demo:late_gem", "count": 1}],
                        }],
                    }],
                }),
                encoding="utf-8",
            )
            cerrs = check_quest_content.check_codex_sources(resolver, codex_dir=codex_dir)
            cjoined = "\n".join(cerrs)
            self.assertIn("chapter icon 'demo:late_gem'", cjoined)
            self.assertIn("task item 'demo:late_gem'", cjoined)
            self.assertIn("unknown codex key 'cx_missing'", cjoined)
            self.assertIn("later-Age codex quest cx_later_age", cjoined)

    def test_ci_coverage_committed_hashes_and_workflow_cache(self):
        import hashlib
        sample = ["ci/pinned.sha256", ".github/workflows/ci.yml"]
        batched = cov.committed_hashes(sample)
        self.assertEqual(set(batched), set(sample))
        for rel in sample:
            self.assertEqual(batched[rel], hashlib.sha256(cov.committed_bytes(rel)).hexdigest())
        wf1 = cov._workflow_text()
        wf2 = cov._workflow_text()
        self.assertIs(wf1, wf2)

    def test_audit_log_reads_nested_jarjar_metadata_and_loaded_flag(self):
        with tempfile.TemporaryDirectory() as d:
            mods_dir = Path(d) / "mods"
            mods_dir.mkdir()
            inner_buf = io.BytesIO()
            with zipfile.ZipFile(inner_buf, "w") as izf:
                izf.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="inner_mod"\n')
            outer = mods_dir / "Suite.jar"
            with zipfile.ZipFile(outer, "w") as ozf:
                ozf.writestr("META-INF/neoforge.mods.toml", '[[mods]]\nmodId="outer_mod"\n')
                ozf.writestr(
                    "META-INF/jarjar/metadata.json",
                    json.dumps({"jars": [{"path": "META-INF/jarjar/inner-1.0.jar"}]}),
                )
                ozf.writestr("META-INF/jarjar/inner-1.0.jar", inner_buf.getvalue())

            ids = audit_log.loaded_mod_ids(str(mods_dir))
            self.assertIn("outer_mod", ids)
            self.assertIn("inner_mod", ids)

            log_path = Path(d) / "latest.log"
            log_path.write_text(
                "[Server/ERROR]: Parsing error loading recipe custom_mod:test: "
                "Unknown registry key in ResourceKey[minecraft:root / minecraft:item]: absent_mod:foo\n",
                encoding="utf-8",
            )
            loaded_txt = Path(d) / "loaded.txt"
            loaded_txt.write_text("custom_mod\n", encoding="utf-8")
            buf = io.StringIO()
            with mock.patch.object(sys, "argv", ["audit_log.py", str(log_path), "--loaded", str(loaded_txt)]), \
                    contextlib.redirect_stdout(buf):
                audit_log.main()
            self.assertIn("custom_mod", buf.getvalue())

    def test_gen_unify_load_strips_hash_from_ages_json_tags(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            reg_dir = root / "_build" / "registry"
            reg_dir.mkdir(parents=True)
            (reg_dir / "item_ages.tsv").write_text("item\tage\nmod:ingot\t16\n", encoding="utf-8")
            (reg_dir / "item_tags.tsv").write_text("item\ttags\nmod:ingot\tc:ingots/tin\n", encoding="utf-8")
            ages_dir = root / "config" / "oalgocraft"
            ages_dir.mkdir(parents=True)
            (ages_dir / "ages.json").write_text(
                json.dumps({"tags": {"#c:ingots/tin": 3}, "items": {}, "exempt_items": []}),
                encoding="utf-8",
            )
            with mock.patch.object(gen_unify, "ROOT", root):
                ages, _ = gen_unify.load(reg_dir)
            self.assertEqual(ages["mod:ingot"], 3)

    def test_k30_compat_and_unification_regressions(self):
        root = Path(__file__).resolve().parent.parent
        compat = (root / "kubejs" / "server_scripts" / "k30_compat.js").read_text(encoding="utf-8")
        # Dev exploit recipes removed
        self.assertIn("event.remove({ id: 'polyeng:test_diamonds' })", compat)
        self.assertIn("event.remove({ id: 'polyeng:test_emeralds' })", compat)
        # Re-authored collision fixes preserve original recipe IDs
        self.assertIn(".id('jdte:basic_fluid_receiver')", compat)
        self.assertIn(".id('securitycraft:reinforced_deepslate_tiles')", compat)
        self.assertIn(".id('create_ae2recipes:cutting/cable_anchor')", compat)
        # K30 unified items present in both unify_recipes.js and unify_loot.js
        ur = (root / "kubejs" / "server_scripts" / "unify_recipes.js").read_text(encoding="utf-8")
        ul = (root / "kubejs" / "server_scripts" / "unify_loot.js").read_text(encoding="utf-8")
        for item_id in (
            "appgen:copper_dust", "appgen:gold_dust", "appgen:netherite_dust",
            "mekmm:raw_silver", "mekmm:ingot_silver", "mekmm:nugget_silver",
            "mekmm:block_silver", "mekmm:block_raw_silver", "mekmm:dust_silver",
            "justdirethings:charcoal",
        ):
            self.assertIn(f"'{item_id}'", ur)
            self.assertIn(f"'{item_id}'", ul)

    def test_v1053_compat_and_unification_regressions(self):
        root = Path(__file__).resolve().parent.parent
        compat = (root / "kubejs" / "server_scripts" / "v1053_compat.js").read_text(encoding="utf-8")
        # Cocoa cooking collision resolved while preserving original NuclearCraft recipe IDs
        # and explicit MC 26.4 cookingtime fields (KubeJS smelting/smoking/campfireCooking shorthands omit cookingtime)
        self.assertIn(".id('nuclearcraftneohaul:roasted_cocoa_beans_smelting')", compat)
        self.assertIn(".id('nuclearcraftneohaul:roasted_cocoa_beans_smoking')", compat)
        self.assertIn(".id('nuclearcraftneohaul:roasted_cocoa_beans_campfire')", compat)
        self.assertIn("type: 'minecraft:smelting'", compat)
        self.assertIn("type: 'minecraft:smoking'", compat)
        self.assertIn("type: 'minecraft:campfire_cooking'", compat)
        self.assertIn("cookingtime: 200", compat)
        self.assertIn("cookingtime: 100", compat)
        self.assertIn("cookingtime: 300", compat)
        self.assertNotIn("event.smelting(", compat)
        self.assertNotIn("event.smoking(", compat)
        self.assertNotIn("event.campfireCooking(", compat)
        # Custom NuclearCraft recipes re-authored to use #c:* tags (preventing unification softlocks)
        for rid in (
            "nuclearcraftneohaul:manufactory/graphite_dust",
            "nuclearcraftneohaul:fluid_infuser/tin_oxide_ingot",
            "nuclearcraftneohaul:fluid_enricher/fluorite_water_from_water",
            "nuclearcraftneohaul:pressurizer/fluorite_gem",
            "nuclearcraftneohaul:melter/molten_coal_from_coal",
            "nuclearcraftneohaul:melter/molten_obsidian_from_dust",
            "nuclearcraftneohaul:decay_hastener/lead_from_thorium",
            "nuclearcraftneohaul:fission_irradiator/tbp_dust",
            "nuclearcraftneohaul:decay_generator/fertile_isotope_uranium_block",
            "nuclearcraftneohaul:decay_generator/lead_from_thorium",
        ):
            self.assertIn(f".id('{rid}')", compat)
        # Fertile isotope blocks untagged from plain storage_blocks
        self.assertIn("'nuclearcraftneohaul:fertile_isotope_uranium_block'", compat)
        self.assertIn("'nuclearcraftneohaul:fertile_isotope_plutonium_block'", compat)
        self.assertIn("'nuclearcraftneohaul:fertile_isotope_neptunium_block'", compat)
        # CelesTech wrench tagged for cross-mod interop
        self.assertIn("event.add('c:tools/wrench', 'celestech:wrench')", compat)
        self.assertIn("event.add('c:wrenches', 'celestech:wrench')", compat)

        # Unification scripts cover all gen_unify targets and IGNORED_ITEMS with zero drift
        ur = (root / "kubejs" / "server_scripts" / "unify_recipes.js").read_text(encoding="utf-8")
        ul = (root / "kubejs" / "server_scripts" / "unify_loot.js").read_text(encoding="utf-8")
        for ignored in gen_unify.IGNORED_ITEMS:
            self.assertIn(f"'{ignored}'", ur)
            self.assertIn(f"'{ignored}'", ul)
        ages, tags = gen_unify.load(root / "ci" / "registry")
        targets = gen_unify.pick_targets(ages, tags)
        for tag, (canonical, members, _) in targets.items():
            self.assertIn(f"'{tag}'", ur)
            self.assertIn(f"'{canonical}'", ur)
            for m in members:
                self.assertIn(f"'{m}'", ur)
                if m != canonical:
                    self.assertIn(f"'{m}': '{canonical}'", ul)

        # Website generator covers NuclearCraft dimension and v1.0.53 sides
        import gen_website  # noqa: E402
        self.assertIn("nuclearcraftneohaul:nuclear_wasteland", gen_website.DIMENSION_NAMES)
        self.assertEqual(gen_website.SIDE_OVERRIDES.get("nuclearcraftneohaul"), "both")
        self.assertEqual(gen_website.SIDE_OVERRIDES.get("celestech"), "both")


if __name__ == "__main__":
    unittest.main()
