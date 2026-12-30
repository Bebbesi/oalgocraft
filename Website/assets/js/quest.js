/* OalgoCraft — quest.html: the quest book, chapter by chapter, with search and filters. */
(function () {
  "use strict";
  var OC = window.OC;
  var root = document.getElementById("chapters");
  if (!OC || !root) return;
  var D = OC.D, el = OC.el;

  var byKey = {};
  D.ages.forEach(function (a) { a.quests.forEach(function (q) { byKey[q.key] = {q: q, age: a}; }); });

  var norm = OC.norm;

  function taskNode(t) {
    switch (t.type) {
      case "item": return el("li", null, ["Have in your inventory ", OC.chip(t.item, t.count)]);
      case "kill": return el("li", null, ["Kill ", el("strong", {text: OC.entityName(t.entity)}), t.count > 1 ? " ×" + t.count : null]);
      case "dimension": return el("li", null, ["Enter ", OC.dimLink(t.dimension)]);
      case "observation": return el("li", null, t.title || ["Observe ", OC.chip(t.target)]);
      case "checkmark": return el("li", null, "Tick the box in the book");
      default: return el("li", {text: t.type});
    }
  }

  function rewardNode(r) {
    switch (r.type) {
      case "item": return el("li", null, OC.chip(r.item, r.count));
      case "xp": return el("li", null, OC.num(r.amount) + " XP");
      case "xp_levels": return el("li", null, OC.num(r.amount) + (r.amount === 1 ? " XP level" : " XP levels"));
      case "age": return el("li", null, ["Unlocks ", OC.agePill(r.age)]);
      case "boss_unlock": return el("li", null, ["Unlocks ", el("a", {href: "boss.html#finale"}, "the final fight")]);
      case "class_points": return el("li", null, r.count + (r.count === 1 ? " class point" : " class points"));
      default: return el("li", {text: r.type});
    }
  }

  function searchText(q, a) {
    var parts = [q.title, q.desc.join(" "), q.category, a.name];
    q.tasks.forEach(function (t) {
      if (t.item) parts.push(OC.itemName(t.item), t.item);
      if (t.entity) parts.push(OC.entityName(t.entity), t.entity);
      if (t.dimension) parts.push(OC.dimension(t.dimension).name);
      if (t.target) parts.push(OC.itemName(t.target), t.target);
      if (t.title) parts.push(t.title);
    });
    q.rewards.forEach(function (r) { if (r.item) parts.push(OC.itemName(r.item), r.item); });
    return norm(parts.join(" "));
  }

  var entries = []; // {li, mandatory, text, ensureBody}
  var entriesByKey = {};
  var chapters = []; // {section, n, count}
  var ageSelect = document.getElementById("q-age");
  root.textContent = "";

  var rootFrag = document.createDocumentFragment();
  var ageSelectFrag = ageSelect ? document.createDocumentFragment() : null;

  function buildBody(q) {
    var deps = q.deps.map(function (k) {
      var d = byKey[k];
      return el("li", null, el("a", {class: "dep", href: "#" + k}, d ? d.q.title : k));
    });
    return el("div", {class: "q-body"}, [
      q.desc.map(function (p) { return el("p", {class: "q-desc", text: p}); }),
      el("dl", null, [
        el("dt", {text: "Objectives"}), el("dd", null, el("ul", {class: "plain-list"}, q.tasks.map(taskNode))),
        el("dt", {text: "Rewards"}), el("dd", null, q.rewards.length
          ? el("ul", {class: "plain-list"}, q.rewards.map(rewardNode))
          : el("span", {class: "muted", text: "none"})),
        el("dt", {text: "Requires"}), el("dd", null, deps.length
          ? el("ul", {class: "plain-list"}, deps)
          : el("span", {class: "muted", text: "no quests"}))
      ])
    ]);
  }

  D.ages.forEach(function (a) {
    if (ageSelectFrag) ageSelectFrag.appendChild(el("option", {value: a.n, text: a.n + " · " + a.name}));
    var list = el("ol", {class: "qlist"});
    var chapter = {n: a.n, entries: []};

    a.quests.forEach(function (q) {
      var isFinal = q.key === a.final;
      var isBoss = q.tasks.some(function (t) { return t.type === "kill"; });
      var tags = [];
      if (isFinal) tags.push(el("span", {class: "badge final", text: "Final"}));
      if (isBoss) tags.push(el("span", {class: "badge boss", text: "Boss"}));
      tags.push(q.mandatory ? el("span", {class: "badge", text: "Mandatory"}) : el("span", {class: "badge opt", text: "Optional"}));

      var ico = OC.icon(q.icon, 24);
      var details = el("details", null, el("summary", null, [
        el("span", {class: "q-ico"}, ico || el("span", {class: "dot"})),
        el("span", {class: "q-title", text: q.title}),
        el("span", {class: "q-tags"}, tags),
        el("span", {class: "q-sub", text: q.category})
      ]));
      var bodyBuilt = false;
      function ensureBody() {
        if (bodyBuilt) return;
        bodyBuilt = true;
        details.appendChild(buildBody(q));
      }
      details.addEventListener("toggle", function () {
        if (details.open) ensureBody();
      });

      var li = el("li", {class: "quest" + (isFinal ? " is-final" : ""), id: q.key}, details);
      list.appendChild(li);
      var entry = {li: li, mandatory: q.mandatory, text: searchText(q, a), ensureBody: ensureBody};
      entries.push(entry);
      entriesByKey[q.key] = entry;
      chapter.entries.push(entry);
    });

    chapter.count = el("span", {class: "muted small"});
    chapter.section = el("section", {class: "chapter", id: "eta-" + a.n, "aria-labelledby": "eta-" + a.n + "-t"}, [
      el("header", {class: "chapter-head"}, [
        el("span", {class: "age-num small", style: "--c:" + a.color, text: a.n}),
        el("h2", {id: "eta-" + a.n + "-t", text: a.name}),
        chapter.count,
        el("a", {class: "small", href: "eta.html#eta-" + a.n}, "Age sheet")
      ]),
      el("p", {class: "muted chapter-sub", text: a.subtitle}),
      list
    ]);
    chapters.push(chapter);
    rootFrag.appendChild(chapter.section);
  });

  if (ageSelectFrag) ageSelect.appendChild(ageSelectFrag);
  var empty = el("p", {class: "empty", hidden: true, text: "No quest matches your search."});
  rootFrag.appendChild(empty);
  root.appendChild(rootFrag);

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
      c.count.textContent = visible === c.entries.length ? c.entries.length + " quests" : visible + " of " + c.entries.length + " quests";
      shown += visible;
    });
    empty.hidden = shown > 0;
    if (countLine) {
      countLine.textContent = shown === entries.length
        ? OC.num(entries.length) + " quests in 16 chapters."
        : shown + (shown === 1 ? " quest found." : " quests found.");
    }
  }

  if (search) search.addEventListener("input", apply);
  if (ageSelect) ageSelect.addEventListener("change", function () {
    apply();
    if (ageSelect.value) {
      var section = document.getElementById("eta-" + ageSelect.value);
      if (section && !section.hidden) section.scrollIntoView();
    }
  });
  kindButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      kind = b.getAttribute("data-kind");
      kindButtons.forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      apply();
    });
  });

  function openHashTarget() {
    var raw = location.hash.slice(1);
    var id = raw;
    try { id = decodeURIComponent(raw); } catch (err) { /* leave raw */ }
    if (id && entriesByKey[id]) entriesByKey[id].ensureBody();
    OC.revealHash();
  }

  // following a link to a hidden quest clears the filters first
  window.addEventListener("hashchange", function () {
    var raw = location.hash.slice(1);
    var id = raw;
    try { id = decodeURIComponent(raw); } catch (err) { /* leave raw */ }
    var t = id ? document.getElementById(id) : null;
    if (t && t.hidden) {
      if (search) search.value = "";
      if (ageSelect) ageSelect.value = "";
      kind = "";
      kindButtons.forEach(function (x) { x.setAttribute("aria-pressed", x.getAttribute("data-kind") === "" ? "true" : "false"); });
      apply();
    }
    document.querySelectorAll(".quest.flash").forEach(function (q) { q.classList.remove("flash"); });
    openHashTarget();
  });

  apply();
  openHashTarget();
})();
