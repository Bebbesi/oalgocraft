/* OalgoCraft — dimensioni.html: the table of every Age-locked dimension. */
(function () {
  "use strict";
  var OC = window.OC;
  var body = document.querySelector("#dim-table tbody");
  if (!OC || !body) return;
  var D = OC.D, el = OC.el;

  var rowFrag = document.createDocumentFragment();
  D.dimensions.forEach(function (d) {
    var custom = d.id.indexOf("oalgocraft:") === 0;
    // the six pack dimensions have their own section below, which carries the anchor
    rowFrag.appendChild(el("tr", custom ? null : {id: OC.dimAnchor(d.id)}, [
      el("td", null, OC.agePill(d.age)),
      el("td", null, custom ? el("a", {href: "#" + OC.dimAnchor(d.id)}, d.name) : d.name),
      el("td", {text: custom ? "OalgoCraft" : d.mod}),
      el("td", null, el("code", {text: d.id}))
    ]));
  });
  body.appendChild(rowFrag);

  OC.revealHash();
})();
