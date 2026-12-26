"""Unit tests for scripts/jvm_flags.py and managed user_jvm_args.txt refresh."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jvm_flags  # noqa: E402
import server_loader  # noqa: E402


def _parse_int(flags, prefix):
    matches = [f for f in flags if f.startswith(prefix)]
    assert len(matches) == 1, f"expected 1 {prefix}, got {matches}"
    return int(matches[0][len(prefix):])


class JvmFlagsTests(unittest.TestCase):
    def test_server_g1_avoids_remark_shrink_vs_ihop_thrash(self):
        flags = jvm_flags.server_args("g1", 2, 12, major=25)
        max_free = _parse_int(flags, "-XX:MaxHeapFreeRatio=")
        min_free = _parse_int(flags, "-XX:MinHeapFreeRatio=")
        ihop = _parse_int(flags, "-XX:InitiatingHeapOccupancyPercent=")
        self.assertEqual(min_free, 30)
        self.assertEqual(max_free, 80)
        self.assertLess(min_free, max_free)
        self.assertLess(100 - max_free, ihop)
        self.assertIn("-XX:+G1UseAdaptiveIHOP", flags)
        self.assertIn("-XX:ReservedCodeCacheSize=768m", flags)
        self.assertIn("-XX:MetaspaceSize=768m", flags)
        self.assertIn("-XX:AOTMode=off", flags)
        self.assertNotIn("-XX:+UseCompactObjectHeaders", flags)
        self.assertIn("-XX:MaxDirectMemorySize=2G", flags)
        self.assertIn("-Dio.netty.allocator.maxOrder=9", flags)
        self.assertIn("-Dio.netty.allocator.numDirectArenas=4", flags)
        self.assertIn("-Dio.netty.allocator.useCacheForAllThreads=false", flags)
        self.assertIn("-Dio.netty.transport.noNative=true", flags)
        self.assertIn("-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M", flags)

    def test_server_default_xms_is_6g_clamped_to_xmx(self):
        default_flags = jvm_flags.server_args(major=25)
        self.assertIn("-Xms6G", default_flags)
        self.assertIn("-Xmx8G", default_flags)
        small_flags = jvm_flags.server_args(xmx_gb=4, major=25)
        self.assertIn("-Xms4G", small_flags)
        self.assertIn("-Xmx4G", small_flags)

    def test_client_g1_avoids_remark_shrink_vs_ihop_thrash(self):
        flags = jvm_flags.client_args(major=25)
        min_free = _parse_int(flags, "-XX:MinHeapFreeRatio=")
        max_free = _parse_int(flags, "-XX:MaxHeapFreeRatio=")
        ihop = _parse_int(flags, "-XX:InitiatingHeapOccupancyPercent=")
        self.assertEqual(min_free, 30)
        self.assertEqual(max_free, 80)
        self.assertLess(100 - max_free, ihop)
        self.assertIn("-XX:+G1UseAdaptiveIHOP", flags)
        self.assertIn("-XX:ReservedCodeCacheSize=768m", flags)
        self.assertIn("-XX:MetaspaceSize=768m", flags)
        self.assertIn("-XX:AOTMode=off", flags)
        self.assertNotIn("-XX:+UseCompactObjectHeaders", flags)
        self.assertIn("-XX:MaxDirectMemorySize=4G", flags)
        self.assertIn("-Dio.netty.allocator.numDirectArenas=2", flags)
        self.assertIn("-Dio.netty.allocator.useCacheForAllThreads=false", flags)
        self.assertIn("-Dio.netty.transport.noNative=true", flags)

    def test_java_21_omits_aot_mode_off(self):
        self.assertNotIn("-XX:AOTMode=off", jvm_flags.server_args("g1", 2, 8, major=21))
        self.assertNotIn("-XX:AOTMode=off", jvm_flags.client_args(major=21))

    def test_defaults_follow_platform_java_major(self):
        import json
        platform = json.loads((Path(__file__).resolve().parent / "platform.json").read_text(encoding="utf-8"))
        self.assertEqual(jvm_flags.DEFAULT_JAVA_MAJOR, int(platform["java"]))
        self.assertIn("-XX:AOTMode=off", jvm_flags.server_args("g1", 2, 8))
        self.assertIn("-XX:AOTMode=off", jvm_flags.client_args())

    def test_server_loader_refreshes_outdated_managed_jvm_args_preserving_heap(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            jvm = target / "user_jvm_args.txt"
            jvm.write_text(
                server_loader.JVM_HEADER + "\n-Xms4G\n-Xmx12G\n-XX:MaxHeapFreeRatio=30\n",
                encoding="utf-8",
            )
            server_loader.write_server_files(target, None, None, major=25)
            updated = jvm.read_text(encoding="utf-8")
            self.assertIn("-Xms4G\n", updated)
            self.assertIn("-Xmx12G\n", updated)
            self.assertIn("-XX:MinHeapFreeRatio=30\n", updated)
            self.assertIn("-XX:MaxHeapFreeRatio=80\n", updated)
            self.assertIn("-XX:MetaspaceSize=768m\n", updated)
            self.assertIn("-XX:ReservedCodeCacheSize=768m\n", updated)
            self.assertIn("-Dio.netty.transport.noNative=true\n", updated)
            self.assertIn("-XX:AOTMode=off\n", updated)

    def test_server_loader_new_file_defaults_to_6g_xms(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            server_loader.write_server_files(target, None, None, major=25)
            created = (target / "user_jvm_args.txt").read_text(encoding="utf-8")
            self.assertIn("-Xms6G\n", created)
            self.assertIn("-Xmx8G\n", created)
            self.assertIn("-XX:MinHeapFreeRatio=30\n", created)
            self.assertIn("-XX:MaxHeapFreeRatio=80\n", created)
            self.assertIn("-Dio.netty.transport.noNative=true\n", created)

    def test_server_loader_never_overwrites_custom_jvm_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            jvm = target / "user_jvm_args.txt"
            custom = "# custom owner config\n-Xms2G\n-Xmx10G\n"
            jvm.write_text(custom, encoding="utf-8")
            server_loader.write_server_files(target, None, None, major=25)
            self.assertEqual(jvm.read_text(encoding="utf-8"), custom)


if __name__ == "__main__":
    unittest.main()
