"""
Emprego formal em Campinas pelo Novo CAGED: quais setores e ocupações mais abrem
vagas com carteira assinada, e quanto pagam na entrada.

O que faz:
1. Lê os microdados mensais do Novo CAGED (arquivos .7z da pasta dados/brutos/),
   abrindo cada um com o 7-Zip direto para a memória e em pedaços, confere e guarda
   só as movimentações dos 20 municípios da Região Metropolitana de Campinas num
   banco SQLite (dados/caged_rmc.sqlite, recriado a cada execução).
2. Roda as consultas da pasta sql/ e salva cada resultado em resultados/.
3. Gera os gráficos em graficos/.
4. Escreve resultados/numeros.json, resultados/conclusoes.md e painel.html.

Como rodar:  python -I analise.py
"""
import html
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path
from string import Template

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

PASTA = Path(__file__).resolve().parent
DADOS = PASTA / "dados"
BRUTOS = DADOS / "brutos"
SQL = PASTA / "sql"
GRAFICOS = PASTA / "graficos"
RESULTADOS = PASTA / "resultados"
BANCO = DADOS / "caged_rmc.sqlite"
LAYOUT = BRUTOS / "layout.xlsx"

# 12 competências mais recentes publicadas (nov/2025 a out/2026)
COMPETENCIAS = ["202511", "202512", "202601", "202602", "202603", "202604",
                "202605", "202606", "202607", "202608", "202609", "202610"]

CAMPINAS = 350950
# Região Metropolitana de Campinas: 20 municípios (código IBGE de 6 dígitos, como no CAGED)
RMC = {
    350160: "Americana", 350380: "Artur Nogueira", 350950: "Campinas", 351280: "Cosmópolis",
    351515: "Engenheiro Coelho", 351905: "Holambra", 351907: "Hortolândia", 352050: "Indaiatuba",
    352340: "Itatiba", 352470: "Jaguariúna", 353180: "Monte Mor", 353200: "Morungaba",
    353340: "Nova Odessa", 353650: "Paulínia", 353710: "Pedreira", 354580: "Santa Bárbara d'Oeste",
    354800: "Santo Antônio de Posse", 355240: "Sumaré", 355620: "Valinhos", 355670: "Vinhedo",
}

# Ocupações de tecnologia e dados (CBO 2002). Famílias inteiras e alguns códigos soltos;
# o 317115 (programador de máquina com comando numérico) é da indústria e fica de fora.
FAMILIAS_TEC = {"2112", "2122", "2123", "2124", "3172"}
CODIGOS_TEC = {317105, 317110, 317120}

# coluna no arquivo -> coluna no banco
COLUNAS = {
    "competênciamov": "competencia",
    "município": "municipio",
    "seção": "secao",
    "saldomovimentação": "saldo",
    "cbo2002ocupação": "cbo",
    "graudeinstrução": "instrucao",
    "idade": "idade",
    "horascontratuais": "horas",
    "sexo": "sexo",
    "tipomovimentação": "tipomov",
    "indtrabintermitente": "intermitente",
    "indtrabparcial": "parcial",
    "salário": "salario",
    "indicadoraprendiz": "aprendiz",
}
INTEIRAS = ["municipio", "saldo", "cbo", "instrucao", "idade", "sexo", "tipomov",
            "intermitente", "parcial", "aprendiz"]
ADMISSAO = {10, 20, 25, 35, 70, 97}

AZUL = "#1F6B4E"     # verde-garrafa: saldo positivo, tecnologia
CINZA = "#A89F91"    # cinza quente: saldo negativo, referência
TERRACOTA = "#C8553D"  # destaque
TEXTO = "#1E2B24"
MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()

plt.rcParams.update({
    "font.size": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#b0b8c1",
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.titlepad": 12,
    "text.color": TEXTO,
    "axes.labelcolor": "#444444",
    "xtick.color": "#444444",
    "ytick.color": "#444444",
})


# ---------- formatação no padrão brasileiro ----------

def br(valor, casas=1):
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def inteiro(valor):
    return br(int(valor), 0)


def reais(valor):
    return "R$ " + br(valor, 0)


def com_sinal(valor):
    return ("+" if valor > 0 else "") + inteiro(valor)


def rotulo_mes(comp):
    comp = str(comp)
    return f"{MESES[int(comp[4:6]) - 1]}/{comp[2:4]}"


def quebrar(texto, largura=34):
    return "\n".join(textwrap.wrap(texto, largura))


def curto(texto, limite=44):
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip(" ,/(-") + "…"


def nome_bonito(texto):
    """O dicionário do CAGED vem com nomes sem acento e em caixa variada
    ("Analista de Desenvolvimento de Sistemas", "Vendedor de Comercio Varejista").
    Deixa só a primeira letra maiúscula e mantém o resto como veio."""
    texto = " ".join(str(texto).split())
    # alguns nomes trazem a nota "(Desativado em 2010)" ou "(Desativado em 04/2011)" do
    # dicionário; a ocupação segue em uso
    texto = re.sub(r"\s*\(desativad[oa] em [\d/]+\)", "", texto, flags=re.IGNORECASE)
    return texto[:1].upper() + texto[1:].lower()


# ---------- 1. dados ----------

def achar_7zip():
    for caminho in (shutil.which("7z"), r"C:\Program Files\7-Zip\7z.exe", "/usr/bin/7z"):
        if caminho and Path(caminho).exists():
            return caminho
    raise SystemExit("Não achei o 7-Zip (7z). Instale em https://www.7-zip.org/ e rode de novo.")


