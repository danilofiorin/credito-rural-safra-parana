"""
02_tratar_dados.py
Limpa os arquivos de dados/brutos e grava o modelo estrela em dois lugares:
  - dados/tratados/*.csv          separador ; e vírgula decimal, pro Power BI e o Excel em português
  - dados/credito_rural.duckdb    as mesmas tabelas, pra consultar em SQL

Como rodar, na pasta do projeto (com o DuckDB fechado, senão o arquivo fica travado):
    python scripts/02_tratar_dados.py
"""

import json
from pathlib import Path

import duckdb
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
BRUTOS = RAIZ / "dados" / "brutos"
TRATADOS = RAIZ / "dados" / "tratados"
BANCO = RAIZ / "dados" / "credito_rural.duckdb"

MES_BASE_IPCA = "202512"  # valores reais ficam a preços de dezembro de 2025

# A partir deste mês, o custeio contratado já é da colheita do ano seguinte.
# Conferido na data de colheita dos 721 mil contratos de 2019 a 2025 (microdados do Sicor):
# a regra acerta o ano de colheita de 99,3% do valor. Usar o ano do Plano Safra
# (julho a junho) pra todas as culturas acertaria 79,5%.
MES_DE_CORTE = {"Soja": 2, "Milho": 5, "Trigo": 9}

DIM_CULTURA = pd.DataFrame(
    [(1, "Soja", 6720, 2713), (2, "Milho", 5080, 2711), (3, "Trigo", 7100, 2716)],
    columns=["id_cultura", "cultura", "cod_sicor", "cod_pam"],
)
DIM_PROGRAMA = pd.DataFrame(
    [
        (1, "Pronaf", "Agricultura familiar"),
        (50, "Pronamp", "Médio produtor"),
        (999, "Sem programa específico", "Demais produtores"),
    ],
    columns=["cd_programa", "programa", "publico"],
)
DIM_SEGURO = pd.DataFrame(
    [
        (1, "Proagro tradicional", "Com seguro"),
        (2, "Proagro Mais", "Com seguro"),
        (3, "Outro seguro", "Com seguro"),
        (9, "Sem adesão a seguro", "Sem seguro"),
        (-1, "Não informado", "Não informado"),
    ],
    columns=["cd_seguro", "seguro", "situacao_seguro"],
)


def indice_ipca():
    """Fatores que levam um valor do mês (ou da média do ano) pra preços do mês-base."""
    ipca = pd.read_csv(BRUTOS / "ibge_ipca.csv", dtype={"periodo": str}).set_index("periodo")["valor"]
    por_mes = ipca[MES_BASE_IPCA] / ipca
    por_ano = ipca[MES_BASE_IPCA] / ipca.groupby(ipca.index.str[:4]).mean()
    return por_mes, por_ano


def centro_do_poligono(geometria):
    """Centroide do maior polígono do município (fórmula do shoelace)."""
    poligonos = geometria["coordinates"] if geometria["type"] == "MultiPolygon" else [geometria["coordinates"]]
    maior = (0, None, None)
    for poligono in poligonos:
        anel = poligono[0]
        area = cx = cy = 0
        for (x1, y1), (x2, y2) in zip(anel, anel[1:] + anel[:1]):
            cruz = x1 * y2 - x2 * y1
            area += cruz / 2
            cx += (x1 + x2) * cruz / 6
            cy += (y1 + y2) * cruz / 6
        if area and abs(area) > maior[0]:
            maior = (abs(area), cx / area, cy / area)
    return round(maior[2], 5), round(maior[1], 5)  # latitude, longitude


def montar_municipios():
    df = pd.read_csv(BRUTOS / "ibge_municipios_pr.csv")
    malha = json.loads((BRUTOS / "ibge_malha_pr.geojson").read_text(encoding="utf-8"))
    centro = {int(f["properties"]["codarea"]): centro_do_poligono(f["geometry"]) for f in malha["features"]}
    df["latitude"] = df["cod_ibge"].map(lambda c: centro[c][0])
    df["longitude"] = df["cod_ibge"].map(lambda c: centro[c][1])
    return df.sort_values("cod_ibge")


