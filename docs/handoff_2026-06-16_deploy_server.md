# Handoff — retomar 2026-06-16 · Dashboard funcional + buen diseño en AMBOS entornos

**Proyecto LIDIA · branch `feature/m7-dashboard`** (pusheada a `origin` = git.utec.edu.uy).
**Última actualización:** 2026-06-15 (fin de sesión).

## 🎯 Objetivo de la sesión de mañana
1. **Dashboard funcional con buen diseño en los DOS entornos** (local ✅ ya; server ⚠️ pendiente).
2. Luego: **completar el informe y entregar** el trabajo.

---

## Estado actual

### LOCAL — ✅ COMPLETO Y VERIFICADO
- Rediseño visual aplicado (4 mejoras: charts unificados a Plotly vía `dashboard/charts.py`;
  shell `ui.py` hero/navbar/footer/tarjetas; KPIs con icono; tablas es-UY vía `tabla()`).
- 3 fixes hallados en verificación: `height=None` en `tabla()`, estado vacío WHO, título
  "undefined" en Plotly.
- **MongoDB convergida**: la página Mongo ahora son las **7 pipelines P1–P7** del server
  portadas al diseño nuevo (`st.tabs` + `charts` + `tabla` + `mongo_agg`; P7 con mapa pydeck;
  degrada si falta 2dsphere). **`app.py` es ÚNICO: local = server.**
- Verificado: `ruff` limpio · **AppTest 11/11** · render `:8501` OK (contenedor rebuildeado).
- Commits en `feature/m7-dashboard`, **pusheada** (última: `700cd31`).

### SERVER (`10.200.245.40`, lo gestiona el PROFESOR) — ⚠️ BLOQUEADO
- URL del dashboard: **http://10.200.245.40:18504/**
- DB lista (pre-flight **OK**): 8 matviews `mv_acc_*` (BR 8.371.800 · ES 670.418 · UY 224.347),
  `indicador_who` esquema correcto con **69 filas WHO**, Mongo **9.266.565 docs + índice 2dsphere**.
- Ya corrido `grant.py`: `usr_dashboard` tiene `USAGE`+`SELECT` en esquema `proyecto`
  (incluye los matviews). Eso quedó hecho y es correcto.
- **PROBLEMA (bloqueante):** el dashboard de `:18504` corre en **otro contenedor/Python que
  gestiona el profesor**, y ahí **faltan 4 dependencias** que usa el código nuevo:
  `plotly`, `SQLAlchemy`, `python-dotenv`, `streamlit-option-menu`. Nuestro `pip install`
  fue en OTRO Python (el del shell), por eso AppTest/`:8501` andan pero `:18504` no.
- **Consecuencia actual:** al sobrescribir `/app/streamlit/app.py` con el código nuevo,
  `:18504` quedó mostrando `ModuleNotFoundError: No module named 'dotenv'`. **Está caído.**

---

## ⚠️ PASO 1 (URGENTE mañana) — restaurar `:18504` a la versión funcional vieja

El `app.py` viejo (8 secciones) **no se perdió**. Recuperarlo desde `deploy_server.zip`
(que está en `/app`). En el server:

```bash
# 1. ver qué app.py tiene el zip y cuál es el viejo (solo lee):
python -c "import zipfile; z=zipfile.ZipFile('/app/deploy_server.zip'); ns=[n for n in z.namelist() if n.endswith('app.py')]; print(ns); [print('   ->', n, ('VIEJO' if b'Perfil de' in z.read(n) else 'otro')) for n in ns]"

# 2. restaurar el que diga VIEJO (reemplazá PATH_DEL_ZIP por ese nombre):
python -c "import zipfile; z=zipfile.ZipFile('/app/deploy_server.zip'); open('/app/streamlit/app.py','wb').write(z.read('PATH_DEL_ZIP'))"
```
Si el zip NO tuviera el `app.py` viejo: **Claude tiene el contenido completo del
`app(server).py` original en el historial** y puede regenerarlo como archivo para subir.
Tras restaurar, refrescar `:18504` → debería volver el dashboard viejo operativo.

> Nota: los archivos nuevos subidos a `/app/streamlit/` (`constants.py`, `ui.py`, `charts.py`)
> pueden quedar; el viejo `app.py` no los importa. No molestan.

---

## PASO 2 — Deploy REAL del rediseño (coordinar con el PROFESOR)

El runtime del dashboard lo controla el profe, así que el deploy del código nuevo necesita
que **en el entorno del dashboard de `:18504`** se agreguen las deps y se despliegue el código.

