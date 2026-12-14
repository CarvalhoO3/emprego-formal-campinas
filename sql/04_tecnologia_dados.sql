-- Ocupações de tecnologia e dados em Campinas (lista fixa de códigos CBO,
-- marcada com tec_dados = 1 na tabela de ocupações): todas aparecem, mesmo as pequenas.
-- Inclui estatísticos, engenheiros e administradores de TI, analistas de TI,
-- programadores e técnicos de suporte. A última linha (cbo = 0) soma o grupo todo.
WITH tec AS (
    SELECT c.*
    FROM campinas c
    JOIN ocupacoes o ON o.cbo = c.cbo AND o.tec_dados = 1
),
-- GROUPING SETS não existe no SQLite: o total do grupo entra como mais uma "ocupação" (0)
tec_com_total AS (
    SELECT cbo, saldo, peso, tipomov, intermitente, parcial, horas, salario FROM tec
    UNION ALL
    SELECT 0,   saldo, peso, tipomov, intermitente, parcial, horas, salario FROM tec
),
mov AS (
    SELECT
        cbo,
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END)                AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END)                AS desligamentos,
        SUM(saldo * peso)                                             AS saldo
    FROM tec_com_total
    GROUP BY cbo
),
sal AS (
    SELECT cbo, salario,
           ROW_NUMBER() OVER (PARTITION BY cbo ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY cbo)                      AS n
    FROM tec_com_total
    -- mesmas regras da visão admissoes_salario
    WHERE saldo = 1 AND peso = 1 AND intermitente = 0 AND parcial = 0
      AND horas >= 30 AND salario > 0
),
mediana AS (
    SELECT cbo, AVG(salario) AS salario_mediano, MAX(n) AS n_salario
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY cbo
)
SELECT
    m.cbo,
    COALESCE(o.nome, 'Todas de tecnologia e dados') AS ocupacao,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(md.salario_mediano, 2) AS salario_mediano,
    md.n_salario
FROM mov m
LEFT JOIN ocupacoes o ON o.cbo = m.cbo
LEFT JOIN mediana md ON md.cbo = m.cbo
ORDER BY m.cbo = 0, m.admissoes DESC;
