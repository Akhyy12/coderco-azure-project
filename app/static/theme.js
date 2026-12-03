// Körs först av allt: väljer tema. Mörkt som standard, som produktsidan,
// men den som valt ljust med knappen får behålla det.
(function () {
  var saved = null;
  try { saved = localStorage.getItem("theme"); } catch (e) {}
  var dark = saved ? saved === "dark" : true;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
