/* OalgoCraft — quest.html: the quest book, chapter by chapter, with search and filters. */
(function () {
  "use strict";
  var OC = window.OC;
  var root = document.getElementById("chapters");
  if (!OC || !root) return;
  var D = OC.D, el = OC.el;

  // Category labels as the quest files name them, in Italian.
  var CATEGORY = {
    "Getting Started": "Inizio", "Survival": "Sopravvivenza", "Mining": "Miniera", "Crafting": "Fabbricazione",
    "Farming": "Agricoltura", "Weapons and Armor": "Armi e armatura", "Research": "Ricerca", "Storage": "Magazzino",
    "Exploration": "Esplorazione", "Automation": "Automazione", "Bosses": "Boss", "Dimensions": "Dimensioni",
    "Magic": "Magia", "Technology": "Tecnologia", "Endgame": "Finale"
  };

  var byKey = {};
  D.ages.forEach(function (a) { a.quests.forEach(function (q) { byKey[q.key] = {q: q, age: a}; }); });

  function norm(s) {
    return String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function taskNode(t) {
    switch (t.type) {
      case "item": return el("li", null, ["Avere nell'inventario ", OC.chip(t.item, t.count)]);
      case "kill": return el("li", null, ["Uccidere ", el("strong", {text: OC.entityName(t.entity)}), t.count > 1 ? " ×" + t.count : null]);
      case "dimension": return el("li", null, ["Entrare in ", OC.dimLink(t.dimension)]);
      case "checkmark": return el("li", null, "Spuntare la casella nel libro");
      default: return el("li", {text: t.type});
    }
  }

  function rewardNode(r) {
    switch (r.type) {
      case "item": return el("li", null, OC.chip(r.item, r.count));
      case "age": return el("li", null, ["Sblocca ", OC.agePill(r.age)]);
      case "boss_unlock": return el("li", null, ["Sblocca ", el("a", {href: "boss.html#finale"}, "lo scontro finale")]);
      case "class_points": return el("li", null, r.count + (r.count === 1 ? " punto classe" : " punti classe"));
      default: return el("li", {text: r.type});
    }
  }

  function searchText(q, a) {
    var parts = [q.title, q.desc.join(" "), CATEGORY[q.category] || q.category, a.name];
    q.tasks.forEach(function (t) {
      if (t.item) parts.push(OC.itemName(t.item), OC.item(t.item).en, t.item);
      if (t.entity) parts.push(OC.entityName(t.entity), t.entity);
      if (t.dimension) parts.push(OC.dimension(t.dimension).name);
    });
    q.rewards.forEach(function (r) { if (r.item) parts.push(OC.itemName(r.item), r.item); });
    return norm(parts.join(" "));
  }

  var entries = []; // {li, chapter, mandatory, text}
  var chapters = []; // {section, n, count}
  var ageSelect = document.getElementById("q-age");
  root.textContent = "";

  D.ages.forEach(function (a) {
    if (ageSelect) ageSelect.appendChild(el("option", {value: a.n, text: a.n + " · " + a.name}));
    var list = el("ol", {class: "qlist"});
    var chapter = {n: a.n, entries: []};

    a.quests.forEach(function (q) {
      var isFinal = q.key === a.final;
      var isBoss = q.tasks.some(function (t) { return t.type === "kill"; });
      var tags = [];
      if (isFinal) tags.push(el("span", {class: "badge final", text: "Finale"}));
      if (isBoss) tags.push(el("span", {class: "badge boss", text: "Boss"}));
      tags.push(q.mandatory ? el("span", {class: "badge", text: "Obbligatoria"}) : el("span", {class: "badge opt", text: "Facoltativa"}));

      var ico = OC.icon(q.icon, 24);
      var deps = q.deps.map(function (k) {
        var d = byKey[k];
        return el("li", null, el("a", {class: "dep", href: "#" + k}, d ? d.q.title : k));
      });

      var body = el("div", {class: "q-body"}, [
        q.desc.map(function (p) { return el("p", {class: "q-desc", text: p}); }),
        el("dl", null, [
          el("dt", {text: "Obiettivi"}), el("dd", null, el("ul", {class: "plain-list"}, q.tasks.map(taskNode))),
          el("dt", {text: "Ricompense"}), el("dd", null, q.rewards.length
            ? el("ul", {class: "plain-list"}, q.rewards.map(rewardNode))
            : el("span", {class: "muted", text: "nessuna"})),
          el("dt", {text: "Richiede"}), el("dd", null, deps.length
            ? el("ul", {class: "plain-list"}, deps)
            : el("span", {class: "muted", text: "nessuna quest"}))
        ])
      ]);

      var li = el("li", {class: "quest" + (isFinal ? " is-final" : ""), id: q.key}, el("details", null, [
        el("summary", null, [
          el("span", {class: "q-ico"}, ico || el("span", {class: "dot"})),
          el("span", {class: "q-title", text: q.title}),
          el("span", {class: "q-tags"}, tags),
          el("span", {class: "q-sub", text: CATEGORY[q.category] || q.category})
        ]),
        body
      ]));
      list.appendChild(li);
      var entry = {li: li, mandatory: q.mandatory, text: searchText(q, a)};
      entries.push(entry);
      chapter.entries.push(entry);
    });

    chapter.count = el("span", {class: "muted small"});
    chapter.section = el("section", {class: "chapter", id: "eta-" + a.n, "aria-labelledby": "eta-" + a.n + "-t"}, [
      el("header", {class: "chapter-head"}, [
        el("span", {class: "age-num small", style: "--c:" + a.color, text: a.n}),
        el("h2", {id: "eta-" + a.n + "-t", text: a.name}),
        chapter.count,
        el("a", {class: "small", href: "eta.html#eta-" + a.n}, "Scheda dell'Età")
      ]),
      el("p", {class: "muted chapter-sub", text: a.subtitle}),
      list
    ]);
    chapters.push(chapter);
    root.appendChild(chapter.section);
  });

  var empty = el("p", {class: "empty", hidden: true, text: "Nessuna quest corrisponde alla ricerca."});
  root.appendChild(empty);

  // ---------------------------------------------------------------- filters
  var search = document.getElementById("q-search");
  var kindButtons = Array.prototype.slice.call(document.querySelectorAll(".seg [data-kind]"));
  var countLine = document.getElementById("q-count");
  var kind = "";

  function apply() {
    var words = norm(search ? search.value : "").split(/\s+/).filter(Boolean);
    var onlyAge = ageSelect && ageSelect.value ? +ageSelect.value : null;
    var shown = 0;
    chapters.forEach(function (c) {
      var inAge = !onlyAge || c.n === onlyAge;
      var visible = 0;
      c.entries.forEach(function (e) {
        var ok = inAge &&
          (kind === "" || (kind === "m") === e.mandatory) &&
          words.every(function (w) { return e.text.indexOf(w) >= 0; });
        e.li.hidden = !ok;
        if (ok) visible++;
      });
      c.section.hidden = visible === 0;
      c.count.textContent = visible === c.entries.length ? c.entries.length + " quest" : visible + " di " + c.entries.length + " quest";
      shown += visible;
    });
    empty.hidden = shown > 0;
    if (countLine) {
      countLine.textContent = shown === entries.length
        ? OC.num(entries.length) + " quest in 16 capitoli."
        : shown + (shown === 1 ? " quest trovata." : " quest trovate.");
    }
  }

  if (search) search.addEventListener("input", apply);
  if (ageSelect) ageSelect.addEventListener("change", function () {
    apply();
    if (ageSelect.value) document.getElementById("eta-" + ageSelect.value).scrollIntoView();
  });
  kindButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      kind = b.getAttribute("data-kind");
      kindButtons.forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      apply();
    });
  });

  // following a link to a hidden quest clears the filters first
  window.addEventListener("hashchange", function () {
    var t = document.getElementById(location.hash.slice(1));
    if (t && t.hidden) {
      if (search) search.value = "";
      if (ageSelect) ageSelect.value = "";
      kind = "";
      kindButtons.forEach(function (x) { x.setAttribute("aria-pressed", x.getAttribute("data-kind") === "" ? "true" : "false"); });
      apply();
    }
    document.querySelectorAll(".quest.flash").forEach(function (q) { q.classList.remove("flash"); });
    OC.revealHash();
  });

  apply();
  OC.revealHash();
})();
