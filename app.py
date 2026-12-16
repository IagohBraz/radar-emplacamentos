from pathlib import Path

import altair as alt
import duckdb
import streamlit as st
from pandas import notna


BANCO = Path(__file__).resolve().with_name("plataforma.duckdb")
FONTE = "https://www.fenabrave.org.br/Portal/conteudo/emplacamentos"
MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)
CORES = ["#3657a5", "#108274"]
EIXO_INTEIRO = alt.Axis(labelExpr="replace(format(datum.value, ',.0f'), /,/g, '.')")


def numero(valor):
    return f"{valor:,.0f}".replace(",", ".")


def percentual(valor):
    return f"{valor:.1f}%".replace(".", ",")


def rotulo_mes(mes):
    return f"{MESES[mes.month - 1].capitalize()}/{mes.year}"


def ler_ouro():
    with duckdb.connect(str(BANCO), read_only=True) as conexao:
        mercado = conexao.execute("SELECT * FROM ouro_mercado ORDER BY mes").df()
        modelos = conexao.execute("SELECT * FROM ouro_modelos ORDER BY posicao").df()
    modelos["nome"] = modelos["marca"] + " " + modelos["modelo"]
    return mercado, modelos


def insights(ranking, top, lider, varejo):
    if varejo is None:
        st.write(f"**{lider.nome}** lidera o ranking geral. O volume de varejo está indisponível.")
    elif lider.nome == varejo.nome:
        st.write(
            f"**{lider.nome}** lidera tanto o ranking geral quanto o varejo, "
            f"com **{numero(varejo.varejo)}** emplacamentos no varejo."
        )
    else:
        st.write(
            f"**{lider.nome}** lidera no total, com **{numero(lider.emplacamentos)}** emplacamentos. "
            f"No varejo, o primeiro é **{varejo.nome}**, com **{numero(varejo.varejo)}**."
        )
    if notna(lider.pct_direta):
        st.write(
            f"**{percentual(lider.pct_direta)}** dos emplacamentos de **{lider.nome}** "
            "foram por venda direta."
        )

    canais = top.dropna(subset=["pct_direta"])
    if canais.empty:
        st.write(f"A participação de venda direta está indisponível para os {len(top)} primeiros.")
    else:
        dependencia = canais.loc[canais["pct_direta"].idxmax()]
        st.write(
            f"Entre os {len(top)} primeiros, **{dependencia.nome}** tem a maior participação de venda direta, "
            f"com **{percentual(dependencia.pct_direta)}**."
        )

    comparaveis = ranking.dropna(subset=["subiu"])
    if comparaveis.empty:
        st.write("A evolução do ranking fica disponível quando há posições comparáveis no mês anterior.")
        return
    for movimentos, coluna, verbo in (
        (comparaveis[comparaveis["subiu"] > 0], "maior alta", "subiu"),
        (comparaveis[comparaveis["subiu"] < 0], "maior queda", "caiu"),
    ):
        if movimentos.empty:
            st.write(f"Nenhum modelo comparável {verbo} no ranking.")
        else:
            indice = movimentos["subiu"].idxmax() if verbo == "subiu" else movimentos["subiu"].idxmin()
            destaque = movimentos.loc[indice]
            posicoes = abs(int(destaque.subiu))
            unidade = "posição" if posicoes == 1 else "posições"
            st.write(f"**{destaque.nome}** teve a {coluna} e {verbo} **{posicoes} {unidade}**.")


def grafico_canais(top):
    canais = top.melt(
        id_vars=["nome"], value_vars=["venda_direta", "varejo"],
        var_name="canal", value_name="volume",
    ).dropna(subset=["volume"])
    if canais.empty:
        st.info(f"Os volumes por canal estão indisponíveis para os {len(top)} primeiros.")
        return
    canais["canal"] = canais["canal"].map({"venda_direta": "Venda direta", "varejo": "Varejo"})
    canais["volume_br"] = canais["volume"].map(numero)
    grafico = alt.Chart(canais).mark_bar().encode(
        x=alt.X("volume:Q", title="Emplacamentos", axis=EIXO_INTEIRO),
        y=alt.Y("nome:N", title=None, sort=top["nome"].tolist()),
        color=alt.Color("canal:N", title=None, scale=alt.Scale(
            domain=["Venda direta", "Varejo"], range=CORES,
        )),
        tooltip=[
            alt.Tooltip("nome:N", title="Modelo"),
            alt.Tooltip("canal:N", title="Canal"),
            alt.Tooltip("volume_br:N", title="Emplacamentos"),
        ],
    )
    mostrar_grafico(grafico)


