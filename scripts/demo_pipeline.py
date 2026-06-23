"""
demo_pipeline.py - Mini-pipeline ETL para la DEFENSA (demostracion en vivo).
Proyecto LIDIA - Grupo 04 - UTEC ITR Norte 2026

OBJETIVO
--------
Ejecutar el pipeline REAL (extract -> transform -> load) sobre un dataset crudo
diminuto y controlado, en SEGUNDOS, para demostrar en vivo sin esperar los ~75 min
de la carga completa de produccion:

  1. INSERCION DE UN NUEVO DATO CRUDO  -> filas validas se cargan en PostgreSQL.
  2. CARGA INCREMENTAL (UPSERT)        -> usa el loader real cargar_pais() y
                                          registra una corrida en proyecto.cdc_control.
  3. RECHAZO POR EL ETL                -> filas invalidas (fecha/coords) van a
                                          proyecto.rechazados con su motivo.
  4. IDEMPOTENCIA                      -> re-ejecutar NO duplica (0 nuevos / N modif).

Reutiliza las funciones REALES del proyecto (no es una simulacion):
    etl.transform.transformer.transformar_uruguay
    etl.load.loader_postgres.cargar_pais

USO (desde la raiz del repo, con el stack docker arriba):
    python scripts/demo_pipeline.py                 # carga el dataset de demo
    python scripts/demo_pipeline.py --ruta otro.csv # otro CSV en formato UNASEV
    python scripts/demo_pipeline.py --limpiar       # borra SOLO las filas de demo y sale

Requisitos: PostgreSQL accesible en localhost:5432 (config/.env.local, APP_ENV=local).
Todas las filas de demo quedan marcadas con el texto "(DEMO DEFENSA)" en
tipo_accidente, asi que la limpieza es trivial y NO toca datos de produccion.
"""
import sys
import argparse
from pathlib import Path

import pandas as pd

# Bootstrap: raiz del repo en sys.path (este archivo esta en scripts/).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config import get_pg_conn  # noqa: E402
from etl.transform.transformer import transformar_uruguay  # noqa: E402
from etl.load.loader_postgres import cargar_pais  # noqa: E402

MARCADOR = "(DEMO DEFENSA)"
RUTA_DEFAULT = _ROOT / "docs" / "demo_defensa" / "datasets" / "demo_uy_nuevos.csv"
ID_FUENTE_UY = 1


def _contar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def _limpiar_demo(conn):
    """Borra SOLO las filas marcadas con (DEMO DEFENSA). No toca produccion."""
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto.accidentes WHERE tipo_accidente LIKE %s",
                (f"%{MARCADOR}%",))
    n_acc = cur.rowcount
    cur.execute("DELETE FROM proyecto.rechazados WHERE datos_raw LIKE %s",
                (f"%{MARCADOR}%",))
    n_rech = cur.rowcount
    cur.execute("DELETE FROM proyecto.cdc_control WHERE tabla_destino = %s",
                ("accidentes_uy_demo",))
    n_cdc = cur.rowcount
    conn.commit()
    cur.close()
    print(f"  Limpieza demo: {n_acc} accidentes + {n_rech} rechazados + {n_cdc} cdc_control eliminados")


def _insertar_rechazados(conn, rech_df):
    """Inserta las filas rechazadas en proyecto.rechazados (sin borrar el historial
    de produccion). Idempotente: primero borra las de demo, luego reinserta."""
    cur = conn.cursor()
    cur.execute("DELETE FROM proyecto.rechazados WHERE datos_raw LIKE %s", (f"%{MARCADOR}%",))
    for _, row in rech_df.iterrows():
        cur.execute(
            "INSERT INTO proyecto.rechazados (motivo_rechazo, datos_raw) VALUES (%s, %s)",
            (str(row.get("motivo_rechazo", "Desconocido"))[:100], str(row.to_dict())[:500]),
        )
    conn.commit()
    cur.close()


