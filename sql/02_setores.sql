-- Setores (seção da CNAE 2.0) em Campinas: volume, saldo e salário mediano de admissão.
-- "giro" = desligamentos por 100 admissões: perto de 100 quer dizer que o setor
-- contrata muito mas também desliga quase o mesmo tanto.
-- "pct_desl_a_pedido" = parte dos desligamentos em que o próprio trabalhador pediu para sair
-- (tipo de movimentação 40), um sinal de rotatividade que a empresa pode atacar.
WITH mov AS (
    SELECT
        secao,
        SUM(CASE WHEN saldo = 1  THEN peso ELSE 0 END) AS admissoes,
        SUM(CASE WHEN saldo = -1 THEN peso ELSE 0 END) AS desligamentos,
        SUM(saldo * peso)                              AS saldo,
        SUM(CASE WHEN tipomov = 40 THEN peso ELSE 0 END) AS desl_a_pedido
    FROM campinas
    GROUP BY secao
),
sal AS (
    SELECT secao, salario,
           ROW_NUMBER() OVER (PARTITION BY secao ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY secao)                      AS n
    FROM admissoes_salario
    WHERE municipio = 350950
),
mediana AS (
    SELECT secao, AVG(salario) AS salario_mediano
    FROM sal
    WHERE ordem IN ((n + 1) / 2, (n + 2) / 2)
    GROUP BY secao
)
SELECT
    m.secao,
    s.nome                                                AS setor,
    m.admissoes, m.desligamentos, m.saldo,
    ROUND(100.0 * m.admissoes / SUM(m.admissoes) OVER (), 1) AS pct_admissoes,
    ROUND(100.0 * m.desligamentos / m.admissoes, 1)       AS giro,
    ROUND(100.0 * m.desl_a_pedido / m.desligamentos, 1)   AS pct_desl_a_pedido,
    ROUND(md.salario_mediano, 2)                          AS salario_mediano
FROM mov m
LEFT JOIN secoes  s  ON s.secao = m.secao
LEFT JOIN mediana md ON md.secao = m.secao
WHERE m.admissoes >= 100      -- setores muito pequenos ficam de fora
ORDER BY m.saldo DESC;
