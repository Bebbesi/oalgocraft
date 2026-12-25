- **port-26 (W5):** registered `port/tools/patch_dh_seedgen_perf_fix_26_4.py` (from PR #955) in
  `port/jar-patches.json` and added `port/tools/patch_w5_seedgen_gating_26_4.py` right after it to remove
  `RenderThreadBudgetMixin`, `GeneratorBusyMixin`, `FullDataSourceV2RepoMixin`, and `RepoWriteInvalidationMixin` from
  `seedrenderer.dh.mixins.json` and gate `ClientRetrievalMixin` and `ClientGenerationGateMixin` behind
  `SeedGenConfig.get().enabled`.
