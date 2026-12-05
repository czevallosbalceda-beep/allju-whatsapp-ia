"""Horario de atención y promesa de entrega (hora de Lima).

Reglas (Respuestas guardadas v5.1):
- Atención lunes a sábado, 8:00 a 20:00.
- "Hoy" solo si pide antes de las 12 del mediodía, de lunes a sábado, y hay stock.
- Pedidos del domingo o feriado se entregan el siguiente día hábil.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
# Feriados nacionales de Perú (completar cada año).
FERIADOS = {"2026-12-08", "2026-12-09", "2026-12-25", "2027-01-01"}


def ahora() -> datetime:
    return datetime.now(LIMA)


def es_habil(d: date) -> bool:
    return d.weekday() < 6 and d.isoformat() not in FERIADOS


def siguiente_habil(d: date) -> date:
    d = d + timedelta(days=1)
    while not es_habil(d):
        d += timedelta(days=1)
    return d


def en_horario(t: datetime | None = None) -> bool:
    t = t or ahora()
    return es_habil(t.date()) and 8 <= t.hour < 20


def contexto(t: datetime | None = None) -> str:
    """Línea de contexto que el bot recibe en cada mensaje."""
    t = t or ahora()
    hoy_habil = es_habil(t.date())
    entrega_hoy = hoy_habil and t.hour < 12
    dia_entrega = t.date() if entrega_hoy else siguiente_habil(t.date())
    return (
        f"Ahora: {DIAS[t.weekday()]} {t:%d/%m/%Y %H:%M} (Lima). "
        f"{'Dentro' if en_horario(t) else 'Fuera'} del horario de atención (lun-sáb 8:00-20:00). "
        f"Si confirma ahora, entrega regular: "
        f"{'HOY' if entrega_hoy else DIAS[dia_entrega.weekday()] + ' ' + dia_entrega.strftime('%d/%m')}"
        f" (solo productos con stock; 'a pedido' tarda 24-72 h)."
    )
