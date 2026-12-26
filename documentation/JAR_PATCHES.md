# Patches for the mod jars

Most mod jars of the 26.4 pack are changed by scripts in `port/tools` (`patch_*.py`). `port/jar-patches.json` is the one
list of these scripts: which jars each one changes, how to start it, and in which order they run.

## Why it matters

The jars are not in git. When a mod is updated or a suite is fused again, every patch for that jar has to be applied
again. Without the list, nobody can tell which of the 772 scripts in `port/tools/` (`659` unique scripts listed across
`794` entries in `patches`, plus `113` in `old` as of `v1.0.26`) those are. A forgotten one brings an old bug or crash
back without any error message.

## Adding a patch

1. Write `port/tools/patch_<name>_26_4.py` with these two calls:
   - `--check <jar or folder>` ends with 0 only if the patch is in the jar. It ends with another code if the patch or
     the jar is missing, and never writes.
   - `--apply <jar or folder>` applies the patch in place. A second run changes nothing.
2. Add it at the **end** of `patches` in `port/jar-patches.json`:

   ```json
   {
     "script": "patch_example_26_4.py",
     "jars": ["Example-26.4.jar"],
     "check": ["--check", "{mods}/Example-26.4.jar"],
     "apply": ["--apply", "{mods}/Example-26.4.jar"]
   }
   ```

   `{mods}` stands for the folder with the jars. Use the file names of the jars that players get. If a jar is renamed or
   fused into a suite, change its name here in the same pull request.
   A script that changes one jar per call has one entry for each jar.
3. Run `python port/tools/jar_patches.py check`, and `verify` on a folder with the patched jar.

## Commands

| Command | What it does |
| --- | --- |
| `python port/tools/jar_patches.py list Quark` | shows the patches for jars with this text in the name, in order |
| `python port/tools/jar_patches.py verify <mods>` | shows which patches the jars in a folder have; changes nothing |
| `python port/tools/jar_patches.py apply <mods>` | applies the missing patches in order; use a copy of the folder |
| `python port/tools/jar_patches.py check` | checks the list itself, without jars |

`--jar <text>` limits `verify` and `apply` to some jars. The scripts need Java 25 and the ASM 9 jars.

A patch can write a call to a method that does not exist: it compiles, its `--check` passes, and the game stops when a
player reaches that code. After new patches and before a release, compare the jars with the previous ones:

    python port/tools/check_jar_links.py --before <old mods> --after <new mods> --libraries <client libraries>

It lists the calls in the changed classes that do not work any more, and the classes that Java refuses to load because
of a wrong stack frame. `BasicVerifier` of ASM does not find the second kind. The list has to be empty.

## How we get there

The change comes in steps, so that work in progress can go on.

1. **Now:** the list exists and `scripts/ci_checks.py` reports `0` warnings and `0` problems on `main`. Any new script that is not in it gives a warning in `scripts/ci_checks.py`, never an error.
2. **Next:** the scripts under `old` in the list are sorted, a few at a time. Each one moves to `patches`, or is deleted
   if its fix is no longer needed. Whoever changes one of these scripts sorts it in the same pull request.
3. **Later:** when open pull requests with new scripts are merged, the warning becomes an error.
4. **At the end:** `old` is empty, and `apply` builds the jars of a release from the unpatched ones.

Steps 2 and 3 are the tasks `port-26-sort-old-jar-patches` and `tooling-require-listed-jar-patches`.
