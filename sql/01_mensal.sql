-- Mês a mês: admissões, desligamentos e saldo em Campinas, e o saldo da RMC inteira
-- para comparar. A coluna saldo_acumulado soma o saldo desde o primeiro mês
-- (função de janela com soma corrida).
WITH por_mes AS (
    SELECT
        competencia AS mes,
        SUM(CASE WHEN municipio = 350950 AND saldo = 1  THEN peso ELSE 0 END) AS admissoes,
        SUM(CASE WHEN municipio = 350950 AND saldo = -1 THEN peso ELSE 0 END) AS desligamentos,
        SUM(CASE WHEN municipio = 350950 THEN saldo * peso ELSE 0 END)        AS saldo,
        SUM(saldo * peso)                                                      AS saldo_rmc
    FROM movimentos
    GROUP BY competencia
)
SELECT
    mes, admissoes, desligamentos, saldo,
    SUM(saldo) OVER (ORDER BY mes ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS saldo_acumulado,
    saldo_rmc
FROM por_mes
ORDER BY mes;
