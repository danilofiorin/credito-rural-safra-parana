"""
01_baixar_dados.py
Baixa os dados públicos do projeto e grava em dados/brutos.

Fontes
  - Banco Central, Matriz de Dados do Crédito Rural (Sicor): custeio por município e produto
  - IBGE, Produção Agrícola Municipal (PAM): tabelas 1612 e 5457 do SIDRA
  - IBGE, IPCA: tabela 1737 do SIDRA (número-índice)
  - IBGE, lista de municípios e malha do Paraná

Como rodar, na pasta do projeto:
    pip install -r requirements.txt
    python scripts/01_baixar_dados.py

Os arquivos já vêm baixados (30/12/2026). Só rode de novo pra atualizar.
"""

import datetime as dt
import time
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

RAIZ = Path(__file__).resolve().parent.parent
BRUTOS = RAIZ / "dados" / "brutos"
POWERBI = RAIZ / "powerbi"

# ---------------------------------------------------------------- escopo
UF_SICOR = "19"  # Paraná no cadastro do Sicor (não é o código do IBGE)
UF_IBGE = "41"  # Paraná no IBGE
CULTURAS_SICOR = {"6720": "Soja", "5080": "Milho", "7100": "Trigo"}
CULTURAS_PAM = {"2713": "Soja", "2711": "Milho", "2716": "Trigo"}
ANO_INICIAL_SICOR = 2013  # primeiro ano do Sicor
ANO_INICIAL_PAM = 2008  # cinco anos antes, pra calcular a média de rendimento
ANO_FINAL_PAM = 2025  # último ano publicado pelo IBGE

SICOR = "https://olinda.bcb.gov.br/olinda/servico/SICOR/versao/v2/odata/"
IBGE = "https://servicodados.ibge.gov.br/api/"

COLUNAS_SICOR = [
    "codIbge", "cdProduto", "AnoEmissao", "MesEmissao", "cdPrograma", "cdSubPrograma",
    "cdFonteRecurso", "cdTipoSeguro", "cdModalidade", "Atividade", "VlCusteio", "AreaCusteio",
]


def baixar_json(url, tentativas=8):
    """A API do BC devolve erro 500 de vez em quando. Tentar de novo resolve."""
    erro = None
    for i in range(tentativas):
        try:
            r = requests.get(url, timeout=180)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            erro = e
            time.sleep(2 + 2 * i)
    raise RuntimeError(f"Não consegui baixar depois de {tentativas} tentativas:\n{url}\n{erro}")


def baixar_sicor():
    """Custeio de soja, milho e trigo no Paraná, um pedido por ano."""
    produtos = " or ".join(f"cdProduto eq '{c}'" for c in CULTURAS_SICOR)
    partes = []
    for ano in range(ANO_INICIAL_SICOR, dt.date.today().year + 1):
        filtro = f"cdEstado eq '{UF_SICOR}' and AnoEmissao eq '{ano}' and ({produtos})"
        url = f"{SICOR}CusteioMunicipioProduto?$format=json&$top=500000&$filter={quote(filtro)}"
        linhas = baixar_json(url)["value"]
        print(f"  Sicor {ano}: {len(linhas)} linhas")
        if linhas:
            partes.append(pd.DataFrame(linhas)[COLUNAS_SICOR])
    df = pd.concat(partes).sort_values(COLUNAS_SICOR[:9])
    df.to_csv(BRUTOS / "sicor_custeio_pr.csv.gz", index=False)


def baixar_agregado(tabela, variaveis, classificacao=None, localidade=f"N6[N3[{UF_IBGE}]]", periodos=None):
    """Lê uma tabela do SIDRA e devolve no formato longo, com o valor do jeito que o IBGE manda."""
    if periodos is None:
        periodos = "|".join(str(a) for a in range(ANO_INICIAL_PAM, ANO_FINAL_PAM + 1))
    linhas = []
    for variavel in variaveis:
        url = f"{IBGE}v3/agregados/{tabela}/periodos/{periodos}/variaveis/{variavel}?localidades={localidade}"
        if classificacao:
            url += f"&classificacao={classificacao}"
        for bloco in baixar_json(url):
            for resultado in bloco["resultados"]:
                categoria = "|".join(next(iter(c["categoria"])) for c in resultado["classificacoes"])
                for serie in resultado["series"]:
                    for periodo, valor in serie["serie"].items():
                        linhas.append((serie["localidade"]["id"], categoria, bloco["id"], periodo, valor))
    return pd.DataFrame(linhas, columns=["cod_local", "cod_produto", "cod_variavel", "periodo", "valor"])


def baixar_ibge():
    codigos = ",".join(sorted(CULTURAS_PAM))
    pam = baixar_agregado("1612", ["109", "216", "214", "112", "215"], f"81[{codigos}]")
    pam.to_csv(BRUTOS / "ibge_pam_pr.csv.gz", index=False)
    print(f"  PAM por cultura: {len(pam)} valores")

    total = baixar_agregado("5457", ["215", "8331"], "782[0]")
    total.to_csv(BRUTOS / "ibge_pam_total_pr.csv.gz", index=False)
    print(f"  PAM total das lavouras: {len(total)} valores")

    ipca = baixar_agregado("1737", ["2266"], localidade="N1[all]", periodos="all")
    ipca[["periodo", "valor"]].to_csv(BRUTOS / "ibge_ipca.csv", index=False)
    print(f"  IPCA: {len(ipca)} meses")

    municipios = [
        {
            "cod_ibge": m["id"],
            "municipio": m["nome"],
            "microrregiao": m["microrregiao"]["nome"],
            "mesorregiao": m["microrregiao"]["mesorregiao"]["nome"],
            "regiao_imediata": m["regiao-imediata"]["nome"],
            "regiao_intermediaria": m["regiao-imediata"]["regiao-intermediaria"]["nome"],
        }
        for m in baixar_json(f"{IBGE}v1/localidades/estados/{UF_IBGE}/municipios")
    ]
    pd.DataFrame(municipios).to_csv(BRUTOS / "ibge_municipios_pr.csv", index=False)
    print(f"  Municípios: {len(municipios)}")


def baixar_malha():
    """TopoJSON pro mapa de formas do Power BI e GeoJSON pra calcular o centro de cada município."""
    base = f"{IBGE}v3/malhas/estados/{UF_IBGE}?intrarregiao=municipio&qualidade=intermediaria&formato="
    for formato, destino in [
        ("application/json", POWERBI / "mapa_municipios_pr.json"),
        ("application/vnd.geo+json", BRUTOS / "ibge_malha_pr.geojson"),
    ]:
        r = requests.get(base + formato, timeout=180)
        r.raise_for_status()
        destino.write_text(r.text, encoding="utf-8")
        print(f"  Malha: {destino.name}")


if __name__ == "__main__":
    BRUTOS.mkdir(parents=True, exist_ok=True)
    POWERBI.mkdir(parents=True, exist_ok=True)
    print("Banco Central")
    baixar_sicor()
    print("IBGE")
    baixar_ibge()
    baixar_malha()
    print("Pronto. Agora rode: python scripts/02_tratar_dados.py")
