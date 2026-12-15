// Botón Copiar correo (B14): copia el correo en HTML y en texto plano.
// Sin código en línea: todo se engancha por atributos data-*.
(function () {
  "use strict";

  var SALUDO = "Dear";

  function saludo(bloque) {
    var entrada = bloque.querySelector("[data-destinatario]");
    var nombre = entrada ? entrada.value.trim() : "";
    return nombre ? SALUDO + " " + nombre : SALUDO;
  }

  function actualizarSaludo(bloque) {
    var parrafo = bloque.querySelector("[data-saludo]");
    if (parrafo) { parrafo.textContent = saludo(bloque); }  // textContent: el nombre se escapa.
  }

  function textoPlano(bloque) {
    var lineas = bloque.querySelector("[data-correo-texto]").textContent.split("\n");
    lineas[0] = saludo(bloque);
    return lineas.join("\n");
  }

  function avisar(bloque) {
    var aviso = bloque.querySelector("[data-copiado]");
    if (!aviso) { return; }
    aviso.textContent = "Copiado";
    window.setTimeout(function () { aviso.textContent = ""; }, 2000);
  }

  function copiarSeleccionando(bloque) {
    var nodo = bloque.querySelector("[data-correo-html]");
    var rango = document.createRange();
    rango.selectNodeContents(nodo);
    var seleccion = window.getSelection();
    seleccion.removeAllRanges();
    seleccion.addRange(rango);
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    seleccion.removeAllRanges();
    if (ok) { avisar(bloque); }
  }

  function copiar(bloque) {
    actualizarSaludo(bloque);
    var html = bloque.querySelector("[data-correo-html]").innerHTML;
    var texto = textoPlano(bloque);
    if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
      var item = new window.ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([texto], { type: "text/plain" })
      });
      navigator.clipboard.write([item]).then(
        function () { avisar(bloque); },
        function () { copiarSeleccionando(bloque); }
      );
    } else {
      copiarSeleccionando(bloque);
    }
  }

  document.addEventListener("input", function (evento) {
    if (evento.target.matches("[data-destinatario]")) {
      actualizarSaludo(evento.target.closest("[data-correo]"));
    }
  });
  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-copiar-correo]");
    if (boton) { copiar(boton.closest("[data-correo]")); }
  });
})();
