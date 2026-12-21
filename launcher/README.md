# OalgoCraft Launcher

This Windows launcher starts the prepared Minecraft **26.4 / NeoForge 26.4.0.32-beta** client in `../_client`. It uses the modpack files already in this project; it does not download the pack.

## Installer for players

```powershell
dotnet publish launcher/OalgoCraft.Launcher.csproj -c Release -r win-x64 -o _build/installer
```

makes `_build/installer/OalgoCraft.Launcher.exe`, one self-contained exe (no .NET needed on the player's PC) that is
also its own installer. Rename it `OalgoCraft-Setup.exe` and send it to players. Opened from anywhere, it asks
**Install OalgoCraft Launcher on this PC?**, then, for that Windows user only and without administrator rights:

* copies itself to `%LOCALAPPDATA%\Programs\OalgoCraft\OalgoCraft Launcher.exe`;
* adds **OalgoCraft** shortcuts to the Desktop and the Start menu;
* adds an entry in Settings → Apps → Installed apps, whose **Uninstall** removes the launcher, its shortcuts and saved
  sign-ins, and asks before deleting the downloaded game (worlds included).

Opening a newer setup exe replaces the installed launcher.

**Launcher updates.** Attach `OalgoCraft-Setup.exe` to each GitHub release next to `modpack.zip`. When the installed
launcher opens, it checks the latest release (using `ETag` / `If-None-Match` so unchanged checks do not consume GitHub's
rate limit) and compares the release version and SHA-256 with this exe. When the release is at least as new and the hash
differs, it asks **Update now?**, downloads the exe, checks its hash, closes, and the helper atomically swaps the new exe
into place and restarts it. Older releases do not downgrade a newer local build, and a developer build never updates itself.
Only release metadata is fetched until the player says yes; a release without the exe, or GitHub being unreachable, just
skips the check. The exe is not code-signed, so Windows SmartScreen shows "Windows protected your PC" the first time:
**More info** → **Run anyway**.

**Nothing is downloaded when the launcher opens.** The first **Play** (or **Repair files**) downloads into the game
folder, `%LOCALAPPDATA%\OalgoCraft` unless the player chose another, about 3 GB, each file checked against its
publisher's hash:

1. Java 25 (Eclipse Temurin JRE from Adoptium), only if the PC has no Java 25 or newer; kept in `_client\runtime`.
2. Minecraft 26.4 and its libraries and assets from Mojang (assets are copied from the official launcher's
   `.minecraft` instead when it already has them).
3. NeoForge 26.4.0.32-beta, set up by NeoForge's own installer (pinned by SHA-256).

The versions come from `scripts/platform.json` (built into the launcher for players); changing them there and
rebuilding the setup exe moves every player to them on their next Play.
4. The pack: `modpack.zip` from the latest GitHub release and the mods from R2 (see **Pack updates** below).

Later starts skip steps 1-3. A developer's copy (the launcher run inside this project, beside `_client`) uses that
`_client` as before.

**Game folder.** Under the memory slider the launcher shows where the game is installed; **Change** picks another
folder or drive. A plain folder gets an `OalgoCraft` folder inside it (a folder already named `OalgoCraft`, or one
that already holds an install, is used as it is), so the game never shares a folder with other files: uninstalling
can delete the whole game folder. With the game already installed it asks whether to move it, worlds and settings
included (on the same drive a rename; across drives a copy, and the old folder is deleted only once every file has
arrived), or to leave it and download into the new folder. Then the launcher restarts. The choice is kept in
`%APPDATA%\OalgoCraftLauncher\settings.json` (`gameFolder`). Windows and Program Files are refused (they need
administrator rights). A developer's copy always uses its `_client`.

## Start it

Run `Start OalgoCraft Launcher.bat` from the project folder. If a compiled launcher is present, the batch file opens it. Otherwise it builds and runs the WPF app with the .NET 8 SDK. The compiled launcher needs the .NET 8 Desktop Runtime.

The Minecraft, NeoForge and Java versions come from `scripts/platform.json` (now Minecraft 26.4, NeoForge 26.4.0.32-beta, Java 25); `_client` must hold that NeoForge client (`java -jar neoforge-<version>-installer.jar --installClient _client`, then `python scripts/launch_client.py` once for the libraries and assets). An empty `mods` folder is allowed while the mods are being ported. The computer needs Java 25 to run Minecraft 26.4: the launcher takes its private `runtime` first, then `JAVA_HOME`, `PATH` or a JDK in Program Files, whichever is the first at least Java 25 (reading the `release` file or asking that Java when the file is missing; `-XX:+UseCompactObjectHeaders` is intentionally omitted to avoid a JDK 25 G1GC crash). Microsoft login also needs an internet connection. The launcher shows a one-time code; **Open sign-in page** copies it and opens microsoft.com/link, where you enter it and sign in. Passwords are entered only on Microsoft's page. The saved refresh token is protected with Windows DPAPI for the signed-in Windows user.

Sign-in uses the Minecraft Java title client on Microsoft's consumer endpoints (`login.live.com/oauth20_connect.srf`, scope `service::user.auth.xboxlive.com::MBI_SSL`), so the Xbox Live ticket is sent with the `t=` prefix.

The launcher starts Minecraft with `-Xms4G` (less when the slider is lower) and the `-Xmx` chosen on the memory slider (8 GB by default). 8 GB is enough to join a server; singleplayer needs 10 GB ([INSTALL.md](../documentation/INSTALL.md)). Minecraft uses about 2 GB of RAM more than the heap.

**Garbage collector.** The button under the memory slider picks the Java garbage collector; each click moves to the
next one and the choice applies from the next start (`garbageCollector` in `settings.json`):

* **G1** (default): the tuned G1 flags measured on MC 26.4 / Java 25 (`16M` regions, `IHOP=35`, `50ms` pause target,
  `CompressedOops` enabled): **`-1.66 GiB`** less live post-GC heap (`5.89 GiB` vs `7.52 GiB` on ZGC), **`-41.6 s`**
  faster cold boot, and zero allocation stalls at `8–10 GB` `-Xmx`.
* **ZGC**: generational ZGC (`-XX:+UseZGC`, `-XX:+UseCompactObjectHeaders` on Java 25+). Sub-millisecond STW pauses,
  but cannot use CompressedOops (`+1.66 GiB` live heap overhead) — best on `>= 12 GB` `-Xmx`.
* **Shenandoah**: short pauses with CompressedOops + `-XX:+UseCompactObjectHeaders` on Java 25+. Some Java builds lack
  it (Temurin has it, Oracle's does not); the launcher checks the chosen Java and falls back to G1 when refused.

Every collector also gets `-XX:+DisableExplicitGC -XX:+PerfDisableSharedMem -XX:ReservedCodeCacheSize=512m -XX:MetaspaceSize=512m -XX:SoftRefLRUPolicyMSPerMB=50`.

## Access (whitelist)

The launcher opens only for an **OalgoCraft account on the whitelist**. At start it asks for a username and password
(**Log in**, or **Create an account**; no email). It then asks the OalgoCraft access server
(`https://access.setupr.xyz:6767`, see [whitelistserver/README.md](../whitelistserver/README.md)) whether that account
is on the list:

* on the list: the normal launcher opens;
* not on the list: it stays locked and says *You don't have access to this modpack yet*. **Check again** asks the
  server again without a restart;
* server unreachable: it stays locked, with **Try again**.

The server is asked again before **Play** and **Repair files**, so a player you remove is locked out straight away.
When the admin switches **Play** off in the panel, Play is grayed out under the admin's notice; the launcher asks
again every minute and enables Play as soon as it is switched back on.
The login token is kept with Windows DPAPI in `%APPDATA%\OalgoCraftLauncher\access.json`; **Log out** (bottom right)
removes it. Debug builds can point at a test server with the `OALGOCRAFT_ACCESS_URL` environment variable; release
builds always use the real server.

## Accounts

The launcher stores one active account. Sign out before choosing another account. Offline login creates a local player name and works in singleplayer or on servers configured for offline accounts. It does not authenticate ownership or allow access to online-mode servers.

## Pack files

The launcher points Minecraft at `_client/game`. **Files** opens that folder.

## Pack updates

Once the game is installed and access is confirmed, the launcher checks the R2 mod listing in the background on startup
(and when regaining focus after 10 minutes) and asks before downloading changed mods. Before **Play** and on **Repair files**,
it brings the pack up to date:

1. **`modpack.zip` from the latest GitHub release** of `Bebbesi/oalgocraft` (Releases → the newest one that is not a
   pre-release). It is unpacked into `_client/game`, so it holds the game folder's contents: `config/`,
   `defaultconfigs/`, `kubejs/`, `resourcepacks/`, and so on. A zip with one folder that holds all of that is fine too.
   It is downloaded again only when a newer release is published; files the previous release had and the new one does
   not are removed.
2. **The `.jar` files in the Cloudflare R2 bucket** (`mod`), into `_client/game/mods` (made if missing). The access
   server lists them and signs a 15-minute download link for each, for whitelisted players only, so the launcher holds
   no R2 key and a player taken off the whitelist cannot download them. Only new or changed jars are downloaded, 8 at a
   time; jars removed from the bucket are removed from `mods`.

**Repair files** downloads both again and writes them over what is there. The launcher records what it installed in
`_client/game/.oalgocraft-install.json` and only ever removes files listed there: a player's own extra mods and settings
stay. Folders that are links (a developer's copy links `kubejs` and `defaultconfigs` to this repository) are skipped.

No release yet, or GitHub not answering: the launcher says so and keeps the installed pack.
