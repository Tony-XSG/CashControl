// Asistente Asignar del Cierre de bancos (Cambio 1, 7.2): mantiene la selección y el contador
// fijo sin recargar. Solo ayuda: el servidor recalcula y valida todo al confirmar (V10).
// Modo «todo»: lo filtrado menos la lista (excluidos). Modo «ids»: solo la lista.
(function () {
  "use strict";

  function formatear(centavos) {
    var signo = centavos < 0 ? "-" : "";
    var abs = Math.abs(centavos);
    var enteros = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    var dec = String(abs % 100);
    return signo + enteros + "." + (dec.length < 2 ? "0" + dec : dec);
  }

  function leerMontos(form) {
    var montos = {};
    (form.getAttribute("data-lista-montos") || "").split(",").forEach(function (par) {
      var partes = par.split(":");
      if (partes.length === 2) { montos[partes[0]] = parseInt(partes[1], 10); }
    });
    return montos;
  }

  function campo(form, nombre) {
    return form.querySelector("input[type=hidden][name=" + nombre + "]");
  }

  function actualizar(form, montos) {
    var modo = campo(form, "sel_modo").value;
    var ids = Object.keys(montos);
    campo(form, "sel_lista").value = ids.join(",");
    var lista = { cantidad: ids.length, neta: 0, positivos: 0, negativos: 0 };
    ids.forEach(function (id) {
      var monto = montos[id];
      lista.neta += monto;
      if (monto > 0) { lista.positivos += monto; } else { lista.negativos += monto; }
    });
    var total = {
      cantidad: parseInt(form.getAttribute("data-total-cantidad"), 10),
      neta: parseInt(form.getAttribute("data-total-neta"), 10),
      positivos: parseInt(form.getAttribute("data-total-positivos"), 10),
      negativos: parseInt(form.getAttribute("data-total-negativos"), 10)
    };
    var sel = modo === "todo" ? {
      cantidad: total.cantidad - lista.cantidad,
      neta: total.neta - lista.neta,
      positivos: total.positivos - lista.positivos,
      negativos: total.negativos - lista.negativos
    } : lista;
    var cifra = function (nombre) { return form.querySelector("[data-cifra=" + nombre + "]"); };
    cifra("seleccionados").textContent = String(sel.cantidad);
    cifra("neta").textContent = formatear(sel.neta);
    cifra("positivos").textContent = formatear(sel.positivos);
    cifra("negativos").textContent = formatear(sel.negativos);
  }

  document.addEventListener("change", function (evento) {
    var casilla = evento.target;
    if (!casilla || !casilla.classList || !casilla.classList.contains("sel-fila")) { return; }
    var form = casilla.closest("form.asistente");
    if (!form) { return; }
    if (!form._montos) { form._montos = leerMontos(form); }
    var modo = campo(form, "sel_modo").value;
    var enLista = modo === "todo" ? !casilla.checked : casilla.checked;
    if (enLista) {
      form._montos[casilla.value] = parseInt(casilla.getAttribute("data-monto"), 10);
    } else {
      delete form._montos[casilla.value];
    }
    actualizar(form, form._montos);
  });
})();
