# MC 26.4 port wave 5 + Repo/CI, Java 26+ & JAR Merge optimizations

- **Repo & CI audit (`port/REPO_CI_AUDIT.md`)**: PR #10 verified **6/6 GitHub CI checks PASS** and `MERGEABLE`; removed stale worktree `<stale-worktree>` and deleted 5 merged local branches (`ci-config`, `pass4-content-performance`, `pass5-ui-curios-mekanism`, `pass6-accessories-lock-bridge-test`, `pr-9`). Listed 5 merged remote branches awaiting user confirmation.
- **6 new pack-blocker / upstream-PR-ready MC 26.4 jars compiled into git-ignored `_build/port-26-jars/`** (**28 own/ported jars total**, **0** direct OpenGL/OpenGLES/GLFW/`GlStateManager`/`blaze3d/opengl` hits across all 28):
  - `ftb-library-neoforge-26.4.0.1.jar` (`516` classes, 0 GL/RS)
  - `ftb-teams-neoforge-26.4.0.5.jar` (`176` classes, 0 GL/RS)
  - `puffish_skills-0.19.2-26.4-neoforge.jar` (`329` classes, 0 GL)
  - `almostunified-neoforge-26.4-0.0.0.jar` (`150` classes, 0 GL)
  - `hapi-neoforge-26.4-1.2.1.jar` (`164` classes, 0 GL)
  - `rhino-2101.2.8-local.1797283071.jar` (`982 KB`, 0 GL, published to `mavenLocal()`)
- **Wave 3 runtime fixes + 88/90-jar server integration test (`port/INTEGRATION_TEST_W5.md`)**: fixed `atlas-lib` (`FuelHandler`), `rpl` (`ServerEntityMixin`), and `bookshelf-lib` (`PermissionLevel.providerCheck()`). Server booted cleanly (**`Done (21.780s)!`**, `rc=0`) with **88 jars together** (`69` BUMP + `19` ported).
- **Mod optimizations (`port/MOD_OPTIMIZATIONS.md`)**: fixed `torchmaster torchdump` (`identifier()`), `cerbons-api` `openExtendedMenu` (`writeClientSideData`), and replaced **all `@Overwrite` mixins** in `noisiumforked` with 2 targeted `@Redirect`s (`17.6 KB -> 14.5 KB`).
- **Java 26+ upgrade & AOT benchmark (`port/JAVA26_REPORT.md`)**: downloaded portable Temurin `26.0.2.1+1` into `_build/jdk26` (SHA-256 verified) and upgraded `port/platform/run-server.ps1` (`-JdkDir`, `-AotTrain`, `-UseZGC`, `-EnableNativeAccess`). On 81 jars: JDK 26 + G1 + CompactObjectHeaders + 171.6 MB AOT cache cut wall startup from **`117.67s -> 67.05s` (-43.0%)** and MC `Done` from **`5.944s -> 1.478s` (-75.1%)**.
- **Category JAR Merger (`port/tools/merge_mod_jars.py`, `port/JAR_MERGE_BENCHMARK.md`)**: built `Mekanism-Bundle-26.4.jar` (4→1), `Moogs-Bundle-26.4.jar` (3→1), and `Xaero-Bundle-26.4.jar` (2→1, -14.0% size). Merging 7 jars into 2 bundles cut `EarlyServiceDiscovery` `74 -> 69`, MC `Done` **`1.835s -> 0.954s` (-48.0%)**, wall **`44.317s -> 36.781s` (-17.0%)**, and RSS **`1413.6 MB -> 1182.3 MB` (-231.3 MB / -16.4%)**.
- **QA (`port/REVIEW_SCASSABALLE_W5.md`)**: re-exported 3 flattened Wave 5 patches (`skills`, `hybrid-api`, `almostunified`) with real newlines and normalized mixed EOLs in `torchmaster`/`cerbons-api`.
- The 1.21.1 pack is unchanged.
