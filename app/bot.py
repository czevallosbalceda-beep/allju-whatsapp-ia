"""Cerebro del asistente: Claude + herramientas de Allju.

La IA conversa; los precios, el stock y los pedidos salen de herramientas en
código (precios.py, tienda.py). Así la IA no inventa precios.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import anthropic

from . import horario, tienda
from .db import Conversaciones
from .precios import cotizar

log = logging.getLogger("allju.bot")

MODELO = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")  # decisión de Carlo, 5-dic-2026
ESFUERZO = os.getenv("CLAUDE_EFFORT", "low")  # chat de atención: "low" suele bastar
SISTEMA = (Path(__file__).parent / "sistema.md").read_text(encoding="utf-8")
MAX_VUELTAS = 6  # tope de llamadas a herramientas por mensaje del cliente

cliente = anthropic.Anthropic()

HERRAMIENTAS = [
    {
        "name": "buscar_productos",
        "description": "Busca en el catálogo de allju.pe. Devuelve nombre, id, precio con Yape/Plin/efectivo, "
                       "precio con tarjeta o link, disponibilidad, promo y link. Úsala antes de dar cualquier precio.",
        "input_schema": {
            "type": "object",
            "properties": {"consulta": {"type": "string", "description": "Marca, producto o tipo, ej. 'ducca 15 kg', 'arena gato', 'antipulgas perro 20 kg'"}},
            "required": ["consulta"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "cotizar_pedido",
        "description": "Calcula el total de un pedido con las reglas de Allju según el medio de pago, "
                       "si tiene envío gratis y cuánto falta. Usa ids devueltos por buscar_productos.",
        "input_schema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"producto_id": {"type": "integer"}, "cantidad": {"type": "integer"}},
                    "required": ["producto_id", "cantidad"], "additionalProperties": False}},
                "medio_pago": {"type": "string", "enum": ["yape", "plin", "efectivo", "tarjeta", "link", "transferencia"]},
            },
            "required": ["items", "medio_pago"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "estado_pedido",
        "description": "Consulta el estado de un pedido de allju.pe por su número. Solo responde si el celular del chat es el del pedido.",
        "input_schema": {
            "type": "object",
            "properties": {"numero": {"type": "string"}},
            "required": ["numero"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "derivar_a_persona",
        "description": "Pasa la conversación a Milly (equipo de ventas). El asistente deja de responder en este chat hasta que el equipo lo reactive.",
        "input_schema": {
            "type": "object",
            "properties": {
                "motivo": {"type": "string", "enum": ["cerrar_venta", "pago", "reclamo", "consulta", "pide_persona"]},
                "resumen": {"type": "string", "description": "Lo que Milly necesita saber en 1-3 líneas: productos, cantidades, medio de pago, distrito, día, o el problema."},
            },
            "required": ["motivo", "resumen"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def _ejecutar(nombre: str, args: dict, telefono: str, convs: Conversaciones) -> str:
    try:
        if nombre == "buscar_productos":
            res = tienda.buscar_productos(args["consulta"])
            return json.dumps(res or {"resultado": "sin coincidencias"}, ensure_ascii=False)
        if nombre == "cotizar_pedido":
            items = []
            for it in args["items"]:
                p = tienda.producto_por_id(it["producto_id"])
                items.append({"nombre": p["nombre"], "precio_web": p["precio_tarjeta_o_link"],
                              "categorias": p["categorias"], "cantidad": it["cantidad"]})
            return json.dumps(cotizar(items, args["medio_pago"]), ensure_ascii=False)
        if nombre == "estado_pedido":
            return json.dumps(tienda.estado_pedido(args["numero"], telefono), ensure_ascii=False)
        if nombre == "derivar_a_persona":
            convs.derivar(telefono, args["motivo"], args["resumen"])
            return json.dumps({"ok": True, "en_horario": horario.en_horario()})
        return json.dumps({"error": f"herramienta desconocida {nombre}"})
    except Exception as e:  # la IA recibe el error y deriva o se disculpa
        log.exception("Error en herramienta %s", nombre)
        return json.dumps({"error": "No se pudo consultar ahora", "detalle": str(e)[:200]})


def responder(telefono: str, texto: str, convs: Conversaciones) -> str | None:
    """Recibe el mensaje del cliente y devuelve el texto a enviar (o None si no toca responder)."""
    if convs.en_manos_de_persona(telefono):
        return None
    mensajes = convs.historial(telefono)
    mensajes.append({"role": "user", "content": [
        {"type": "text", "text": f"[{horario.contexto()}]"},
        {"type": "text", "text": texto},
    ]})

    # Respaldo del servidor ante un rechazo por error: existe para Opus/Sonnet, no para Haiku.
    extra = {} if "haiku" in MODELO else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    respuesta = None
    for _ in range(MAX_VUELTAS):
        respuesta = cliente.beta.messages.create(
            model=MODELO,
            max_tokens=4000,
            system=[{"type": "text", "text": SISTEMA, "cache_control": {"type": "ephemeral"}}],
            tools=HERRAMIENTAS,
            messages=mensajes,
            output_config={"effort": ESFUERZO},
            cache_control={"type": "ephemeral"},  # cachea también el historial
            **extra,
        )
        mensajes.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in respuesta.content]})
        if respuesta.stop_reason != "tool_use":
            break
        resultados = [
            {"type": "tool_result", "tool_use_id": b.id, "content": _ejecutar(b.name, b.input, telefono, convs)}
            for b in respuesta.content if b.type == "tool_use"
        ]
        mensajes.append({"role": "user", "content": resultados})

    convs.guardar(telefono, mensajes)
    u = respuesta.usage
    log.info("tokens in=%s cache_read=%s out=%s", u.input_tokens, u.cache_read_input_tokens, u.output_tokens)

    if respuesta.stop_reason == "refusal" or respuesta.stop_reason == "tool_use":
        convs.derivar(telefono, "pide_persona", "El asistente no pudo resolver este mensaje.")
        return "Te paso con Milly, de nuestro equipo, para ayudarte mejor. Te escribe por aquí mismo 🙌"
    texto_final = "\n".join(b.text for b in respuesta.content if b.type == "text").strip()
    return texto_final or None
