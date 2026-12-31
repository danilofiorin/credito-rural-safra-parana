-- Consultas do projeto, em DuckDB. As tabelas e colunas estão explicadas em dados/DICIONARIO.md


-- ============================== CRÉDITO E PRODUÇÃO

-- 1) Quanto o Paraná contratou de custeio em cada colheita, por cultura?
--    Em R$ milhões: valor da época e valor a preços de dezembro de 2025.

SELECT f.ano_colheita, c.cultura,
       SUM(f.valor_custeio) / 1000000 AS custeio_mi,
       SUM(f.valor_custeio_real) / 1000000 AS custeio_real_mi
FROM fato_custeio f
JOIN dim_cultura c ON c.id_cultura = f.id_cultura
GROUP BY f.ano_colheita, c.cultura
ORDER BY f.ano_colheita, c.cultura;

-- 2) Quais os 10 municípios com mais custeio de soja na colheita de 2025?
--    Resultado: Guarapuava em primeiro, com R$ 166,2 milhões. Os 10 somam 14% do total do estado.

SELECT m.municipio,
       SUM(f.valor_custeio) / 1000000 AS custeio_mi
FROM fato_custeio f
JOIN dim_municipio m ON m.cod_ibge = f.cod_ibge
JOIN dim_cultura c ON c.id_cultura = f.id_cultura
WHERE c.cultura = 'Soja' AND f.ano_colheita = 2025
GROUP BY m.municipio
ORDER BY custeio_mi DESC
LIMIT 10;

-- 3) Qual a fatia de Pronaf, Pronamp e demais produtores em cada colheita?
--    Resultado: o Pronamp foi de 30,7% em 2022 para 51,6% em 2026.

WITH total AS (
    SELECT f.ano_colheita, c.programa,
           SUM(f.valor_custeio) / 1000000 AS custeio_mi
    FROM fato_custeio f
    JOIN dim_programa c ON c.cd_programa = f.cd_programa
    GROUP BY f.ano_colheita, c.programa
)
SELECT ano_colheita, programa, custeio_mi,
       100 * custeio_mi / SUM(custeio_mi) OVER (PARTITION BY ano_colheita) AS pct
FROM total
ORDER BY ano_colheita, programa;

-- 4) Quanto do custeio foi contratado sem seguro, por colheita e cultura?
--    A colheita de 2027 fica de fora porque ainda está sendo contratada.
--    Resultado: somando as três culturas, 14,0% na colheita de 2023 e 29,4% na de 2026.

SELECT f.ano_colheita, c.cultura,
       SUM(f.valor_custeio) / 1000000 AS custeio_mi,
       100 * SUM(CASE WHEN f.cd_seguro = 9 THEN f.valor_custeio ELSE 0 END)
           / SUM(f.valor_custeio) AS pct_sem_seguro
FROM fato_custeio f
JOIN dim_cultura c ON c.id_cultura = f.id_cultura
WHERE f.ano_colheita <= 2026
GROUP BY f.ano_colheita, c.cultura
ORDER BY f.ano_colheita, c.cultura;

-- 5) Quanto tem de custeio para cada R$ 100 de produção de soja, por município, na colheita de 2025?
--    Cada tabela fato é somada antes do JOIN. Juntar direto repetiria a produção em cada linha de
--    crédito, e a produção de soja do estado viraria R$ 1,5 trilhão em vez de R$ 42,5 bilhões.

WITH custeio AS (
    SELECT cod_ibge, id_cultura, ano_colheita,
           SUM(valor_custeio) AS total_custeio
    FROM fato_custeio
    GROUP BY cod_ibge, id_cultura, ano_colheita
),
producao AS (
    SELECT cod_ibge, id_cultura, ano_colheita,
           SUM(valor_producao) AS total_producao
    FROM fato_producao
    GROUP BY cod_ibge, id_cultura, ano_colheita
)
SELECT m.municipio,
       c.total_custeio / 1000000 AS custeio_mi,
       p.total_producao / 1000000 AS producao_mi,
       100 * c.total_custeio / p.total_producao AS credito_por_100
FROM custeio c
JOIN producao p ON p.cod_ibge = c.cod_ibge
               AND p.id_cultura = c.id_cultura
               AND p.ano_colheita = c.ano_colheita
JOIN dim_municipio m ON m.cod_ibge = c.cod_ibge
WHERE c.id_cultura = 1 AND c.ano_colheita = 2025
ORDER BY credito_por_100 DESC;

-- 6) Quantos municípios quebraram a safra de soja em cada colheita?
--    Quebra: rendimento abaixo de 80% da média das 5 colheitas anteriores do próprio município.
--    Resultado: 227 municípios em 2022, o ano da seca.

WITH base AS (
    SELECT cod_ibge, ano_colheita, rendimento_kg_ha,
           AVG(rendimento_kg_ha) OVER w AS media_5,
           COUNT(*) OVER w AS colheitas_antes
    FROM fato_producao
    WHERE id_cultura = 1
    WINDOW w AS (
        PARTITION BY cod_ibge
        ORDER BY ano_colheita
        ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
    )
)
SELECT ano_colheita, COUNT(*) AS municipios_com_quebra
FROM base
WHERE colheitas_antes = 5 AND rendimento_kg_ha < 0.8 * media_5
GROUP BY ano_colheita
ORDER BY ano_colheita;

