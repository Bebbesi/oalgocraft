"""Tests of the CI checkers (scripts/ci_coverage.py) and the Age resolver of the registry snapshot (scripts/ci_registry.py).
Each checker must reject a broken file, or CI would pass on it."""
import contextlib, gzip, io, os, shutil, struct, sys, tempfile, unittest, zipfile, zlib
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ci_coverage as cov  # noqa: E402
import ci_registry as reg  # noqa: E402
import check_deps as deps  # noqa: E402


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

    def test_signature_entries(self):
        self.assertTrue(self.tools.is_signature_entry("META-INF/mod.rsa"))
        self.assertFalse(self.tools.is_signature_entry("META-INF/MANIFEST.MF"))
        self.assertFalse(self.tools.is_signature_entry("data/key.rsa"))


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


class Dependencies(Files):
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


if __name__ == "__main__":
    unittest.main()
