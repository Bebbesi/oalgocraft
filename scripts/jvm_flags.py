#!/usr/bin/env python3
"""One place for the pack's JVM flag profiles, used by setup_test_server.py, package.py and the benchmarks.

Profiles (pick with --profile or OALGO_JVM_PROFILE):
  plain   -Xms/-Xmx only (what the pack used before; JVM-default G1).
  g1      G1 tuned for a 349-mod MC 26.4 server (Temurin 25, -Xms2G, 16M regions, IHOP 45, 100ms pause target,
          512m CodeCache & MetaspaceSize, StringDeduplication, SoftRefLRU=10, and 60s idle heap return).
  g1fixed The same G1 flags with Xms = Xmx and pre-touched memory: steadier under load, highest idle RAM.
  zgc     Generational ZGC (JDK 21 needs -XX:+ZGenerational): sub-millisecond pauses, 30s ZUncommit, compact headers
          on Java 25+, string deduplication.
Every profile adds -Dneoforge.readTimeout=300 (slow first chunk on a 400-mod server). Measured results are in
documentation/PERFORMANCE.md.

Java 25+ -XX:+UseCompactObjectHeaders (JEP 519) is disabled on G1 (version_args returns []) to avoid a
Temurin 25.0.5.1+2-LTS G1GC concurrent-mark nKlass segfault under modded heap load, and enabled only on ZGC (Java 25+).
Callers still pass the Java major version for forward compatibility.
"""
import argparse
import os
import re
import subprocess

G1 = ["-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=100", "-XX:+UnlockExperimentalVMOptions",
      "-XX:+DisableExplicitGC", "-XX:G1NewSizePercent=20", "-XX:G1MaxNewSizePercent=40", "-XX:G1HeapRegionSize=16M",
      "-XX:G1ReservePercent=15", "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4",
      "-XX:InitiatingHeapOccupancyPercent=45", "-XX:G1MixedGCLiveThresholdPercent=90",
      "-XX:G1RSetUpdatingPauseTimePercent=5", "-XX:SurvivorRatio=32", "-XX:+PerfDisableSharedMem",
      "-XX:MaxTenuringThreshold=1"]
# Avoid CodeCache GC Threshold pauses (default 240M overflows on 331 mods) and early boot Metadata GC churn
# (steady-state server Metaspace is ~690 MB; MetaspaceSize only raises the first-GC threshold, not reserved RAM).
SERVER_RUNTIME = ["-XX:ReservedCodeCacheSize=512m", "-XX:MetaspaceSize=512m"]
COMMON = ["-Dneoforge.readTimeout=300"]
# G1 shrinks the committed heap at Remark only down to occupancy / (1 - MaxHeapFreeRatio); the default 70 means
# it practically never shrinks a modded heap. 40 lets idle heap go back to the OS (Xmx is unchanged).
SHRINK = ["-XX:MinHeapFreeRatio=20", "-XX:MaxHeapFreeRatio=40"]
# Server only. Must stay in the working directory: the JVM refuses to start if the log's directory is missing.
# Keep info-level gc logging only (avoids verbose gc+ergo+heap=debug spam in gc.log).
GC_LOG = "-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=5,filesize=20M"
COMPACT_HEADERS = "-XX:+UseCompactObjectHeaders"


def java_major(java="java"):
    """Major version of a java executable: the JAVA_VERSION line of the JDK's release file, else `java -version`.
    Returns 0 when it cannot be read."""
    exe = java if os.path.isfile(java) else None
    if exe:
        release = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(exe))), "release")
        if os.path.isfile(release):
            m = re.search(r'(?m)^JAVA_VERSION="(\d+)', open(release, encoding="utf-8", errors="replace").read())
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
    # Intentionally omit COMPACT_HEADERS (-XX:+UseCompactObjectHeaders, JEP 519): triggers a
    # Temurin 25.0.5.1+2-LTS G1GC concurrent-mark nKlass segfault under modded heap load.
    _ = major
    return []


