# Fase 2 — Runbook: converger el SERVIDOR a la estructura del dashboard local

**Proyecto LIDIA · UTEC ITR Norte 2026** · branch `feature/m7-dashboard`
**Última actualización:** 2026-06-14

> **Decisión (usuario):** el `app.py` del servidor se **reescribe para igualar la estructura
> de local** (11 secciones, sistema de diseño `constants`/`ui`/`charts`, paleta CB-safe).
> Como el server usa el mismo ETL y el mismo DDL ("todo estandarizado"), el `app.py` de
> local debería correr ahí vía `config.py`. Este runbook lista los pre-requisitos a
> confirmar, el despliegue y la verificación.

---

## 0. Hallazgos del discovery (estado ACTUAL del server)

- **Streamlit 1.57.0** ✅ (rango 1.35–1.58: `use_container_width` y los `data-testid` OK).
- El dashboard del server vive en `streamlit/` (`app.py` + `pages/` + `components/` + `utils.py`
  vacío). El `app.py` actual es **otra app**: 8 secciones, sidebar `st.radio`, paleta vieja,
  **creds hardcodeadas**, queries a **tablas base** (sin matviews), `indicador_who` con columna
  `consumo_alcohol_pc`, página Mongo con 7 tabs P1–P7.
- ⚠️ `app(server).py` (la copia que pasaste) tiene **credenciales de producción en texto
  plano**: NO commitearlo. Está como untracked y debe quedar fuera de git.

---

## 1. Pre-requisitos en el server (CONFIRMAR ANTES de desplegar)

El `app.py` de local depende de cosas que el app actual del server NO usa. Corré el
pre-flight (solo lectura) y pegame el resultado:

```bash
# en el server, raíz del repo, dentro del venv del dashboard
APP_ENV=server python tests/preflight_server.py
```

Chequea y reporta:

| # | Pre-requisito | Si falta |
|---|---------------|----------|
| a | **8 matviews `mv_acc_*`** presentes y pobladas | `psql -f sql/vistas_dashboard.sql` + `REFRESH MATERIALIZED VIEW …` |
| b | **`indicador_who`** con `indicador_cod`/`sexo`/`valor` y filas `SA_0000001688`/`TOTAL` | si tiene `consumo_alcohol_pc`, migrar/cargar el indicador; si no, la página WHO sale vacía (degrada con aviso, no rompe) |
| c | **`config.py`** en la raíz + **`config/.env.server`** con las creds `grp04db` | crear `.env.server` (ver §3) |
| d | **`streamlit-option-menu==0.3.6`** instalado | `pip install "streamlit-option-menu==0.3.6"` |
| e | **Índice `2dsphere`** en `accidentes.ubicacion.coordenadas` (Q9) | `db.accidentes.createIndex({"ubicacion.coordenadas":"2dsphere"})` |

---

## 2. Desplegar los archivos (de `feature/m7-dashboard`) — EDITAR EN SITIO

> ⚠️ **El `streamlit/app.py` del server NO se borra ni se cambia de archivo:** se sobrescribe
> su **contenido** en el mismo path. La redirección `>` trunca y reescribe el archivo
> existente (no lo elimina). El servicio sigue apuntando al mismo `streamlit/app.py`.

El server corre `streamlit/app.py`. La branch ya está pusheada, así que:

```bash
git fetch origin
# sobrescribe el CONTENIDO de streamlit/app.py (MISMO archivo, sin borrarlo):
git show feature/m7-dashboard:dashboard/app.py       > streamlit/app.py
# módulos del sistema de diseño (nuevos en streamlit/):
git show feature/m7-dashboard:dashboard/constants.py > streamlit/constants.py
git show feature/m7-dashboard:dashboard/ui.py        > streamlit/ui.py
git show feature/m7-dashboard:dashboard/charts.py    > streamlit/charts.py
```

> Alternativa manual: abrí `streamlit/app.py` y reemplazá TODO su contenido por el de
> `dashboard/app.py` de la branch (sin borrar el archivo); pegá los 3 módulos en `streamlit/`.

`config.py` debe quedar UN nivel arriba de `streamlit/` (raíz del repo): el bootstrap hace
`_ROOT = _HERE.parent`. No montar volúmenes ni dockerizar: es nativo, `config.py` resuelve todo.

---

## 3. `config/.env.server` (NO commitear — usar las creds del app actual)

```dotenv
APP_ENV=server
PG_HOST=10.200.245.40
PG_PORT=15435
PG_USER=usr_dashboard
PG_PASSWORD=<copiar del app actual del server>
PG_DB=grp04db
MONGO_URI=mongodb://grp04:<pass>@10.200.245.40:27024/grp04db?authSource=grp04db
MONGO_DB=grp04db
```

`config.py` carga `config/.env.server` cuando `APP_ENV=server` (precedencia: entorno del
sistema > `.env.server` > `.env`, con `override=False`).

---

## 4. Reinicio del servicio nativo

Según cómo corra (el discovery no encontró `systemctl`/`ps`; confirmá el método):

```bash
pkill -f "streamlit run" ; nohup streamlit run streamlit/app.py --server.port 8501 &
# o el gestor que uses (supervisor/screen/systemd-user)
```

---

## 5. Verificación en el server (mismo checklist que local)

```bash
ruff check .                                   # limpio (E402 del bootstrap ignorado)
APP_ENV=server python tests/preflight_server.py   # PRE-FLIGHT OK
APP_ENV=server python tests/apptest_dashboard.py  # 11/11 paginas sin excepcion
```
- Render real en la URL del server: las 11 secciones se ven OK.
- Q9 geoespacial: `2dsphere` operativo, `$geoWithin` ~26.435 a 5 km de Montevideo + mapa.
- Datos: total **9.266.912** · cobertura geoespacial **33,0 %**.

---

## 6. Trade-offs de la convergencia

- **Página MongoDB — RESUELTO:** se **portaron las 7 pipelines P1–P7 del server al diseño
  nuevo** dentro del `app.py` único (`st.tabs` + `charts`/`tabla` + paleta CB-safe + KPI con
  icono + `mongo_agg` cacheado). P7 conserva además el mapa pydeck de la antigua página Q9 y
  degrada con aviso si falta el índice 2dsphere. No se pierde nada de la rúbrica NoSQL.
- **Secciones:** el server pierde "Perfil de Víctimas" e "Índice de Alcoholemia" (su versión
  con `select_slider`), reemplazadas por las de local (Gravedad, Tipos, WHO/Alcohol, Calidad,
  COVID-19 como página propia). La WHO de local usa `indicador_who` con `indicador_cod`/`sexo`/
  `valor` (ver pre-requisito §1.b).
- **Paleta:** pasa a la CB-safe de `constants.py` (paridad con local).

> Con esto, **el `app.py` es idéntico en local y server**: copiás tu `app.py` local (+ los 3
> módulos) al server y queda todo. Verificado en local: AppTest 11/11 + render real.

---

## 7. Entregable de paridad

Al cerrar: el server corre la MISMA app que local (salvo sharding, fuera de alcance).
Capturas del Anexo F idealmente del mismo entorno.
