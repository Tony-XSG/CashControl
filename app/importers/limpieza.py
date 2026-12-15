"""Limpieza y normalización de filas de Excel (B11.1, pasos 5 a 12). Sin acceso a la base."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from openpyxl.utils.datetime import from_excel

from app.services.normalizacion import a_centavos

# Las 34 columnas de la hoja CC en el orden de B7 (también es el orden de exportación).
COLUMNAS_CC: tuple[str, ...] = (
    "ID",
    "LoB",
    "Status",
    "Prima",
    "Account",
    "TRC Number",
    "Account Number",
    "Account Type",
    "Account Name",
    "Post Date",
    "Reference",
    "Additional Reference",
    "Policy Number",
    "Amount",
    "Description",
    "Type",
    "Text",
    "Insured",
    "Separación de cuentas",
    "Comentarios_ Status",
    "Comentarios_ Stopper",
    "Comentarios_ Dependency",
    "Comentarios_ Owner",
    "Comentarios_ Next Action",
    "Comentarios_ Responsable",
    "Comentarios_ Follow up Date / Target",
    "Comentarios_ Comment",
    "Subject/Support",
    "Unapplied / Unallocated",
    "Dias",
    "Comentario Obligatorio",
    "Banding",
    "Monto Confirmado ?",
    "Correo Monto de Confirmación",
)

# Columnas calculadas: se ignoran siempre (B11.1.4).
CALCULADAS = frozenset({"unapplied / unallocated", "dias", "comentario obligatorio", "banding"})
SEPARACION = "separacion de cuentas"
POR_CONFIRMAR = "por confirmar"
SIN_COMPROBANTE = "sin comprobante"
PATRON_CIENTIFICA = re.compile(r"^[+-]?\d+(\.\d+)?[eE][+-]?\d+$")
VERDADEROS = frozenset({"true", "verdadero", "si", "sí", "yes", "x", "1"})
FALSOS = frozenset({"false", "falso", "no", "0"})
CORRECCIONES_TIPO_CUENTA = {"cheking": "Checking"}


def normalizar_encabezado(texto: object) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    if texto is None:
        return ""
    sin_acentos = unicodedata.normalize("NFKD", str(texto))
    sin_acentos = "".join(c for c in sin_acentos if not unicodedata.combining(c))
    return " ".join(sin_acentos.lower().split())


def alias_cc() -> dict[str, str]:
    """Nombre normalizado aceptado -> nombre canónico (normalizado) de la columna."""
    mapa = {normalizar_encabezado(c): normalizar_encabezado(c) for c in COLUMNAS_CC}
    extras = {
        "posting date": "post date",
        "fecha": "post date",
        "monto": "amount",
        "importe": "amount",
        "account no": "account number",
        "referencia": "reference",
        "descripcion": "description",
    }
    mapa.update(extras)
    return mapa


def clave_catalogo(valor: str) -> str:
    """Comparación de catálogos sin distinguir mayúsculas ni espacios (B11.1.11)."""
    return "".join(normalizar_encabezado(valor).split())


# --- Conversión de celdas -------------------------------------------------------------


def _decimal_de_numero(valor: int | float) -> Decimal:
    """Número de Excel a Decimal sin pasar por aritmética binaria (usa su texto más corto)."""
    return Decimal(repr(valor)) if isinstance(valor, float) else Decimal(valor)


def limpiar_texto(valor: object) -> str | None:
    """Texto sin espacios sobrantes; espacios no separables y saltos pasan a un espacio."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        texto = "Verdadero" if valor else "Falso"
    elif isinstance(valor, (int, float)):
        texto = _texto_de_numero(valor)
    elif isinstance(valor, datetime):
        texto = valor.date().isoformat() if valor.time() == datetime.min.time() else str(valor)
    elif isinstance(valor, date):
        texto = valor.isoformat()
    else:
        texto = str(valor)
    texto = " ".join(texto.replace("\xa0", " ").split())
    return texto or None


