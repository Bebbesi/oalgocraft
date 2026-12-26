# GPU, CUDA database and DeltaNet: evaluation for the OalgoCraft server

> [!NOTE]
> **Historical pre-port evaluation (2026-12-12, MC 1.21.1).** On **Minecraft 26.4 (`v1.0.26`)**, OalgoCraft ships **`GPUCraft v2.0.6`** (`gpucraft-2.0.6.jar`, server-only) alongside the **`OalgoCraft.Server.exe`** desktop manager; see [SERVER.md](SERVER.md) and [PERFORMANCE.md](PERFORMANCE.md) for current server tuning. The original 2026-12-12 DRAKE666 study is preserved below.

Date: 2026-12-12. Test machine: "DRAKE666".
- CPU: Ryzen 7 9700X, 8 cores / 16 threads, AVX-512.
- RAM: 32 GB DDR5-6000.
- GPU: GTX 1080 Ti 11 GB (Pascal GP102, driver 582.78).
- Disk: NVMe.

The request was to:
- run chunk loading and pre-calculation on the GPU with a custom CUDA kernel;
- back the server with a CUDA-accelerated SQL database;
- support every NVIDIA and AMD GPU;
- check whether a Triton DeltaNet network would reduce latency.

This page records what was measured and why each idea was or was not built. Short answer: a custom kernel, a GPU
database and DeltaNet would not make this server faster. An existing GPU world-generation mod, WGAccel, might; see
section 2a. What was done instead is in [PERFORMANCE.md](PERFORMANCE.md).

## 1. Where the server actually spends its time

Measured with Java Flight Recorder during a 1,681-chunk Chunky pre-generation on a fresh world. The recording is
`_build/profile/baseline_4g_jfr.jfr` and the analyser is `scripts/jfr_hotspots.py` / `jfr view hot-methods`.

| Share of CPU samples | Method |
|---|---|
| 58.6 % | `PerlinNoise.getValue(double, double, double, double, double, boolean)`, vanilla terrain noise |
| 5.0 % | `ImprovedNoise.p(int)`, the noise permutation table |
| 4.1 % + 1.8 % + 1.7 % | `Climate$RTree` search, i.e. biome lookup (Biolith hooks into it) |
| 2.5 % | `Aquifer.computeSubstance` |
| 2.0 % + 1.3 % + 1.0 % | density-function splines, `Ap2`, `NoiseInterpolator` |
| rest (< 1 % each) | surface rules, Beardifier (mixin-wrapped), Spelunkery's FastNoiseLite, palettes, features |

Two facts follow from this:

- Generation is bound by double-precision noise. All of it runs inside Minecraft's data-driven `DensityFunction`
  graph, which mods modify: Terralith and Tectonic noise settings, Biolith, Lithostitched, the Beardifier mixin,
  structure terrain adaptation.
- Chunk *loading*, as opposed to generation, means reading a region file, decompressing it and deserialising
  NBT. That is disk and allocator work, not arithmetic.

## 2. CUDA kernel for chunk generation and loading: not built

| Question | Finding |
|---|---|
| Is the hot code GPU-shaped? | Partly. Noise for many blocks is data-parallel. But it is reached through a tree of density functions, splines, caches and interpolators that mods change at runtime. A kernel would need a compiler from every mod's density functions to CUDA, kept in step with each mod update. |
| Precision | Vanilla noise is `double`. On Pascal GP102, FP64 runs at 1/32 of FP32. That gives the 1080 Ti about 0.35–0.43 TFLOPS FP64 at its 1.58–1.92 GHz clocks. The 9700X has 8 cores × 2 AVX-512 FMA pipes × 8 doubles × 2 FLOP ≈ 1.2–1.4 TFLOPS FP64 at 4.7–5.5 GHz. **The CPU has more double-precision throughput than this GPU.** |
| Use FP32 on the GPU instead? | Not possible. Terrain must be bit-identical to the CPU path. Every chunk generated on the CPU later (player-driven generation, other servers with the same seed, Chunky on another machine) must line up at chunk borders. FP32 noise produces visible seams and different worlds. |
| The other ~40 % | Features, carvers, structure placement, surface rules and the mod hooks (Spelunkery, YUNG's, Lootr, etc.) are branchy sequential Java code. They cannot leave the JVM. |
| Transfer cost | One JNI/CUDA round-trip per chunk section, plus copying the result back into Java palettes, would eat into a gain that FP64 already rules out. |
| Loading | Region I/O and NBT deserialisation are not arithmetic. The GPU cannot speed them up. |
| "All NVIDIA and AMD GPUs" | It would need a second backend (HIP or OpenCL) with the same bit-exact guarantee. The two native libraries would also be the least portable part of the pack. |

What was done instead (measured, see PERFORMANCE.md):
- Biolith's resilient feature indexer is now forced (`defaultconfigs/biolith/general.json`, which is where Biolith
  reads its config on NeoForge). The log no longer shows "Vanilla feature indexer failed; retrying…": about 1 s of
  wasted worker time per start or `/reload`. The 5–6 s "Can't keep up" right after start-up is still there
  (5.2–5.5 s with the fix, 5.4–6.0 s before, seven starts), so that stall is not the indexer.