def grafico_eletrificados(mercado):
    serie = mercado.assign(periodo=mercado["mes"].map(rotulo_mes)).melt(
        id_vars=["periodo"], value_vars=["hibridos", "eletricos"],
        var_name="tipo", value_name="volume",
    )
    serie["tipo"] = serie["tipo"].map({"hibridos": "Híbridos", "eletricos": "Elétricos"})
    serie["volume_br"] = serie["volume"].map(numero)
    grafico = alt.Chart(serie).mark_bar().encode(
        x=alt.X("periodo:N", title=None, sort=mercado["mes"].map(rotulo_mes).tolist()),
        xOffset="tipo:N",
        y=alt.Y("volume:Q", title="Emplacamentos", axis=EIXO_INTEIRO),
        color=alt.Color("tipo:N", title=None, scale=alt.Scale(
            domain=["Híbridos", "Elétricos"], range=CORES,
        )),
        tooltip=[
            alt.Tooltip("periodo:N", title="Mês"),
            alt.Tooltip("tipo:N", title="Tipo"),
            alt.Tooltip("volume_br:N", title="Emplacamentos"),
        ],
    )
    mostrar_grafico(grafico)


def mostrar_grafico(grafico):
    st.altair_chart(grafico, width="stretch", theme=None)


def cenarios(mercado):
    st.subheader("Participação dos eletrificados")
    atual = int(mercado.hibridos + mercado.eletricos)
    meta = st.slider(
        "Participação no cenário (%)", 0.0, 100.0, round(float(mercado.pct_eletrificados), 1), 0.1,
    )
    simulado = round(mercado.total * meta / 100)
    diferenca = simulado - atual
    st.write(
        f"Com o mercado mantido em **{numero(mercado.total)}** emplacamentos, "
        f"uma participação de **{percentual(meta)}** corresponderia a "
        f"**{numero(simulado)}** eletrificados."
    )
    if diferenca:
        sentido = "a mais" if diferenca > 0 else "a menos"
        st.write(f"São **{numero(abs(diferenca))}** emplacamentos {sentido} que no mês selecionado.")
    else:
        st.write("O volume do cenário coincide com o do mês selecionado.")
    dados = alt.Data(values=[
        {"situacao": "Observado", "volume": atual, "volume_br": numero(atual)},
        {"situacao": "Cenário", "volume": simulado, "volume_br": numero(simulado)},
    ])
    grafico = alt.Chart(dados).mark_bar(color=CORES[0]).encode(
        x=alt.X("volume:Q", title="Emplacamentos de eletrificados", axis=EIXO_INTEIRO),
        y=alt.Y("situacao:N", title=None, sort=["Observado", "Cenário"]),
        tooltip=alt.Tooltip("volume_br:N", title="Emplacamentos"),
    )
    mostrar_grafico(grafico)


def main():
    st.set_page_config(page_title="Radar de Emplacamentos", layout="wide")
    st.title("Radar de Emplacamentos")
    try:
        mercado, modelos = ler_ouro()
    except duckdb.Error:
        st.info("Aguardando o banco de emplacamentos. Execute o pipeline para carregar os dados.")
        return
    if mercado.empty or modelos.empty:
        st.info("Ainda não há dados de emplacamentos disponíveis.")
        return

    filtro_mes, filtro_segmento = st.columns(2)
    mes = filtro_mes.selectbox("Mês", mercado["mes"].tolist()[::-1], format_func=rotulo_mes)
    segmento = filtro_segmento.selectbox("Segmento", sorted(modelos["segmento"].unique()))
    mensal = mercado.loc[mercado["mes"] == mes].iloc[0]
    ranking = modelos.loc[(modelos["mes"] == mes) & (modelos["segmento"] == segmento)]
    if ranking.empty:
        st.info("Não há modelos para o mês e o segmento selecionados.")
        return

    lider = ranking.iloc[0]
    com_varejo = ranking.dropna(subset=["varejo"])
    varejo = None if com_varejo.empty else com_varejo.loc[com_varejo["varejo"].idxmax()]
    top = ranking.head(20)
    resumo, simulacao = st.tabs(["Emplacamentos", "Cenários"])
    with resumo:
        total, eletrificados, geral, consumidor = st.columns(4)
        variacao = mensal.variacao_pct
        delta = (("+" if variacao > 0 else "") + percentual(variacao)) if notna(variacao) else None
        total.metric("Mercado total", numero(mensal.total), delta=delta)
        eletrificados.metric("Eletrificados", percentual(mensal.pct_eletrificados))
        geral.metric("Líder geral", lider.nome)
        consumidor.metric("Líder do varejo", varejo.nome if varejo is not None else "Indisponível")
        st.caption("Mercado total e eletrificados incluem automóveis e comerciais leves.")
        st.subheader("O que os dados dizem")
        insights(ranking, top, lider, varejo)
        st.subheader(f"Top {len(top)} modelos por emplacamentos — venda direta e varejo")
        grafico_canais(top)
        st.subheader("Híbridos e elétricos por mês")
        grafico_eletrificados(mercado)
    with simulacao:
        cenarios(mensal)
    st.caption(f"Fonte: [Fenabrave]({FONTE})")


if __name__ == "__main__":
    main()
