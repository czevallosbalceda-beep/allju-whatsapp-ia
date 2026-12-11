from datetime import date, datetime
from decimal import Decimal

from app import horario
from app.horario import LIMA
from app.precios import cotizar, precio_producto

DIC10 = date(2026, 12, 10)  # fuera de la promo Ducca


def test_ducca_4_por_ciento_fuera_de_promo():
    p = precio_producto("Ducca Super Premium Mantenimiento 15 kg", Decimal("160"), hoy=DIC10)
    assert p.precio_bajo == Decimal("153.6") and p.precio_web == 160


def test_sin_promos_propias_sin_hoja():
    # Las promos solo vienen de la hoja «Promociones vigentes»; sin hoja, rigen las reglas base.
    p = precio_producto("Ducca Super Premium Adulto 3 kg", Decimal("60"), hoy=date(2026, 12, 5))
    assert p.precio_bajo == Decimal("57.6") and p.promo is None


def test_canbo_y_trovet_redondeo():
    assert precio_producto("Canbo Senior 15 kg", Decimal("232"), hoy=DIC10).precio_bajo == Decimal("222.7")
    assert precio_producto("Trovet Plus Hipoalergénico Salmón 3 kg", Decimal("125.80"), hoy=DIC10).precio_bajo == Decimal("120.8")


def test_hills_y_brit_sin_descuento():
    assert not precio_producto("Hill's Science Diet Adult 7+ Small & Mini 2 kg", Decimal("101.6")).dos_precios
    assert not precio_producto("Brit Care Mini Adult 2 kg", Decimal("88.5")).dos_precios


def test_precios_especiales():
    p = precio_producto("Mio Cane Premium Adulto 15 kg", Decimal("167"))
    assert (p.precio_bajo, p.precio_web) == (160, 167)
    p = precio_producto("Brit Premium by Nature Sensitive Lamb 15kg", Decimal("277"))
    assert (p.precio_bajo, p.precio_web) == (260, 277)
    p = precio_producto("Mio Gatto Esterilizados 7 kg", Decimal("139.5"))
    assert p.precio_bajo == Decimal("133.5")


def test_envio_gratis_se_mide_con_precio_web():
    c = cotizar([{"nombre": "Canbo Adulto 3 kg", "precio_web": "100", "cantidad": 1}], "yape", hoy=DIC10)
    assert c["total_productos"] == "96.00" and c["envio_gratis_lima"] is True


def test_tarjeta_paga_web_y_efectivo_como_yape():
    items = [{"nombre": "Ducca Senior & Light 15 kg", "precio_web": "160", "cantidad": 2}]
    assert cotizar(items, "tarjeta", hoy=DIC10)["total_productos"] == "320.00"
    assert cotizar(items, "efectivo", hoy=DIC10)["total_productos"] == "307.20"
    assert cotizar(items, "transferencia", hoy=DIC10)["total_productos"] == "320.00"


def test_promesa_de_entrega():
    assert "HOY" in horario.contexto(datetime(2026, 12, 7, 10, 0, tzinfo=LIMA))       # lunes 10:00
    assert "HOY" not in horario.contexto(datetime(2026, 12, 7, 13, 0, tzinfo=LIMA))   # lunes 13:00
    # sábado 5 tarde -> lunes 7 (domingo no se entrega)
    assert "lunes 07/12" in horario.contexto(datetime(2026, 12, 5, 15, 0, tzinfo=LIMA))
    # lunes 7 tarde -> jueves 10 (8 y 9 de dic son feriados)
    assert "jueves 10/12" in horario.contexto(datetime(2026, 12, 7, 15, 0, tzinfo=LIMA))
