"""
preflight_server.py — Chequeo previo al despliegue del dashboard en el SERVIDOR.

Verifica que el entorno del servidor cumple los PRE-REQUISITOS que necesita el
app.py de local (estructura de 11 secciones) ANTES de desplegarlo, para no
descubrir páginas rotas en vivo. No escribe nada: solo SELECT / lecturas.

Conexión: usa config.py (APP_ENV / config/.env.server) igual que el dashboard.
Si exportás PG_*/MONGO_URI en el entorno, config los toma (override=False).

Uso (en el servidor, raíz del repo):
    APP_ENV=server python tests/preflight_server.py
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

OK, FAIL, WARN = "[ OK ]", "[FAIL]", "[WARN]"

MATVIEWS = [
    "mv_acc_anio_pais", "mv_acc_mes_pais", "mv_acc_dia_pais", "mv_acc_hora_pais",
    "mv_acc_region_pais", "mv_acc_tipo_pais", "mv_acc_clima_lluvia", "mv_acc_clima_estado",
]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    problemas = 0

    # ── 0. config / dependencias ────────────────────────────────────────────
    try:
        from config import (PG_HOST, PG_PORT, PG_DB, PG_USER, MONGO_DB,
                            get_pg_conn, get_mongo_client)
        print(f"{OK} config.py resuelto · PG={PG_USER}@{PG_HOST}:{PG_PORT}/{PG_DB} · MONGO_DB={MONGO_DB}")
    except Exception as e:
        print(f"{FAIL} no se pudo importar config.py:", repr(e)[:200])
        return 1

    try:
        import streamlit_option_menu  # noqa: F401
        print(f"{OK} streamlit-option-menu instalado")
    except Exception:
        problemas += 1
        print(f"{FAIL} falta streamlit-option-menu (pip install 'streamlit-option-menu==0.3.6')")

    # ── 1. PostgreSQL: matviews + indicador_who + totales ───────────────────
    try:
        conn = get_pg_conn()
        cur = conn.cursor()

        cur.execute("SELECT matviewname FROM pg_matviews WHERE schemaname='proyecto'")
        presentes = {r[0] for r in cur.fetchall()}
        faltan = [m for m in MATVIEWS if m not in presentes]
        if faltan:
            problemas += 1
            print(f"{FAIL} faltan matviews: {', '.join(faltan)} "
                  "→ aplicar sql/vistas_dashboard.sql y REFRESH")
        else:
            cur.execute("SELECT count(*) FROM proyecto.mv_acc_anio_pais")
            n = cur.fetchone()[0]
            if n == 0:
                problemas += 1
                print(f"{FAIL} mv_acc_anio_pais existe pero está VACÍA → REFRESH MATERIALIZED VIEW")
            else:
                cur.execute("SELECT pais, sum(total) FROM proyecto.mv_acc_anio_pais GROUP BY pais ORDER BY 1")
                tot = cur.fetchall()
                resumen = " · ".join(f"{p}={int(t):,}" for p, t in tot)
                print(f"{OK} 8 matviews presentes · mv_acc_anio_pais: {resumen}")

        # indicador_who: ¿esquema que espera local (indicador_cod/sexo/valor)?
        cur.execute("""SELECT column_name FROM information_schema.columns
                       WHERE table_schema='proyecto' AND table_name='indicador_who'""")
        cols = {r[0] for r in cur.fetchall()}
        if not cols:
            problemas += 1
            print(f"{FAIL} no existe proyecto.indicador_who")
        elif {"indicador_cod", "sexo", "valor"}.issubset(cols):
            cur.execute("""SELECT count(*) FROM proyecto.indicador_who
                           WHERE indicador_cod='SA_0000001688' AND sexo='TOTAL'""")
            nw = cur.fetchone()[0]
            estado = OK if nw else WARN
            print(f"{estado} indicador_who esquema OK (indicador_cod/sexo/valor) · "
                  f"filas SA_0000001688/TOTAL = {nw}"
                  + ("" if nw else "  → página WHO saldrá vacía hasta cargar el indicador"))
            if not nw:
                problemas += 1
        else:
            problemas += 1
            print(f"{FAIL} indicador_who con OTRO esquema (cols: {sorted(cols)}). "
                  "La query WHO de local espera indicador_cod/sexo/valor → adaptar o migrar.")
        conn.close()
    except Exception as e:
        problemas += 1
        print(f"{FAIL} PostgreSQL:", repr(e)[:200])

    # ── 2. MongoDB: colección + 2dsphere (Q9) ───────────────────────────────
    try:
        cli = get_mongo_client(serverSelectionTimeoutMS=8000)
        coll = cli[MONGO_DB]["accidentes"]
        n = coll.estimated_document_count()
        idx = coll.index_information()
        tiene_2d = any("2dsphere" in str(v.get("key", "")) for v in idx.values())
        estado = OK if tiene_2d else WARN
        print(f"{estado} Mongo accidentes ≈ {n:,} docs · índice 2dsphere: "
              + ("sí" if tiene_2d else "NO (Q9 $geoNear degradará)"))
        cli.close()
    except Exception as e:
        problemas += 1
        print(f"{FAIL} MongoDB:", repr(e)[:200])

    print("\nRESULT:", "PRE-FLIGHT OK" if problemas == 0 else f"{problemas} problema(s) — revisar antes de desplegar")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
