(function () {
  var PALETTE = ["#7C5CFF", "#2EE6A6", "#C9A24B", "#FF5C7A", "#4DA3FF", "#FF9F5C", "#B48CFF", "#5CE1E6", "#9AA0B8"];
  if (window.Chart) {
    Chart.defaults.color = "#A89CD6";
    Chart.defaults.font.family = "Inter, Arial, sans-serif";
    Chart.defaults.borderColor = "rgba(168,156,214,.18)";
  }
  function empty(id, msg) {
    var c = document.getElementById(id);
    if (!c) return;
    var p = document.createElement("p");
    p.className = "empty";
    p.textContent = msg || "No data yet";
    c.parentNode.replaceChild(p, c);
  }
  function hasData(datasets) {
    return datasets.some(function (d) { return d.data.some(function (v) { return v !== 0; }); });
  }
  window.VFT = {
    make: function (id, type, labels, datasets, opts) {
      var el = document.getElementById(id);
      if (!el) return;
      if (!window.Chart) { return empty(id, "Charts could not load (check your internet connection)"); }
      if (!labels.length || !hasData(datasets)) return empty(id);
      opts = opts || {};
      new Chart(el, {
        type: type,
        data: { labels: labels, datasets: datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: opts.legend !== false } }
        }
      });
    },
    doughnut: function (id, labels, values) {
      var el = document.getElementById(id);
      if (!el) return;
      if (!window.Chart) { return empty(id, "Charts could not load (check your internet connection)"); }
      if (!values.length || !values.some(function (v) { return v > 0; })) return empty(id);
      new Chart(el, {
        type: "doughnut",
        data: { labels: labels, datasets: [{ data: values, backgroundColor: PALETTE, borderColor: "#0F0B24", borderWidth: 3 }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "right" } } }
      });
    }
  };
})();
