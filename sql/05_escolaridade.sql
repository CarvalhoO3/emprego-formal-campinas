-- Escolaridade de quem foi admitido ou desligado em Campinas, em 5 faixas,
-- com o salário mediano de entrada de cada faixa.
WITH base AS (
    SELECT *,
        CASE
            WHEN instrucao BETWEEN 1 AND 5        THEN 1
            WHEN instrucao = 6                    THEN 2
            WHEN instrucao = 7                    THEN 3
            WHEN instrucao = 8                    THEN 4
            WHEN instrucao IN (9, 10, 11, 80)     THEN 5
        END AS faixa
    FROM campinas
),
mov AS (
    SELECT faixa,
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END) AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END) AS desligamentos,
        SUM(saldo * peso)                              AS saldo
    FROM base WHERE faixa IS NOT NULL GROUP BY faixa
),
sal AS (
    SELECT b.faixa, b.salario,
           ROW_NUMBER() OVER (PARTITION BY b.faixa ORDER BY b.salario) AS ordem,
           COUNT(*) OVER (PARTITION BY b.faixa)                        AS n
    FROM base b
    WHERE b.faixa IS NOT NULL AND b.saldo = 1 AND b.peso = 1 AND b.intermitente = 0
      AND b.parcial = 0 AND b.horas >= 30 AND b.salario > 0
),
mediana AS (
    SELECT faixa, AVG(salario) AS salario_mediano
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY faixa
)
SELECT
    m.faixa AS ordem,
    CASE m.faixa
        WHEN 1 THEN 'Até fundamental completo'
        WHEN 2 THEN 'Médio incompleto'
        WHEN 3 THEN 'Médio completo'
        WHEN 4 THEN 'Superior incompleto'
        WHEN 5 THEN 'Superior completo ou mais'
    END AS escolaridade,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(100.0 * m.admissoes / SUM(m.admissoes) OVER (), 1) AS pct_admissoes,
    ROUND(md.salario_mediano, 2) AS salario_mediano
FROM mov m LEFT JOIN mediana md ON md.faixa = m.faixa
ORDER BY m.faixa;
