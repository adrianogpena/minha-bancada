from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, model_validator


class Registro(BaseModel):
    """Registro de uma fonte: `fonte_id` + `id_fonte` o identificam; `url` é o link que a pessoa abre para conferir."""

    model_config = ConfigDict(extra="forbid")
    ENTIDADE: ClassVar[str] = "registro"

    fonte_id: str
    id_fonte: str
    url: str | None = None
    ano: int | None = None
    detalhes: dict[str, Any] = {}

    @property
    def chave(self) -> str:
        return f"{self.fonte_id}|{self.id_fonte}"

    @model_validator(mode="after")
    def _ano_da_data(self):
        data = self.__dict__.get("data")
        if self.ano is None and isinstance(data, str) and data[:4].isdigit():
            self.ano = int(data[:4])
        return self
