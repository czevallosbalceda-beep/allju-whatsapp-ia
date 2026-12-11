from datetime import datetime
from decimal import Decimal

from app import promos
from app.precios import cotizar, precio_producto
from app.promos import LIMA, leer_csv, promo_para

CSV = '''#,Producto,Precio normal web (S/),Precio promo (S/),Ahorro (S/),Condición,Medio de pago,Código,Desde,Hasta (cierre),Canal,Pieza (imagen),Notas para ventas,Precio en la web durante la promo
1,Mio Cane Premium Adulto 15 kg,S/ 167.00,S/ 155.00,S/ 12.00,Precio por bolsa,"Solo Yape, Plin o efectivo",NAVIDAD,jue 10-dic,dom 13-dic 23:59,WhatsApp,Estado,Por WhatsApp sin promo: S/ 160,Sin cambio
2,Ducca Super Premium Adulto 15 kg,S/ 210.00,S/ 189.00,S/ 21.00,Precio por bolsa,"Solo Yape, Plin o efectivo",NAVIDAD,jue 10-dic,dom 13-dic 23:59,WhatsApp,Estado,Se compra a pedido: entrega 24-48 h,Sin cambio
4,"Brit Paté & Meat 800 g · 6+1 · cordero, salmón y pato, combinables",S/ 181.30,S/ 155.40,S/ 25.90,"Compra 6 latas de 800 g (S/ 155.40) y llévate 1 de 800 g gratis.","Solo Yape, Plin o efectivo",NAVIDAD,jue 10-dic,dom 13-dic 23:59,WhatsApp,Estado,Precio por las 7 latas,Sin cambio
'''
EN_PROMO = datetime(2026, 12, 12, 10, 0, tzinfo=LIMA)
DESPUES = datetime(2026, 12, 14, 0, 1, tzinfo=LIMA)


def test_lee_la_hoja():
    ps = leer_csv(CSV, EN_PROMO)
    assert len(ps) == 3
    assert ps[0].precio_promo == Decimal("155.00") and ps[0].hasta == datetime(2026, 12, 13, 23, 59, tzinfo=LIMA)
    assert ps[0].precio_por_unidad and ps[0].solo_pago_bajo and not ps[2].precio_por_unidad


def test_vigencia_y_coincidencia():
    ps = leer_csv(CSV, EN_PROMO)
    assert promo_para("Mio Cane Premium Adulto 15 kg", EN_PROMO, ps).codigo == "NAVIDAD"
    assert promo_para("Mio Cane Premium Adulto 15 kg", DESPUES, ps) is None
    assert promo_para("Brit Paté & Meat Cordero 800 g", EN_PROMO, ps) is not None
    assert promo_para("Ducca Super Premium Cachorro 15 kg", EN_PROMO, ps) is None


def test_precio_promo_solo_con_yape(monkeypatch):
    ps = leer_csv(CSV, EN_PROMO)
    monkeypatch.setattr(promos, "cargar", lambda forzar=False: ps)
    p = precio_producto("Mio Cane Premium Adulto 15 kg", Decimal("167"), ahora=EN_PROMO)
    assert (p.precio_bajo, p.precio_web) == (Decimal("155.00"), Decimal("167")) and "NAVIDAD" in p.promo
    # Al terminar la promo vuelve el precio Yape propio (160).
    p = precio_producto("Mio Cane Premium Adulto 15 kg", Decimal("167"), ahora=DESPUES)
    assert p.precio_bajo == 160 and p.promo is None


def test_pack_no_cambia_unitario_pero_avisa(monkeypatch):
    ps = leer_csv(CSV, EN_PROMO)
    monkeypatch.setattr(promos, "cargar", lambda forzar=False: ps)
    p = precio_producto("Brit Paté & Meat Salmón 800 g", Decimal("25.90"), ahora=EN_PROMO)
    assert p.precio_bajo == Decimal("25.90") and "6 latas" in p.promo
