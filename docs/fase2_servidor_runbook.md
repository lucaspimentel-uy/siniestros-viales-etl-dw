# Fase 2 — Runbook de despliegue del rediseño en el SERVIDOR (nativo)

**Proyecto LIDIA · UTEC ITR Norte 2026** · branch `feature/m7-dashboard`
**Última actualización:** 2026-06-14

> Objetivo: reproducir en el servidor institucional (dashboard **nativo**, sin Docker) la
> misma estética que quedó en local, **modificando in situ** el `app.py` del servidor — nunca
> sobrescribiéndolo con una copia del local. Este runbook cubre todo lo que NO depende del
> `app.py` del servidor; la sección §5 (parche quirúrgico) se completa cuando me pegues el
> `app.py` actual del server.

---

## 0. Restricciones (recordatorio, no negociables)

- **NO reemplazar** `app.py` del servidor. Solo edición quirúrgica in situ.
- Capa de **presentación** únicamente: no tocar SQL, lógica de datos, ETL, ni las 11 ramas
  de dispatch (`if pagina == "…"`).
- `streamlit-option-menu==0.3.6` (NO 0.4.0: declara `streamlit>=1.36`).
- `use_container_width=True` (no `width=`).
- Ocultar chrome por `data-testid` estables: `stHeader`, `stToolbar`, `stDecoration`,
  `#MainMenu`, `footer`, sidebar.
- Mantener el patrón del dict `NAV` (etiqueta corta → etiqueta canónica).
- **Sharding: NO se toca** (única excepción del proyecto).

---

## 1. Discovery — correr en el SERVIDOR y pegarme la salida

Necesito 4 cosas para generar el parche quirúrgico y confirmar compatibilidad. En el server,
dentro del venv del dashboard y en la raíz del repo (`/app` o donde esté):

```bash
# 1. Versión de Streamlit (CLAVE: define compatibilidad de use_container_width y selectores)
python -c "import streamlit as st; print('streamlit', st.__version__)"

# 2. Qué módulos ya existen en dashboard/ del server (¿ui.py? ¿charts.py? ¿constants.py?)
ls -la dashboard/

# 3. Cómo corre el servicio nativo (para reiniciarlo después): systemd, screen, nohup…
systemctl --type=service | grep -i -E "stream|dash" || ps aux | grep -i streamlit | grep -v grep

# 4. El app.py ACTUAL del server (péganmelo entero, o `git diff`/`git log` si trackea el repo)
sed -n '1,80p' dashboard/app.py   # primeras 80 líneas como muestra; ideal: el archivo completo
```

> ⚠️ **use_container_width:** Streamlit anunció su remoción "después de 2025-12-31" y hoy es
> 2026-06-14. Si el server corre una versión donde ya **no existe**, el dashboard fallaría
> ahí independientemente de mis cambios. Por eso el punto 1 es lo primero. Si el `app.py` del
> server ya usa `use_container_width` y funciona, estamos OK; si no, lo evaluamos.

---

## 2. Dependencia — instalar option-menu en el venv del server

```bash
pip install "streamlit-option-menu==0.3.6"
python -c "from streamlit_option_menu import option_menu; print('option_menu OK')"
```

Agregar la línea `streamlit-option-menu==0.3.6` al `requirements.txt` que use el server (si
mantiene uno propio). Es la **única** dependencia nueva del rediseño: los charts usan Plotly
(ya presente) y las tablas usan `pandas.Styler` **sin matplotlib**.

---

## 3. Archivos portables — copiar tal cual al server (idénticos a local)

Estos 3 módulos son **agnósticos del entorno** (no importan `config`, no tienen rutas
absolutas ni nada de Docker — verificado). Van a `dashboard/` del server:

| Archivo | Rol | Estado |
|---------|-----|--------|
| `dashboard/constants.py` | Paleta/etiquetas/formato es-UY (fuente única, puro) | Copiar/actualizar |
| `dashboard/ui.py` | Shell visual: `inject_css`/`hero`/`render_navbar`/`footer` | Copiar/actualizar |
| `dashboard/charts.py` | Fábrica de figuras Plotly: `estilizar`/`barras`/`lineas` | **Nuevo** — copiar |

Dos formas de llevarlos:

- **Si el server trackea el repo y `app.py` NO está modificado localmente ahí:** `git fetch`
  + `git checkout feature/m7-dashboard -- dashboard/constants.py dashboard/ui.py dashboard/charts.py`
  (trae solo esos 3, sin tocar `app.py`).
- **Si `app.py` del server está modificado/diverge:** copiar los 3 archivos manualmente
  (scp / pegar contenido). NO hacer `git pull` a secas para no pisar el `app.py` del server.

`config.py` ya está en la raíz del server → el import resuelve nativo. **No** montar volúmenes
ni dockerizar (eso era solo el caveat de la imagen Docker local).

---

## 4. Compatibilidad de selectores (1.35 ↔ versión del server)

El CSS de `ui.py` oculta el chrome y estiliza por `data-testid` **estables** desde 1.35:
`stHeader`, `stToolbar`, `stDecoration`, `#MainMenu`, `footer`, sidebar, `stMetric` (wrapper
`stVerticalBlockBorderWrapper:has(...)`), `stPlotlyChart`, `stDataFrame`, `stDeckGlJsonChart`,
`stWidgetLabel`, `stCaptionContainer`, `stAlert`. Si el punto 1 da una versión muy distinta
(p. ej. ≥1.6x), confirmamos que estos testid siguen presentes (un vistazo al DOM en el
navegador alcanza); históricamente se mantuvieron entre 1.35 y 1.58.

---

## 5. Parche quirúrgico de `app.py` del server  ⏳ PENDIENTE

> Se completa cuando me pegues el `app.py` del server (punto 1.4). Te lo entrego como
> **archivo Python aparte** (no piso el del server) con el diff a aplicar a mano. El conjunto
> de cambios de presentación a portar es exactamente:

1. **Bootstrap + imports:** `sys.path` con la raíz y `dashboard/`; `import ui`, `import charts`,
   imports de `constants` (paleta/etiquetas/notas/formato).
2. **Page config + CSS:** `st.set_page_config(..., layout="wide", initial_sidebar_state="collapsed")`
   y `ui.inject_css()`.
3. **Navbar:** reemplazar la navegación actual (sidebar `st.radio` o lo que tenga) por el dict
   `NAV` (corta→canónica) + `NAV_ICONS` + `ui.render_navbar(...)`. **El dispatch de las 11
   ramas no cambia.**
4. **Hero/footer:** `header()` → `ui.hero(...)`; pie con `ui.footer()`.
5. **Figuras:** `estilo()` delega en `charts.estilizar`; `st.bar_chart`/`st.line_chart`
   nativos → `charts.barras`/`charts.lineas`.
6. **KPIs:** helper `kpi()` (tarjeta + delta semántico + `icon` opcional).
7. **Tablas:** helper `tabla()` (formato es-UY vía Styler, sin matplotlib).

> El alcance y orden de las 11 secciones se mantiene; solo se reestiliza.

---

## 6. Reinicio del servicio nativo

Según cómo corra (punto 1.3), p. ej.:

```bash
# systemd
sudo systemctl restart <unidad-del-dashboard>
# o screen/nohup: matar el proceso streamlit y relanzar
pkill -f "streamlit run" ; nohup streamlit run dashboard/app.py --server.port 8501 &
```

---

## 7. Verificación en el SERVIDOR (mismo checklist que local)

```bash
# 7.1 Lint
ruff check dashboard/                      # limpio (E402 del bootstrap ignorado en ruff.toml)

# 7.2 AppTest contra PG vivo del server (option_menu es custom → en AppTest devuelve el
#     default_index; navegar monkeypatcheando ui.render_navbar por sección).
#     En el server, config.py resuelve el perfil con APP_ENV=server automáticamente.
python <harness_apptest.py>                # 10/10 páginas SQL sin excepción de código

# 7.3 Render real: abrir la URL del server y revisar las 11 secciones.

# 7.4 Q9 geoespacial contra el replica set del server: 2dsphere operativo, $geoWithin
#     devuelve resultados + mapa.
```

Datos esperados (server, ya cargado): total **9.266.912** · cobertura geoespacial **33,0 %**.

---

## 8. Entregable de paridad

Al cerrar: confirmar que lo aplicado en el server es **idéntico** a local salvo el sharding
(fuera de alcance). Capturas del Anexo F idealmente todas del mismo entorno.
