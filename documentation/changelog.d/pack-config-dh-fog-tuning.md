### Changed
- Tuned Distant Horizons shaders-off fog defaults in `config/DistantHorizons.toml` so fog starts farther out and is less dense across distant LODs (`farFogStart`: `"0.4"` -> `"0.75"`, `farFogDensity`: `"2.5"` -> `"1.2"`, `heightFogDensity`: `"20.0"` -> `"5.0"`). Kept `enableSsao = false`.