Pasarle al profe:
- **Agregar al entorno del dashboard** (requirements/imagen):
  ```
  streamlit-option-menu==0.3.6
  plotly==5.22.0
  SQLAlchemy==2.0.36
  python-dotenv==1.0.1
  ```
- **Desplegar** desde `feature/m7-dashboard`: `dashboard/app.py` + `dashboard/{constants,ui,charts}.py`
  como `streamlit/app.py` + módulos, con `config.py` en la raíz, `config/.env.server` (creds) y
  **`APP_ENV=server`** en el entorno del proceso.
- Detalle completo en **`docs/fase2_servidor_runbook.md`**.

### Alternativa para bajar fricción (decidir mañana): variante "liviana" de 2 deps
Si el profe prefiere tocar lo mínimo, Claude puede preparar una variante que **solo** necesite
`plotly` + `streamlit-option-menu` (las imprescindibles del rediseño), quitando:
- `python-dotenv` → `config.py` lee credenciales del entorno sin dotenv.
- `SQLAlchemy` → volver a `psycopg2` directo (como la app vieja).
Quedaría verificada en local y dejaría el deploy del profe en solo 2 paquetes.
**Pendiente de decisión del usuario.**

---

## PASO 3 — Verificar el server (tras el deploy real)
```bash
APP_ENV=server python tests/preflight_server.py     # PRE-FLIGHT OK (ya da OK)
APP_ENV=server python tests/apptest_dashboard.py    # 11/11 (Mongo ~1–2 min)
```
+ abrir `http://10.200.245.40:18504/` y recorrer las 11 secciones (navbar, hero, KPIs, charts,
Mongo P1–P7). Total esperado **9.266.565**.

## PASO 4 — Cierre del trabajo
- Capturas del Anexo F (idealmente del mismo entorno, ya con el diseño nuevo).
- Completar el informe y entregar.

---

## Datos clave del server (referencias, SIN credenciales acá)
- Repo del server en `/app`; dashboard en `/app/streamlit/` (NO `dashboard/`). Sirve en `:18504`.
- Entorno **muy pelado**: SIN `git`, `ps`, `pkill`, `systemctl`, quizás sin `psql`. Sí hay
  `python`, `pip`. Para procesos usar `/proc` + `kill`; para zip usar `python -m zipfile`/`zipfile`.
- DB: PostgreSQL `10.200.245.40:15435/grp04db` (rol lectura `usr_dashboard`) ·
  MongoDB `10.200.245.40:27024/grp04db`.
- **Credenciales:** están en `/app/.env.server` y `/app/config/.env.server` del server, en
  `/app/grant.py`, y en `C:\Users\Lucas\Desktop\preflight_server_standalone.py` (local, con
  creds embebidas — NO commitear). No se guardan en este doc ni en el repo.
- El dashboard de `:18504` corre en un Python distinto del shell de `docker exec` (otro
  contenedor o venv que gestiona el profe) → ahí hay que instalar las deps.

## Archivos relevantes (en la branch `feature/m7-dashboard`)
- `dashboard/app.py` (11 secciones + Mongo P1–P7) · `dashboard/constants.py` · `ui.py` · `charts.py`
- `config.py` (raíz) + `config/.env.server` (gitignored; crear con creds)
- `tests/apptest_dashboard.py` (autodetecta `dashboard/` o `streamlit/`) · `tests/preflight_server.py`
- `docs/fase2_servidor_runbook.md` (runbook de convergencia) · `docs/redesign_lidia_dashboard_ui.md`
- En el server (no versionados): `preflight_server_standalone.py`, `grant.py`, `deploy_server.zip`.

## Decisiones tomadas (no re-discutir)
- Convergencia: el server adopta la **estructura de local (11 secciones)**, paleta **CB-safe**,
  Mongo **P1–P7 portadas** al diseño nuevo. `app.py` **único** local=server.
- `streamlit/app.py` se **edita en sitio** (mismo archivo, no se borra).
- `streamlit-option-menu==0.3.6` (no 0.4.0). `use_container_width=True` (no `width=`).
- Sharding NoSQL: **fuera de alcance** (documentado como limitación).

## Riesgos / gotchas
- No instalar deps en el shell de `docker exec` esperando que afecten al dashboard: son
  Pythons distintos. Las deps van en el entorno del proceso de `:18504` (profe).
- `st.dataframe(height=None)` inválido en streamlit ≥1.57 (ya resuelto en `tabla()`).
- No fijar `title_font` en figuras Plotly sin `title.text` (muestra "undefined"; ya resuelto).
- Pegar comandos multi-línea en el server se parte → usar **una sola línea** por comando.