-- 7) Onde o custeio cresceu mais que o valor da produção?
--    Compara a média de 2023 a 2025 com a de 2014 a 2016. Acima de 1, o crédito cresceu mais.
--    Só municípios com custeio médio de pelo menos R$ 10 milhões por colheita.
--    A inflação é a mesma nos dois lados da divisão, então se cancela.
--    Resultado: 178 de 286 municípios ficaram acima de 1.

WITH custeio_ano AS (
    SELECT cod_ibge, ano_colheita, SUM(valor_custeio) AS custeio
    FROM fato_custeio
    GROUP BY cod_ibge, ano_colheita
),
producao_ano AS (
    SELECT cod_ibge, ano_colheita, SUM(valor_producao) AS producao
    FROM fato_producao
    GROUP BY cod_ibge, ano_colheita
),
c AS (
    SELECT cod_ibge,
           AVG(CASE WHEN ano_colheita BETWEEN 2014 AND 2016 THEN custeio END) AS custeio_antes,
           AVG(CASE WHEN ano_colheita BETWEEN 2023 AND 2025 THEN custeio END) AS custeio_depois
    FROM custeio_ano
    GROUP BY cod_ibge
),
p AS (
    SELECT cod_ibge,
           AVG(CASE WHEN ano_colheita BETWEEN 2014 AND 2016 THEN producao END) AS producao_antes,
           AVG(CASE WHEN ano_colheita BETWEEN 2023 AND 2025 THEN producao END) AS producao_depois
    FROM producao_ano
    GROUP BY cod_ibge
)
SELECT m.municipio,
       (c.custeio_depois / c.custeio_antes) / (p.producao_depois / p.producao_antes) AS crescimento_relativo
FROM c
JOIN p ON p.cod_ibge = c.cod_ibge
JOIN dim_municipio m ON m.cod_ibge = c.cod_ibge
WHERE c.custeio_depois >= 10000000
ORDER BY crescimento_relativo DESC;

-- 8) Indicadores de exposição, uma linha por município (os 286 da pergunta 7).
--    Vira a tabela da página Município do painel.

CREATE OR REPLACE VIEW vw_exposicao_municipio AS
WITH custeio_ano AS (
    SELECT cod_ibge, ano_colheita,
           SUM(valor_custeio) AS custeio,
           SUM(CASE WHEN cd_seguro = 9 THEN valor_custeio ELSE 0 END) AS sem_seguro
    FROM fato_custeio
    GROUP BY cod_ibge, ano_colheita
),
producao_ano AS (
    SELECT cod_ibge, ano_colheita,
           SUM(valor_producao) AS producao,
           SUM(CASE WHEN id_cultura = 1 THEN valor_producao ELSE 0 END) AS producao_soja
    FROM fato_producao
    GROUP BY cod_ibge, ano_colheita
),
c AS (
    SELECT cod_ibge,
           AVG(CASE WHEN ano_colheita BETWEEN 2014 AND 2016 THEN custeio END) AS custeio_antes,
           AVG(CASE WHEN ano_colheita BETWEEN 2023 AND 2025 THEN custeio END) AS custeio_depois,
           100 * SUM(CASE WHEN ano_colheita = 2026 THEN sem_seguro END)
               / SUM(CASE WHEN ano_colheita = 2026 THEN custeio END) AS pct_sem_seguro
    FROM custeio_ano
    GROUP BY cod_ibge
),
p AS (
    SELECT cod_ibge,
           AVG(CASE WHEN ano_colheita BETWEEN 2014 AND 2016 THEN producao END) AS producao_antes,
           AVG(CASE WHEN ano_colheita BETWEEN 2023 AND 2025 THEN producao END) AS producao_depois,
           SUM(CASE WHEN ano_colheita BETWEEN 2023 AND 2025 THEN producao_soja END) AS soja_depois
    FROM producao_ano
    GROUP BY cod_ibge
),
lavouras AS (
    SELECT cod_ibge, SUM(valor_total_lavouras) AS total_lavouras
    FROM fato_lavouras_total
    WHERE ano_colheita BETWEEN 2023 AND 2025
    GROUP BY cod_ibge
),
rendimento AS (
    SELECT cod_ibge, ano_colheita, rendimento_kg_ha,
           AVG(rendimento_kg_ha) OVER w AS media_5,
           COUNT(*) OVER w AS colheitas_antes
    FROM fato_producao
    WHERE id_cultura = 1
    WINDOW w AS (
        PARTITION BY cod_ibge
        ORDER BY ano_colheita
        ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
    )
),
quebras AS (
    SELECT cod_ibge, COUNT(*) AS quebras_soja
    FROM rendimento
    WHERE colheitas_antes = 5
      AND rendimento_kg_ha < 0.8 * media_5
      AND ano_colheita BETWEEN 2014 AND 2025
    GROUP BY cod_ibge
)
SELECT c.cod_ibge,
       c.custeio_depois / 1000000 AS custeio_medio_mi,
       100 * c.custeio_depois / p.producao_depois AS credito_por_100,
       (c.custeio_depois / c.custeio_antes) / (p.producao_depois / p.producao_antes) AS crescimento_relativo,
       COALESCE(q.quebras_soja, 0) AS quebras_soja,
       c.pct_sem_seguro,
       100 * p.soja_depois / l.total_lavouras AS pct_soja
