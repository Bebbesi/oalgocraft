#!/usr/bin/env python3
"""Launch a *production* NeoForge client (the version in scripts/platform.json) with the full pack (offline user), like the official launcher.

  python scripts/launch_client.py [--user Dev] [--join localhost:25565] [--xmx 8G]

Expects `_client/` created by the official installer:
  java -jar _server/neoforge-installer.jar --installClient _client   (needs an empty launcher_profiles.json)
Missing vanilla libraries are downloaded from Mojang (libraries.minecraft.net) with sha1 checks.
The game directory `_client/game` gets every jar of `mods/` hard-linked and junctions to defaultconfigs/kubejs, a fresh copy of config/ and resourcepacks/.
(The ModDevGradle dev client is not usable for the full pack: it recompiles Minecraft, so mixins that target
lambdas by name fail there although they work in production.)
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, urllib.request, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jvm_flags import client_args, java_major  # the GC flags the OalgoCraft Launcher gives players

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = os.path.join(ROOT, "_client")
LIB = os.path.join(C, "libraries")
ASSETS = os.path.join(C, "assets")   # filled from Mojang (piston-meta / resources.download.minecraft.net) on first launch


def offline_uuid(name):
    """Same UUID a vanilla offline-mode server assigns (Java UUID.nameUUIDFromBytes("OfflinePlayer:" + name))."""
    b = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    b[6] = (b[6] & 0x0F) | 0x30
    b[8] = (b[8] & 0x3F) | 0x80
    return bytes(b).hex()


def allowed(rules):
    if not rules:
        return True
    ok = False
    for r in rules:
        match = True
        if "os" in r and r["os"].get("name") not in (None, "windows"):
            match = False
        if "os" in r and r["os"].get("arch") == "x86":
            match = False
        if "features" in r:
            match = False
        if match:
            ok = r["action"] == "allow"
    return ok


def fetch(art):
    path = os.path.join(LIB, art["path"])
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = urllib.request.urlopen(art["url"], timeout=60).read()
    if "sha1" in art and hashlib.sha1(data).hexdigest() != art["sha1"]:
        raise SystemExit("sha1 mismatch for " + art["url"])
    open(path, "wb").write(data)
    return path


def fetch_assets(van):
    """Download the vanilla asset index and objects (sha1-checked) into _client/assets if they are missing."""
    idx = van["assetIndex"]
    ipath = os.path.join(ASSETS, "indexes", idx["id"] + ".json")
    if not os.path.exists(ipath):
        os.makedirs(os.path.dirname(ipath), exist_ok=True)
        data = urllib.request.urlopen(idx["url"], timeout=60).read()
        if hashlib.sha1(data).hexdigest() != idx["sha1"]:
            raise SystemExit("sha1 mismatch for asset index")
        open(ipath, "wb").write(data)
    objects = json.load(open(ipath, encoding="utf-8"))["objects"]
    missing = []
    for obj in objects.values():
        h = obj["hash"]
        p = os.path.join(ASSETS, "objects", h[:2], h)
        if not os.path.exists(p) or os.path.getsize(p) != obj["size"]:
            missing.append((h, p))
    if missing:
        print(f"downloading {len(missing)} vanilla assets", flush=True)
        from concurrent.futures import ThreadPoolExecutor

        def get(item):
            h, p = item
            os.makedirs(os.path.dirname(p), exist_ok=True)
            for attempt in range(5):
                try:
                    data = urllib.request.urlopen(f"https://resources.download.minecraft.net/{h[:2]}/{h}", timeout=60).read()
                    break
                except OSError:
                    if attempt == 4:
                        raise
            if hashlib.sha1(data).hexdigest() != h:
                raise SystemExit("sha1 mismatch for asset " + h)
            open(p, "wb").write(data)

        with ThreadPoolExecutor(8) as ex:
            list(ex.map(get, missing))


def prepare_game(game, fresh_options=False):
    os.makedirs(os.path.join(game, "mods"), exist_ok=True)
    src_mods = os.path.join(ROOT, "mods")
    want = {f for f in os.listdir(src_mods) if f.endswith(".jar")}
    for f in os.listdir(os.path.join(game, "mods")):
        if f not in want:
            os.remove(os.path.join(game, "mods", f))
    for f in want:
        d = os.path.join(game, "mods", f)
        if f.startswith("oalgocraft") and os.path.exists(d):
            os.remove(d)  # locally rebuilt: relink
        if not os.path.exists(d):
            os.link(os.path.join(src_mods, f), d)
    # config/ is a private copy, refreshed from the pack on every launch, like a real install: a shared folder (junction)
    # lets the test server and client "correct" the same file against each other forever (Quark's quark-common.toml
    # has a client-only section the server strips), which starved the server thread and triggered its watchdog.
    cfg = os.path.join(game, "config")
    if os.path.isjunction(cfg):
        os.rmdir(cfg)  # removes only the junction, never the pack's config/
    shutil.copytree(os.path.join(ROOT, "config"), cfg, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("search_index", "username-cache.json"))
    # the pack's resource packs, copied like a real install (the game folder already has its own resourcepacks/)
    if os.path.isdir(os.path.join(ROOT, "resourcepacks")):
        shutil.copytree(os.path.join(ROOT, "resourcepacks"), os.path.join(game, "resourcepacks"), dirs_exist_ok=True)
    if os.path.isdir(os.path.join(ROOT, "shaders")):
        shutil.copytree(os.path.join(ROOT, "shaders"),
                        os.path.join(game, "shaderpacks", "OalgoCraft-Bliss-Vulkan", "shaders"),
                        dirs_exist_ok=True)
    for name in ("defaultconfigs", "kubejs"):
        dst = os.path.join(game, name)
        if not os.path.exists(dst):
            subprocess.run(["cmd", "/c", "mklink", "/J", dst, os.path.join(ROOT, name)], check=True, stdout=subprocess.DEVNULL)
    opts = os.path.join(game, "options.txt")
    if fresh_options:
        # Behave like a brand-new instance: no options.txt, so Default Options applies config/defaultoptions/*.
        if os.path.exists(opts): os.replace(opts, opts + ".bak")
    elif not os.path.exists(opts):
        open(opts, "w").write("renderDistance:6\nsimulationDistance:6\nonboardAccessibility:false\n"
                              "skipMultiplayerWarning:true\njoinedFirstServer:true\ntutorialStep:none\n")
    return len(want)


def real_java():
    """The JDK's own java.exe. Oracle's 'javapath' java.exe is a stub that starts the real one as a child process, so
    the PID we record would not own the game window."""
    if os.environ.get("JAVA_HOME") and os.path.exists(os.path.join(os.environ["JAVA_HOME"], "bin", "java.exe")):
        return os.path.join(os.environ["JAVA_HOME"], "bin", "java.exe")
    out = subprocess.run(["java", "-XshowSettings:properties", "-version"], capture_output=True, text=True).stderr
    for line in out.splitlines():
        if line.strip().startswith("java.home = "):
            exe = os.path.join(line.split("=", 1)[1].strip(), "bin", "java.exe")
            if os.path.exists(exe):
                return exe
    return "java"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="Dev")
    ap.add_argument("--join")
    ap.add_argument("--world", help="open this singleplayer world from _client/game/saves")
    ap.add_argument("--fresh-options", action="store_true", help="start without options.txt (old one kept as options.txt.bak)")
    ap.add_argument("--xmx", default="8G", help="8G to join a server, 10G for singleplayer (5G runs out of memory in JEI)")
    ap.add_argument("--game-dir", help="game directory (default _client/game); use a second one for a second client")
    ap.add_argument("--jvm-arg", action="append", default=[], help="extra JVM argument (repeatable), e.g. a local debug agent")
    ap.add_argument("--xms", default=None, help="initial heap (default min(2G, Xmx), matching the launcher)")
    ap.add_argument("--plain-jvm", action="store_true", help="omit the pack's client GC flags (benchmark baseline)")
    ap.add_argument("--modernfix", action="append", default=[], metavar="KEY=VALUE",
                    help="append a ModernFix mixin override to this client's private config copy (benchmarks)")
    a = ap.parse_args()
    platform = json.load(open(os.path.join(ROOT, "scripts", "platform.json"), encoding="utf-8"))
    profile = "neoforge-" + platform["neoforge"]
    neo = json.load(open(os.path.join(C, "versions", profile, profile + ".json")))
    vanilla = neo.get("inheritsFrom", platform["minecraft"])
    van = json.load(open(os.path.join(C, "versions", vanilla, vanilla + ".json")))
    cp = []
    for lib in neo["libraries"] + van["libraries"]:
        if not allowed(lib.get("rules")):
            continue
        art = lib.get("downloads", {}).get("artifact")
        if art:
            p = fetch(art)
            if p not in cp:
                cp.append(p)
    # The vanilla client jar is not added: FML loads the installer-patched client from libraries/ (the official
    # launcher adds it as neoforge-<version>.jar, which -DignoreList then skips).
    fetch_assets(van)
    game = os.path.abspath(a.game_dir) if a.game_dir else os.path.join(C, "game")
    n = prepare_game(game, a.fresh_options)
    if a.modernfix:
        with open(os.path.join(game, "config", "modernfix-mixins.properties"), "a", encoding="utf-8") as fh:
            fh.write("\n" + "\n".join(a.modernfix) + "\n")
    natives = os.path.join(C, "natives")
    os.makedirs(natives, exist_ok=True)
    sub = {
        "${natives_directory}": natives, "${launcher_name}": "oalgocraft-test", "${launcher_version}": "1",
        "${classpath}": ";".join(cp), "${library_directory}": LIB, "${classpath_separator}": ";",
        "${version_name}": profile, "${auth_player_name}": a.user, "${game_directory}": game,
        "${assets_root}": ASSETS, "${assets_index_name}": van["assetIndex"]["id"],
        "${auth_uuid}": offline_uuid(a.user),
        "${auth_access_token}": "0", "${clientid}": "0", "${auth_xuid}": "0", "${user_type}": "legacy",
        "${version_type}": "release",
    }

    def expand(args):
        out = []
        for x in args:
            if isinstance(x, dict):
                if not allowed(x.get("rules")):
                    continue
                vals = x["value"] if isinstance(x["value"], list) else [x["value"]]
            else:
                vals = [x]
            for v in vals:
                for k, r in sub.items():
                    v = v.replace(k, r)
                out.append(v)
        return out

    java = real_java()
    if java_major(java) < platform["java"]:
        raise SystemExit(f"{java} is Java {java_major(java)}; Minecraft {platform['minecraft']} needs Java {platform['java']}: "
                         "set JAVA_HOME to it")
    xms = a.xms
    if xms is None:
        m = re.fullmatch(r"(\d+)([gGmM])", a.xmx.strip())
        if m:
            val, unit = int(m.group(1)), m.group(2).upper()
            xms = f"{min(2, val)}G" if unit == "G" else f"{min(2048, val)}M"
        else:
            xms = "2G"
    jvm = [f"-Xmx{a.xmx}", f"-Xms{xms}"] + ([] if a.plain_jvm else client_args(java_major(java))) + a.jvm_arg
    for arg in expand(van["arguments"]["jvm"]) + expand(neo["arguments"]["jvm"]):
        if arg.startswith("--enable-native-access") and any(x.startswith("--enable-native-access") for x in jvm):
            continue
        if arg.startswith("--sun-misc-unsafe-memory-access") and any(x.startswith("--sun-misc-unsafe-memory-access") for x in jvm):
            continue
        jvm.append(arg)
    gargs = expand(van["arguments"]["game"]) + expand(neo["arguments"]["game"])
    if a.join:
        gargs += ["--quickPlayMultiplayer", a.join]
    elif a.world:
        gargs += ["--quickPlaySingleplayer", a.world]
    cmd = [java] + jvm + [neo["mainClass"]] + gargs
    print(f"launching production client: {n} mods, user {a.user}, game dir {game}", flush=True)
    # The PID file lets click_window.py / grab_window.py reach this client's window and nothing else.
    pidf = os.path.join(ROOT, "_build", f"client-{a.user}.pid")
    os.makedirs(os.path.dirname(pidf), exist_ok=True)
    p = subprocess.Popen(cmd, cwd=game)
    open(pidf, "w").write(str(p.pid))
    print(f"client pid {p.pid} -> {pidf}", flush=True)
    try:
        return p.wait()
    finally:
        if os.path.exists(pidf):
            os.remove(pidf)


if __name__ == "__main__":
    sys.exit(main())
