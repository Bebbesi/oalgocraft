#!/usr/bin/env sh
# OalgoCraft dedicated server: installs/updates the server into _dedicated/ from this clone, then starts it.
# Options are passed through, e.g.:  ./start-server.sh --update --xmx 10 --restart
# All options: python3 scripts/server_loader.py --help   (details in documentation/SERVER.md)
cd "$(dirname "$0")" || exit 1
HAS_JAVA_OPT=0
for ARG in "$@"; do
    case "$ARG" in
        --) break ;;
        --java|--java=*|-h|--help) HAS_JAVA_OPT=1; break ;;
    esac
done
[ "$HAS_JAVA_OPT" -eq 1 ] || command -v java >/dev/null 2>&1 || { echo "The OalgoCraft server needs Java 25. Install it, then run this again."; exit 1; }
# Probe each candidate: on Windows (Git Bash) python3 can be the Microsoft Store stub, which exists but doesn't run.
for PY in python3 python; do
    "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1 && exec "$PY" scripts/server_loader.py "$@"
done
echo "The OalgoCraft server loader needs Python 3.9 or newer."
exit 1
