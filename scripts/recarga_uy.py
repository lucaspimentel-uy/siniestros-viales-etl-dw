"""
recarga_uy.py — Recarga SOLO Uruguay con el encoding corregido (UTF-8).

CONTEXTO
--------
`etl/extract/extractor.py` leía `uru_siniestros_unificado.csv` (que es UTF-8 real:
"COLISIÓN" son los bytes C3 93) como `latin-1`, lo que producía doble codificación
/ mojibake en `tipo_accidente` (191.216 filas) y `municipio` (ej. "COLISIÃ\x93N",
"BAÃ\x91ADO"). Ya se corrigió el encoding en `extraer_uruguay()`.

POR QUÉ BORRAR + RECARGAR (y no UPSERT a secas)
-----------------------------------------------
La `clave_natural` de UY = md5('1|' + concatenación de las columnas CRUDAS), que
incluyen `Tipo de Siniestro` y `Localidad` con acentos. Al leer el CSV en UTF-8,
esas cadenas cambian → la clave_natural cambia → un UPSERT por clave_natural
NO encontraría las filas viejas y crearía DUPLICADOS. Por eso primero se BORRAN
las filas de Uruguay (PG: id_fuente=1 + ubicacion pais='Uruguay'; Mongo:
pais='Uruguay') y se recarga de cero con el código REAL del ETL.

ALCANCE / SEGURIDAD
-------------------
· NO toca Brasil ni España (ni sus dimensiones).
· `condicion_climatica` está vacía en local → no hay `id_clima` que preservar.
· Usa las funciones reales: extraer_uruguay / transformar_uruguay / cargar_pais /
  cargar_pais_mongo. Idempotente: re-ejecutarlo deja el mismo estado final.

USO (desde la raíz del repo, stack docker arriba, APP_ENV=local):
    python scripts/recarga_uy.py
"""
import sys
import time
from pathlib import Path

# Bootstrap: raíz del repo en sys.path (este archivo está en scripts/).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import get_pg_conn, get_mongo_client, MONGO_DB  # noqa: E402
from etl.extract.extractor import extraer_uruguay  # noqa: E402
from etl.transform.transformer import transformar_uruguay  # noqa: E402
from etl.load.loader_postgres import cargar_pais, refrescar_matviews  # noqa: E402
from etl.load.loader_mongo import cargar_pais_mongo  # noqa: E402

ID_FUENTE_UY = 1
MOJIBAKE_RE = r"[ÃÂ]"  # patrón típico de doble codificación latin-1↔utf-8


def _scalar(cur, sql, params=None):
    cur.execute(sql, params or ())
    return cur.fetchone()[0]


