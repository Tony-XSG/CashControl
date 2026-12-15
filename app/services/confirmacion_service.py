"""Confirmación de monto (B8.4) y plantilla del correo (B14).

La plantilla se genera para copiar y pegar; su texto nunca se guarda en la base (K2).
Todo valor insertado en el HTML se escapa aquí; es el único lugar donde la pantalla marca
contenido como seguro, y solo con valores ya escapados (B10.7).
"""

from dataclasses import dataclass
from datetime import date

from markupsafe import Markup, escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import reloj
from app.models.catalogos import CatLob
from app.models.movimientos import Asignacion, Movimiento
from app.models.usuarios import Usuario
from app.security.entradas import limpiar_texto
from app.services import auditoria_service
from app.services.auth_service import Cliente
from app.services.normalizacion import formatear_monto
from app.services.validacion import ErrorEdicion, motivo, no_eliminado

SALUDO = "Dear"
LINEA_1 = "I hope you are doing well."
LINEA_2 = (
    "Many thanks for the notification, I confirm the receipt of the funds transferred to "
    "our account."
)
DESPEDIDA = "Best regards."
MESES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
ASUNTO_MIN = 5
ASUNTO_MAX = 500
MSG_YA_CONFIRMADO = "El monto ya está confirmado."
MSG_NO_CONFIRMADO = "El monto no está confirmado."


@dataclass(frozen=True)
class FilaCorreo:
    """Una parte del movimiento como aparece en el correo."""

    insured: str
    monto: str
    lob: str
    account: str


@dataclass(frozen=True)
class Plantilla:
    """Correo listo para copiar, o la lista de lo que falta (K1)."""

    faltantes: list[str]
    html: Markup | None = None
    texto: str | None = None


def fecha_en_ingles(valor: date) -> str:
    """February 02, 2026 (día con dos dígitos)."""
    return f"{MESES[valor.month - 1]} {valor.day:02d}, {valor.year}"


def account_cuatro_digitos(account: int | None) -> str:
    """Account de cuatro dígitos (se completa con ceros a la izquierda)."""
    return "" if account is None else f"{account:04d}"


def _partes(db: Session, movimiento_id: int) -> list[tuple[Asignacion, str | None]]:
    consulta = (
        select(Asignacion, CatLob.valor)
        .outerjoin(CatLob, CatLob.id == Asignacion.lob_id)
        .where(Asignacion.movimiento_id == movimiento_id)
        .order_by(Asignacion.orden)
    )
    return [(a, lob) for a, lob in db.execute(consulta)]


def faltantes(partes: list[tuple[Asignacion, str | None]]) -> list[str]:
    """K1: todas las partes deben tener LoB e Insured."""
    resultado = []
    varias = len(partes) > 1
    for asignacion, lob in partes:
        que = [n for n, v in (("LoB", lob), ("Insured", asignacion.insured)) if not v]
        if que:
            donde = f"Parte {asignacion.orden}" if varias else "El registro"
            resultado.append(f"{donde}: falta {' e '.join(que)}")
    return resultado


def _texto_tabla(encabezado: list[str], filas: list[list[str]], numerica: int) -> list[str]:
    """Tabla en texto plano con columnas alineadas por espacios (para el Bloc de notas)."""
    anchos = [max(len(f[i]) for f in [encabezado, *filas]) for i in range(len(encabezado))]

    def linea(valores: list[str]) -> str:
        celdas = [
            v.rjust(anchos[i]) if i == numerica else v.ljust(anchos[i])
            for i, v in enumerate(valores)
        ]
        return "  ".join(celdas).rstrip()

    return [linea(encabezado), *(linea(f) for f in filas)]


