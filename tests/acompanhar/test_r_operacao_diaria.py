"""main() e SMTP do resumo por e-mail, dos feeds e dos avisos, sobre o registro de eventos, sem rede nem SMTP reais."""
import json
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from acompanhar import assinaturas as a
from acompanhar import email as r
from acompanhar import eventos, feeds
from tests.acompanhar.test_r_assinaturas import dia, linha


@pytest.fixture
def smtp_falso(monkeypatch):
    registro = {"enviadas": [], "login": None, "host": None}

    class SMTP:
        def __init__(self, host, porta):
            registro["host"] = (host, porta)

        def login(self, u, s):
            registro["login"] = (u, s)

        def send_message(self, m):
            registro["enviadas"].append(m)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(r.smtplib, "SMTP_SSL", SMTP)
    for k, v in {"SMTP_HOST": "smtp.example", "SMTP_USUARIO": "eu@example", "SMTP_SENHA": "segredo", "EMAIL_PARA": "ele@example"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SMTP_PORT", raising=False)
    monkeypatch.setattr(r, "hoje", lambda: "2026-11-03")
    return registro


def test_smtp_usa_porta_padrao_465_e_faz_login(smtp_falso):
    r.smtp()
    assert smtp_falso["host"] == ("smtp.example", 465) and smtp_falso["login"] == ("eu@example", "segredo")


def test_smtp_respeita_porta_do_ambiente(smtp_falso, monkeypatch):
    monkeypatch.setenv("SMTP_PORT", "2465")
    r.smtp()
    assert smtp_falso["host"] == ("smtp.example", 2465)


def test_enviar_manda_html_e_texto_para_o_destino(smtp_falso):
    r.enviar("Assunto", "<p>oi</p>", "oi")
    (msg,) = smtp_falso["enviadas"]
    assert (msg["Subject"], msg["From"], msg["To"]) == ("Assunto", "eu@example", "ele@example")
    assert msg.get_body(("plain",)).get_content().strip() == "oi"
    assert "<p>oi</p>" in msg.get_body(("html",)).get_content()


def rodar_resumo(monkeypatch, base, saida, *args):
    monkeypatch.setattr(sys, "argv", ["email.py", "--base", str(base), "--saida", str(saida), *args])
    r.main()
    return (saida / "resumo.txt").read_text(encoding="utf-8")


def test_resumo_main_sem_novidades_grava_arquivos_e_nao_envia(monkeypatch, smtp_falso, tmp_path, capsys):
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-03"))
    texto = rodar_resumo(monkeypatch, tmp_path / "base", tmp_path / "out")
    assert texto == "Nenhum dado novo nesta execução."
    assert smtp_falso["enviadas"] == []
    html = (tmp_path / "out" / "resumo.html").read_text(encoding="utf-8")
    assert html.startswith("<!doctype html><meta charset=utf-8><title>Minha Bancada — o que mudou em 02/11/2026</title>")
    assert texto in capsys.readouterr().out


def test_resumo_main_com_novidades_e_enviar(monkeypatch, smtp_falso, tmp_path):
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-03", ("PL 1/2026", "BR")))
    texto = rodar_resumo(monkeypatch, tmp_path / "base", tmp_path / "out", "--enviar")
    assert "Câmara dos Deputados — 1 proposição nova" in texto and "historico.html?dia=2026-11-03" in texto
    (msg,) = smtp_falso["enviadas"]
    assert msg["Subject"] == "Minha Bancada — o que mudou em 02/11/2026"


def test_resumo_main_nao_reenvia_dia_que_nao_e_o_de_hoje(monkeypatch, smtp_falso, tmp_path):
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-02", ("PL 1/2026", "BR")))
    rodar_resumo(monkeypatch, tmp_path / "base", tmp_path / "out", "--enviar")
    assert smtp_falso["enviadas"] == []
    rodar_resumo(monkeypatch, tmp_path / "base", tmp_path / "out", "--enviar", "--data", "2026-11-02")
    assert len(smtp_falso["enviadas"]) == 1


def test_avisos_de_dia_velho_mandam_so_as_confirmacoes(monkeypatch, smtp_falso, tmp_path):
    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    arquivo = tmp_path / "linhas.json"
    arquivo.write_text(json.dumps([linha(privada, "novo@b.co", "1", "2026-10-24"), linha(privada, "ativo@b.co", "2", "2026-10-20", confirmado=True)]), encoding="utf-8")
    monkeypatch.setenv("ASSINANTES_CHAVE_PRIVADA", pem)
    monkeypatch.setenv("ASSINANTES_URL", "https://exemplo/exec")
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-02", ("PL 1/2026", "BR")))
    monkeypatch.setattr(sys, "argv", ["assinaturas.py", "--base", str(tmp_path / "base"), "--arquivo", str(arquivo), "--enviar"])
    a.main()
    assert [m["To"] for m in smtp_falso["enviadas"]] == ["novo@b.co"]


def site_falso(tmp_path):
    site = tmp_path / "site"
    (site / "indice").mkdir(parents=True)
    (site / "cobertura.json").write_text(json.dumps({"estados": ["SP", "RJ"], "capitais": {}}), encoding="utf-8")
    (site / "indice" / "SP.json").write_text(json.dumps([{"codigoFeed": "dep:1", "cargo": "Deputado", "nome": "Ana"}]), encoding="utf-8")
    return site


def rodar_feeds(monkeypatch, tmp_path, *args):
    saida = tmp_path / "feeds"
    monkeypatch.setattr(sys, "argv", ["feeds.py", "--base", str(tmp_path / "base"), "--saida", str(saida), "--site", str(site_falso(tmp_path)), *args])
    feeds.main()
    return {p.name: p.read_text(encoding="utf-8") for p in saida.glob("*.xml")}


def test_feeds_main_escreve_um_arquivo_por_codigo_e_limpa_os_antigos(monkeypatch, tmp_path, capsys):
    (tmp_path / "feeds").mkdir()
    (tmp_path / "feeds" / "antigo.xml").write_text("x", encoding="utf-8")
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-02", ("PL 5/2026", "BR")))
    eventos.gravar_dia(tmp_path / "base", dia("2026-11-03", ("PL 1/2026", "BR")))
    arquivos = rodar_feeds(monkeypatch, tmp_path, "--dias", "1")
    assert sorted(arquivos) == ["BR.xml", "FEDERAL.xml", "UF-RJ.xml", "UF-SP.xml", "dep-1.xml"]
    assert all(arquivos[n].count("<item>") == 1 for n in ("BR.xml", "FEDERAL.xml", "UF-SP.xml", "dep-1.xml"))
    assert "<item>" not in arquivos["UF-RJ.xml"]
    assert "PL 1/2026" in arquivos["BR.xml"] and "PL 5/2026" not in arquivos["BR.xml"]
    assert "https://minha-bancada.pages.dev/historico.html?dia=2026-11-03" in arquivos["BR.xml"]
    assert "<title>Minha Bancada — Deputado: Ana</title>" in arquivos["dep-1.xml"]
    assert "Feeds: 5 arquivos, 4 com itens, 1 dias lidos" in capsys.readouterr().out


def test_feeds_main_sem_dias_grava_feeds_vazios(monkeypatch, tmp_path, capsys):
    arquivos = rodar_feeds(monkeypatch, tmp_path)
    assert all("<item>" not in x for x in arquivos.values())
    assert "Feeds: 5 arquivos, 0 com itens, 0 dias lidos" in capsys.readouterr().out