def montar_custeio(ipca_mes):
    df = pd.read_csv(BRUTOS / "sicor_custeio_pr.csv.gz")
    # Modalidade 1 é lavoura. As outras (como beneficiamento e industrialização) não financiam plantio.
    df = df[df["cdModalidade"] == 1]
    df = df.merge(DIM_CULTURA, left_on="cdProduto", right_on="cod_sicor", validate="many_to_one")

    virou_safra = df["MesEmissao"] >= df["cultura"].map(MES_DE_CORTE)
    df["ano_colheita"] = df["AnoEmissao"] + virou_safra.astype(int)
    mes = df["AnoEmissao"].astype(str) + df["MesEmissao"].astype(str).str.zfill(2)
    df["data_contrato"] = pd.to_datetime(mes + "01").dt.date
    df["valor_custeio_real"] = df["VlCusteio"] * mes.map(ipca_mes)
    # A área só passou a ser preenchida em 2015. Antes disso vem zero, que aqui vira vazio.
    df["area_financiada_ha"] = df["AreaCusteio"].where(df["AreaCusteio"] > 0)

    df = df.rename(columns={
        "codIbge": "cod_ibge", "cdPrograma": "cd_programa", "cdTipoSeguro": "cd_seguro", "VlCusteio": "valor_custeio",
    })
    chave = ["cod_ibge", "id_cultura", "data_contrato", "ano_colheita", "cd_programa", "cd_seguro"]
    soma = df.groupby(chave, as_index=False)[["valor_custeio", "valor_custeio_real", "area_financiada_ha"]].sum(min_count=1)
    return soma.round(2)


def ler_pam(arquivo, nomes):
    """Passa a PAM do formato longo pra uma coluna por variável. '-' é zero e '...' é não disponível."""
    df = pd.read_csv(BRUTOS / arquivo, dtype={"valor": str}, keep_default_na=False)
    df["valor"] = pd.to_numeric(df["valor"].replace("-", "0"), errors="coerce")
    df["variavel"] = df["cod_variavel"].map(nomes)
    larga = df.pivot(index=["cod_local", "cod_produto", "periodo"], columns="variavel", values="valor").reset_index()
    larga.columns.name = None
    return larga.rename(columns={"cod_local": "cod_ibge", "periodo": "ano_colheita"})


def montar_producao(ipca_ano):
    df = ler_pam("ibge_pam_pr.csv.gz", {
        109: "area_plantada_ha", 216: "area_colhida_ha", 214: "producao_t", 112: "rendimento_kg_ha", 215: "valor_mil",
    })
    df = df[df["area_plantada_ha"] > 0].merge(DIM_CULTURA, left_on="cod_produto", right_on="cod_pam", validate="many_to_one")
    df["valor_producao"] = df["valor_mil"] * 1000
    df["valor_producao_real"] = (df["valor_producao"] * df["ano_colheita"].astype(str).map(ipca_ano)).round(2)
    return df[[
        "cod_ibge", "id_cultura", "ano_colheita", "area_plantada_ha", "area_colhida_ha", "producao_t",
        "rendimento_kg_ha", "valor_producao", "valor_producao_real",
    ]].sort_values(["cod_ibge", "id_cultura", "ano_colheita"])


def montar_lavouras_total():
    df = ler_pam("ibge_pam_total_pr.csv.gz", {215: "valor_mil", 8331: "area_total_ha"})
    df["valor_total_lavouras"] = df["valor_mil"] * 1000
    return df[["cod_ibge", "ano_colheita", "area_total_ha", "valor_total_lavouras"]].sort_values(["cod_ibge", "ano_colheita"])


