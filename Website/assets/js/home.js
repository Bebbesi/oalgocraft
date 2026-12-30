/* Home page: the title screen panorama and the Age strip. */
(function () {
  "use strict";
  var OC = window.OC, D = OC.D, el = OC.el;

  // ---------------------------------------------------------------- parallax, as TitleScreenMixin draws it
  // Each layer is drawn at the screen height; a wider layer slides across its overflow following
  // offset = (0.5 - cos(phase) * 0.5) * overflow, phase = time * 0.000035 * parallax (time in ms).
  var hero = document.querySelector(".hero");
  var layers = Array.prototype.slice.call(document.querySelectorAll(".hero-layer")).map(function (img) {
    return {img: img, width: +img.getAttribute("data-width"), parallax: +img.getAttribute("data-parallax"), overflow: 0};
  });
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  var scale = 1;

  function layout() {
    var w = hero.clientWidth, h = hero.clientHeight;
    scale = Math.max(w / 1920, h / 1080);
    layers.forEach(function (l) {
      var dw = Math.round(l.width * scale), dh = Math.round(1080 * scale);
      l.img.style.width = dw + "px";
      l.img.style.height = dh + "px";
      l.overflow = Math.max(0, dw - w);
      if (l.parallax <= 0) {
        l.img.style.transform = "translate3d(" + (-l.overflow / 2).toFixed(1) + "px,0,0)";
      }
    });
    draw(performance.now());
  }

  var animatedLayers = layers.filter(function (l) { return l.parallax > 0; });
  var start = performance.now();
  function draw(now) {
    var t = reduce.matches ? 0 : now - start;
    animatedLayers.forEach(function (l) {
      var phase = (t * 0.000035 * l.parallax) % (Math.PI * 2);
      var offset = (0.5 - Math.cos(phase) * 0.5) * l.overflow;
      l.img.style.transform = "translate3d(" + (-offset).toFixed(1) + "px,0,0)";
    });
  }

  var running = false;
  function frame(now) {
    draw(now);
    if (running) requestAnimationFrame(frame);
  }
  function setRunning(on) {
    on = on && !reduce.matches && !document.hidden;
    if (on === running) return;
    running = on;
    if (on) requestAnimationFrame(frame);
  }

  if (hero && layers.length) {
    layout();
    window.addEventListener("resize", layout);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        setRunning(entries[0].isIntersecting);
      }).observe(hero);
    } else {
      setRunning(true);
    }
    document.addEventListener("visibilitychange", function () { setRunning(!document.hidden); });
    if (reduce.addEventListener) reduce.addEventListener("change", function () { layout(); setRunning(!reduce.matches); });
  }

  // ---------------------------------------------------------------- Age strip and index
  var strip = document.getElementById("strip-links");
  var index = document.getElementById("age-index");
  var stripFrag = strip ? document.createDocumentFragment() : null;
  var indexFrag = index ? document.createDocumentFragment() : null;
  D.ages.forEach(function (a) {
    var boss = a.bosses.filter(function (b) { return b.mandatory; })[0] || a.bosses[0];
    if (stripFrag) {
      stripFrag.appendChild(el("li", null, el("a", {href: "eta.html#eta-" + a.n, "aria-label": "Age " + a.n + ": " + a.name}, [
        el("span", {class: "n", text: String(a.n)}),
        el("span", {class: "nm", text: OC.shortAge(a.name)})
      ])));
    }
    if (indexFrag) {
      indexFrag.appendChild(el("li", null, [
        el("span", {class: "n", text: String(a.n).padStart(2, "0")}),
        el("a", {href: "eta.html#eta-" + a.n}, [OC.swatch(a.n), a.name]),
        el("span", {class: "b", text: boss ? "Boss: " + OC.entityName(boss.entity) : ""})
      ]));
    }
  });
  if (stripFrag) strip.appendChild(stripFrag);
  if (indexFrag) index.appendChild(indexFrag);
})();
