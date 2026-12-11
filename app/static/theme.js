// Runs before everything else: picks the theme. Dark by default, like the landing page,
// but anyone who chose light with the button keeps it.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("theme"); } catch (e) {}
  var dark = saved ? saved === "dark" : true;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
