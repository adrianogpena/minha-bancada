import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parent.parent
WORKFLOWS = RAIZ / ".github" / "workflows"


def _achar_bash():
    candidatos = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidatos.append(Path(base) / "Git" / "bin" / "bash.exe")
            candidatos.append(Path(base) / "Programs" / "Git" / "bin" / "bash.exe")
    for c in candidatos:
        if c.exists():
            return str(c)
    achado = shutil.which("bash")
    if achado and "system32" not in achado.lower():
        return achado
    return None


def _posix(caminho):
    texto = Path(caminho).as_posix()
    m = re.match(r"^([A-Za-z]):/(.*)$", texto)
    return f"/{m.group(1).lower()}/{m.group(2)}" if m else texto


BASH = _achar_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="bash (Git Bash) não encontrado")

SHIMS = {
    "gh": r'''#!/bin/bash
echo "gh $*" >> "$LOG"
case "$*" in
  "run view"*jobs*) var="SENT_$3"; echo "${!var:-0}";;
  "run list"*conclusion*) printf '%s\n' $RUNS;;
  "issue list"*) echo "$ISSUE";;
esac
exit 0
''',
    "python": r'''#!/bin/bash
echo "python $*" >> "$LOG"
[ -n "$PY_OUT" ] && printf '%b' "$PY_OUT"
exit 0
''',
    "date": '''#!/bin/bash
if [ "$1 $2" = "-u +%H" ]; then echo "$FAKE_HORA"; exit 0; fi
exec /usr/bin/date "$@"
''',
}


def _passo(arquivo, prefixo, substituicoes=None):
    dados = yaml.safe_load((WORKFLOWS / arquivo).read_text(encoding="utf-8"))
    achados = []
    for job in dados["jobs"].values():
        for passo in job["steps"]:
            if passo.get("name", "").startswith(prefixo) and "run" in passo:
                achados.append(passo["run"])
    assert len(achados) == 1, (arquivo, prefixo, len(achados))
    corpo = achados[0]
    for chave, valor in (substituicoes or {}).items():
        corpo = corpo.replace(chave, valor)
    assert "${{" not in corpo
    return corpo


class Ambiente:
    def __init__(self, tmp_path):
        self.dir = tmp_path
        self.trab = tmp_path / "trab"
        self.rt = tmp_path / "rt"
        self.bin = tmp_path / "bin"
        for d in (self.trab, self.rt, self.bin):
            d.mkdir()
        for nome, texto in SHIMS.items():
            (self.bin / nome).write_bytes(texto.encode("utf-8"))
            (self.bin / nome).chmod(0o755)
        self.log = tmp_path / "log.txt"
        self.log.write_text("")
        self.saida = tmp_path / "output.txt"
        self.saida.write_text("")

    def rodar(self, corpo, **env):
        e = dict(os.environ)
        e.update({
            "LOG": self.log.as_posix(),
            "RUNNER_TEMP": self.rt.as_posix(),
            "GITHUB_OUTPUT": self.saida.as_posix(),
            "GITHUB_RUN_ID": "99",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r",
        })
        for chave in ("SMTP_HOST", "ASSINANTES_URL", "DIA", "ISSUE"):
            e.pop(chave, None)
        e.update({k: str(v) for k, v in env.items()})
        return subprocess.run(
            [BASH, "-e", "-c", f'export PATH="{_posix(self.bin)}:$PATH"; ' + corpo], cwd=self.trab, env=e,
            capture_output=True, text=True, encoding="utf-8",
        )

    def linhas(self):
        return self.log.read_text(encoding="utf-8").splitlines()

    def texto(self):
        return self.log.read_text(encoding="utf-8")

    def comandos(self, prefixo):
        return [l for l in self.linhas() if l.startswith(prefixo)]


@pytest.fixture
def amb(tmp_path):
    return Ambiente(tmp_path)


