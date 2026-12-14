-- Para o painel: as 8 ocupações com mais admissões dentro de cada setor de Campinas,
-- com saldo e salário mediano de entrada naquele setor (ranking com ROW_NUMBER).
-- Só entram pares setor + ocupação com 30 admissões ou mais.
WITH mov AS (
    SELECT secao, cbo,
        SUM(CASE WHEN saldo = 1 THEN peso ELSE 0 END) AS admissoes,
        SUM(saldo * peso)                             AS saldo
    FROM campinas GROUP BY secao, cbo
),
sal AS (
    SELECT secao, cbo, salario,
           ROW_NUMBER() OVER (PARTITION BY secao, cbo ORDER BY salario) AS ordem,
           COUNT(*) OVER (PARTITION BY secao, cbo)                      AS n
    FROM admissoes_salario WHERE municipio = 350950
),
mediana AS (
    SELECT secao, cbo, AVG(salario) AS salario_mediano
    FROM sal WHERE ordem IN ((n + 1) / 2, (n + 2) / 2) GROUP BY secao, cbo
),
ranking AS (
    SELECT m.*, ROW_NUMBER() OVER (PARTITION BY m.secao ORDER BY m.admissoes DESC) AS posicao
    FROM mov m WHERE m.admissoes >= 30
)
SELECT r.secao, r.posicao, r.cbo,
       COALESCE(o.nome, 'Ocupação ' || r.cbo) AS ocupacao,
       r.admissoes, r.saldo, ROUND(md.salario_mediano, 2) AS salario_mediano
FROM ranking r
LEFT JOIN ocupacoes o ON o.cbo = r.cbo
LEFT JOIN mediana md ON md.secao = r.secao AND md.cbo = r.cbo
WHERE r.posicao <= 8
ORDER BY r.secao, r.posicao;
