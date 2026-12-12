"""Servidor web del asistente: recibe los webhooks de WhatsApp y muestra la bandeja de Milly.

Arranque:  uvicorn app.servidor:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import asyncio
import html
import logging
import os
import secrets
from datetime import datetime

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from . import bot, horario, whatsapp
from .db import Conversaciones

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("allju.servidor")

app = FastAPI(title="Asistente WhatsApp Allju")
convs = Conversaciones()
VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
PANEL_CLAVE = os.getenv("PANEL_CLAVE", "")
COMANDO_REACTIVAR = "#ia"  # Milly lo escribe en el chat desde la app para devolverle el chat al asistente
basic = HTTPBasic()
ESTADO_WEBHOOK = "sin intentar"


URL_PUBLICA = os.getenv("RENDER_EXTERNAL_URL", "")
# Plan gratis de Render: el servicio se duerme tras 15 min sin visitas. Se visita a sí mismo cada 10 min.
DESPIERTO_MIN = float(os.getenv("MANTENER_DESPIERTO_MIN", "10"))


async def _mantener_despierto():
    import httpx
    while True:
        await asyncio.sleep(DESPIERTO_MIN * 60)
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                await c.get(f"{URL_PUBLICA.rstrip('/')}/salud")
        except Exception as e:  # no debe tumbar el servidor
            log.warning("Auto-visita falló: %s", e)


@app.on_event("startup")
async def _arrancar():
    global ESTADO_WEBHOOK
    ESTADO_WEBHOOK = await asyncio.to_thread(whatsapp.registrar_webhook, URL_PUBLICA)
    if URL_PUBLICA and DESPIERTO_MIN > 0:
        asyncio.create_task(_mantener_despierto())


@app.get("/webhook")
def verificar(request: Request):
    q = request.query_params
    if q.get("hub.mode") == "subscribe" and VERIFY_TOKEN and q.get("hub.verify_token") == VERIFY_TOKEN:
        return Response(q.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403)


def _atender(tel: str, wamid: str, texto: str, id_proveedor: str | None = None) -> None:
    try:
        whatsapp.marcar_leido(wamid, id_proveedor)
        respuesta = bot.responder(tel, texto, convs)
        if respuesta:
            whatsapp.enviar_texto(tel, respuesta)
    except Exception:
        log.exception("Fallo al atender %s", tel)
        convs.derivar(tel, "pide_persona", "Error técnico del asistente; revisar el chat.")


@app.post("/webhook")
async def recibir(request: Request, tareas: BackgroundTasks):
    cuerpo = await request.body()
    if not whatsapp.firma_valida(cuerpo, request.headers.get("X-Hub-Signature-256"), request.query_params.get("s"),
                                 request.headers.get("YCloud-Signature")):
        raise HTTPException(401)
    for tipo, tel, wamid, texto, id_prov in whatsapp.leer_eventos(await request.json()):
        if not tel or not wamid or convs.ya_visto(wamid):
            continue
        if tipo == "eco_persona":
            if whatsapp.es_eco_de_la_ia(tel, texto):
                continue  # es la propia respuesta de la IA, no Milly
            if texto.strip().lower() == COMANDO_REACTIVAR:
                convs.reactivar(tel)
            else:
                convs.pausar(tel)  # Milly tomó el chat: la IA se calla
            continue
        tareas.add_task(_atender, tel, wamid, texto, id_prov)
    return {"ok": True}  # Meta exige respuesta 200 rápida


def _clave(cred: HTTPBasicCredentials = Depends(basic)):
    if not PANEL_CLAVE or not secrets.compare_digest(cred.password, PANEL_CLAVE):
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})


@app.get("/panel", response_class=HTMLResponse, dependencies=[Depends(_clave)])
def panel():
    filas = "".join(
        f"<tr><td>{datetime.fromtimestamp(d['creado'], horario.LIMA):%d/%m %H:%M}</td>"
        f"<td><a href='https://wa.me/{d['telefono']}'>+{d['telefono']}</a></td>"
        f"<td>{html.escape(d['motivo'])}</td><td>{html.escape(d['resumen'])}</td>"
        f"<td><form method='post' action='/panel/reactivar'><input type='hidden' name='tel' value='{d['telefono']}'>"
        f"<button>Devolver a la IA</button></form></td></tr>"
        for d in convs.pendientes())
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>
    <title>Allju · Chats para Milly</title>
    <style>body{{font-family:Montserrat,Arial,sans-serif;margin:16px;color:#1B2235}}
    h1{{color:#233A88;font-size:20px}}table{{border-collapse:collapse;width:100%}}
    td,th{{border-bottom:1px solid #CFD6EE;padding:8px;font-size:14px;text-align:left;vertical-align:top}}
    button{{background:#E8501F;color:#fff;border:0;border-radius:6px;padding:6px 10px}}</style>
    <h1>Chats que esperan a una persona</h1>
    <p>Responde desde la app WhatsApp Business como siempre. Al terminar, escribe <b>#ia</b> en el chat o usa el botón.</p>
    <table><tr><th>Hora</th><th>Cliente</th><th>Motivo</th><th>Resumen</th><th></th></tr>{filas or '<tr><td colspan=5>Sin pendientes</td></tr>'}</table>"""


@app.post("/panel/reactivar", dependencies=[Depends(_clave)])
def reactivar(tel: str = Form(...)):
    convs.reactivar(tel)
    return RedirectResponse("/panel", status_code=303)


@app.get("/salud")
def salud():
    return {"ok": True, "modo_prueba": whatsapp.MODO_PRUEBA, "modelo": bot.MODELO,
            "proveedor": whatsapp.PROVEEDOR, "webhook": ESTADO_WEBHOOK,
            "numeros_de_prueba": len(whatsapp.LISTA_BLANCA)}
