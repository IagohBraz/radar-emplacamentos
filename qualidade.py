"""Testes de qualidade do banco plataforma.duckdb.

Espera dados/status/pipeline.ok (até 15 minutos), abre o banco em modo
somente leitura, imprime OK ou FALHOU para cada teste e termina com
código 1 se algum falhar.
"""

import sys
import time
from pathlib import Path

import duckdb

RAIZ = Path(__file__).parent
BANCO = RAIZ / "plataforma.duckdb"
SINAL = RAIZ / "dados" / "status" / "pipeline.ok"
LIMITE_ESPERA = 15 * 60
INTERVALO = 5

GRUPO = "mes, visao, segmento"


def t1_bronze(con) -> tuple[bool, str]:
    """Há 3 meses na bronze, com 5 páginas cada."""
    linhas = con.execute(
        "SELECT mes, count(*) AS n, count(DISTINCT pagina) AS d FROM bronze GROUP BY mes ORDER BY mes"
    ).fetchall()
    ruins = [f"{m}: {n} páginas ({d} distintas)" for m, n, d in linhas if n != 5 or d != 5]
    if len(linhas) != 3:
        return False, f"{len(linhas)} mês(es) na bronze, esperado 3"
    if ruins:
        return False, "; ".join(ruins)
    return True, "3 meses x 5 páginas"


def t2_sem_repeticao(con) -> tuple[bool, str]:
    """Nenhuma posição repetida no mesmo mês, visão e segmento."""
    linhas = con.execute(
        f"""SELECT {GRUPO}, posicao, count(*) FROM prata_modelos
            GROUP BY {GRUPO}, posicao HAVING count(*) > 1
            ORDER BY {GRUPO}, posicao"""
    ).fetchall()
    if linhas:
        return False, f"{len(linhas)} repetição(ões), ex.: {linhas[:3]}"
    return True, "nenhuma posição repetida"


def t3_sem_buraco(con) -> tuple[bool, str]:
    """Nenhuma posição faltando na sequência (1..máximo)."""
    linhas = con.execute(
        f"""SELECT {GRUPO}, min(posicao), max(posicao), count(DISTINCT posicao)
            FROM prata_modelos GROUP BY {GRUPO}
            HAVING min(posicao) <> 1 OR max(posicao) <> count(DISTINCT posicao)
            ORDER BY {GRUPO}"""
    ).fetchall()
    if linhas:
        return False, f"{len(linhas)} grupo(s) com buraco, ex.: {linhas[:3]}"
    return True, "sequências completas"


def t4_ordem(con) -> tuple[bool, str]:
    """A quantidade nunca aumenta quando a posição desce."""
    linhas = con.execute(
        f"""SELECT * FROM (
                SELECT {GRUPO}, posicao, emplacamentos,
                       lag(emplacamentos) OVER (PARTITION BY {GRUPO} ORDER BY posicao) AS anterior
                FROM prata_modelos)
            WHERE emplacamentos > anterior
            ORDER BY {GRUPO}, posicao"""
    ).fetchall()
    if linhas:
        return False, f"{len(linhas)} inversão(ões), ex.: {linhas[:3]}"
    return True, "rankings em ordem decrescente"


def t5_soma(con) -> tuple[bool, str]:
    """Quando um modelo aparece nas três visões, direta + varejo = geral."""
    total, ruins = con.execute(
        """WITH p AS (
               SELECT mes, segmento, marca, modelo,
                      sum(emplacamentos) FILTER (WHERE visao = 'geral')  AS geral,
                      sum(emplacamentos) FILTER (WHERE visao = 'direta') AS direta,
                      sum(emplacamentos) FILTER (WHERE visao = 'varejo') AS varejo
               FROM prata_modelos GROUP BY mes, segmento, marca, modelo)
           SELECT count(*), count(*) FILTER (WHERE direta + varejo <> geral)
           FROM p WHERE geral IS NOT NULL AND direta IS NOT NULL AND varejo IS NOT NULL"""
    ).fetchone()
    if total == 0:
        return False, "nenhum modelo aparece nas três visões"
    if ruins:
        exemplos = con.execute(
            """WITH p AS (
                   SELECT mes, segmento, marca, modelo,
                          sum(emplacamentos) FILTER (WHERE visao = 'geral')  AS geral,
                          sum(emplacamentos) FILTER (WHERE visao = 'direta') AS direta,
                          sum(emplacamentos) FILTER (WHERE visao = 'varejo') AS varejo
                   FROM prata_modelos GROUP BY mes, segmento, marca, modelo)
               SELECT * FROM p WHERE direta + varejo <> geral LIMIT 3"""
        ).fetchall()
        return False, f"{ruins} de {total} modelos não somam, ex.: {exemplos}"
    return True, f"{total} modelos conferidos"


TESTES = [
    ("1. Bronze com 3 meses e 5 páginas cada", t1_bronze),
    ("2. Nenhuma posição repetida", t2_sem_repeticao),
    ("3. Nenhuma posição faltando", t3_sem_buraco),
    ("4. Quantidade não aumenta quando a posição desce", t4_ordem),
    ("5. Direta + varejo = geral", t5_soma),
]


def rodar(con) -> bool:
    tudo_ok = True
    for nome, teste in TESTES:
        try:
            ok, detalhe = teste(con)
        except Exception as erro:  # tabela ausente, coluna errada etc.
            ok, detalhe = False, f"erro: {erro}"
        print(f"{'OK     ' if ok else 'FALHOU '} {nome} — {detalhe}")
        tudo_ok &= ok
    return tudo_ok


def esperar_sinal() -> bool:
    inicio = time.monotonic()
    avisou = False
    while not SINAL.exists():
        if time.monotonic() - inicio > LIMITE_ESPERA:
            return False
        if not avisou:
            print(f"Aguardando {SINAL.relative_to(RAIZ)} (até 15 minutos)...")
            avisou = True
        time.sleep(INTERVALO)
    return True


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    if not esperar_sinal():
        print("FALHOU: pipeline.ok não apareceu em 15 minutos.", file=sys.stderr)
        return 1
    con = duckdb.connect(str(BANCO), read_only=True)
    try:
        ok = rodar(con)
    finally:
        con.close()
    print("Resultado:", "todos os testes passaram" if ok else "há testes falhando")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