def ler_7z(sete, arquivo):
    """Abre o .txt de dentro do .7z sem gravar no disco e devolve os pedaços já filtrados
    para a RMC. Cada mês tem uns 400 MB de texto; lendo em pedaços de 500 mil linhas a
    memória fica baixa."""
    proc = subprocess.Popen([sete, "e", "-so", str(arquivo)], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    leitor = pd.read_csv(proc.stdout, sep=";", dtype=str, encoding="utf-8",
                         usecols=lambda c: c in COLUNAS, chunksize=500_000)
    linhas = 0
    for df in leitor:
        linhas += len(df)
        df = df.rename(columns=COLUNAS)
        df = df[df["municipio"].astype(int).isin(RMC.keys())].copy()
        yield linhas, df
    proc.wait()


def preparar(df):
    for col in ("horas", "salario"):
        df[col] = pd.to_numeric(df[col].str.replace(",", ".", regex=False), errors="coerce")
    for col in INTEIRAS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df["competencia"] = df["competencia"].str.strip()
    df["secao"] = df["secao"].str.strip()
    return df


def marcar_ocupacoes(ocup):
    """Grande grupo e marca de tecnologia e dados, pela regra de famílias e códigos do topo."""
    codigo = ocup["cbo"].astype(str).str.zfill(6)
    ocup["grande_grupo"] = codigo.str[0].astype(int)
    ocup["tec_dados"] = (codigo.str[:4].isin(FAMILIAS_TEC) | ocup["cbo"].isin(CODIGOS_TEC)).astype(int)


def completar_ocupacoes(con):
    """Alguns códigos CBO dos microdados não estão no dicionário do layout. Sem eles na
    tabela de ocupações, os JOIN das consultas tirariam essas admissões da conta. Entram
    com um nome provisório e a mesma regra de tecnologia (o 211220, da família 2112, vira
    tecnologia e dados)."""
    faltam = pd.read_sql_query(
        "SELECT DISTINCT cbo FROM movimentos WHERE cbo NOT IN (SELECT cbo FROM ocupacoes)", con)
    if faltam.empty:
        return
    faltam["cbo"] = faltam["cbo"].astype(int)
    faltam["nome"] = [f"Código {c} (sem nome no dicionário)" for c in faltam["cbo"]]
    marcar_ocupacoes(faltam)
    faltam.to_sql("ocupacoes", con, index=False, if_exists="append")
    con.commit()
    tec = faltam.loc[faltam["tec_dados"] == 1, "cbo"].tolist()
    print(f"\nCódigos CBO fora do dicionário incluídos na tabela de ocupações: {len(faltam)} "
          f"{faltam['cbo'].tolist()} (de tecnologia e dados: {tec})")


def tabelas_de_apoio(con):
    """Dicionários do próprio layout do Novo CAGED (nomes de setor, ocupação e tipo de
    movimentação) e a lista de municípios da RMC."""
    secoes = pd.read_excel(LAYOUT, sheet_name="seção", dtype=str)
    secoes.columns = ["secao", "nome"]
    secoes["nome"] = secoes["nome"].str.replace("AqÜIcultura", "Aquicultura", regex=False)
    secoes.to_sql("secoes", con, index=False, if_exists="replace")

    ocup = pd.read_excel(LAYOUT, sheet_name="cbo2002ocupação", dtype=str)
    ocup.columns = ["cbo", "nome"]
    ocup = ocup[ocup["cbo"].str.strip().str.isdigit()].copy()
    ocup["cbo"] = ocup["cbo"].astype(int)
    ocup["nome"] = ocup["nome"].map(nome_bonito)
    marcar_ocupacoes(ocup)
    ocup.to_sql("ocupacoes", con, index=False, if_exists="replace")

    tipos = pd.read_excel(LAYOUT, sheet_name="tipomovimentação")
    tipos.columns = ["tipomov", "nome"]
    tipos.to_sql("tipos_movimentacao", con, index=False, if_exists="replace")

    pd.DataFrame({"municipio": list(RMC), "nome": list(RMC.values())}).to_sql(
        "municipios", con, index=False, if_exists="replace")
    return set(ocup["cbo"])


def carregar_banco():
    sete = achar_7zip()
    BANCO.unlink(missing_ok=True)
    con = sqlite3.connect(BANCO)
    cbos_conhecidos = tabelas_de_apoio(con)
    janela = set(COMPETENCIAS)
    print("Conferência dos dados (um arquivo por tipo e mês)")
    # MOV = movimentações do mês; FOR = declaradas fora do prazo (de meses anteriores);
    # EXC = movimentações excluídas depois (entram com peso -1)
    for comp in COMPETENCIAS:
        for tipo, peso in (("MOV", 1), ("FOR", 1), ("EXC", -1)):
            arquivo = BRUTOS / f"CAGED{tipo}{comp}.7z"
            if not arquivo.exists():
                raise SystemExit(f"Falta {arquivo.name} em dados/brutos/. Veja 'Como rodar' no README.")
            total = guardadas = fora_janela = 0
            for total, df in ler_7z(sete, arquivo):
                df = preparar(df)
                fora = ~df["competencia"].isin(janela)
                fora_janela += int(fora.sum())
                df = df[~fora].copy()
                df["peso"] = peso
                df["arquivo"] = tipo
                guardadas += len(df)
                df.to_sql("movimentos", con, index=False, if_exists="append")
            print(f"  {tipo} {comp}: {inteiro(total)} linhas no Brasil, {inteiro(guardadas)} da RMC "
                  f"guardadas, {inteiro(fora_janela)} da RMC de competência fora do período")

    # conferências na base guardada
    cur = con.cursor()

    def um(sql):
        return cur.execute(sql).fetchone()[0]

    print("\nConferências na base da RMC")
    print(f"  linhas: {inteiro(um('SELECT COUNT(*) FROM movimentos'))} "
          f"(Campinas: {inteiro(um(f'SELECT COUNT(*) FROM movimentos WHERE municipio = {CAMPINAS}'))})")
    print(f"  saldo fora de +1/-1: {um('SELECT COUNT(*) FROM movimentos WHERE saldo NOT IN (1, -1)')}")
    adm = ",".join(map(str, ADMISSAO))
    print(f"  tipo de movimentação incoerente com o saldo: "
          f"{um(f'SELECT COUNT(*) FROM movimentos WHERE (saldo = 1) <> (tipomov IN ({adm}))')}")
    print(f"  idade fora de 14 a 90: {um('SELECT COUNT(*) FROM movimentos WHERE idade NOT BETWEEN 14 AND 90 OR idade IS NULL')}")
    sem_secao = um("SELECT COUNT(*) FROM movimentos WHERE secao = 'Z'")
    print(f"  seção não identificada (Z): {sem_secao}")
    print(f"  escolaridade não identificada: {um('SELECT COUNT(*) FROM movimentos WHERE instrucao = 99 OR instrucao IS NULL')}")
    sem_nome = cur.execute("SELECT DISTINCT cbo FROM movimentos").fetchall()
    sem_nome = [c for (c,) in sem_nome if c not in cbos_conhecidos]
    print(f"  códigos CBO sem nome no dicionário: {len(sem_nome)} {sem_nome[:10]}")
    print(f"  admissões com salário zerado ou vazio: "
          f"{um('SELECT COUNT(*) FROM movimentos WHERE saldo = 1 AND (salario IS NULL OR salario <= 0)')}")
    sal = cur.execute(
        "SELECT MIN(salario), MAX(salario) FROM movimentos WHERE saldo = 1 AND salario > 0").fetchone()
    print(f"  salário de admissão (maior que zero) entre R$ {br(sal[0], 2)} e R$ {br(sal[1], 2)}")
    print(f"  admissões acima de R$ 100 mil: "
          f"{um('SELECT COUNT(*) FROM movimentos WHERE saldo = 1 AND salario > 100000')}")
    cur.execute("CREATE INDEX idx_mun ON movimentos (municipio)")
    con.commit()
    return con


def rodar_consultas(con):
    RESULTADOS.mkdir(exist_ok=True)
    con.executescript((SQL / "_base.sql").read_text(encoding="utf-8"))
    resultados = {}
    for arquivo in sorted(SQL.glob("[0-9]*.sql")):
        df = pd.read_sql_query(arquivo.read_text(encoding="utf-8"), con)
        df.to_csv(RESULTADOS / f"{arquivo.stem}.csv", index=False, encoding="utf-8-sig")
        resultados[arquivo.stem] = df
        if arquivo.stem not in ("03_ocupacoes", "09_ocupacoes_por_setor"):
            print(f"\n{arquivo.name}\n{df.to_string(index=False)}")
        else:
            print(f"\n{arquivo.name}: {len(df)} linhas\n{df.head(12).to_string(index=False)}")
    return resultados


# ---------- 2. estatística: quanto a escolaridade pesa no salário de entrada ----------

FAIXAS_ESCOLARIDADE = {
    1: "Até fundamental completo", 2: "Médio incompleto", 3: "Médio completo",
    4: "Superior incompleto", 5: "Superior completo ou mais",
}


def regressao_salario(con):
    """Regressão linear do log do salário de admissão em Campinas contra escolaridade,
    setor e faixa de idade (todas como categorias). O coeficiente de cada faixa de
    escolaridade, depois de exp(b) - 1, diz quanto o salário de entrada é maior ou menor
    do que o de quem tem médio completo, comparando pessoas do mesmo setor e da mesma
    faixa de idade. Erro-padrão robusto (HC1), porque a variação do salário não é
    igual em todos os grupos. O modelo leva também a marca de ocupação de tecnologia e
    dados, que dá a segunda leitura da pergunta principal (13_regressao_tecnologia.csv)."""
    df = pd.read_sql_query("""
        SELECT a.salario, a.secao, o.tec_dados AS tec,
               CASE WHEN instrucao BETWEEN 1 AND 5 THEN 1 WHEN instrucao = 6 THEN 2
                    WHEN instrucao = 7 THEN 3 WHEN instrucao = 8 THEN 4
                    WHEN instrucao IN (9, 10, 11, 80) THEN 5 END AS escolaridade,
               CASE WHEN idade < 18 THEN '14 a 17' WHEN idade < 25 THEN '18 a 24'
                    WHEN idade < 30 THEN '25 a 29' WHEN idade < 40 THEN '30 a 39'
                    WHEN idade < 50 THEN '40 a 49' WHEN idade < 65 THEN '50 a 64'
                    ELSE '65 ou mais' END AS faixa_idade
        FROM admissoes_salario a
        JOIN ocupacoes o ON o.cbo = a.cbo
        WHERE a.municipio = 350950 AND a.idade BETWEEN 14 AND 90
    """, con).dropna()
    # 0,5% de cada ponta fora, para valores extremos não puxarem a reta. O teto cai em
    # salário comum de tecnologia, então o corte tira mais admissões desse grupo; por isso
    # o modelo roda também só com o corte de baixo, e as duas versões vão para o CSV.
    baixo, alto = df["salario"].quantile([0.005, 0.995])
    n_antes = len(df)
    tec_antes = int(df["tec"].sum())
    df_so_baixo = df[df["salario"] >= baixo].copy()
    df = df[df["salario"].between(baixo, alto)].copy()

    def ajustar(d):
        y = np.log(d["salario"].to_numpy())
        esc = pd.get_dummies(d["escolaridade"].astype(int), prefix="esc", dtype=float).drop(columns="esc_3")
        setor = pd.get_dummies(d["secao"], prefix="sec", dtype=float).drop(columns="sec_G")
        idade = pd.get_dummies(d["faixa_idade"], prefix="ida", dtype=float).drop(columns="ida_25 a 29")
        X = pd.concat([esc, setor, idade, d[["tec"]].astype(float)], axis=1)
        X.insert(0, "constante", 1.0)
        nomes = list(X.columns)
        X = X.to_numpy()
        n, k = X.shape
        XtX_inv = np.linalg.inv(X.T @ X)
        b = XtX_inv @ X.T @ y
        resid = y - X @ b
        meio = (X * resid[:, None] ** 2).T @ X
        cov = XtX_inv @ meio @ XtX_inv * n / (n - k)
        ep = np.sqrt(np.diag(cov))
        r2 = 1 - (resid @ resid) / ((y - y.mean()) @ (y - y.mean()))
        return y, X, nomes, esc, b, ep, r2

    def linha_tec(d, b, ep, nomes, comparacao):
        i = nomes.index("tec")
        return {"comparacao": comparacao,
                "admissoes": len(d),
                "admissoes_tec": int(d["tec"].sum()),
                "admissoes_tec_antes_do_corte": tec_antes,
                "efeito_pct": round(100 * (np.exp(b[i]) - 1), 1),
                "ic95_min_pct": round(100 * (np.exp(b[i] - 1.96 * ep[i]) - 1), 1),
                "ic95_max_pct": round(100 * (np.exp(b[i] + 1.96 * ep[i]) - 1), 1)}

    y, X, nomes, esc, b, ep, r2 = ajustar(df)
    n, k = X.shape

    # quanto só setor e idade explicam (para mostrar o que a escolaridade acrescenta)
    X0 = np.delete(X, [nomes.index(c) for c in esc.columns], axis=1)
    b0 = np.linalg.lstsq(X0, y, rcond=None)[0]
    res0 = y - X0 @ b0
    r2_sem_esc = 1 - (res0 @ res0) / ((y - y.mean()) @ (y - y.mean()))

    linhas = [{"ordem": 3, "escolaridade": FAIXAS_ESCOLARIDADE[3], "efeito_pct": 0.0,
               "ic95_min_pct": 0.0, "ic95_max_pct": 0.0, "referencia": 1}]
    for c in esc.columns:
        i = nomes.index(c)
        faixa = int(c.split("_")[1])
        linhas.append({
            "ordem": faixa, "escolaridade": FAIXAS_ESCOLARIDADE[faixa],
            "efeito_pct": round(100 * (np.exp(b[i]) - 1), 1),
            "ic95_min_pct": round(100 * (np.exp(b[i] - 1.96 * ep[i]) - 1), 1),
            "ic95_max_pct": round(100 * (np.exp(b[i] + 1.96 * ep[i]) - 1), 1),
            "referencia": 0,
        })
    tabela = pd.DataFrame(linhas).sort_values("ordem")
    # a marca de tecnologia e dados no mesmo modelo: mesma escolaridade, setor e idade.
    # Segunda linha: o mesmo modelo sem o corte de cima.
    _, _, nomes_sb, _, b_sb, ep_sb, _ = ajustar(df_so_baixo)
    tec = pd.DataFrame([
        linha_tec(df, b, ep, nomes,
                  "Tecnologia e dados contra outras ocupações (mesma escolaridade, setor e idade)"),
        linha_tec(df_so_baixo, b_sb, ep_sb, nomes_sb,
                  "Mesmo modelo sem o corte de cima (só o 0,5% mais baixo fora)"),
    ])
    tec.to_csv(RESULTADOS / "13_regressao_tecnologia.csv", index=False, encoding="utf-8-sig")
    tabela.to_csv(RESULTADOS / "10_regressao_escolaridade.csv", index=False, encoding="utf-8-sig")
    resumo = {"n": n, "n_cortados": n_antes - n, "r2": r2, "r2_sem_escolaridade": r2_sem_esc,
              "corte_baixo": baixo, "corte_alto": alto, "variaveis": k - 1}
    print(f"\nRegressão do log do salário de admissão (Campinas): n = {inteiro(n)} "
          f"({inteiro(n_antes - n)} cortados nas pontas, fora de R$ {br(baixo, 2)} a R$ {br(alto, 2)}), "
          f"R² = {br(r2, 3)} (sem escolaridade: {br(r2_sem_esc, 3)})")
    print(tabela.to_string(index=False))
    print(tec.to_string(index=False))
    resumo["tec"] = tec.iloc[0].to_dict()
    resumo["tec_sem_teto"] = tec.iloc[1].to_dict()
    return tabela, resumo


# ---------- 2b. pergunta principal: tecnologia contra outras ocupações, mesmo diploma ----------

REPETICOES_BOOTSTRAP = 2000
SEMENTE = 1412


def mann_whitney(a, b):
    """Teste de Mann-Whitney (duas caudas, aproximação normal com correção de empates).
    Devolve o p-valor, a probabilidade de um salário sorteado de a passar um sorteado
    de b (empate conta meio) e, separadas, as chances de a ser maior e de empatar, porque
    os salários se amontoam em valores redondos. Escrito à mão para não depender do SciPy."""
    n1, n2 = len(a), len(b)
    postos = pd.Series(np.concatenate([a, b])).rank().to_numpy()
    u = postos[:n1].sum() - n1 * (n1 + 1) / 2
    _, repet = np.unique(np.concatenate([a, b]), return_counts=True)
    n = n1 + n2
    var = n1 * n2 / 12 * ((n + 1) - (repet ** 3 - repet).sum() / (n * (n - 1)))
    z = (u - n1 * n2 / 2) / math.sqrt(var)
    b_ord = np.sort(b)
    menores = np.searchsorted(b_ord, a, side="left").sum()
    iguais = np.searchsorted(b_ord, a, side="right").sum() - menores
    return math.erfc(abs(z) / math.sqrt(2)), u / (n1 * n2), menores / (n1 * n2), iguais / (n1 * n2)


def teste_tecnologia(con, sql_tec):
    """Intervalo de confiança da diferença de medianas por bootstrap (reamostra cada grupo
    com reposição, 2.000 vezes, semente fixa) e Mann-Whitney, dentro de cada faixa de
    escolaridade. A amostra é a mesma da consulta 11_tecnologia_mesmo_diploma.sql, e as
    medianas são conferidas contra as do SQL antes de seguir."""
    df = pd.read_sql_query("""
        SELECT a.salario, o.tec_dados AS tec,
               CASE WHEN a.instrucao BETWEEN 1 AND 6 THEN 2
                    WHEN a.instrucao = 7 THEN 3 WHEN a.instrucao = 8 THEN 4
                    WHEN a.instrucao IN (9, 10, 11, 80) THEN 5 END AS faixa
        FROM admissoes_salario a
        JOIN ocupacoes o ON o.cbo = a.cbo
        WHERE a.municipio = 350950
    """, con)
    rng = np.random.default_rng(SEMENTE)
    linhas = []
    for faixa, nome in ((3, "Médio completo"), (4, "Superior incompleto"),
                        (5, "Superior completo ou mais")):
        a = df.loc[(df["faixa"] == faixa) & (df["tec"] == 1), "salario"].to_numpy()
        b = df.loc[(df["faixa"] == faixa) & (df["tec"] == 0), "salario"].to_numpy()
        med_a, med_b = float(np.median(a)), float(np.median(b))
        sql = sql_tec[sql_tec["faixa"] == faixa].set_index("grupo")["mediana"]
        assert abs(sql["Tecnologia e dados"] - med_a) < 0.01 and abs(sql["Outras ocupações"] - med_b) < 0.01, \
            f"mediana do SQL e do Python não batem na faixa {faixa}"
        boot_a = np.median(rng.choice(a, (REPETICOES_BOOTSTRAP, len(a))), axis=1)
        boot_b = np.array([np.median(rng.choice(b, len(b))) for _ in range(REPETICOES_BOOTSTRAP)])
        dif = boot_a - boot_b
        razao = boot_a / boot_b
        p, prob, prob_maior, prob_empate = mann_whitney(a, b)
        linhas.append({
            "faixa": faixa, "escolaridade": nome,
            "admissoes_tec": len(a), "admissoes_outras": len(b),
            "mediana_tec": round(med_a, 2), "mediana_outras": round(med_b, 2),
            "diferenca": round(med_a - med_b, 2),
            "diferenca_ic95_min": round(float(np.percentile(dif, 2.5)), 2),
            "diferenca_ic95_max": round(float(np.percentile(dif, 97.5)), 2),
            "razao": round(med_a / med_b, 3),
            "razao_ic95_min": round(float(np.percentile(razao, 2.5)), 3),
            "razao_ic95_max": round(float(np.percentile(razao, 97.5)), 3),
            "p_mann_whitney": p,
            "prob_tec_ganha_mais": round(prob, 3),
            "prob_tec_maior_sem_empate": round(prob_maior, 3),
            "prob_empate": round(prob_empate, 3),
        })
    tabela = pd.DataFrame(linhas)
    tabela.to_csv(RESULTADOS / "12_tecnologia_bootstrap.csv", index=False, encoding="utf-8-sig")

    # por que a comparação precisa ser no mesmo diploma: quanto de cada grupo tem superior
    com_faixa = df.dropna(subset=["faixa"])
    peso_sup = com_faixa.groupby("tec")["faixa"].apply(lambda f: 100 * (f == 5).mean())
    composicao = {"pct_superior_tec": round(float(peso_sup[1]), 1),
                  "pct_superior_outras": round(float(peso_sup[0]), 1),
                  "repeticoes": REPETICOES_BOOTSTRAP, "semente": SEMENTE}
    print(f"\nTecnologia contra outras ocupações, mesmo diploma (bootstrap {REPETICOES_BOOTSTRAP}x, "
          f"semente {SEMENTE})\n{tabela.to_string(index=False)}")
    print(f"  admitidos com superior completo: {br(composicao['pct_superior_tec'])}% em tecnologia, "
          f"{br(composicao['pct_superior_outras'])}% nas outras ocupações")
    return tabela, composicao


# ---------- 3. gráficos ----------

def salvar(fig, nome):
    fig.tight_layout()
    fig.savefig(GRAFICOS / nome, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def barras_saldo(ax, nomes, valores, rotulos):
    """Barras horizontais divergentes: saldo positivo em azul, negativo em cinza."""
    cores = [AZUL if v >= 0 else CINZA for v in valores]
    ax.barh(range(len(valores)), valores, color=cores, height=0.66)
    ax.set_yticks(range(len(valores)))
    ax.set_yticklabels(nomes)
    ax.invert_yaxis()
    maior = max(abs(v) for v in valores)
    for y, (v, rot) in enumerate(zip(valores, rotulos)):
        ax.text(v + (maior * 0.02 if v >= 0 else -maior * 0.02), y, rot, va="center",
                ha="left" if v >= 0 else "right", fontsize=9.5)
    ax.axvline(0, color=TEXTO, linewidth=0.8)
    ax.set_xlim(min(0, min(valores)) - maior * 0.45, max(valores) + maior * 0.7)
    ax.xaxis.set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)


def grafico_setores(setores):
    df = setores.sort_values("saldo", ascending=False)
    fig, ax = plt.subplots(figsize=(10, 0.42 * len(df) + 1.4))
    rotulos = [f"{com_sinal(s)}  ·  entrada {reais(m)}" for s, m in zip(df["saldo"], df["salario_mediano"])]
    barras_saldo(ax, [quebrar(s, 40) for s in df["setor"]], df["saldo"].tolist(), rotulos)
    ax.set_title("Saldo de empregos formais por setor em Campinas\n"
                 "(admissões menos desligamentos; ao lado, o salário mediano de entrada)")
    salvar(fig, "saldo_por_setor.png")


def grafico_ocupacoes(ocup):
    df = ocup.sort_values("saldo", ascending=False).head(15)
    fig, ax = plt.subplots(figsize=(10, 7))
    rotulos = [f"{com_sinal(s)}  ·  entrada {reais(m)}" for s, m in zip(df["saldo"], df["salario_mediano"])]
    barras_saldo(ax, [curto(o, 42) for o in df["ocupacao"]], df["saldo"].tolist(), rotulos)
    ax.set_title("15 ocupações com maior saldo de empregos em Campinas")
    salvar(fig, "ocupacoes_saldo.png")


def grafico_mensal(mensal):
    fig, ax = plt.subplots(figsize=(10, 4))
    x = range(len(mensal))
    cores = [AZUL if v >= 0 else CINZA for v in mensal["saldo"]]
    ax.bar(x, mensal["saldo"], color=cores, width=0.66)
    for i, v in enumerate(mensal["saldo"]):
        ax.text(i, v + (40 if v >= 0 else -40), com_sinal(v), ha="center",
                va="bottom" if v >= 0 else "top", fontsize=9)
    ax.axhline(0, color=TEXTO, linewidth=0.8)
    ax.set_xticks(list(x))
    ax.set_xticklabels([rotulo_mes(m) for m in mensal["mes"]])
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: inteiro(v)))
    margem = mensal["saldo"].abs().max() * 0.2
    ax.set_ylim(min(0, mensal["saldo"].min()) - margem, mensal["saldo"].max() + margem)
    ax.grid(axis="y", color="#e6e9ed")
    ax.set_axisbelow(True)
    ax.set_title("Saldo de empregos formais em Campinas, mês a mês")
    salvar(fig, "saldo_mensal.png")


