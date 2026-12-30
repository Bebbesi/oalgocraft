/* OalgoCraft — ricette.html: every crafting recipe the pack adds, from data.js. */
(function () {
  "use strict";
  var OC = window.OC;
  if (!OC) return;
  var D = OC.D, el = OC.el;

  var ARMOR = ["helmet", "chestplate", "leggings", "boots"];
  var ARMOR_SET = {helmet: true, chestplate: true, leggings: true, boots: true};
  // what a tier can mine, read from the vanilla "incorrect for" tag it uses
  var MINES_AS = {
    "minecraft:incorrect_for_wooden_tool": "like wood",
    "minecraft:incorrect_for_stone_tool": "like stone",
    "minecraft:incorrect_for_iron_tool": "like iron",
    "minecraft:incorrect_for_diamond_tool": "like diamond",
    "minecraft:incorrect_for_netherite_tool": "like netherite"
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
  if (materials) {
    var matFrag = document.createDocumentFragment();
    D.recipes.materials.forEach(function (r) { matFrag.appendChild(card(r)); });
    materials.appendChild(matFrag);
  }

  var relics = document.getElementById("relics");
  if (relics) {
    var relFrag = document.createDocumentFragment();
    D.recipes.relics.forEach(function (r) { relFrag.appendChild(card(r)); });
    relics.appendChild(relFrag);
  }

  var sigils = document.getElementById("sigils");
  if (sigils) {
    var sigFrag = document.createDocumentFragment();
    D.recipes.sigils.forEach(function (r) {
      var dimId = "oalgocraft:age" + r.output.slice(-2);
      sigFrag.appendChild(card(r, el("p", {class: "small"}, ["Leads to ", OC.dimLink(dimId)])));
    });
    sigils.appendChild(sigFrag);
  }

  var guide = document.getElementById("guide");
  if (guide) guide.appendChild(card(D.recipes.guide));

  // ---------------------------------------------------------------- gear
  var select = document.getElementById("tier");
  var detail = document.getElementById("tier-detail");
  var tiersByAge = {};
  D.gear.forEach(function (g) { tiersByAge[g.age] = g; });

  function pieceId(g, type) { return "oalgocraft:" + g.tier + "_" + type; }

  function statLine(type, p) {
    if (ARMOR_SET[type]) {
      return "Armor " + OC.fmt(p.armor) + " · Toughness " + OC.fmt(p.toughness) + " · Durability " + OC.num(p.durability);
    }
    return "Damage " + OC.fmt(p.attack_damage) + " · Speed " + OC.fmt(p.attack_speed) + " · Durability " + OC.num(p.durability);
  }

  function statsTable(g) {
    var head = el("tr", null, [
      el("th", {scope: "col", text: "Piece"}),
      el("th", {scope: "col", class: "num", text: "Damage"}),
      el("th", {scope: "col", class: "num", text: "Attack speed"}),
      el("th", {scope: "col", class: "num", text: "Armor"}),
      el("th", {scope: "col", class: "num", text: "Toughness"}),
      el("th", {scope: "col", class: "num", text: "Knockback res."}),
      el("th", {scope: "col", class: "num", text: "Durability"}),
      el("th", {scope: "col", class: "num", text: "Enchantability"})
    ]);
    var rows = D.gear_types.map(function (t) {
      var p = g.pieces[t];
      var armor = !!ARMOR_SET[t];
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
      el("caption", {class: "visually-hidden", text: "Stats: " + g.name}),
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
        el("h3", {text: g.name}),
      ])
    ]));
    detail.appendChild(el("dl", {class: "facts tier-facts"}, [
      el("dt", {text: "Age"}), el("dd", null, OC.agePill(n)),
      el("dt", {text: "Material (M)"}), el("dd", null, OC.chip(g.material)),
      el("dt", {text: "Handle (H)"}), el("dd", null, OC.chip(g.handle)),
      el("dt", {text: "Mines"}), el("dd", {text: (MINES_AS[g.drop_tag] || g.drop_tag) + " · mining speed " + OC.fmt(tool.mining_speed)})
    ]));
    var grid = el("div", {class: "cards gear"});
    D.gear_types.forEach(function (t) {
      var id = pieceId(g, t);
      var r = OC.recipeGrid({output: id, pattern: D.recipes.gear_shapes[t], key: {M: g.material, H: g.handle}});
      grid.appendChild(el("article", {class: "panel recipe-card"}, [
        el("header", {class: "card-head"}, [OC.icon(id, 24), el("h4", {text: OC.itemName(id)})]),
        r.grid,
        el("p", {class: "small muted", text: statLine(t, g.pieces[t])}),
        OC.overlapFor(id).length ? el("p", {class: "small warn-text"}, el("a", {href: "#conflitti"}, "Recipe conflict")) : null
      ]));
    });
    detail.appendChild(grid);
    detail.appendChild(statsTable(g));
    if (scroll) detail.scrollIntoView();
  }

  if (select) {
    D.gear.forEach(function (g) {
      select.appendChild(el("option", {value: g.age, text: g.age + " · " + g.name}));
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
      el("th", {scope: "col", text: "Age"}),
      el("th", {scope: "col", text: "Set"}),
      el("th", {scope: "col", text: "Material"}),
      el("th", {scope: "col", text: "Mines"}),
      el("th", {scope: "col", class: "num", text: "Mining speed"}),
      el("th", {scope: "col", class: "num", text: "Tool durability"}),
      el("th", {scope: "col", class: "num", text: "Sword damage"}),
      el("th", {scope: "col", class: "num", text: "Armor (set)"}),
      el("th", {scope: "col", class: "num", text: "Toughness (piece)"}),
      el("th", {scope: "col", class: "num", text: "Armor durability"})
    ])));
    table.appendChild(el("tbody", null, D.gear.map(function (g) {
      var armorTotal = ARMOR.reduce(function (s, t) { return s + g.pieces[t].armor; }, 0);
      return el("tr", null, [
        el("td", null, OC.agePill(g.age)),
        el("td", null, el("a", {href: "#tier-" + g.age}, g.name)),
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
      el("th", {scope: "col", text: "OalgoCraft recipe"}),
      el("th", {scope: "col", text: "Same recipe as"}),
      el("th", {scope: "col", text: "Mod"}),
      el("th", {scope: "col", text: "Age of the other item"})
    ])));
    var rows = [];
    // the spear and the shovel share one shape in every set: one row says it for all sixteen
    var spearShovelRe = /^oalgocraft:.+_shovel$/;
    var spearShovelTargetRe = /^oalgocraft:.+_spear$/;
    var spearShovelCount = 0;
    var spearShovelShown = false;
    D.overlaps.forEach(function (o) {
      if (spearShovelRe.test(o.a) && spearShovelTargetRe.test(o.b)) spearShovelCount++;
    });
    D.overlaps.forEach(function (o) {
      if (spearShovelRe.test(o.a) && spearShovelTargetRe.test(o.b)) {
        if (spearShovelShown) return;
        spearShovelShown = true;
        rows.push(el("tr", null, [
          el("td", null, "Shovel of every set (" + spearShovelCount + (spearShovelCount === 1 ? " set)" : " sets)")),
          el("td", null, "Spear of the same set"),
          el("td", {text: "OalgoCraft"}),
          el("td", {text: "the same"})
        ]));
        return;
      }
      var ours = o.source.indexOf("KubeJS") >= 0;
      var other = o.b_name ? el("span", {class: "chip plain", title: o.b}, el("span", {text: o.b_name.name})) : OC.chip(o.b);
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
