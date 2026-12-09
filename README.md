# Bot de análisis de mercado

Genera cada día un informe con:

1. **Peligros del mercado**: tendencia del S&P 500, caída desde máximos, volatilidad, VIX y sus repuntes,
   amplitud (cuántos mercados están en tendencia), estrés de crédito (HYG/IEF), curva de tipos
   invertida y correlación entre sectores. Todo se resume en un **riesgo de 0 a 100** y un régimen
   (FAVORABLE / NEUTRAL / PRECAUCIÓN / DEFENSIVO) que limita cuánto invertir.
2. **Dónde invertir**: ranking de 24 activos (índices, sectores, bonos, oro, petróleo, cripto)
   con una puntuación de -1 a +1 y un **plan de cartera**: pesos, importe, unidades y stop por ATR.
3. **Avisos por activo**: sobrecompra/sobreventa extrema, precio muy extendido, volatilidad
   disparada, caídas profundas y movimientos anómalos.
4. **Backtest** con la misma lógica (decisión al cierre, ejecución al día siguiente, con costes),
   comparado con comprar y mantener el S&P 500.

Es un bot de **análisis y recomendación**: no envía órdenes a ningún bróker.

## Web automática diaria

`python bot.py dashboard` genera una web interactiva en `docs/index.html` con 6 pestañas:
**Resumen**, **Dónde invertir** (ranking filtrable y detalle de cada activo con gráfico),
**Peligros** (de dónde sale el riesgo e historial), **¿Funciona?** (backtest con un veredicto honesto),
**Histórico** (qué dijo el bot cada día y cómo le ha ido desde entonces) y **Guía**.

GitHub la regenera sola cada día laborable a las 22:37 UTC con `.github/workflows/daily.yml`
y la publica en GitHub Pages. Para activarlo:

1. En GitHub: **Settings → Pages → Source: GitHub Actions**. GitHub Pages en un repositorio
   privado requiere un plan de pago; con el plan gratuito, el repositorio tiene que ser público.
2. **Actions → Informe diario → Run workflow** para la primera ejecución.
3. La web queda en `https://<usuario>.github.io/trading-bot/`.

Si Yahoo Finance rechaza la descarga ese día, la ejecución falla y la web conserva la versión anterior.

## Uso

```bash
pip install -r requirements.txt
python bot.py report                 # informe de hoy (datos de Yahoo Finance)
python bot.py report --backtest      # informe + backtest
python bot.py backtest               # solo backtest
python bot.py report --config config.example.json   # tu capital y tus límites
python bot.py report --demo          # prueba sin internet (datos SIMULADOS)
python bot.py dashboard              # web interactiva en docs/index.html
python -m pytest -q tests            # pruebas
```

Los informes se guardan en `informes/` en Markdown, HTML (para abrir en el navegador) y JSON.

Para que se ejecute solo cada día laborable a las 22:30 (tras el cierre de EE. UU.), en Linux/Mac con `crontab -e`:

```
30 22 * * 1-5 cd /ruta/a/trading_bot && python3 bot.py report --backtest
```

En Windows: Programador de tareas → ejecutar `python bot.py report` a diario.

## Cómo decide

| Parte | Lógica |
|---|---|
| Tendencia (35%) | precio vs media de 200, cruce 50/200, pendiente de la media de 200 |
| Momentum (35%) | rentabilidad 12-1 meses y 3 meses dividida por la volatilidad |
| Fuerza relativa (15%) | rendimiento a 3 y 6 meses frente al S&P 500 |
| Corto plazo (15%) | histograma MACD; RSI > 70 resta, RSI < 30 en tendencia alcista suma |
| Cartera | los mejores con puntuación ≥ 0,25, peso ∝ puntuación/volatilidad, máx. 25% por activo, volatilidad objetivo 12% anual, multiplicado por la exposición del régimen; el resto en liquidez |
| Filtros | no entra nada con sobrecompra extrema, movimiento anómalo hoy o datos atrasados |

## Límites (léelos)

- **No existe un bot "sin fallos"** ni que garantice ganancias. Este sistema sigue tendencias y gestiona
  riesgo: suele perder poco en mercados laterales con giros bruscos y ganar en tendencias largas. Su
  objetivo principal es **evitar las grandes caídas**, no acertar cada día.
- El backtest no modela stops intradía, impuestos ni deslizamientos extremos, y un buen resultado
  pasado no asegura el futuro. Compara siempre contra comprar y mantener.
- Los datos vienen de la API pública de Yahoo Finance, que puede fallar o cambiar; el bot reintenta,
  usa la caché si la descarga falla y avisa de los activos que no se han podido descargar.
- No es asesoramiento financiero. Empieza en papel (sin dinero real) durante unos meses.
