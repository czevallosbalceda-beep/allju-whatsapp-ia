"""Promociones vigentes desde la hoja «Allju – Promociones vigentes» (pestaña «Promos vigentes»).

Es la fuente única de precios promocionales (acuerdo del 11-dic-2026): el bot no
guarda promos propias. La hoja se lee como CSV:
- PROMOS_CSV_URL: enlace "Publicar en la web > Promos vigentes > CSV" (solo esa pestaña;
  la de márgenes NO se publica), o cualquier URL que devuelva ese CSV.
Se guarda en memoria 10 minutos.

Columnas usadas: Producto, Precio normal web (S/), Precio promo (S/), Condición,
Medio de pago, Código, Desde, Hasta (cierre), Notas para ventas.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx

log = logging.getLogger("allju.promos")
LIMA = ZoneInfo("America/Lima")
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
         "jul": 7, "ago": 8, "set": 9, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
CACHE_SEG = 600
_cache: tuple[float, list["Promo"]] = (0.0, [])


@dataclass
class Promo:
    producto: str
    precio_promo: Decimal
    precio_normal: Decimal | None
    condicion: str
    medio_pago: str
    codigo: str
    desde: datetime
    hasta: datetime
    notas: str

    @property
    def precio_por_unidad(self) -> bool:
        """True si el precio promo reemplaza el precio de una unidad (no es un pack 6+1)."""
        return self.condicion.strip().lower().startswith("precio por")

    @property
    def solo_pago_bajo(self) -> bool:
        m = self.medio_pago.lower()
        return "yape" in m and "tarjeta" not in m

    def vigente(self, ahora: datetime) -> bool:
        return self.desde <= ahora <= self.hasta


def _soles(t: str) -> Decimal | None:
    t = re.sub(r"[^\d.,]", "", t or "").replace(",", "")
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def _fecha(t: str, fin: bool, hoy: datetime) -> datetime | None:
    """'jue 10-dic' o 'dom 13-dic 23:59' -> fecha en Lima. Sin hora: 00:00 (desde) o 23:59 (hasta)."""
    m = re.search(r"(\d{1,2})-([a-z]{3})\w*(?:\s+(\d{1,2}):(\d{2}))?", (t or "").lower())
    if not m or m.group(2) not in MESES:
        return None
    dia, mes = int(m.group(1)), MESES[m.group(2)]
    anio = hoy.year + (1 if mes < hoy.month - 6 else 0) - (1 if mes > hoy.month + 6 else 0)
    if m.group(3):
        h, mi = int(m.group(3)), int(m.group(4))
    else:
        h, mi = (23, 59) if fin else (0, 0)
    return datetime(anio, mes, dia, h, mi, tzinfo=LIMA)


def leer_csv(texto: str, hoy: datetime | None = None) -> list[Promo]:
    hoy = hoy or datetime.now(LIMA)
    filas = list(csv.reader(io.StringIO(texto)))
    # La cabecera es la fila que contiene "Producto".
    i = next((k for k, f in enumerate(filas) if any(c.strip() == "Producto" for c in f)), None)
    if i is None:
        return []
    cab = [c.strip() for c in filas[i]]

    def col(f, nombre_empieza):
        j = next((k for k, c in enumerate(cab) if c.startswith(nombre_empieza)), None)
        return f[j].strip() if j is not None and j < len(f) else ""

    promos = []
    for f in filas[i + 1:]:
        prod, precio = col(f, "Producto"), _soles(col(f, "Precio promo"))
        desde, hasta = _fecha(col(f, "Desde"), False, hoy), _fecha(col(f, "Hasta"), True, hoy)
        if not (prod and precio and desde and hasta):
            continue
        promos.append(Promo(prod, precio, _soles(col(f, "Precio normal")), col(f, "Condición"),
                            col(f, "Medio de pago"), col(f, "Código"), desde, hasta, col(f, "Notas")))
    return promos


def cargar(forzar: bool = False) -> list[Promo]:
    global _cache
    url = os.getenv("PROMOS_CSV_URL", "")
    if not url:
        return []
    if not forzar and time.time() - _cache[0] < CACHE_SEG:
        return _cache[1]
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True)
        r.raise_for_status()
        _cache = (time.time(), leer_csv(r.content.decode("utf-8")))
    except Exception:
        log.exception("No se pudo leer la hoja de promociones; se usan las últimas leídas")
    return _cache[1]


def _clave(nombre: str) -> str:
    from .precios import _norm
    return _norm(nombre.split("·")[0])


def promo_para(nombre_producto: str, ahora: datetime | None = None,
               promos: list[Promo] | None = None) -> Promo | None:
    """Promo vigente cuyo nombre (antes del '·') está contenido en el nombre del producto de la web."""
    from .precios import _norm
    ahora = ahora or datetime.now(LIMA)
    palabras = set(_norm(nombre_producto).split())
    for p in (promos if promos is not None else cargar()):
        # Todas las palabras del nombre de la promo deben estar en el nombre del producto.
        if p.vigente(ahora) and set(_clave(p.producto).replace("&", " ").split()) <= palabras | {""}:
            return p
    return None