def grafico_tecnologia(tec):
    df = tec[(tec["cbo"] != 0) & (tec["admissoes"] >= 10)].sort_values("admissoes", ascending=False)
    fig, ax = plt.subplots(figsize=(10, 0.45 * len(df) + 1.4))
    ax.barh(range(len(df)), df["admissoes"], color=AZUL, height=0.66)
    ax.set_yticks(range(len(df)))
    ax.set_yticklabels([curto(o, 46) for o in df["ocupacao"]])
    ax.invert_yaxis()
    for y, (a, s, m) in enumerate(zip(df["admissoes"], df["saldo"], df["salario_mediano"])):
        texto = f"  {inteiro(a)} adm. · saldo {com_sinal(s)}"
        if pd.notna(m):
            texto += f" · entrada {reais(m)}"
        ax.text(a, y, texto, va="center", fontsize=9.5)
    ax.set_xlim(0, df["admissoes"].max() * 1.9)
    ax.xaxis.set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_title("Ocupações de tecnologia e dados em Campinas: admissões no período")
    salvar(fig, "tecnologia_dados.png")


def grafico_escolaridade(esc, reg):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.4))
    x = range(len(esc))
    nomes = [e.replace(" ou mais", "\nou mais").replace(" completo", "\ncompleto")
             .replace(" incompleto", "\nincompleto") for e in esc["escolaridade"]]
    ax1.bar(x, esc["salario_mediano"], color=AZUL, width=0.6)
    for i, v in enumerate(esc["salario_mediano"]):
        ax1.text(i, v * 1.02, reais(v), ha="center", fontsize=9)
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(nomes, fontsize=9)
    ax1.yaxis.set_visible(False)
    ax1.spines["left"].set_visible(False)
    ax1.set_ylim(0, esc["salario_mediano"].max() * 1.15)
    ax1.set_title("Salário mediano de entrada")

    reg = reg.sort_values("ordem")
    cores = [CINZA if r else AZUL for r in reg["referencia"]]
    ax2.bar(x, reg["efeito_pct"], color=cores, width=0.6)
    ax2.errorbar(list(x), reg["efeito_pct"],
                 yerr=[reg["efeito_pct"] - reg["ic95_min_pct"], reg["ic95_max_pct"] - reg["efeito_pct"]],
                 fmt="none", ecolor=TEXTO, capsize=3, linewidth=1)
    for i, (v, ref) in enumerate(zip(reg["efeito_pct"], reg["referencia"])):
        ax2.text(i, v + (3 if v >= 0 else -3), "base" if ref else f"{'+' if v > 0 else ''}{br(v)}%",
                 ha="center", va="bottom" if v >= 0 else "top", fontsize=9)
    ax2.axhline(0, color=TEXTO, linewidth=0.8)
    ax2.set_xticks(list(x))
    ax2.set_xticklabels(nomes, fontsize=9)
    ax2.yaxis.set_visible(False)
    ax2.spines["left"].set_visible(False)
    lim = max(reg["ic95_max_pct"].max(), 10) * 1.2
    ax2.set_ylim(min(reg["ic95_min_pct"].min() * 1.4, -10), lim)
    ax2.set_title("Diferença contra médio completo,\nmesmo setor e idade (regressão)")
    fig.suptitle("Escolaridade e salário de entrada em Campinas", x=0.01, ha="left",
                 fontsize=13, fontweight="bold")
    salvar(fig, "escolaridade_salario.png")


