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
