## Testing script bug fixes

- Fixed lock-directory creation, stale-lock takeover races, NeoForge args guards, and crash-safe log flushing
  in `boot_lock.py`, `mc_server_test.py`, and `au_measure.py`.
- Fixed `au_client_measure.py` moving Almost Unified JARs outside `try/finally`, empty `rss_mb` crashes, ZGC heap
  parsing, and midnight log wrap-around.
- Fixed `bench_client.py` passing the detected Java major version to `client_args()`, empty `rss_mb` crashes, and
  ZGC heap parsing; fixed `bench_server.py` 2-part profile parsing and log handle closing.
- Fixed `profile_server.py` JFR locale number parsing, `rcon.py` packet-size check/socket cleanup/context manager,
  `server_loader.py` manual `sha1` formatting/empty `JAVA_HOME`/`.pyc` skip, `setup_test_server.py` `allow-flight`
  CRLF/EOF handling, `progression_test.py`/`team_test.py` UTF-8 quest loading and CLI validation, `feature_test.py`
  exact online player matching, `grab_window.py` minimized-window guard and GDI cleanup, and
  `toggle_radiante_rtx.ps1` validating the replacement JAR before moving the active shader JAR.
- Added `scripts/test_testing_scripts.py`.