def _registrar_cdc(conn, registros_nuevos, registros_modif):
    """Registra la corrida incremental en proyecto.cdc_control (esquema init.sql)."""
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO proyecto.cdc_control
               (tabla_destino, registros_nuevos, registros_modificados, modo_carga, estado)
           VALUES (%s, %s, %s, 'incremental', 'ok')""",
        ("accidentes_uy_demo", int(registros_nuevos), int(registros_modif)),
    )
    conn.commit()
    cur.close()


def main():
    ap = argparse.ArgumentParser(description="Mini-ETL de demostracion (defensa LIDIA)")
    ap.add_argument("--ruta", default=str(RUTA_DEFAULT), help="CSV crudo en formato UNASEV")
    ap.add_argument("--limpiar", action="store_true", help="Borra las filas de demo y sale")
    args = ap.parse_args()

    conn = get_pg_conn()

    if args.limpiar:
        print("=" * 64)
        print(" LIMPIEZA DE DATOS DE DEMO")
        print("=" * 64)
        _limpiar_demo(conn)
        conn.close()
        return

    print("=" * 64)
    print(" MINI-PIPELINE ETL - DEMOSTRACION EN VIVO (defensa LIDIA)")
    print("=" * 64)

    # --- Estado ANTES ---
    cur = conn.cursor()
    total_antes = _contar(cur, "SELECT COUNT(*) FROM proyecto.accidentes")
    demo_antes = _contar(cur, "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente LIKE %s",
                         (f"%{MARCADOR}%",))
    cur.close()
    print(f"\n[ANTES]  accidentes en BD: {total_antes:,}  | de los cuales DEMO: {demo_antes}")

    # --- 1. EXTRACT (lee el CSV crudo tal cual hace el extractor de UNASEV) ---
    print(f"\n[1] EXTRACT  -> {args.ruta}")
    df = pd.read_csv(args.ruta, sep=",", encoding="utf-8")
    # Coercion numerica de coordenadas (en Docker pandas lo hace solo; el host con
    # pandas 3 lee la celda vacia como texto -> forzamos a NaN para igualar comportamiento).
    df["X"] = pd.to_numeric(df["X"], errors="coerce")
    df["Y"] = pd.to_numeric(df["Y"], errors="coerce")
    df["pais"] = "Uruguay"
    print(f"    Filas crudas leidas: {len(df)}")

    # --- 2. TRANSFORM (funcion REAL del proyecto) ---
    print("\n[2] TRANSFORM  -> transformar_uruguay() [codigo real del ETL]")
    ok, rech = transformar_uruguay(df)
    print(f"    Validas: {len(ok)}  |  Rechazadas: {len(rech)}")
    if len(rech):
        for _, r in rech.iterrows():
            print(f"      - RECHAZO: {r['motivo_rechazo']}")

    # --- 3. LOAD (UPSERT real por clave natural) ---
    print("\n[3] LOAD  -> cargar_pais() UPSERT por clave_natural [codigo real del ETL]")
    nuevos, errores = cargar_pais(conn, ok, ID_FUENTE_UY)
    # cargar_pais imprime su propio resumen (nuevos vs modificados).

    # --- 3b. Rechazados + registro CDC ---
    if len(rech):
        _insertar_rechazados(conn, rech)
    # nuevos = total upsertados; aproximamos nuevos/modif via conteo de demo antes/despues.
    cur = conn.cursor()
    demo_despues = _contar(cur, "SELECT COUNT(*) FROM proyecto.accidentes WHERE tipo_accidente LIKE %s",
                           (f"%{MARCADOR}%",))
    total_despues = _contar(cur, "SELECT COUNT(*) FROM proyecto.accidentes")
    cur.close()
    altas = demo_despues - demo_antes
    modificados = max(nuevos - altas, 0)
    _registrar_cdc(conn, altas, modificados)

    # --- Resumen ---
    print("\n" + "=" * 64)
    print(" RESUMEN")
    print("=" * 64)
    print(f"  Total accidentes:   {total_antes:,}  ->  {total_despues:,}  (+{total_despues - total_antes})")
    print(f"  Filas DEMO en BD:   {demo_antes}  ->  {demo_despues}")
    print(f"  Altas nuevas:       {altas}")
    print(f"  Modificadas (upsert):{modificados}   <- en 2da corrida idempotente esto sube y altas=0")
    print(f"  Rechazadas:         {len(rech)}  (ver proyecto.rechazados)")
    print(f"  Registro CDC:       1 fila incremental en proyecto.cdc_control (tabla_destino=accidentes_uy_demo)")
    print("\n  Para revertir todo:  python scripts/demo_pipeline.py --limpiar")
    print("=" * 64)

    conn.close()


if __name__ == "__main__":
    main()
