/* OalgoCraft — shared page code: navigation, item chips, crafting grids. No dependencies. */
(function () {
  "use strict";

  // ---------------------------------------------------------------- mobile navigation
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.getElementById("nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && nav.classList.contains("open")) {
        nav.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.focus();
      }
    });
  }

  var D = window.OALGO;
  if (!D) return;

  // ---------------------------------------------------------------- helpers

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      for (var k in attrs) {
        if (!Object.prototype.hasOwnProperty.call(attrs, k) || attrs[k] == null || attrs[k] === false) continue;
        if (k === "text") node.textContent = attrs[k];
        else if (k === "html") node.innerHTML = attrs[k];
        else if (k === "class") node.className = attrs[k];
        else if (k === "style") node.setAttribute("style", attrs[k]);
        else node.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
      }
    }
    if (children != null) append(node, children);
    return node;
  }

  function append(node, children) {
    if (!Array.isArray(children)) children = [children];
    children.forEach(function (c) {
      if (c == null || c === false) return;
      if (Array.isArray(c)) append(node, c);
      else node.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return node;
  }

  function fmt(n, digits) {
    if (typeof n !== "number") return String(n);
    var s = digits == null ? String(n) : n.toFixed(digits);
    return s;
  }

  function norm(s) {
    return String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function num(n) {
    // thousands with a comma
    var parts = String(n).split(".");
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return parts.join(".");
  }

  var ageByN = {};
  D.ages.forEach(function (a) { ageByN[a.n] = a; });

  function age(n) { return ageByN[n]; }

  function swatch(n) {
    var a = age(n);
    return el("span", {class: "swatch", style: "--c:" + (a ? a.color : "#777"), "aria-hidden": "true"});
  }

  function agePill(n, link) {
    var a = age(n);
    if (!a) return el("span", {class: "muted", text: "—"});
    var inner = [swatch(n), el("span", {text: n + " · " + a.name})];
    return link === false
      ? el("span", {class: "agepill"}, inner)
      : el("a", {class: "agepill", href: "eta.html#eta-" + n}, inner);
  }

  function item(id) {
    return D.items[id] || {name: id};
  }

  function itemName(id) { return item(id).name; }

  function icon(id, size) {
    var it = item(id);
    if (!it.icon) return null;
    return el("img", {class: "ico", src: it.icon, alt: "", width: size || 18, height: size || 18, loading: "lazy", decoding: "async"});
  }

  function chip(id, count) {
    var it = item(id);
    var title = id;
    return el("span", {class: "chip" + (it.icon ? "" : " plain"), title: title}, [
      icon(id),
      el("span", {text: it.name}),
      count && count > 1 ? el("span", {class: "count", text: "×" + count}) : null
    ]);
  }

  function entityName(id) {
    var e = D.entities[id];
    return e ? e.name : id;
  }

  var dimById = {};
  D.dimensions.forEach(function (d) { dimById[d.id] = d; });

  function dimension(id) {
    return dimById[id] || {id: id, name: id, age: null, mod: ""};
  }

  // "dimensioni.html#dim-ad-astra-moon" for "ad_astra:moon"
  function dimAnchor(id) { return "dim-" + id.replace(/[^a-z0-9]+/g, "-"); }

  function dimLink(id) {
    var d = dimension(id);
    return el("a", {href: "dimensioni.html#" + dimAnchor(id), title: id}, d.name);
  }

  // "Stone Age" -> "Stone", "Age of Singularity" -> "Singularity"
  function shortAge(name) { return name.replace(/^(The )?Age of (the )?| Age$/g, ""); }

  function modTitle(ns) { return D.namespaces[ns] || ns; }

  // ---------------------------------------------------------------- crafting grid
  // A recipe from data.js: {output, pattern:[rows], key:{letter: id}} or {output, ingredients:[ids]}.

  function slot(content, big) {
    return el("span", {class: "slot" + (big ? " big" : "")}, content);
  }

  function slotContent(id, letter) {
    var it = item(id);
    if (it.icon) return el("img", {src: it.icon, alt: it.name, title: it.name, width: 32, height: 32, loading: "lazy", decoding: "async"});
    return el("span", {class: "key", title: it.name, text: letter});
  }

  function recipeGrid(recipe) {
    var cells = [];
    var legend = [];
    if (recipe.pattern) {
      var rows = recipe.pattern.slice();
      var width = Math.max.apply(null, rows.map(function (r) { return r.length; }));
      // centre narrow patterns in the 3x3 grid the way they read in a crafting table
      var offX = width < 3 ? Math.floor((3 - width) / 2) : 0;
      var offY = rows.length < 3 ? Math.floor((3 - rows.length) / 2) : 0;
      for (var y = 0; y < 3; y++) {
        for (var x = 0; x < 3; x++) {
          var row = rows[y - offY];
          var ch = row && x - offX >= 0 ? row.charAt(x - offX) : " ";
          if (!ch || ch === " ") cells.push(slot(null));
          else cells.push(slot(slotContent(recipe.key[ch], ch)));
        }
      }
      Object.keys(recipe.key).sort().forEach(function (k) {
        legend.push(el("li", null, [el("span", {class: "k", text: k}), chip(recipe.key[k])]));
      });
    } else {
      var letters = "ABCDEFGHI";
      var seen = {};
      for (var i = 0; i < 9; i++) {
        var id = recipe.ingredients[i];
        if (!id) { cells.push(slot(null)); continue; }
        cells.push(slot(slotContent(id, letters[i])));
        if (!seen[id]) {
          seen[id] = true;
          legend.push(el("li", null, [el("span", {class: "k", text: letters[i]}), chip(id)]));
        }
      }
    }
    var out = item(recipe.output);
    var box = el("div", {class: "recipe", role: "img",
      "aria-label": "Recipe: " + out.name}, [
      el("div", {class: "grid3"}, cells),
      el("span", {class: "arrow", "aria-hidden": "true"}),
      slot(out.icon ? el("img", {src: out.icon, alt: "", width: 32, height: 32}) : el("span", {class: "key", text: "?"}), true)
    ]);
    return {grid: box, legend: el("ul", {class: "legend"}, legend)};
  }

  var overlapsByItem = {};
  D.overlaps.forEach(function (o) {
    if (!overlapsByItem[o.a]) overlapsByItem[o.a] = [];
    overlapsByItem[o.a].push(o);
    if (o.b !== o.a) {
      if (!overlapsByItem[o.b]) overlapsByItem[o.b] = [];
      overlapsByItem[o.b].push(o);
    }
  });

  function overlapFor(id) {
    return overlapsByItem[id] || [];
  }

  // Marks the side-nav link of the section currently at the top of the viewport.
  // links: <a href="#id"> elements inside the side nav.
  function sideNav(links) {
    if (!("IntersectionObserver" in window) || !links.length) return;
    var items = links.map(function (a) { return {id: a.getAttribute("href").slice(1), el: a}; });
    var byId = {};
    items.forEach(function (it) { byId[it.id] = it.el; });
    var visible = {};
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { visible[e.target.id] = e.isIntersecting; });
      var current = null;
      for (var i = 0; i < items.length; i++) {
        if (visible[items[i].id]) { current = items[i].id; break; }
      }
      if (!current) return;
      items.forEach(function (it) { it.el.removeAttribute("aria-current"); });
      byId[current].setAttribute("aria-current", "true");
    }, {rootMargin: "-80px 0px -55% 0px"});
    items.forEach(function (it) {
      var target = document.getElementById(it.id);
      if (target) io.observe(target);
    });
  }

  // highlight the item referenced by #hash after the page renders
  function revealHash() {
    if (!location.hash) return;
    var id = location.hash.slice(1);
    try { id = decodeURIComponent(id); } catch (err) { return; }
    var target = id ? document.getElementById(id) : null;
    if (target) {
      target.scrollIntoView();
      if (target.classList.contains("quest")) {
        var d = target.querySelector("details");
        if (d) d.open = true;
        target.classList.add("flash");
      }
    }
  }

  // pack figures written into the page: <span data-meta="quests"></span>
  document.querySelectorAll("[data-meta]").forEach(function (node) {
    var v = D.meta[node.getAttribute("data-meta")];
    node.textContent = typeof v === "number" ? num(v) : v;
  });

  window.OC = {
    D: D, el: el, append: append, fmt: fmt, norm: norm, num: num, age: age, swatch: swatch, agePill: agePill,
    item: item, itemName: itemName, icon: icon, chip: chip, entityName: entityName, dimension: dimension,
    dimAnchor: dimAnchor, dimLink: dimLink, shortAge: shortAge, modTitle: modTitle,
    recipeGrid: recipeGrid, overlapFor: overlapFor, revealHash: revealHash, sideNav: sideNav
  };
})();
