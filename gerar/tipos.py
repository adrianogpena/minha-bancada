"""python -m gerar.tipos: gera site/assets/tipos.d.ts a partir dos esquemas de nucleo.esquemas (uma interface por classe)."""
import sys
from pathlib import Path

from pydantic import BaseModel

from nucleo import esquemas

SAIDA = Path(__file__).resolve().parent.parent / "site" / "assets" / "tipos.d.ts"
SIMPLES = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}


def classes() -> list[type[BaseModel]]:
    achadas = [v for v in vars(esquemas).values() if isinstance(v, type) and issubclass(v, BaseModel)]
    return sorted(achadas, key=lambda c: c.__name__)


def tipo_ts(esquema: dict) -> str:
    if "$ref" in esquema:
        return esquema["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in esquema:
        partes = list(dict.fromkeys(tipo_ts(e) for e in esquema["anyOf"]))
        return "unknown" if "unknown" in partes else " | ".join(partes)
    if "enum" in esquema or "const" in esquema:
        valores = esquema.get("enum", [esquema.get("const")])
        return " | ".join(f'"{v}"' if isinstance(v, str) else str(v) for v in valores)
    tipo = esquema.get("type")
    if tipo in SIMPLES:
        return SIMPLES[tipo]
    if tipo == "array":
        item = tipo_ts(esquema.get("items", {}))
        return f"({item})[]" if " | " in item else f"{item}[]"
    if tipo == "object":
        valor = esquema.get("additionalProperties")
        return f"Record<string, {tipo_ts(valor) if isinstance(valor, dict) else 'unknown'}>"
    return "unknown"


def gerar() -> str:
    linhas = ["// Gerado por `python -m gerar.tipos` a partir de nucleo/esquemas; não edite à mão."]
    for classe in classes():
        esquema = classe.model_json_schema()
        obrigatorios = set(esquema.get("required", []))
        linhas += ["", f"export interface {classe.__name__} {{"]
        linhas += [f"  {campo}{'' if campo in obrigatorios else '?'}: {tipo_ts(e)};" for campo, e in esquema["properties"].items()]
        linhas.append("}")
    return "\n".join(linhas) + "\n"


def main() -> int:
    SAIDA.write_text(gerar(), encoding="utf-8", newline="\n")
    print(f"{SAIDA}: {len(classes())} interfaces")
    return 0


if __name__ == "__main__":
    sys.exit(main())
