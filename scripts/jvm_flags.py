#!/usr/bin/env python3
"""One place for the pack's JVM flag profiles, used by setup_test_server.py, package.py, server_loader.py and benchmarks.

Profiles (pick with --profile or OALGO_JVM_PROFILE):
  plain   -Xms/-Xmx only (what the pack used before; JVM-default G1).
  zgc     JDK 25+ Generational ZGC (default dedicated-server profile; JDK 21-23 adds -XX:+ZGenerational):
          sub-millisecond STW pauses (<0.5 ms vs 372.84 ms G1 Remark pauses on 600-mod NeoForge 26.4),
          -Xms8G -Xmx12G (SoftMaxHeapSize=Xmx-2G on >=16G heaps), -XX:ZAllocationSpikeTolerance=5,
          -XX:+AlwaysPreTouch, 30s ZUncommit, compact object headers on Java 25+, string deduplication,
          768m CodeCache (16m NonNMethodCodeHeap) & MetaspaceSize, Netty arena caps + noNative, AOT OFF.
  g1      Tuned server G1GC for JDK 25 (no G1PeriodicGCInterval or Remark heap-shrinking trap, IHOP 25 + Adaptive IHOP,
          MaxTenuringThreshold=1, 30-40% young gen, 16M regions, 15% reserve, SurvivorRatio=32, AlwaysPreTouch,
          768m CodeCache & MetaspaceSize, StringDeduplication, SoftRefLRU=10, Netty arena caps + noNative, AOT OFF).
  g1fixed The same tuned server G1GC flags with fixed heap Xms = Xmx and pre-touched memory (recommended G1 fallback).
Every profile adds -Dneoforge.readTimeout=300 (slow first chunk on a 600-mod server). Measured results are in
documentation/PERFORMANCE.md.

Java 25+ -XX:+UseCompactObjectHeaders (JEP 519) is disabled on G1 to avoid a Temurin 25.0.5.1+2-LTS G1GC
concurrent-mark nKlass segfault under modded heap load, and enabled only on ZGC (Java 25+). Java 25+ also
receives -XX:AOTMode=off to prevent Leyden AOT bootstrap hangs/crashes on dynamic NeoForge 26.4 class unloading.
"""
import argparse
import json
import os
import re
import subprocess

_PLATFORM_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "platform.json")
try:
    with open(_PLATFORM_PATH, encoding="utf-8") as _fh:
        DEFAULT_JAVA_MAJOR = int(json.load(_fh).get("java", 25))
except (OSError, ValueError, TypeError):
    DEFAULT_JAVA_MAJOR = 25

DEFAULT_SERVER_PROFILE = "zgc"
DEFAULT_SERVER_XMS = 8
DEFAULT_SERVER_XMX = 12

# Client G1GC base (kept in step with launcher/Services/MinecraftLaunchService.cs).
G1 = ["-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=100", "-XX:+UnlockExperimentalVMOptions",
      "-XX:+DisableExplicitGC", "-XX:G1NewSizePercent=20", "-XX:G1MaxNewSizePercent=40", "-XX:G1HeapRegionSize=16M",
      "-XX:G1ReservePercent=12", "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4",
      "-XX:InitiatingHeapOccupancyPercent=65", "-XX:+G1UseAdaptiveIHOP", "-XX:G1MixedGCLiveThresholdPercent=90",
      "-XX:G1RSetUpdatingPauseTimePercent=5", "-XX:SurvivorRatio=16", "-XX:+PerfDisableSharedMem",
      "-XX:MaxTenuringThreshold=4"]
# Dedicated-server tuned G1GC fallback for JDK 25: removes G1PeriodicGCInterval=60000 and Min/MaxHeapFreeRatio
# shrinking (which trapped live 600-mod committed heap at 5.3 GB / 12 GB, causing 145+ CMCs and 372.84 ms Remark
# pauses), pre-touches memory, lowers MaxTenuringThreshold to 1, and starts Adaptive IHOP at 25%.
SERVER_G1 = ["-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=100",
             "-XX:+UnlockExperimentalVMOptions", "-XX:+DisableExplicitGC", "-XX:+AlwaysPreTouch",
             "-XX:G1NewSizePercent=30", "-XX:G1MaxNewSizePercent=40", "-XX:G1HeapRegionSize=16M",
             "-XX:G1ReservePercent=15", "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4",
             "-XX:InitiatingHeapOccupancyPercent=25", "-XX:+G1UseAdaptiveIHOP",
             "-XX:G1MixedGCLiveThresholdPercent=90", "-XX:G1RSetUpdatingPauseTimePercent=5",
             "-XX:SurvivorRatio=32", "-XX:+PerfDisableSharedMem", "-XX:MaxTenuringThreshold=1"]
# Avoid CodeCache GC Threshold pauses (default 240M overflows; 512M still hit thresholds twice in 5 min),
# NonNMethod CodeHeap exhaustion (~5.8M default fills to 0 KB free), and early boot Metadata GC churn
# (steady-state server Metaspace is ~690 MB, client ~1.16-1.21 GB; MetaspaceSize only raises the first-GC
# threshold, not reserved RAM).
SERVER_RUNTIME = ["-XX:ReservedCodeCacheSize=768m", "-XX:NonNMethodCodeHeapSize=16m",
                  "-XX:MetaspaceSize=768m", "-XX:MaxDirectMemorySize=2G"]
