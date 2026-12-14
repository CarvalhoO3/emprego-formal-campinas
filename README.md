# Tecnologia paga quanto a mais na entrada? Emprego formal em Campinas

[English version](README.en.md) · [Painel interativo](https://carvalhoo3.github.io/emprego-formal-campinas/painel.html)

Em Campinas, entre nov/25 e out/26, quem tinha superior completo e foi admitido numa ocupação de tecnologia e dados entrou com salário mediano de **R$ 7.000**. Quem tinha o mesmo diploma e entrou em qualquer outra ocupação começou com R$ 3.783. A diferença é de **R$ 3.217 por mês, com intervalo de 95% de R$ 2.915 a R$ 3.320** (bootstrap, 2.000 reamostragens). O teste de Mann-Whitney dá p < 0,001.

| Escolaridade | Outras ocupações | Tecnologia e dados | Diferença (IC 95%) |
|---|---:|---:|---:|
| Médio completo | R$ 2.120 (161.149 admissões) | R$ 2.600 (793) | R$ 480 (R$ 461 a R$ 580) |
| Superior incompleto | R$ 2.356 (9.829) | R$ 3.500 (945) | R$ 1.144 (R$ 1.021 a R$ 1.243) |
| Superior completo ou mais | R$ 3.783 (23.712) | R$ 7.000 (2.728) | R$ 3.217 (R$ 2.915 a R$ 3.320) |

Salário mediano de admissão em jornada de 30 horas ou mais, sem trabalho intermitente ou parcial. Tabela completa em `resultados/12_tecnologia_bootstrap.csv`.

![Salário mediano de entrada por escolaridade, tecnologia contra outras ocupações](graficos/tecnologia_mesmo_diploma.png)

## Por que eu fiz essa conta

Estou no meio da graduação em Ciência da Computação e já trabalho com dados. A frase "tecnologia paga bem" aparece em todo lugar, mas quase sempre comparando a vaga de TI com a média do mercado inteiro. Essa comparação favorece tecnologia de saída: nas admissões de jornada cheia do Novo CAGED em Campinas, 60,6% das de tecnologia são de gente com superior completo, contra 10,1% nas outras ocupações. Eu queria saber quanto sobra da diferença quando os dois lados têm o mesmo diploma.

Sobra bastante. Com superior completo, a mediana de tecnologia é 1,85 vez a das outras ocupações (intervalo de 95%: 1,77 a 1,89). Numa dupla sorteada ao acaso, um admitido de cada grupo, o de tecnologia ganha mais em 73% das vezes e o outro em 27%. Os salários se amontoam em valores redondos, então empate acontece, mas fica abaixo de 1% das duplas.

## A consulta que responde

Está em [`sql/11_tecnologia_mesmo_diploma.sql`](sql/11_tecnologia_mesmo_diploma.sql) e roda dentro do `analise.py`, junto com as outras 11 consultas. SQLite não tem função de mediana, então numerei os salários com `ROW_NUMBER` dentro de cada faixa e grupo e peguei o do meio. A última CTE usa outra janela para pôr a mediana das outras ocupações na mesma linha da de tecnologia.

```sql
WITH base AS (
    SELECT a.salario, o.tec_dados AS tec,
           CASE WHEN a.instrucao = 7                THEN 3
                WHEN a.instrucao = 8                THEN 4
                WHEN a.instrucao IN (9, 10, 11, 80) THEN 5 END AS faixa
    FROM admissoes_salario a
    JOIN ocupacoes o ON o.cbo = a.cbo
    WHERE a.municipio = 350950                      -- Campinas
),
ordenado AS (
    SELECT faixa, tec, salario,
           ROW_NUMBER() OVER (PARTITION BY faixa, tec ORDER BY salario) AS ordem,
           COUNT(*)     OVER (PARTITION BY faixa, tec)                  AS n,
           NTILE(4)     OVER (PARTITION BY faixa, tec ORDER BY salario) AS quarto
    FROM base WHERE faixa IS NOT NULL
),
resumo AS (
    SELECT faixa, tec, MAX(n) AS admissoes,
           AVG(CASE WHEN ordem IN ((n + 1) / 2, (n + 2) / 2) THEN salario END) AS mediana,
           MAX(CASE WHEN quarto = 1 THEN salario END) AS quartil_1,
           MAX(CASE WHEN quarto = 3 THEN salario END) AS quartil_3
    FROM ordenado GROUP BY faixa, tec
),
final AS (
    SELECT r.*, MAX(CASE WHEN tec = 0 THEN mediana END) OVER (PARTITION BY faixa) AS mediana_outras
    FROM resumo r
)
SELECT faixa, tec, admissoes, ROUND(mediana, 2) AS mediana,
       ROUND(mediana - mediana_outras, 2) AS diferenca_para_outras
FROM final ORDER BY faixa, tec DESC;
```

A visão `admissoes_salario` (em `sql/_base.sql`) já tira as exclusões, o trabalho intermitente e parcial, os salários zerados e as jornadas abaixo de 30 horas. O resultado sai em `resultados/11_tecnologia_mesmo_diploma.csv`.

## Quanto dá para confiar no número

Salário de entrada é muito assimétrico: no grupo de tecnologia com superior, o quartil de baixo é R$ 4.283 e o de cima, R$ 10.215. Por isso usei mediana, e por isso o intervalo vem de bootstrap em vez de uma fórmula que supõe distribuição normal. O script reamostra cada grupo com reposição 2.000 vezes (semente 1412), recalcula as duas medianas e guarda a diferença; o intervalo são os percentis 2,5 e 97,5. Antes de reamostrar, ele confere se as medianas do Python batem com as do SQL e para se não baterem.

O teste de Mann-Whitney pergunta se um grupo tende a ter salários maiores que o outro, sem supor forma de distribuição. Com milhares de admissões dos dois lados o p-valor fica minúsculo em qualquer diferença real, então o número que importa é o tamanho dela, que o intervalo mostra.

Diploma não é a única coisa que separa os dois grupos. Setor e idade também mudam o salário, então rodei uma regressão do logaritmo do salário com escolaridade, setor (seção da CNAE) e faixa de idade como controles, mais a marca de tecnologia. Com 237.600 admissões e erro-padrão robusto (HC1), tecnologia sai 47,4% acima (intervalo de 95%: 45,0% a 50,0%). Esse número mede outra coisa (a média do logaritmo, com todas as escolaridades juntas) e não dá para pôr lado a lado com a razão de medianas, mas aponta para o mesmo lado. A mesma regressão dá 64,1% a mais para superior completo contra médio completo (63,0% a 65,2%). Os dois números medem diferença entre grupos parecidos e não dizem o que a causa.

## O que mais aparece nos dados de Campinas

O painel tem o resto da análise, com busca por ocupação. Os números abaixo estão em `resultados/numeros.json`.

Em 12 meses foram 256.198 admissões e 250.504 desligamentos, um saldo de +5.694 vagas formais. De cada 100 admissões, só 2,2 viraram vaga nova; o resto repôs alguém que saiu. O maior saldo foi o de Atividades Administrativas e Serviços Complementares (+3.524) e o pior, o da Construção (-1.780).

Tecnologia e dados somou 5.628 admissões (2,2% do total), saldo de +849 e entrada mediana de R$ 5.000. A ocupação do grupo que mais admitiu foi analista de desenvolvimento de sistemas: 2.518 admissões, entrada mediana de R$ 7.458.

Dos desligamentos, 41,7% foram a pedido do trabalhador e 35,1% sem justa causa. O pior mês foi dez/25 (-6.181) e o melhor, fev/26 (+2.952).

## Onde o CAGED pode enganar

O Novo CAGED só registra emprego com carteira assinada. Servidor estatutário, autônomo, PJ e informal não aparecem, e em tecnologia a contratação como PJ é comum. Se ela for mais frequente justamente nas vagas que pagam mais, a diferença real pode ser outra.

O salário é o contratual declarado pela empresa na admissão, em reais da época. Não inclui bônus, participação nos lucros nem reajuste posterior.

A ocupação é a CBO que a empresa escolhe. O dicionário de ocupações que acompanha o layout do CAGED não traz cientista de dados nem engenheiro de dados pelo nome, então boa parte dessas vagas cai em analista de desenvolvimento de sistemas, estatístico ou outro código. A lista que chamei de tecnologia e dados (famílias 2112, 2122, 2123, 2124 e 3172, mais três códigos de programador) é uma escolha minha e está no topo do `analise.py`; outra lista daria outro número.

Admissão não é pessoa. Quem foi contratado duas vezes no ano conta duas vezes. O município registrado é o do estabelecimento que contratou.

Os arquivos de exclusão e de declaração fora do prazo entram na conta até out/2026. O que a empresa corrigir depois disso fica de fora.

Os salários declarados se amontoam em valores redondos; a própria mediana de tecnologia com superior é R$ 7.000 cravados. Por isso as pontas do intervalo do bootstrap andam aos saltos entre poucos valores possíveis.

## Decisões que tomei, e o erro que a conferência pegou

Cada arquivo mensal do CAGED traz o Brasil inteiro. Em vez de descompactar tudo no disco, o script abre o `.7z` com o 7-Zip direto para a memória, lê em pedaços de 500 mil linhas e guarda só os 20 municípios da Região Metropolitana num SQLite. A memória fica baixa e o disco só recebe o que interessa.

As exclusões (arquivo EXC) entram com peso -1 em vez de serem apagadas. Assim, somar o peso dá a contagem já corrigida, e a mesma coluna serve para todas as consultas.

Na regressão cortei 0,5% de cada ponta do salário (fora da faixa de R$ 1.142,33 a R$ 15.000), porque valores absurdos nas duas pontas puxariam a reta. Na comparação por mediana não precisei cortar nada, já que a mediana quase não se mexe com esses valores. O teto, porém, cai em salário comum de tecnologia: o corte tirou 4,5% das admissões do grupo (de 4.500 para 4.296), contra 0,9% do total. Rodei o mesmo modelo só com o corte de baixo, e tecnologia ficou 46,1% acima (43,4% a 48,8%), quase igual. As duas versões estão em `resultados/13_regressao_tecnologia.csv`.

A primeira versão do projeto comparava a entrada mediana de tecnologia (R$ 5.000) com a mediana da cidade (R$ 2.164) e anunciava 2,3 vezes. O número estava certo, mas a comparação misturava diplomas. Foi relendo essa frase que montei a pergunta deste README.

O erro: o dicionário de ocupações do CAGED marca códigos antigos com "(Desativado em 2010)" ou "(Desativado em 04/2011)". Eu tinha escrito uma expressão regular para tirar essa nota, só que ela procurava "desativado" com letra minúscula e só o ano com quatro dígitos. A ocupação com maior saldo da cidade apareceu no painel como "Faxineiro (desativado em 2010)". A correção foi ignorar maiúsculas e aceitar mês/ano no padrão.

A revisão achou outro furo no mesmo dicionário: 18 códigos CBO que aparecem nos microdados não estão nele. Como as consultas juntam as admissões com a tabela de ocupações, essas admissões saíam da conta sem aviso. Um deles, o 211220, é da família 2112 e entra em tecnologia e dados. Agora o script inclui esses códigos com um nome provisório, aplica a mesma regra de tecnologia e mostra a lista na tela. Os números deste README já são os corrigidos, e mexeram pouco em relação à versão anterior.

## Próximos passos

Repetir a comparação para 2023 e 2024, para ver se a diferença de tecnologia com o mesmo diploma está crescendo ou encolhendo. Separar por faixa de idade dentro do superior completo, porque quem entra em tecnologia pode ser mais jovem ou mais velho que a média. E cruzar com a RAIS, que tem o salário ao longo do ano inteiro, para ver se a vantagem de entrada se mantém depois de um ano no emprego.

## Rodar de novo

Precisa de Python 3.12 com pandas, NumPy, matplotlib e openpyxl, mais o [7-Zip](https://www.7-zip.org/) instalado.

1. Baixe do FTP do PDET, na pasta `pdet/microdados/NOVO CAGED/`, os arquivos `CAGEDMOV`, `CAGEDFOR` e `CAGEDEXC` de 202511 a 202610 (36 arquivos `.7z`) e o dicionário de layout. Salve tudo em `dados/brutos/`, com o dicionário como `layout.xlsx`.
2. Rode `python -I analise.py`. A carga leva alguns minutos e recria o banco, os CSVs de `resultados/`, os gráficos e o `painel.html`.

Com o banco já montado, `python -I analise.py --sem-carga` refaz só as consultas, a estatística e o painel.

## Fonte, licença e arquivos

Dados: microdados do [Novo CAGED](https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/estatisticas-trabalho/microdados-rais-e-caged), Ministério do Trabalho e Emprego (PDET). A página dos microdados não nomeia uma licença própria para os arquivos; o rodapé do site traz a licença CC BY-ND 3.0 para o conteúdo do portal. Para os dados vale o [Decreto 8.777/2016](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2016/decreto/d8777.htm), que trata os dados do Poder Executivo federal como de livre utilização, com citação da fonte. Os microdados já vêm sem identificação de pessoa ou empresa, e este repositório guarda só totais agregados. Os arquivos brutos ficam fora do Git.

Código: licença MIT (arquivo [LICENSE](LICENSE)).

| Pasta ou arquivo | O que tem |
|---|---|
| `analise.py` | carga, consultas, bootstrap, teste, regressão, gráficos e painel |
| `sql/` | as 12 consultas comentadas e as visões de apoio (`_base.sql`) |
| `resultados/` | um CSV por consulta, os testes, `numeros.json` e `conclusoes.md` |
| `graficos/` | gráficos em PNG, que também servem de reserva no painel |
| `painel.html` e `painel_modelo.html` | o painel gerado e o modelo que o script preenche |