def grafico_tecnologia_diploma(tb):
    """Halteres: para cada diploma, a mediana das outras ocupações (cinza) e a de
    tecnologia e dados (verde), com a diferença e o intervalo do bootstrap ao lado."""
    fig, ax = plt.subplots(figsize=(10, 3.6))
    tb = tb.sort_values("faixa")
    for y, (_, r) in enumerate(tb.iterrows()):
        ax.plot([r["mediana_outras"], r["mediana_tec"]], [y, y], color="#d9d2c5", linewidth=6,
                solid_capstyle="round", zorder=1)
        ax.scatter(r["mediana_outras"], y, s=90, color=CINZA, zorder=2)
        ax.scatter(r["mediana_tec"], y, s=90, color=AZUL, zorder=2)
        ax.text(r["mediana_outras"] - 120, y, reais(r["mediana_outras"]), ha="right", va="center", fontsize=9.5)
        ax.text(r["mediana_tec"] + 120, y,
                f"{reais(r['mediana_tec'])}   +{reais(r['diferenca'])} "
                f"(IC 95%: {reais(r['diferenca_ic95_min'])} a {reais(r['diferenca_ic95_max'])})",
                ha="left", va="center", fontsize=9.5, color=TEXTO)
    ax.set_yticks(range(len(tb)))
    ax.set_yticklabels(tb["escolaridade"])
    ax.invert_yaxis()
    ax.set_xlim(0, tb["mediana_tec"].max() * 1.9)
    ax.set_ylim(len(tb) - 0.5, -0.8)
    ax.text(0, -0.65, "cinza: outras ocupações    verde: tecnologia e dados", fontsize=9, color="#555555")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: reais(v)))
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_title("Salário mediano de entrada em Campinas, mesmo diploma")
    salvar(fig, "tecnologia_mesmo_diploma.png")


