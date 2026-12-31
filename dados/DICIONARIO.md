# Dicionário de dados

Dados baixados em 30/12/2026. As mesmas tabelas estão em `tratados/*.csv` (separador `;` e vírgula decimal) e no banco `credito_rural.duckdb`, que os scripts geram.

## Fatos

### fato_custeio (248.390 linhas)
Custeio contratado. Uma linha por município, cultura, mês, programa e tipo de seguro. Contratos de jan/2013 a nov/2026.

| Coluna | O que é |
|---|---|
| cod_ibge | município do contrato no Sicor |
| id_cultura | 1 soja, 2 milho, 3 trigo |
| data_contrato | primeiro dia do mês em que o contrato foi emitido |
| ano_colheita | ano em que a lavoura financiada é colhida (ver regra abaixo) |
| cd_programa | 1 Pronaf, 50 Pronamp, 999 sem programa específico |
| cd_seguro | tipo de seguro informado no contrato |
| valor_custeio | R$ da época |
| valor_custeio_real | R$ de dezembro de 2025, corrigido pelo IPCA do mês |
| area_financiada_ha | hectares financiados, vazio antes de jul/2015 |

### fato_producao (19.322 linhas)
Produção agrícola do IBGE (PAM, tabela 1612). Uma linha por município, cultura e ano, de 2008 a 2025.

| Coluna | O que é |
|---|---|
| cod_ibge, id_cultura, ano_colheita | chaves |
| area_plantada_ha, area_colhida_ha | hectares |
| producao_t | toneladas |
| rendimento_kg_ha | kg por hectare colhido |
| valor_producao | R$ da época |
| valor_producao_real | R$ de dezembro de 2025, corrigido pelo IPCA médio do ano |

### fato_lavouras_total (7.182 linhas)
Soma de todas as lavouras do município (PAM, tabela 5457). Serve para medir a dependência de uma cultura.

| Coluna | O que é |
|---|---|
| cod_ibge, ano_colheita | chaves |
| area_total_ha | hectares plantados ou destinados à colheita, todas as lavouras |
| valor_total_lavouras | R$ da época |

### fato_situacao (150 linhas)
O que aconteceu com os contratos até 18 meses depois de assinados. Uma linha por colheita, cultura, programa e seguro, somando o estado todo. Tem todos os contratos das colheitas de 2020 a 2025.

### fato_situacao_municipio (14.921 linhas)
A mesma coisa por município, colheita, cultura e programa, mas só com os contratos em que o Banco Central publica o município: 78% dos contratos e 52% do valor.

Colunas das duas:

| Coluna | O que é |
|---|---|
| contratos, valor_contratado | quantos são e quanto somam, em R$ da época |
| contratos_atraso, valor_atraso | contratos que apareceram em atraso, inadimplentes ou como prejuízo em algum mês |
| valor_inadimplente | só os que chegaram a inadimplente ou prejuízo. Esse código costuma aparecer três meses depois do atraso |
| contratos_alongados, valor_alongado | contratos prorrogados ou renegociados |

O valor é sempre o do contrato inteiro, e não a parcela que ficou sem pagar. Um contrato pode ter atrasado e sido alongado, e aí conta nos dois.

## Tabelas das consultas

Views criadas em `sql/consultas.sql` e exportadas para o painel.

### vw_exposicao_municipio (286 linhas)
Pergunta 8. Uma linha por município com pelo menos R$ 10 milhões de custeio por colheita, na média de 2023 a 2025.

| Coluna | O que é |
|---|---|
| cod_ibge | município |
| custeio_medio_mi | custeio médio por colheita, de 2023 a 2025, em R$ milhões da época |
| credito_por_100 | custeio para cada R$ 100 de produção, de 2023 a 2025 |
| crescimento_relativo | crescimento do custeio dividido pelo da produção, de 2014 a 2016 até 2023 a 2025. Acima de 1, o crédito cresceu mais |
| quebras_soja | colheitas de soja de 2014 a 2025 com rendimento abaixo de 80% da média das 5 anteriores |
| pct_sem_seguro | % do custeio da colheita de 2026 contratado sem seguro |
| pct_soja | % da soja no valor de todas as lavouras, de 2023 a 2025 |

### vw_quebra_credito (198 linhas)
Pergunta 11. Situação dos contratos por colheita, cultura, programa e faixa de queda no rendimento. Usa a `fato_situacao_municipio`, então só entram contratos com município publicado.

