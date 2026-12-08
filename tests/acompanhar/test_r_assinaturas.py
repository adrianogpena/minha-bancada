import base64
import hashlib
import json
import os

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from acompanhar import assinaturas as a
from acompanhar import eventos


@pytest.fixture(scope="module")
def privada():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def cifrar(privada, conteudo: dict, token=None, h=None, **linha):
    """Faz o mesmo que o navegador: AES-GCM no conteúdo e RSA-OAEP na chave AES."""
    token = token or "a" * 64
    conteudo = {"token": token, **conteudo}
    chave, iv = os.urandom(32), os.urandom(12)
    c = AESGCM(chave).encrypt(iv, json.dumps(conteudo).encode(), None)
    k = privada.public_key().encrypt(chave, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    return {"k": base64.b64encode(k).decode(), "iv": base64.b64encode(iv).decode(), "c": base64.b64encode(c).decode(),
            "h": h or hashlib.sha256(token.encode()).hexdigest(), **linha}


def test_decifrar_ok(privada):
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR", "UF:SP"], "politicos": ["dep:12"], "rotulos": ["Brasil"]},
                   criado="2026-01-01", confirmado=True)
    d = a.decifrar(linha, privada)
    assert d["email"] == "a@b.co"
    assert d["regras"] == {"BR", "UF:SP", "dep:12"}
    assert d["confirmado"] and not d["enviada"]
    assert d["rotulos"] == ["Brasil"]


def test_decifrar_frequencia(privada):
    base = {"email": "a@b.co", "locais": ["BR"]}
    assert a.decifrar(cifrar(privada, base), privada)["freq"] == "diario"
    assert a.decifrar(cifrar(privada, {**base, "freq": "semanal"}), privada)["freq"] == "semanal"
    assert a.decifrar(cifrar(privada, {**base, "freq": "xyz"}), privada)["freq"] == "diario"


def test_janela():
    assert a.janela("diario", "2026-10-25") is None
    assert a.janela("semanal", "2026-10-25")[0] == "2026-10-19"
    assert a.janela("semanal", "2026-10-26") is None
    assert a.janela("mensal", "2026-10-31")[0] == "2026-10-01"
    assert a.janela("mensal", "2026-11-01") is None
    assert a.janela("mensal", "2025-12-31")[1].endswith("12/2025")


def test_decifrar_filtra_regras_invalidas(privada):
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR", "XX", "UF:sp", "<script>"], "politicos": ["dep:abc", "pres"]})
    assert a.decifrar(linha, privada)["regras"] == {"BR", "pres"}


def test_decifrar_limita_quantidade(privada):
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR"], "politicos": [f"dep:{i}" for i in range(100)]})
    assert len(a.decifrar(linha, privada)["regras"]) == 61  # 60 políticos + BR


@pytest.mark.parametrize("conteudo", [
    {"email": "sem-arroba", "locais": ["BR"]},
    {"email": "a@b.co", "locais": [], "politicos": []},
    {"email": "a" * 130 + "@b.co", "locais": ["BR"]},
])
def test_decifrar_rejeita_conteudo_invalido(privada, conteudo):
    assert a.decifrar(cifrar(privada, conteudo), privada) is None


def test_decifrar_rejeita_hash_que_nao_confere(privada):
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR"]}, h="0" * 64)
    assert a.decifrar(linha, privada) is None


def test_decifrar_rejeita_token_malformado(privada):
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR"]}, token="curto")
    assert a.decifrar(linha, privada) is None


def test_decifrar_rejeita_lixo_e_chave_errada(privada):
    assert a.decifrar({"k": "x", "iv": "y", "c": "z", "h": "h"}, privada) is None
    assert a.decifrar({}, privada) is None
    outra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    linha = cifrar(privada, {"email": "a@b.co", "locais": ["BR"]})
    assert a.decifrar(linha, outra) is None


def linha(privada, email, token_char, criado, confirmado=False, enviada=False, **conteudo):
    token = token_char * 64
    return cifrar(privada, {"email": email, "locais": ["BR"], **conteudo}, token=token, criado=criado, confirmado=confirmado, enviada=enviada)