@pytest.mark.parametrize("prefixo,modulo,segredos", [
    ("Enviar resumo do que mudou", "acompanhar.email", {"SMTP_HOST": "h"}),
    ("Enviar avisos aos assinantes", "acompanhar.assinaturas", {"SMTP_HOST": "h", "ASSINANTES_URL": "u"}),
])
class TestEnvioDiario:
    def test_sem_segredos_pula(self, amb, prefixo, modulo, segredos):
        r = amb.rodar(_passo("atualizar.yml", prefixo))
        assert r.returncode == 0, r.stderr
        assert "pulando" in r.stdout
        assert amb.comandos("python") == []

    def test_com_segredos_envia(self, amb, prefixo, modulo, segredos):
        r = amb.rodar(_passo("atualizar.yml", prefixo), **segredos)
        assert r.returncode == 0, r.stderr
        assert amb.comandos("python") == [f"python -m {modulo} --enviar"]


CONF = "Mandar as confirmações pendentes"


def test_confirmacoes_sem_segredos_pula(amb):
    r = amb.rodar(_passo("confirmacoes.yml", CONF))
    assert r.returncode == 0, r.stderr
    assert "pulando" in r.stdout
    assert amb.comandos("python") == []
    assert amb.saida.read_text() == ""


def test_confirmacoes_enviadas_marcam_a_saida(amb):
    r = amb.rodar(_passo("confirmacoes.yml", CONF), SMTP_HOST="h", ASSINANTES_URL="u",
                  PY_OUT="Enviados: 3\n")
    assert r.returncode == 0, r.stderr
    assert amb.comandos("python") == ["python -m acompanhar.assinaturas --so-confirmacoes --enviar"]
    assert amb.saida.read_text().strip() == "enviou=sim"


def test_confirmacoes_nenhuma_enviada_nao_marca(amb):
    r = amb.rodar(_passo("confirmacoes.yml", CONF), SMTP_HOST="h", ASSINANTES_URL="u",
                  PY_OUT="Enviados: 0\n")
    assert r.returncode == 0, r.stderr
    assert amb.saida.read_text() == ""


APAGAR = "Apagar as execuções sem envio"


def test_apagar_fora_das_23h_nao_consulta_nada(amb):
    r = amb.rodar(_passo("confirmacoes.yml", APAGAR), FAKE_HORA="10", RUNS="1 2")
    assert r.returncode == 0, r.stderr
    assert amb.comandos("gh") == []


def test_apagar_remove_so_execucoes_sem_envio(amb):
    r = amb.rodar(_passo("confirmacoes.yml", APAGAR), FAKE_HORA="23", RUNS="1 2", SENT_2=1)
    assert r.returncode == 0, r.stderr
    assert amb.comandos("gh run delete") == ["gh run delete 1"]


ISSUE_PASSO = "Abrir ou atualizar issue"


def test_issue_contrato_sem_resumo_usa_texto_padrao_e_cria(amb):
    r = amb.rodar(_passo("contratos.yml", ISSUE_PASSO), RESUMO=amb.rt / "nao-existe.md")
    assert r.returncode == 0, r.stderr
    texto = amb.texto()
    assert "gh issue create --title Contrato de API externa quebrou" in texto
    assert "A verificação falhou antes de gerar o resumo" in texto
    assert "https://github.com/o/r/actions/runs/99" in texto
    assert amb.comandos("gh issue comment") == []


def test_issue_contrato_existente_recebe_comentario_com_o_resumo(amb):
    resumo = amb.rt / "contrato.md"
    resumo.write_text("API X mudou", encoding="utf-8")
    r = amb.rodar(_passo("contratos.yml", ISSUE_PASSO), RESUMO=resumo, ISSUE=5)
    assert r.returncode == 0, r.stderr
    texto = amb.texto()
    assert "gh issue comment 5 --body API X mudou" in texto
    assert "A verificação falhou" not in texto
    assert amb.comandos("gh issue create") == []


AVISOS = "Avisos aos assinantes (sem enviar"


def test_avisos_sem_enviar_sem_segredo_pula(amb):
    r = amb.rodar(_passo("testar-avisos.yml", AVISOS))
    assert r.returncode == 0, r.stderr
    assert "pulando" in r.stdout
    assert amb.comandos("python") == []


@pytest.mark.parametrize("dia,extra", [("", ""), ("2026-11-02", " --data 2026-11-02")])
def test_avisos_sem_enviar_conta_sem_flag_de_envio(amb, dia, extra):
    r = amb.rodar(_passo("testar-avisos.yml", AVISOS), ASSINANTES_URL="u", DIA=dia)
    assert r.returncode == 0, r.stderr
    assert amb.comandos("python") == [f"python -m acompanhar.assinaturas --base base{extra}"]
