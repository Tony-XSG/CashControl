"""Límites de peticiones por ventana de un minuto, en memoria del proceso (B10.2, B10.12)."""

import threading
import time
from collections import defaultdict, deque


class LimitadorVentana:
    """Permite hasta `maximo` eventos por clave dentro de `segundos`."""

    def __init__(self, maximo: int, segundos: float = 60.0) -> None:
        self.maximo = maximo
        self.segundos = segundos
        self._eventos: dict[str, deque[float]] = defaultdict(deque)
        self._candado = threading.Lock()

    def permitir(self, clave: str) -> bool:
        """Registra un evento y dice si está dentro del límite."""
        ahora = time.monotonic()
        with self._candado:
            cola = self._eventos[clave]
            while cola and ahora - cola[0] >= self.segundos:
                cola.popleft()
            if len(cola) >= self.maximo:
                return False
            cola.append(ahora)
            return True

    def reiniciar(self) -> None:
        """Olvida todos los eventos (pruebas)."""
        with self._candado:
            self._eventos.clear()


# TODO fase 8: con varios procesos de uvicorn el límite es por proceso (ver DECISIONES).
limite_login_ip = LimitadorVentana(10)
limite_general_ip = LimitadorVentana(120)
# Límite de subidas por usuario (B10.8); se usa en la fase de cargas.
limite_subidas_usuario = LimitadorVentana(10)


def reiniciar_todos() -> None:
    """Reinicia todos los limitadores (pruebas)."""
    for limitador in (limite_login_ip, limite_general_ip, limite_subidas_usuario):
        limitador.reiniciar()
