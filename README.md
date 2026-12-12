# Asistente de WhatsApp con IA · Allju (v0.1, 5-dic-2026)

Responde el WhatsApp de ventas (951 156 203) con IA de Claude, usando el catálogo real de allju.pe y las reglas de cobro de Allju. Cuando hace falta una persona, le pasa el chat a Milly y se calla.

**Estado:** probado en simulación (22 pruebas automáticas OK). **No está conectado a ningún número ni envía mensajes.** Por defecto arranca en `MODO_PRUEBA=1`: solo responde a los números de `NUMEROS_DE_PRUEBA`.

## Qué hace
- Responde 24/7: stock, precios (Yape/Plin/efectivo vs. tarjeta), envío gratis desde S/ 99, "¿llega hoy?", pagos, provincia.
- Los precios los calcula el código (`app/precios.py` + `app/reglas_precios.json`), no la IA: 4% en Trovet, Canbo, Gran Plus y Ducca; Hill's y Brit a precio web; precios Yape propios de Mio Cane, Mio Gatto y Brit Premium Sensitive 15 kg; promo Ducca 1-7 dic con Monge Fruit y sin 4%.
- "Hoy" solo antes de las 12:00 de lunes a sábado (feriados en `app/horario.py`).
- Límites: no recomienda dietas ni medicamentos; dietas con receta; antipulgas solo con el peso; emergencias al veterinario; no atiende temas ajenos a Allju (regla de Meta para bots de IA desde el 15-ene-2026).
- Deriva a Milly: cerrar venta, comprobantes y links de pago, reclamos, recetas, provincia, producto no publicado, o si el cliente pide una persona.
- Milly sigue usando la app WhatsApp Business (coexistencia). Si ella escribe en un chat, la IA se calla 12 h en ese chat. Para devolverlo: escribir `#ia` en el chat o botón en `/panel`.
- Estado de pedido (opcional, con clave de solo lectura de WooCommerce): solo si el celular del chat es el del pedido.

## Archivos
| Archivo | Para qué |
|---|---|
| `app/sistema.md` | Instrucciones y tono del asistente (editable en español) |
| `app/reglas_precios.json` | Marcas con 4%, precios especiales, promos, envío gratis |
| `app/precios.py`, `app/horario.py` | Cálculo de precios y promesa de entrega |
| `app/tienda.py` | Catálogo (Store API pública) y pedidos (API REST, opcional) |
| `app/bot.py` | Claude + herramientas |
| `app/whatsapp.py`, `app/servidor.py` | Webhook de Meta, envío, panel `/panel` para Milly |
| `simular.py`, `pruebas.txt` | Probar conversaciones en la terminal sin WhatsApp |

## Probar sin WhatsApp
```bash
pip install -r requirements.txt
ant auth login        # o: export ANTHROPIC_API_KEY=...
python simular.py pruebas.txt     # o sin archivo para chatear
python -m pytest -q tests         # reglas de precio, horarios, webhook
```

## Puesta en marcha sin costo fijo (elegida por Carlo el 12-dic-2026)
Modelo: Claude Haiku 5.5 (crédito de la consola de Anthropic). WhatsApp: **YCloud plan gratis** en coexistencia con la app de Milly (`WHATSAPP_PROVEEDOR=ycloud`; 360dialog y Meta directo quedan como alternativas). Hosting: **Render plan gratis** (`render.yaml`).
1. Carlo: cuenta en ycloud.com (plan Free, sin tarjeta) → conectar WhatsApp → «WhatsApp Business App» (coexistencia) → QR desde la app del 951.
2. Carlo: YCloud → Developers → API Keys → copiar la clave y pegarla en Render como `WHATSAPP_TOKEN`.
3. Automático: al reiniciar, el servicio crea su webhook en YCloud con el secreto en la URL. `/salud` muestra `"webhook": "registrado"`.
4. Una semana en `MODO_PRUEBA=1` (solo responde a `NUMEROS_DE_PRUEBA`; al resto solo lo registra). `MODO_PRUEBA=0` solo con el sí de Carlo.

Límites del plan gratis:
- Render duerme el servicio tras 15 min sin visitas; el propio servidor se visita cada 10 min (`MANTENER_DESPIERTO_MIN`). 750 h gratis al mes alcanzan para 1 servicio todo el mes.
- Sin disco: si Render reinicia, se borran la memoria de chats y las pausas de Milly (la IA podría volver a hablar en un chat que Milly atendía). Milly puede escribir `#ia` o cualquier mensaje para volver a pausarla.
- Coexistencia: WhatsApp para Windows deja de funcionar con el 951 (usar WhatsApp Web en el navegador o el celular); no se crean difusiones desde la app.
- Meta: responder dentro de 24 h es gratis; YCloud no cobra recargo.

## Pendiente / supuestos
- Transferencia paga precio web (regla de Carlo, 23-nov). La ficha de la web que la pone junto al precio Yape debe corregirse.
- Imágenes y audios: la v0.1 no los lee; los deriva o pide texto. v0.2 puede leer comprobantes y recetas con visión.
- Feriados 2027: completar en `app/horario.py`.