def grafico_municipios(mun):
    df = mun.sort_values("saldo", ascending=False)
    fig, ax = plt.subplots(figsize=(10, 7.5))
    rotulos = [f"{com_sinal(s)}  ({inteiro(a)} adm.)" for s, a in zip(df["saldo"], df["admissoes"])]
    barras_saldo(ax, df["municipio_nome"].tolist(), df["saldo"].tolist(), rotulos)
    ax.set_title("Saldo de empregos formais nos 20 municípios da Região Metropolitana de Campinas")
    salvar(fig, "municipios_rmc.png")


# ---------- 4. números e conclusões ----------

def calcular_numeros(r, reg, resumo, tb, composicao):
    g = r["00_visao_geral"].iloc[0]
    mensal = r["01_mensal"]
    setores = r["02_setores"]
    ocup = r["03_ocupacoes"]
    tec = r["04_tecnologia_dados"]
    esc = r["05_escolaridade"]
    idade = r["06_idade"]
    mun = r["07_municipios_rmc"]
    mot = r["08_motivos_desligamento"]

    mediana = g["salario_mediano"]
    s_ord = setores.sort_values("saldo", ascending=False)
    s_top, s_seg, s_pior = s_ord.iloc[0], s_ord.iloc[1], s_ord.iloc[-1]
    grandes = setores[setores["admissoes"] >= 1000]
    s_paga = grandes.sort_values("salario_mediano").iloc[-1]
    s_giro = grandes.sort_values("giro").iloc[-1]

    o_ord = ocup.sort_values("saldo", ascending=False)
    o_top = o_ord.iloc[0]
    # ocupações que abrem vagas E pagam acima da mediana da cidade (com volume para confiar)
    boas = ocup[(ocup["saldo"] > 0) & (ocup["admissoes"] >= 300) & (ocup["salario_mediano"] > mediana)]
    boas = boas.sort_values("saldo", ascending=False)
    o_boa = boas.iloc[0]
    o_boa2 = boas.iloc[1]

    tec_total = tec[tec["cbo"] == 0].iloc[0]
    tec_ocup = tec[tec["cbo"] != 0]
    tec_top = tec_ocup.sort_values("admissoes", ascending=False).iloc[0]

    def esc_linha(nome):
        return esc[esc["escolaridade"] == nome].iloc[0]

    medio, superior = esc_linha("Médio completo"), esc_linha("Superior completo ou mais")
    reg_sup = reg[reg["escolaridade"] == "Superior completo ou mais"].iloc[0]
    reg_fund = reg[reg["escolaridade"] == "Até fundamental completo"].iloc[0]
    jovens = idade[idade["faixa_idade"] == "18 a 24"].iloc[0]

    m_max = mensal.loc[mensal["saldo"].idxmax()]
    m_min = mensal.loc[mensal["saldo"].idxmin()]
    meses_negativos = mensal[mensal["saldo"] < 0]["mes"].tolist()

    campinas = mun[mun["municipio"] == CAMPINAS].iloc[0]
    outros = mun[mun["municipio"] != CAMPINAS].sort_values("saldo", ascending=False)
    rmc_saldo = mun["saldo"].sum()

    sem_justa = mot[mot["tipomov"] == 31].iloc[0]
    a_pedido = mot[mot["tipomov"] == 40].iloc[0]

    def setor(sec):
        return setores[setores["secao"] == sec].iloc[0] if (setores["secao"] == sec).any() else None

    t = {
        "periodo": f"{rotulo_mes(COMPETENCIAS[0])} a {rotulo_mes(COMPETENCIAS[-1])}",
        "admissoes": inteiro(g["admissoes"]),
        "desligamentos": inteiro(g["desligamentos"]),
        "saldo": com_sinal(g["saldo"]),
        "saldo_num": int(g["saldo"]),
        "saldo_pct": br(g["saldo_pct_das_admissoes"]),
        "repoe_pct": br(100 - g["saldo_pct_das_admissoes"]),
        "salario_mediano": reais(mediana),
        "pct_desl_a_pedido": br(g["pct_desl_a_pedido"]),
        "pct_sem_justa_causa": br(sem_justa["pct"]),
        "setor_top": s_top["setor"], "setor_top_saldo": com_sinal(s_top["saldo"]),
        "setor_top_salario": reais(s_top["salario_mediano"]),
        "setor_top_pct_saldo": br(100 * s_top["saldo"] / g["saldo"]),
        "setor_seg": s_seg["setor"], "setor_seg_saldo": com_sinal(s_seg["saldo"]),
        "setor_pior": s_pior["setor"], "setor_pior_saldo": com_sinal(s_pior["saldo"]),
        "setor_paga": s_paga["setor"], "setor_paga_salario": reais(s_paga["salario_mediano"]),
        "setor_giro": s_giro["setor"], "setor_giro_valor": br(s_giro["giro"]),
        "ocup_top": o_top["ocupacao"], "ocup_top_saldo": com_sinal(o_top["saldo"]),
        "ocup_top_salario": reais(o_top["salario_mediano"]),
        "ocup_boa": o_boa["ocupacao"], "ocup_boa_saldo": com_sinal(o_boa["saldo"]),
        "ocup_boa_salario": reais(o_boa["salario_mediano"]),
        "ocup_boa2": o_boa2["ocupacao"], "ocup_boa2_saldo": com_sinal(o_boa2["saldo"]),
        "ocup_boa2_salario": reais(o_boa2["salario_mediano"]),
        "n_ocup_boas": inteiro(len(boas)),
        "tec_admissoes": inteiro(tec_total["admissoes"]),
        "tec_saldo": com_sinal(tec_total["saldo"]),
        "tec_salario": reais(tec_total["salario_mediano"]),
        "tec_vezes": br(tec_total["salario_mediano"] / mediana),
        "tec_pct_adm": br(100 * tec_total["admissoes"] / g["admissoes"]),
        "tec_top": tec_top["ocupacao"], "tec_top_adm": inteiro(tec_top["admissoes"]),
        "tec_top_salario": reais(tec_top["salario_mediano"]),
        "esc_medio_salario": reais(medio["salario_mediano"]),
        "esc_medio_pct": br(medio["pct_admissoes"]),
        "esc_superior_salario": reais(superior["salario_mediano"]),
        "esc_superior_pct": br(superior["pct_admissoes"]),
        "esc_razao": br(superior["salario_mediano"] / medio["salario_mediano"]),
        "reg_superior": br(reg_sup["efeito_pct"]),
        "reg_superior_min": br(reg_sup["ic95_min_pct"]),
        "reg_superior_max": br(reg_sup["ic95_max_pct"]),
        "reg_fundamental": br(reg_fund["efeito_pct"]),
        "reg_n": inteiro(resumo["n"]),
        "reg_r2": br(resumo["r2"], 2),
        "reg_r2_sem": br(resumo["r2_sem_escolaridade"], 2),
        "jovens_pct": br(jovens["pct_admissoes"]),
        "jovens_salario": reais(jovens["salario_mediano"]),
        "mes_max": rotulo_mes(m_max["mes"]), "mes_max_saldo": com_sinal(m_max["saldo"]),
        "mes_min": rotulo_mes(m_min["mes"]), "mes_min_saldo": com_sinal(m_min["saldo"]),
        "meses_negativos": " e ".join(rotulo_mes(m) for m in meses_negativos) or "nenhum",
        "n_meses_negativos": len(meses_negativos),
        "rmc_saldo": com_sinal(rmc_saldo),
        "campinas_pct_rmc": br(campinas["pct_admissoes_rmc"]),
        "rmc_segundo": outros.iloc[0]["municipio_nome"],
        "rmc_segundo_saldo": com_sinal(outros.iloc[0]["saldo"]),
    }
    # pergunta principal: tecnologia contra outras ocupações com o mesmo diploma
    for faixa, chave in ((3, "medio"), (4, "supinc"), (5, "sup")):
        x = tb[tb["faixa"] == faixa].iloc[0]
        t[f"td_{chave}_tec"] = reais(x["mediana_tec"])
        t[f"td_{chave}_outras"] = reais(x["mediana_outras"])
        t[f"td_{chave}_dif"] = reais(x["diferenca"])
        t[f"td_{chave}_dif_min"] = reais(x["diferenca_ic95_min"])
        t[f"td_{chave}_dif_max"] = reais(x["diferenca_ic95_max"])
        t[f"td_{chave}_razao"] = br(x["razao"], 2)
        t[f"td_{chave}_razao_min"] = br(x["razao_ic95_min"], 2)
        t[f"td_{chave}_razao_max"] = br(x["razao_ic95_max"], 2)
        t[f"td_{chave}_n_tec"] = inteiro(x["admissoes_tec"])
        t[f"td_{chave}_n_outras"] = inteiro(x["admissoes_outras"])
        t[f"td_{chave}_prob"] = br(100 * x["prob_tec_ganha_mais"], 0)
        t[f"td_{chave}_prob_maior"] = br(100 * x["prob_tec_maior_sem_empate"], 0)
        t[f"td_{chave}_prob_empate"] = br(100 * x["prob_empate"], 0)
        t[f"td_{chave}_prob_menor"] = br(100 * (1 - x["prob_tec_maior_sem_empate"] - x["prob_empate"]), 0)
        t[f"td_{chave}_p"] = "p < 0,001" if x["p_mann_whitney"] < 0.001 else "p = " + br(x["p_mann_whitney"], 3)
    t["td_pct_sup_tec"] = br(composicao["pct_superior_tec"])
    t["td_pct_sup_outras"] = br(composicao["pct_superior_outras"])
    t["td_repeticoes"] = inteiro(composicao["repeticoes"])
    t["td_semente"] = str(composicao["semente"])
    rt = resumo["tec"]
    t["reg_tec"] = br(rt["efeito_pct"])
    t["reg_tec_min"] = br(rt["ic95_min_pct"])
    t["reg_tec_max"] = br(rt["ic95_max_pct"])
    # quanto o corte de 0,5% em cada ponta tirou de tecnologia, e o modelo sem o corte de cima
    t["reg_tec_n"] = inteiro(rt["admissoes_tec"])
    t["reg_tec_n_antes"] = inteiro(rt["admissoes_tec_antes_do_corte"])
    t["reg_tec_pct_cortado"] = br(100 * (1 - rt["admissoes_tec"] / rt["admissoes_tec_antes_do_corte"]))
    t["reg_pct_cortado"] = br(100 * resumo["n_cortados"] / (resumo["n"] + resumo["n_cortados"]))
    st = resumo["tec_sem_teto"]
    t["reg_tec_sem_teto"] = br(st["efeito_pct"])
    t["reg_tec_sem_teto_min"] = br(st["ic95_min_pct"])
    t["reg_tec_sem_teto_max"] = br(st["ic95_max_pct"])
    t["reg_tec_sem_teto_n"] = inteiro(st["admissoes_tec"])

    # setores que mais contratam na região, para a recomendação a empresas
    for sec, chave in (("C", "industria"), ("Q", "saude"), ("H", "logistica"), ("D", "energia")):
        s = setor(sec)
        if s is not None:
            t[f"{chave}_saldo"] = com_sinal(s["saldo"])
            t[f"{chave}_giro"] = br(s["giro"])
            t[f"{chave}_pedido"] = br(s["pct_desl_a_pedido"])
            t[f"{chave}_salario"] = reais(s["salario_mediano"])
            t[f"{chave}_admissoes"] = inteiro(s["admissoes"])
        else:
            t[f"{chave}_saldo"] = "sem dado"

    conclusoes = [
        f"Pergunta principal: com superior completo, quem entrou numa ocupação de tecnologia e "
        f"dados em Campinas teve salário mediano de {t['td_sup_tec']}, contra {t['td_sup_outras']} "
        f"de quem tinha o mesmo diploma e entrou em outra ocupação: {t['td_sup_dif']} a mais "
        f"(intervalo de 95% por bootstrap: {t['td_sup_dif_min']} a {t['td_sup_dif_max']}; "
        f"Mann-Whitney {t['td_sup_p']}). No mesmo setor, idade e escolaridade, a regressão estima "
        f"{t['reg_tec']}% a mais (intervalo de 95%: {t['reg_tec_min']}% a {t['reg_tec_max']}%).",
        f"Saldo: de {t['periodo']}, Campinas teve {t['admissoes']} admissões com carteira assinada e "
        f"{t['desligamentos']} desligamentos, um saldo de {t['saldo']} vagas ({t['saldo_pct']}% das "
        f"admissões). Na Região Metropolitana inteira o saldo foi {t['rmc_saldo']}, e Campinas ficou "
        f"com {t['campinas_pct_rmc']}% das admissões da região.",
        f"Setores: {t['setor_top']} teve o maior saldo ({t['setor_top_saldo']}), seguido de "
        f"{t['setor_seg']} ({t['setor_seg_saldo']}). O menor saldo foi o de {t['setor_pior']} "
        f"({t['setor_pior_saldo']}). Entre os setores com mil admissões ou mais, o maior salário "
        f"mediano de entrada é o de {t['setor_paga']} ({t['setor_paga_salario']}).",
        f"Ocupações: {t['ocup_top']} lidera o saldo ({t['ocup_top_saldo']}, entrada mediana de "
        f"{t['ocup_top_salario']}). Entre as ocupações com saldo positivo, 300 admissões ou mais e "
        f"salário de entrada acima da mediana da cidade ({t['salario_mediano']}), as de maior saldo "
        f"são {t['ocup_boa']} ({t['ocup_boa_saldo']}, {t['ocup_boa_salario']}) e {t['ocup_boa2']} "
        f"({t['ocup_boa2_saldo']}, {t['ocup_boa2_salario']}).",
        f"Tecnologia e dados: {t['tec_admissoes']} admissões ({t['tec_pct_adm']}% do total), saldo "
        f"{t['tec_saldo']} e salário mediano de entrada de {t['tec_salario']}. Na cidade toda a "
        f"mediana é {t['salario_mediano']}, mas essa comparação mistura diplomas: "
        f"{t['td_pct_sup_tec']}% dos admitidos de tecnologia têm superior completo, contra "
        f"{t['td_pct_sup_outras']}% nas outras ocupações. A ocupação do grupo com mais admissões foi {t['tec_top']} "
        f"({t['tec_top_adm']}, entrada de {t['tec_top_salario']}).",
        f"Escolaridade: quem entra com médio completo ({t['esc_medio_pct']}% das admissões) tem "
        f"salário mediano de {t['esc_medio_salario']}; com superior completo ou mais "
        f"({t['esc_superior_pct']}%), {t['esc_superior_salario']}. Comparando pessoas do mesmo setor e "
        f"da mesma faixa de idade (regressão com {t['reg_n']} admissões), o salário de entrada com "
        f"superior completo é {t['reg_superior']}% maior que com médio completo (intervalo de 95%: "
        f"{t['reg_superior_min']}% a {t['reg_superior_max']}%). A regressão mede diferença entre "
        f"grupos parecidos; experiência e ocupação ficam de fora dela.",
        f"Ritmo: o melhor mês foi {t['mes_max']} ({t['mes_max_saldo']}) e o pior, {t['mes_min']} "
        f"({t['mes_min_saldo']}). Jovens de 18 a 24 anos são {t['jovens_pct']}% das admissões, com "
        f"entrada mediana de {t['jovens_salario']}. Dos desligamentos, "
        f"{t['pct_sem_justa_causa']}% foram sem justa causa e {t['pct_desl_a_pedido']}% a pedido do "
        f"trabalhador.",
    ]
    return t, conclusoes


