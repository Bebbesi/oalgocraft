"""Unit tests for OalgoCraft testing/helper scripts (stdlib only, no live server or client required)."""
from __future__ import annotations

import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import au_client_measure  # noqa: E402
import audit_server_world  # noqa: E402
import bench_client  # noqa: E402
import bench_server_perf  # noqa: E402
import feature_test  # noqa: E402
import keybinds  # noqa: E402
import package  # noqa: E402
import profile_server  # noqa: E402
import progression_test  # noqa: E402
import rcon  # noqa: E402
import server_loader  # noqa: E402


class KeybindTests(unittest.TestCase):
    """The shipped layout, and the promise that players who changed a key keep all of theirs."""

    @classmethod
    def setUpClass(cls):
        cls.new = keybinds.layout()
        cls.released = json.loads(keybinds.RELEASED.read_text(encoding="utf-8"))

    def options(self, release: int) -> dict:
        """The keys of a player who installed this release and never changed one."""
        return {name: entry["pack"][release] or entry["mod"][0] for name, entry in self.released["keys"].items()
                if entry["pack"][release] or entry["mod"]}

    @staticmethod
    def text(binds: dict) -> str:
        return "version:5136\r\n" + "".join(f"key_{n}:{v}\r\n" for n, v in binds.items()) + "fov:0.5\r\n"

    def test_layout_follows_the_rules(self):
        self.assertEqual(keybinds.check_layout(), [])

    def test_check_finds_conflicts_and_blocked_keys(self):
        k = keybinds.PREFIX
        base = {"key.puffish_skills.open": k + "k"}
        self.assertEqual(keybinds.problems(base), [])
        for name, value in (("key.fbxskins.open", "k"), ("key.jeg.melee", "k"), ("key.sfm.command_palette", "k:CONTROL")):
            self.assertEqual(len(keybinds.problems({**base, name: k + value})), 1, name)

    def test_untouched_players_of_every_release_get_the_new_layout(self):
        for release, tag in enumerate(self.released["releases"]):
            with self.subTest(tag):
                old = self.text(self.options(release))
                new = keybinds.migrate(old, self.new, self.released)
                binds = keybinds.parse(new)
                self.assertEqual({n: binds[n] for n in self.new if n in binds}, {n: v for n, v in self.new.items() if n in binds})
                self.assertTrue(new.startswith("version:5136\r\n") and new.endswith("fov:0.5\r\n"))
                self.assertEqual(new.count("\r\n"), old.count("\r\n"))

    def test_one_changed_key_keeps_the_whole_file(self):
        last = len(self.released["releases"]) - 1
        old = self.options(last)
        for name in old:
            text = self.text({**old, name: keybinds.PREFIX + "f13"})
            self.assertEqual(keybinds.migrate(text, self.new, self.released), text, name)

    def test_going_back_to_the_mods_own_default_counts_as_a_change(self):
        old = self.options(len(self.released["releases"]) - 1)
        old["key.nourished.openDietScreen"] = keybinds.PREFIX + "n"
        self.assertEqual(keybinds.migrate(self.text(old), self.new, self.released), self.text(old))


