\# Regras da casa

  


Antes de escrever código, leia [PRD.md](http://PRD.md) (o porquê) e [SPEC.md](http://SPEC.md) (o como).

  


\## Quem faz o quê

\- Claude cria e edita só [`coletar.py`](http://coletar.py) e, depois, [`qualidade.py`](http://qualidade.py).

\- Codex cria e edita só [`pipeline.py`](http://pipeline.py) e, depois, [`app.py`](http://app.py).

  


Os dois trabalham ao mesmo tempo, na mesma pasta. Nunca edite o arquivo do outro. Se achar um erro nele, descreva no resumo final.

  


\## Como um avisa o outro

Os agentes não conversam. O aviso é um arquivo na pasta:

1\. O Claude baixa cada PDF como `dados/pdf/AAAA_MM.part` e só renomeia para `.pdf` quando o download termina.

2\. O Codex lê apenas `.pdf`. Nunca abra um `.part`.

3\. Quando os 3 meses estão no banco, [`pipeline.py`](http://pipeline.py) cria `dados/status/pipeline.ok`.

4\. O [`qualidade.py`](http://qualidade.py) só roda depois que esse arquivo existe.

  


\## Autonomia

\- Trabalhe até o fim sem pedir confirmação para o que está no SPEC.

\- Em dúvida pequena, escolha a opção mais simples e registre no resumo final.

\- Se um teste falhar, corrija o seu código e rode de novo, até 3 vezes. Depois, pare e explique o erro.

\- Pare e pergunte antes de: apagar algo que você não criou, mexer

  
