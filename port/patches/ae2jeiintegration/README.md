# ae2jeiintegration — Superseded by `AE2-Suite-26.4.jar` (DO NOT SHIP)

## Decision
**SUPERSEDED / REDUNDANT** — Do NOT ship a standalone `ae2jeiintegration` JAR alongside `AE2-Suite-26.4.jar` (`ae2 26.4.0-homebaked`).

## Class-by-Class Proof (23/23 runtime classes covered built-in)
Bytecode inspection of `C:\oalgo_v3_test\game\mods\AE2-Suite-26.4.jar` confirms AE2 26.4 already ships **53** classes (28 top-level) under `appeng/client/integrations/jei/*` (plus `appeng/api/integrations/jei/*`). Every single runtime class in `tamaized/ae2jeiintegration` (`sources/ae2jeiintegration/repo`, 37 `.java` files including 14 `package-info.java`) maps 1:1 to a built-in AE2 26.4 class:

| `tamaized.ae2jeiintegration` class | Built-in `AE2-Suite-26.4.jar` counterpart |
| --- | --- |
| `AE2JEIIntegration` | `appeng.core.AppEng` (built-in plugin discovery) |
| `api.integrations.jei.IngredientConverter` | `appeng.api.integrations.jei.*` |
| `api.integrations.jei.IngredientConverters` | `appeng.api.integrations.jei.*` |
| `integration.modules.jei.JEIPlugin` | `appeng.client.integrations.jei.JEIPlugin` |
| `integration.modules.jei.AEGuiContainerHandler` | `appeng.client.integrations.jei.JEIPlugin` (registered inline) |
| `integration.modules.jei.Colors` | `appeng.client.integrations.jei.ViewBasedCategory` / AE2 palette |
| `integration.modules.jei.FacadeRegistryPlugin` | `appeng.client.integrations.jei.FacadeRegistryPlugin` |
| `integration.modules.jei.FluidBlockRenderer` | `appeng.client.integrations.jei.FluidBlockRenderer` |
| `integration.modules.jei.GenericEntryStackHelper` | `appeng.client.integrations.jei.GenericEntryStackHelper` |
| `integration.modules.jei.GhostIngredientHandler` | `appeng.client.integrations.jei.GhostIngredientHandler` |
| `integration.modules.jei.JeiRuntimeAdapter` | `appeng.client.integrations.jei.JeiItemListModAdapter` |
| `integration.modules.jei.categories.AttunementCategory` | `appeng.client.integrations.jei.AttunementCategory` |
| `integration.modules.jei.recipes.AttunementRecipe` | `appeng.client.integrations.jei.AttunementDisplay` |
| `integration.modules.jei.categories.CertusGrowthCategory` | `appeng.client.integrations.jei.CertusGrowthCategory` |
| `integration.modules.jei.categories.ChargerCategory` | `appeng.client.integrations.jei.ChargerCategory` |
| `integration.modules.jei.categories.CondenserCategory` | `appeng.client.integrations.jei.CondenserCategory` |
| `integration.modules.jei.categories.EntropyManipulatorCategory` | `appeng.client.integrations.jei.EntropyManipulatorCategory` |
| `integration.modules.jei.categories.InscriberRecipeCategory` | `appeng.client.integrations.jei.InscriberRecipeCategory` |
| `integration.modules.jei.categories.TransformCategory` | `appeng.client.integrations.jei.TransformCategory` |
| `integration.modules.jei.categories.ViewBasedCategory` | `appeng.client.integrations.jei.ViewBasedCategory` |
| `integration.modules.jei.converters.FluidIngredientConverter` | `appeng.client.integrations.jei.FluidIngredientConverter` |
| `integration.modules.jei.converters.ItemIngredientConverter` | `appeng.client.integrations.jei.ItemIngredientConverter` |
| `integration.modules.jei.drawables.CyclingDrawable` | `appeng.client.integrations.jei.CyclingDrawable` |
| `integration.modules.jei.drawables.DrawableIcon` | `appeng.client.integrations.jei.IconDrawable` |
| `integration.modules.jei.subtypes.FacadeSubtypeInterpreter` | `appeng.client.integrations.jei.JEIPlugin` (built-in subtype) |
| `integration.modules.jei.transfer.AbstractTransferHandler` | `appeng.client.integrations.jei.transfer.AbstractTransferHandler` |
| `integration.modules.jei.transfer.EncodePatternTransferHandler` | `appeng.client.integrations.jei.transfer.EncodePatternTransferHandler` |
| `integration.modules.jei.transfer.UseCraftingRecipeTransfer` | `appeng.client.integrations.jei.transfer.UseCraftingRecipeTransfer` |

## Addon Compatibility Proof (`wcwt`, `ae2lt`)
A bytecode constant-pool scan across all classes in `AE2-Suite-26.4.jar` confirmed:
- **0 classes** reference any `tamaized/ae2jeiintegration/*` descriptor or type!
- `com.moakiee.ae2lt.integration.jei.JEIPlugin` imports `appeng/client/integrations/jei/transfer/EncodePatternTransferHandler` directly.
- `com.lhy.wcwt.compat.jei.Ae2JeiIntegrationCompat` and `com.moakiee.ae2lt.integration.jei.compat.ae2jeiintegration.AE2JeiIntegrationCompat` only carry the optional `"ae2jeiintegration"` mod-id string in `META-INF/neoforge.mods.toml` (lines 777, 950, 1146).

## Risk if Shipped
Shipping `ae2jeiintegration` alongside `AE2-Suite-26.4.jar` would register duplicate JEI categories, duplicate transfer handlers, duplicate ghost handlers, and duplicate facade registry plugins — breaking AE2's built-in JEI integration.
