import os
os.environ["ALLJU_DB"] = ":memory:"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "tok"
os.environ.setdefault("ANTHROPIC_API_KEY", "prueba")

from fastapi.testclient import TestClient

from app import servidor

cli = TestClient(servidor.app)


def _msg(texto, wamid="w1", tel="51999888777"):
    return {"entry": [{"changes": [{"field": "messages", "value": {"messages": [
        {"from": tel, "id": wamid, "type": "text", "text": {"body": texto}}]}}]}]}


def test_verificacion():
    r = cli.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "tok", "hub.challenge": "123"})
    assert r.text == "123"
    assert cli.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403


def test_responde_y_no_duplica(monkeypatch):
    enviados = []
    monkeypatch.setattr(servidor.bot, "responder", lambda tel, txt, convs: f"eco: {txt}")
    monkeypatch.setattr(servidor.whatsapp, "enviar_texto", lambda tel, txt: enviados.append((tel, txt)))
    cli.post("/webhook", json=_msg("hola", "wa-1"))
    cli.post("/webhook", json=_msg("hola", "wa-1"))  # reintento de Meta
    assert enviados == [("51999888777", "eco: hola")]


def test_milly_toma_el_chat_y_lo_devuelve():
    tel = "51911111111"
    eco = lambda txt, w: {"entry": [{"changes": [{"field": "smb_message_echoes", "value": {"message_echoes": [
        {"to": tel, "id": w, "text": {"body": txt}}]}}]}]}
    cli.post("/webhook", json=eco("Hola, soy Milly", "e1"))
    assert servidor.convs.en_manos_de_persona(tel)
    cli.post("/webhook", json=eco("#ia", "e2"))
    assert not servidor.convs.en_manos_de_persona(tel)


def test_360dialog_exige_secreto_en_url(monkeypatch):
    monkeypatch.setattr(servidor.whatsapp, "PROVEEDOR", "360dialog")
    monkeypatch.setattr(servidor.whatsapp, "WEBHOOK_SECRETO", "abc123")
    assert cli.post("/webhook", json=_msg("hola", "wa-9")).status_code == 401
    assert cli.post("/webhook?s=mal", json=_msg("hola", "wa-9")).status_code == 401
    monkeypatch.setattr(servidor.bot, "responder", lambda *a: None)
    assert cli.post("/webhook?s=abc123", json=_msg("hola", "wa-9")).status_code == 200


def test_registro_webhook_360dialog(monkeypatch):
    w = servidor.whatsapp
    monkeypatch.setattr(w, "PROVEEDOR", "360dialog")
    monkeypatch.setattr(w, "TOKEN", "")
    monkeypatch.setattr(w, "WEBHOOK_SECRETO", "abc")
    assert "WHATSAPP_TOKEN" in w.registrar_webhook_360dialog("https://x.onrender.com")
    llamadas = []
    monkeypatch.setattr(w, "TOKEN", "k")
    monkeypatch.setattr(w.httpx, "post", lambda url, **kw: llamadas.append((url, kw)) or type("R", (), {"status_code": 200, "text": ""})())
    assert w.registrar_webhook_360dialog("https://x.onrender.com/") == "registrado"
    assert llamadas[0][1]["json"] == {"url": "https://x.onrender.com/webhook?s=abc"}
    assert llamadas[0][1]["headers"] == {"D360-API-KEY": "k"}


def _yc_entrante(texto, wamid, tel="+51999000111"):
    return {"id": "evt", "type": "whatsapp.inbound_message.received", "apiVersion": "v2",
            "whatsappInboundMessage": {"id": "yc-" + wamid, "wamid": wamid, "wabaId": "1", "from": tel,
                                       "to": "+51951156203", "type": "text", "text": {"body": texto}}}


