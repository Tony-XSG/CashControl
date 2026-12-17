// Búsqueda en listas largas (Cambio 1, 7.4): un campo con data-lista="<id>" oculta las opciones
// de esa lista que no contienen el texto. Las opciones elegidas siempre quedan visibles.
(function () {
  "use strict";

  function filtrar(entrada) {
    var lista = document.getElementById(entrada.getAttribute("data-lista"));
    if (!lista) { return; }
    var texto = entrada.value.trim().toLowerCase();
    Array.prototype.forEach.call(lista.options, function (opcion) {
      var visible = opcion.selected || texto === "" ||
        opcion.textContent.toLowerCase().indexOf(texto) !== -1;
      opcion.hidden = !visible;
    });
  }

  document.addEventListener("input", function (evento) {
    var objetivo = evento.target;
    if (objetivo && objetivo.classList && objetivo.classList.contains("buscar-opciones")) {
      filtrar(objetivo);
    }
  });
})();
