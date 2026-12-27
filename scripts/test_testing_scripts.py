"""Unit tests for OalgoCraft testing/helper scripts (stdlib only, no live server or client required)."""
from __future__ import annotations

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
import bench_client  # noqa: E402
import feature_test  # noqa: E402
import package  # noqa: E402
import profile_server  # noqa: E402
import rcon  # noqa: E402
import server_loader  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
