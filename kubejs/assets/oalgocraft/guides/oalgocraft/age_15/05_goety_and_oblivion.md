---
navigation:
  title: 5. Goety & Oblivion Realm
  parent: index.md
  position: 50
  icon: goety:dark_fabric
item_ids:
  - oalgocraft:attunement_age15
  - goety:dark_fabric
  - goety:night_beacon
  - goety:soul_emerald
  - goety:ectoplasm
  - goety:shadow_essence
  - goety:cursed_ingot
  - goety:totem_of_souls
  - goety:arca
  - goety:dark_altar
  - goety:pedestal
  - goety:dark_wand
  - goety:necro_cape
  - goety:dark_robe
  - minecraft:string
  - minecraft:lapis_lazuli
  - minecraft:amethyst_shard
  - minecraft:ancient_debris
---

# 5. Goety & Oblivion Realm

With Ignitium claimed, attune yourself to Oblivion and weave Goety's occult fabrics.

## Step 4/5: Attune to Oblivion (`a15_step_abyssal_stock`)

Craft <ItemLink id="oalgocraft:attunement_age15" /> to link directly to **Oblivion** (`oalgocraft:age15`). Right-click in the Overworld to enter and right-click inside Oblivion to return home (with automatic obsidian landing pad if spawn hovers over void).

<RecipeFor id="oalgocraft:attunement_age15" fallbackText="Check JEI for the exact Age 15 Attunement recipe." />

## Step 5/5: Weave Dark Fabric (`a15_step_dark_fabric`)

Craft **4×** <ItemLink id="goety:dark_fabric" />.

- **Verified recipe:** Dark Fabric uses <ItemLink id="minecraft:string" />, <ItemLink id="minecraft:lapis_lazuli" />, and <ItemLink id="minecraft:amethyst_shard" /> — **not** ectoplasm!
- It forms the base for occult gear like <ItemLink id="goety:dark_robe" /> and <ItemLink id="goety:necro_cape" />.

<RecipeFor id="goety:dark_fabric" fallbackText="String, lapis lazuli, and amethyst shard." />

## Goety Soul Energy & Optional Night Beacon (`a15_storage`)

- Fill a <ItemLink id="goety:totem_of_souls" /> by defeating undead mobs, then bind a base <ItemLink id="goety:arca" /> and surround a <ItemLink id="goety:dark_altar" /> with <ItemLink id="goety:pedestal" /> blocks to channel Goety rituals and <ItemLink id="goety:dark_wand" /> foci.
- Gather <ItemLink id="goety:ectoplasm" /> from Goety undead drops and crypt chests, and refine <ItemLink id="goety:cursed_ingot" /> and <ItemLink id="goety:shadow_essence" />.
- *(Optional)* **`a15_storage`** — Raise a <ItemLink id="goety:night_beacon" />. Note: this is a rare **Apostle** boss drop/ritual beacon that plunges the area into perpetual night — not a storage chest! (Rewards an <ItemLink id="cataclysm:abyss_eye" />.)

## Optional: Oblivion (`a15_frontier`)

Enter `oalgocraft:age15` with extreme caution — it is the pack's most hostile frontier:

- **Maximum spawn rule:** `monster_spawn_light_level: 15` — **torches DO NOT stop mob spawns**!
- **No safe respawn:** **Both beds and respawn anchors fail** (`bed_works: false`, `respawn_anchor_works: false`).
- **Environment:** Pitch black (`ambient_light: 0.0`), skeletal eroded blackstone/deepslate islands over void, sculk shriekers (Warden danger!), wither skeletons, ghasts, blazes, and phantoms.
- **Rewards:** Rare <ItemLink id="minecraft:ancient_debris" /> veins and obsidian monoliths, plus **2×** Totems of Undying from the quest!