def _texto_de_numero(valor: int | float) -> str:
    """Número a texto sin notación científica y sin decimales si es entero."""
    decimal = _decimal_de_numero(valor)
    if decimal == decimal.to_integral_value():
        return format(decimal.quantize(Decimal(1)), "f")
    return format(decimal.normalize(), "f")


def limpiar_identificador(valor: object) -> tuple[str | None, bool]:
    """Account Number, TRC Number y Reference. Devuelve (texto, aviso_de_precision)."""
    texto = limpiar_texto(valor)
    if texto is None:
        return None, False
    return texto, isinstance(valor, str) and bool(PATRON_CIENTIFICA.match(texto))


def convertir_importe(valor: object) -> int:
    """Importe a centavos con Decimal y ROUND_HALF_UP. ValueError si no es numérico."""
    if valor is None or isinstance(valor, bool):
        raise ValueError("Importe vacío o inválido.")
    if isinstance(valor, (int, float)):
        return a_centavos(_decimal_de_numero(valor))
    texto = limpiar_texto(valor)
    if texto is None:
        raise ValueError("Importe vacío.")
    return a_centavos(texto)


def convertir_fecha(valor: object, hoy: date) -> date:
    """Fecha de Excel, serial, AAAA-MM-DD o DD/MM/AAAA. Posterior a hoy: ValueError."""
    fecha: date
    if isinstance(valor, datetime):
        fecha = valor.date()
    elif isinstance(valor, date):
        fecha = valor
    elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
        try:
            convertido = from_excel(valor)
        except (ValueError, OverflowError) as error:
            raise ValueError("Fecha inválida.") from error
        fecha = convertido.date() if isinstance(convertido, datetime) else convertido  # type: ignore[assignment]
    elif isinstance(valor, str):
        texto = valor.strip()
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
                fecha = date.fromisoformat(texto)
            elif re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", texto):
                dia, mes, anio = (int(p) for p in texto.split("/"))
                fecha = date(anio, mes, dia)
            else:
                raise ValueError("Formato de fecha no aceptado (usa AAAA-MM-DD o DD/MM/AAAA).")
        except ValueError as error:
            raise ValueError(
                str(error) if "Formato" in str(error) else "Fecha inválida."
            ) from error
    else:
        raise ValueError("Fecha vacía o inválida.")
    if fecha > hoy:
        raise ValueError("La fecha es posterior a hoy.")
    return fecha


def convertir_booleano(valor: object) -> bool | None:
    """Verdadero o falso; None si no se reconoce."""
    if valor is None:
        return False
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return valor != 0
    texto = (limpiar_texto(valor) or "").lower()
    if not texto or texto in FALSOS:
        return False
    if texto in VERDADEROS:
        return True
    return None


def normalizar_prima(valor: str | None) -> tuple[str | None, bool]:
    """Prima o No Prima (No prima, no prima y variantes). Devuelve (valor, reconocido)."""
    if valor is None:
        return None, True
    clave = clave_catalogo(valor)
    if clave == "prima":
        return "Prima", True
    if clave == "noprima":
        return "No Prima", True
    return None, False


# --- Fila limpia ---------------------------------------------------------------------


@dataclass
class Incidencia:
    """Rechazo (error) o aviso de una fila del archivo."""

    fila: int | None
    campo: str | None
    motivo: str
    gravedad: str  # error o aviso


@dataclass
class FilaLimpia:
    """Una fila de la hoja CC ya limpia. Los catálogos siguen como texto."""

    fila: int
    post_date: date
    monto_centavos: int
    legacy_id: int | None = None
    lob: str | None = None
    por_confirmar: bool = False
    es_prima: str | None = None
    account: int | None = None
    trc_number: str | None = None
    account_number: str | None = None
    account_type: str | None = None
    account_name: str | None = None
    reference: str | None = None
    referencia_adicional: str | None = None
    sin_comprobante: bool = False
    policy_number: str | None = None
    descripcion: str | None = None
    tipo: str | None = None
    texto: str | None = None
    insured: str | None = None
    separacion_centavos: int | None = None
    comentario: dict[str, object] = field(default_factory=dict)
    monto_confirmado: bool = False
    correo_asunto: str | None = None

    @property
    def cuenta_agrupacion(self) -> str | None:
        """Cuenta para agrupar separaciones: Account (4 dígitos) o el final de Account Number."""
        if self.account is not None:
            return f"{self.account:04d}"
        return self.account_number


