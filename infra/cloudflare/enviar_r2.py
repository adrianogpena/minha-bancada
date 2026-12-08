"""Envia uma pasta ao R2, só com o que mudou desde o último envio.

O manifesto `<prefixo>_hashes.json` no bucket (caminho -> sha256) diz o que já está lá: arquivo igual não gera
escrita (cota de 1 milhão por mês), arquivo que saiu da pasta é apagado.

    python infra/cloudflare/enviar_r2.py --pasta site/dados --prefixo dados/

Ambiente: CLOUDFLARE_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY e MB_R2_BUCKET.
"""
import argparse
import hashlib
import json
import mimetypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MANIFESTO = "_hashes.json"
PARALELOS = 16
LOTE_APAGAR = 1000
TIPO_JSON = "application/json; charset=utf-8"
CACHE = "public, max-age=300"


def criar_cliente():
    # boto3 só é instalado no passo de deploy
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=f"https://{os.environ['CLOUDFLARE_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(
            max_pool_connections=PARALELOS,
            retries={"max_attempts": 5, "mode": "standard"},
            # o R2 não aceita todos os checksums que o boto3 novo manda por padrão
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def hashes_da_pasta(pasta):
    return {
        arquivo.relative_to(pasta).as_posix(): hashlib.sha256(arquivo.read_bytes()).hexdigest()
        for arquivo in sorted(pasta.rglob("*"))
        if arquivo.is_file()
    }


def ler_manifesto(cliente, bucket, chave):
    try:
        resposta = cliente.get_object(Bucket=bucket, Key=chave)
    except cliente.exceptions.NoSuchKey:
        return {}
    return json.loads(resposta["Body"].read())


def tipo_de(caminho):
    if caminho.endswith(".json"):
        return TIPO_JSON
    return mimetypes.guess_type(caminho)[0] or "application/octet-stream"


def sincronizar(cliente, bucket, pasta, prefixo):
    """Devolve {"enviados", "apagados", "iguais"}. Se um envio falhar, o manifesto guarda o que deu certo."""
    pasta = Path(pasta)
    atuais = hashes_da_pasta(pasta) if pasta.is_dir() else {}
    atuais.pop(MANIFESTO, None)
    if not atuais:
        raise SystemExit(f"Nada para enviar em {pasta}: o bucket fica como está.")

    chave_manifesto = prefixo + MANIFESTO
    manifesto = ler_manifesto(cliente, bucket, chave_manifesto)
    mudaram = [c for c, h in atuais.items() if manifesto.get(c) != h]
    sairam = sorted(set(manifesto) - set(atuais))

    def enviar(caminho):
        cliente.put_object(
            Bucket=bucket,
            Key=prefixo + caminho,
            Body=(pasta / caminho).read_bytes(),
            ContentType=tipo_de(caminho),
            CacheControl=CACHE,
        )

    try:
        erro = None
        with ThreadPoolExecutor(max_workers=PARALELOS) as executor:
            tarefas = {executor.submit(enviar, c): c for c in mudaram}
            for tarefa in as_completed(tarefas):
                caminho = tarefas[tarefa]
                if tarefa.exception():
                    erro = erro or tarefa.exception()
                    manifesto.pop(caminho, None)
                else:
                    manifesto[caminho] = atuais[caminho]
        if erro:
            raise erro

        for inicio in range(0, len(sairam), LOTE_APAGAR):
            lote = sairam[inicio:inicio + LOTE_APAGAR]
            resposta = cliente.delete_objects(
                Bucket=bucket, Delete={"Objects": [{"Key": prefixo + c} for c in lote], "Quiet": True}
            )
            falhas = {f["Key"] for f in resposta.get("Errors", [])}
            for caminho in lote:
                if prefixo + caminho not in falhas:
                    del manifesto[caminho]
            if falhas:
                raise RuntimeError(f"{len(falhas)} arquivos não foram apagados, como {min(falhas)}")
    finally:
        cliente.put_object(
            Bucket=bucket,
            Key=chave_manifesto,
            Body=json.dumps(manifesto, sort_keys=True).encode(),
            ContentType=TIPO_JSON,
            CacheControl="no-store",
        )

    return {"enviados": len(mudaram), "apagados": len(sairam), "iguais": len(atuais) - len(mudaram)}


def main(argumentos=None, cliente=None):
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analisador.add_argument("--pasta", required=True)
    analisador.add_argument("--prefixo", default="")
    opcoes = analisador.parse_args(argumentos)
    contagem = sincronizar(cliente or criar_cliente(), os.environ["MB_R2_BUCKET"], opcoes.pasta, opcoes.prefixo)
    print("R2: " + ", ".join(f"{total} {nome}" for nome, total in contagem.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
