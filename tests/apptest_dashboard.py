"""
apptest_dashboard.py — Verificación de render del dashboard vía Streamlit AppTest.

Renderiza cada una de las 11 secciones y asegura que no se lancen excepciones de
código. Portable LOCAL ↔ SERVIDOR: NO hardcodea credenciales ni rutas absolutas;
las conexiones las resuelve `config.py` según el entorno (variables de sistema /
`config/.env.<APP_ENV>`). En el servidor basta `APP_ENV=server`; en local, exportar
las variables PG_*/MONGO_URI del entorno de pruebas.

Gotcha: la navbar (streamlit-option-menu) es un componente custom y en AppTest
devuelve siempre el `default_index` (no navega). Por eso se monkeypatchea
`ui.render_navbar` para forzar cada sección antes de cada corrida.

Uso:
    APP_ENV=server python tests/apptest_dashboard.py            # las 11 páginas
    python tests/apptest_dashboard.py Resumen MongoDB           # solo algunas
"""
import sys
import time
from pathlib import Path

# Bootstrap: raíz del repo (para `config`) y el dir del dashboard (para `ui`/`app`).
# El dir puede ser `dashboard/` (local) o `streamlit/` (server): se autodetecta.
_ROOT = Path(__file__).resolve().parent.parent
_DASH = next((_ROOT / d for d in ("dashboard", "streamlit") if (_ROOT / d / "app.py").exists()),
             _ROOT / "dashboard")
for _p in (str(_DASH), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ui  # noqa: E402  pre-import para que el monkeypatch persista (sys.modules)
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(_DASH / "app.py")

# Etiquetas cortas en el orden del dict NAV de app.py (corta → canónica vía NAV).
PAGINAS = ["Resumen", "Evolución", "Comparativa", "Gravedad", "Tipos",
           "Geográfica", "Clima", "COVID-19", "WHO/Alcohol", "MongoDB", "Calidad"]


def _ascii(s):
    return s.encode("ascii", "replace").decode("ascii")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    wanted = sys.argv[1:]
    fails = 0
    for label in PAGINAS:
        if wanted and not any(w.lower() in label.lower() for w in wanted):
            continue
        # Forzar la sección: render_navbar devuelve la etiqueta corta; app la mapea con NAV.
        ui.render_navbar = (lambda lbl: (lambda *a, **k: lbl))(label)
        at = AppTest.from_file(APP, default_timeout=300)
        t0 = time.perf_counter()
        at.run()
        dt = time.perf_counter() - t0
        excs = list(at.exception)
        errs = [e.value for e in at.error] if hasattr(at, "error") else []
        if excs or errs:
            fails += 1
            print(f"[FAIL] {_ascii(label)}  ({dt:.1f}s)")
            for e in excs:
                print("   exception:", repr(e.value)[:400])
            for e in errs:
                print("   st.error :", _ascii(str(e))[:400])
        else:
            print(f"[ OK ] {_ascii(label)}  ({dt:.1f}s)")

    print("\nRESULT:", "ALL PASS" if fails == 0 else f"{fails} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
