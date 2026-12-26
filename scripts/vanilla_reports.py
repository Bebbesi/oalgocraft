#!/usr/bin/env python3
"""Write the vanilla Minecraft data reports to _build/vanilla_generated (for check_dimensions.py).

  python scripts/vanilla_reports.py

Downloads the official server jar of the pack's Minecraft version from Mojang (checked against its SHA-1) into
_build/cache and runs its data generator with --reports --server. Needs Java 21.
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "_build", "vanilla_generated")
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "oalgocraft-ci"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def main():
    with open(os.path.join(ROOT, "scripts", "modlist.lock.json"), encoding="utf-8") as fh:
        version = json.load(fh)["mc"]
    if os.path.isfile(os.path.join(OUT, "reports", "registries.json")):
        print(f"vanilla {version} reports already in {OUT}")
        return 0
    entry = next(v for v in json.loads(get(MANIFEST))["versions"] if v["id"] == version)
    server = json.loads(get(entry["url"]))["downloads"]["server"]
    jar = os.path.join(ROOT, "_build", "cache", f"minecraft-server-{version}.jar")
    if os.path.isfile(jar):
        with open(jar, "rb") as fh:
            digest = hashlib.sha1(fh.read()).hexdigest()
    else:
        digest = None
    if digest != server["sha1"]:
        data = get(server["url"])
        if hashlib.sha1(data).hexdigest() != server["sha1"]:
            print("server jar SHA-1 mismatch", file=sys.stderr)
            return 1
        os.makedirs(os.path.dirname(jar), exist_ok=True)
        with open(jar, "wb") as fh:
            fh.write(data)
    work = tempfile.mkdtemp()
    try:
        subprocess.run(["java", "-DbundlerMainClass=net.minecraft.data.Main", "-jar", jar, "--reports", "--server",
                        "--output", os.path.join(work, "generated")], cwd=work, check=True, stdin=subprocess.DEVNULL)
        shutil.rmtree(OUT, ignore_errors=True)
        shutil.move(os.path.join(work, "generated"), OUT)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"wrote vanilla {version} reports to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
