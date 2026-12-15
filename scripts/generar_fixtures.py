"""Genera tests/fixtures/guia_anonima.xlsx a partir de la guía real (B15).

Uso: python -m scripts.generar_fixtures [--archivo RUTA_GUIA] [--salida RUTA]

Solo se ejecuta en la máquina local. Conserva estructura, fechas, montos, banderas,
catálogos y columnas calculadas; reemplaza por valores inventados y consistentes (la misma
entrada da siempre el mismo reemplazo dentro del archivo) los datos que identifican a
personas, cuentas o pagos. Al final verifica que ningún valor original reemplazado
aparezca en el archivo generado. Solo imprime conteos.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from openpyxl import Workbook, load_workbook

from app.importers.limpieza import limpiar_texto, normalizar_encabezado

RAIZ = Path(__file__).resolve().parents[1]
GUIA_POR_DEFECTO = RAIZ / "referencia" / "GuiaProcesoBancos.xlsx"
SALIDA_POR_DEFECTO = RAIZ / "tests" / "fixtures" / "guia_anonima.xlsx"
FILAS_ENCABEZADO = 15

# Columnas de la hoja CC que se reemplazan -> prefijo del valor inventado.
TEXTOS_CC = {
    "insured": "Asegurado anonimo",
    "reference": "REF-ANON",
    "description": "Descripcion anonima",
    "text": "Texto anonimo",
    "type": "Tipo anonimo",
    "account name": "Cuenta anonima",
    "policy number": "POL-ANON",
    "trc number": "TRC-ANON",
    "comentarios_ comment": "Comentario anonimo",
    "subject/support": "Soporte anonimo",
    "correo monto de confirmacion": "Asunto anonimo",
}
PERSONAS_CC = ("comentarios_ owner", "comentarios_ responsable")
# Categorías que, además, se buscan en todo el archivo generado para detectar fugas.
VERIFICADAS = frozenset({"insured", "account name", "policy number", "persona"})
# Columnas de la hoja Catalogos que se copian (las demás no hacen falta en las pruebas).
COLUMNAS_CATALOGOS = ("lineas de negocio lob", "stopper", "dependency", "status", "responsable")


def es_numero(texto: str) -> bool:
    """Valores solo numéricos (importes capturados en otra columna): se reemplazan igual,
    pero no se buscan como fuga porque coinciden con montos legítimos del archivo."""
    return texto.replace(".", "", 1).replace("-", "", 1).isdigit()


class Anonimizador:
    """Reemplazos consistentes por categoría, en orden de primera aparición."""

    def __init__(self) -> None:
        self.mapas: dict[str, dict[str, str]] = {}
        self.cuentas4: dict[str, str] = {}
        self.originales: set[str] = set()

    def texto(self, categoria: str, prefijo: str, valor: object) -> str | None:
        limpio = limpiar_texto(valor)
        if limpio is None:
            return None
        mapa = self.mapas.setdefault(categoria, {})
        clave = limpio.lower()
        if clave not in mapa:
            mapa[clave] = f"{prefijo} {len(mapa) + 1:04d}"
        if categoria in VERIFICADAS and not es_numero(limpio):
            self.originales.add(limpio)
        return mapa[clave]

    def persona(self, valor: object) -> str | None:
        return self.texto("persona", "Responsable", valor)

    def cuenta4(self, valor: str) -> str:
        """4 dígitos inventados por cada 4 dígitos reales (sin colisiones)."""
        if valor not in self.cuentas4:
            self.cuentas4[valor] = f"{1001 + len(self.cuentas4):04d}"
        return self.cuentas4[valor]

    def account(self, valor: object) -> object:
        limpio = limpiar_texto(valor)
        if limpio is None or not limpio.isdigit():
            return valor
        return int(self.cuenta4(limpio[-4:].zfill(4)))

    def account_number(self, valor: object) -> object:
        limpio = limpiar_texto(valor)
        if limpio is None:
            return valor
        mapa = self.mapas.setdefault("account_number", {})
        if limpio not in mapa:
            digitos = "".join(c for c in limpio if c.isdigit())
            if len(digitos) >= 4:
                prefijo = f"{len(mapa) + 1:0{max(len(digitos) - 4, 1)}d}"
                mapa[limpio] = prefijo + self.cuenta4(digitos[-4:])
            else:
                mapa[limpio] = f"CTA-ANON {len(mapa) + 1:04d}"
        if len(limpio) >= 6:
            self.originales.add(limpio)
        return mapa[limpio]


def _ubicar(filas: list[tuple[object, ...]], buscado: Callable[[str], bool]) -> int | None:
    for i, fila in enumerate(filas[:FILAS_ENCABEZADO]):
        if any(buscado(normalizar_encabezado(c)) for c in fila):
            return i
    return None


def anonimizar_cc(filas: list[tuple[object, ...]], a: Anonimizador) -> list[list[object]]:
    """Hoja CC: nota genérica en lugar de la fila 1, encabezados y filas con contenido."""
    i_enc = _ubicar(filas, lambda n: n == "post date")
    if i_enc is None:
        raise ValueError("La hoja CC no tiene el encabezado Post Date.")
    encabezados = [normalizar_encabezado(c) for c in filas[i_enc]]
    salida: list[list[object]] = [["Guía anonimizada para pruebas (datos inventados)."]]
    salida.extend([] for _ in range(i_enc - 1))
    salida.append(list(filas[i_enc]))
    for fila in filas[i_enc + 1 :]:
        if all(c is None or (isinstance(c, str) and not c.strip()) for c in fila):
            continue
        nueva = list(fila)
        for j, nombre in enumerate(encabezados[: len(nueva)]):
            if nombre in TEXTOS_CC:
                nueva[j] = a.texto(nombre, TEXTOS_CC[nombre], nueva[j])
            elif nombre in PERSONAS_CC:
                nueva[j] = a.persona(nueva[j])
            elif nombre == "account":
                nueva[j] = a.account(nueva[j])
            elif nombre == "account number":
                nueva[j] = a.account_number(nueva[j])
        salida.append(nueva)
    return salida


def anonimizar_catalogos(filas: list[tuple[object, ...]], a: Anonimizador) -> list[list[object]]:
    """Hoja Catalogos: solo las columnas que usan las semillas; Responsable reemplazado."""
    i_enc = _ubicar(filas, lambda n: n in COLUMNAS_CATALOGOS)
    if i_enc is None:
        raise ValueError("La hoja Catalogos no tiene los encabezados esperados.")
    encabezados = [normalizar_encabezado(c) for c in filas[i_enc]]
    conservar = [j for j, n in enumerate(encabezados) if n in COLUMNAS_CATALOGOS]
    salida: list[list[object]] = [[] for _ in range(i_enc)]
    for fila in filas[i_enc:]:
        nueva: list[object] = [None] * len(encabezados)
        for j in conservar:
            if j < len(fila):
                nueva[j] = fila[j]
        salida.append(nueva)
    j_resp = encabezados.index("responsable") if "responsable" in encabezados else None
    if j_resp is not None:
        for fila_salida in salida[i_enc + 1 :]:
            fila_salida[j_resp] = a.persona(fila_salida[j_resp])
    while salida and all(c is None for c in salida[-1]):
        salida.pop()
    return salida


def _leer(ruta: Path, hoja: str) -> list[tuple[object, ...]]:
    libro = load_workbook(ruta, read_only=True, data_only=True)
    try:
        if hoja not in libro.sheetnames:
            raise ValueError(f"La guía no tiene la hoja {hoja}.")
        return [tuple(f) for f in libro[hoja].iter_rows(values_only=True)]
    finally:
        libro.close()


def verificar_sin_originales(ruta: Path, originales: set[str]) -> int:
    """Cuenta celdas del archivo generado que contienen un valor original reemplazado."""
    buscados = {o.lower() for o in originales if len(o) >= 4}
    libro = load_workbook(ruta, read_only=True, data_only=True)
    encontrados = 0
    try:
        for hoja in libro.worksheets:
            for fila in hoja.iter_rows(values_only=True):
                for celda in fila:
                    texto = limpiar_texto(celda)
                    if texto and texto.lower() in buscados:
                        encontrados += 1
    finally:
        libro.close()
    return encontrados


def generar(guia: Path, salida: Path) -> dict[str, int]:
    """Escribe la guía anonimizada y devuelve conteos."""
    a = Anonimizador()
    cc = anonimizar_cc(_leer(guia, "CC"), a)
    catalogos = anonimizar_catalogos(_leer(guia, "Catalogos"), a)
    libro = Workbook()
    hoja_cc = libro.active
    hoja_cc.title = "CC"
    for fila in cc:
        hoja_cc.append(fila)
    hoja_cat = libro.create_sheet("Catalogos")
    for fila in catalogos:
        hoja_cat.append(fila)
    salida.parent.mkdir(parents=True, exist_ok=True)
    libro.save(salida)
    fugas = verificar_sin_originales(salida, a.originales)
    if fugas:
        salida.unlink()
        raise ValueError(f"Se encontraron {fugas} valores originales; no se generó el archivo.")
    conteos = {f"reemplazos {k}": len(v) for k, v in sorted(a.mapas.items())}
    conteos["filas CC"] = len(cc)
    conteos["filas Catalogos"] = len(catalogos)
    conteos["cuentas de 4 dígitos"] = len(a.cuentas4)
    return conteos


def main(argumentos: list[str] | None = None) -> int:
    lector = argparse.ArgumentParser(description="Genera la guía anonimizada de pruebas.")
    lector.add_argument("--archivo", type=Path, default=GUIA_POR_DEFECTO)
    lector.add_argument("--salida", type=Path, default=SALIDA_POR_DEFECTO)
    opciones = lector.parse_args(argumentos)
    guia, salida = opciones.archivo.resolve(), opciones.salida.resolve()
    if not guia.exists():
        print(f"No se encontró la guía en {guia}.", file=sys.stderr)
        return 1
    if guia == salida or "referencia" in salida.parts:
        print("La salida no puede ser la guía ni estar en la carpeta referencia.", file=sys.stderr)
        return 1
    try:
        conteos = generar(guia, salida)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Guía anonimizada escrita en {salida}.")
    for clave, valor in conteos.items():
        print(f"  {clave}: {valor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
