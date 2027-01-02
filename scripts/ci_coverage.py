#!/usr/bin/env python3
"""Every tracked file is checked by CI. Usage: python scripts/ci_coverage.py [--list] | --pin <file>...

Each file in `git ls-files` must match one rule of RULES (first match wins). A rule either checks the file here (it
parses, its links resolve, the binary decodes or has the pinned hash) or names the CI step that checks it (Java, C#,
JavaScript, shell, PowerShell); for those, this script confirms the step is still in .github/workflows/ci.yml.
A file no rule matches fails the run, so a new kind of file cannot go unchecked. Standard library only.
Note: stdlib has no YAML parser, so check_yaml catches tab indentation only (workflow YAML is parsed by GitHub).
"""
import builtins, configparser, fnmatch, gzip, hashlib, html.parser, json, lzma, os, re, struct, subprocess
import symtable, sys, threading, tomllib, zlib
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "ci.yml")
PINNED = os.path.join(ROOT, "ci", "pinned.sha256")
_CONFLICT_RE = re.compile(r"^(?:<<<<<<< |>>>>>>> )", re.M)


class Bad(Exception):
    pass


def text(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if b"\0" in data:
        raise Bad("NUL byte in a text file")
    try:
        s = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise Bad(f"not UTF-8: {e}")
    if b"<<<<<<< " in data or b">>>>>>> " in data:
        if _CONFLICT_RE.search(s):
            raise Bad("merge conflict marker")
    return s


# --- JSON, JSON5 and SNBT -------------------------------------------------------------------------------------------

def loads_json_with_line_comments(s):
    """Parse JSON after blanking whole-line // comments (allowed by mod configs such as tectonic.json)."""
    if "//" in s:
        s = "\n".join("" if l.lstrip().startswith("//") else l for l in s.splitlines())
    return json.loads(s)


def check_json(path):
    loads_json_with_line_comments(text(path))


JSON5_TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<str>"(?:[^"\\\n]|\\.|\\\n)*"|'(?:[^'\\\n]|\\.|\\\n)*')
  | (?P<num>[+-]?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|Infinity|NaN))
  | (?P<word>[A-Za-z_$][\w$]*)
  | (?P<punct>[{}\[\]:,])