def montar_safras(custeio, producao):
    """Uma linha por ano de colheita, dizendo o que dá pra comparar em cada um."""
    anos = range(int(producao["ano_colheita"].min()), int(custeio["ano_colheita"].max()) + 1)
    df = pd.DataFrame({"ano_colheita": list(anos)})
    df["safra"] = df["ano_colheita"].map(lambda a: f"{a - 1}/{str(a)[2:]}")
    ultimo_contrato = pd.Timestamp(custeio["data_contrato"].max())
    # A colheita do ano fecha quando já passou agosto, último mês em que ainda se contrata trigo daquele ano.
    ultimo_completo = ultimo_contrato.year if ultimo_contrato.month >= 8 else ultimo_contrato.year - 1
    df["custeio_completo"] = df["ano_colheita"].between(2014, ultimo_completo).map({True: "Sim", False: "Não"})
    df["tem_producao"] = (df["ano_colheita"] <= producao["ano_colheita"].max()).map({True: "Sim", False: "Não"})
    df["tem_area_financiada"] = df["ano_colheita"].between(2017, ultimo_completo).map({True: "Sim", False: "Não"})
    df["comparavel"] = ((df["custeio_completo"] == "Sim") & (df["tem_producao"] == "Sim")).map({True: "Sim", False: "Não"})
    # Colheitas cobertas pelos contratos do script 03
    df["tem_situacao"] = df["ano_colheita"].between(2020, 2025).map({True: "Sim", False: "Não"})
    return df


def conferir(tabelas):
    """Para tudo se alguma chave estiver repetida ou solta."""
    chaves = {
        "dim_municipio": ["cod_ibge"], "dim_cultura": ["id_cultura"], "dim_programa": ["cd_programa"],
        "dim_seguro": ["cd_seguro"], "dim_safra": ["ano_colheita"],
        "fato_custeio": ["cod_ibge", "id_cultura", "data_contrato", "cd_programa", "cd_seguro"],
        "fato_producao": ["cod_ibge", "id_cultura", "ano_colheita"],
        "fato_lavouras_total": ["cod_ibge", "ano_colheita"],
    }
    for nome, chave in chaves.items():
        assert not tabelas[nome].duplicated(chave).any(), f"Chave repetida em {nome}"
    ligacoes = [
        ("fato_custeio", "dim_municipio", "cod_ibge"), ("fato_custeio", "dim_cultura", "id_cultura"),
        ("fato_custeio", "dim_programa", "cd_programa"), ("fato_custeio", "dim_seguro", "cd_seguro"),
        ("fato_custeio", "dim_safra", "ano_colheita"), ("fato_producao", "dim_municipio", "cod_ibge"),
        ("fato_producao", "dim_cultura", "id_cultura"), ("fato_producao", "dim_safra", "ano_colheita"),
        ("fato_lavouras_total", "dim_municipio", "cod_ibge"), ("fato_lavouras_total", "dim_safra", "ano_colheita"),
    ]
    for fato, dim, coluna in ligacoes:
        assert tabelas[fato][coluna].isin(tabelas[dim][coluna]).all(), f"{fato}.{coluna} sem par em {dim}"


def gravar(tabelas):
    """Recria as tabelas e deixa quietas as views que você tiver criado no banco."""
    TRATADOS.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    # Banco novo sai num formato que versões antigas do DuckDB também abrem.
    opcao = "" if BANCO.exists() else "(STORAGE_VERSION 'v1.0.0')"
    con.execute(f"ATTACH '{BANCO.as_posix()}' AS banco {opcao}")
    con.execute("USE banco")
    for nome, df in tabelas.items():
        df.to_csv(TRATADOS / f"{nome}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig")
        con.register("df_tmp", df)
        con.execute(f"CREATE OR REPLACE TABLE {nome} AS SELECT * FROM df_tmp")
        con.unregister("df_tmp")
        print(f"  {nome}: {len(df)} linhas")
    con.close()


if __name__ == "__main__":
    ipca_mes, ipca_ano = indice_ipca()
    custeio = montar_custeio(ipca_mes)
    producao = montar_producao(ipca_ano)
    tabelas = {
        "dim_municipio": montar_municipios(),
        "dim_cultura": DIM_CULTURA,
        "dim_programa": DIM_PROGRAMA,
        "dim_seguro": DIM_SEGURO,
        "dim_safra": montar_safras(custeio, producao),
        "fato_custeio": custeio,
        "fato_producao": producao,
        "fato_lavouras_total": montar_lavouras_total(),
    }
    conferir(tabelas)
    gravar(tabelas)
    print("Pronto: dados/tratados e dados/credito_rural.duckdb")
