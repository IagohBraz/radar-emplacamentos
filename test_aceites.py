"""Aceites locais do Radar. Execute com python -m unittest -v test_aceites."""

import io
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, call, patch

import duckdb
from streamlit.testing.v1 import AppTest

import coletar
import pipeline


class Ouro(unittest.TestCase):
    def test_referencia_2026(self):
        arquivos = [(date(2026, m, 1), pipeline.PASTA_PDF / f"2026_{m:02}.pdf")
                    for m in (9, 10, 11)]
        faltam = [p.name for _, p in arquivos if not p.is_file()]
        if faltam:
            self.skipTest("Referência indisponível em dados/pdf: " + ", ".join(faltam))

        with TemporaryDirectory() as pasta:
            banco = Path(pasta) / "ouro.duckdb"
            with patch.object(pipeline, "BANCO", banco):
                pipeline.gravar_banco(arquivos)
            with duckdb.connect(str(banco), read_only=True) as con:
                self.assertEqual(con.execute("""
                    SELECT mes, marca, modelo, emplacamentos FROM ouro_modelos
                    WHERE segmento = 'Automóveis' AND posicao = 1 ORDER BY mes
                """).fetchall(), [
                    (date(2026, 9, 1), "VW", "POLO", 11095),
                    (date(2026, 10, 1), "HYUNDAI", "HB20", 9037),
                    (date(2026, 11, 1), "VW", "TERA", 11409),
                ])
                self.assertEqual(con.execute("""
                    SELECT total, round(pct_eletrificados, 1) FROM ouro_mercado
                    WHERE mes = DATE '2026-11-01'
                """).fetchall(), [(262876, 24.4)])
                self.assertEqual(con.execute("""
                    SELECT round(pct_direta, 1) FROM ouro_modelos
                    WHERE mes = DATE '2026-11-01' AND segmento = 'Automóveis'
                      AND marca = 'VW' AND modelo = 'TERA'
                """).fetchall(), [(70.4,)])
                self.assertEqual(con.execute("""
                    SELECT marca, modelo, varejo FROM ouro_modelos
                    WHERE mes = DATE '2026-11-01' AND segmento = 'Automóveis'
                    ORDER BY varejo DESC NULLS LAST LIMIT 1
                """).fetchall(), [("BYD", "DOLPHIN MINI", 6238)])


class Coleta(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(coletar, "PASTA", self.pasta))
        self.sessao = self.enterContext(patch("coletar.requests.Session")).return_value
        self.espera = self.enterContext(patch("coletar.time.sleep"))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.erro = self.enterContext(redirect_stderr(io.StringIO()))
        self.links = ["11_02", "08_02", "10_02 2", "09_02", "11_02", "12_01"]
        self.conteudo = b"%PDF-1.7"
        self.sessao.get.side_effect = self.responder

    def responder(self, url, **kwargs):
        resposta = MagicMock()
        if url == coletar.FONTE:
            resposta.text = "".join(
                f'<a href="http://local.test/files/2026_{nome}.pdf">PDF</a>'
                for nome in self.links
            )
        else:
            destino = self.pasta / (url.split("/")[-1][:7] + ".pdf")

            def blocos(chunk_size):
                self.assertTrue(destino.with_suffix(".part").is_file())
                self.assertFalse(destino.exists())
                yield self.conteudo[:2]
                yield self.conteudo[2:]
                self.assertFalse(destino.exists())

            resposta.__enter__.return_value.iter_content.side_effect = blocos
        return resposta

    def test_tres_recentes_e_reexecucao(self):
        self.assertEqual(coletar.main(), 0)
        urls = [c.args[0] for c in self.sessao.get.call_args_list]
        self.assertCountEqual(urls, [coletar.FONTE, "https://local.test/files/2026_09_02.pdf",
                                     "https://local.test/files/2026_10_02%202.pdf",
                                     "https://local.test/files/2026_11_02.pdf"])
        self.assertEqual(self.espera.call_args_list, [call(2), call(2)])
        self.assertCountEqual([p.name for p in self.pasta.iterdir()],
                              ["2026_09.pdf", "2026_10.pdf", "2026_11.pdf"])
        for pdf in self.pasta.glob("*.pdf"):
            self.assertEqual(pdf.read_bytes(), self.conteudo)
        self.sessao.get.reset_mock()
        self.espera.reset_mock()
        self.assertEqual(coletar.main(), 0)
        self.sessao.get.assert_called_once()
        self.assertEqual(self.sessao.get.call_args.args[0], coletar.FONTE)
        self.espera.assert_not_called()

    def test_meses_insuficientes(self):
        self.links = ["11_02", "10_02", "11_02", "12_01"]
        self.assertEqual(coletar.main(), 1)
        self.assertIn("ERRO", self.erro.getvalue())
        self.sessao.get.assert_called_once()
        self.assertFalse(list(self.pasta.iterdir()))

    def test_assinatura_invalida(self):
        self.conteudo = b"<html>"
        with self.assertRaisesRegex(ValueError, "não é PDF"):
            coletar.main()
        self.assertFalse(list(self.pasta.iterdir()))


