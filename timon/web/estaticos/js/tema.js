// Aplica el tema elegido antes de pintar nada, para que no parpadee.
try {
  var tema = JSON.parse(localStorage.getItem("timon:preferencias") || "{}").tema;
  if (tema === "dia" || tema === "noche") document.documentElement.dataset.tema = tema;
} catch (e) {}
