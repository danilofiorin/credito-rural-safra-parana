"""
03_situacao_dos_contratos.py
Usa os microdados do Sicor (Banco Central) pra medir quanto do custeio de soja, milho e trigo do
Paraná atrasou ou foi alongado depois de contratado.

Tem duas partes:
  1. extrair  lê os arquivos nacionais e guarda só os contratos do Paraná, sem o número do
              contrato, em dados/brutos/sicor_contratos_pr.parquet (mais de 5 GB de download)
  2. resumir  gera duas tabelas em dados/tratados e em dados/credito_rural.duckdb:
              fato_situacao            todos os contratos, somados no estado
              fato_situacao_municipio  só os contratos em que o Banco Central publica o município

O arquivo da parte 1 já vem pronto (30/12/2026), então o normal é rodar só a parte 2, que leva
segundos. Pra baixar tudo de novo, apague o .parquet antes de rodar.

Como rodar, na pasta do projeto (com o DuckDB fechado):
    python scripts/03_situacao_dos_contratos.py
"""

import sys
import time
from pathlib import Path

import duckdb
import requests

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "dados" / "credito_rural.duckdb"
CONTRATOS = RAIZ / "dados" / "brutos" / "sicor_contratos_pr.parquet"
TRATADOS = RAIZ / "dados" / "tratados"
TMP = RAIZ / "dados" / "tmp_microdados"
URL = "https://www.bcb.gov.br/htms/sicor/DadosBrutos/"

ANOS = range(2019, 2026)  # ano em que o contrato foi emitido
COLHEITAS = (2020, 2025)  # colheitas com todos os contratos dentro desses anos
JANELA = 18  # meses depois do contrato em que a situação é observada (o custeio costuma vencer em 8 a 12)
MES_DE_CORTE = {6720: 2, 5080: 5, 7100: 9}  # mesma regra do script 02: soja, milho e trigo


# ------------------------------------------------------------------ parte 1: extrair
def baixar(nome, tentativas=6):
    """Baixa pra pasta temporária. Se a conexão cair, continua de onde parou."""
    destino = TMP / nome
    parcial = TMP / (nome + ".parcial")
    if destino.exists():
        return destino
    for i in range(tentativas):
        ja_tem = parcial.stat().st_size if parcial.exists() else 0
        try:
            cabecalho = {"Range": f"bytes={ja_tem}-"} if ja_tem else {}
            with requests.get(URL + nome, headers=cabecalho, stream=True, timeout=120) as r:
                r.raise_for_status()
                if r.status_code != 206:  # o servidor mandou o arquivo inteiro de novo
                    ja_tem = 0
                total = ja_tem + int(r.headers.get("Content-Length", 0))
                aviso = time.time()
                with open(parcial, "ab" if ja_tem else "wb") as f:
                    for bloco in r.iter_content(1 << 20):
                        f.write(bloco)
                        ja_tem += len(bloco)
                        if time.time() - aviso > 5:
                            print(f"\r  {nome}: {ja_tem / 1e6:.0f} de {total / 1e6:.0f} MB", end="", flush=True)
                            aviso = time.time()
            if ja_tem < total:
                raise requests.ConnectionError("arquivo incompleto")
            print(f"\r  {nome}: {ja_tem / 1e6:.0f} MB" + " " * 25)
            return parcial.rename(destino)
        except requests.RequestException as erro:
            print(f"\n  caiu ({erro}). Tentando de novo...")
            time.sleep(5 * (i + 1))
    sys.exit(f"Não consegui baixar {nome}. Rode de novo mais tarde: o que já foi lido está guardado.")


def ler(arquivo, extra=""):
    """Trecho de SQL que lê um arquivo do Sicor com tudo como texto."""
    return (
        f"read_csv('{arquivo.as_posix()}', delim=';', header=true, all_varchar=true, quote='', escape='', "
        f"compression='gzip', null_padding=true, ignore_errors=true, strict_mode=false{extra})"
    )


