# MonoLib 4.1.2 (Minecraft 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream:** `Mods-For-Lupin/MonoLib` (`26.3` branch, commit `97d5939`)
- **License:** Unlicense
- **Artifact:** `io.github.jason13official.monolib:monolib-neoforge-26.4:4.1.2` (`monolib-neoforge-26.4-4.1.2.jar`)
- **Toolchain:** NeoForge ModDevGradle `2.0.150`, Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25`

## Port Summary
- Updated `gradle.properties` and `build.gradle` to target Minecraft `26.4`, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`, and ModDevGradle `2.0.150`; disabled `:fabric` in `settings.gradle` so the NeoForge build runs cleanly on 26.4.
- Updated `MapCodecs.java` for 26.4 registry types: `BuiltInRegistries.RULE_TEST_TYPE` (`MapCodec<? extends RuleTest>`) and `BuiltInRegistries.COMMAND_ARGUMENT_TYPE` (`SerializableArgument.Type<?>`).
- Updated `NeoForgeRegistryHelper.java` to use `Item.Properties#spawns(EntityType<?>)` in place of `spawnEgg(...)`.
- Verified JAR (`testzip()==None`, `class major <= 69`, `0` GL/GLFW/GlStateManager references).
