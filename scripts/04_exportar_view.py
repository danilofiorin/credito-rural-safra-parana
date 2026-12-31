"""
04_exportar_view.py
Exporta uma view (ou tabela) do banco pra dados/tratados, no formato do Power BI em português.

Como rodar, na pasta do projeto (com o DuckDB fechado):
    python scripts/04_exportar_view.py vw_exposicao_municipio
"""

import sys
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent

if len(sys.argv) != 2:
    sys.exit("Diga o nome da view. Exemplo: python scripts/04_exportar_view.py vw_exposicao_municipio")

nome = sys.argv[1]
con = duckdb.connect(str(RAIZ / "dados" / "credito_rural.duckdb"), read_only=True)
existentes = [linha[0] for linha in con.execute("SELECT table_name FROM information_schema.tables ORDER BY 1").fetchall()]
if nome not in existentes:
    sys.exit(f"Não achei '{nome}' no banco. O que existe: {', '.join(existentes)}")

df = con.execute(f'SELECT * FROM "{nome}"').df()
# Contagem que veio com casa decimal volta a ser número inteiro
for coluna in df.select_dtypes("float"):
    if (df[coluna].dropna() % 1 == 0).all():
        df[coluna] = df[coluna].astype("Int64")

destino = RAIZ / "dados" / "tratados" / f"{nome}.csv"
df.to_csv(destino, index=False, sep=";", decimal=",", encoding="utf-8-sig")
print(f"{len(df)} linhas em {destino.relative_to(RAIZ)}")
