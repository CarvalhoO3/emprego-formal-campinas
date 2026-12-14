# How much more does a tech job pay at entry? Formal jobs in Campinas, Brazil

[Versão em português](README.md) · [Interactive dashboard (Portuguese)](https://carvalhoo3.github.io/emprego-formal-campinas/painel.html)

In Campinas (São Paulo state), from Nov 2025 to Oct 2026, people with a bachelor's degree who were hired into a technology and data occupation started at a median monthly salary of **R$ 7,000**. People with the same degree hired into any other occupation started at R$ 3,783. The gap is **R$ 3,217 per month, with a 95% interval of R$ 2,915 to R$ 3,320** (bootstrap, 2,000 resamples). A Mann-Whitney test gives p < 0.001.

| Education | Other occupations | Technology and data | Gap (95% CI) |
|---|---:|---:|---:|
| High school completed | R$ 2,120 (161,149 hires) | R$ 2,600 (793) | R$ 480 (R$ 461 to R$ 580) |
| Some college | R$ 2,356 (9,829) | R$ 3,500 (945) | R$ 1,144 (R$ 1,021 to R$ 1,243) |
| Bachelor's degree or higher | R$ 3,783 (23,712) | R$ 7,000 (2,728) | R$ 3,217 (R$ 2,915 to R$ 3,320) |

Median contractual salary at hiring, for jobs of 30 hours a week or more, excluding intermittent and part-time contracts. Full table in `resultados/12_tecnologia_bootstrap.csv`.

![Median entry salary by education, technology versus other occupations](graficos/tecnologia_mesmo_diploma.png)

## Why I ran this comparison

I am halfway through a Computer Science degree and already work with data. "Tech pays well" is usually backed by comparing tech jobs with the whole job market, and that comparison is tilted from the start: among full-time hires in Campinas, 60.6% of the tech ones have a bachelor's degree, against 10.1% in other occupations. I wanted to know how much of the gap survives when both sides hold the same degree.

A lot of it does. With a bachelor's degree, the tech median is 1.85 times the median of other occupations (95% interval: 1.77 to 1.89). Pick one hire from each group at random, and the tech hire earns more 73% of the time and the other one 27%. Salaries bunch at round values, so ties happen, but in under 1% of pairs.

## The query

It lives in [`sql/11_tecnologia_mesmo_diploma.sql`](sql/11_tecnologia_mesmo_diploma.sql) and runs inside `analise.py` with the other 11 queries. SQLite has no median function, so the query numbers salaries with `ROW_NUMBER` inside each education band and group and takes the middle one. The last CTE uses another window to put the median of other occupations on the same row as the tech median.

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

The view `admissoes_salario` (in `sql/_base.sql`) already drops later deletions, intermittent and part-time contracts, zero salaries and jobs under 30 hours a week.

## How far to trust the number

Entry salaries are very skewed: among tech hires with a degree, the lower quartile is R$ 4,283 and the upper one R$ 10,215. That is why I used the median and a bootstrap interval instead of a formula that assumes a normal distribution. The script resamples each group with replacement 2,000 times (seed 1412), recomputes both medians and keeps the gap; the interval is the 2.5th and 97.5th percentiles. Before resampling, it checks that the Python medians match the SQL ones and stops if they do not.

Mann-Whitney asks whether one group tends to earn more than the other, with no assumption about the shape of the distribution. With thousands of hires on each side, any real gap gives a tiny p-value, so the size of the gap, shown by the interval, is what matters.

Degree is not the only difference between the groups. I also ran a regression of log salary on education, industry (CNAE section) and age band, plus the tech flag. With 237,600 hires and robust standard errors (HC1), tech comes out 47.4% higher (95% interval: 45.0% to 50.0%). That model measures something else (mean of the log, all education levels together), so it does not line up one to one with the ratio of medians, but it points the same way. The same regression puts a bachelor's degree 64.1% above high school (63.0% to 65.2%). Both numbers describe gaps between similar groups and say nothing about what causes them.

## Where this source can mislead

Novo CAGED only covers formal employment under the CLT labor code. Civil servants, freelancers, contractors paid through their own company (common in tech) and informal workers are not in it. If contracting is more frequent precisely in the best-paid tech roles, the true gap could be different.

Salary is the contractual amount the employer declares at hiring, in current reais. It leaves out bonuses, profit sharing and later raises.

The occupation is the CBO code the employer picks. The occupation dictionary shipped with the CAGED layout does not name data scientist or data engineer, so many of those jobs land under systems development analyst, statistician or something else. My "technology and data" list (CBO families 2112, 2122, 2123, 2124 and 3172, plus three programmer codes) is a choice and sits at the top of `analise.py`; a different list would give a different number.

A hire is not a person: someone hired twice in the year counts twice. The municipality is where the establishment is, not where the worker lives. Corrections filed after Oct 2026 are not included. Declared salaries bunch at round values (the tech median itself is exactly R$ 7,000), so the bootstrap interval ends jump between round values.

## Decisions, and the bug the checks caught

Each monthly file covers all of Brazil. The script streams each `.7z` through 7-Zip into memory, reads it in chunks of 500 thousand rows and keeps only the 20 municipalities of the Campinas metro area in SQLite. Deletions (EXC files) enter with weight -1 instead of being removed, so summing the weight gives corrected counts in every query. For the regression I trimmed 0.5% of each salary tail (outside R$ 1,142.33 to R$ 15,000); the median comparison needed no trimming. The top cut, however, falls on ordinary tech salaries: it removed 4.5% of tech hires (4,500 down to 4,296) against 0.9% overall. Running the same model with only the bottom cut gives tech 46.1% higher (43.4% to 48.8%), almost the same. Both versions are in `resultados/13_regressao_tecnologia.csv`.

The first version of the project compared the tech entry median (R$ 5,000) with the city median (R$ 2,164) and reported 2.3 times. The number was right and the comparison mixed degrees. Rereading that sentence is how the question of this README came up.

The bug: the occupation dictionary marks retired codes with "(Desativado em 2010)" or "(Desativado em 04/2011)". My regular expression to strip that note looked for a lowercase "desativado" and a four-digit year only, so the occupation with the largest net hiring in the city showed up on the dashboard as "Faxineiro (desativado em 2010)". The fix was to ignore case and accept the month/year form.

The review found a second gap in the same dictionary: 18 CBO codes that appear in the microdata are missing from it. Because the queries join hires to the occupation table, those hires were silently dropped. One of them, 211220, belongs to family 2112 and counts as technology and data. The script now adds these codes with a placeholder name, applies the same tech rule and prints the list. The numbers in this README are the corrected ones; they moved only slightly.

## Next steps

Run the same comparison for 2023 and 2024 to see whether the same-degree tech gap is growing or shrinking. Split degree holders by age band. Cross with RAIS, which has earnings over the full year, to see whether the entry gap holds after a year on the job.

## Running it

Python 3.12 with pandas, NumPy, matplotlib and openpyxl, plus [7-Zip](https://www.7-zip.org/). Download the `CAGEDMOV`, `CAGEDFOR` and `CAGEDEXC` files from 202511 to 202610 (36 `.7z` files) and the layout dictionary from the PDET FTP folder `pdet/microdados/NOVO CAGED/` into `dados/brutos/` (dictionary saved as `layout.xlsx`), then run `python -I analise.py`. With the database already built, `python -I analise.py --sem-carga` reruns only the queries, statistics and dashboard.

## Source and license

Data: [Novo CAGED microdata](https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/estatisticas-trabalho/microdados-rais-e-caged), Brazilian Ministry of Labor and Employment (PDET). The microdata page names no license of its own for the files; the site footer applies CC BY-ND 3.0 to the portal content. The data fall under [Decree 8,777/2016](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2016/decreto/d8777.htm), which makes federal executive data free to use with attribution. The microdata carry no personal or company identifiers, and this repository keeps only aggregates. Raw files are not in Git.

Code: MIT license ([LICENSE](LICENSE)).