def test_organizar_confirmada_mais_nova_vale_e_antigas_sao_apagadas(privada):
    velha = linha(privada, "a@b.co", "1", "2026-01-01", confirmado=True)
    nova = linha(privada, "A@b.co", "2", "2026-02-01", confirmado=True)  # e-mail sem distinção de caixa
    ativos, pendentes, apagar = a.organizar([velha, nova], privada)
    assert [x["h"] for x in ativos] == [nova["h"]]
    assert pendentes == []
    assert apagar == [velha["h"]]


def test_organizar_pendente_mais_nova_que_a_confirmada_fica_a_confirmar(privada):
    conf = linha(privada, "a@b.co", "1", "2026-01-01", confirmado=True)
    pend = linha(privada, "a@b.co", "2", "2026-02-01")
    ativos, pendentes, apagar = a.organizar([conf, pend], privada)
    assert len(ativos) == 1 and len(pendentes) == 1 and apagar == []


def test_organizar_pendente_mais_velha_e_descartada(privada):
    conf = linha(privada, "a@b.co", "1", "2026-02-01", confirmado=True)
    pend = linha(privada, "a@b.co", "2", "2026-01-01")
    ativos, pendentes, apagar = a.organizar([conf, pend], privada)
    assert pendentes == [] and apagar == [pend["h"]]


def test_organizar_pendente_ja_enviada_nao_reenvia(privada):
    pend = linha(privada, "a@b.co", "1", "2026-01-01", enviada=True)
    ativos, pendentes, apagar = a.organizar([pend], privada)
    assert ativos == [] and pendentes == [] and apagar == []


def test_organizar_ilegivel_vai_para_apagar(privada):
    ruim = {"k": "", "iv": "", "c": "", "h": "hash-ruim"}
    assert a.organizar([ruim], privada) == ([], [], ["hash-ruim"])


def test_link(monkeypatch):
    monkeypatch.setenv("ASSINANTES_URL", "https://script.example/exec")
    assert a.link("cancelar", "tok") == "https://script.example/exec?acao=cancelar&t=tok"
    monkeypatch.setenv("ASSINANTES_URL", "https://script.example/exec?x=1")
    assert a.link("confirmar", "tok") == "https://script.example/exec?x=1&acao=confirmar&t=tok"


def test_rodape_e_confirmacao_escapam_rotulos(monkeypatch):
    monkeypatch.setenv("ASSINANTES_URL", "https://script.example/exec")
    ass = {"token": "t" * 64, "rotulos": ["<img src=x>", "Estado: SP"]}
    h, t = a.rodape(ass)
    assert "<img" not in h and "&lt;img" in h
    assert "Cancelar o aviso: https://script.example/exec?acao=cancelar" in t
    h2, t2 = a.confirmacao(ass)
    assert "<img" not in h2
    assert "acao=confirmar" in h2 and "acao=confirmar" in t2
    assert "- Estado: SP" in t2


def test_main_sem_segredos_nao_faz_nada(monkeypatch, capsys):
    monkeypatch.delenv("ASSINANTES_CHAVE_PRIVADA", raising=False)
    monkeypatch.delenv("ASSINANTES_URL", raising=False)
    monkeypatch.setattr("sys.argv", ["assinaturas.py"])
    a.main()
    assert "pulando" in capsys.readouterr().out


def preparar(monkeypatch, privada, tmp_path, linhas):
    pem = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    arquivo = tmp_path / "linhas.json"
    arquivo.write_text(json.dumps(linhas), encoding="utf-8")
    monkeypatch.setenv("ASSINANTES_CHAVE_PRIVADA", pem)
    monkeypatch.setenv("ASSINANTES_URL", "https://exemplo/exec")
    return arquivo


def test_main_so_confirmacoes_manda_so_a_confirmacao_e_nao_le_o_registro(monkeypatch, privada, tmp_path):
    arquivo = preparar(monkeypatch, privada, tmp_path, [linha(privada, "novo@b.co", "1", "2026-10-24T10:00:00"), linha(privada, "ativo@b.co", "2", "2026-10-20T10:00:00", confirmado=True)])
    falha = lambda *x, **y: pytest.fail("não deve ler o registro de eventos")   # noqa: E731
    monkeypatch.setattr(eventos, "ler_eventos", falha)
    monkeypatch.setattr(eventos, "ler_dias", falha)
    monkeypatch.setattr("sys.argv", ["assinaturas.py", "--arquivo", str(arquivo), "--saida", str(tmp_path / "saida"), "--so-confirmacoes"])
    a.main()
    enviados = list((tmp_path / "saida").glob("*.html"))
    assert len(enviados) == 1
    assert "novo@b.co" in enviados[0].read_text(encoding="utf-8")


