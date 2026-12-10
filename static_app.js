(function () {
  var dz = document.getElementById("dropzone");
  if (!dz) return;
  var inp = document.getElementById("fichiers");
  var liste = document.getElementById("fichiers-liste");
  var nb = document.getElementById("nb-fichiers");
  var form = dz.closest("form");

  function maj() {
    liste.innerHTML = "";
    Array.prototype.forEach.call(inp.files, function (f) {
      var li = document.createElement("li");
      li.textContent = f.name + " (" + Math.max(1, Math.round(f.size / 1024)) + " Ko)";
      liste.appendChild(li);
    });
    nb.textContent = inp.files.length ? inp.files.length + " fichier(s) — envoi automatique…" : "";
  }

  function envoyer() {
    maj();
    if (inp.files.length) form.submit();
  }

  dz.addEventListener("click", function () { inp.click(); });
  ["dragover", "dragenter"].forEach(function (ev) {
    dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.add("over"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.remove("over"); });
  });
  dz.addEventListener("drop", function (e) {
    inp.files = e.dataTransfer.files;
    envoyer();
  });
  inp.addEventListener("change", envoyer);
})();
