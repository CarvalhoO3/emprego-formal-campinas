-- Faixa de idade de quem foi admitido ou desligado em Campinas.
-- Idades fora de 14 a 90 anos são tratadas como erro de registro e ficam de fora.
WITH base AS (
    SELECT *,
        CASE
            WHEN idade BETWEEN 14 AND 17 THEN '14 a 17'
            WHEN idade BETWEEN 18 AND 24 THEN '18 a 24'
            WHEN idade BETWEEN 25 AND 29 THEN '25 a 29'
            WHEN idade BETWEEN 30 AND 39 THEN '30 a 39'
            WHEN idade BETWEEN 40 AND 49 THEN '40 a 49'
            WHEN idade BETWEEN 50 AND 64 THEN '50 a 64'
            WHEN idade BETWEEN 65 AND 90 THEN '65 ou mais'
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
    SELECT faixa, salario,
           ROW_NUMBER() OVER (PARTITION BY faixa ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY faixa)                      AS n
    FROM base
    WHERE faixa IS NOT NULL AND saldo = 1 AND peso = 1 AND intermitente = 0
      AND parcial = 0 AND horas >= 30 AND salario > 0
),
mediana AS (
    SELECT faixa, AVG(salario) AS salario_mediano
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY faixa
)
SELECT
    m.faixa AS faixa_idade,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(100.0 * m.admissoes / SUM(m.admissoes) OVER (), 1) AS pct_admissoes,
    ROUND(md.salario_mediano, 2) AS salario_mediano
FROM mov m LEFT JOIN mediana md ON md.faixa = m.faixa
ORDER BY m.faixa;