def dia(data, *titulos_locais):
    evs = [{"local": local, "categoria": "nova", "titulo": titulo, "politicos": [{"codigo": "dep:1", "nome": "Ana", "uf": "SP"}] if local == "BR" else None,
            "uf": "SP" if local == "BR" else None, "texto": "Ementa"} for titulo, local in titulos_locais]
    return {"data": data, "locais": {}, "cobertura": {}, "eventos": evs}


def rodar(monkeypatch, tmp_path, arquivo, base, *args):
    saida = tmp_path / "saida"
    monkeypatch.setattr("sys.argv", ["assinaturas.py", "--base", str(base), "--arquivo", str(arquivo), "--saida", str(saida), *args])
    a.main()
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(saida.glob("*.html"))}


def test_main_diario_manda_so_o_que_cabe_no_escopo_do_assinante(monkeypatch, privada, tmp_path):
    base = tmp_path / "base"
    eventos.gravar_dia(base, dia("2026-11-02", ("PL 5/2026", "BR")))
    eventos.gravar_dia(base, dia("2026-11-03", ("PL 1/2026", "BR"), ("PL 2/2026", "UF:RJ")))
    arquivo = preparar(monkeypatch, privada, tmp_path, [
        linha(privada, "br@b.co", "1", "2026-10-20", confirmado=True),
        linha(privada, "rj@b.co", "2", "2026-10-20", confirmado=True, locais=["UF:RJ"]),
        linha(privada, "df@b.co", "3", "2026-10-20", confirmado=True, locais=["UF:DF"]),
        linha(privada, "sem@b.co", "4", "2026-10-20", confirmado=True, locais=["BR"], freq="semanal")])
    enviados = rodar(monkeypatch, tmp_path, arquivo, base)
    assert len(enviados) == 2
    textos = "".join(enviados.values())
    assert "br@b.co" in textos and "rj@b.co" in textos and "df@b.co" not in textos and "sem@b.co" not in textos
    assert "PL 1/2026" in textos and "PL 2/2026" in textos and "PL 5/2026" not in textos
    assert "atualizações de 02/11/2026" in textos
    assert "https://minha-bancada.pages.dev/historico.html?dia=2026-11-03" in textos


def test_main_semanal_na_segunda_cobre_a_semana_dos_fatos(monkeypatch, privada, tmp_path):
    base = tmp_path / "base"
    eventos.gravar_dia(base, dia("2026-11-02", ("PL 5/2026", "BR")))   # fatos de domingo 01/11: semana anterior
    eventos.gravar_dia(base, dia("2026-11-03", ("PL 1/2026", "BR")))
    eventos.gravar_dia(base, dia("2026-11-09", ("PL 2/2026", "BR")))   # fatos de domingo 08/11, último dia da semana
    eventos.gravar_dia(base, dia("2026-11-10", ("PL 3/2026", "BR")))   # semana seguinte
    arquivo = preparar(monkeypatch, privada, tmp_path, [linha(privada, "sem@b.co", "4", "2026-10-20", confirmado=True, freq="semanal")])
    assert rodar(monkeypatch, tmp_path, arquivo, base, "--data", "2026-11-08") == {}
    enviados = rodar(monkeypatch, tmp_path, arquivo, base, "--data", "2026-11-09")
    texto, = enviados.values()
    assert "PL 1/2026" in texto and "PL 2/2026" in texto and "PL 5/2026" not in texto and "PL 3/2026" not in texto
    assert "da semana, de 02/11/2026 a 08/11/2026" in texto
    assert "periodo=semana" in texto


def test_main_sem_eventos_no_registro_sai_com_mensagem(monkeypatch, privada, tmp_path):
    arquivo = preparar(monkeypatch, privada, tmp_path, [linha(privada, "br@b.co", "1", "2026-10-20", confirmado=True)])
    with pytest.raises(SystemExit):
        rodar(monkeypatch, tmp_path, arquivo, tmp_path / "vazia")