class RconTests(unittest.TestCase):
    def _serve_once(self, handler):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def run():
            with srv:
                conn, _ = srv.accept()
                with conn:
                    handler(conn)

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return port, t

    @staticmethod
    def _send_pkt(conn, rid, typ, body=b""):
        payload = struct.pack("<ii", rid, typ) + body + b"\x00\x00"
        conn.sendall(struct.pack("<i", len(payload)) + payload)

    @staticmethod
    def _recv_pkt(conn):
        def read(n):
            buf = b""
            while len(buf) < n:
                chunk = conn.recv(n - len(buf))
                if not chunk:
                    raise ConnectionError("closed")
                buf += chunk
            return buf

        size = struct.unpack("<i", read(4))[0]
        return read(size)

    def test_rejects_short_packet_and_closes_socket_on_auth_failure(self):
        def auth_fail(conn):
            self._recv_pkt(conn)
            self._send_pkt(conn, -1, 2)

        port, t = self._serve_once(auth_fail)
        with mock.patch.object(rcon, "props", return_value={"rcon.port": str(port), "rcon.password": "pw"}):
            with self.assertRaises(SystemExit):
                rcon.Rcon()
        t.join(timeout=5)

        def short_reply(conn):
            self._recv_pkt(conn)
            conn.sendall(struct.pack("<i", 4) + b"1234")

        port2, t2 = self._serve_once(short_reply)
        with mock.patch.object(rcon, "props", return_value={"rcon.port": str(port2), "rcon.password": "pw"}):
            with self.assertRaises(ConnectionError):
                rcon.Rcon()
        t2.join(timeout=5)

    def test_context_manager_sends_command_and_closes(self):
        def ok_server(conn):
            self._recv_pkt(conn)
            self._send_pkt(conn, 1, 2)
            req = self._recv_pkt(conn)
            rid, _typ = struct.unpack("<ii", req[:8])
            self._send_pkt(conn, rid, 0, b"pong")

        port, t = self._serve_once(ok_server)
        with mock.patch.object(rcon, "props", return_value={"rcon.port": str(port), "rcon.password": "pw"}):
            with rcon.Rcon() as client:
                self.assertEqual(client.cmd("ping"), "pong")
            self.assertEqual(client.sock.fileno(), -1)
        t.join(timeout=5)


class ProfileTests(unittest.TestCase):
    def test_parse_jfr_number_handles_en_us_and_eu_locales(self):
        self.assertEqual(profile_server.parse_jfr_number("1,234.5"), 1234.5)
        self.assertEqual(profile_server.parse_jfr_number("1.234,5"), 1234.5)
        self.assertEqual(profile_server.parse_jfr_number("1,234"), 1234.0)
        self.assertEqual(profile_server.parse_jfr_number("12,3"), 12.3)
        self.assertEqual(profile_server.parse_jfr_number("1.234", is_count=True), 1234.0)
        self.assertEqual(profile_server.parse_jfr_number("1,234", is_count=True), 1234.0)