def main():
    print("=" * 68)
    print(" RECARGA URUGUAY — encoding corregido (UTF-8)")
    print("=" * 68)

    # ── Estado ANTES (PostgreSQL) ──────────────────────────────────────────
    conn = get_pg_conn()
    cur = conn.cursor()
    uy_antes = _scalar(cur,
        "SELECT COUNT(*) FROM proyecto.accidentes WHERE id_fuente=%s", (ID_FUENTE_UY,))
    moji_antes = _scalar(cur, """
        SELECT COUNT(*) FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
        WHERE u.pais='Uruguay' AND a.tipo_accidente ~ %s""", (MOJIBAKE_RE,))
    total_antes = _scalar(cur, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur.close()
    print(f"\n[ANTES] accidentes UY: {uy_antes:,}  | con mojibake: {moji_antes:,}"
          f"  | total BD: {total_antes:,}")

    # ── 1. EXTRACT (encoding corregido) + TRANSFORM ────────────────────────
    print("\n[1] EXTRACT + TRANSFORM Uruguay (código real del ETL)")
    t0 = time.perf_counter()
    df_raw = extraer_uruguay()
    if df_raw is None or len(df_raw) == 0:
        print("❌ No se pudo leer el CSV de Uruguay. Abortando (no se borró nada).")
        conn.close()
        sys.exit(1)
    df_uy, rech_uy = transformar_uruguay(df_raw)
    print(f"    crudas: {len(df_raw):,}  | válidas: {len(df_uy):,}  | rechazadas: {len(rech_uy):,}"
          f"  ({time.perf_counter()-t0:.1f}s)")

    # ── 2. BORRAR Uruguay en PostgreSQL (accidentes → ubicacion) ───────────
    print("\n[2] DELETE Uruguay en PostgreSQL (accidentes + ubicacion)")
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto.accidentes WHERE id_fuente=%s", (ID_FUENTE_UY,))
    del_acc = cur.rowcount
    cur.execute("DELETE FROM proyecto.ubicacion WHERE pais='Uruguay'")
    del_ub = cur.rowcount
    conn.commit()
    cur.close()
    print(f"    borrados: {del_acc:,} accidentes + {del_ub:,} ubicaciones")

    # ── 3. LOAD PostgreSQL (UPSERT real; ahora todo son altas) ─────────────
    print("\n[3] LOAD PostgreSQL — cargar_pais() UPSERT por clave_natural")
    t0 = time.perf_counter()
    ins_uy, err_uy = cargar_pais(conn, df_uy, ID_FUENTE_UY)
    print(f"    upsertados: {ins_uy:,}  | errores: {err_uy}  ({time.perf_counter()-t0:.1f}s)")

    # ── 4. MongoDB: borrar UY y recargar ───────────────────────────────────
    print("\n[4] MongoDB — DELETE pais='Uruguay' + recarga")
    client = get_mongo_client(serverSelectionTimeoutMS=8000)
    db = client[MONGO_DB]
    del_m = db.accidentes.delete_many({"pais": "Uruguay"}).deleted_count
    print(f"    borrados Mongo: {del_m:,}")
    t0 = time.perf_counter()
    ins_m, err_m = cargar_pais_mongo(db, df_uy, "uruguay", ID_FUENTE_UY)
    print(f"    upsertados Mongo: {ins_m:,}  | errores: {err_m}  ({time.perf_counter()-t0:.1f}s)")

    # ── 5. Refrescar matviews del dashboard ────────────────────────────────
    print("\n[5] REFRESH matviews")
    refrescar_matviews(conn)

    # ── 6. VERIFICACIÓN ────────────────────────────────────────────────────
    print("\n[6] VERIFICACIÓN post-recarga")
    cur = conn.cursor()
    uy_desp = _scalar(cur, "SELECT COUNT(*) FROM proyecto.accidentes WHERE id_fuente=%s", (ID_FUENTE_UY,))
    moji_desp = _scalar(cur, """
        SELECT COUNT(*) FROM proyecto.accidentes a
        JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
        WHERE u.pais='Uruguay' AND a.tipo_accidente ~ %s""", (MOJIBAKE_RE,))
    total_desp = _scalar(cur, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur.execute("""
        SELECT a.tipo_accidente, COUNT(*) n
        FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
        WHERE u.pais='Uruguay' AND a.tipo_accidente IS NOT NULL
        GROUP BY a.tipo_accidente ORDER BY n DESC LIMIT 6""")
    muestra = cur.fetchall()
    cur.close()
    conn.close()

    moji_mongo = db.accidentes.count_documents({"pais": "Uruguay", "tipo_accidente": {"$regex": MOJIBAKE_RE}})
    client.close()

    print(f"    PG  accidentes UY: {uy_antes:,} → {uy_desp:,}  | total BD: {total_antes:,} → {total_desp:,}")
    print(f"    PG  mojibake UY:   {moji_antes:,} → {moji_desp:,}   (objetivo 0)")
    print(f"    Mongo mojibake UY: {moji_mongo:,}   (objetivo 0)")
    print("    Muestra de tipos UY (deberían tener acentos correctos):")
    for t, n in muestra:
        print(f"      {n:>8,}  {t}")

    ok = (moji_desp == 0 and moji_mongo == 0)
    print("\n" + ("✅ RECARGA OK — sin mojibake en UY." if ok
                  else "⚠️  Quedó mojibake — revisar."))
    print("=" * 68)
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