""", re.X | re.S)


def parse_json5(s):
    """Validate JSON5 / JSONC iteratively (no recursion limit risk): comments, trailing commas, single quotes,
    unquoted keys, hex, Infinity and NaN."""
    if "//" not in s and "/*" not in s and "'" not in s:
        try:
            json.loads(s)
            return
        except ValueError:
            pass
    tokens, pos = [], 0
    while pos < len(s):
        m = JSON5_TOKEN.match(s, pos)
        if not m:
            raise Bad(f"unexpected character {s[pos]!r} at offset {pos}")
        pos = m.end()
        if m.lastgroup != "ws":
            tokens.append((m.lastgroup, m.group()))
    tokens.append(("end", ""))

    # Stack frames: [open_tok, state] where state is:
    #   obj: "key_or_close" -> "colon" -> "value" -> "comma_or_close"
    #   arr: "value_or_close" -> "comma_or_close"
    stack = []
    root_done = False
    i = 0

    def finish_value():
        nonlocal root_done
        if stack:
            stack[-1][1] = "comma_or_close"
        else:
            root_done = True

    while True:
        kind, tok = tokens[i]
        if not stack:
            if root_done:
                if kind != "end":
                    raise Bad(f"text after the value: {tok!r}")
                return
            i += 1
            if tok == "{":
                stack.append(["{", "key_or_close"])
            elif tok == "[":
                stack.append(["[", "value_or_close"])
            elif kind == "word" and tok not in ("true", "false", "null"):
                raise Bad(f"bare word {tok!r}")
            elif kind not in ("str", "num", "word"):
                raise Bad(f"unexpected {tok!r}")
            else:
                finish_value()
            continue

        frame = stack[-1]
        opener, state = frame
        close = "}" if opener == "{" else "]"
        if state == "key_or_close":
            i += 1
            if tok == close:
                stack.pop()
                finish_value()
            elif kind not in ("str", "word", "num"):
                raise Bad(f"bad key {tok!r}")
            else:
                frame[1] = "colon"
        elif state == "colon":
            i += 1
            if tok != ":":
                raise Bad(f"expected ':', got {tok!r}")
            frame[1] = "value"
        elif state == "value_or_close":
            i += 1
            if tok == close:
                stack.pop()
                finish_value()
            elif tok == "{":
                stack.append(["{", "key_or_close"])
            elif tok == "[":
                stack.append(["[", "value_or_close"])
            elif kind == "word" and tok not in ("true", "false", "null"):
                raise Bad(f"bare word {tok!r}")
            elif kind not in ("str", "num", "word"):
                raise Bad(f"unexpected {tok!r}")
            else:
                frame[1] = "comma_or_close"
        elif state == "value":
            i += 1
            if tok == "{":
                stack.append(["{", "key_or_close"])
            elif tok == "[":
                stack.append(["[", "value_or_close"])
            elif kind == "word" and tok not in ("true", "false", "null"):
                raise Bad(f"bare word {tok!r}")
            elif kind not in ("str", "num", "word"):
                raise Bad(f"unexpected {tok!r}")
            else:
                frame[1] = "comma_or_close"
        else:  # comma_or_close
            i += 1
            if tok == close:
                stack.pop()
                finish_value()
            elif tok == ",":
                frame[1] = "key_or_close" if opener == "{" else "value_or_close"
            else:
                raise Bad(f"expected ',' or '{close}', got {tok!r}")


def check_json5(path):
    """JSON5 / JSONC: comments, trailing commas, single quotes, unquoted keys, hex, Infinity and NaN."""
    parse_json5(text(path))


SNBT_TOKEN = re.compile(r"""
    (?P<ws>\s+|\#[^\n]*)
  | (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
  | (?P<arr>\[[BIL];)
  | (?P<word>[A-Za-z0-9_\-.+]+)
  | (?P<punct>[{}\[\]:,])
""", re.X | re.S)


def parse_snbt(s):
    """Validate FTB's SNBT iteratively (no recursion limit risk)."""
    tokens, pos = [], 0
    while pos < len(s):
        m = SNBT_TOKEN.match(s, pos)
        if not m:
            raise Bad(f"unexpected character {s[pos]!r} at offset {pos}")
        pos = m.end()
        if m.lastgroup != "ws":
            tokens.append((m.lastgroup, m.group()))
    tokens.append(("end", ""))

    stack = []
    root_done = False
    i = 0

    def finish_value():
        nonlocal root_done
        if stack:
            stack[-1][1] = "after_value"
        else:
            root_done = True

    while True:
        kind, tok = tokens[i]
        if not stack:
            if root_done:
                if kind != "end":
                    raise Bad(f"text after the value: {tok!r}")
                return
            i += 1
            if tok == "{" or tok == "[" or kind == "arr":
                close = "}" if tok == "{" else "]"
                stack.append([close, "obj_entry" if close == "}" else "arr_entry"])
            elif kind not in ("str", "word"):
                raise Bad(f"unexpected {tok!r}")
            else:
                finish_value()
            continue

        frame = stack[-1]
        close, state = frame
        if kind == "end":
            raise Bad(f"missing '{close}'")
        if state == "after_value":
            if tok == ",":
                i += 1
            frame[1] = "obj_entry" if close == "}" else "arr_entry"
            continue
        if state == "obj_entry":
            i += 1
            if tok == close:
                stack.pop()
                finish_value()
            elif kind not in ("str", "word"):
                raise Bad(f"bad key {tok!r}")
            else:
                frame[1] = "colon"
        elif state == "colon":
            i += 1
            if tok != ":":
                raise Bad(f"expected ':' after a key, got {tok!r}")
            frame[1] = "value"
        else:  # arr_entry or value
            i += 1
            if state == "arr_entry" and tok == close:
                stack.pop()
                finish_value()
            elif tok == "{" or tok == "[" or kind == "arr":
                child_close = "}" if tok == "{" else "]"
                stack.append([child_close, "obj_entry" if child_close == "}" else "arr_entry"])
            elif kind not in ("str", "word"):
                raise Bad(f"unexpected {tok!r}")
            else:
                frame[1] = "after_value"


def check_snbt(path):
    """FTB's SNBT: newline or comma separated entries, typed arrays, numbers with type suffixes."""
    parse_snbt(text(path))


# --- other text formats ---------------------------------------------------------------------------------------------

def check_toml(path):
    with open(path, "rb") as fh:
        if fh.read(3) == b"\xef\xbb\xbf":
            raise Bad("UTF-8 BOM in TOML file (rejected by NightConfig / TOML 1.0)")
    # neoforge.mods.toml is a Gradle template: ${mod_id} is filled in by processResources
    tomllib.loads(re.sub(r"\$\{(\w+)\}", r"\1", text(path)))


def check_ini(path):
    p = configparser.ConfigParser(strict=False, interpolation=None, allow_no_value=True, comment_prefixes=("#", ";"))
    p.read_string(text(path))


def _continued(line):
    return (len(line) - len(line.rstrip("\\"))) % 2 == 1


def check_properties(path):
    cont = False
    for n, raw in enumerate(text(path).splitlines(), 1):
        line = raw.strip()
        if cont:
            cont = _continued(line)
            continue
        if not line or line.startswith(("#", "!")):
            continue
        if not re.search(r"[=:]", line):
            raise Bad(f"line {n}: not key=value")
        cont = _continued(line)


def check_lang(path):
    cont = False
    for n, raw in enumerate(text(path).splitlines(), 1):
        line = raw.strip()
        if cont:
            cont = _continued(line)
            continue
        if not line or line.startswith(("#", "!", "//")):
            continue
        if "=" not in line:
            raise Bad(f"line {n}: not key=value")
        cont = _continued(line)


def check_forge_cfg(path):
    """Old Forge/Brandon configs: `S:key=value`, `name {` ... `}` and `key <` ... `>` lists. Brackets must balance."""
    if text(path).lstrip().startswith("{"):
        return check_json(path)  # some mods (Marie's Lib) write JSON into a .cfg
    depth = []
    for n, line in enumerate(text(path).splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.endswith("{") or s.endswith("<"):
            depth.append(s[-1])
        elif s in ("}", ">"):
            if not depth or {"}": "{", ">": "<"}[s] != depth.pop():
                raise Bad(f"line {n}: unbalanced '{s}'")
    if depth:
        raise Bad(f"{len(depth)} unclosed block(s)")


def check_xml(path):
    ET.fromstring(text(path).encode("utf-8"))


def check_yaml(path):
    """No YAML parser in the standard library: catch tabs in indentation.
    The workflow file is also parsed by GitHub on every push (a broken one fails the run)."""
    for n, line in enumerate(text(path).splitlines(), 1):
        indent = line[:len(line) - len(line.lstrip())]
        if "\t" in indent:
            raise Bad(f"line {n}: tab in indentation")


def check_css(path):
    s = re.sub(r"/\*.*?\*/", "", text(path), flags=re.S)
    if s.count("{") != s.count("}"):
        raise Bad("unbalanced braces")


_GLSL_COMMENT_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_GLSL_IF_RE = re.compile(r"^#\s*(?:if|ifdef|ifndef)\b")
_GLSL_ENDIF_RE = re.compile(r"^#\s*endif\b")
_GLSL_INC_RE = re.compile(r'^#\s*include\s+"([^"]+)"')
_SHADERS_DIR_CACHE = (None, None, None)


def check_glsl(path):
    global _SHADERS_DIR_CACHE
    src = text(path)
    stripped = _GLSL_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), src)
    if "/*" in stripped:
        raise Bad("unclosed block comment")
    if _SHADERS_DIR_CACHE[0] != ROOT:
        resolved = Path(ROOT, "shaders").resolve()
        _SHADERS_DIR_CACHE = (ROOT, resolved, str(resolved))
    shaders_dir_resolved, shader_root = _SHADERS_DIR_CACHE[1], _SHADERS_DIR_CACHE[2]
    in_shaders = Path(path).resolve().is_relative_to(shaders_dir_resolved)
    shader_root = shader_root if in_shaders else os.path.dirname(path)
    depth = 0
    for n, raw in enumerate(stripped.splitlines(), 1):
        s = raw.strip()
        if not s:
            continue
        if s[0] == "#":
            if _GLSL_IF_RE.match(s):
                depth += 1
            elif _GLSL_ENDIF_RE.match(s):
                depth -= 1
                if depth < 0:
                    raise Bad(f"line {n}: stray #endif")
            elif m := _GLSL_INC_RE.match(s):
                inc = m.group(1)
                base = shader_root if inc.startswith("/") else os.path.dirname(path)
                target = os.path.normpath(os.path.join(base, inc.lstrip("/")))
                if not os.path.exists(target):
                    raise Bad(f"line {n}: missing #include {inc}")
    if depth:
        raise Bad(f"{depth} unclosed #if block(s)")
    if stripped.count("{") != stripped.count("}"):
        raise Bad("unbalanced braces")


def local_target(path, ref):
    ref = ref.split("#", 1)[0].split("?", 1)[0]
    if not ref or re.match(r"^[a-z][a-z0-9+.-]*:|^//", ref, re.I):
        return None
    return os.path.normpath(os.path.join(os.path.dirname(path), unquote(ref)))


def check_markdown(path):
    s = re.sub(r"```.*?```|`[^`\n]*`", "", text(path), flags=re.S)
    for ref in re.findall(r"\]\(<([^>]+)>\)|\]\(([^)\s]+)\)", s):
        target = local_target(path, ref[0] or ref[1])
        if target and not os.path.exists(target):
            raise Bad(f"broken link {ref[0] or ref[1]}")


class _Html(html.parser.HTMLParser):
    OPTIONAL_END = {"p", "li", "td", "tr", "th", "option", "dt", "dd", "thead", "tbody", "tfoot", "colgroup"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, path):
        super().__init__()
        self.path, self.stack, self.errors = path, [], []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("href", "src") and value:
                target = local_target(self.path, value)
                if target and not os.path.exists(target):
                    self.errors.append(f"missing {value}")
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if tag not in self.stack:
            self.errors.append(f"stray </{tag}>")
            return
        while (open_tag := self.stack.pop()) != tag:
            if open_tag not in self.OPTIONAL_END:
                self.errors.append(f"<{open_tag}> closed by </{tag}>")


def check_html(path):
    p = _Html(path)
    p.feed(text(path))
    p.close()
    left = [t for t in p.stack if t not in _Html.OPTIONAL_END]
    if p.errors or left:
        raise Bad("; ".join(p.errors + ([f"unclosed <{left[-1]}>"] if left else [])))


def check_batch(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if b"\n" in raw.replace(b"\r\n", b""):
        raise Bad("batch file with LF line endings (cmd.exe misreads labels)")
    text(path)


def check_text(path):
    text(path)


# --- Python -----------------------------------------------------------------------------------------------------------

BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__builtins__", "__loader__",
                                 "__package__", "__path__", "__conditional_annotations__"}


def check_python(path):
    """Compiles, and every global name a function or the module reads is defined somewhere in the module."""
    src = text(path)
    compile(src, path, "exec")
    top = symtable.symtable(src, path, "exec")
    defined = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    if "*" in src and re.search(r"^\s*from\s+\S+\s+import\s+\*", src, re.M):
        return  # star imports hide the names
    missing = set()

    def walk(table):
        for s in table.get_symbols():
            if s.is_referenced() and (s.is_global() or table is top) and not s.is_assigned() \
                    and not s.is_imported() and s.get_name() not in defined and s.get_name() not in BUILTINS:
                if table is top or s.is_global():
                    missing.add(s.get_name())
        for child in table.get_children():
            walk(child)

    walk(top)
    if missing:
        raise Bad("undefined name(s): " + ", ".join(sorted(missing)))


# --- binaries -----------------------------------------------------------------------------------------------------------

def check_png(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise Bad("not a PNG")
    pos, idat, chunks = 8, bytearray(), set()
    view = memoryview(data)
    total = len(data)
    while pos < total:
        if pos + 8 > total:
            raise Bad("truncated PNG chunk header")
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        if end + 4 > total:
            raise Bad(f"truncated PNG chunk {kind.decode('latin-1', 'replace')}")
        body = view[pos + 8:end]
        crc = struct.unpack_from(">I", data, end)[0]
        if zlib.crc32(body, zlib.crc32(kind)) != crc:
            raise Bad(f"bad CRC in chunk {kind.decode('latin-1', 'replace')}")
        chunks.add(kind)
        if kind == b"IDAT":
            idat.extend(body)
        pos = end + 4
        if kind == b"IEND":
            break
    if not {b"IHDR", b"IDAT", b"IEND"} <= chunks:
        raise Bad("missing IHDR, IDAT or IEND")
    zlib.decompress(idat)


def check_ico(path):
    with open(path, "rb") as fh:
        head = fh.read(4)
    if head != b"\0\0\1\0":
        raise Bad("not an ICO file")


def check_ogg(path):
    with open(path, "rb") as fh:
        head = fh.read(4)
    if head != b"OggS":
        raise Bad("not an Ogg file")


def check_xz(path):
    with open(path, "rb") as fh:
        lzma.decompress(fh.read())


def check_nbt(path):
    """Minecraft NBT structure/schematic: optional gzip wrapper around a TAG_Compound root."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(raw)
        except (OSError, EOFError, zlib.error) as e:
            raise Bad(f"corrupt gzip NBT: {e}")
    else:
        data = raw
    if len(data) < 4 or data[0] != 0x0A:
        raise Bad("not a valid NBT compound")
    name_len = struct.unpack(">H", data[1:3])[0]
    if 3 + name_len >= len(data) or data[-1] != 0x00:
        raise Bad("truncated or unterminated NBT compound")


def check_fbx(path):
    """Kaydara binary FBX mesh: 23-byte magic header + uint32 format version."""
    with open(path, "rb") as fh:
        head = fh.read(27)
    if len(head) < 27 or head[:23] != b"Kaydara FBX Binary  \x00\x1a\x00":
        raise Bad("not a binary Kaydara FBX file")
    version = struct.unpack("<I", head[23:27])[0]
    if version < 7000:
        raise Bad(f"unsupported FBX binary version {version}")


def pinned():
    out = {}
    if os.path.exists(PINNED):
        with open(PINNED, encoding="utf-8") as fh:
            for line in fh:
                if line.strip() and not line.startswith("#"):
                    digest, name = line.rstrip("\n").split("  ", 1)
                    out[name] = digest
    return out


def committed_bytes(rel):
    """The file as git stores it, so the hash does not depend on the platform's line endings."""
    return subprocess.run(["git", "cat-file", "blob", f":{rel}"], cwd=ROOT, capture_output=True, check=True).stdout


def committed_hashes(rels):
    """Compute SHA-256 hex digests of multiple index blobs in a single `git cat-file --batch` call."""
    if not rels:
        return {}
    proc = subprocess.Popen(
        ["git", "cat-file", "--batch"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert proc.stdin is not None and proc.stdout is not None
    payload = "".join(f":{rel}\n" for rel in rels).encode("utf-8")
    out = {}

    def _feed():
        try:
            proc.stdin.write(payload)
            proc.stdin.close()
        except OSError:
            pass

    feeder = threading.Thread(target=_feed, daemon=True)
    feeder.start()
    aborted = False
    try:
        for rel in rels:
            header = proc.stdout.readline()
            if not header:
                break
            line = header.decode("utf-8", "replace").strip()
            if line.endswith(" missing"):
                continue
            parts = line.rsplit(" ", 2)
            if len(parts) != 3 or not parts[2].isdigit():
                raise Bad(f"unexpected git cat-file --batch header: {line!r}")
            remaining = int(parts[2])
            h = hashlib.sha256()
            while remaining > 0:
                chunk = proc.stdout.read(min(65536, remaining))
                if not chunk:
                    raise Bad(f"truncated git cat-file --batch stream for {rel}")
                h.update(chunk)
                remaining -= len(chunk)
            proc.stdout.read(1)  # trailing LF delimiter after object body
            out[rel] = h.hexdigest()
    except BaseException:
        aborted = True
        raise
    finally:
        # Close stdout / kill before joining feeder so a full stdin pipe can never deadlock on early exit.
        if aborted:
            proc.kill()
        if not proc.stdout.closed:
            proc.stdout.close()
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
        feeder.join(timeout=10)
        rc = proc.wait(timeout=30)
    if not aborted and rc != 0:
        raise Bad(f"git cat-file --batch exited with {rc}")
    return out


_PINNED_CACHE = None
_COMMITTED_HASH_CACHE = None


def check_pinned(path):
    rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
    table = _PINNED_CACHE if _PINNED_CACHE is not None else pinned()
    want = table.get(rel)
    if not want:
        raise Bad("third-party binary without a hash in ci/pinned.sha256 (add it after checking the file)")
    got = _COMMITTED_HASH_CACHE.get(rel) if _COMMITTED_HASH_CACHE is not None else None
    if got is None:
        got = hashlib.sha256(committed_bytes(rel)).hexdigest()
    if got != want:
        raise Bad("changed: does not match its hash in ci/pinned.sha256")


# --- rules ------------------------------------------------------------------------------------------------------------

_WORKFLOW_CACHE = (None, None)


def _workflow_text():
    global _WORKFLOW_CACHE
    st = os.stat(WORKFLOW)
    key = (WORKFLOW, st.st_mtime_ns, st.st_size)
    if _WORKFLOW_CACHE[0] != key:
        with open(WORKFLOW, encoding="utf-8") as fh:
            _WORKFLOW_CACHE = (key, fh.read())
    return _WORKFLOW_CACHE[1]


def in_workflow(*needles):
    def check(path):
        wf = _workflow_text()
        for n in needles:
            if n not in wf:
                raise Bad(f"CI step '{n}' that checks this file is missing from ci.yml")
    return check


def both(*checks):
    def check(path):
        for c in checks:
            c(path)
    return check


EXCLUDED = {}


def excluded(reason):
    def check(path):
        EXCLUDED[os.path.relpath(path, ROOT).replace(os.sep, "/")] = reason
    return check


MODS_26_4_CI = (
    "oalgocraft-core",
    "oalgocraft-client",
    "oalgomind",
    "scalablelux",
    "techoptimizer",
    "create-control",
    "create-low-heated",
    "latexcraft",
)

RULES = [
    # third-party binary data shipped in config (speech model, search index): pinned by hash
    ("config/voicespells/models/*", check_pinned),
    ("config/voicespells/stats.dat", check_pinned),
    ("config/ars_nouveau/search_index/*", check_pinned),
    ("ci/registry/*.xz", check_xz),
    ("ci/registry/STAMP", check_text),
    ("ci/pinned.sha256", check_text),
    ("*.py", check_python),
    # MC 26.4 standalone modules verified in the mods-26-4 CI job.
    *[
        (f"port/mods-src/{mod}/*.{ext}", in_workflow(f"port/mods-src/{mod}", "gradle :jar :test"))
        for mod in MODS_26_4_CI
        for ext in ("java", "gradle")
    ],
    *[
        (f"port/mods-src/{mod}/gradle/wrapper/gradle-wrapper.properties",
         both(check_properties, in_workflow(f"port/mods-src/{mod}", "gradle :jar :test")))
        for mod in MODS_26_4_CI
    ],
    # Java/Gradle files outside CI's Gradle jobs (external/local jars, playtest harness, docs templates):
    # validate text/properties directly instead of falsely matching the 1.21.1 modsrc/ `gradle build` step.
    ("port/mods-src/fastworkbench/*.java", check_text),  # needs external Placebo-Suite-26.4.jar
    ("port/mods-src/fastworkbench/*.gradle", check_text),
    ("port/mods-src/oalgocraft-port-compat/*.java", check_text),  # references local jar paths
    ("port/mods-src/oalgocraft-port-compat/*.gradle", check_text),
    ("port/mods-src/oalgocraft-port-compat/gradle/wrapper/gradle-wrapper.properties", check_properties),
    ("port/tools/playtest-mod/*.java", check_text),
    ("port/tools/playtest-mod/*.gradle", check_text),
    ("port/tools/GuiTextAlpha.java", check_text),
    ("port/docs/create-aeronautics-addons/TEMPLATE_BUILD_26_4.gradle", check_text),
    ("port/platform/client-harness/*.gradle", check_text),
    ("port/platform/client-harness/gradle/wrapper/gradle-wrapper.properties", check_properties),
    ("*.java", in_workflow("gradle build")),
    ("*.gradle", in_workflow("gradle build")),
    ("*/gradle-wrapper.properties", both(check_properties, in_workflow("gradle build"))),
    ("*.cs", in_workflow("dotnet test launcher/", "dotnet test serverlauncher/")),
    ("*.csproj", check_xml),
    ("*.xaml", check_xml),
    ("*.manifest", check_xml),
    ("kubejs/server_scripts/oalgocraft_age_books.js", in_workflow("node --check", "check_age_books.py")),
    ("*.js", in_workflow("node --check")),
    ("*.sh", in_workflow("bash -n")),
    ("*/gradlew", in_workflow("bash -n")),
    ("*.ps1", in_workflow("ParseFile")),
    ("*.bat", check_batch),
    ("*.cmd", check_batch),
    ("kubejs/assets/oalgocraft/guideme_guides/*.json", both(check_json, in_workflow("check_age_books.py"))),
    ("*.json", check_json),
    ("*.mcmeta", check_json),
    ("*.bbmodel", check_json),
    ("config/defaultoptions/extra/journeymap/config/6.0/*.config", check_json),  # JourneyMap JSON with // comments
    ("*.json5", check_json5),
    ("*.jsonc", check_json5),
    ("*.snbt", check_snbt),
    ("*.toml", check_toml),
    ("*.ini", check_ini),
    ("*.service", check_ini),  # systemd units are INI files
    ("*.properties", check_properties),
    ("*.lang", check_lang),
    ("*.cfg", check_forge_cfg),
    ("*.conf", check_text),
    ("*.yml", check_yaml),
    ("*.yaml", check_yaml),
    ("kubejs/assets/oalgocraft/guides/oalgocraft/*.md", both(check_markdown, in_workflow("check_age_books.py"))),
    ("*.md", check_markdown),
    ("*.html", check_html),
    ("*.css", check_css),
    ("*.vsh", check_glsl),
    ("*.fsh", check_glsl),
    ("*.gsh", check_glsl),
    ("*.csh", check_glsl),
    ("*.glsl", check_glsl),
    ("*.png", check_png),
    ("*.ico", check_ico),
    ("*.ogg", check_ogg),
    ("*.nbt", check_nbt),
    ("*.fbx", check_fbx),
    ("*.txt", check_text),
    ("*.jexl", check_text),
    ("*.etag", check_text),
    ("*.mcfunction", check_text),
    ("*/README", check_text),
    ("*/LICENSE", check_text),
    ("*.gitignore", check_text),
    (".gitattributes", check_text),
    ("*/CODEOWNERS", check_text),
]

_RULE_DISPATCH_KEY = None
_RULE_DISPATCH = None


def _compiled_dispatch():
    global _RULE_DISPATCH_KEY, _RULE_DISPATCH
    key = tuple(RULES)
    if key != _RULE_DISPATCH_KEY:
        exact = {}
        by_ext = {}
        general = []
        for idx, (pattern, check) in enumerate(key):
            if "/" not in pattern and pattern.startswith("*.") and not any(c in pattern[2:] for c in "*?["):
                by_ext.setdefault(pattern[1:], (idx, pattern, check))
            elif any(c in pattern for c in "/*?["):
                general.append((idx, pattern, check, re.compile(fnmatch.translate(pattern)), "/" not in pattern))
            else:
                exact.setdefault(pattern, (idx, pattern, check))
        _RULE_DISPATCH_KEY = key
        _RULE_DISPATCH = (exact, by_ext, general)
    return _RULE_DISPATCH


def rule_for(path):
    exact, by_ext, general = _compiled_dispatch()
    best_idx = 10**9
    best = (None, None)
    base = path.rsplit("/", 1)[-1]
    hit = exact.get(path) or exact.get(base)
    if hit and hit[0] < best_idx:
        best_idx, best = hit[0], (hit[1], hit[2])
    dot = base.rfind(".")
    if dot >= 0:
        ehit = by_ext.get(base[dot:])
        if ehit and ehit[0] < best_idx:
            best_idx, best = ehit[0], (ehit[1], ehit[2])
    for idx, pattern, check, rx, check_base in general:
        if idx >= best_idx:
            break
        if rx.match(path) or (check_base and rx.match(base)):
            return pattern, check
    return best


def pin(paths):
    table = pinned()
    for p in paths:
        rel = os.path.relpath(os.path.abspath(p), ROOT).replace(os.sep, "/")
        table[rel] = hashlib.sha256(committed_bytes(rel)).hexdigest()
    with open(PINNED, encoding="utf-8") as fh:
        head = [l for l in fh if l.startswith("#")]
    with open(PINNED, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(head)
        f.writelines(f"{d}  {n}\n" for n, d in sorted(table.items()))


def main():
    global _PINNED_CACHE, _COMMITTED_HASH_CACHE
    if sys.argv[1:2] == ["--pin"]:
        pin(sys.argv[2:])
        return 0
    files = subprocess.run(["git", "-c", "core.quotepath=false", "ls-files"], cwd=ROOT, capture_output=True,
                           encoding="utf-8", check=True).stdout.splitlines()
    matched = []
    pinned_rels = []
    errors, counts = [], {}
    for rel in files:
        pattern, check = rule_for(rel)
        if not check:
            errors.append(f"{rel}: no CI check covers this kind of file (add a rule to scripts/ci_coverage.py)")
            continue
        counts[pattern] = counts.get(pattern, 0) + 1
        matched.append((rel, check))
        if check is check_pinned:
            pinned_rels.append(rel)
    pinned_table = pinned()
    _PINNED_CACHE = pinned_table
    try:
        _COMMITTED_HASH_CACHE = committed_hashes(pinned_rels) if pinned_rels else {}
        for rel, check in matched:
            try:
                check(os.path.join(ROOT, rel))
            except (Bad, ValueError, SyntaxError, RecursionError, tomllib.TOMLDecodeError, configparser.Error,
                    ET.ParseError, zlib.error, struct.error, EOFError, OSError) as e:
                errors.append(f"{rel}: {e}")
    finally:
        _PINNED_CACHE = None
        _COMMITTED_HASH_CACHE = None
    stale = set(pinned_table) - set(files)
    errors += [f"ci/pinned.sha256: {n} is not tracked any more" for n in sorted(stale)]
    if "--list" in sys.argv:
        for pattern, n in sorted(counts.items(), key=lambda x: -x[1]):
            print(f"{n:6d}  {pattern}")
    for rel, reason in sorted(EXCLUDED.items()):
        print(f"excluded: {rel} ({reason})")
    for e in errors:
        print(e)
    print(f"{len(files)} files, {len(files) - len(EXCLUDED)} checked, {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
