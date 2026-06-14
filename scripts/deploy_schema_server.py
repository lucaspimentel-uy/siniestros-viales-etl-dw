r"""
deploy_schema_server.py — Aplica el esquema nuevo en el server UTEC SIN psql.

El server institucional no tiene cliente `psql` (ni `apt` operativo), pero sí
Python + psycopg2 (los usa el ETL). Este script:
  1. Conecta como superusuario `grp04`.
  2. DROP SCHEMA proyecto CASCADE (recreación acordada).
  3. Ejecuta sql/init.sql, sql/02_roles.sql, sql/ddl_indicador_who.sql y
     sql/vistas_dashboard.sql, traduciendo los meta-comandos de psql
     (\if / \else / \set / \endif y variables :"var") que psycopg2 no entiende.

Ejecuta sentencia por sentencia (respeta bloques $$...$$) y tolera errores por
sentencia, así un fallo aislado (p. ej. crear `replicator` sin ser superusuario
pleno) no aborta el resto.

Uso (desde /app, en la terminal de Jupyter):
    PGPASSWORD=<clave de grp04> python scripts/deploy_schema_server.py
"""
import os
import re
import sys

import psycopg2

PGHOST = os.getenv("PGHOST", "10.200.245.40")
PGPORT = int(os.getenv("PGPORT", "15435"))
PGDB   = os.getenv("PGDATABASE", "grp04db")
PGUSER = os.getenv("PGUSER", "grp04")
PGPASS = os.getenv("PGPASSWORD")
if not PGPASS:
    sys.exit("ERROR: definí PGPASSWORD con la clave del superusuario grp04.\n"
             "  Ej: PGPASSWORD=xxxx python scripts/deploy_schema_server.py")

# Sustituye las variables psql :"var" por su valor en el server (usuarios de
# local creados por 02_roles.sql: roles etl_writer / lector; BD grp04db).
SUBST = {
    ':"dbname"':    "grp04db",
    ':"etl_role"':  "etl_writer",
    ':"read_role"': "lector",
}

ARCHIVOS = [
    "sql/init.sql",
    "sql/02_roles.sql",
    "sql/ddl_indicador_who.sql",
    "sql/vistas_dashboard.sql",
]


def limpiar_sql(path):
    """Lee un .sql y quita meta-comandos psql (líneas que empiezan con '\\')
    y sustituye las variables :"var"."""
    lineas = []
    with open(path, encoding="utf-8") as fh:
        for linea in fh:
            if linea.lstrip().startswith("\\"):   # \if \else \set \endif → psql-only
                continue
            for k, v in SUBST.items():
                linea = linea.replace(k, v)
            lineas.append(linea)
    return "".join(lineas)


def split_sql(sql):
    """Divide en sentencias por ';' de nivel superior, respetando bloques
    dollar-quoted ($$...$$ o $tag$...$tag$) y strings entre comillas simples."""
    stmts, buf, i, n = [], [], 0, len(sql)
    dollar = None
    while i < n:
        if dollar:
            if sql.startswith(dollar, i):
                buf.append(dollar); i += len(dollar); dollar = None
            else:
                buf.append(sql[i]); i += 1
            continue
        # Comentarios: se copian tal cual SIN tokenizar su contenido (pueden
        # tener ' ; $ etc. que romperían el parser). Es la causa de bugs sutiles.
        if sql.startswith("--", i):
            j = sql.find("\n", i); j = n if j == -1 else j
            buf.append(sql[i:j]); i = j; continue
        if sql.startswith("/*", i):
            j = sql.find("*/", i); j = n if j == -1 else j + 2
            buf.append(sql[i:j]); i = j; continue
        m = re.match(r"\$[A-Za-z0-9_]*\$", sql[i:])
        if m:
            dollar = m.group(0); buf.append(dollar); i += len(dollar); continue
        ch = sql[i]
        if ch == "'":
            buf.append(ch); i += 1
            while i < n:
                buf.append(sql[i])
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        buf.append(sql[i + 1]); i += 2; continue
                    i += 1; break
                i += 1
            continue
        if ch == ";":
            stmts.append("".join(buf).strip()); buf = []; i += 1; continue
        buf.append(ch); i += 1
    if "".join(buf).strip():
        stmts.append("".join(buf).strip())

    def tiene_sql(s):
        # Mantiene la sentencia si tiene SQL real (aunque empiece con comentarios
        # '-- ...'); descarta solo los fragmentos que son puro comentario/espacio.
        return any(ln.strip() and not ln.strip().startswith("--")
                   for ln in s.splitlines())

    return [s for s in stmts if tiene_sql(s)]


def main():
    # Salida a prueba de locale (Windows cp1252 / server sin UTF-8): no crashea
    # al imprimir caracteres no-ASCII que vengan en mensajes de error del SQL.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    conn = psycopg2.connect(host=PGHOST, port=PGPORT, dbname=PGDB,
                            user=PGUSER, password=PGPASS)
    conn.autocommit = True
    cur = conn.cursor()
    print(f"[OK] Conectado a {PGUSER}@{PGHOST}:{PGPORT}/{PGDB}\n")

    print("DROP SCHEMA proyecto CASCADE ...")
    cur.execute("DROP SCHEMA IF EXISTS proyecto CASCADE;")

    total_ok = total_err = 0
    for archivo in ARCHIVOS:
        sql = limpiar_sql(archivo)
        sentencias = split_sql(sql)
        ok = err = 0
        print(f"\n== {archivo}  ({len(sentencias)} sentencias)")
        for st in sentencias:
            try:
                cur.execute(st)
                ok += 1
            except Exception as exc:
                err += 1
                resumen = " ".join(st.split())[:70]
                print(f"   [ERROR] {exc.__class__.__name__}: {str(exc).strip()[:120]}")
                print(f"       en: {resumen}...")
        print(f"   -> {ok} OK | {err} con error")
        total_ok += ok; total_err += err

    cur.close(); conn.close()
    print(f"\n{'='*50}\nEsquema aplicado. Total: {total_ok} OK | {total_err} errores.")
    if total_err:
        print("   Revisá los errores de arriba. El bloque 'replicator' de 02_roles "
              "puede fallar si grp04 no es superusuario pleno — es IGNORABLE "
              "(no se usa réplica WAL en el server).")


if __name__ == "__main__":
    main()