def extrair():
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(TMP / "andamento.duckdb"))
    con.execute("""
        CREATE TABLE IF NOT EXISTS contratos (
            ano_arquivo INT, ref BIGINT, ordem INT, data_contrato DATE, data_vencimento DATE, cod_sicor INT,
            cd_programa INT, cd_seguro INT, valor_custeio DOUBLE);
        CREATE TABLE IF NOT EXISTS municipios (ref BIGINT, ordem INT, cod_ibge INT);
        CREATE TABLE IF NOT EXISTS situacao (
            ano_arquivo INT, ref BIGINT, ordem INT, mes_atraso DATE, mes_inadimplente DATE, mes_prorrogada DATE,
            mes_renegociada DATE, mes_prejuizo DATE, mes_liquidada DATE, ultimo_mes DATE);
    """)
    ja_lido = lambda tabela, ano: con.execute(f"SELECT count(*) FROM {tabela} WHERE ano_arquivo = {ano}").fetchone()[0]

    print("Contratos")  # custeio de lavoura (código 1201) de soja, milho e trigo no Paraná
    for ano in ANOS:
        if ja_lido("contratos", ano):
            continue
        arquivo = baixar(f"SICOR_OPERACAO_BASICA_ESTADO_{ano}.gz")
        con.execute(f"""
            INSERT INTO contratos
            SELECT {ano}, "#REF_BACEN"::BIGINT, NU_ORDEM::INT,
                   date_trunc('month', strptime(DT_EMISSAO, '%d/%m/%Y'))::DATE,
                   date_trunc('month', strptime(DT_VENCIMENTO, '%d/%m/%Y'))::DATE,
                   substr(CD_EMPREENDIMENTO, 5, 4)::INT, CD_PROGRAMA::INT, CD_TIPO_SEGURO::INT,
                   VL_PARC_CREDITO::DOUBLE
            FROM {ler(arquivo)}
            WHERE CD_ESTADO = 'PR' AND CD_EMPREENDIMENTO LIKE '1201%'
              AND substr(CD_EMPREENDIMENTO, 5, 4) IN ('6720', '5080', '7100')
        """)
        arquivo.unlink()

    # O município só é publicado pros contratos com Proagro ou com recurso público.
    print("Municípios")
    if not con.execute("SELECT count(*) FROM municipios").fetchone()[0]:
        arquivo = baixar("SICOR_COMPLEMENTO_OPERACAO_BASICA.gz")
        con.execute(f"""
            INSERT INTO municipios
            SELECT ref, ordem, any_value(cod_ibge)
            FROM (
                SELECT "#REF_BACEN"::BIGINT AS ref, NU_ORDEM::INT AS ordem, CD_IBGE_MUNICIPIO::INT AS cod_ibge
                FROM {ler(arquivo, ", encoding='latin-1'")}
                WHERE CD_IBGE_MUNICIPIO LIKE '41%'
            )
            SEMI JOIN contratos USING (ref, ordem)
            GROUP BY ref, ordem
        """)
        arquivo.unlink()

    print("Situação mês a mês")  # primeiro mês em que o contrato apareceu em cada situação
    for ano in ANOS:
        if ja_lido("situacao", ano):
            continue
        arquivo = baixar(f"SICOR_SALDOS_{ano}.gz")
        con.execute(f"""
            INSERT INTO situacao
            SELECT {ano}, ref, ordem,
                   min(mes) FILTER (codigo = 2),
                   min(mes) FILTER (codigo = 12),
                   min(mes) FILTER (codigo = 3),
                   min(mes) FILTER (codigo IN (4, 5, 6)),
                   min(mes) FILTER (codigo IN (9, 11)),
                   min(mes) FILTER (codigo = 7),
                   max(mes)
            FROM (
                SELECT "#REF_BACEN"::BIGINT AS ref, NU_ORDEM::INT AS ordem,
                       make_date(ANO_BASE::INT, MES_BASE::INT, 1) AS mes, CD_SITUACAO_OPERACAO::INT AS codigo
                FROM {ler(arquivo)}
            )
            SEMI JOIN (SELECT ref, ordem FROM contratos WHERE ano_arquivo = {ano}) USING (ref, ordem)
            GROUP BY ref, ordem
        """)
        arquivo.unlink()

    # Sai sem o número do contrato: pro projeto basta saber município, cultura, datas e situação.
    con.execute(f"""
        COPY (
            SELECT cod_ibge, cod_sicor, data_contrato, data_vencimento, cd_programa, cd_seguro, valor_custeio,
                   mes_atraso, mes_inadimplente, mes_prorrogada, mes_renegociada, mes_prejuizo, mes_liquidada, ultimo_mes
            FROM contratos
            LEFT JOIN municipios USING (ref, ordem)
            LEFT JOIN situacao USING (ref, ordem)
            ORDER BY ALL
        ) TO '{CONTRATOS.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
    """)
    con.close()
    print(f"Contratos guardados em {CONTRATOS.relative_to(RAIZ)}. Pode apagar a pasta {TMP.relative_to(RAIZ)}.")


