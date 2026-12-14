-- Visões de apoio, criadas antes das consultas (o analise.py roda este arquivo primeiro
-- e não salva resultado dele).
--
-- A tabela "movimentos" tem uma linha por admissão ou desligamento declarado no Novo CAGED,
-- só dos 20 municípios da Região Metropolitana de Campinas (RMC), com a coluna "peso":
--   +1 = movimento do arquivo do mês (MOV) ou declarado fora do prazo (FOR)
--   -1 = movimento excluído depois pelo empregador (EXC), que precisa sair da conta
-- Assim, somar "peso" dá o número de movimentos já com os acertos de fora do prazo
-- e de exclusão publicados até out/2026.

DROP VIEW IF EXISTS campinas;
CREATE VIEW campinas AS
SELECT * FROM movimentos WHERE municipio = 350950;

-- Admissões que entram nas contas de salário.
-- Ficam de fora: exclusões (peso -1), trabalho intermitente e parcial (o salário
-- declarado não é de jornada cheia), salário zerado e horas contratuais abaixo de 30.
DROP VIEW IF EXISTS admissoes_salario;
CREATE VIEW admissoes_salario AS
SELECT *
FROM movimentos
WHERE saldo = 1
  AND peso = 1
  AND intermitente = 0
  AND parcial = 0
  AND horas >= 30
  AND salario > 0;
