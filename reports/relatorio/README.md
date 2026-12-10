# reports/relatorio/

Projeto LaTeX do relatório final da trilha de AM, no template da SBC. O PDF entregue é
[`../antecipa_recife.pdf`](../antecipa_recife.pdf); esta pasta guarda o fonte para quem precisar
recompilar ou conferir de onde veio cada trecho.

| Arquivo | O que é |
|---|---|
| `main.tex` | o relatório inteiro (texto, tabelas, referências em `thebibliography`) |
| `sbc-template.sty`, `sbc.bst`, `caption2.sty` | template da SBC, sem alteração de margens, fontes ou espaçamento |
| `figuras/` | as figuras usadas no texto, copiadas de `reports/figuras/` e `reports/resultados/` com o caminho no nome (`figuras_eda_…`, `figuras_sistema_…`, `resultados_campeao_…`) |

## Como compilar

**Overleaf:** compacte esta pasta (ou baixe só ela), e no Overleaf use *New Project > Upload
Project* com o `.zip`. O compilador padrão (pdfLaTeX) serve; o documento principal é o `main.tex`.

**Na máquina**, com uma distribuição TeX (TeX Live ou MiKTeX) que tenha `babel` com português:

```bash
cd reports/relatorio
pdflatex main.tex
pdflatex main.tex   # a segunda passada resolve as referências cruzadas de tabelas e figuras
```

As referências bibliográficas estão no próprio `main.tex` (`thebibliography`), então não é preciso
BibTeX. Os auxiliares (`*.aux`, `*.log`, `*.out`, `*.toc`) estão no `.gitignore`.

Os números do texto vêm de `reports/resultados/` e `reports/experimentos/`; a origem de cada um está
em [`../resultados.md`](../resultados.md). Para mudar o relatório, edite o `.tex` e gere de novo o
PDF entregue em `reports/antecipa_recife.pdf`.
