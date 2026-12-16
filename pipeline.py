import argparse
import re
import time
from collections import Counter
from datetime import date
from pathlib import Path

import duckdb
import pdfplumber


RAIZ = Path(__file__).resolve().parent
PASTA_PDF = RAIZ / "dados" / "pdf"
BANCO = RAIZ / "plataforma.duckdb"
SINAL = RAIZ / "dados" / "status" / "pipeline.ok"
TITULOS = {
    "mercado": "Resumo Mensal",
    "geral": "Ranking dos emplacamentos em",
    "eletrificados": "Mercado de Eletrificados Autos e Comerciais Leves",
    "direta": "Modelos mais emplacados venda direta",
    "varejo": "Modelos mais emplacados venda varejo",
}
SEGMENTOS = ("Automóveis", "Comerciais leves")
NUMERO = r"(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)"
POSICAO = r"[0-9]{1,2}\s*[º°ª]"
MODELO = re.compile(
    rf"(\d{{1,2}})\s*[º°ª]\s*([^/]+?)\s*/\s*(.+?)\s+({NUMERO})"
    rf"(?=\s+{POSICAO}|\s*$)"
)


def inteiro(valor):
    return int(valor.replace(".", ""))


def localizar_paginas(caminho):
    paginas = {}
    with pdfplumber.open(caminho) as pdf:
        for pagina in pdf.pages:
            texto = pagina.extract_text() or ""
            linhas = [" ".join(linha.split()) for linha in texto.splitlines() if linha.strip()]
            cabecalho = " ".join(linhas[:8]).casefold()
            for tipo, titulo in TITULOS.items():
                if titulo.casefold() not in cabecalho:
                    continue
                linha_titulo = next(
                    (linha.casefold() for linha in linhas[:8] if titulo.casefold() in linha.casefold()),
                    cabecalho,
                )
                if "acumulado" in linha_titulo:
                    continue
                if tipo in paginas:
                    raise ValueError(f"{caminho.name}: mais de uma página para {tipo}")
                paginas[tipo] = texto
    faltantes = TITULOS.keys() - paginas.keys()
    if faltantes:
        raise ValueError(f"{caminho.name}: páginas ausentes: {', '.join(sorted(faltantes))}")
    return paginas


def extrair_ranking(mes, visao, texto):
    ocorrencias = Counter()
    registros = []
    for linha in texto.splitlines():
        for posicao, marca, modelo, quantidade in MODELO.findall(linha):
            posicao = int(posicao)
            indice = ocorrencias[posicao]
            if indice >= len(SEGMENTOS):
                raise ValueError(f"{mes:%Y-%m}, {visao}: posição {posicao} aparece mais de duas vezes")
            ocorrencias[posicao] += 1
            registros.append(
                (mes, visao, SEGMENTOS[indice], posicao, " ".join(marca.upper().split()),
                 " ".join(modelo.upper().split()), inteiro(quantidade))
            )
    for segmento in SEGMENTOS:
        posicoes = [registro[3] for registro in registros if registro[2] == segmento]
        if not posicoes or sorted(posicoes) != list(range(1, len(posicoes) + 1)):
            raise ValueError(f"{mes:%Y-%m}, {visao}: ranking incompleto para {segmento}")
    return registros


def extrair_totais(texto, rotulo):
    linha = re.search(rf"^\s*{rotulo}\s+({NUMERO})\s+({NUMERO})(?=\s|$)", texto, re.M)
    if linha is None:
        raise ValueError(f"Linha de totais ausente: {rotulo}")
    return tuple(map(inteiro, linha.groups()))


def pdfs_disponiveis():
    arquivos = []
    for caminho in sorted(PASTA_PDF.glob("*.pdf"), reverse=True):
        if caminho.is_file() and re.fullmatch(r"[0-9]{4}_(?:0[1-9]|1[0-2])", caminho.stem):
            ano, mes = map(int, caminho.stem.split("_"))
            arquivos.append((date(ano, mes, 1), caminho))
    return tuple(sorted(arquivos[:3]))


