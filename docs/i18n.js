/* HorizonForge German layer for pages that build their text in the browser (country.html, graph.html).
   Dictionary: i18n/de.json = {t: {English template: German template}, n: {English country name: German name}}.
   Templates mask numbers as {0}, {1}… (same as scripts/i18n_de.py) and, as a second try, country names as {c0}, {c1}…,
   so texts whose figures or countries change with the data still find their German. No entry -> English stays.
   Debug: HFDE.missing() lists the templates that had no German. */
(function () {
  var D = { t: {}, n: {} }, NRE = null, miss = {};
  var NUM = /(?<![\w{])[-−+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w}])|(?<![\w{])[-−+]?\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?(?![\w}])|(?<![\w{])[-−+]?\d+(?:[.,]\d+)?(?![\w}])/g;

  function numMask(s, nums) {
    return s.replace(NUM, function (m) { nums.push(m); return "{" + (nums.length - 1) + "}"; });
  }
  function nameMask(s, names) {
    if (!NRE) return s;
    return s.replace(NRE, function (m) { names.push(m); return "{c" + (names.length - 1) + "}"; });
  }
  function fill(t, nums, names) {
    return t.replace(/\{(c?)(\d+)\}/g, function (all, c, i) {
      if (c) { var en = names[+i]; return en == null ? all : (D.n[en] || en); }
      return nums[+i] == null ? all : nums[+i];
    });
  }
  function de(en) {
    if (en == null) return null;
    var raw = String(en), lead = raw.match(/^\s*/)[0], trail = raw.match(/\s*$/)[0];
    var s = raw.split(/\s+/).join(" ").trim();
    if (!s || !/[A-Za-z]/.test(s.replace(/<[^>]+>|&\w+;/g, ""))) return null;
    if (D.n[s]) return lead + D.n[s] + trail;
    var nums = [], k1 = numMask(s, nums);
    if (D.t[k1] != null) return lead + fill(D.t[k1], nums, []) + trail;
    var names = [], nums2 = [], k2 = numMask(nameMask(s, names), nums2);
    if (names.length && D.t[k2] != null) return lead + fill(D.t[k2], nums2, names) + trail;
    miss[names.length ? k2 : k1] = 1;
    return null;
  }
  function isDE() { return document.documentElement.hasAttribute("data-de"); }
  function isRU() { return document.documentElement.dataset.lang === "ru"; }
  window.HFDE = {
    de: de,
    isDE: isDE,
    T: function (en, ru) {
      var d = de(en);
      return '<span class="t"><span class="en">' + en + '</span>' + (d != null ? '<span class="de">' + d + '</span>' : "") + '<span class="ru">' + ru + '</span></span>';
    },
    pick: function (en, ru) { if (isRU()) return ru; if (isDE()) { var d = de(en); return d != null ? d : en; } return en; },
    load: function () {
      return fetch("i18n/de.json").then(function (r) { return r.ok ? r.json() : { t: {}, n: {} }; }).then(function (j) {
        D = j;
        var keys = Object.keys(D.n).filter(function (k) { return k.length > 2; }).sort(function (a, b) { return b.length - a.length; });
        NRE = keys.length ? new RegExp("(?<![A-Za-z])(?:" + keys.map(function (k) { return k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }).join("|") + ")(?![A-Za-z])", "g") : null;
      }).catch(function () {});
    },
    missing: function () { return Object.keys(miss); },
    /* language modes shared with the main page: en | ru | bridge (RU→EN) | de | debridge (RU→DE) */
    mode: function (l) {
      var r = document.documentElement, g = { de: "en", debridge: "bridge" }[l];
      r.setAttribute("data-mode", l);
      r.setAttribute("data-lang", g || l);
      if (g) r.setAttribute("data-de", ""); else r.removeAttribute("data-de");
      r.lang = g ? "de" : l === "ru" ? "ru" : "en";
    }
  };
})();
