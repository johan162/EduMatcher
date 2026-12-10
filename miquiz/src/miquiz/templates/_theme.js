(function () {
  var root = document.documentElement;
  var THEMES = ["system", "light", "dark"];
  var SIZES = ["XS", "S", "M", "L", "XL", "XXL", "XXXL"];
  function choose(attr, key, allowed, fallback) {
    var chosen = root.getAttribute(attr);
    var stored = null;
    try { stored = window.localStorage.getItem(key); } catch (e) {}
    if (allowed.indexOf(chosen) < 0) {
      return allowed.indexOf(stored) < 0 ? fallback : stored;
    }
    try { window.localStorage.setItem(key, chosen); } catch (e) {}
    return chosen;
  }
  root.classList.add("js");
  root.setAttribute("data-theme", choose("data-theme", "miquiz-theme", THEMES, "system"));
  root.setAttribute("data-font-size", choose("data-font-size", "miquiz-font-size", SIZES, "XS"));
})();
