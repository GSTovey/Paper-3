# IEEE Transactions bilingual manuscript scaffold

**Current manuscript.** TorClue is compiled from [paper3.tex](./paper3.tex) with XeLaTeX. The [draft PDF](./paper3.pdf) contains empty spaces for the first two figures and includes the Python-generated observation-budget PDF as Figure 3. [Experimental results and figure sources](../../docs/summaries/2026-12-02-torclue-method-finalization-report.md)

**Historical manuscript.** The introduction and related work describe the one-way, single-flow detection task and its associated low-FPR claims. These sections were marked inactive on 2026-11-30. [Research direction transition](../../docs/summaries/history/2026-11-30-paper3-direction-transition-record.md)

The historical draft uses the supplied IEEE Transactions class. `bilingual-draft.sty` adds Chinese typesetting and visible bilingual review boxes.

Compile this mode with **XeLaTeX**. The package uses `xeCJK` and selects `PingFang SC` when it is available, with `Hiragino Sans GB` as a fallback.

## Layout

- `main.tex`: document entry point and package configuration.
- `bilingual-draft.sty`: draft-only Chinese font setup and bilingual boxes.
- `Sections/`: section-level manuscript sources, included from `main.tex`.
- `Figures/`: figure assets and optional figure-environment snippets.
- `Tables/`: table sources, inserted with `\input{Tables/<file>}` at the required position.
- `Biography/`: author biography sources, enabled near the end of `main.tex` when ready.
- `reference.bib`: BibTeX database.
- `IEEEtran.cls`: document class copied from the supplied template.

## Bilingual block format

Keep the source-location comments and the visible draft boxes together:

```latex
\begin{zhblock}{intro-motivation-01}
% @zh-begin:intro-motivation-01
中文段落。
% @zh-end:intro-motivation-01
\end{zhblock}

\begin{enblock}{intro-motivation-01}{sha256:<hash-of-the-chinese-block>}
% @en-begin:intro-motivation-01 source_hash=sha256:<hash-of-the-chinese-block>
English paragraph.
% @en-end:intro-motivation-01
\end{enblock}
```

The block ID is the stable paragraph name. The English marker stores the SHA-256 hash of the normalized Chinese block so that a Chinese revision can be located and its English counterpart checked. The same marker format is used for headings, figures, tables, abstracts, and biographies.

For a section heading, use the `zhheading` box for the Chinese heading and keep the numbered English `\section{...}` active immediately after it. This preserves the IEEE section numbering while showing the Chinese heading during drafting.

## Final English cleanup

Before submission, remove `\usepackage{bilingual-draft}` from `main.tex`, remove the Chinese blocks and their `@zh-*` markers, remove the bilingual box wrappers, and retain the English manuscript with the normal IEEE layout. The original template in Downloads is unchanged.
