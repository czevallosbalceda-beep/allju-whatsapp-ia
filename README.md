# Asistente de WhatsApp con IA · Allju (v0.1, 5-dic-2026)

Responde el WhatsApp de ventas (951 156 203) con IA de Claude, usando el catálogo real de allju.pe y las reglas de cobro de Allju. Cuando hace falta una persona, le pasa el chat a Milly y se calla.

**Estado:** probado en simulación (12 pruebas automáticas OK). **No está conectado a ningún número ni envía mensajes.** Por defecto arranca en `MODO_PRUEBA=1`: solo responde a los números de `NUMEROS_DE_PRUEBA`.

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

## Puesta en marcha (aprobada por Carlo el 5-dic-2026)
Modelo: Claude Haiku 5.5. Proveedor de WhatsApp: 360dialog en coexistencia (la API directa de Meta queda como alternativa: `WHATSAPP_PROVEEDOR=meta`). Hosting: Render (`render.yaml`).
1. Carlo: cuenta en console.anthropic.com, US$ 10 de crédito, límite mensual US$ 20, clave "whatsapp-allju".
2. Carlo: cuenta en render.com; repositorio privado en GitHub con esta carpeta; New > Blueprint; pegar `ANTHROPIC_API_KEY` y `NUMEROS_DE_PRUEBA`.
3. Carlo y Milly: 360dialog plan Regular, "Connect WhatsApp Business App", QR desde la app de Milly; pegar la API key en Render como `WHATSAPP_TOKEN`. Se apagan listas de difusión y WhatsApp para Windows.
4. Automático: al guardar `WHATSAPP_TOKEN` en Render, el servicio se reinicia y registra solo su webhook en 360dialog con el secreto (nadie lo copia a mano). `/salud` muestra `"webhook_360dialog": "registrado"`. Luego una semana en `MODO_PRUEBA=1` y `MODO_PRUEBA=0` con el OK de Carlo.

Costo estimado: 360dialog €49 + Render ~US$ 7-8 + Claude US$ 5-10 al mes; las respuestas a clientes dentro de 24 h no pagan a Meta.

## Pendiente / supuestos
- Transferencia paga precio web (regla de Carlo, 23-nov). La ficha de la web que la pone junto al precio Yape debe corregirse.
- Imágenes y audios: la v0.1 no los lee; los deriva o pide texto. v0.2 puede leer comprobantes y recetas con visión.
- Feriados 2027: completar en `app/horario.py`.
