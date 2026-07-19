"""Shared library for Music Agent services.

Contains the SQLAlchemy schema (``db.models``), database session helpers
(``db.session``), settings (``config``), and the Pydantic v2 models used at every
service boundary (``models``). Services import from here; they never import one
another.
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