CAMPOS_COMENTARIO = {
    "comentarios_ status": "status",
    "comentarios_ stopper": "stopper",
    "comentarios_ dependency": "dependency",
    "comentarios_ owner": "owner",
    "comentarios_ next action": "next_action",
    "comentarios_ follow up date / target": "fecha_objetivo",
    "comentarios_ comment": "comentario",
    "subject/support": "soporte",
}


@dataclass
class ResultadoLimpieza:
    """Filas limpias, incidencias y conteos de la lectura."""

    filas: list[FilaLimpia] = field(default_factory=list)
    incidencias: list[Incidencia] = field(default_factory=list)
    leidas: int = 0
    rechazadas: int = 0
    ignoradas: int = 0

    def aviso(self, fila: int | None, campo: str | None, motivo: str) -> None:
        """Agrega un aviso."""
        self.incidencias.append(Incidencia(fila, campo, motivo, "aviso"))

    def rechazo(self, fila: int, campo: str | None, motivo: str) -> None:
        """Agrega un rechazo de fila."""
        self.incidencias.append(Incidencia(fila, campo, motivo, "error"))
        self.rechazadas += 1

    @property
    def avisos(self) -> int:
        """Cantidad de avisos."""
        return sum(1 for i in self.incidencias if i.gravedad == "aviso")


def _vacia(fila: tuple[object, ...]) -> bool:
    return all(c is None or (isinstance(c, str) and not c.strip()) for c in fila)


def limpiar_filas(
    filas: list[tuple[int, tuple[object, ...]]],
    columnas: dict[str, int],
    hoy: date,
    *,
    usar_separacion: bool,
) -> ResultadoLimpieza:
    """Aplica B11.1 a las filas. `columnas` mapea el nombre canónico a su índice."""
    r = ResultadoLimpieza()
    i_fecha, i_monto = columnas.get("post date"), columnas.get("amount")

    def celda(fila: tuple[object, ...], nombre: str) -> object:
        j = columnas.get(nombre)
        return fila[j] if j is not None and j < len(fila) else None

    def tiene_fecha(fila: tuple[object, ...]) -> bool:
        return i_fecha is not None and limpiar_texto(celda(fila, "post date")) is not None

    con_fecha = [n for n, f in filas if tiene_fecha(f)]
    ultima_con_fecha = max(con_fecha) if con_fecha else 0
    for numero, fila in filas:
        if _vacia(fila):
            continue  # Filas totalmente vacías: no cuentan como leídas.
        sin_fecha = not tiene_fecha(fila)
        sin_monto = i_monto is None or limpiar_texto(celda(fila, "amount")) is None
        if (sin_fecha and sin_monto) or (sin_fecha and numero > ultima_con_fecha):
            r.ignoradas += 1
            r.aviso(
                numero,
                None,
                "Fila sin Post Date ni Amount, o total debajo de los datos: se ignora.",
            )
            continue
        r.leidas += 1
        limpia = _limpiar_fila(numero, fila, celda, hoy, r, usar_separacion)
        if limpia is not None:
            r.filas.append(limpia)
    return r


