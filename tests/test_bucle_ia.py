import os
os.environ.setdefault("ALLJU_DB", ":memory:")
"""Prueba el bucle IA + herramientas con un Claude simulado y el catálogo simulado (forma real de la Store API)."""
import os
os.environ.setdefault("ANTHROPIC_API_KEY", "prueba")
from types import SimpleNamespace as NS

import httpx

from app import bot, tienda
from app.db import Conversaciones

DUCCA = {"id": 1311, "name": "Ducca Super Premium Adulto 3 kg", "permalink": "https://allju.pe/ducca-adulto-super-premium/",
         "prices": {"price": "6000", "regular_price": "6000", "currency_minor_unit": 2}, "is_in_stock": True,
         "stock_availability": {"text": "A pedido, entrega en máximo 24 horas."},
         "categories": [{"name": "DUCCA"}, {"name": "PERROS"}], "short_description": "<p>Ducca</p>"}


def _tienda_falsa(monkeypatch):
    def handler(req):
        if req.url.path.endswith("/products"):
            return httpx.Response(200, json=[DUCCA])
        return httpx.Response(200, json=DUCCA)
    monkeypatch.setattr(tienda, "_cliente", httpx.Client(base_url="https://allju.pe", transport=httpx.MockTransport(handler)))


class Bloque(NS):
    def model_dump(self, exclude_none=True):
        return {k: v for k, v in vars(self).items() if v is not None}


def _resp(stop, *bloques):
    return NS(stop_reason=stop, content=list(bloques), usage=NS(input_tokens=1, cache_read_input_tokens=0, output_tokens=1))


def test_busca_cotiza_y_deriva(monkeypatch):
    _tienda_falsa(monkeypatch)
    guion = iter([
        _resp("tool_use", Bloque(type="tool_use", id="t1", name="buscar_productos", input={"consulta": "ducca"})),
        _resp("tool_use", Bloque(type="tool_use", id="t2", name="cotizar_pedido",
                                 input={"items": [{"producto_id": 1311, "cantidad": 2}], "medio_pago": "yape"})),
        _resp("tool_use", Bloque(type="tool_use", id="t3", name="derivar_a_persona",
                                 input={"motivo": "cerrar_venta", "resumen": "2 Ducca Adulto 3 kg, Yape, Surco"})),
        _resp("end_turn", Bloque(type="text", text="Listo, Milly te confirma por aquí 🙌")),
    ])
    vistos = []

    def crear(**kw):
        vistos.append(kw["messages"][-1])
        return next(guion)
    monkeypatch.setattr(bot.cliente.beta.messages, "create", crear)
    convs = Conversaciones(":memory:")
    assert bot.responder("51900000001", "quiero 2 ducca 3kg yape", convs) == "Listo, Milly te confirma por aquí 🙌"
    resultado_cotiza = vistos[2]["content"][0]["content"]
    assert ("120.00" in resultado_cotiza) or ("115.20" in resultado_cotiza)  # 1-7 dic: precio web; luego 4%
    assert convs.en_manos_de_persona("51900000001")
    assert bot.responder("51900000001", "hola?", convs) is None  # ya no responde: lo tiene Milly