def server_args(profile="g1", xms_gb=4, xmx_gb=8, major=21):
    return _server_args(profile, xms_gb, xmx_gb, major) + version_args(major)


def _server_args(profile, xms_gb, xmx_gb, major=21):
    xms_gb = min(xms_gb, xmx_gb)
    if profile == "plain":
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + COMMON
    if profile == "g1":
        # Benchmarked on 349 mods / MC 26.4 (IHOP=45, 16M regions): StringDeduplication cuts byte[] -32.2% (-94 MB),
        # and -Xms2G + MaxHeapFreeRatio=40 + 60s periodic GC + SoftRefLRU=10 cuts idle committed heap -40.1% (-1.8 GB)
        # and WorkingSet -27.8% (-1.6 GB) without the old IHOP=15 concurrent-mark thrash.
        return ([f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + G1 + SERVER_RUNTIME
                + ["-XX:+UseStringDeduplication", "-XX:G1PeriodicGCInterval=60000",
                   "-XX:SoftRefLRUPolicyMSPerMB=10"] + SHRINK + [GC_LOG] + COMMON)
    if profile == "g1fixed":
        return ([f"-Xms{xmx_gb}G", f"-Xmx{xmx_gb}G"] + G1 + SERVER_RUNTIME
                + ["-XX:+UseStringDeduplication", "-XX:+AlwaysPreTouch"] + COMMON)
    if profile == "zgc":
        zgc = ["-XX:+UseZGC", "-XX:ZUncommitDelay=30", "-XX:+UseStringDeduplication",
               "-XX:SoftRefLRUPolicyMSPerMB=10"]
        if major and major < 24:
            zgc.insert(1, "-XX:+ZGenerational")
        if major and major >= 25:
            zgc.append(COMPACT_HEADERS)
        return [f"-Xms{xms_gb}G", f"-Xmx{xmx_gb}G"] + zgc + [
                "-XX:+DisableExplicitGC", "-XX:+PerfDisableSharedMem"] + SERVER_RUNTIME + COMMON
    raise ValueError("unknown JVM profile " + profile)


def client_args(major=21):
    """G1 for the client: tuned from the server flags with a shorter pause target, 16 MB regions, IHOP 35 and no
    string deduplication (measured faster boot to title on MC 26.4 / Java 25 without raising startup errors; see
    documentation/PERFORMANCE.md). The heap size is set by the launcher. Keep in step with ClientGcFlags in
    launcher/Services/MinecraftLaunchService.cs."""
    overrides = {
        "-XX:MaxGCPauseMillis=": "-XX:MaxGCPauseMillis=50",
        "-XX:G1NewSizePercent=": "-XX:G1NewSizePercent=30",
        "-XX:G1HeapRegionSize=": "-XX:G1HeapRegionSize=16M",
        "-XX:G1ReservePercent=": "-XX:G1ReservePercent=20",
        "-XX:InitiatingHeapOccupancyPercent=": "-XX:InitiatingHeapOccupancyPercent=35",
    }
    out = []
    for flag in G1:
        replaced = next((val for prefix, val in overrides.items() if flag.startswith(prefix)), None)
        out.append(replaced if replaced is not None else flag)
    return out + SERVER_RUNTIME + ["-XX:G1PeriodicGCInterval=60000",
                  # Clear soft caches (ModernFix ingredient stacks, 1.3M soft refs) after ~10 s per free GB instead
                  # of ~17 min: live heap in a world 7.76 -> 6.91 GB (RAM pass 3).
                  "-XX:SoftRefLRUPolicyMSPerMB=10"] + SHRINK + version_args(major)


def user_jvm_args_text(profile="g1", xms_gb=4, xmx_gb=8, major=21):
    return "\n".join(server_args(profile, xms_gb, xmx_gb, major)) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="g1")
    ap.add_argument("--xms", type=int, default=4)
    ap.add_argument("--xmx", type=int, default=8)
    ap.add_argument("--java-major", type=int, default=25, help="Java major version the server will run on")
    a = ap.parse_args()
    print(user_jvm_args_text(a.profile, a.xms, a.xmx, a.java_major), end="")