# ---------- 5. painel ----------

def gerar_painel(t, conclusoes, r, reg, tb):
    def registros(df):
        return json.loads(df.to_json(orient="records", force_ascii=False))

    dados = {
        "mediana": float(r["00_visao_geral"].iloc[0]["salario_mediano"]),
        "mensal": registros(r["01_mensal"]),
        "setores": registros(r["02_setores"]),
        "ocupacoes": registros(r["03_ocupacoes"].drop(columns=["n_salario"])),
        "tecnologia": registros(r["04_tecnologia_dados"]),
        "escolaridade": registros(r["05_escolaridade"]),
        "idade": registros(r["06_idade"]),
        "municipios": registros(r["07_municipios_rmc"]),
        "motivos": registros(r["08_motivos_desligamento"]),
        "por_setor": registros(r["09_ocupacoes_por_setor"]),
        "regressao": registros(reg),
        "tec_diploma": registros(tb),
    }
    valores = {chave: html.escape(str(valor)) for chave, valor in t.items()}
    for n, c in enumerate(conclusoes, start=1):
        valores[f"achado{n}"] = html.escape(c)
    # larguras da faixa "de cada 100" (CSS pede ponto decimal)
    saldo_pct = float(r["00_visao_geral"].iloc[0]["saldo_pct_das_admissoes"])
    valores["saldo_pct_css"] = str(saldo_pct)
    valores["repoe_pct_css"] = str(round(100 - saldo_pct, 1))
    valores["dados_json"] = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    modelo = Template((PASTA / "painel_modelo.html").read_text(encoding="utf-8"))
    (PASTA / "painel.html").write_text(modelo.substitute(valores), encoding="utf-8")


