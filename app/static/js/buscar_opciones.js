// Búsqueda en listas largas (Cambio 1, 7.4): un campo con data-lista="<id>" oculta las opciones
// de esa lista que no contienen el texto. Las opciones elegidas siempre quedan visibles.
// La lista puede ser un <select> o un contenedor de <label> con casillas (filtro de LoB).
(function () {
  "use strict";

  function coincide(texto, contenido, elegida) {
    return elegida || texto === "" || contenido.toLowerCase().indexOf(texto) !== -1;
  }

  function filtrar(entrada) {
    var lista = document.getElementById(entrada.getAttribute("data-lista"));
    if (!lista) { return; }
    var texto = entrada.value.trim().toLowerCase();
    if (lista.tagName === "SELECT") {
      Array.prototype.forEach.call(lista.options, function (opcion) {
        opcion.hidden = !coincide(texto, opcion.textContent, opcion.selected);
      });
      return;
    }
    lista.querySelectorAll("label").forEach(function (etiqueta) {
      var casilla = etiqueta.querySelector("input[type=checkbox]");
      etiqueta.hidden = !coincide(texto, etiqueta.textContent, casilla && casilla.checked);
    });
  }

  document.addEventListener("input", function (evento) {
    var objetivo = evento.target;
    if (objetivo && objetivo.classList && objetivo.classList.contains("buscar-opciones")) {
      filtrar(objetivo);
    }
  });
})();
