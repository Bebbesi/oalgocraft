#!/usr/bin/env python3
"""One place for the pack's JVM flag profiles, used by setup_test_server.py, package.py and the benchmarks.

Profiles (pick with --profile or OALGO_JVM_PROFILE):
  plain   -Xms/-Xmx only (what the pack used before; JVM-default G1).
  g1      G1 tuned for a 349-mod MC 26.4 server (Temurin 25, -Xms6G default clamped to -Xmx, 16M regions,
          IHOP 65 + Adaptive IHOP, MinHeapFreeRatio 30 / MaxHeapFreeRatio 80 so Remark shrinking does not trap
          committed heap near IHOP, 100ms pause target, 768m CodeCache & MetaspaceSize, StringDeduplication,
          SoftRefLRU=10, Netty pooled-arena caps + noNative, 60s idle heap return, AOT OFF).
  g1fixed The same G1 flags with Xms = Xmx and pre-touched memory: steadier under load, highest idle RAM.
  zgc     Generational ZGC (JDK 21 needs -XX:+ZGenerational): sub-millisecond pauses, 30s ZUncommit, compact headers
          on Java 25+, string deduplication.
Every profile adds -Dneoforge.readTimeout=300 (slow first chunk on a 400-mod server). Measured results are in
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

G1 = ["-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=100", "-XX:+UnlockExperimentalVMOptions",
      "-XX:+DisableExplicitGC", "-XX:G1NewSizePercent=20", "-XX:G1MaxNewSizePercent=40", "-XX:G1HeapRegionSize=16M",
      "-XX:G1ReservePercent=12", "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4",
      "-XX:InitiatingHeapOccupancyPercent=65", "-XX:+G1UseAdaptiveIHOP", "-XX:G1MixedGCLiveThresholdPercent=90",
      "-XX:G1RSetUpdatingPauseTimePercent=5", "-XX:SurvivorRatio=16", "-XX:+PerfDisableSharedMem",
      "-XX:MaxTenuringThreshold=4"]
# Avoid CodeCache GC Threshold pauses (default 240M overflows; 512M still hit thresholds twice in 5 min) and
# early boot Metadata GC churn (steady-state server Metaspace is ~690 MB; MetaspaceSize only raises the first-GC
# threshold, not reserved RAM).
SERVER_RUNTIME = ["-XX:ReservedCodeCacheSize=768m", "-XX:MetaspaceSize=768m", "-XX:MaxDirectMemorySize=2G"]
CLIENT_RUNTIME = ["-XX:ReservedCodeCacheSize=768m", "-XX:MetaspaceSize=768m", "-XX:MaxDirectMemorySize=4G"]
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
    # Explicitly pass -XX:AOTMode=off on Java 25+ so Leyden AOT never activates implicitly.
    return [AOT_OFF] if major and major >= 25 else []


def server_args(profile="g1", xms_gb=6, xmx_gb=8, major=DEFAULT_JAVA_MAJOR):
    return _server_args(profile, xms_gb, xmx_gb, major) + version_args(major)


def _server_args(profile, xms_gb, xmx_gb, major=DEFAULT_JAVA_MAJOR):
    xms_gb = min(xms_gb, xmx_gb)
    if profile == "plain":
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + COMMON
    if profile == "g1":
        # Tuned from gc.log.1/gc.log.0 on MC 26.4 / Temurin 25: MinHeapFreeRatio=30 / MaxHeapFreeRatio=80 with
        # -Xms6G (clamped to -Xmx) keeps committed heap from stalling right at IHOP=65 (+ Adaptive IHOP),
        # while 60s periodic GC + SoftRefLRU=10 + Netty arena caps/noNative bound idle and off-heap RAM.
        return ([f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + G1 + SERVER_RUNTIME + NETTY_SERVER
                + ["-XX:+UseStringDeduplication", "-XX:G1PeriodicGCInterval=60000",
                   "-XX:SoftRefLRUPolicyMSPerMB=10"] + SHRINK + [GC_LOG] + COMMON)
    if profile == "g1fixed":
        return ([f"-Xms{xmx_gb}G", f"-Xmx{xmx_gb}G"] + G1 + SERVER_RUNTIME + NETTY_SERVER
                + ["-XX:+UseStringDeduplication", "-XX:+AlwaysPreTouch"] + COMMON)
    if profile == "zgc":
        zgc = ["-XX:+UseZGC", "-XX:ZUncommitDelay=30", "-XX:+UseStringDeduplication",
               "-XX:SoftRefLRUPolicyMSPerMB=10"]
        if major and major < 24:
            zgc.insert(1, "-XX:+ZGenerational")
        if major and major >= 25:
            zgc.append(COMPACT_HEADERS)
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + zgc + [
                "-XX:+DisableExplicitGC", "-XX:+PerfDisableSharedMem"] + SERVER_RUNTIME + NETTY_SERVER + COMMON
    raise ValueError("unknown JVM profile " + profile)


def client_args(major=DEFAULT_JAVA_MAJOR):
    """G1 for the client: tuned from the server flags with a shorter pause target (50 ms), 16 MB regions, IHOP 65 +
    Adaptive IHOP, MinHeapFreeRatio 30 / MaxHeapFreeRatio 80, 768m CodeCache & MetaspaceSize, Netty arena caps +
    noNative, and 60s idle heap return. The heap size is set by the launcher. Keep in step with G1Flags/CommonGcFlags
    in launcher/Services/MinecraftLaunchService.cs."""
    overrides = {
        "-XX:MaxGCPauseMillis=": "-XX:MaxGCPauseMillis=50",
        "-XX:G1NewSizePercent=": "-XX:G1NewSizePercent=30",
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


def user_jvm_args_text(profile="g1", xms_gb=6, xmx_gb=8, major=DEFAULT_JAVA_MAJOR):
    return "\n".join(server_args(profile, xms_gb, xmx_gb, major)) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="g1")
    ap.add_argument("--xms", type=int, default=6)
    ap.add_argument("--xmx", type=int, default=8)
    ap.add_argument("--java-major", type=int, default=DEFAULT_JAVA_MAJOR, help="Java major version the server will run on")
    a = ap.parse_args()
    print(user_jvm_args_text(a.profile, a.xms, a.xmx, a.java_major), end="")
