"""Unit tests for scripts/jvm_flags.py and managed user_jvm_args.txt refresh."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jvm_flags  # noqa: E402
import server_loader  # noqa: E402


def _parse_int(flags, prefix):
    matches = [f for f in flags if f.startswith(prefix)]
    if len(matches) != 1:
        raise AssertionError(f"expected 1 {prefix}, got {matches}")
    return int(matches[0][len(prefix):])


def _find_java25():
    candidates = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(str(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")))
    adoptium_root = Path(r"C:\Program Files\Eclipse Adoptium")
    if adoptium_root.is_dir():
        candidates.extend(str(p) for p in sorted(adoptium_root.glob("jdk-25*/bin/java.exe"), reverse=True))
    which_java = shutil.which("java")
    if which_java:
        candidates.append(which_java)
    seen = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isfile(cand) and jvm_flags.java_major(cand) >= 25:
            return cand
    return None


class JvmFlagsTests(unittest.TestCase):
    def test_server_default_is_jdk25_generational_zgc_8g_12g(self):
        flags = jvm_flags.server_args(major=25)
        self.assertIn("-Xms8G", flags)
        self.assertIn("-Xmx12G", flags)
        self.assertIn("-XX:+UseZGC", flags)
        self.assertNotIn("-XX:+ZGenerational", flags)
        self.assertFalse(any(f.startswith("-XX:SoftMaxHeapSize=") for f in flags))
        self.assertIn("-XX:ZAllocationSpikeTolerance=5", flags)
        self.assertIn("-XX:+AlwaysPreTouch", flags)
        self.assertIn("-XX:+ExplicitGCInvokesConcurrent", flags)
        self.assertNotIn("-XX:+DisableExplicitGC", flags)
        self.assertIn("-XX:+PerfDisableSharedMem", flags)
        self.assertIn("-XX:+UseStringDeduplication", flags)
        self.assertIn("-XX:+UseCompactObjectHeaders", flags)
        self.assertIn("-XX:ZUncommitDelay=300", flags)
        self.assertIn("-XX:SoftRefLRUPolicyMSPerMB=10", flags)
        self.assertIn("-XX:ReservedCodeCacheSize=768m", flags)
        self.assertIn("-XX:NonNMethodCodeHeapSize=16m", flags)
        self.assertIn("-XX:MetaspaceSize=768m", flags)
        self.assertIn("-XX:MaxDirectMemorySize=1536m", flags)
        self.assertIn("-Dio.netty.allocator.type=pooled", flags)
        self.assertIn("-Dio.netty.allocator.maxOrder=8", flags)
        self.assertIn("-Dio.netty.allocator.numDirectArenas=4", flags)
        self.assertIn("-Dio.netty.allocator.smallCacheSize=64", flags)
        self.assertIn("-Dio.netty.allocator.normalCacheSize=32", flags)
        self.assertIn("-Dio.netty.allocator.maxCachedBufferCapacity=16384", flags)
        self.assertIn("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", flags)
        self.assertIn("-Dio.netty.recycler.maxCapacityPerThread=512", flags)
        self.assertIn("-Dio.netty.allocator.useCacheForAllThreads=false", flags)
        self.assertIn("-Dio.netty.transport.noNative=true", flags)
        self.assertIn("-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M", flags)
        self.assertIn("-Dneoforge.readTimeout=300", flags)
        self.assertIn("-XX:AOTMode=off", flags)
        self.assertIn("--enable-native-access=ALL-UNNAMED", flags)
        self.assertIn("--sun-misc-unsafe-memory-access=allow", flags)
        self.assertFalse(any(f.startswith("-XX:G1PeriodicGCInterval=") for f in flags))

    def test_server_zgc_heap_clamping_and_softmax_scaling(self):
        small_flags = jvm_flags.server_args("zgc", xmx_gb=4, major=25)
        self.assertIn("-Xms4G", small_flags)
        self.assertIn("-Xmx4G", small_flags)
        self.assertFalse(any(f.startswith("-XX:SoftMaxHeapSize=") for f in small_flags))

        mid_flags = jvm_flags.server_args("zgc", xms_gb=6, xmx_gb=8, major=25)
        self.assertIn("-Xms6G", mid_flags)
        self.assertIn("-Xmx8G", mid_flags)
        self.assertFalse(any(f.startswith("-XX:SoftMaxHeapSize=") for f in mid_flags))

        large_flags = jvm_flags.server_args("zgc", xms_gb=12, xmx_gb=16, major=25)
        self.assertIn("-Xms12G", large_flags)
        self.assertIn("-Xmx16G", large_flags)
        self.assertIn("-XX:SoftMaxHeapSize=14G", large_flags)

        fixed_flags = jvm_flags.server_args("zgc", xms_gb=16, xmx_gb=16, major=25)
        self.assertIn("-Xms16G", fixed_flags)
        self.assertIn("-Xmx16G", fixed_flags)
        self.assertFalse(any(f.startswith("-XX:SoftMaxHeapSize=") for f in fixed_flags))

        zgc21 = jvm_flags.server_args("zgc", 8, 12, major=21)
        self.assertIn("-XX:+ZGenerational", zgc21)
        self.assertNotIn("-XX:+UseCompactObjectHeaders", zgc21)
        self.assertNotIn("-XX:AOTMode=off", zgc21)
        self.assertNotIn("--sun-misc-unsafe-memory-access=allow", zgc21)

    def test_server_g1_and_g1fixed_eliminate_periodic_gc_and_shrink_trap(self):
        for profile, xms, xmx, exp_xms in (("g1", 10, 10, "-Xms10G"), ("g1fixed", 4, 10, "-Xms10G")):
            flags = jvm_flags.server_args(profile, xms, xmx, major=25)
            self.assertIn(exp_xms, flags)
            self.assertIn("-Xmx10G", flags)
            self.assertIn("-XX:+UseG1GC", flags)
            self.assertIn("-XX:+ExplicitGCInvokesConcurrent", flags)
            self.assertNotIn("-XX:+DisableExplicitGC", flags)
            self.assertIn("-XX:+AlwaysPreTouch", flags)
            self.assertEqual(_parse_int(flags, "-XX:InitiatingHeapOccupancyPercent="), 25)
            self.assertIn("-XX:+G1UseAdaptiveIHOP", flags)
            self.assertEqual(_parse_int(flags, "-XX:MaxTenuringThreshold="), 1)
            self.assertEqual(_parse_int(flags, "-XX:G1NewSizePercent="), 30)
            self.assertEqual(_parse_int(flags, "-XX:G1ReservePercent="), 15)
            self.assertEqual(_parse_int(flags, "-XX:SurvivorRatio="), 32)
            self.assertFalse(any(f.startswith("-XX:G1PeriodicGCInterval=") for f in flags))
            self.assertFalse(any(f.startswith("-XX:MinHeapFreeRatio=") for f in flags))
            self.assertFalse(any(f.startswith("-XX:MaxHeapFreeRatio=") for f in flags))
            self.assertIn("-XX:ReservedCodeCacheSize=768m", flags)
            self.assertIn("-XX:NonNMethodCodeHeapSize=16m", flags)
            self.assertIn("-XX:MetaspaceSize=768m", flags)
            self.assertIn("-XX:AOTMode=off", flags)
            self.assertIn("--enable-native-access=ALL-UNNAMED", flags)
            self.assertIn("--sun-misc-unsafe-memory-access=allow", flags)
            self.assertNotIn("-XX:+UseCompactObjectHeaders", flags)
            self.assertIn("-XX:MaxDirectMemorySize=1536m", flags)
            self.assertIn("-Dio.netty.allocator.type=pooled", flags)
            self.assertIn("-Dio.netty.allocator.maxOrder=8", flags)
            self.assertIn("-Dio.netty.allocator.numDirectArenas=4", flags)
            self.assertIn("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", flags)
            self.assertIn("-Dio.netty.recycler.maxCapacityPerThread=512", flags)
            self.assertIn("-Dio.netty.allocator.useCacheForAllThreads=false", flags)
            self.assertIn("-Dio.netty.transport.noNative=true", flags)
            self.assertIn("-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M", flags)

    def test_client_g1_avoids_remark_shrink_vs_ihop_thrash(self):
        flags = jvm_flags.client_args(major=25)
        min_free = _parse_int(flags, "-XX:MinHeapFreeRatio=")
        max_free = _parse_int(flags, "-XX:MaxHeapFreeRatio=")
        ihop = _parse_int(flags, "-XX:InitiatingHeapOccupancyPercent=")
        new_size = _parse_int(flags, "-XX:G1NewSizePercent=")
        self.assertEqual(min_free, 25)
        self.assertEqual(max_free, 70)
        self.assertEqual(new_size, 15)
        self.assertLess(100 - max_free, ihop)
        self.assertIn("-XX:+G1UseAdaptiveIHOP", flags)
        self.assertIn("-XX:G1HeapRegionSize=8M", flags)
        self.assertIn("-XX:+ExplicitGCInvokesConcurrent", flags)
        self.assertNotIn("-XX:+DisableExplicitGC", flags)
        self.assertNotIn("-XX:+AlwaysPreTouch", flags)
        self.assertIn("-XX:ReservedCodeCacheSize=768m", flags)
        self.assertIn("-XX:NonNMethodCodeHeapSize=16m", flags)
        self.assertIn("-XX:MetaspaceSize=1024m", flags)
        self.assertIn("-XX:AOTMode=off", flags)
        self.assertIn("--enable-native-access=ALL-UNNAMED", flags)
        self.assertIn("--sun-misc-unsafe-memory-access=allow", flags)
        self.assertNotIn("-XX:+UseCompactObjectHeaders", flags)
        self.assertIn("-XX:MaxDirectMemorySize=2G", flags)
        self.assertIn("-Dio.netty.allocator.type=pooled", flags)
        self.assertIn("-Dio.netty.allocator.maxOrder=8", flags)
        self.assertIn("-Dio.netty.allocator.numDirectArenas=2", flags)
        self.assertIn("-Dio.netty.allocator.smallCacheSize=64", flags)
        self.assertIn("-Dio.netty.allocator.normalCacheSize=32", flags)
        self.assertIn("-Dio.netty.allocator.maxCachedBufferCapacity=16384", flags)
        self.assertIn("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", flags)
        self.assertIn("-Dio.netty.recycler.maxCapacityPerThread=512", flags)
        self.assertIn("-Dio.netty.allocator.useCacheForAllThreads=false", flags)
        self.assertIn("-Dio.netty.transport.noNative=true", flags)
        self.assertIn("-XX:MaxDirectMemorySize=1280m", jvm_flags.client_args(major=25, total_ram_gb=12))
        self.assertIn("-XX:MaxDirectMemorySize=1536m", jvm_flags.client_args(major=25, total_ram_gb=16))
        self.assertIn("-XX:MaxDirectMemorySize=2G", jvm_flags.client_args(major=25, total_ram_gb=24))
        self.assertIn("-XX:MaxDirectMemorySize=4G", jvm_flags.client_args(major=25, total_ram_gb=32))
        self.assertIn("-XX:MaxDirectMemorySize=4G", jvm_flags.client_args(major=25, total_ram_gb=64))
        self.assertIn("-XX:MaxDirectMemorySize=1G", jvm_flags.server_args("zgc", 6, 8, major=25))
        self.assertIn("-XX:MaxDirectMemorySize=2G", jvm_flags.server_args("zgc", 12, 16, major=25))

    def test_java_21_omits_aot_mode_off(self):
        self.assertNotIn("-XX:AOTMode=off", jvm_flags.server_args("g1", 8, 8, major=21))
        self.assertNotIn("-XX:AOTMode=off", jvm_flags.server_args("zgc", 8, 12, major=21))
        self.assertNotIn("-XX:AOTMode=off", jvm_flags.client_args(major=21))

    def test_defaults_follow_platform_java_major(self):
        platform = json.loads((Path(__file__).resolve().parent / "platform.json").read_text(encoding="utf-8"))
        self.assertEqual(jvm_flags.DEFAULT_JAVA_MAJOR, int(platform["java"]))
        self.assertIn("-XX:AOTMode=off", jvm_flags.server_args("zgc", 8, 12))
        self.assertIn("-XX:AOTMode=off", jvm_flags.server_args("g1", 10, 10))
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
            self.assertIn("-XX:+UseZGC\n", updated)
            self.assertNotIn("-XX:SoftMaxHeapSize=", updated)
            self.assertIn("-XX:ZAllocationSpikeTolerance=5\n", updated)
            self.assertIn("-XX:+AlwaysPreTouch\n", updated)
            self.assertIn("-XX:MetaspaceSize=768m\n", updated)
            self.assertIn("-XX:ReservedCodeCacheSize=768m\n", updated)
            self.assertIn("-XX:NonNMethodCodeHeapSize=16m\n", updated)
            self.assertIn("-Dio.netty.transport.noNative=true\n", updated)
            self.assertIn("-XX:AOTMode=off\n", updated)
            self.assertIn("--enable-native-access=ALL-UNNAMED\n", updated)
            self.assertIn("--sun-misc-unsafe-memory-access=allow\n", updated)
            self.assertNotIn("-XX:G1PeriodicGCInterval=", updated)

    def test_server_loader_new_file_defaults_to_zgc_and_tuned_server_properties(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            server_loader.write_server_files(target, None, None, major=25)
            created = (target / "user_jvm_args.txt").read_text(encoding="utf-8")
            self.assertIn("-Xms8G\n", created)
            self.assertIn("-Xmx12G\n", created)
            self.assertIn("-XX:+UseZGC\n", created)
            self.assertNotIn("-XX:SoftMaxHeapSize=", created)
            self.assertIn("-XX:ZAllocationSpikeTolerance=5\n", created)
            self.assertIn("-XX:+AlwaysPreTouch\n", created)
            self.assertIn("-Dio.netty.transport.noNative=true\n", created)
            self.assertIn("--sun-misc-unsafe-memory-access=allow\n", created)

            props = (target / "server.properties").read_text(encoding="utf-8")
            self.assertIn("view-distance=12\n", props)
            self.assertIn("simulation-distance=8\n", props)
            self.assertIn("region-file-compression=lz4\n", props)
            self.assertIn("sync-chunk-writes=false\n", props)

    def test_server_loader_never_overwrites_custom_jvm_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            jvm = target / "user_jvm_args.txt"
            custom = "# custom owner config\n-Xms2G\n-Xmx10G\n"
            jvm.write_text(custom, encoding="utf-8")
            server_loader.write_server_files(target, None, None, major=25)
            self.assertEqual(jvm.read_text(encoding="utf-8"), custom)

    def test_live_jdk25_accepts_zgc_and_g1fixed_with_zero_warnings(self):
        java = _find_java25()
        if not java:
            self.skipTest("Java 25 executable not available in test environment")
        with tempfile.TemporaryDirectory() as tmp:
            cases = [
                ("server_zgc_12g", [f for f in jvm_flags.server_args("zgc", 8, 12, major=25) if not f.startswith("-Xlog:")]),
                ("server_zgc_16g", [f for f in jvm_flags.server_args("zgc", 12, 16, major=25) if not f.startswith("-Xlog:")]),
                ("server_g1fixed_10g", [f for f in jvm_flags.server_args("g1fixed", 10, 10, major=25) if not f.startswith("-Xlog:")]),
                ("client_g1", ["-Xms2G", "-Xmx10G", *jvm_flags.client_args(major=25)]),
                (
                    "client_zgc_16g",
                    [
                        "-Xms2G",
                        "-Xmx16G",
                        "-XX:+UseZGC",
                        "-XX:ZAllocationSpikeTolerance=6",
                        "-XX:+UseStringDeduplication",
                        "-XX:ZUncommitDelay=30",
                        "-XX:SoftMaxHeapSize=14G",
                        "-XX:+ExplicitGCInvokesConcurrent",
                        "-XX:+UseCompactObjectHeaders",
                        "-XX:AOTMode=off",
                    ],
                ),
                (
                    "client_shenandoah_16g",
                    [
                        "-Xms2G",
                        "-Xmx16G",
                        "-XX:+UseShenandoahGC",
                        "-XX:+UnlockExperimentalVMOptions",
                        "-XX:ShenandoahUncommitDelay=30000",
                        "-XX:+UseStringDeduplication",
                        "-XX:+ExplicitGCInvokesConcurrent",
                        "-XX:+UseCompactObjectHeaders",
                        "-XX:AOTMode=off",
                    ],
                ),
            ]
            for label, flags in cases:
                proc = subprocess.run(
                    [java, *flags, "-version"],
                    cwd=tmp,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                )
                combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
                self.assertEqual(proc.returncode, 0, f"{label} failed: {combined}")
                self.assertNotIn("warning", combined.lower(), f"{label} emitted warning: {combined}")
                self.assertNotIn("deprecated", combined.lower(), f"{label} emitted deprecated: {combined}")
                self.assertNotIn("unrecognized", combined.lower(), f"{label} emitted unrecognized: {combined}")


if __name__ == "__main__":
    unittest.main()
