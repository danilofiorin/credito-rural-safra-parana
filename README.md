# Quando a safra quebra, o produtor atrasa o pagamento?

O produtor rural costuma pegar crédito no banco para plantar e pagar depois da colheita. Este projeto cruza esses contratos, registrados no Banco Central, com a produção de soja, milho e trigo dos municípios do Paraná, para ver o que acontece com a dívida quando a colheita vai mal.

Aqui, crédito rural é só o **custeio de lavoura**: o empréstimo que paga semente, adubo, defensivo e as outras despesas da safra. Crédito para máquina, armazém, pecuária ou venda da produção fica de fora.

**Resposta: quase não atrasa.** O que cresce é o crédito alongado, aquele que o banco prorroga ou renegocia.

## Painel

![Página principal: crédito alongado e em atraso pela queda no rendimento](powerbi/prints/1_quando_a_safra_quebra.png)

![Mapa: rendimento da soja e crédito alongado em 2022](powerbi/prints/3_mapa.png)

Outras páginas: [visão geral do crédito](powerbi/prints/2_visao_geral.png) e [município](powerbi/prints/4_municipio.png).

O arquivo [powerbi/credito_rural_pr.pbix](powerbi/credito_rural_pr.pbix) abre no Power BI Desktop, que é gratuito. As medidas em DAX também podem ser lidas direto [aqui](powerbi/credito_rural_pr.SemanticModel/definition/tables/_Medidas.tmdl).

## Principais achados

1. **Safra quebrada vira prazo novo, não atraso.** Onde o rendimento caiu mais de 40%, 25,2% do valor contratado foi alongado e 1,9% atrasou. Onde o rendimento ficou igual ou acima da média, foram 9,4% e 2,7%.
2. **O atraso subiu mesmo com safra boa.** Foi de 1,1% na colheita de 2021 para 7,5% na de 2025, e se concentrou fora do Pronaf (agricultura familiar) e do Pronamp (médio produtor): 13,8%, contra 3,2% no Pronaf. Os dados não mostram o motivo.
3. **Menos crédito e menos seguro.** Descontada a inflação, o custeio caiu 42% da colheita de 2023 (R$ 21,8 bilhões) para a de 2026 (R$ 12,7 bilhões). A parte contratada sem seguro foi de 14,0% para 29,4%.

**O que não se confirmou:** que os municípios com mais crédito para cada R$ 100 colhidos atrasariam mais. Nas colheitas de 2023 a 2025, o terço mais exposto teve 2,7% em atraso, e o menos exposto, 4,2%.

## Dados

| Fonte | O que traz | Período |
|---|---|---|
| Banco Central, Matriz de Dados do Crédito Rural | valor e área do custeio por município, cultura, programa e seguro | contratos de jan/2013 a nov/2026 |
| Banco Central, microdados do Sicor | situação mês a mês de 721 mil contratos: em atraso, prorrogado, renegociado, prejuízo | contratos de 2019 a 2025 |
| IBGE, Produção Agrícola Municipal | área, produção, rendimento e valor | 2008 a 2025 |
| IBGE, IPCA | correção dos valores para dezembro de 2025 | mensal |
| IBGE, malha municipal | mapa | |

O detalhe de cada tabela e as regras de tratamento estão em [dados/DICIONARIO.md](dados/DICIONARIO.md).

## Modelo

```mermaid
erDiagram
    dim_municipio ||--o{ fato_custeio : cod_ibge
    dim_municipio ||--o{ fato_producao : cod_ibge
    dim_municipio ||--o{ fato_lavouras_total : cod_ibge
    dim_municipio ||--o{ fato_situacao_municipio : cod_ibge
    dim_safra ||--o{ fato_custeio : ano_colheita
    dim_safra ||--o{ fato_producao : ano_colheita
    dim_safra ||--o{ fato_lavouras_total : ano_colheita
    dim_safra ||--o{ fato_situacao : ano_colheita
    dim_safra ||--o{ fato_situacao_municipio : ano_colheita
    dim_cultura ||--o{ fato_custeio : id_cultura
    dim_cultura ||--o{ fato_producao : id_cultura
    dim_cultura ||--o{ fato_situacao : id_cultura
    dim_cultura ||--o{ fato_situacao_municipio : id_cultura
    dim_programa ||--o{ fato_custeio : cd_programa
    dim_programa ||--o{ fato_situacao : cd_programa
    dim_programa ||--o{ fato_situacao_municipio : cd_programa
    dim_seguro ||--o{ fato_custeio : cd_seguro
    dim_seguro ||--o{ fato_situacao : cd_seguro
```

## Como reproduzir

```
pip install -r requirements.txt
python scripts/01_baixar_dados.py
python scripts/02_tratar_dados.py
python scripts/03_situacao_dos_contratos.py
duckdb dados/credito_rural.duckdb -f sql/consultas.sql
python scripts/04_exportar_view.py vw_exposicao_municipio
python scripts/04_exportar_view.py vw_quebra_credito
```

O primeiro script baixa os dados das APIs do Banco Central e do IBGE. O segundo limpa, monta o modelo estrela e grava os CSVs e o banco DuckDB. O terceiro lê os microdados do Sicor (mais de 5 GB de download) e resume o que aconteceu com cada contrato. As consultas criam as duas views que o quarto script exporta para o painel, e precisam do [DuckDB](https://duckdb.org) instalado no computador.

Para só explorar os dados, os CSVs já estão prontos em `dados/tratados`.

Para atualizar o painel em outro computador, troque o caminho de cada CSV em Transformar dados > Configurações da fonte de dados.

## Estrutura

```
dados/brutos      arquivos como vieram das fontes
dados/tratados    modelo estrela em CSV
scripts           coleta e tratamento em Python
sql               consultas de análise
powerbi           painel, tema, malha do mapa e prints
```

## Limitações

- Só entra o crédito rural registrado no Sicor. Troca de insumo por grão e venda a prazo de revenda ou cooperativa ficam de fora.
- O Banco Central só publica o município dos contratos com Proagro ou com recurso público: 78% dos contratos e 52% do valor. A comparação entre municípios usa esses contratos. Os números do estado usam todos.
- Cada contrato é acompanhado por 18 meses. Atraso que aparece depois disso não entra.
- O microdado não diz por que o contrato foi prorrogado. Pode ser perda de safra ou decisão de vender mais tarde.
- "Sem seguro" significa que o contrato foi registrado sem adesão a Proagro ou seguro rural. O produtor pode ter seguro contratado por fora.
- O ano da colheita é definido por cultura e mês do contrato. Na conferência com a data de colheita dos contratos, a regra acertou 99,3% do valor.
- O rendimento é a média do município e pode esconder perdas localizadas.

## Fontes

- Banco Central do Brasil, [Matriz de Dados do Crédito Rural](https://dadosabertos.bcb.gov.br/dataset/matrizdadoscreditorural), licença ODbL.
- Banco Central do Brasil, [Tabelas e microdados do crédito rural e do Proagro](https://www.bcb.gov.br/estabilidadefinanceira/tabelas-credito-rural-proagro).
- IBGE, [Produção Agrícola Municipal](https://sidra.ibge.gov.br/pesquisa/pam/tabelas), tabelas 1612 e 5457.
- IBGE, IPCA, tabela 1737 do SIDRA.

Autor: Danilo Cadedo Fiorin
