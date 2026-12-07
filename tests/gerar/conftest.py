import sys

# scripts/gerar.py (ainda vivo até o g59) tem o mesmo nome do pacote gerar/ e vem antes no sys.path
_guardado = list(sys.path)
sys.path[:] = [p for p in sys.path if not p.replace("\\", "/").rstrip("/").endswith("/scripts")]
for _nome in [n for n in sys.modules if n == "gerar" or n.startswith("gerar.")]:
    del sys.modules[_nome]
import gerar  # noqa: E402,F401
sys.path[:] = _guardado
