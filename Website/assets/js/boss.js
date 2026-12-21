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
    "minecraft:ravager": {
      where: "Arriva con le incursioni dei predoni. Uccidi un capitano (il Predone con lo stendardo) e bevi l'Ampolla infausta che lascia: entrando in un villaggio con l'effetto Cattivo presagio fai partire l'incursione.",
      how: "Il primo Devastatore compare alla terza ondata."
    },
    "minecraft:evoker": {
      where: "Vive nelle ville delle foreste scure (woodland mansion). I Cartografi dei villaggi vendono la Mappa dell'esploratore di foreste, che porta alla più vicina.",
      how: "A difficoltà Normale e Difficile gli Evocatori arrivano anche con le incursioni; a Facile no."
    },
    "minecraft:elder_guardian": {
      where: "Nei monumenti oceanici, tre per monumento.",
      how: "Finché sono vivi, entro un raggio ampio attorno al monumento infliggono Affaticamento: basta ucciderne uno per la quest."
    },
    "mowziesmobs:frostmaw": {
      where: "Dorme nei biomi innevati, esclusi oceani, fiumi, spiagge, foreste e taighe. Mowzie's Mobs non genera i suoi boss nei biomi aggiunti da altre mod.",
      how: "Mentre dorme si rigenera. Se muori e rinasci nei paraggi, torna a vita piena."
    },
    "aether:slider": {
      where: "Nel dungeon di bronzo dell'Aether.",
      how: "Facoltativo: la quest non blocca il passaggio all'Età successiva."
    },
    "minecraft:wither": {
      where: "Si evoca: quattro blocchi di Sabbia (o Terra) delle anime a forma di T e sopra tre Teschi di scheletro di Wither. Gli Scheletri di Wither vivono nelle fortezze del Nether.",
      how: "Evocalo lontano dalla base: esplode all'apparizione e distrugge i blocchi.",
      warn: "La Stella del Nether che lascia appartiene all'Età 13: all'Età 6 non puoi raccoglierla e resta a terra finché non scompare. Se ti servirà più avanti, dovrai evocare un altro Wither."
    },
    "ars_nouveau:wilden_boss": {
      where: "Si evoca con il rituale «Evoca Wilden» di Ars Nouveau, sul Braciere rituale, potenziato con Wilden Spike, Corno Selvaggio e Ala Wilden. Lo Spike cade dal Difensore Wilden (biomi freddi), il Corno dal Wilden Hunter, l'Ala dal Wilden Stalker.",
      how: "Il rituale distrugge i blocchi attorno al braciere: preparalo all'aperto."
    },
    "mowziesmobs:ferrous_wroughtnaut": {
      where: "Chiuso nella sua camera (Wrought Chamber), in qualunque bioma tranne gli oceani. Anche qui valgono solo i biomi di Minecraft.",
      how: "Se muori e rinasci nei paraggi, torna a vita piena."
    },
    "minecraft:ender_dragon": {
      where: "Nell'End, sull'isola centrale. Il portale si trova nelle roccaforti: gli Occhi di ender indicano la strada.",
      how: "Distruggi prima i cristalli dell'End sopra le colonne: rigenerano il drago."
    },
    "minecraft:warden": {
      where: "Nelle città antiche, nell'Abisso oscuro. Compare quando gli Sculk urlatori vengono attivati più volte.",
      how: "È quasi cieco e si orienta col rumore: muoviti accovacciato."
    },
    "draconicevolution:draconic_guardian": {
      where: "Sull'isola del Caos, nell'End. Le isole stanno su una griglia di 10.000 blocchi: in un mondo di prova la prima era a X 10000, Z 0.",
      how: "Prima vanno spenti i cristalli guardiani, poi si abbatte lo scudo e solo dopo la vita. Per scudo e vita il pack usa i valori interni della mod."
    },
    "cataclysm:ignis": {
      where: "Nella Burning Arena, una struttura delle Distese del Nether.",
      how: "Si risveglia posando le Ceneri Brucianti sull'Altare di Fuoco al centro dell'arena."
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
      var en = D.entities[b.entity] && D.entities[b.entity].en;
      var deps = q ? q.deps.map(function (k) {
        var d = a.quests.filter(function (x) { return x.key === k; })[0];
        return el("a", {href: "quest.html#" + k}, d ? d.title : k);
      }) : [];
      var depNodes = [];
      deps.forEach(function (d, j) { if (j) depNodes.push(j === deps.length - 1 ? " e " : ", "); depNodes.push(d); });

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
            b.mandatory ? null : [" ", el("span", {class: "badge opt", text: "facoltativo"})],
            en && en !== name ? el("span", {class: "alias", lang: "en", text: en}) : null
          ]),
          el("dl", {class: "facts"}, [
            fact("Età", OC.agePill(a.n)),
            fact("Quest", q ? [el("a", {href: "quest.html#" + q.key}, q.title), b.mandatory ? " · obbligatoria" : " · facoltativa"] : "—"),
            depNodes.length ? fact("Si sblocca dopo", depNodes) : null,
            info.where ? fact("Dove", info.where) : null,
            info.how || (!info.where && q) ? fact("Da sapere", info.how || q.desc.join(" ")) : null
          ]),
          info.warn ? el("div", {class: "note warn"}, el("p", null, [el("strong", {text: "Attenzione. "}), info.warn])) : null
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
