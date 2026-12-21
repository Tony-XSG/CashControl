// Avisos flotantes del panel del registro: aparecen fijos arriba a la derecha para que se vean
// sin subir. Cada aviso tiene botón Cerrar; los de éxito se ocultan solos a los 8 segundos; los
// errores y advertencias se quedan hasta que se cierran. Sin estilos ni scripts en línea (CSP).
(function () {
  "use strict";

  function cerrar(aviso) {
    if (aviso && aviso.parentNode) { aviso.parentNode.removeChild(aviso); }
  }

  function preparar(raiz) {
    (raiz || document).querySelectorAll("[data-aviso]").forEach(function (aviso) {
      if (aviso.getAttribute("data-listo")) { return; }
      aviso.setAttribute("data-listo", "1");
      var boton = document.createElement("button");
      boton.type = "button";
      boton.className = "cerrar-aviso";
      boton.setAttribute("aria-label", "Cerrar aviso");
      boton.textContent = "×";
      boton.addEventListener("click", function () { cerrar(aviso); });
      aviso.appendChild(boton);
      if (aviso.getAttribute("data-aviso") === "ok") {
        window.setTimeout(function () { cerrar(aviso); }, 8000);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () { preparar(document); });
  document.addEventListener("htmx:afterSwap", function (evento) { preparar(evento.target); });
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape") {
      document.querySelectorAll("[data-aviso]").forEach(cerrar);
    }
  });
})();