def main():
    GRAFICOS.mkdir(exist_ok=True)
    if "--sem-carga" in sys.argv and BANCO.exists():
        con = sqlite3.connect(BANCO)  # atalho para testes: reaproveita o banco já montado
    else:
        con = carregar_banco()
    completar_ocupacoes(con)
    # códigos incluídos pela função acima (contados no banco, vale também com --sem-carga)
    fora = pd.read_sql_query("SELECT cbo, tec_dados FROM ocupacoes "
                             "WHERE nome LIKE '%(sem nome no dicionário)'", con)
    r = rodar_consultas(con)
    reg, resumo = regressao_salario(con)
    tb, composicao = teste_tecnologia(con, r["11_tecnologia_mesmo_diploma"])
    con.close()

    grafico_setores(r["02_setores"])
    grafico_ocupacoes(r["03_ocupacoes"])
    grafico_mensal(r["01_mensal"])
    grafico_tecnologia(r["04_tecnologia_dados"])
    grafico_escolaridade(r["05_escolaridade"], reg)
    grafico_municipios(r["07_municipios_rmc"])
    grafico_tecnologia_diploma(tb)

    t, conclusoes = calcular_numeros(r, reg, resumo, tb, composicao)
    t["cbo_fora_dicionario"] = str(len(fora))
    t["cbo_fora_dicionario_tec"] = ", ".join(str(c) for c in fora.loc[fora["tec_dados"] == 1, "cbo"])
    (RESULTADOS / "numeros.json").write_text(
        json.dumps({"texto": t, "conclusoes": conclusoes,
                    "regressao": {k: (round(float(v), 4) if isinstance(v, float) else int(v))
                                  for k, v in resumo.items() if not k.startswith("tec")}},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTADOS / "conclusoes.md").write_text(
        "\n".join(f"{i}. {c}" for i, c in enumerate(conclusoes, start=1)) + "\n", encoding="utf-8")
    gerar_painel(t, conclusoes, r, reg, tb)

    print("\nConclusões")
    for i, c in enumerate(conclusoes, start=1):
        print(f"  {i}. {c}")
    print("\nPronto: graficos/, resultados/ e painel.html atualizados.")


if __name__ == "__main__":
    main()
