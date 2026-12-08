"""Acompanhar: registro de eventos (o que mudou nos dados, por dia), feeds RSS, resumo por e-mail e assinaturas."""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "scripts"))   # nucleo.identidades ainda importa módulos de scripts/

SITE_URL = "https://minha-bancada.pages.dev"   # endereço do site nos links de feeds e e-mails (sem barra final)
