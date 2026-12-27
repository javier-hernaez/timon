// Entrega el pase a la app. Esta página no puede quedar en el historial: al volver atrás abriría la app otra vez.
// Safari y Firefox la quitan solos, porque se envía sin terminar de cargar. Chrome no: ahí se le cambia la dirección.
history.replaceState(null, "", "/");
addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); }); // recuperada tal como estaba
document.forms[0].submit();
