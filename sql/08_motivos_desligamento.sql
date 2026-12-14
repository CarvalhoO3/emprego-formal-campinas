-- Por que os vínculos terminam em Campinas: tipo de desligamento.
-- Os códigos e nomes vêm do dicionário do Novo CAGED (tabela tipos_movimentacao).
SELECT
    t.tipomov,
    tm.nome AS motivo,
    t.desligamentos,
    ROUND(100.0 * t.desligamentos / SUM(t.desligamentos) OVER (), 1) AS pct
FROM (
    SELECT tipomov, SUM(peso) AS desligamentos
    FROM campinas WHERE saldo = -1 GROUP BY tipomov
) t
LEFT JOIN tipos_movimentacao tm ON tm.tipomov = t.tipomov
ORDER BY t.desligamentos DESC;
