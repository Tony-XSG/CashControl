// Conciliar lista de montos (Cierre de bancos): actualiza los totales al cambiar la decisión
// de un renglón. Solo ayuda: el servidor vuelve a buscar y valida todo al confirmar (V10).
(function () {
  "use strict";

  function formatear(centavos) {
    var signo = centavos < 0 ? "-" : "";
    var abs = Math.abs(centavos);
    var enteros = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    var dec = String(abs % 100);
    return signo + enteros + "." + (dec.length < 2 ? "0" + dec : dec);
  }

  function actualizar(form) {
    var total = { cantidad: 0, neta: 0, positivos: 0, negativos: 0 };
    var vistos = {};
    form.querySelectorAll("select.decision-conciliar").forEach(function (lista) {
      var valor = lista.value;
      if (valor === "x") { return; }
      var asignacion = valor.split(":")[1];
      if (vistos[asignacion]) { return; }
      vistos[asignacion] = true;
      var opcion = lista.options[lista.selectedIndex];
      var monto = parseInt(opcion.getAttribute("data-monto"), 10) || 0;
      total.cantidad += 1;
      total.neta += monto;
      if (monto > 0) { total.positivos += monto; } else { total.negativos += monto; }
    });
    var cifra = function (nombre) { return form.querySelector("[data-cifra=" + nombre + "]"); };
    cifra("seleccionados").textContent = String(total.cantidad);
    cifra("neta").textContent = formatear(total.neta);
    cifra("positivos").textContent = formatear(total.positivos);
    cifra("negativos").textContent = formatear(total.negativos);
    form.querySelector("[data-esperado=cantidad]").value = String(total.cantidad);
    form.querySelector("[data-esperado=neta]").value = String(total.neta);
  }

  document.addEventListener("change", function (evento) {
    var lista = evento.target;
    if (!lista || !lista.classList || !lista.classList.contains("decision-conciliar")) { return; }
    var form = lista.closest("form.conciliar");
    if (form) { actualizar(form); }
  });
})();
