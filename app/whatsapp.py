"""Conexión con la WhatsApp Business Platform (Cloud API de Meta).

Envío de mensajes de texto dentro de la ventana de 24 h (gratis) y validación
de la firma de los webhooks. MODO_PRUEBA=1 (por defecto) no envía nada a
WhatsApp: solo lo escribe en el registro.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os

import httpx

log = logging.getLogger("allju.whatsapp")

# Proveedor: "360dialog" (coexistencia con la app de Milly) o "meta" (Cloud API directa).
PROVEEDOR = os.getenv("WHATSAPP_PROVEEDOR", "360dialog")
GRAPH = "https://graph.facebook.com/v23.0"
D360 = "https://waba-v2.360dialog.io"
TOKEN = os.getenv("WHATSAPP_TOKEN", "")          # meta: token de sistema · 360dialog: API key (D360-API-KEY)
PHONE_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
MODO_PRUEBA = os.getenv("MODO_PRUEBA", "1") == "1"
# En modo prueba, solo estos números reciben respuestas reales (ej. el celular de Carlo).
LISTA_BLANCA = {n.strip() for n in os.getenv("NUMEROS_DE_PRUEBA", "").split(",") if n.strip()}


WEBHOOK_SECRETO = os.getenv("WEBHOOK_SECRETO", "")


def firma_valida(cuerpo: bytes, firma: str | None, secreto_url: str | None = None) -> bool:
    if PROVEEDOR == "360dialog":
        # 360dialog no firma con el secreto de Meta: el webhook lleva ?s=<secreto> en su URL.
        if not WEBHOOK_SECRETO:
            return MODO_PRUEBA
        return hmac.compare_digest(WEBHOOK_SECRETO, secreto_url or "")
    if not APP_SECRET:
        return MODO_PRUEBA  # sin secreto solo se acepta en pruebas locales
    esperada = "sha256=" + hmac.new(APP_SECRET.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma or "")


def _post_mensaje(cuerpo: dict, timeout: float = 20) -> httpx.Response:
    if PROVEEDOR == "360dialog":
        return httpx.post(f"{D360}/messages", timeout=timeout, headers={"D360-API-KEY": TOKEN}, json=cuerpo)
    return httpx.post(f"{GRAPH}/{PHONE_ID}/messages", timeout=timeout,
                      headers={"Authorization": f"Bearer {TOKEN}"}, json=cuerpo)


def enviar_texto(telefono: str, texto: str) -> None:
    if MODO_PRUEBA and telefono not in LISTA_BLANCA:
        log.info("[MODO PRUEBA] no se envía a %s: %s", telefono, texto)
        return
    r = _post_mensaje({"messaging_product": "whatsapp", "recipient_type": "individual", "to": telefono,
                       "type": "text", "text": {"body": texto[:4000], "preview_url": True}})
    if r.status_code >= 400:
        log.error("Error al enviar a %s: %s %s", telefono, r.status_code, r.text[:300])


def marcar_leido(wamid: str) -> None:
    if MODO_PRUEBA:
        return
    _post_mensaje({"messaging_product": "whatsapp", "status": "read", "message_id": wamid}, timeout=10)


def leer_eventos(payload: dict):
    """Extrae del webhook: mensajes de clientes y ecos de lo que Milly envía desde la app.

    Rinde tuplas (tipo, telefono, wamid, texto). tipo: "cliente" | "eco_persona".
    """
    for entrada in payload.get("entry", []):
        for cambio in entrada.get("changes", []):
            valor = cambio.get("value", {})
            campo = cambio.get("field")
            if campo == "messages":
                for m in valor.get("messages", []):
                    tipo = m.get("type")
                    if tipo == "text":
                        texto = m["text"]["body"]
                    elif tipo == "button":
                        texto = m["button"].get("text", "")
                    elif tipo == "interactive":
                        i = m["interactive"]
                        texto = (i.get("button_reply") or i.get("list_reply") or {}).get("title", "")
                    elif tipo in ("image", "document"):
                        cap = (m.get(tipo) or {}).get("caption", "")
                        texto = f"[El cliente envió una {'imagen' if tipo == 'image' else 'archivo'}"\
                                f" (puede ser un comprobante de pago, una receta o una foto del producto). {cap}]"
                    elif tipo == "audio":
                        texto = "[El cliente envió un audio. No puedes escucharlo: pídele que lo escriba o deriva si insiste.]"
                    elif tipo == "location":
                        loc = m["location"]
                        texto = f"[Ubicación enviada: {loc.get('address') or ''} {loc.get('latitude')},{loc.get('longitude')}]"
                    else:
                        texto = f"[Mensaje de tipo {tipo}]"
                    yield "cliente", m["from"], m["id"], texto
            elif campo == "smb_message_echoes":
                # Coexistencia: Milly respondió desde la app WhatsApp Business.
                for m in valor.get("message_echoes", []):
                    yield "eco_persona", m.get("to"), m.get("id"), (m.get("text") or {}).get("body", "")


def registrar_webhook_360dialog(url_publica: str) -> str:
    """Registra en 360dialog la URL del webhook con el secreto, sin que nadie tenga que copiarlo a mano.

    Se llama al arrancar el servidor. Devuelve un texto de estado (sin secretos) para /salud.
    """
    if PROVEEDOR != "360dialog":
        return "no aplica (proveedor meta)"
    if not (TOKEN and WEBHOOK_SECRETO and url_publica):
        faltan = [n for n, v in (("WHATSAPP_TOKEN", TOKEN), ("WEBHOOK_SECRETO", WEBHOOK_SECRETO),
                                 ("RENDER_EXTERNAL_URL", url_publica)) if not v]
        return "pendiente: falta " + ", ".join(faltan)
    url = f"{url_publica.rstrip('/')}/webhook?s={WEBHOOK_SECRETO}"
    try:
        r = httpx.post(f"{D360}/v1/configs/webhook", timeout=20, headers={"D360-API-KEY": TOKEN}, json={"url": url})
    except httpx.HTTPError as e:
        log.error("No se pudo registrar el webhook en 360dialog: %s", e)
        return "error de conexión con 360dialog"
    if r.status_code >= 400:
        log.error("360dialog rechazó el webhook: %s %s", r.status_code, r.text[:300])
        return f"error {r.status_code} de 360dialog"
    log.info("Webhook registrado en 360dialog")
    return "registrado"
