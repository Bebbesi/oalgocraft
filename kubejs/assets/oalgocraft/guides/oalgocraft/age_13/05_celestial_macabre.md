---
navigation:
  title: 5. Celestial Realm & Macabre
  parent: index.md
  position: 50
  icon: oalgocraft:attunement_age13
item_ids:
  - oalgocraft:attunement_age13
  - minecraft:beacon
  - macabre:abhorrent_block
  - macabre:abhorrent_ore
  - macabre:blood_clot
  - minecraft:enchanted_golden_apple
---

# 5. Celestial Realm & Macabre

Step 5 of the research line binds your travel sigil to the Divine Age sky dimension, while Macabre opens two brutal optional realms.

## Step 5/5: Attunement Sigil (`a13_step_celestial_gold`)

Craft <ItemLink id="oalgocraft:attunement_age13" />.

- **How it works:** Right-click the sigil in the Overworld to teleport straight into **The Celestial Realm** (`oalgocraft:age13`). Right-click it again while inside `oalgocraft:age13` to return to the Overworld.
- **Safety feature:** If the destination spawn point sits over empty void, OalgoCraft automatically generates a 5×5 obsidian landing pad beneath your feet.
- Note that the sigil recipe differs from <ItemLink id="oalgocraft:relic_divine" /> — always check the live recipe grid below or JEI before crafting!

<RecipeFor id="oalgocraft:attunement_age13" fallbackText="Check JEI for the exact Age 13 Attunement recipe." />

## Optional: The Celestial Realm (`a13_frontier`)

Enter `oalgocraft:age13` once you have your Celestial Gold sword and Nether Star research done (rewards an <ItemLink id="minecraft:enchanted_golden_apple" /> and 310 XP).

- **Biomes:** `sunlit_archipelago` (golden meadow sky islands, cyan pools) and `radiant_sanctum` (smooth quartz plazas, luminous pillars).
- **Environment:** Permanent noon (`fixed_time: 6000`), high ambient light (`0.35`), beds work normally (`respawn_anchor_works: false`).
- **Hazards:** Open void between islands and patrolling **breezes**, **blazes**, and **phantoms** under shaded overhangs.
- **Resources:** Abundant **celestial gold veins**, quartz, glowstone pockets, and ideal scenic space for sunlit sky citadels.

## Optional: Macabre Realms

Under `config/oalgocraft/ages.json`, both Macabre dimensions unlock in Age 13:

- **`a13_frontier_extra_macabre_limbo`** — Visit `macabre:limbo`. Expect hostile Blood Moon skies and <ItemLink id="macabre:abhorrent_block" /> formations.
- **`a13_frontier_extra_macabre_the_pit`** — Visit `macabre:the_pit`. Bring a Fortune pickaxe for <ItemLink id="macabre:abhorrent_ore" />, reliable recall scrolls, and extra healing food.

> **Prep tip:** Keep your <ItemLink id="oalgocraft:attunement_age13" /> or Waystone return scrolls on your hotbar when scouting sky islands or Macabre pits — knockback over the void is the #1 cause of deaths in this era.