def gravar_banco(arquivos):
    bronze, modelos, mercado = [], [], []
    for mes, caminho in arquivos:
        paginas = localizar_paginas(caminho)
        bronze.extend((mes, tipo, texto) for tipo, texto in paginas.items())
        for visao in ("geral", "direta", "varejo"):
            modelos.extend(extrair_ranking(mes, visao, paginas[visao]))
        total, anterior = extrair_totais(paginas["mercado"], r"A\s*\+\s*B")
        hibridos, _ = extrair_totais(paginas["eletrificados"], r"A\)\s*Híbridos")
        eletricos, _ = extrair_totais(paginas["eletrificados"], r"B\)\s*Elétricos")
        mercado.append((mes, total, anterior, hibridos, eletricos))

    with duckdb.connect(str(BANCO)) as conexao:
        conexao.begin()
        conexao.execute("""
            CREATE OR REPLACE TABLE bronze (mes DATE, pagina VARCHAR, texto VARCHAR);
            CREATE OR REPLACE TABLE prata_modelos (
                mes DATE, visao VARCHAR, segmento VARCHAR, posicao INTEGER,
                marca VARCHAR, modelo VARCHAR, emplacamentos INTEGER
            );
            CREATE OR REPLACE TABLE prata_mercado (
                mes DATE, total INTEGER, total_anterior INTEGER, hibridos INTEGER, eletricos INTEGER
            );
        """)
        conexao.executemany("INSERT INTO bronze VALUES (?, ?, ?)", bronze)
        conexao.executemany("INSERT INTO prata_modelos VALUES (?, ?, ?, ?, ?, ?, ?)", modelos)
        conexao.executemany("INSERT INTO prata_mercado VALUES (?, ?, ?, ?, ?)", mercado)
        conexao.execute("""
            CREATE OR REPLACE TABLE ouro_modelos AS
            WITH geral AS (SELECT * FROM prata_modelos WHERE visao = 'geral'),
                 direta AS (SELECT * FROM prata_modelos WHERE visao = 'direta'),
                 varejo AS (SELECT * FROM prata_modelos WHERE visao = 'varejo'),
                 canais AS (
                     SELECT g.mes, g.segmento, g.posicao, g.marca, g.modelo, g.emplacamentos,
                            a.posicao - g.posicao AS subiu,
                            coalesce(d.emplacamentos, g.emplacamentos - v.emplacamentos) AS venda_direta,
                            coalesce(v.emplacamentos, g.emplacamentos - d.emplacamentos) AS varejo
                     FROM geral g
                     LEFT JOIN geral a ON a.mes = g.mes - INTERVAL '1 month'
                          AND (a.segmento, a.marca, a.modelo) = (g.segmento, g.marca, g.modelo)
                     LEFT JOIN direta d
                          ON (d.mes, d.segmento, d.marca, d.modelo) = (g.mes, g.segmento, g.marca, g.modelo)
                     LEFT JOIN varejo v
                          ON (v.mes, v.segmento, v.marca, v.modelo) = (g.mes, g.segmento, g.marca, g.modelo)
                 )
            SELECT *, 100.0 * venda_direta / nullif(emplacamentos, 0) AS pct_direta FROM canais;

            CREATE OR REPLACE TABLE ouro_mercado AS
            SELECT mes, total, 100.0 * (total - total_anterior) / nullif(total_anterior, 0) AS variacao_pct,
                   hibridos, eletricos, 100.0 * (hibridos + eletricos) / nullif(total, 0) AS pct_eletrificados
            FROM prata_mercado;
        """)
        conexao.commit()


def executar(observar):
    SINAL.unlink(missing_ok=True)
    limite = time.monotonic() + 15 * 60
    processados = ()
    while True:
        arquivos = pdfs_disponiveis()
        if arquivos and arquivos != processados:
            for _, caminho in arquivos:
                if caminho not in {anterior for _, anterior in processados}:
                    print(f"PDF disponível: {caminho.name}", flush=True)
            gravar_banco(arquivos)
            processados = arquivos
            print(f"Banco atualizado com {len(arquivos)} mês(es).", flush=True)
            if len(arquivos) == 3:
                SINAL.parent.mkdir(parents=True, exist_ok=True)
                SINAL.touch()
                return
        if not observar:
            if not arquivos:
                raise ValueError(f"Nenhum PDF mensal em {PASTA_PDF}")
            return
        restante = limite - time.monotonic()
        if restante <= 0:
            raise ValueError("Prazo de 15 minutos encerrado antes de completar os três meses")
        time.sleep(min(5, restante))


def main():
    parser = argparse.ArgumentParser(description="Carrega os PDFs mensais da Fenabrave no DuckDB.")
    parser.add_argument("--observar", action="store_true", help="aguarda até três PDFs mensais")
    args = parser.parse_args()
    try:
        executar(args.observar)
    except Exception as erro:
        parser.exit(1, f"Erro no pipeline: {erro}\n")


if __name__ == "__main__":
    main()