def test_ycloud_mensaje_entrante(monkeypatch):
    monkeypatch.setattr(servidor.whatsapp, "PROVEEDOR", "ycloud")
    monkeypatch.setattr(servidor.whatsapp, "WEBHOOK_SECRETO", "abc")
    enviados = []
    monkeypatch.setattr(servidor.bot, "responder", lambda tel, txt, convs: f"eco: {txt}")
    monkeypatch.setattr(servidor.whatsapp, "enviar_texto", lambda tel, txt: enviados.append((tel, txt)))
    assert cli.post("/webhook", json=_yc_entrante("hola", "wamid.Y1")).status_code == 401
    assert cli.post("/webhook?s=abc", json=_yc_entrante("hola", "wamid.Y1")).status_code == 200
    cli.post("/webhook?s=abc", json=_yc_entrante("hola", "wamid.Y1"))  # reintento
    assert enviados == [("51999000111", "eco: hola")]


def test_ycloud_firma(monkeypatch):
    import hashlib, hmac
    w = servidor.whatsapp
    monkeypatch.setattr(w, "PROVEEDOR", "ycloud")
    monkeypatch.setattr(w, "WEBHOOK_SECRETO", "abc")
    monkeypatch.setattr(w, "YCLOUD_FIRMA", "whsec_x")
    cuerpo = b'{"type":"x"}'
    s = hmac.new(b"whsec_x", b"1700000000." + cuerpo, hashlib.sha256).hexdigest()
    assert w.firma_valida(cuerpo, None, "abc", f"t=1700000000,s={s}")
    assert not w.firma_valida(cuerpo, None, "abc", "t=1700000000,s=malo")
    assert not w.firma_valida(cuerpo, None, "abc", None)


def test_ycloud_milly_pausa_pero_no_la_ia(monkeypatch):
    w = servidor.whatsapp
    monkeypatch.setattr(w, "PROVEEDOR", "ycloud")
    monkeypatch.setattr(w, "WEBHOOK_SECRETO", "abc")
    tel = "51922222222"
    eco = lambda txt, i: {"id": i, "type": "whatsapp.smb.message.echoes", "whatsappMessage": {
        "id": i, "wamid": "wamid." + i, "from": "+51951156203", "to": "+" + tel, "type": "text", "text": {"body": txt}}}
    monkeypatch.setattr(w, "_ENVIADOS_IA", {tel: ["Hola, soy el asistente"]})
    cli.post("/webhook?s=abc", json=eco("Hola, soy el asistente", "e10"))
    assert not servidor.convs.en_manos_de_persona(tel)
    cli.post("/webhook?s=abc", json=eco("Hola, te escribe Milly", "e11"))
    assert servidor.convs.en_manos_de_persona(tel)
    cli.post("/webhook?s=abc", json=eco("#ia", "e12"))
    assert not servidor.convs.en_manos_de_persona(tel)


def test_ycloud_envio_y_registro(monkeypatch):
    w = servidor.whatsapp
    monkeypatch.setattr(w, "PROVEEDOR", "ycloud")
    monkeypatch.setattr(w, "TOKEN", "k")
    monkeypatch.setattr(w, "WEBHOOK_SECRETO", "abc")
    monkeypatch.setattr(w, "MODO_PRUEBA", False)
    R = lambda code, data=None: type("R", (), {"status_code": code, "text": "", "json": lambda self: data or {}})()
    posts = []
    monkeypatch.setattr(w.httpx, "post", lambda url, **kw: posts.append((url, kw)) or R(200))
    w.enviar_texto("51999000111", "hola")
    assert posts[0][0].endswith("/whatsapp/messages/sendDirectly")
    assert posts[0][1]["json"] == {"from": "+51951156203", "to": "+51999000111", "type": "text",
                                   "text": {"body": "hola", "preview_url": True}}
    assert posts[0][1]["headers"] == {"X-API-Key": "k"}
    # registro: si ya existe no crea otro
    monkeypatch.setattr(w.httpx, "get", lambda url, **kw: R(200, {"items": [{"url": "https://x.onrender.com/webhook?s=abc"}]}))
    posts.clear()
    assert w.registrar_webhook("https://x.onrender.com/") == "registrado"
    assert posts == []
    monkeypatch.setattr(w.httpx, "get", lambda url, **kw: R(200, {"items": []}))
    assert w.registrar_webhook("https://x.onrender.com") == "registrado"
    assert posts[0][1]["json"]["url"] == "https://x.onrender.com/webhook?s=abc"
