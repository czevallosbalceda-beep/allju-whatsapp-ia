"""Simulador: conversa con el asistente en la terminal, sin WhatsApp.

    python simular.py               # chat interactivo
    python simular.py pruebas.txt   # un mensaje por línea; "---" empieza otro cliente

Necesita ANTHROPIC_API_KEY (o `ant auth login`) y acceso a allju.pe.
No envía nada a nadie.
"""
import os
import sys

os.environ.setdefault("ALLJU_DB", ":memory:")
from app import bot  # noqa: E402
from app.db import Conversaciones  # noqa: E402

convs = Conversaciones(":memory:")
n = 1


def tel() -> str:
    return f"5190000000{n}"


def turno(texto: str) -> None:
    print(f"\n👤 {texto}")
    r = bot.responder(tel(), texto, convs)
    print(f"🤖 {r if r else '(la IA no responde: chat en manos de Milly)'}")
    for d in convs.pendientes():
        if d["telefono"] == tel():
            print(f"   ↪ DERIVADO a Milly · {d['motivo']}: {d['resumen']}")


if len(sys.argv) > 1:
    for linea in open(sys.argv[1], encoding="utf-8"):
        linea = linea.strip()
        if linea == "---":
            n += 1
        elif linea:
            turno(linea)
else:
    print("Escribe como cliente. 'nuevo' = otro cliente, 'salir' = terminar.")
    while (t := input("\n> ").strip()) != "salir":
        if t == "nuevo":
            n += 1
        elif t:
            turno(t)
