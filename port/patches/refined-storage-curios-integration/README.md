# refined-storage-curios-integration (Refined Storage - Curios Integration)

- **Upstream**: https://github.com/refinedmods/refinedstorage-curios-integration
- **Branch/Base**: `main` (commit `f34f4f7`, upstream `2.0.1` for MC 26.1.2)
- **License**: `MIT`
- **Status**: `BUILD_GREEN` (**0 errors**, `0/0/0/0/0` GL, `GL11=0`, `VerifyJars` `4 cls / 20 mth / fail=0`, isolated NF `26.4.0.32-beta` server boot `Done (1.845s)!`, 0 mod loading errors)
- **Artifact**: `_build/port-26-jars/refinedstorage-curios-integration-2.0.1-26.4.jar` (`10,684` B, sha256 `ba103f3e31876f68af3a9d8f6e851d612a2c9113eaa59729bc311345eba6cd35`)
- **Patch**: `changes.patch.txt` (`5,194` B, `167` lines, UTF-8 no BOM, LF, `CR=0`, `NUL=0`, relative `a/`/`b/` paths)

## Summary of MC 26.4 / NF 26.4 Port
- Switched Gradle build from `com.refinedmods.refinedarchitect` to standalone ModDevGradle `2.0.150` targeting NeoForge `26.4.0.32-beta` and JDK 25.
- Compiled against local 26.4 parent jars (`refinedstorage-neoforge-3.2.1-26.4.jar` + `curios-neoforge-18.0.0-beta.2+26.4.jar`) via `libs/`.
- Added `neoforge` (`[26.4.0.32-beta,)`) and `minecraft` (`[26.4,26.5)`) dependency blocks in `neoforge.mods.toml`.
- Zero Java source changes required (`PlayerSlotReference` and `CuriosApi` signatures matched 26.4 directly).
