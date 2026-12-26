# Quark-Suite-26.4.jar — Apply & Publish `patch_swarm_p2z_quark_dev_cape_26_4.py`

- **Task:** `port-26-apply-lost-jar-patches` (partial progress)
- Applied `port/tools/patch_swarm_p2z_quark_dev_cape_26_4.py --apply` to `Quark-Suite-26.4.jar` (`Checked Quark-Suite-26.4.jar: 0 problem(s)`), fixing the `CapeLayer.submit:58` `NullPointerException` when rendering players without a Mojang cape (including the offline `Dev` profile).
- Verified in-game via `dev_launch.py` (`exit code 0`, clean shutdown).
- Published updated `Quark-Suite-26.4.jar` (`15,038,530` B, `SHA-256: 994d4649edf8d39f588a92540ff00dc9549431411d7c8b28a17f8066a1a6ed9a`, `ETag: 4f784353dc516a55d5253bf2430c49e5`) to R2 bucket `mod`.
- Remaining in `port-26-apply-lost-jar-patches`: `patch_swarm_loot` and `patch_swarm_v24_gui_text_alpha`.
