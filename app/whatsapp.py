"""Conexión con la WhatsApp Business Platform (Cloud API de Meta).

Envío de mensajes de texto dentro de la ventana de 24 h (gratis) y validación
de la firma de los webhooks. MODO_PRUEBA=1 (por defecto) no envía nada a
WhatsApp: solo lo escribe en el registro.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os

import httpx

log = logging.getLogger("allju.whatsapp")

# Proveedor: "ycloud" (plan gratis, coexistencia con la app de Milly), "360dialog" (pago) o "meta" (Cloud API directa).
PROVEEDOR = os.getenv("WHATSAPP_PROVEEDOR", "ycloud")
GRAPH = "https://graph.facebook.com/v23.0"
D360 = "https://waba-v2.360dialog.io"
YCLOUD = "https://api.ycloud.com/v2"
TOKEN = os.getenv("WHATSAPP_TOKEN", "")          # meta: token de sistema · 360dialog: D360-API-KEY · ycloud: X-API-Key
NUMERO_ALLJU = os.getenv("WHATSAPP_NUMERO", "+51951156203")  # ycloud: número que envía (E.164)
YCLOUD_FIRMA = os.getenv("YCLOUD_FIRMA_SECRETO", "")  # opcional: secreto whsec_ del endpoint en YCloud
PHONE_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
MODO_PRUEBA = os.getenv("MODO_PRUEBA", "1") == "1"
# En modo prueba, solo estos números reciben respuestas reales (ej. el celular de Carlo).
LISTA_BLANCA = {n.strip() for n in os.getenv("NUMEROS_DE_PRUEBA", "").split(",") if n.strip()}


WEBHOOK_SECRETO = os.getenv("WEBHOOK_SECRETO", "")


def _firma_ycloud(cuerpo: bytes, cabecera: str | None) -> bool:
    """YCloud-Signature: t={unix},s={HMAC-SHA256(secreto, "{t}.{cuerpo}")}."""
    partes = dict(p.split("=", 1) for p in (cabecera or "").split(",") if "=" in p)
    t, s = partes.get("t", ""), partes.get("s", "")
    if not (t and s):
        return False
    mac = hmac.new(YCLOUD_FIRMA.encode(), f"{t}.".encode() + cuerpo, hashlib.sha256)
    return hmac.compare_digest(mac.hexdigest(), s) or hmac.compare_digest(base64.b64encode(mac.digest()).decode(), s)


def firma_valida(cuerpo: bytes, firma: str | None, secreto_url: str | None = None,
                 firma_ycloud: str | None = None) -> bool:
    if PROVEEDOR == "ycloud":
        # El webhook se registra con ?s=<secreto> en la URL; si además hay secreto whsec_, se exige la firma.
        if not WEBHOOK_SECRETO:
            return MODO_PRUEBA
        if not hmac.compare_digest(WEBHOOK_SECRETO, secreto_url or ""):
            return False
        return _firma_ycloud(cuerpo, firma_ycloud) if YCLOUD_FIRMA else True
    if PROVEEDOR == "360dialog":
        # 360dialog no firma con el secreto de Meta: el webhook lleva ?s=<secreto> en su URL.
        if not WEBHOOK_SECRETO:
            return MODO_PRUEBA
        return hmac.compare_digest(WEBHOOK_SECRETO, secreto_url or "")
    if not APP_SECRET:
        return MODO_PRUEBA  # sin secreto solo se acepta en pruebas locales
    esperada = "sha256=" + hmac.new(APP_SECRET.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada, firma or "")


# Últimos textos que envió la IA por chat: YCloud puede devolverlos como "eco" y no deben pausar el chat.
_ENVIADOS_IA: dict[str, list[str]] = {}


def es_eco_de_la_ia(telefono: str, texto: str) -> bool:
    return texto.strip() in _ENVIADOS_IA.get(telefono, [])


def _post_mensaje(cuerpo: dict, timeout: float = 20) -> httpx.Response:
    if PROVEEDOR == "ycloud":
        return httpx.post(f"{YCLOUD}/whatsapp/messages/sendDirectly", timeout=timeout,
                          headers={"X-API-Key": TOKEN}, json=cuerpo)
    if PROVEEDOR == "360dialog":
        return httpx.post(f"{D360}/messages", timeout=timeout, headers={"D360-API-KEY": TOKEN}, json=cuerpo)
    return httpx.post(f"{GRAPH}/{PHONE_ID}/messages", timeout=timeout,
                      headers={"Authorization": f"Bearer {TOKEN}"}, json=cuerpo)


def enviar_texto(telefono: str, texto: str) -> None:
    if MODO_PRUEBA and telefono not in LISTA_BLANCA:
        log.info("[MODO PRUEBA] no se envía a %s: %s", telefono, texto)
        return
    texto = texto[:4000]
    _ENVIADOS_IA.setdefault(telefono, []).append(texto.strip())
    del _ENVIADOS_IA[telefono][:-5]
    if PROVEEDOR == "ycloud":
        cuerpo = {"from": NUMERO_ALLJU, "to": "+" + telefono.lstrip("+"), "type": "text",
                  "text": {"body": texto, "preview_url": True}}
    else:
        cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": telefono,
                  "type": "text", "text": {"body": texto, "preview_url": True}}
    r = _post_mensaje(cuerpo)
    if r.status_code >= 400:
        log.error("Error al enviar a %s: %s %s", telefono, r.status_code, r.text[:300])


def marcar_leido(wamid: str, id_proveedor: str | None = None) -> None:
    if MODO_PRUEBA:
        return
    if PROVEEDOR == "ycloud":
        if id_proveedor:
            httpx.post(f"{YCLOUD}/whatsapp/inboundMessages/{id_proveedor}/markAsRead", timeout=10,
                       headers={"X-API-Key": TOKEN})
        return
    _post_mensaje({"messaging_product": "whatsapp", "status": "read", "message_id": wamid}, timeout=10)


def leer_eventos(payload: dict):
    """Extrae del webhook: mensajes de clientes y ecos de lo que Milly envía desde la app.

    Rinde tuplas (tipo, telefono, wamid, texto, id_proveedor). tipo: "cliente" | "eco_persona".
    """
    if "type" in payload and "entry" not in payload:
        yield from _leer_ycloud(payload)
        return
    for entrada in payload.get("entry", []):
        for cambio in entrada.get("changes", []):
            valor = cambio.get("value", {})
            campo = cambio.get("field")
            if campo == "messages":
                for m in valor.get("messages", []):
                    yield "cliente", m["from"], m["id"], _texto_de(m), None
            elif campo == "smb_message_echoes":
                # Coexistencia: Milly respondió desde la app WhatsApp Business.
                for m in valor.get("message_echoes", []):
                    yield "eco_persona", m.get("to"), m.get("id"), (m.get("text") or {}).get("body", ""), None


def _texto_de(m: dict) -> str:
    """Convierte un mensaje entrante (formato Meta, que YCloud también usa) en texto para la IA."""
    tipo = m.get("type")
    if tipo == "text":
        return (m.get("text") or {}).get("body", "")
    if tipo == "button":
        return (m.get("button") or {}).get("text", "")
    if tipo == "interactive":
        i = m.get("interactive") or {}
        return (i.get("button_reply") or i.get("list_reply") or {}).get("title", "")
    if tipo in ("image", "document"):
        cap = (m.get(tipo) or {}).get("caption", "")
        return (f"[El cliente envió una {'imagen' if tipo == 'image' else 'archivo'}"
                f" (puede ser un comprobante de pago, una receta o una foto del producto). {cap}]")
    if tipo == "audio":
        return "[El cliente envió un audio. No puedes escucharlo: pídele que lo escriba o deriva si insiste.]"
    if tipo == "location":
        loc = m.get("location") or {}
        return f"[Ubicación enviada: {loc.get('address') or ''} {loc.get('latitude')},{loc.get('longitude')}]"
    return f"[Mensaje de tipo {tipo}]"


ECOS_YCLOUD = {"whatsapp.smb.message.echoes", "whatsapp.smb.message.created", "whatsapp.echo_message.created"}


def _solo_digitos(tel: str | None) -> str:
    return "".join(c for c in (tel or "") if c.isdigit())


def _leer_ycloud(evento: dict):
    tipo = evento.get("type", "")
    if tipo == "whatsapp.inbound_message.received":
        m = evento.get("whatsappInboundMessage") or {}
        wamid = m.get("wamid") or m.get("id")
        # el id interno de YCloud se usa para marcar como leído
        yield "cliente", _solo_digitos(m.get("from")), wamid, _texto_de(m), m.get("id")
    elif tipo in ECOS_YCLOUD:
        m = evento.get("whatsappMessage") or evento.get("whatsappEchoMessage") or {}
        yield "eco_persona", _solo_digitos(m.get("to")), m.get("wamid") or m.get("id") or evento.get("id"), \
            (m.get("text") or {}).get("body", ""), None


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


EVENTOS_YCLOUD = ["whatsapp.inbound_message.received", "whatsapp.smb.message.echoes",
                  "whatsapp.smb.message.created", "whatsapp.echo_message.created"]


def registrar_webhook_ycloud(url_publica: str) -> str:
    """Crea en YCloud el endpoint del webhook (con el secreto en la URL) si aún no existe.

    Se llama al arrancar el servidor. Devuelve un texto de estado (sin secretos) para /salud.
    """
    if not (TOKEN and WEBHOOK_SECRETO and url_publica):
        faltan = [n for n, v in (("WHATSAPP_TOKEN", TOKEN), ("WEBHOOK_SECRETO", WEBHOOK_SECRETO),
                                 ("RENDER_EXTERNAL_URL", url_publica)) if not v]
        return "pendiente: falta " + ", ".join(faltan)
    url = f"{url_publica.rstrip('/')}/webhook?s={WEBHOOK_SECRETO}"
    cab = {"X-API-Key": TOKEN}
    try:
        r = httpx.get(f"{YCLOUD}/webhookEndpoints", timeout=20, headers=cab, params={"limit": 100})
        if r.status_code < 400 and any(e.get("url") == url for e in r.json().get("items", [])):
            return "registrado"
        r = None
        for eventos in (EVENTOS_YCLOUD, EVENTOS_YCLOUD[:1] + EVENTOS_YCLOUD[-1:], EVENTOS_YCLOUD[:1]):
            r = httpx.post(f"{YCLOUD}/webhookEndpoints", timeout=20, headers=cab,
                           json={"url": url, "enabledEvents": eventos, "description": "Asistente IA Allju"})
            if r.status_code < 400:
                log.info("Webhook registrado en YCloud con eventos %s", eventos)
                return "registrado" if len(eventos) > 1 else "registrado sin ecos de la app (revisar)"
    except httpx.HTTPError as e:
        log.error("No se pudo registrar el webhook en YCloud: %s", e)
        return "error de conexión con YCloud"
    log.error("YCloud rechazó el webhook: %s %s", r.status_code, r.text[:300])
    return f"error {r.status_code} de YCloud"


def registrar_webhook(url_publica: str) -> str:
    if PROVEEDOR == "ycloud":
        return registrar_webhook_ycloud(url_publica)
    return registrar_webhook_360dialog(url_publica)