def _limpiar_fila(numero, fila, celda, hoy, r: ResultadoLimpieza, usar_separacion: bool):  # type: ignore[no-untyped-def]
    """Limpia una fila; si tiene un error que la invalida, la rechaza y devuelve None."""
    try:
        post_date = convertir_fecha(celda(fila, "post date"), hoy)
    except ValueError as error:
        r.rechazo(numero, "Post Date", str(error))
        return None
    try:
        monto = convertir_importe(celda(fila, "amount"))
    except ValueError as error:
        r.rechazo(numero, "Amount", f"Importe no numérico: {error}")
        return None

    def texto(nombre: str) -> str | None:
        return limpiar_texto(celda(fila, nombre))

    limpia = FilaLimpia(fila=numero, post_date=post_date, monto_centavos=monto)
    for campo, nombre in (
        ("trc_number", "trc number"),
        ("account_number", "account number"),
        ("reference", "reference"),
    ):
        valor, impreciso = limpiar_identificador(celda(fila, nombre))
        setattr(limpia, campo, valor)
        if impreciso:
            r.aviso(numero, nombre, "Posible pérdida de precisión (notación científica).")
    limpia.account_type = texto("account type")
    if limpia.account_type:
        limpia.account_type = CORRECCIONES_TIPO_CUENTA.get(
            limpia.account_type.lower(), limpia.account_type
        )
    limpia.account_name = texto("account name")
    limpia.descripcion = texto("description")
    limpia.tipo = texto("type")
    limpia.texto = texto("text")
    limpia.insured = texto("insured")
    limpia.policy_number = texto("policy number")
    limpia.lob = texto("lob")
    limpia.correo_asunto = texto("correo monto de confirmacion")

    # Account: 4 dígitos; si falta, los últimos 4 de Account Number.
    cuenta = texto("account")
    if cuenta is not None:
        if cuenta.isdigit() and len(cuenta) <= 4:
            limpia.account = int(cuenta)
        else:
            r.aviso(numero, "Account", "Account no es un número de 4 dígitos: se deja vacío.")
    if limpia.account is None and limpia.account_number:
        digitos = re.sub(r"\D", "", limpia.account_number)
        if len(digitos) >= 4:
            limpia.account = int(digitos[-4:])

    identificador = texto("id")
    if identificador is not None:
        if identificador.isdigit():
            limpia.legacy_id = int(identificador)
        else:
            r.aviso(numero, "ID", "ID no numérico: se ignora.")

    status = texto("status")
    if status is not None:
        if clave_catalogo(status) == clave_catalogo(POR_CONFIRMAR):
            limpia.por_confirmar = True
        else:
            r.aviso(numero, "Status", "Status distinto de Por Confirmar: se ignora.")

    prima, reconocida = normalizar_prima(texto("prima"))
    limpia.es_prima = prima
    if not reconocida:
        r.aviso(numero, "Prima", "Prima no reconocida (solo Prima o No Prima): se deja vacía.")

    referencia = texto("additional reference")
    if referencia is not None and clave_catalogo(referencia) == clave_catalogo(SIN_COMPROBANTE):
        limpia.sin_comprobante = True
    else:
        limpia.referencia_adicional = referencia

    if usar_separacion:
        separacion = celda(fila, SEPARACION)
        if limpiar_texto(separacion) is not None:
            try:
                limpia.separacion_centavos = convertir_importe(separacion)
            except ValueError:
                r.aviso(numero, "Separación de cuentas", "Separación no numérica: se ignora.")

    confirmado = convertir_booleano(celda(fila, "monto confirmado ?"))
    if confirmado is None:
        r.aviso(numero, "Monto Confirmado ?", "Valor no reconocido: se toma como falso.")
        confirmado = False
    limpia.monto_confirmado = confirmado

    for nombre, clave in CAMPOS_COMENTARIO.items():
        valor = celda(fila, nombre)
        if clave == "fecha_objetivo":
            if limpiar_texto(valor) is None:
                continue
            try:
                limpia.comentario[clave] = _fecha_sin_limite(valor)
            except ValueError:
                r.aviso(
                    numero, "Comentarios_ Follow up Date / Target", "Fecha inválida: se ignora."
                )
            continue
        limpio = limpiar_texto(valor)
        if limpio is not None:
            limpia.comentario[clave] = limpio
    return limpia


def _fecha_sin_limite(valor: object) -> date:
    """Fecha objetivo: puede ser futura."""
    return convertir_fecha(valor, date.max)
