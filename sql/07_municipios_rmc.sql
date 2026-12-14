-- Os 20 municípios da Região Metropolitana de Campinas lado a lado:
-- admissões, saldo, saldo como % das admissões e salário mediano de entrada.
WITH mov AS (
    SELECT municipio,
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END) AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END) AS desligamentos,
        SUM(saldo * peso)                              AS saldo
    FROM movimentos GROUP BY municipio
),
sal AS (
    SELECT municipio, salario,
           ROW_NUMBER() OVER (PARTITION BY municipio ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY municipio)                      AS n
    FROM admissoes_salario
),
mediana AS (
    SELECT municipio, AVG(salario) AS salario_mediano
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY municipio
)
SELECT
    m.municipio, mu.nome AS municipio_nome,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(100.0 * m.saldo / m.admissoes, 1)                    AS saldo_pct_das_admissoes,
    ROUND(100.0 * m.admissoes / SUM(m.admissoes) OVER (), 1)   AS pct_admissoes_rmc,
    ROUND(md.salario_mediano, 2)                               AS salario_mediano
FROM mov m
JOIN municipios mu ON mu.municipio = m.municipio
LEFT JOIN mediana md ON md.municipio = m.municipio
ORDER BY m.admissoes DESC;