- The heap and GC are sized from measurements.
- The storage options were benchmarked.
- `scripts/profile_server.py`, `scripts/bench_server.py` and `scripts/jfr_hotspots.py` are now in the repository.
- Chunky pre-generation is documented in SERVER.md as the way to "pre-calculate" chunks. It uses every CPU core
  and runs before players arrive.

### 2a. WGAccel: an existing GPU world-generation mod (found 2026-12-12, not yet trialled)

[GPUcraft](https://github.com/Bebbesi/GPUcraft), a Windows server manager, installs **Worldgen Accelerator
(WGAccel)**. WGAccel (github.com/Arona74/wgaccel, MIT, NeoForge 1.21.1 build 0.72.0) does what section 2 calls
impractical to write from scratch: it generates GPU programs from the world's own density functions and surface
rules. Those programs run:
- the noise fill, aquifers, ore veins and surface rules;
- biome climate.

It also keeps worlds block-for-block identical: it re-computes every 64th chunk on the CPU and switches off any GPU
pass that differs. Its default backend is OpenCL, through the graphics driver, so NVIDIA, AMD and Intel all work;
CUDA and HIP are optional. So the precision and determinism objections above are answered by that project's live
parity checks, not avoided.

What has to be measured before it can go in the pack:
- **Fit.**
  - WGAccel is built and benchmarked for FreeTerraForged + C2ME. OalgoCraft has neither: C2ME was rejected for the
    AE2 hang.
  - Its README notes that on vanilla-style terrain some GPU passes "can be slower than CPU", and the 1080 Ti's FP64
    rate is low.
  - Terralith 2.6.2, Biolith 3.0.14 and Lithostitched are on its verified list. Noisium, which the pack uses for the
    same noise code, is not.
- **Trust.** The mod is AI-written by its own description and asks users to back up worlds. It loads native GPU code
  into the server (the server also needs its LWJGL jar).
- **Method.**
  - The jars were downloaded from the project's GitHub release and checked against the published sha256
    (`wgaccel-neoforge-0.72.0+mc1.21.1.jar`, `wgaccel-lwjgl-server-3.3.3.jar`).
  - `setup_test_server.py` can put them on the test server only (`OALGO_TRIAL_MODS`, never in `mods/`).
  - The test is the same `bench_server.py` run as the baseline, plus WGAccel's own log markers: `GPU backend`,
    `self-test: BIT-IDENTICAL`, parity counts.
  - The trial was not run: it waits for the owner's go-ahead.

## 3. CUDA-accelerated SQL database: not built

The server has no SQL workload:
- Worlds are stored in Anvil region files (NBT, deflate or LZ4).
- Player data, FTB Quests/Teams progress and mod data are NBT or SNBT files.
- No installed mod queries a relational database.

A GPU database (for example HeavyDB or BlazingSQL-style engines) speeds up large analytical scans. Nothing in a
Minecraft tick looks like that: each access is a small random read or write of one chunk or one player.
Introducing a database would mean replacing vanilla storage, which every mod also reads and writes. That is
neither safe nor faster.

The storage path that does exist was measured instead: region-file compression (deflate vs LZ4) and
`sync-chunk-writes`. The results are in PERFORMANCE.md.

## 4. Triton / DeltaNet network for latency: not built

DeltaNet is a linear-attention sequence model, and Triton is a GPU kernel language for writing such models.
Neither is a networking technology.

Player latency is made of three parts:
- the network round trip (Tailscale/Internet);
- the server tick: measured median MSPT is 0.56 ms out of a 50 ms budget while generating chunks;
- the client frame time.

A neural network in that path would only add inference time. Minecraft already does client-side movement
prediction. The model would have nothing to learn that the protocol does not already state exactly.

What reduces latency in practice:
- keep MSPT low, which it is;
- avoid GC pauses, which is the reason for the GC profile choice in PERFORMANCE.md;
- keep the server on the same network as the players, or on Tailscale with a direct (not relayed) path;
- the existing `packet-fixer` and `clumps` mods.

## 5. Using the rest of DRAKE666's hardware

| Hardware | Use |
|---|---|
| 16 CPU threads | Worldgen already runs on the worker pool (`Worker-Main-*` threads in the profile). Chunky keeps them busy. C2ME would parallelise further, but its NeoForge 1.21.1 build is alpha and has an open server-hang bug with AE2 (C2ME issue #98), so it was not added. |
| 32 GB RAM | The server heap is sized from the measured peak (PERFORMANCE.md). The client keeps its own 8 GB. The two fit side by side. |
| NVMe | Keep the world on the NVMe drive. LZ4 region compression trades disk space for less CPU; see PERFORMANCE.md for whether it helped here. |
| GTX 1080 Ti | Rendering on the client: Sodium, Iris shaders, ImmediatelyFast, Entity Culling and Particle Core. This is where the GPU helps. |
| Radeon iGPU | Unused. Nothing in the server can use it safely. |