class BenchmarkHelperTests(unittest.TestCase):
    def test_bench_client_heap_mb_parses_g1_and_zgc(self):
        g1 = "garbage-first heap   total 4194304K, used 1048576K [0x0, 0x1)"
        zgc = "ZHeap           used 1536M, capacity 4096M, max capacity 8192M"
        for out, expected in ((g1, {"committed": 4096, "used": 1024}), (zgc, {"committed": 4096, "used": 1536})):
            res = mock.Mock(stdout=out)
            with mock.patch.object(subprocess, "run", return_value=res):
                self.assertEqual(bench_client.heap_mb(1234), expected)

    def test_au_client_gc_summary_midnight_wrap(self):
        game_log = (
            "[27Dec2026 23:59:00.000] [main/INFO] start\n"
            "[27Dec2026 23:59:50.000] [Render thread/INFO] Starting JEI took 1 seconds\n"
            "[28Dec2026 00:00:30.000] [Render thread/INFO] [bench] teleport 1\n"
        )
        with tempfile.TemporaryDirectory() as d:
            gc_log = Path(d) / "gc.log"
            gc_log.write_text(
                "[40.000s] GC(1) Pause Full (Allocation Failure) 5000M->4000M(8192M) 100.0ms\n"
                "[70.000s] GC(2) Pause Full (Allocation Failure) 6000M->4500M(8192M) 120.0ms\n",
                encoding="utf-8",
            )
            summary = au_client_measure.gc_summary(str(gc_log), game_log)
            self.assertEqual(summary["gc_full_until_jei"], 1)
            self.assertEqual(summary["gc_full_jei_to_last_teleport_60s"], 1)

    def test_au_client_measure_restores_au_jars_when_rambench_missing(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mods = root / "mods"
            mods.mkdir()
            jar = mods / "almostunified-test.jar"
            jar.write_bytes(b"jar")
            hold = root / "_build" / "au_off"
            game = root / "_client" / "game"
            (game / "saves").mkdir(parents=True)
            with mock.patch.object(au_client_measure, "ROOT", str(root)), \
                    mock.patch.object(au_client_measure, "HOLD", str(hold)), \
                    mock.patch.object(au_client_measure, "GAME", str(game)), \
                    mock.patch.object(sys, "argv", ["au_client_measure.py", "lbl", "--without-au"]):
                with self.assertRaises(FileNotFoundError):
                    au_client_measure.main()
            self.assertTrue(jar.is_file(), "almostunified jar must be restored on failure")

    def test_feature_test_is_online_exact_name(self):
        fake = mock.Mock()
        fake.cmd.return_value = "There are 1 of a max of 20 players online: Dev2, Alice"
        self.assertFalse(feature_test.is_online(fake, "Dev"))
        self.assertTrue(feature_test.is_online(fake, "Dev2"))
        self.assertTrue(feature_test.is_online(fake, "Alice"))

    def test_server_loader_manual_entry_with_sha1_only(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "cache"
            pack_mods = Path(d) / "mods"
            entry = {"filename": "manual.jar", "url": "https://example.invalid", "manual": True, "sha1": "0" * 40}
            with mock.patch.object(server_loader, "CACHE", cache), mock.patch.object(server_loader, "PACK_MODS", pack_mods):
                with self.assertRaisesRegex(RuntimeError, r"sha1 0000000000000000"):
                    server_loader.fetch_jar(entry)

    def test_server_loader_sync_pack_files_prunes_deleted_and_backs_up_modified(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            target = Path(d) / "srv"
            (root / "config" / "sub").mkdir(parents=True)
            (root / "config" / "keep.toml").write_text("a = 1\n", encoding="utf-8")
            (root / "config" / "sub" / "old.toml").write_text("old = true\n", encoding="utf-8")
            target.mkdir()
            (target / "config").mkdir()
            (target / "config" / "owner_custom.toml").write_text("mine = 1\n", encoding="utf-8")

            state: dict = {"mods": {}, "files": {}}
            with mock.patch.object(server_loader, "ROOT", root):
                server_loader.sync_pack_files(target, state)
                self.assertTrue((target / "config" / "sub" / "old.toml").is_file())

                # Admin edits old.toml, then pack deletes config/sub/old.toml.
                (target / "config" / "sub" / "old.toml").write_text("old = edited\n", encoding="utf-8")
                (root / "config" / "sub" / "old.toml").unlink()
                server_loader.sync_pack_files(target, state)

            self.assertFalse((target / "config" / "sub" / "old.toml").exists())
            self.assertFalse((target / "config" / "sub").exists())
            self.assertTrue((target / "config" / "owner_custom.toml").is_file())
            self.assertNotIn("config/sub/old.toml", state["files"])
            backups = list((target / ".oalgocraft-loader-backup").rglob("old.toml"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "old = edited\n")

    def test_server_loader_sync_mods_clears_readonly_and_retains_locked_stale_jar(self):
        import stat
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "srv"
            mods = target / "mods"
            mods.mkdir(parents=True)
            core = Path(d) / "oalgocraft-core-1.0.0.jar"
            core.write_bytes(b"core")
            stale_ro = mods / "StaleReadOnly.jar"
            stale_ro.write_bytes(b"old")
            os.chmod(stale_ro, stat.S_IREAD)
            state = {"mods": {"StaleReadOnly.jar": {"size": 3, "mtime": 0}}, "files": {}}
            server_loader.sync_mods(target, {"mods": []}, core, state, workers=1)
            self.assertFalse(stale_ro.exists())
            self.assertNotIn("StaleReadOnly.jar", state["mods"])

    def test_server_loader_client_only_filtering_and_warnings(self):
        import io
        from contextlib import redirect_stdout
        # Exact 18 split (17 fused) excluded R2 client-only JARs (12/11 v1.0.72 + 6 v1.0.73) plus CrashAssistant must be rejected regardless of server_side tag.
        excluded = [
            "AmbientSounds-Suite-26.4.jar",
            "ClientQoL-Suite-26.4.jar",
            "BEB-neoforge-26.4-7.0.0.jar",
            "createjeicompat-1.0.3-mc26.4.jar",
            "ETF-EMF-Suite-26.4.jar",
            "FancyMenu-Suite-26.4.jar",
            "Gnetum-4.8.0+26.4.1-neoforge.jar",
            "InventoryProfilesNext-neoforge-26.4-2.3.9.jar",
            "InventoryProfilesNext-Suite-26.4.jar",
            "Ixeris-4.7.1+26.4-neoforge.jar",
            "Sodium-Suite-26.4.jar",
            "TR7ZW-Suite-26.4.jar",
            "iris-neoforge-1.12.5+mc26.4.1.jar",
            "libIPN-neoforge-26.4-6.10.0.jar",
            "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
            "oalgocraft-client-1.0.0-mc26.4.jar",
            "oalgoneuraltex-1.0.0-mc26.4.jar",
            "rrls-5.3.0+mc26.4-oalgo.jar",
            "rsls-neoforge-1.5.0.jar",
            "sodium_leaf_culling-2.0.0+26.4-neoforge.jar",
            "sodium_options_api-2.0.0+26.4-neoforge.jar",
            "CrashAssistant-neoforge-26.4-1.11.15.jar",
        ]
        for name in excluded:
            self.assertTrue(server_loader.is_client_only_jar(name), name)
            self.assertFalse(server_loader.is_server_mod({"filename": name, "server_side": "required"}), name)
            self.assertTrue(server_loader.is_client_only_jar(name.upper()), name.upper())

        # Legitimate dual-sided / server-only mods must NEVER be filtered out.
        kept = [
            "_oalgomind-1.0.0-mc26.4.jar",
            "fbxskins-1.3.0.jar",
            "gpucraft-2.0.6.jar",
            "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
            "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar",
            "DistantHorizons-Suite-26.4.jar",
            "journeymap-neoforge-26.4-6.0.12.jar",
            "CustomPlayerModels-26.4-0.6.28c.jar",
            "Create-Suite-26.4.jar",
            "JustDireThings-Suite-26.4.jar",
            "Oritech-Suite-26.4.jar",
            "ProductiveBees-Suite-26.4.jar",
            "SecurityCraft-26.4.jar",
            "TaCZ-Suite-26.4.jar",
            "QoL-Bundle-26.4.jar",
            "Iceberg-Suite-26.4.jar",
            "SkyAesthetics-Suite-26.4.jar",
            "asynclogger-2.2.3+26.3-neoforge.jar",
            "cerulean-2.0.0+26.4-neoforge.jar",
            "chunkactivitytracker-2.0.0+26.4-neoforge.jar",
            "configurable-3.5.4+26.4.1-neoforge.jar",
            "does_it_tick-2.0.0+26.4-neoforge.jar",
            "fastitemframes-v26.4.0-mc26.4-oalgo.jar",
            "fastpaintings-26.4-1.4.1-neoforge.jar",
            "kreno-neoforge-26.4-26.3.2.jar",
            "modernfix-neoforge-5.29.1+mc26.4.1.jar",
            "neruina-3.3.5+26.4-neoforge.jar",
            "papi-neoforge-26.4-1.4.2.jar",
            "springlotus-neoforge-26.4-1.2.2.jar",
        ]
        for name in kept:
            self.assertFalse(server_loader.is_client_only_jar(name), name)
            self.assertTrue(server_loader.is_server_mod({"filename": name, "server_side": "required"}), name)

        # Explicit metadata tags override filename defaults.
        self.assertFalse(server_loader.is_server_mod({"filename": "SomeMod.jar", "server_side": "unsupported"}))
        self.assertFalse(server_loader.is_server_mod({"filename": "SomeMod.jar", "side": "CLIENT"}))
        self.assertFalse(server_loader.is_server_mod({"filename": "SomeMod.jar", "environment": "client"}))

        # sync_mods removes previously installed jars that become client-only and warns on all extra client jars
        # plus advisory client-facing suites.
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "srv"
            mods = target / "mods"
            mods.mkdir(parents=True)
            core = Path(d) / "oalgocraft-core-1.0.0.jar"
            core.write_bytes(b"core")
            old_client = mods / "Sodium-Suite-26.4.jar"
            old_client.write_bytes(b"old")
            extra_client = mods / "iris-neoforge-1.12.5+mc26.4.1.jar"
            extra_client.write_bytes(b"iris")
            extra_adv = mods / "SkyAesthetics-Suite-26.4.jar"
            extra_adv.write_bytes(b"sky")
            state = {"mods": {"Sodium-Suite-26.4.jar": {"size": 3, "mtime": 0}}, "files": {}}
            lock = {"mods": [{"filename": "Sodium-Suite-26.4.jar", "server_side": "required", "sha1": "0" * 40}]}
            buf = io.StringIO()
            with redirect_stdout(buf):
                server_loader.sync_mods(target, lock, core, state, workers=1)
            out = buf.getvalue()
            self.assertFalse(old_client.exists())
            self.assertNotIn("Sodium-Suite-26.4.jar", state["mods"])
            self.assertTrue(extra_client.exists())  # user-added extra jar is warned, never silently deleted
            self.assertIn("WARNING client-only jar(s)", out)
            self.assertIn("iris-neoforge-1.12.5+mc26.4.1.jar", out)
            self.assertIn("SkyAesthetics-Suite-26.4.jar", out)

    def test_server_loader_rejects_path_traversal_and_bad_urls(self):
        for bad in ("", "../evil.jar", "sub/mod.jar", "sub\\mod.jar", "notajar.zip", "mod.jar/"):
            with self.assertRaises(ValueError, msg=bad):
                server_loader.validate_safe_filename(bad)
        self.assertEqual(server_loader.validate_safe_filename("Create-Suite-26.4.jar"), "Create-Suite-26.4.jar")

        with self.assertRaises(RuntimeError):
            server_loader._validate_url("file:///etc/passwd")
        with self.assertRaises(RuntimeError):
            server_loader._validate_url("not-a-url")

        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            target = Path(d) / "srv"
            outside = Path(d) / "outside.txt"
            outside.write_text("precious\n", encoding="utf-8")
            (root / "config").mkdir(parents=True)
            target.mkdir()
            state = {"mods": {"../outside.jar": {"size": 1, "mtime": 0}}, "files": {"../outside.txt": "0" * 40}}
            core = Path(d) / "oalgocraft-core-1.0.0.jar"
            core.write_bytes(b"core")
            with mock.patch.object(server_loader, "ROOT", root):
                server_loader.sync_mods(target, {"mods": []}, core, state, workers=1)
                server_loader.sync_pack_files(target, state)
            self.assertTrue(outside.is_file(), "state traversal must never delete outside server dir")
            self.assertNotIn("../outside.jar", state["mods"])
            self.assertNotIn("../outside.txt", state["files"])

    def test_server_loader_link_or_copy_replaces_readonly_dst(self):
        import stat
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "src.jar"
            dst = Path(d) / "dst.jar"
            src.write_bytes(b"new-content")
            dst.write_bytes(b"old-readonly")
            os.chmod(dst, stat.S_IREAD)
            server_loader.link_or_copy(src, dst)
            self.assertEqual(dst.read_bytes(), b"new-content")

    def test_server_loader_rejects_conflicting_duplicate_lock_entries(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "srv"
            core = Path(d) / "oalgocraft-core-1.0.0.jar"
            core.write_bytes(b"core")
            lock = {
                "mods": [
                    {"filename": "Dup.jar", "sha1": "a" * 40},
                    {"filename": "Dup.jar", "sha1": "b" * 40},
                ]
            }
            with self.assertRaises(SystemExit):
                server_loader.sync_mods(target, lock, core, {"mods": {}, "files": {}}, workers=1)

    def test_server_loader_rejects_non_positive_heap_args(self):
        for flag, val in (("--xms", "0"), ("--xmx", "-4")):
            res = subprocess.run(
                [sys.executable, str(SCRIPTS / "server_loader.py"), flag, val, "--no-start"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("must be at least 1 GB", res.stderr)

    def test_package_build_modpack_zip_excludes_jars_runtime_state_and_pycache(self):
        import hashlib
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            (root / "config" / "spark" / "tmp").mkdir(parents=True)
            (root / "config" / "pack.toml").write_text("ok = true\n", encoding="utf-8")
            (root / "config" / "spark" / "tmp" / "ignored.bin").write_bytes(b"x")
            (root / "scripts" / "__pycache__").mkdir(parents=True)
            (root / "scripts" / "tool.py").write_text("print(1)\n", encoding="utf-8")
            (root / "scripts" / "__pycache__" / "tool.cpython-314.pyc").write_bytes(b"pyc")
            (root / "README.md").write_text("# OalgoCraft\n", encoding="utf-8")
            outdir = Path(d) / "out"

            zip_path, count, digest = package.build_modpack_zip(outdir, root=root)
            self.assertEqual(count, 3)
            self.assertEqual(digest, hashlib.sha256(zip_path.read_bytes()).hexdigest())
            self.assertEqual((outdir / "SHA256.txt").read_text(encoding="utf-8").strip(), f"{digest}  modpack.zip")
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
                self.assertIn("config/pack.toml", names)
                self.assertIn("scripts/tool.py", names)
                self.assertIn("README.md", names)
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") or "spark/tmp" in n for n in names))

    def test_package_is_server_jar_shares_client_only_filtering_with_server_loader(self):
        self.assertIs(package.CLIENT_ONLY_PREFIXES, server_loader.CLIENT_ONLY_PREFIXES)
        for jar in (
            "AmbientSounds-Suite-26.4.jar",
            "ClientQoL-Suite-26.4.jar",
            "BEB-neoforge-26.4-7.0.0.jar",
            "createjeicompat-1.0.3-mc26.4.jar",
            "ETF-EMF-Suite-26.4.jar",
            "FancyMenu-Suite-26.4.jar",
            "Gnetum-4.8.0+26.4.1-neoforge.jar",
            "InventoryProfilesNext-neoforge-26.4-2.3.9.jar",
            "InventoryProfilesNext-Suite-26.4.jar",
            "Ixeris-4.7.1+26.4-neoforge.jar",
            "Sodium-Suite-26.4.jar",
            "TR7ZW-Suite-26.4.jar",
            "iris-neoforge-1.12.5+mc26.4.1.jar",
            "libIPN-neoforge-26.4-6.10.0.jar",
            "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
            "oalgocraft-client-1.0.0-mc26.4.jar",
            "oalgoneuraltex-1.0.0-mc26.4.jar",
            "rrls-5.3.0+mc26.4-oalgo.jar",
            "rsls-neoforge-1.5.0.jar",
            "sodium_leaf_culling-2.0.0+26.4-neoforge.jar",
            "sodium_options_api-2.0.0+26.4-neoforge.jar",
            "CrashAssistant-neoforge-26.4-1.11.15.jar",
        ):
            self.assertFalse(package.is_server_jar(jar), jar)
        self.assertTrue(package.is_server_jar("Create-Suite-26.4.jar"))
        self.assertTrue(package.is_server_jar("DistantHorizons-Suite-26.4.jar"))
        self.assertTrue(package.is_server_jar("_oalgomind-1.0.0-mc26.4.jar"))
        for shared in (
            "asynclogger-2.2.3+26.3-neoforge.jar",
            "cerulean-2.0.0+26.4-neoforge.jar",
            "chunkactivitytracker-2.0.0+26.4-neoforge.jar",
            "configurable-3.5.4+26.4.1-neoforge.jar",
            "does_it_tick-2.0.0+26.4-neoforge.jar",
            "fastitemframes-v26.4.0-mc26.4-oalgo.jar",
            "fastpaintings-26.4-1.4.1-neoforge.jar",
            "kreno-neoforge-26.4-26.3.2.jar",
            "modernfix-neoforge-5.29.1+mc26.4.1.jar",
            "neruina-3.3.5+26.4-neoforge.jar",
            "papi-neoforge-26.4-1.4.2.jar",
            "springlotus-neoforge-26.4-1.2.2.jar",
        ):
            self.assertTrue(package.is_server_jar(shared), shared)
        self.assertFalse(
            package.is_server_jar("CustomClientOnly.jar", {"CustomClientOnly.jar": {"server_side": "unsupported"}})
        )

    def test_progression_test_chapter_id_from_text_supports_json5_and_snbt(self):
        self.assertEqual(
            progression_test.chapter_id_from_text('{\n\t"id": "0123456789ABCDEF",\n\t"quests": []\n}\n'),
            "0123456789ABCDEF",
        )
        self.assertEqual(
            progression_test.chapter_id_from_text('{\n\tid: "FEDCBA9876543210"\n\tquests: []\n}\n'),
            "FEDCBA9876543210",
        )
        with self.assertRaises(ValueError):
            progression_test.chapter_id_from_text("{}")
        ch1 = SCRIPTS.parent / "config" / "ftbquests" / "quests" / "chapters" / "01_primitive.json5"
        if ch1.is_file():
            cid = progression_test.chapter_id_from_text(ch1.read_text(encoding="utf-8"))
            self.assertEqual(len(cid), 16)

    def test_portable_default_server_and_world_paths(self):
        if not os.environ.get("OALGO_WORLD_DIR"):
            self.assertEqual(
                audit_server_world.DEFAULT_WORLD,
                Path.home() / "Documents" / "OalgoCraft Server" / "world",
            )
        if not os.environ.get("OALGO_BENCH_SERVER_DIR"):
            self.assertEqual(bench_server_perf.DEFAULT_SERVER_DIR, bench_server_perf.ROOT / "_server")


class BootLockTests(unittest.TestCase):
    def test_boot_lock_creates_build_dir_and_preserves_other_owners_lock(self):
        with tempfile.TemporaryDirectory() as d:
            scripts_dir = Path(d) / "scripts"
            scripts_dir.mkdir()
            shutil.copy2(SCRIPTS / "boot_lock.py", scripts_dir / "boot_lock.py")
            lock_path = Path(d) / "_build" / "mcboot.lock"
            code = f"open({str(lock_path)!r}, 'w').write('other pid=999 t=1')"
            res = subprocess.run(
                [sys.executable, str(scripts_dir / "boot_lock.py"), "--owner", "self", "--", sys.executable, "-c", code],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(lock_path.is_file())
            self.assertEqual(lock_path.read_text(encoding="utf-8"), "other pid=999 t=1")


class CliAndPowerShellTests(unittest.TestCase):
    def test_bench_server_rejects_two_part_profile_spec(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / "bench_server.py"), "--profiles", "g1:4"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("invalid profile spec", res.stderr)

    def test_team_test_requires_valid_args(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / "team_test.py")],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("usage:", res.stderr)

    @unittest.skipUnless(os.name == "nt", "PowerShell test runs on Windows")
    def test_toggle_radiante_preserves_active_jar_when_replacement_missing(self):
        ps1 = SCRIPTS / "toggle_radiante_rtx.ps1"
        with tempfile.TemporaryDirectory() as d:
            mods = Path(d) / "mods"
            mods.mkdir()
            iris = mods / "iris-neoforge-1.0.jar"
            iris.write_bytes(b"iris")
            r1 = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Mode", "radiante", "-ModsDir", str(mods)],
                capture_output=True, text=True, timeout=15,
            )
            self.assertNotEqual(r1.returncode, 0)
            self.assertTrue(iris.is_file(), "Iris must remain active when Radiante JAR is missing")

            # Also verify explicit nonexistent -RadianteJar fails even when an old backup exists.
            bak = mods / "_disabled_shaders"
            bak.mkdir(exist_ok=True)
            (bak / "radiante-old.jar").write_bytes(b"old")
            r2 = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1),
                 "-Mode", "radiante", "-ModsDir", str(mods), "-RadianteJar", str(mods / "missing.jar")],
                capture_output=True, text=True, timeout=15,
            )
            self.assertNotEqual(r2.returncode, 0)
            self.assertTrue(iris.is_file(), "Iris must remain active when explicit -RadianteJar does not exist")

            # And verify -Mode iris preserves Radiante when no Iris backup exists.
            iris.unlink()
            (bak / "radiante-old.jar").unlink()
            rad = mods / "radiante-1.0.jar"
            rad.write_bytes(b"rad")
            r3 = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Mode", "iris", "-ModsDir", str(mods)],
                capture_output=True, text=True, timeout=15,
            )
            self.assertNotEqual(r3.returncode, 0)
            self.assertTrue(rad.is_file(), "Radiante must remain active when no Iris JAR exists")

    def test_kairavk_excluded_from_packaging_and_purged_by_server_loader(self):
        import zipfile
        self.assertTrue(package.is_deprecated_mod_jar("kaira-fractal-vulkan-26.4-1.0.0.jar"))
        self.assertTrue(package.is_deprecated_mod_jar("KairaVK-1.0.0.jar"))
        self.assertFalse(package.is_deprecated_mod_jar("_oalgomind-1.0.0-mc26.4.jar"))
        self.assertFalse(package.is_deprecated_mod_jar("iris-neoforge-1.12.5+mc26.4.1.jar"))
        self.assertFalse(package.is_server_jar("kaira-fractal-vulkan-26.4-1.0.0.jar"))
        self.assertFalse(server_loader.is_server_mod({"filename": "kaira-fractal-vulkan-26.4-1.0.0.jar", "server_side": "required"}))

        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "repo"
            (root / "config" / "oalgomind" / "schematics").mkdir(parents=True)
            (root / "config" / "pack.toml").write_text("ok = true\n", encoding="utf-8")
            (root / "config" / "kaira_vk_pipeline_cache.kfnx4").write_bytes(b"kvk-cache")
            (root / "config" / "oalgomind" / "schematics" / "kaira_dream_bedroom_7x9.json").write_text("{}", encoding="utf-8")
            outdir = Path(d) / "out"
            zip_path, _count, _digest = package.build_modpack_zip(outdir, root=root)
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
                self.assertIn("config/pack.toml", names)
                self.assertIn("config/oalgomind/schematics/kaira_dream_bedroom_7x9.json", names)
                self.assertNotIn("config/kaira_vk_pipeline_cache.kfnx4", names)

            srv = Path(d) / "srv"
            (srv / "mods").mkdir(parents=True)
            (srv / "config" / "oalgomind" / "schematics").mkdir(parents=True)
            (srv / "config" / "kairavk").mkdir(parents=True)
            (srv / "local" / "crash_assistant" / "mod_data_cache_v5").mkdir(parents=True)

            kvk_jar = srv / "mods" / "kaira-fractal-vulkan-26.4-1.0.0.jar"
            kvk_dis = srv / "mods" / "kairavk-1.0.0.jar.disabled"
            keep_jar = srv / "mods" / "Create-Suite-26.4.jar"
            kvk_cache = srv / "config" / "kaira_vk_pipeline_cache.kfnx4"
            kvk_dir_cfg = srv / "config" / "kairavk" / "options.toml"
            keep_oalgomind = srv / "config" / "oalgomind" / "schematics" / "kaira_dream_bedroom_7x9.json"
            kvk_crash = srv / "local" / "crash_assistant" / "mod_data_cache_v5" / "kaira-fractal-vulkan-26.4-1.0.0.jar.mod_data.json"
            keep_crash = srv / "local" / "crash_assistant" / "mod_data_cache_v5" / "Create-Suite-26.4.jar.mod_data.json"

            for p in (kvk_jar, kvk_dis, keep_jar, kvk_cache, kvk_dir_cfg, keep_oalgomind, kvk_crash, keep_crash):
                p.write_bytes(b"data")

            state = {"mods": {"kaira-fractal-vulkan-26.4-1.0.0.jar": {"size": 4, "mtime": 0}}, "files": {}}
            with mock.patch.object(server_loader, "ROOT", root):
                server_loader.sync_pack_files(srv, state)

            self.assertFalse(kvk_jar.exists())
            self.assertFalse(kvk_dis.exists())
            self.assertFalse(kvk_cache.exists())
            self.assertFalse((srv / "config" / "kairavk").exists())
            self.assertFalse(kvk_crash.exists())
            self.assertNotIn("kaira-fractal-vulkan-26.4-1.0.0.jar", state["mods"])
            self.assertTrue(keep_jar.exists())
            self.assertTrue(keep_oalgomind.exists())
            self.assertTrue(keep_crash.exists())


if __name__ == "__main__":
    unittest.main()
