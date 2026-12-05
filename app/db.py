"""Memoria de conversaciones y bandeja de derivaciones (SQLite, un solo archivo)."""
from __future__ import annotations

import json
import os
import sqlite3
import time

PAUSA_HUMANO_HORAS = float(os.getenv("PAUSA_HUMANO_HORAS", "12"))
MEMORIA_HORAS = 24        # una conversación "nueva" empieza tras 24 h sin mensajes
MAX_MENSAJES = 40


class Conversaciones:
    def __init__(self, ruta: str | None = None):
        ruta = ruta or os.getenv("ALLJU_DB", "allju_bot.sqlite3")
        self.db = sqlite3.connect(ruta, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                telefono TEXT PRIMARY KEY, mensajes TEXT, actualizado REAL,
                humano_hasta REAL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS derivaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT, telefono TEXT, motivo TEXT,
                resumen TEXT, creado REAL, atendido INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS vistos (wamid TEXT PRIMARY KEY, creado REAL);
        """)

    # --- historial ---------------------------------------------------------
    def historial(self, tel: str) -> list[dict]:
        fila = self.db.execute("SELECT mensajes, actualizado FROM chats WHERE telefono=?", (tel,)).fetchone()
        if not fila or time.time() - fila[1] > MEMORIA_HORAS * 3600:
            return []
        mensajes = json.loads(fila[0])
        if len(mensajes) > MAX_MENSAJES:
            mensajes = mensajes[-MAX_MENSAJES:]
            # El historial debe empezar con un mensaje del cliente (no con un resultado de herramienta).
            while mensajes and not (mensajes[0]["role"] == "user" and
                                    any(c.get("type") == "text" for c in mensajes[0]["content"])):
                mensajes.pop(0)
        return mensajes

    def guardar(self, tel: str, mensajes: list[dict]) -> None:
        self.db.execute(
            "INSERT INTO chats(telefono, mensajes, actualizado) VALUES(?,?,?) "
            "ON CONFLICT(telefono) DO UPDATE SET mensajes=excluded.mensajes, actualizado=excluded.actualizado",
            (tel, json.dumps(mensajes, ensure_ascii=False), time.time()))
        self.db.commit()

    # --- traspaso a persona -------------------------------------------------
    def derivar(self, tel: str, motivo: str, resumen: str) -> None:
        self.pausar(tel)
        self.db.execute("INSERT INTO derivaciones(telefono, motivo, resumen, creado) VALUES(?,?,?,?)",
                        (tel, motivo, resumen, time.time()))
        self.db.commit()

    def pausar(self, tel: str, horas: float = PAUSA_HUMANO_HORAS) -> None:
        """La IA se calla en este chat (Milly escribió desde la app o hubo derivación)."""
        hasta = time.time() + horas * 3600
        self.db.execute(
            "INSERT INTO chats(telefono, mensajes, actualizado, humano_hasta) VALUES(?, '[]', ?, ?) "
            "ON CONFLICT(telefono) DO UPDATE SET humano_hasta=excluded.humano_hasta",
            (tel, time.time(), hasta))
        self.db.commit()

    def reactivar(self, tel: str) -> None:
        self.db.execute("UPDATE chats SET humano_hasta=0 WHERE telefono=?", (tel,))
        self.db.execute("UPDATE derivaciones SET atendido=1 WHERE telefono=?", (tel,))
        self.db.commit()

    def en_manos_de_persona(self, tel: str) -> bool:
        fila = self.db.execute("SELECT humano_hasta FROM chats WHERE telefono=?", (tel,)).fetchone()
        return bool(fila and fila[0] > time.time())

    def pendientes(self) -> list[dict]:
        filas = self.db.execute(
            "SELECT id, telefono, motivo, resumen, creado FROM derivaciones WHERE atendido=0 ORDER BY creado").fetchall()
        return [dict(zip(["id", "telefono", "motivo", "resumen", "creado"], f)) for f in filas]

    # --- evitar responder dos veces el mismo mensaje (Meta reintenta webhooks) ---
    def ya_visto(self, wamid: str) -> bool:
        try:
            self.db.execute("INSERT INTO vistos VALUES(?,?)", (wamid, time.time()))
            self.db.commit()
            return False
        except sqlite3.IntegrityError:
            return True