CLIENT_RUNTIME = ["-XX:ReservedCodeCacheSize=768m", "-XX:NonNMethodCodeHeapSize=16m",
                  "-XX:MetaspaceSize=1024m", "-XX:MaxDirectMemorySize=4G"]
# Bound Netty 4 pooled direct arenas/chunks and per-thread recyclers so high-core hosts do not reserve hundreds of
# MiB of off-heap direct buffers or leak PoolThreadCache buffers on non-Netty worker threads. Also disable Netty's
# native OS-transport probes so Windows logs do not emit Log4j2 AppenderLoggingException for kqueue/epoll.Native.
NETTY_SERVER = ["-Dio.netty.allocator.maxOrder=9", "-Dio.netty.allocator.numHeapArenas=4",
                "-Dio.netty.allocator.numDirectArenas=4", "-Dio.netty.recycler.maxCapacityPerThread=1024",
                "-Dio.netty.allocator.useCacheForAllThreads=false", "-Dio.netty.transport.noNative=true"]
NETTY_CLIENT = ["-Dio.netty.allocator.maxOrder=9", "-Dio.netty.allocator.numHeapArenas=2",
                "-Dio.netty.allocator.numDirectArenas=2", "-Dio.netty.recycler.maxCapacityPerThread=1024",
                "-Dio.netty.allocator.useCacheForAllThreads=false", "-Dio.netty.transport.noNative=true"]
COMMON = ["-Dneoforge.readTimeout=300"]
# G1 shrinks the committed heap at Remark down to live / (1 - MaxHeapFreeRatio/100). MaxHeapFreeRatio=60 still
# trapped the live server at 5.0-5.9 GB / 12 GB right at IHOP=65 (366 CMCs, 171 Pinned EvacFail in gc.log.1).
# MinHeapFreeRatio=30 / MaxHeapFreeRatio=80 lets committed heap expand into headroom instead of thrashing.
SHRINK = ["-XX:MinHeapFreeRatio=30", "-XX:MaxHeapFreeRatio=80"]
# Server only. Must stay in the working directory: the JVM refuses to start if the log's directory is missing.
# Keep info-level gc logging only and cap total rotated logs at 15 MiB (3 x 5M) to avoid disk churn.
GC_LOG = "-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M"
COMPACT_HEADERS = "-XX:+UseCompactObjectHeaders"
AOT_OFF = "-XX:AOTMode=off"
JAVA25_COMPAT = [
    AOT_OFF,
    "--enable-native-access=ALL-UNNAMED",
    "--sun-misc-unsafe-memory-access=allow",
]


def java_major(java="java"):
    """Major version of a java executable: the JAVA_VERSION line of the JDK's release file, else `java -version`.
    Returns 0 when it cannot be read."""
    exe = java if os.path.isfile(java) else None
    if exe:
        release = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(exe))), "release")
        if os.path.isfile(release):
            with open(release, encoding="utf-8", errors="replace") as fh:
                m = re.search(r'(?m)^JAVA_VERSION="(\d+)', fh.read())
            if m:
                return int(m.group(1))
    try:
        out = subprocess.run([java, "-XshowSettings:properties", "-version"], capture_output=True, text=True,
                             timeout=60).stderr
    except (OSError, subprocess.SubprocessError):
        return 0
    m = re.search(r"java\.specification\.version = (\d+)", out)
    return int(m.group(1)) if m else 0


def version_args(major):
    """Flags that only some Java versions accept."""
    # Intentionally omit COMPACT_HEADERS (-XX:+UseCompactObjectHeaders, JEP 519) on G1: triggers a
    # Temurin 25.0.5.1+2-LTS G1GC concurrent-mark nKlass segfault under modded heap load.
    # Explicitly pass -XX:AOTMode=off, --enable-native-access=ALL-UNNAMED, and
    # --sun-misc-unsafe-memory-access=allow on Java 25+ (JEP 472 / JEP 498).
    return list(JAVA25_COMPAT) if major and major >= 25 else []


def zgc_soft_max_heap_gb(xms_gb, xmx_gb):
    """Recommended -XX:SoftMaxHeapSize in GB for Generational ZGC on >= 16 GB heaps (e.g. 12G/16G -> 14G).
    Omitted on <= 12 GB heaps so modded live-set bursts (~6.4-8.1 GB) do not thrash Minor:High Usage cycles."""
    if xms_gb >= xmx_gb or xmx_gb < 16:
        return None
    return max(xms_gb, xmx_gb - 2)


def server_args(
    profile=DEFAULT_SERVER_PROFILE,
    xms_gb=DEFAULT_SERVER_XMS,
    xmx_gb=DEFAULT_SERVER_XMX,
    major=DEFAULT_JAVA_MAJOR,
    soft_max_gb=None,
):
    return _server_args(profile, xms_gb, xmx_gb, major, soft_max_gb) + version_args(major)


