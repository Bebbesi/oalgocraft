/* OalgoCraft — ricette.html: every crafting recipe the pack adds, from data.js. */
(function () {
  "use strict";
  var OC = window.OC;
  if (!OC) return;
  var D = OC.D, el = OC.el;

  var TYPE_IT = {
    pickaxe: "Piccone", axe: "Ascia", shovel: "Pala", hoe: "Zappa", sword: "Spada", spear: "Lancia",
    dagger: "Pugnale", greatsword: "Spadone", halberd: "Alabarda", battle_axe: "Ascia da battaglia",
    helmet: "Elmo", chestplate: "Pettorale", leggings: "Gambali", boots: "Stivali"
  };
  var TOOLS = ["pickaxe", "axe", "shovel", "hoe"];
  var WEAPONS = ["sword", "spear", "dagger", "greatsword", "halberd", "battle_axe"];
  var ARMOR = ["helmet", "chestplate", "leggings", "boots"];
  // what a tier can mine, read from the vanilla "incorrect for" tag it uses
  var MINES_AS = {
    "minecraft:incorrect_for_wooden_tool": "come il legno",
    "minecraft:incorrect_for_stone_tool": "come la pietra",
    "minecraft:incorrect_for_iron_tool": "come il ferro",
    "minecraft:incorrect_for_diamond_tool": "come il diamante",
    "minecraft:incorrect_for_netherite_tool": "come la netherite"
  };

  function ageOf(id) { var it = D.items[id]; return it ? it.age : null; }

  function card(recipe, extra) {
    var g = OC.recipeGrid(recipe);
    var age = ageOf(recipe.output);
    return el("article", {class: "panel recipe-card", id: recipe.output.split(":")[1]}, [
      el("header", {class: "card-head"}, [
        OC.icon(recipe.output, 24),
        el("h3", {text: OC.itemName(recipe.output)})
      ]),
      age ? el("p", {class: "small"}, OC.agePill(age)) : null,
      g.grid,
      g.legend,
      extra || null
    ]);
  }

  // ---------------------------------------------------------------- materials, relics, sigils, guide
  var materials = document.getElementById("materials");
  if (materials) D.recipes.materials.forEach(function (r) { materials.appendChild(card(r)); });

  var relics = document.getElementById("relics");
  if (relics) D.recipes.relics.forEach(function (r) { relics.appendChild(card(r)); });

  var sigils = document.getElementById("sigils");
  if (sigils) D.recipes.sigils.forEach(function (r) {
    var dimId = "oalgocraft:age" + r.output.slice(-2);
    sigils.appendChild(card(r, el("p", {class: "small"}, ["Porta a ", OC.dimLink(dimId)])));
  });

  var guide = document.getElementById("guide");
  if (guide) guide.appendChild(card(D.recipes.guide));

  // ---------------------------------------------------------------- gear
  var select = document.getElementById("tier");
  var detail = document.getElementById("tier-detail");
  var tiersByAge = {};
  D.gear.forEach(function (g) { tiersByAge[g.age] = g; });

  function pieceId(g, type) { return "oalgocraft:" + g.tier + "_" + type; }

  function statLine(type, p) {
    if (ARMOR.indexOf(type) >= 0) {
      return "Armatura " + OC.fmt(p.armor) + " · Robustezza " + OC.fmt(p.toughness) + " · Durabilità " + OC.num(p.durability);
    }
    return "Danno " + OC.fmt(p.attack_damage) + " · Velocità " + OC.fmt(p.attack_speed) + " · Durabilità " + OC.num(p.durability);
  }

  function statsTable(g) {
    var head = el("tr", null, [
      el("th", {scope: "col", text: "Pezzo"}),
      el("th", {scope: "col", class: "num", text: "Danno"}),
      el("th", {scope: "col", class: "num", text: "Velocità d'attacco"}),
      el("th", {scope: "col", class: "num", text: "Armatura"}),
      el("th", {scope: "col", class: "num", text: "Robustezza"}),
      el("th", {scope: "col", class: "num", text: "Contraccolpo"}),
      el("th", {scope: "col", class: "num", text: "Durabilità"}),
      el("th", {scope: "col", class: "num", text: "Incantabilità"})
    ]);
    var rows = D.gear_types.map(function (t) {
      var p = g.pieces[t];
      var armor = ARMOR.indexOf(t) >= 0;
      function cell(v) { return el("td", {class: "num", text: v == null ? "—" : v}); }
      return el("tr", null, [
        el("th", {scope: "row"}, OC.chip(pieceId(g, t))),
        cell(armor ? null : OC.fmt(p.attack_damage)),
        cell(armor ? null : OC.fmt(p.attack_speed)),
        cell(armor ? OC.fmt(p.armor) : null),
        cell(armor ? OC.fmt(p.toughness) : null),
        cell(armor ? Math.round(p.knockback_resistance * 100) + "%" : null),
        cell(OC.num(p.durability)),
        cell(p.enchantability)
      ]);
    });
    return el("div", {class: "table-wrap"}, el("table", null, [
      el("caption", {class: "visually-hidden", text: "Statistiche: " + g.name_it}),
      el("thead", null, head), el("tbody", null, rows)
    ]));
  }

  function showTier(n, scroll) {
    var g = tiersByAge[n];
    if (!g || !detail) return;
    if (select) select.value = String(n);
    var a = OC.age(n);
    var tool = g.pieces.pickaxe;
    detail.textContent = "";
    detail.appendChild(el("header", {class: "tier-head"}, [
      el("span", {class: "age-num small", style: "--c:" + a.color, text: n}),
      el("div", null, [
        el("h3", {text: g.name_it}),
        el("p", {class: "muted small", lang: "en", text: g.name_en})
      ])
    ]));
    detail.appendChild(el("dl", {class: "facts tier-facts"}, [
      el("dt", {text: "Età"}), el("dd", null, OC.agePill(n)),
      el("dt", {text: "Materiale (M)"}), el("dd", null, OC.chip(g.material)),
      el("dt", {text: "Manico (H)"}), el("dd", null, OC.chip(g.handle)),
      el("dt", {text: "Scava"}), el("dd", {text: (MINES_AS[g.drop_tag] || g.drop_tag) + " · velocità di scavo " + OC.fmt(tool.mining_speed)})
    ]));
    var grid = el("div", {class: "cards gear"});
    D.gear_types.forEach(function (t) {
      var id = pieceId(g, t);
      var r = OC.recipeGrid({output: id, pattern: D.recipes.gear_shapes[t], key: {M: g.material, H: g.handle}});
      grid.appendChild(el("article", {class: "panel recipe-card"}, [
        el("header", {class: "card-head"}, [OC.icon(id, 24), el("h4", {text: OC.itemName(id)})]),
        r.grid,
        el("p", {class: "small muted", text: statLine(t, g.pieces[t])}),
        OC.overlapFor(id).length ? el("p", {class: "small warn-text"}, el("a", {href: "#conflitti"}, "Ricetta in conflitto")) : null
      ]));
    });
    detail.appendChild(grid);
    detail.appendChild(statsTable(g));
    if (scroll) detail.scrollIntoView();
  }

  if (select) {
    D.gear.forEach(function (g) {
      select.appendChild(el("option", {value: g.age, text: g.age + " · " + g.name_it}));
    });
    select.addEventListener("change", function () {
      history.replaceState(null, "", "#tier-" + select.value);
      showTier(+select.value, false);
    });
  }

  // comparison table of the sixteen sets
  var table = document.getElementById("tier-table");
  if (table) {
    table.appendChild(el("thead", null, el("tr", null, [
      el("th", {scope: "col", text: "Età"}),
      el("th", {scope: "col", text: "Set"}),
      el("th", {scope: "col", text: "Materiale"}),
      el("th", {scope: "col", text: "Scava"}),
      el("th", {scope: "col", class: "num", text: "Velocità di scavo"}),
      el("th", {scope: "col", class: "num", text: "Durabilità strumenti"}),
      el("th", {scope: "col", class: "num", text: "Danno spada"}),
      el("th", {scope: "col", class: "num", text: "Armatura (set)"}),
      el("th", {scope: "col", class: "num", text: "Robustezza (pezzo)"}),
      el("th", {scope: "col", class: "num", text: "Durabilità armatura"})
    ])));
    table.appendChild(el("tbody", null, D.gear.map(function (g) {
      var armorTotal = ARMOR.reduce(function (s, t) { return s + g.pieces[t].armor; }, 0);
      return el("tr", null, [
        el("td", null, OC.agePill(g.age)),
        el("td", null, el("a", {href: "#tier-" + g.age}, g.name_it)),
        el("td", null, OC.chip(g.material)),
        el("td", {text: MINES_AS[g.drop_tag] || g.drop_tag}),
        el("td", {class: "num", text: OC.fmt(g.pieces.pickaxe.mining_speed)}),
        el("td", {class: "num", text: OC.num(g.pieces.pickaxe.durability)}),
        el("td", {class: "num", text: OC.fmt(g.pieces.sword.attack_damage)}),
        el("td", {class: "num", text: armorTotal}),
        el("td", {class: "num", text: OC.fmt(g.pieces.helmet.toughness)}),
        el("td", {class: "num", text: OC.num(g.pieces.helmet.durability)})
      ]);
    })));
  }

  // ---------------------------------------------------------------- overlaps
  var ot = document.getElementById("overlap-table");
  if (ot) {
    ot.appendChild(el("thead", null, el("tr", null, [
      el("th", {scope: "col", text: "Ricetta di OalgoCraft"}),
      el("th", {scope: "col", text: "Stessa ricetta di"}),
      el("th", {scope: "col", text: "Mod"}),
      el("th", {scope: "col", text: "Età dell'altro oggetto"})
    ])));
    var rows = [];
    // the spear and the shovel share one shape in every set: one row says it for all sixteen
    var spearShovel = D.overlaps.filter(function (o) {
      return /^oalgocraft:.+_shovel$/.test(o.a) && /^oalgocraft:.+_spear$/.test(o.b);
    });
    D.overlaps.forEach(function (o) {
      if (spearShovel.indexOf(o) >= 0) {
        if (o !== spearShovel[0]) return;
        rows.push(el("tr", null, [
          el("td", null, "Pala di ogni set (" + spearShovel.length + " set)"),
          el("td", null, "Lancia dello stesso set"),
          el("td", {text: "OalgoCraft"}),
          el("td", {text: "la stessa"})
        ]));
        return;
      }
      var ours = o.source.indexOf("KubeJS") >= 0;
      var other = o.b_name ? el("span", {class: "chip plain", title: o.b}, el("span", {text: o.b_name.it})) : OC.chip(o.b);
      rows.push(el("tr", null, [
        el("td", null, OC.chip(o.a)),
        el("td", null, other),
        el("td", {text: ours ? "OalgoCraft" : OC.modTitle(o.b.split(":")[0])}),
        el("td", null, o.b_age ? OC.agePill(o.b_age) : "—")
      ]));
    });
    ot.appendChild(el("tbody", null, rows));
  }

  // ---------------------------------------------------------------- #tier-N links
  function fromHash(scroll) {
    var m = /^#tier-(\d+)$/.exec(location.hash);
    if (m && tiersByAge[+m[1]]) showTier(+m[1], scroll);
    return !!m;
  }
  window.addEventListener("hashchange", function () { fromHash(true); });
  if (!fromHash(true)) {
    showTier(1, false);
    OC.revealHash();
  }
})();