| Coluna | O que é |
|---|---|
| ano_colheita, id_cultura, cd_programa | chaves |
| faixa | rendimento do município comparado com a média das 5 colheitas anteriores dele |
| contratos, valor_contratado, valor_atraso, valor_alongado | como na `fato_situacao` |

## Dimensões

| Tabela | Chave | O que tem |
|---|---|---|
| dim_municipio (399) | cod_ibge | nome, microrregião, mesorregião, região imediata, região intermediária, latitude e longitude |
| dim_cultura (3) | id_cultura | nome e os códigos no Sicor e na PAM |
| dim_programa (3) | cd_programa | programa e público |
| dim_seguro (5) | cd_seguro | tipo de seguro e situação (com seguro, sem seguro, não informado) |
| dim_safra (20) | ano_colheita | nome da safra (2024/25) e o que dá para usar em cada ano |

Colunas da `dim_safra`:

| Coluna | Vale "Sim" quando |
|---|---|
| custeio_completo | todos os meses de contratação daquela colheita já estão na base (2014 a 2026) |
| tem_producao | o IBGE já publicou a produção (até 2025) |
| tem_area_financiada | a área está preenchida na colheita inteira (2017 a 2026) |
| comparavel | tem custeio completo e produção (2014 a 2025) |
| tem_situacao | dá para ver atraso e alongamento (2020 a 2025) |

## Regras aplicadas no tratamento

**Ano da colheita.** O Banco Central registra o mês do contrato e o IBGE registra o ano da colheita. Para juntar os dois, o contrato vai para o ano seguinte a partir de um mês de corte:

| Cultura | Contrato vale para a colheita do ano seguinte a partir de |
|---|---|
| Soja | fevereiro |
| Milho | maio |
| Trigo | setembro |

Na conferência com a data de colheita dos 721 mil contratos do Paraná emitidos de 2019 a 2025, a regra acertou 99,3% do valor. Usar o ano do Plano Safra (julho a junho) para as três culturas acertaria 79,5%, porque boa parte do custeio da soja é contratada entre março e junho.

**Só lavoura.** Fica só a modalidade 1 (lavoura). Beneficiamento e industrialização saem, porque não financiam plantio.

**Situação em 18 meses.** Cada contrato é acompanhado por 18 meses a partir do mês em que foi assinado. O custeio costuma vencer em 8 a 12 meses, então sobra tempo para ver se atrasou. O trigo da colheita de 2025 ainda não fechou esse prazo em 14% do valor.

**Município dos contratos.** O Banco Central só publica o município dos contratos com Proagro ou com recurso público. Isso cobre 93% do valor no Pronaf, 51% no Pronamp e 23% nos demais. Por isso, para comparar municípios, o mais seguro é olhar o Pronaf.

**Alongamento não é sempre aperto.** O microdado não diz o motivo da prorrogação.

**Área zerada.** Até junho de 2015 a área vem zero no Sicor. Aqui ela fica vazia, para não estragar a média por hectare.

**Municípios.** 392 dos 399 municípios têm custeio de soja, milho ou trigo na base. Os outros sete aparecem só na `dim_municipio`.

**Valores do IBGE.** O traço (`-`) vira zero, e as linhas sem área plantada saem. O único `...` (dado não disponível) é Curitiba em 2009, que também sai.

## Conferências feitas
- Custeio dos municípios somado por ano e cultura: igual ao total do Paraná publicado pelo próprio Banco Central, nos 14 anos.
- Contratos somados por ano: iguais ao total da API do Banco Central, de 2019 a 2025.
- Produção dos municípios somada: área e quantidade iguais ao total do Paraná no IBGE. No valor da produção, a maior diferença é de R$ 164 mil no estado inteiro.

## Arquivos brutos

| Arquivo | Origem |
|---|---|
| sicor_custeio_pr.csv.gz | Banco Central, Matriz de Dados do Crédito Rural, `CusteioMunicipioProduto` |
| sicor_contratos_pr.parquet | Banco Central, microdados do Sicor: 721.517 contratos de 2019 a 2025, sem o número do contrato. Traz o primeiro mês em que cada um apareceu em cada situação. Fica fora do repositório: o script 03 gera |
| ibge_pam_pr.csv.gz | IBGE, tabela 1612 |
| ibge_pam_total_pr.csv.gz | IBGE, tabela 5457 |
| ibge_ipca.csv | IBGE, tabela 1737, número-índice |
| ibge_municipios_pr.csv | IBGE, API de localidades |
| ibge_malha_pr.geojson | IBGE, API de malhas |
