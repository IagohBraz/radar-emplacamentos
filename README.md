# Radar de Emplacamentos

Painel que transforma o relatório mensal de emplacamentos da [Fenabrave](https://www.fenabrave.org.br/Portal/conteudo/emplacamentos) em respostas prontas para quem gerencia uma rede de concessionárias.

## O problema

Todo mês a Fenabrave publica os veículos mais emplacados do Brasil em um PDF de 52 páginas. Comparar um mês com outro exige digitar tudo à mão. O Radar baixa os PDFs, extrai as tabelas que importam e mostra o resultado em um dashboard.

## Perguntas que o painel responde

1. O carro mais emplacado é mesmo o preferido do consumidor, ou vende mais para empresas e locadoras (venda direta)?
2. Quais modelos estão subindo e caindo no ranking?
3. Qual é o tamanho do mercado de eletrificados (híbridos e elétricos)?

O dashboard mostra primeiro as conclusões escritas em frases ("O que os dados dizem") e depois os gráficos. Uma segunda aba traz cenários.

## Como funciona

```
Site da Fenabrave -> PDF -> bronze -> prata -> ouro -> dashboard
```

| Arquivo | O que faz |
| --- | --- |
| `coletar.py` | Encontra os 3 PDFs mais recentes no site e baixa para `dados/pdf/AAAA_MM.pdf`. Grava primeiro como `.part`, confere se é um PDF válido e só então renomeia. |
| `pipeline.py` | Lê os PDFs com `pdfplumber`, localiza as 5 páginas úteis pelo título (mercado, ranking geral, eletrificados, venda direta e varejo) e monta o banco DuckDB `plataforma.duckdb` em camadas bronze, prata e ouro. Com `--observar`, processa cada PDF assim que ele chega. |
| `qualidade.py` | Roda 5 testes de qualidade no banco: meses e páginas completos, posições sem repetição nem lacunas, quantidades coerentes com o ranking e direta + varejo = geral. |
| `app.py` | Dashboard Streamlit que lê só a camada ouro. Filtros de mês e segmento, indicadores, insights em texto, gráfico de venda direta x varejo dos 10 primeiros e evolução dos eletrificados. |
| `test_aceites.py` | Testes automatizados de aceite (coleta, camada ouro e dashboard), sem depender de rede. |

### Camadas do banco

- **bronze**: texto bruto das páginas relevantes de cada PDF.
- **prata**: modelos (`prata_modelos`) e mercado (`prata_mercado`) já estruturados.
- **ouro**: tabelas prontas para o painel, com posições ganhas no ranking, venda direta, varejo, % de venda direta e % de eletrificados.

## Como rodar

Requer Python 3.11 ou superior.

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt

python coletar.py             # baixa os 3 PDFs mais recentes
python pipeline.py            # monta o banco plataforma.duckdb
python qualidade.py           # roda os 5 testes de qualidade
streamlit run app.py          # abre o dashboard
```

Para rodar os testes de aceite:

```bash
python -m unittest -v test_aceites
```

## Como o projeto foi feito

Dois agentes de IA trabalharam em paralelo na mesma pasta: o Claude escreveu `coletar.py` e `qualidade.py`, e o Codex escreveu `pipeline.py` e `app.py`. Eles não conversam entre si. A coordenação acontece por arquivos: o coletor só renomeia o PDF de `.part` para `.pdf` quando o download termina, e o pipeline cria `dados/status/pipeline.ok` quando os 3 meses estão no banco, o que libera os testes de qualidade. As regras estão em [`agents.md`](agents.md), o porquê em [`prd.md`](prd.md) e o como em [`spec.md`](spec.md).

## Fora do escopo

Login, nuvem, previsão e IA dentro do produto.

## Fonte

Dados: Fenabrave (Federação Nacional da Distribuição de Veículos Automotores).
