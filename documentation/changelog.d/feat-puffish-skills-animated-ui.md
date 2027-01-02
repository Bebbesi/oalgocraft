- **feat(skills-ui):** added a Vulkan-safe animated 10-branch constellation skill tree UI (`OalgoSkillsScreen`) in
  `oalgocraft-client` (pure MC 26.4 `GuiGraphicsExtractor` canvas, critically-damped `SpringCamera` pan/zoom,
  parallax starfield & branch nebulae, flowing edge energy pulses, unlock shockwave bursts, responsive HUD & EN/IT
  tooltips, keyboard navigation, and clean-room reflective `PuffishBridge`), wired via the surgical
  `port/tools/patch_puffish_skills_ui_hook_26_4.py` hook on `Puffish-Suite-26.4.jar` with full vanilla fallback
  (`-Doalgocraft.skills.ui=false`).
