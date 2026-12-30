/* OalgoCraft — eta.html: one block per Age, built from data.js. */
(function () {
  "use strict";
  var OC = window.OC;

  /* Gear and relic recipes take the whole tag, the quest takes one item. */
  var MATERIAL_NOTE = {
    4: "Gear and relic accept any bronze ingot (#c:ingots/bronze).",
    6: "Gear and relic accept any steel ingot (#c:ingots/steel), for example the Epic Knights one, made by smelting an iron ingot in a blast furnace."
  };
  var root = document.getElementById("ages");
  if (!OC || !root) return;
  var D = OC.D, el = OC.el;

  var navList = document.getElementById("age-nav");
  var navLinks = [];
  root.textContent = "";

  var gearByAge = {};
  D.gear.forEach(function (g) { gearByAge[g.age] = g; });
  var materialByOutput = {};
  D.recipes.materials.forEach(function (r) { materialByOutput[r.output] = r; });
  var relicByOutput = {};
  D.recipes.relics.forEach(function (r) { relicByOutput[r.output] = r; });

  function pad2(n) { return n < 10 ? "0" + n : String(n); }

  function row(label, value) {
    return el("tr", null, [el("th", {scope: "row", text: label}), el("td", null, value)]);
  }

  function joinNodes(nodes, sep) {
    var out = [];
    nodes.forEach(function (n, i) { if (i) out.push(sep); out.push(n); });
    return out;
  }

  function bossLine(a, b) {
    var finalBoss = a.n === 16 && b.entity === "cataclysm:ender_guardian";
    var name = finalBoss ? "The Singularity" : OC.entityName(b.entity);
    var anchor = finalBoss ? "finale" : (b.mandatory ? "boss-" + a.n : "boss-" + a.n + "-" + b.entity.split(":")[1]);
    var link = el("a", {href: "boss.html#" + anchor}, name);
    return el("span", null, [
      link,
      finalBoss ? el("span", {class: "muted", text: " (" + OC.entityName(b.entity) + ")"}) : null,
      b.mandatory ? null : [" ", el("span", {class: "badge opt", text: "optional"})]
    ]);
  }

  function rulesCell(a) {
    if (!a.rules.length) return el("span", {class: "muted", text: "none"});
    var items = [], patterns = [];
    a.rules.forEach(function (r) {
      if (r.kind === "item") items.push(OC.chip(r.value));
      else patterns.push(el("code", {title: r.kind === "tag" ? "tag: every item with this tag" : "pattern: * stands for any text", text: r.value}));
    });
    return el("div", {class: "rules"}, [
      patterns.length ? el("p", {class: "small"}, joinNodes(patterns, " ")) : null,
      items.length ? el("div", {class: "chips"}, items) : null
    ]);
  }

  function modsCell(a) {
    var titles = [];
    a.namespaces.forEach(function (ns) {
      var t = OC.modTitle(ns);
      if (titles.indexOf(t) < 0) titles.push(t);
    });
    titles.sort(function (x, y) { return x.toLowerCase() < y.toLowerCase() ? -1 : 1; });
    if (!titles.length) return el("span", {class: "muted", text: "none"});
    return el("p", {class: "mods-line"}, [
      el("strong", {text: titles.length + " mods: "}),
      titles.join(" · ")
    ]);
  }

  function dimsCell(a) {
    var parts = [];
    if (a.dimensions.length) parts.push(el("span", null, joinNodes(a.dimensions.map(OC.dimLink), ", ")));
    else parts.push(el("span", {class: "muted", text: "no new dimension"}));
    var sigil = "oalgocraft:attunement_age" + pad2(a.n);
    if (D.items[sigil]) {
      parts.push(el("div", {class: "small", style: "margin-top:6px"}, ["Reached with: ", OC.chip(sigil)]));
    }
    return parts;
  }

  function recipeCard(title, recipe, note) {
    var g = OC.recipeGrid(recipe);
    return el("div", {class: "recipe-card"}, [el("h4", {text: title}), g.grid, g.legend, note || null]);
  }

  var rootFrag = document.createDocumentFragment();
  var navFrag = navList ? document.createDocumentFragment() : null;

  D.ages.forEach(function (a) {
    var id = "eta-" + a.n;
    var gear = gearByAge[a.n];
    var material = materialByOutput[a.signature];
    var relic = relicByOutput[a.relic];

    // side navigation
    if (navList) {
      var link = el("a", {href: "#" + id}, [
        el("span", {class: "n", text: a.n}), OC.swatch(a.n), el("span", {text: OC.shortAge(a.name)})
      ]);
      navLinks.push(link);
      navFrag.appendChild(el("li", null, link));
    }

    var table = el("table", {class: "kv"}, el("tbody", null, [
      row("Quest", [
        a.count + " in total: " + a.mandatory + " mandatory, " + a.optional + " optional. ",
        el("a", {href: "quest.html#eta-" + a.n}, "Open the chapter")
      ]),
      row("Age material", OC.chip(a.signature)),
      row("Relic", OC.chip(a.relic)),
      row("Boss", el("span", null, joinNodes(a.bosses.map(function (b) { return bossLine(a, b); }), el("br")))),
      row("Gear", gear ? [
        el("a", {href: "ricette.html#tier-" + a.n}, gear.name), " · 14 pieces"
      ] : el("span", {class: "muted", text: "—"})),
      row("Unlocked dimensions", dimsCell(a)),
      row("Exceptions", rulesCell(a)),
      row("Unlocked mods", modsCell(a))
    ]));

    var side = [];
    if (material) side.push(recipeCard("Material: " + OC.itemName(a.signature), material,
      a.n === 16 ? el("p", {class: "small muted", text: "The final boss also drops a Singularity Core."}) : null));
    else {
      var ns = a.signature.split(":")[0];
      side.push(el("div", {class: "recipe-card"}, [
        el("h4", {text: "Material: " + OC.itemName(a.signature)}),
        el("p", {class: "small"}, [
          OC.chip(a.signature), " ",
          ns === "minecraft"
            ? "is a Minecraft material, obtained as usual."
            : "comes from " + OC.modTitle(ns) + ". The material quest asks for this exact ingot."
        ]),
        MATERIAL_NOTE[a.n] ? el("p", {class: "small muted", text: MATERIAL_NOTE[a.n]}) : null
      ]));
    }
    if (relic) side.push(recipeCard("Relic: " + OC.itemName(a.relic), relic));

    rootFrag.appendChild(el("section", {class: "age-block", id: id, "aria-labelledby": id + "-t"}, [
      el("header", {class: "age-head"}, [
        el("span", {class: "age-num", style: "--c:" + a.color, text: a.n}),
        el("h2", {id: id + "-t", text: a.name}),
        el("p", null, [a.subtitle, " "])
      ]),
      el("div", {class: "age-grid"}, [
        table,
        el("div", {class: "age-side"}, side)
      ])
    ]));
  });

  if (navFrag) navList.appendChild(navFrag);
  root.appendChild(rootFrag);

  OC.sideNav(navLinks);
  OC.revealHash();
})();