class Dashboard(unittest.TestCase):
    def test_filtros(self):
        pasta = Path(self.enterContext(TemporaryDirectory()))
        app = shutil.copy(Path(__file__).with_name("app.py"), pasta)
        banco = pasta / "plataforma.duckdb"
        with duckdb.connect(str(banco)) as con:
            con.execute("""
                CREATE TABLE ouro_mercado AS
                SELECT make_date(2026, m, 1) AS mes, 1000 * m AS total,
                       1.0::DOUBLE AS variacao_pct, 200 AS hibridos, 100 AS eletricos,
                       30.0 / m AS pct_eletrificados
                FROM range(9, 12) meses(m);
                CREATE TABLE ouro_modelos AS
                SELECT mes, segmento, 1 AS posicao, 'Marca' AS marca,
                       segmento || '-' || month(mes) AS modelo, 100 AS emplacamentos,
                       NULL::INTEGER AS subiu, 40 AS venda_direta, 60 AS varejo,
                       40::DOUBLE AS pct_direta
                FROM ouro_mercado CROSS JOIN
                     (VALUES ('Automóveis'), ('Comerciais leves')) segmentos(segmento)
            """)
        tela = AppTest.from_file(str(app), default_timeout=20).run()
        self.assertFalse(tela.exception)
        self.assertEqual(tela.selectbox[0].options,
                         ["Novembro/2026", "Outubro/2026", "Setembro/2026"])
        segmentos = ["Automóveis", "Comerciais leves"]
        self.assertEqual(tela.selectbox[1].options, segmentos)
        for i, mes in enumerate((11, 10, 9)):
            for segmento in segmentos:
                with self.subTest(mes=mes, segmento=segmento):
                    tela.selectbox[0].select_index(i)
                    tela.selectbox[1].select(segmento).run()
                    self.assertFalse(tela.exception)
                    self.assertFalse(tela.error)
                    valores = {m.label: m.value for m in tela.metric}
                    self.assertEqual(valores["Mercado total"], f"{mes}.000")
                    self.assertEqual(valores["Líder geral"], f"Marca {segmento}-{mes}")

        with duckdb.connect(str(banco)) as con:
            con.execute("""DELETE FROM ouro_modelos WHERE mes = DATE '2026-11-01'
                           AND segmento = 'Automóveis'""")
        tela.selectbox[0].select_index(0)
        tela.selectbox[1].select("Automóveis").run()
        self.assertFalse(tela.exception)
        self.assertFalse(tela.error)
        self.assertEqual(tela.info[0].value, "Não há modelos para o mês e o segmento selecionados.")
        self.assertFalse(tela.metric)
