-- Ocupações (CBO 2002) em Campinas com 50 admissões ou mais no período:
-- saldo, salário mediano de entrada, idade mediana de quem foi admitido e
-- quantos admitidos tinham superior completo. Esta tabela alimenta a busca do painel.
WITH mov AS (
    SELECT
        cbo,
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END)                       AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END)                       AS desligamentos,
        SUM(saldo * peso)                                                    AS saldo,
        SUM(CASE WHEN saldo = 1 AND instrucao IN (9, 10, 11, 80) THEN peso ELSE 0 END) AS adm_superior
    FROM campinas
    GROUP BY cbo
),
sal AS (
    SELECT cbo, salario,
           ROW_NUMBER() OVER (PARTITION BY cbo ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY cbo)                      AS n
    FROM admissoes_salario
    WHERE municipio = 350950
),
med_sal AS (
    SELECT cbo, AVG(salario) AS salario_mediano, MAX(n) AS n_salario
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY cbo
),
ida AS (
    SELECT cbo, idade,
           ROW_NUMBER() OVER (PARTITION BY cbo ORDER BY idade) AS ordem,
           COUNT(*) OVER (PARTITION BY cbo)                    AS n
    FROM campinas
    WHERE saldo = 1 AND peso = 1 AND idade BETWEEN 14 AND 90
),
med_ida AS (
    SELECT cbo, AVG(idade) AS idade_mediana
    FROM ida WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY cbo
)
SELECT
    m.cbo,
    COALESCE(o.nome, 'Ocupação ' || m.cbo)                AS ocupacao,
    o.grande_grupo,
    o.tec_dados,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(ms.salario_mediano, 2)                          AS salario_mediano,
    ms.n_salario,
    ROUND(mi.idade_mediana, 1)                            AS idade_mediana,
    ROUND(100.0 * m.adm_superior / m.admissoes, 1)        AS pct_superior
FROM mov m
LEFT JOIN ocupacoes o  ON o.cbo = m.cbo
LEFT JOIN med_sal  ms  ON ms.cbo = m.cbo
LEFT JOIN med_ida  mi  ON mi.cbo = m.cbo
WHERE m.admissoes >= 50
ORDER BY m.saldo DESC;
