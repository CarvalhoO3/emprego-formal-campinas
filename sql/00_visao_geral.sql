-- Visão geral de Campinas no período: quantas admissões, quantos desligamentos,
-- o saldo (admissões menos desligamentos) e o salário mediano de entrada.
-- Mediana em SQLite (não existe função pronta): numera os salários em ordem com
-- ROW_NUMBER e pega o do meio (ou a média dos dois do meio quando o total é par).
WITH totais AS (
    SELECT
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END)          AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END)          AS desligamentos,
        SUM(saldo * peso)                                       AS saldo,
        MIN(competencia)                                        AS primeiro_mes,
        MAX(competencia)                                        AS ultimo_mes,
        -- desligamento a pedido do trabalhador: tipo 40
        SUM(CASE WHEN tipomov = 40 THEN peso ELSE 0 END)        AS desl_a_pedido
    FROM campinas
),
sal AS (
    SELECT salario,
           ROW_NUMBER() OVER (ORDER BY salario) AS ordem,
           COUNT(*) OVER ()                     AS n
    FROM admissoes_salario
    WHERE municipio = 350950
),
mediana AS (
    SELECT AVG(salario) AS salario_mediano, MAX(n) AS admissoes_com_salario
    FROM sal
    WHERE ordem IN ((n + 1) / 2, (n + 2) / 2)
)
SELECT
    t.*,
    ROUND(100.0 * t.saldo / t.admissoes, 1)                     AS saldo_pct_das_admissoes,
    ROUND(100.0 * t.desl_a_pedido / t.desligamentos, 1)         AS pct_desl_a_pedido,
    ROUND(m.salario_mediano, 2)                                 AS salario_mediano,
    m.admissoes_com_salario
FROM totais t, mediana m;
