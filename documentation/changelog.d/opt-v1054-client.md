## Shader pipeline micro-optimizations

- Hoisted shared-memory lookups in `shadowcomp.csh`, replaced per-tap bloom `exp()` calls with a multiplicative recurrence, and defaulted `CLOUDS_QUALITY` to `1.0`.
- Preserved literal `#ifdef LIGHTING_EFFECTS_BLUR_FILTER` in `shaders/dimensions/composite1.fsh` so Iris resolves the shader option menu entry cleanly with zero warnings.
