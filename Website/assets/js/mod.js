/* OalgoCraft — mod.html: the searchable mod list. */
(function () {
  "use strict";
  var OC = window.OC;
  var body = document.querySelector("#mods tbody");
  if (!OC || !body) return;
  var D = OC.D, el = OC.el;

  var SIDE = {both: "Both", client: "Client", server: "Server"};

  var norm = OC.norm;

  var ageSelect = document.getElementById("m-age");
  if (ageSelect) {
    var ageFrag = document.createDocumentFragment();
    D.ages.forEach(function (a) {
      ageFrag.appendChild(el("option", {value: a.n, text: a.n + " · " + a.name}));
    });
    ageSelect.appendChild(ageFrag);
  }

  var rowFrag = document.createDocumentFragment();
  var rows = D.mods.map(function (m) {
    var name = m.url
      ? el("a", {href: m.url, rel: "noopener", target: "_blank", title: "Mod page on Modrinth"}, m.title)
      : el("span", {text: m.title});
    var tr = el("tr", null, [
      el("td", null, [name, m.library ? [" ", el("span", {class: "badge opt", text: "library"})] : null]),
      el("td", {class: "small mono", text: m.version}),
      el("td", {text: SIDE[m.side] || "—"}),
      el("td", null, m.age ? OC.agePill(m.age) : el("span", {class: "muted", text: "—"})),
      el("td", {class: "small"}, m.ids.map(function (id, i) { return [i ? " " : null, el("code", {text: id})]; }))
    ]);
    rowFrag.appendChild(tr);
    return {tr: tr, mod: m, text: norm(m.title + " " + m.ids.join(" "))};
  });
  body.appendChild(rowFrag);

  var search = document.getElementById("m-search");
  var side = document.getElementById("m-side");
  var libs = document.getElementById("m-libs");
  var count = document.getElementById("m-count");

  function apply() {
    var words = norm(search ? search.value : "").split(/\s+/).filter(Boolean);
    var age = ageSelect ? ageSelect.value : "";
    var s = side ? side.value : "";
    var showLibs = !libs || libs.checked;
    var shown = 0;
    rows.forEach(function (r) {
      var m = r.mod;
      var ok = (showLibs || !m.library) &&
        (!s || m.side === s) &&
        (!age || (age === "none" ? m.age == null : m.age === +age)) &&
        words.every(function (w) { return r.text.indexOf(w) >= 0; });
      r.tr.hidden = !ok;
      if (ok) shown++;
    });
    if (count) count.textContent = shown === rows.length
      ? OC.num(rows.length) + " mods."
      : shown + " of " + OC.num(rows.length) + " mods.";
  }

  [search, ageSelect, side, libs].forEach(function (c) {
    if (c) c.addEventListener(c === search ? "input" : "change", apply);
  });
  apply();
})();
