"""Coleta os 3 PDFs mais recentes de emplacamentos da Fenabrave.

Grava cada um como dados/pdf/AAAA_MM.part, confere a assinatura %PDF
e só então renomeia para dados/pdf/AAAA_MM.pdf.
"""

import re
import sys
import time
from pathlib import Path
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

FONTE = "https://www.fenabrave.org.br/Portal/conteudo/emplacamentos"
PASTA = Path(__file__).parent / "dados" / "pdf"
MESES = 3
ESPERA = 2
CABECALHO = {"User-Agent": "Mozilla/5.0 (radar-emplacamentos)"}
PADRAO = re.compile(r"files/(\d{4})_(\d{2})_02[^/]*\.pdf$", re.IGNORECASE)


def encontrar_links(html: str) -> dict[str, str]:
    """Devolve {'AAAA_MM': url} para cada link files/AAAA_MM_02*.pdf."""
    links: dict[str, str] = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        href = a["href"].strip()
        achado = PADRAO.search(href)
        if not achado:
            continue
        mes = f"{achado.group(1)}_{achado.group(2)}"
        # Codifica espaços e afins (ex.: "2026_10_02 2.pdf"), mantendo a estrutura da URL.
        url = quote(urljoin(FONTE, href), safe=":/?&=%")
        # A página lista os links como http://, mas o servidor só entrega por https (http dá 404).
        if url.startswith("http://"):
            url = "https://" + url[len("http://"):]
        links.setdefault(mes, url)
    return links


def baixar(sessao: requests.Session, url: str, destino: Path) -> None:
    parte = destino.with_suffix(".part")
    try:
        with sessao.get(url, timeout=120, stream=True) as resp:
            resp.raise_for_status()
            with open(parte, "wb") as f:
                for bloco in resp.iter_content(chunk_size=65536):
                    f.write(bloco)
        with open(parte, "rb") as f:
            if f.read(4) != b"%PDF":
                raise ValueError(f"conteúdo de {url} não é PDF")
        parte.replace(destino)
    finally:
        parte.unlink(missing_ok=True)


def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    sessao = requests.Session()
    sessao.headers.update(CABECALHO)

    resp = sessao.get(FONTE, timeout=60)
    resp.raise_for_status()
    links = encontrar_links(resp.text)

    if len(links) < MESES:
        print(f"ERRO: encontrei {len(links)} link(s) de PDF; preciso de {MESES}.", file=sys.stderr)
        return 1

    recentes = sorted(links, reverse=True)[:MESES]
    baixou_antes = False
    for mes in sorted(recentes):
        destino = PASTA / f"{mes}.pdf"
        if destino.exists():
            print(f"{mes}: já existe, pulando")
            continue
        if baixou_antes:
            time.sleep(ESPERA)
        print(f"{mes}: baixando {links[mes]}")
        baixar(sessao, links[mes], destino)
        baixou_antes = True
        print(f"{mes}: ok ({destino.stat().st_size:,} bytes)")

    print("Coleta concluída:", ", ".join(sorted(recentes)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
