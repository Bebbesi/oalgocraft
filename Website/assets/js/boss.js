/* OalgoCraft — boss.html: the boss of each Age. Quest data comes from data.js; where and how to
   find each boss is written here from the pack's configs and the mods' own files. */
(function () {
  "use strict";
  var OC = window.OC;
  var root = document.getElementById("bosses");
  if (!OC || !root) return;
  var D = OC.D, el = OC.el;

  // where: where it lives or how it is summoned. how: how the fight starts. note: pack-specific advice.
  var INFO = {
    "minecraft:zombie": {
      where: "Roams the Overworld surface at dusk and night, and lurks inside unlit shallow caves.",
      how: "Defeat 100 zombies wearing full Primitive armor and sword. Place torches behind you and step back between swings to avoid getting boxed in."
    },
    "minecraft:skeleton": {
      where: "Spawns across night plains and dark caves.",
      how: "Defeat 100 skeletons with your Stone Sword and armor. Strafe sideways and hug rock corners between arrows; their bones supply bone meal and arrows."
    },
    "minecraft:drowned": {
      where: "Patrols rivers, beaches, and shallow coastlines at dusk or night.",
      how: "Defeat 30 Drowned with your full Copper armor and sword. Fight from dry ground or shallow steps to dodge thrown tridents."
    },
    "minecraft:enderman": {
      where: "Roams open plains and deserts at night.",
      how: "Hunt 10 Endermen in full Bronze armor. Stand beneath a 2-block-high roof so they cannot reach you; their Ender Pearls open the gateway to The Bumblezone."
    },
    "minecraft:ravager": {
      where: "Comes with pillager raids. Kill a captain (the Pillager with the banner) and drink the Ominous Bottle it drops: entering a village with Bad Omen starts the raid.",
      how: "The first Ravager appears in the third wave."
    },
    "minecraft:evoker": {
      where: "Lives in woodland mansions in dark forests. Village Cartographers sell the Woodland Explorer Map, which leads to the nearest one.",
      how: "On Normal and Hard, Evokers also arrive with raids; on Easy they do not."
    },
    "minecraft:elder_guardian": {
      where: "In ocean monuments, three per monument.",
      how: "While alive they inflict Mining Fatigue over a wide area around the monument: killing one is enough for the quest."
    },
    "mowziesmobs:umvuthi": {
      where: "In the Umvuthana Grove, found in savanna biomes.",
      how: "Bring your full Bronze Age armor set, weapon and healing supplies before challenging the Sunbird."
    },
    "mowziesmobs:frostmaw": {
      where: "Sleeps in snowy biomes, excluding oceans, rivers, beaches, forests and taigas. Mowzie's Mobs does not generate its bosses in biomes added by other mods.",
      how: "It regenerates while asleep. If you die and respawn nearby, it returns to full health."
    },
    "aether:slider": {
      where: "In the Aether's bronze dungeon.",
      how: "Optional: the quest does not block progress to the next Age."
    },
    "minecraft:wither": {
      where: "Summoned: four blocks of Soul Sand (or Soul Soil) in a T shape with three Wither Skeleton Skulls on top. Wither Skeletons live in Nether fortresses.",
      how: "Summon it far from your base: it explodes when it appears and destroys blocks.",
      warn: "The Nether Star unlocks in Age 6, while crafting a Beacon stays sealed until Age 13."
    },
    "ars_nouveau:wilden_boss": {
      where: "Summoned with Ars Nouveau's Summon Wilden ritual on the Ritual Brazier, augmented with a Wilden Spike, a Wilden Horn and a Wilden Wing. The Spike drops from the Wilden Defender (cold biomes), the Horn from the Wilden Hunter, the Wing from the Wilden Stalker.",
      how: "The ritual destroys blocks around the brazier: set it up outdoors."
    },
    "mowziesmobs:ferrous_wroughtnaut": {
      where: "Locked in its Wrought Chamber, in any biome except oceans. Here too only Minecraft biomes count.",
      how: "If you die and respawn nearby, it returns to full health."
    },
    "undergarden:forgotten_guardian": {
      where: "Inside the Catacombs structure in The Undergarden.",
      how: "Bring your full Electrical Age armor set, weapon and healing supplies."
    },
    "minecraft:ender_dragon": {
      where: "In the End, on the central island. The portal is found in strongholds: Eyes of Ender show the way.",
      how: "First destroy the End crystals on top of the pillars: they heal the dragon."
    },
    "minecraft:warden": {
      where: "In ancient cities, in the Deep Dark. It appears when Sculk Shriekers are activated repeatedly.",
      how: "It is almost blind and hunts by sound: move while sneaking."
    },
    "aether:sun_spirit": {
      where: "In the Gold Dungeon in The Aether.",
      how: "Speak to the Sun Spirit and deflect its ice orbs back to break its shield and damage it."
    },
    "aether:valkyrie_queen": {
      where: "In the Silver Dungeon in The Aether.",
      how: "Collect ten Victory Medals from Valkyries in the Silver Dungeon to challenge the Queen."
    },
    "eternal_starlight:starlight_golem": {
      where: "Inside the underground Golem Forge in Eternal Starlight (beat The Gatekeeper at Overworld Portal Ruins for the Orb of Prophecy, or craft one).",
      how: "Hold Redstone in your off-hand and use a Seeking Eye to track the Golem Forge, then break the Golem's armor cycles inside its chamber."
    },
    "occultism:afrit_unbound": {
      where: "Summoned with Abras' Open Conjure pentacle from the Dictionary of Spirits (orange, lime, white, and gray chalks, 8 candles, 8 skeleton skulls, sacrificial bowls with netherrack, an iesnium ingot, flint and steel, gunpowder, a Book of Binding: Afrit, and a cow sacrificed nearby).",
      how: "Bring Fire Resistance and full Celestial Gold gear to banish it for Afrit Essence."
    },
    "draconicevolution:draconic_guardian": {
      where: "On the Chaos Island, in the End. The islands sit on a 10,000 block grid: in a test world the first one was at X 10000, Z 0.",
      how: "First disable the guardian crystals, then break the shield, and only then the health. The pack uses the mod's own shield and health values."
    },
    "cataclysm:the_harbinger": {
      where: "Inside the Ancient Factory (track it with a Mech Eye) and awaken it with a Nether Star.",
      how: "Optional: dodge its laser sweeps and homing missiles to earn Witherite Ingots for explosive Cataclysm artillery."
    },
    "cataclysm:ignis": {
      where: "In the Burning Arena, a structure of the Nether Wastes.",
      how: "Wake it by placing Burning Ashes on the Fire Altar in the middle of the arena."
    }
  };

  var nav = document.getElementById("boss-nav");
  var navLinks = [];
  root.textContent = "";

  function fact(label, value) {
    return [el("dt", {text: label}), el("dd", null, value)];
  }

  D.ages.forEach(function (a) {
    a.bosses.forEach(function (b, i) {
      if (b.entity === "cataclysm:ender_guardian") return; // the final fight has its own section
      var info = INFO[b.entity] || {};
      var q = a.quests.filter(function (x) { return x.key === b.quest; })[0];
      var id = b.mandatory ? "boss-" + a.n : "boss-" + a.n + "-" + b.entity.split(":")[1];
      var name = OC.entityName(b.entity);
      var en = D.entities[b.entity] && D.entities[b.entity].name;
      var deps = q ? q.deps.map(function (k) {
        var d = a.quests.filter(function (x) { return x.key === k; })[0];
        return el("a", {href: "quest.html#" + k}, d ? d.title : k);
      }) : [];
      var depNodes = [];
      deps.forEach(function (d, j) { if (j) depNodes.push(j === deps.length - 1 ? " and " : ", "); depNodes.push(d); });

      if (nav) {
        var link = el("a", {href: "#" + id}, [el("span", {class: "n", text: a.n}), OC.swatch(a.n), el("span", {text: name})]);
        navLinks.push(link);
        nav.appendChild(el("li", null, link));
      }

      root.appendChild(el("article", {class: "boss", id: id, "aria-labelledby": id + "-t"}, [
        el("span", {class: "age-num", style: "--c:" + a.color, text: a.n, "aria-hidden": "true"}),
        el("div", null, [
          el("h3", {id: id + "-t"}, [
            name,
            b.mandatory ? null : [" ", el("span", {class: "badge opt", text: "optional"})],
            en && en !== name ? el("span", {class: "alias", lang: "en", text: en}) : null
          ]),
          el("dl", {class: "facts"}, [
            fact("Age", OC.agePill(a.n)),
            fact("Quest", q ? [el("a", {href: "quest.html#" + q.key}, q.title), b.mandatory ? " · mandatory" : " · optional"] : "—"),
            depNodes.length ? fact("Unlocks after", depNodes) : null,
            info.where ? fact("Where", info.where) : null,
            info.how || (!info.where && q) ? fact("Good to know", info.how || q.desc.join(" ")) : null
          ]),
          info.warn ? el("div", {class: "note warn"}, el("p", null, [el("strong", {text: "Warning. "}), info.warn])) : null
        ])
      ]));
    });
  });

  if (nav) {
    var fin = el("a", {href: "#finale"}, [el("span", {class: "n", text: 16}), OC.swatch(16), el("span", {text: "The Singularity"})]);
    navLinks.push(fin);
    nav.appendChild(el("li", null, fin));
  }
  OC.sideNav(navLinks);
  OC.revealHash();
})();