def _server_args(profile, xms_gb, xmx_gb, major=DEFAULT_JAVA_MAJOR, soft_max_gb=None):
    xms_gb = min(xms_gb, xmx_gb)
    if profile == "plain":
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + COMMON
    if profile == "g1":
        # Tuned JDK 25 dedicated-server G1GC: removes G1PeriodicGCInterval=60000 and Min/MaxHeapFreeRatio
        # shrinking so committed heap never stalls at 5.3 GB / 12 GB, with AlwaysPreTouch, IHOP=25 + Adaptive IHOP,
        # MaxTenuringThreshold=1, and 30-40% young gen.
        return ([f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + SERVER_G1 + SERVER_RUNTIME + NETTY_SERVER
                + ["-XX:+UseStringDeduplication", "-XX:SoftRefLRUPolicyMSPerMB=10", GC_LOG] + COMMON)
    if profile == "g1fixed":
        return ([f"-Xms{xmx_gb}G", f"-Xmx{xmx_gb}G"] + SERVER_G1 + SERVER_RUNTIME + NETTY_SERVER
                + ["-XX:+UseStringDeduplication", "-XX:SoftRefLRUPolicyMSPerMB=10", GC_LOG] + COMMON)
    if profile == "zgc":
        # Generational ZGC (default and only ZGC mode in JDK 24+; JDK 21-23 needs -XX:+ZGenerational):
        # eliminates 372.84 ms G1 Remark pauses, JNI pinned-region evacuation failures, and humongous CMC thrash.
        zgc = ["-XX:+UseZGC"]
        if major and major < 24:
            zgc.append("-XX:+ZGenerational")
        soft = soft_max_gb if soft_max_gb is not None else zgc_soft_max_heap_gb(xms_gb, xmx_gb)
        if soft is not None and xms_gb <= soft < xmx_gb:
            zgc.append(f"-XX:SoftMaxHeapSize={soft}G")
        zgc += ["-XX:ZAllocationSpikeTolerance=5", "-XX:+AlwaysPreTouch", "-XX:+DisableExplicitGC",
                "-XX:+PerfDisableSharedMem", "-XX:+UseStringDeduplication"]
        if major and major >= 25:
            zgc.append(COMPACT_HEADERS)
        zgc += ["-XX:ZUncommitDelay=30", "-XX:SoftRefLRUPolicyMSPerMB=10"]
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + zgc + SERVER_RUNTIME + NETTY_SERVER + [GC_LOG] + COMMON
    raise ValueError("unknown JVM profile " + profile)


def client_args(major=DEFAULT_JAVA_MAJOR):
    """G1 for the client: tuned from the server flags with a shorter pause target (50 ms), 16 MB regions, IHOP 65 +
    Adaptive IHOP, MinHeapFreeRatio 30 / MaxHeapFreeRatio 80, 768m CodeCache & MetaspaceSize, Netty arena caps +
    noNative, and 60s idle heap return. The heap size is set by the launcher. Keep in step with G1Flags/CommonGcFlags
    in launcher/Services/MinecraftLaunchService.cs."""
    overrides = {
        "-XX:MaxGCPauseMillis=": "-XX:MaxGCPauseMillis=50",
        "-XX:G1NewSizePercent=": "-XX:G1NewSizePercent=15",
        "-XX:G1HeapRegionSize=": "-XX:G1HeapRegionSize=16M",
        "-XX:G1ReservePercent=": "-XX:G1ReservePercent=12",
        "-XX:InitiatingHeapOccupancyPercent=": "-XX:InitiatingHeapOccupancyPercent=65",
    }
    out = []
    for flag in G1:
        replaced = next((val for prefix, val in overrides.items() if flag.startswith(prefix)), None)
        out.append(replaced if replaced is not None else flag)
    return out + CLIENT_RUNTIME + NETTY_CLIENT + ["-XX:+UseStringDeduplication",
                  "-XX:G1PeriodicGCInterval=60000",
                  # Clear soft caches after ~10 s per free GB instead of ~17 min (RAM pass 3).
                  "-XX:SoftRefLRUPolicyMSPerMB=10"] + SHRINK + version_args(major)


def user_jvm_args_text(
    profile=DEFAULT_SERVER_PROFILE,
    xms_gb=DEFAULT_SERVER_XMS,
    xmx_gb=DEFAULT_SERVER_XMX,
    major=DEFAULT_JAVA_MAJOR,
    soft_max_gb=None,
):
    return "\n".join(server_args(profile, xms_gb, xmx_gb, major, soft_max_gb)) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=DEFAULT_SERVER_PROFILE)
    ap.add_argument("--xms", type=int, default=DEFAULT_SERVER_XMS)
    ap.add_argument("--xmx", type=int, default=DEFAULT_SERVER_XMX)
    ap.add_argument("--soft-max", type=int, default=None, help="Optional ZGC -XX:SoftMaxHeapSize in GB")
    ap.add_argument("--java-major", type=int, default=DEFAULT_JAVA_MAJOR, help="Java major version the server will run on")
    a = ap.parse_args()
    print(user_jvm_args_text(a.profile, a.xms, a.xmx, a.java_major, a.soft_max), end="")