# ------------------------------------------------------------------ parte 2: resumir
def resumir():
    con = duckdb.connect(str(BANCO))
    corte = " ".join(f"WHEN {codigo} THEN {mes}" for codigo, mes in MES_DE_CORTE.items())
    con.execute(f"""
        CREATE TEMP TABLE marcados AS
        SELECT cod_ibge, id_cultura, cd_programa, cd_seguro, valor_custeio AS valor,
               year(data_contrato) + (month(data_contrato) >= CASE cod_sicor {corte} END)::INT AS ano_colheita,
               data_contrato + INTERVAL {JANELA} MONTH AS limite,
               -- atrasou: em atraso, inadimplente, baixada como prejuízo ou inscrita em dívida ativa
               coalesce(least(mes_atraso, mes_inadimplente, mes_prejuizo) <= limite, false) AS atrasou,
               -- inadimplente: o código que costuma aparecer três meses depois do atraso, ou pior
               coalesce(least(mes_inadimplente, mes_prejuizo) <= limite, false) AS inadimplente,
               -- alongou: prorrogada ou renegociada
               coalesce(least(mes_prorrogada, mes_renegociada) <= limite, false) AS alongou
        FROM read_parquet('{CONTRATOS.as_posix()}')
        JOIN dim_cultura USING (cod_sicor)
        WHERE ano_colheita BETWEEN {COLHEITAS[0]} AND {COLHEITAS[1]}
    """)
    medidas = """
        count(*) AS contratos,
        round(sum(valor), 2) AS valor_contratado,
        count(*) FILTER (atrasou) AS contratos_atraso,
        round(coalesce(sum(valor) FILTER (atrasou), 0), 2) AS valor_atraso,
        round(coalesce(sum(valor) FILTER (inadimplente), 0), 2) AS valor_inadimplente,
        count(*) FILTER (alongou) AS contratos_alongados,
        round(coalesce(sum(valor) FILTER (alongou), 0), 2) AS valor_alongado
    """
    con.execute(f"""
        CREATE OR REPLACE TABLE fato_situacao AS
        SELECT ano_colheita, id_cultura, cd_programa, cd_seguro, {medidas}
        FROM marcados GROUP BY ALL ORDER BY ALL
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE fato_situacao_municipio AS
        SELECT cod_ibge, ano_colheita, id_cultura, cd_programa, {medidas}
        FROM marcados WHERE cod_ibge IS NOT NULL GROUP BY ALL ORDER BY ALL
    """)
    for tabela in ("fato_situacao", "fato_situacao_municipio"):
        df = con.execute(f"SELECT * FROM {tabela}").df()
        df.to_csv(TRATADOS / f"{tabela}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig")
        print(f"  {tabela}: {len(df)} linhas")

    print("Conferência com a API do Banco Central (R$ milhões, por ano do contrato)")
    for ano, micro, api, municipio in con.execute(f"""
        WITH m AS (
            SELECT year(data_contrato) AS ano, sum(valor_custeio) / 1e6 AS valor,
                   100 * sum(valor_custeio) FILTER (cod_ibge IS NOT NULL) / sum(valor_custeio) AS municipio
            FROM read_parquet('{CONTRATOS.as_posix()}') GROUP BY 1
        ), a AS (SELECT year(data_contrato) AS ano, sum(valor_custeio) / 1e6 AS valor FROM fato_custeio GROUP BY 1)
        SELECT ano, m.valor, a.valor, municipio FROM m JOIN a USING (ano) ORDER BY ano
    """).fetchall():
        print(f"  {ano}  contratos {micro:>8.1f}  API {api:>8.1f}  com município publicado {municipio:.0f}% do valor")
    con.close()


if __name__ == "__main__":
    if not CONTRATOS.exists():
        extrair()
    print("Resumo")
    resumir()