def generar(db: Session, movimiento: Movimiento) -> Plantilla:
    """Plantilla de B14 en HTML y en texto plano. El saludo lleva solo «Dear»; el nombre del
    destinatario lo agrega la pantalla al copiar."""
    partes = _partes(db, movimiento.id)
    pendientes = faltantes(partes)
    if pendientes:
        return Plantilla(faltantes=pendientes)
    cuenta = account_cuatro_digitos(movimiento.account)
    filas = [
        FilaCorreo(a.insured or "", formatear_monto(a.monto_centavos), lob or "", cuenta)
        for a, lob in partes
    ]
    titulo_monto = f"Amount ({movimiento.moneda})"
    fecha = fecha_en_ingles(movimiento.post_date)
    e = escape

    if len(filas) == 1:
        f = filas[0]
        pares = [
            ("Insured", f.insured),
            (titulo_monto, f.monto),
            ("LoB", f.lob),
            ("Account", f.account),
            ("Date of Payment", fecha),
        ]
        cuerpo = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in pares)
        tabla_html = f'<table border="1" cellpadding="4" cellspacing="0">{cuerpo}</table>'
        ancho = max(len(k) for k, _ in pares)
        tabla_texto = [f"{k.ljust(ancho)}  {v}" for k, v in pares]
    else:
        encabezado = ["Insured", titulo_monto, "LoB", "Account", "Date of Payment"]
        datos = [
            [f.insured, f.monto, f.lob, f.account, fecha if i == 0 else ""]
            for i, f in enumerate(filas)
        ]
        total = formatear_monto(sum(a.monto_centavos for a, _ in partes))
        datos.append(["Total", total, "", "", ""])
        cabeza = "".join(f"<th>{e(t)}</th>" for t in encabezado)
        renglones = "".join(
            "<tr>" + "".join(f"<td>{e(v)}</td>" for v in fila) + "</tr>" for fila in datos
        )
        tabla_html = (
            '<table border="1" cellpadding="4" cellspacing="0">'
            f"<thead><tr>{cabeza}</tr></thead><tbody>{renglones}</tbody></table>"
        )
        tabla_texto = _texto_tabla(encabezado, datos, numerica=1)

    html = Markup(  # noqa: S704  Todos los valores ya pasaron por escape().
        f"<p data-saludo>{e(SALUDO)}</p><p>{e(LINEA_1)}</p><p>{e(LINEA_2)}</p>"
        f"{tabla_html}<p>{e(DESPEDIDA)}</p>"
    )
    texto = "\n".join([SALUDO, "", LINEA_1, LINEA_2, "", *tabla_texto, "", DESPEDIDA])
    return Plantilla(faltantes=[], html=html, texto=texto)


def confirmar(
    db: Session,
    movimiento_id: int,
    asunto: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """K3 y K4: guarda el asunto del correo enviado y marca el monto como confirmado."""
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    no_eliminado(movimiento)
    if movimiento.monto_confirmado:
        raise ErrorEdicion(MSG_YA_CONFIRMADO)
    pendientes = faltantes(_partes(db, movimiento.id))
    if pendientes:
        raise ErrorEdicion(pendientes)
    try:
        texto = limpiar_texto(
            asunto or "", ASUNTO_MAX, ASUNTO_MIN, nombre="El asunto del correo enviado"
        )
    except ValueError as error:
        raise ErrorEdicion(str(error)) from error
    antes = {"monto_confirmado": False, "por_confirmar": movimiento.por_confirmar}
    movimiento.monto_confirmado = True
    movimiento.correo_confirmacion_asunto = texto
    movimiento.confirmado_por_id = usuario.id
    movimiento.confirmado_en = reloj.ahora()
    movimiento.por_confirmar = False
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    auditoria_service.registrar(
        db,
        "CONFIRMAR_MONTO",
        usuario=usuario,
        entidad="movimiento",
        entidad_id=movimiento.id,
        movimiento_id=movimiento.id,
        antes=antes,
        despues={
            "monto_confirmado": True,
            "por_confirmar": False,
            "correo_confirmacion_asunto": texto,
        },
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )
    return movimiento


def reabrir(
    db: Session,
    movimiento_id: int,
    texto_motivo: str | None,
    usuario: Usuario,
    cliente: Cliente | None = None,
) -> Movimiento:
    """K5: reabre con motivo; el asunto y quién confirmó quedan en la auditoría."""
    movimiento = db.get(Movimiento, movimiento_id)
    if movimiento is None:
        raise ErrorEdicion("El movimiento no existe")
    no_eliminado(movimiento)
    if not movimiento.monto_confirmado:
        raise ErrorEdicion(MSG_NO_CONFIRMADO)
    razon = motivo(texto_motivo)
    antes = {
        "monto_confirmado": True,
        "correo_confirmacion_asunto": movimiento.correo_confirmacion_asunto,
        "confirmado_por_id": movimiento.confirmado_por_id,
        "confirmado_en": movimiento.confirmado_en.isoformat() if movimiento.confirmado_en else None,
    }
    movimiento.monto_confirmado = False
    movimiento.correo_confirmacion_asunto = None
    movimiento.confirmado_por_id = None
    movimiento.confirmado_en = None
    movimiento.actualizado_por_id = usuario.id
    db.flush()
    auditoria_service.registrar(
        db,
        "REABRIR_CONFIRMACION",
        usuario=usuario,
        entidad="movimiento",
        entidad_id=movimiento.id,
        movimiento_id=movimiento.id,
        antes=antes,
        despues={"monto_confirmado": False},
        detalle=razon,
        ip=cliente.ip if cliente else None,
        user_agent=cliente.user_agent if cliente else None,
    )
    return movimiento
