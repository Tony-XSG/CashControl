"""Clase base declarativa de todos los modelos."""

from sqlalchemy.orm import DeclarativeBase

from app.db import metadata


class Base(DeclarativeBase):
    """Base de los modelos; usa la convención de nombres de app.db."""

    metadata = metadata