FROM c
JOIN p ON p.cod_ibge = c.cod_ibge
JOIN lavouras l ON l.cod_ibge = c.cod_ibge
LEFT JOIN quebras q ON q.cod_ibge = c.cod_ibge
WHERE c.custeio_depois >= 10000000;


-- ============================== ATRASO E ALONGAMENTO

-- 9) Quanto do custeio atrasou e quanto foi alongado em cada colheita?
--    Resultado: 1,9% em atraso e 24,4% alongado em 2022. Em 2025, 7,5% e 7,8%.

SELECT ano_colheita,
       100 * SUM(valor_atraso) / SUM(valor_contratado) AS pct_atraso,
       100 * SUM(valor_alongado) / SUM(valor_contratado) AS pct_alongado
FROM fato_situacao
GROUP BY ano_colheita
ORDER BY ano_colheita;

-- 10) Quem concentrou o atraso da colheita de 2025? Por programa e por tipo de seguro.

SELECT p.programa,
       100 * SUM(valor_atraso) / SUM(valor_contratado) AS pct_atraso
FROM fato_situacao f
JOIN dim_programa p ON p.cd_programa = f.cd_programa
WHERE f.ano_colheita = 2025
GROUP BY p.programa
ORDER BY pct_atraso DESC;

SELECT p.seguro,
       100 * SUM(valor_atraso) / SUM(valor_contratado) AS pct_atraso
FROM fato_situacao f
JOIN dim_seguro p ON p.cd_seguro = f.cd_seguro
WHERE f.ano_colheita = 2025
GROUP BY p.seguro
ORDER BY pct_atraso DESC;

-- 11) Quando a safra quebra, o produtor atrasa o pagamento?
--    Junta a situação dos contratos com o rendimento de cada município, cultura e colheita, e separa
--    pela queda em relação à média das 5 colheitas anteriores. Vira o gráfico principal do painel.
--    Resultado: com queda acima de 40%, 25,2% foi alongado e 1,9% atrasou. Sem queda, 9,4% e 2,7%.

CREATE OR REPLACE VIEW vw_quebra_credito AS
WITH base AS (
    SELECT cod_ibge, id_cultura, ano_colheita, rendimento_kg_ha,
           AVG(rendimento_kg_ha) OVER w AS media_5,
           COUNT(*) OVER w AS colheitas_antes
    FROM fato_producao
    WINDOW w AS (
        PARTITION BY cod_ibge, id_cultura
        ORDER BY ano_colheita
        ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
    )
),
faixas AS (
    SELECT cod_ibge, id_cultura, ano_colheita,
           CASE WHEN rendimento_kg_ha < 0.6 * media_5 THEN '1. queda acima de 40%'
                WHEN rendimento_kg_ha < 0.8 * media_5 THEN '2. queda de 20% a 40%'
                WHEN rendimento_kg_ha < media_5 THEN '3. queda de até 20%'
                ELSE '4. igual ou maior'
           END AS faixa
    FROM base
    WHERE colheitas_antes = 5
)
SELECT s.ano_colheita, s.id_cultura, s.cd_programa, x.faixa,
       SUM(s.contratos) AS contratos,
       SUM(s.valor_contratado) AS valor_contratado,
       SUM(s.valor_atraso) AS valor_atraso,
       SUM(s.valor_alongado) AS valor_alongado
FROM fato_situacao_municipio s
JOIN faixas x ON x.cod_ibge = s.cod_ibge
             AND x.id_cultura = s.id_cultura
             AND x.ano_colheita = s.ano_colheita
GROUP BY s.ano_colheita, s.id_cultura, s.cd_programa, x.faixa;

SELECT faixa,
       100 * SUM(valor_atraso) / SUM(valor_contratado) AS pct_atraso,
       100 * SUM(valor_alongado) / SUM(valor_contratado) AS pct_alongado
FROM vw_quebra_credito
GROUP BY faixa
ORDER BY faixa;

-- 12) O município mais exposto atrasou mais?
--    Divide os 286 municípios em três grupos, do menor para o maior crédito por R$ 100 de produção.
--    Resultado: não. O grupo menos exposto teve 4,2% em atraso, e o mais exposto, 2,7%.

WITH grupos AS (
    SELECT cod_ibge,
           NTILE(3) OVER (ORDER BY credito_por_100) AS grupo
    FROM vw_exposicao_municipio
)
SELECT g.grupo,
       100 * SUM(s.valor_atraso) / SUM(s.valor_contratado) AS pct_atraso
FROM fato_situacao_municipio s
JOIN grupos g ON g.cod_ibge = s.cod_ibge
WHERE s.ano_colheita BETWEEN 2023 AND 2025
GROUP BY g.grupo
ORDER BY g.grupo;
