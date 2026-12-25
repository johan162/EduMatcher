// Sets the theme before the first paint; the rule is initialTheme() in src/shell/display.ts.
(function () {
  var stored = null;
  try {
    stored = localStorage.getItem("marketsim-theme");
  } catch (e) {
    /* no storage: follow the operating system */
  }
  var light = stored ? stored === "light" : matchMedia("(prefers-color-scheme: light)").matches;
  document.documentElement.classList.toggle("dark", !light);
})();
