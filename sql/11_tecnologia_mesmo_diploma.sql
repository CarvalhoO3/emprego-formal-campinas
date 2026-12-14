-- A pergunta principal do projeto: quem entra numa vaga de tecnologia e dados em Campinas
-- ganha quanto a mais do que quem entra, com o mesmo diploma, em outra ocupação?
--
-- Comparar a mediana de tecnologia com a mediana da cidade inteira seria injusto: a parte
-- de admitidos com superior completo é muito maior em tecnologia do que no resto
-- (o analise.py mede as duas). Por isso a comparação é feita dentro de cada faixa de
-- escolaridade.
--
-- Passos:
--   1. base     : admissões de jornada cheia (visão admissoes_salario) de Campinas, com a
--                 faixa de escolaridade e a marca de tecnologia e dados da ocupação.
--   2. ordenado : numera os salários dentro de cada faixa e grupo (ROW_NUMBER) e corta em
--                 quartos (NTILE), tudo com função de janela.
--   3. resumo   : mediana (o do meio, ou a média dos dois do meio) e quartis por grupo.
--   4. final    : põe a mediana das outras ocupações da mesma faixa ao lado de cada linha
--                 (MAX ... OVER PARTITION BY faixa) e calcula a diferença.
-- O intervalo de confiança e o teste ficam no analise.py (bootstrap e Mann-Whitney),
-- que confere se as medianas daqui batem com as dele.
WITH base AS (
    SELECT
        a.salario,
        o.tec_dados AS tec,
        CASE
            WHEN a.instrucao = 7                THEN 3
            WHEN a.instrucao = 8                THEN 4
            WHEN a.instrucao IN (9, 10, 11, 80) THEN 5
        END AS faixa
    FROM admissoes_salario a
    JOIN ocupacoes o ON o.cbo = a.cbo
    WHERE a.municipio = 350950
),
ordenado AS (
    SELECT
        faixa, tec, salario,
        ROW_NUMBER() OVER (PARTITION BY faixa, tec ORDER BY salario) AS ordem,
        COUNT(*)     OVER (PARTITION BY faixa, tec)                  AS n,
        NTILE(4)     OVER (PARTITION BY faixa, tec ORDER BY salario) AS quarto
    FROM base
    WHERE faixa IS NOT NULL
),
resumo AS (
    SELECT
        faixa, tec,
        MAX(n)                                                                   AS admissoes,
        AVG(CASE WHEN ordem IN ((n + 1) / 2, (n + 2) / 2) THEN salario END)      AS mediana,
        MAX(CASE WHEN quarto = 1 THEN salario END)                               AS quartil_1,
        MAX(CASE WHEN quarto = 3 THEN salario END)                               AS quartil_3
    FROM ordenado
    GROUP BY faixa, tec
),
final AS (
    SELECT
        r.*,
        MAX(CASE WHEN tec = 0 THEN mediana END) OVER (PARTITION BY faixa) AS mediana_outras
    FROM resumo r
)
SELECT
    faixa,
    CASE faixa
        WHEN 3 THEN 'Médio completo'
        WHEN 4 THEN 'Superior incompleto'
        WHEN 5 THEN 'Superior completo ou mais'
    END                                              AS escolaridade,
    CASE tec WHEN 1 THEN 'Tecnologia e dados' ELSE 'Outras ocupações' END AS grupo,
    admissoes,
    ROUND(mediana, 2)                                AS mediana,
    ROUND(quartil_1, 2)                              AS quartil_1,
    ROUND(quartil_3, 2)                              AS quartil_3,
    ROUND(mediana - mediana_outras, 2)               AS diferenca_para_outras,
    ROUND(mediana / mediana_outras, 3)               AS razao_para_outras
FROM final
ORDER BY faixa, tec DESC;
