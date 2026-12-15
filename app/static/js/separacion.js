// Calculadora en vivo de la Separación de cuentas (B8.2). Solo ayuda: el servidor valida todo.
// Los montos se manejan en centavos enteros para no depender de decimales binarios.
(function () {
  "use strict";

  var PATRON = /^(-)?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?$/;

  function aCentavos(texto) {
    var m = PATRON.exec(String(texto || "").replace(/\s/g, ""));
    if (!m) { return null; }
    var enteros = parseInt(m[2].replace(/,/g, ""), 10);
    var decimales = parseInt(((m[3] || "") + "00").slice(0, 2), 10);
    var total = enteros * 100 + decimales;
    return m[1] ? -total : total;
  }

  function formatear(centavos) {
    var signo = centavos < 0 ? "-" : "";
    var abs = Math.abs(centavos);
    var enteros = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    var dec = String(abs % 100);
    return signo + enteros + "." + (dec.length < 2 ? "0" + dec : dec);
  }

  function aTexto(centavos) {
    return formatear(centavos).replace(/,/g, "");
  }

  function filas(form) {
    return Array.prototype.slice.call(form.querySelectorAll("tbody.partes tr.parte"));
  }

  function recalcular(form) {
    var original = parseInt(form.getAttribute("data-original"), 10);
    var suma = 0;
    var validos = true;
    filas(form).forEach(function (fila, i) {
      var celda = fila.querySelector(".numero-parte");
      if (celda && celda.firstChild && celda.firstChild.nodeType === 3) {
        celda.firstChild.nodeValue = String(i + 1);
      } else if (celda) {
        celda.insertBefore(document.createTextNode(String(i + 1)), celda.firstChild);
      }
      var entrada = fila.querySelector("input[name=monto]");
      var valor = aCentavos(entrada.value);
      if (valor === null || valor === 0) {
        validos = false;
        entrada.setAttribute("aria-invalid", "true");
      } else {
        entrada.removeAttribute("aria-invalid");
        suma += valor;
      }
    });
    var diferencia = original - suma;
    form.querySelector("[data-cifra=suma]").textContent = formatear(suma);
    form.querySelector("[data-cifra=diferencia]").textContent = formatear(diferencia);
    form.querySelector("[data-guardar]").disabled = !(validos && diferencia === 0);
  }

  function sumaSin(form, excluida) {
    var suma = 0;
    filas(form).forEach(function (fila) {
      if (fila === excluida) { return; }
      var valor = aCentavos(fila.querySelector("input[name=monto]").value);
      if (valor !== null) { suma += valor; }
    });
    return suma;
  }

  function accion(boton) {
    var form = boton.closest("form.separacion");
    if (!form) { return; }
    var original = parseInt(form.getAttribute("data-original"), 10);
    var fila = boton.closest("tr.parte");
    var cuerpo = form.querySelector("tbody.partes");
    switch (boton.getAttribute("data-accion")) {
      case "resto":
        fila.querySelector("input[name=monto]").value = aTexto(original - sumaSin(form, fila));
        break;
      case "quitar-parte":
        if (filas(form).length > 1) { fila.remove(); }
        break;
      case "agregar-parte":
        if (filas(form).length < 50) {
          var plantilla = form.querySelector("template.plantilla-parte");
          cuerpo.appendChild(plantilla.content.cloneNode(true));
        }
        break;
      case "quitar-separacion":
        filas(form).slice(1).forEach(function (f) { f.remove(); });
        filas(form)[0].querySelector("input[name=monto]").value = aTexto(original);
        break;
      default:
        return;
    }
    recalcular(form);
  }

  function iniciar(raiz) {
    (raiz || document).querySelectorAll("form.separacion").forEach(recalcular);
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-accion]");
    if (boton) { accion(boton); }
  });
  document.addEventListener("input", function (evento) {
    var form = evento.target.closest("form.separacion");
    if (form) { recalcular(form); }
  });
  document.addEventListener("DOMContentLoaded", function () { iniciar(document); });
  document.addEventListener("htmx:afterSwap", function (evento) { iniciar(evento.target); });
})();
