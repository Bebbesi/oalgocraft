#!/usr/bin/env sh
# OalgoCraft dedicated server: installs/updates the server into _dedicated/ from this clone, then starts it.
# Options are passed through, e.g.:  ./start-server.sh --update --xmx 10 --restart
# All options: python3 scripts/server_loader.py --help   (details in documentation/SERVER.md)
cd "$(dirname "$0")" || exit 1
HAS_JAVA_OPT=0
JAVA_ARG=""
NEXT_IS_JAVA=0
for ARG in "$@"; do
    if [ "$NEXT_IS_JAVA" -eq 1 ]; then
        JAVA_ARG="$ARG"
        NEXT_IS_JAVA=0
        continue
    fi
    case "$ARG" in
        --) break ;;
        -h|--help) HAS_JAVA_OPT=1; break ;;
        --java) HAS_JAVA_OPT=1; NEXT_IS_JAVA=1 ;;
        --java=*) HAS_JAVA_OPT=1; JAVA_ARG="${ARG#--java=}" ;;
    esac
done

JAVA_BIN="$JAVA_ARG"
JAVA_EXTRA=0
if [ "$HAS_JAVA_OPT" -eq 0 ]; then
    if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
        JAVA_BIN="$JAVA_HOME/bin/java"
        JAVA_EXTRA=1
    elif command -v java >/dev/null 2>&1; then
        JAVA_BIN="$(command -v java)"
    else
        echo "The OalgoCraft server needs Java 25. Install it or set JAVA_HOME, then run this again."
        exit 1
    fi
fi

if [ -n "$JAVA_BIN" ] && [ -x "$JAVA_BIN" ]; then
    JAVA_VER_LINE=$("$JAVA_BIN" -version 2>&1 | sed -n '1p')
    JAVA_MAJOR=$(printf '%s\n' "$JAVA_VER_LINE" | sed -n 's/.*"\([0-9][0-9]*\).*/\1/p')
    if [ -n "$JAVA_MAJOR" ] && [ "$JAVA_MAJOR" -lt 25 ] 2>/dev/null; then
        echo "The OalgoCraft server needs Java 25 or newer (found Java $JAVA_MAJOR from $JAVA_BIN). Set JAVA_HOME or pass --java."
        exit 1
    fi
fi

# Probe each candidate: on Windows (Git Bash) python3 can be the Microsoft Store stub, which exists but doesn't run.
for PY in python3 python; do
    if "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        if [ "$JAVA_EXTRA" -eq 1 ]; then
            exec "$PY" scripts/server_loader.py --java "$JAVA_BIN" "$@"
        else
            exec "$PY" scripts/server_loader.py "$@"
        fi
    fi
done
echo "The OalgoCraft server loader needs Python 3.9 or newer."
exit 1
