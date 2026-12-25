- **port-26 (W5 DH):** new `port/tools/patch_w5_dh_sync_and_upgrade_26_4.py` serves already-cached server sections
  under `syncOnLoginRateLimiter` instead of throttling them behind `generationRequestRateLimiter`, disables
  `dto.applyToChildren` on coarse `CHUNKS_ONLY` client updates (`detailLevel > 6`) to prevent fabricated `DL=0`
  `DOWN_SAMPLED` flat-cube stubs and timestamp poisoning, and clears sticky `regenerateLeaf` when fully generated
  `FEATURES`/`LIGHT` data arrives.
