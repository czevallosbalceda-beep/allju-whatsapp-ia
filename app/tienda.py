"""Lectura del catálogo y de pedidos de allju.pe (WooCommerce).

- Catálogo: Store API pública (/wp-json/wc/store/v1/products), sin claves.
- Pedidos: API REST de WooCommerce con clave de SOLO LECTURA (opcional).
  Si no hay clave, la herramienta de pedidos responde que lo ve una persona.
"""
from __future__ import annotations

import html
import os
import re
from decimal import Decimal

import httpx

from .precios import precio_producto

BASE = os.getenv("ALLJU_WEB", "https://allju.pe")
_cliente = httpx.Client(base_url=BASE, timeout=15, headers={"User-Agent": "allju-asistente-whatsapp/1.0"})


def _texto(h: str, maximo: int = 220) -> str:
    t = html.unescape(re.sub(r"<[^>]+>", " ", h or ""))
    return re.sub(r"\s+", " ", t).strip()[:maximo]


def _a_soles(p: dict) -> Decimal:
    unidades = int(p["prices"].get("currency_minor_unit", 2))
    return Decimal(p["prices"]["price"]) / (10 ** unidades)


def _ficha(p: dict) -> dict:
    cats = [c["name"] for c in p.get("categories", [])]
    web = _a_soles(p)
    precio = precio_producto(p["name"], web, cats)
    regular = Decimal(p["prices"]["regular_price"]) / (10 ** int(p["prices"].get("currency_minor_unit", 2)))
    return {
        "id": p["id"],
        "nombre": html.unescape(p["name"]),
        "precio_tarjeta_o_link": f"{precio.precio_web:.2f}",
        "precio_yape_plin_efectivo": f"{precio.precio_bajo:.2f}",
        "precio_antes": f"{regular:.2f}" if regular > web else None,
        "regla_de_precio": precio.regla,
        "regalo_promo": precio.regalo,
        "promo_vigente": precio.promo,
        "disponibilidad": (p.get("stock_availability") or {}).get("text") or
                          ("Disponible" if p.get("is_in_stock") else "Agotado"),
        "hay_stock": bool(p.get("is_in_stock")),
        "link": p.get("permalink"),
        "categorias": cats,
        "resumen": _texto(p.get("short_description", "")),
    }


def buscar_productos(consulta: str, maximo: int = 6) -> list[dict]:
    r = _cliente.get("/wp-json/wc/store/v1/products",
                     params={"search": consulta, "per_page": maximo, "orderby": "popularity"})
    r.raise_for_status()
    return [_ficha(p) for p in r.json()]


def producto_por_id(producto_id: int) -> dict:
    r = _cliente.get(f"/wp-json/wc/store/v1/products/{producto_id}")
    r.raise_for_status()
    return _ficha(r.json())


def _solo_digitos(t: str) -> str:
    return re.sub(r"\D", "", t or "")[-9:]


def estado_pedido(numero: str, telefono_cliente: str) -> dict:
    """Devuelve el estado SOLO si el celular del chat coincide con el del pedido."""
    ck, cs = os.getenv("WC_CONSUMER_KEY"), os.getenv("WC_CONSUMER_SECRET")
    if not (ck and cs):
        return {"disponible": False, "mensaje": "Consulta de pedidos no activada: derivar a una persona."}
    num = re.sub(r"\D", "", numero)
    r = _cliente.get(f"/wp-json/wc/v3/orders/{num}", auth=(ck, cs))
    if r.status_code == 404:
        return {"disponible": True, "encontrado": False}
    r.raise_for_status()
    o = r.json()
    if _solo_digitos(o.get("billing", {}).get("phone", "")) != _solo_digitos(telefono_cliente):
        # No revelamos pedidos de otra persona.
        return {"disponible": True, "encontrado": False, "nota": "El celular no coincide con el del pedido."}
    estados = {"pending": "pendiente de pago", "processing": "confirmado, en preparación",
               "on-hold": "en espera de confirmación del pago", "completed": "entregado",
               "cancelled": "anulado", "refunded": "reembolsado", "failed": "pago fallido"}
    return {"disponible": True, "encontrado": True, "numero": o["id"],
            "estado": estados.get(o["status"], o["status"]), "total": o.get("total"),
            "fecha": o.get("date_created", "")[:10],
            "productos": [f'{i["quantity"]} x {i["name"]}' for i in o.get("line_items", [])]}
