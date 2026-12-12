"""Reglas de cobro de Allju (fuente: Respuestas guardadas WhatsApp v5.1, 23-nov-2026).

Todo el cálculo de precios vive aquí, en código, para que la IA nunca invente
un precio: la IA solo lee lo que devuelven estas funciones.

Cambiar una regla = cambiar este archivo (o reglas_precios.json) y reiniciar.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

REGLAS = json.loads((Path(__file__).parent / "reglas_precios.json").read_text(encoding="utf-8"))

# Medios de pago que reciben el trato "precio bajo" (4% o precio Yape propio).
MEDIOS_PRECIO_BAJO = {"yape", "plin", "efectivo"}
if REGLAS.get("transferencia_como_yape"):
    MEDIOS_PRECIO_BAJO.add("transferencia")
MEDIOS_VALIDOS = MEDIOS_PRECIO_BAJO | {"tarjeta", "link", "transferencia"}


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("'", "").replace("’", "")
    t = re.sub(r"(\d)\s*(kg|g)\b", r"\1 \2", t)
    return re.sub(r"\s+", " ", t).strip()


def marca_de(nombre: str, categorias: list[str] | None = None) -> str | None:
    """Detecta la marca por el nombre o las categorías del producto."""
    texto = _norm(nombre + " " + " ".join(categorias or []))
    for marca, alias in REGLAS["alias_marcas"].items():
        if any(re.search(rf"\b{re.escape(a)}\b", texto) for a in alias):
            return marca
    return None


def _redondear_010(valor: Decimal) -> Decimal:
    return (valor * 10).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / 10


def _promo_vigente(marca: str | None, hoy: date) -> dict | None:
    for promo in REGLAS["promos"]:
        if promo["marca"] == marca and promo["desde"] <= hoy.isoformat() <= promo["hasta"]:
            return promo
    return None


@dataclass
class Precio:
    precio_web: Decimal          # precio con tarjeta o link (el de la web)
    precio_bajo: Decimal         # con Yape, Plin o efectivo
    regla: str                   # explicación corta, para la IA y para auditoría
    regalo: str | None = None
    promo: str | None = None     # promo de la hoja «Promociones vigentes», texto para la IA

    @property
    def dos_precios(self) -> bool:
        return self.precio_bajo != self.precio_web


def precio_producto(nombre: str, precio_web: Decimal, categorias: list[str] | None = None,
                    hoy: date | None = None, ahora=None) -> Precio:
    hoy = hoy or date.today()
    n = _norm(nombre)
    # 0) Hoja «Promociones vigentes»: fuente única de precios promocionales.
    from . import promos
    p = promos.promo_para(nombre, ahora=ahora)
    if p:
        texto = (f"Promo {p.codigo or ''} hasta {p.hasta:%d/%m %H:%M}: S/ {p.precio_promo:.2f}"
                 f" ({p.condicion}; {p.medio_pago}). {p.notas}").strip()
        if p.precio_por_unidad:
            bajo = p.precio_promo
            web = precio_web if p.solo_pago_bajo else p.precio_promo
            return Precio(web, bajo, f"promo de la hoja ({p.codigo})", promo=texto)
        # Packs (6+1, etc.): el precio unitario no cambia; la IA explica la condición tal cual.
        base = _precio_sin_hoja(n, nombre, precio_web, categorias, hoy)
        base.promo = texto
        return base
    return _precio_sin_hoja(n, nombre, precio_web, categorias, hoy)


def _precio_sin_hoja(n, nombre, precio_web, categorias, hoy) -> Precio:
    # 1) Precios Yape propios (Mio Cane, Mio Gatto, Brit Premium Sensitive 15 kg).
    for esp in REGLAS["precios_especiales"]:
        if all(_norm(k) in n for k in esp["contiene"]):
            return Precio(Decimal(str(esp["tarjeta"])), Decimal(str(esp["yape"])),
                          f"precio especial: {esp['nombre']}")
    marca = marca_de(nombre, categorias)
    # 2) Promo vigente (ej. Ducca 1-7 dic: regalo y sin 4%).
    promo = _promo_vigente(marca, hoy)
    if promo:
        return Precio(precio_web, precio_web, f"promo {promo['nombre']}: precio web, sin 4%",
                      regalo=promo["regalo"])
    # 3) Marcas con 4% pagando Yape, Plin o efectivo.
    if marca in REGLAS["marcas_4_por_ciento"]:
        bajo = _redondear_010(precio_web * Decimal("0.96"))
        return Precio(precio_web, bajo, f"{marca}: 4% con Yape, Plin o efectivo")
    # 4) Hill's, Brit y el resto: precio web con cualquier medio.
    if marca in REGLAS["marcas_sin_descuento"]:
        return Precio(precio_web, precio_web, f"{marca}: precio web, sin descuento")
    return Precio(precio_web, precio_web, "precio web con cualquier medio de pago")


def cotizar(items: list[dict], medio_pago: str, hoy: date | None = None) -> dict:
    """items: [{nombre, precio_web, cantidad, categorias}] -> totales y envío."""
    medio = _norm(medio_pago)
    if medio not in MEDIOS_VALIDOS:
        raise ValueError(f"medio de pago no reconocido: {medio_pago}")
    bajo = medio in MEDIOS_PRECIO_BAJO
    lineas, total, subtotal_web, regalos = [], Decimal(0), Decimal(0), []
    for it in items:
        p = precio_producto(it["nombre"], Decimal(str(it["precio_web"])), it.get("categorias"), hoy)
        cant = int(it.get("cantidad", 1))
        unit = p.precio_bajo if bajo else p.precio_web
        lineas.append({"producto": it["nombre"], "cantidad": cant, "precio_unitario": f"{unit:.2f}",
                       "subtotal": f"{unit * cant:.2f}", "regla": p.regla})
        total += unit * cant
        subtotal_web += p.precio_web * cant
        if p.regalo:
            regalos.append(p.regalo)
        if p.promo:
            regalos.append(p.promo)
    minimo = Decimal(str(REGLAS["envio_gratis_desde"]))
    regalo_250 = subtotal_web >= Decimal(str(REGLAS["regalo_a_eleccion_desde"]))
    return {
        "medio_pago": medio_pago,
        "lineas": lineas,
        "total_productos": f"{total:.2f}",
        # El envío gratis se mide con el precio web, antes del 4%.
        "envio_gratis_lima": subtotal_web >= minimo,
        "falta_para_envio_gratis": f"{max(Decimal(0), minimo - subtotal_web):.2f}",
        "regalos_promo": regalos,
        "aplica_regalo_a_eleccion_s250": regalo_250,
        "nota": "Costo de delivery si no llega a S/ 99: lo confirma una persona según el distrito.",
    }
