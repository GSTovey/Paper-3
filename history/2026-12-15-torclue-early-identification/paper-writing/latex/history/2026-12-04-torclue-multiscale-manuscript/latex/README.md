# TorClue LaTeX sources

The current manuscript starts at [paper3.tex](./paper3.tex). Its six chapter files, `reference.bib` and `bilingual-draft.sty` are stored at this level. Build with XeLaTeX and direct build artifacts to a separate directory. The [draft PDF](./paper3.pdf) includes the Python-generated Figure 3. [Experimental results and figure sources](../../docs/summaries/history/2026-12-02-torclue-method-finalization-report.md)

The [historical single-flow draft](./history/single-flow-manuscript/main.tex) and its dedicated `Sections/`, `Figures/`, `Tables/` and `Biography/` are grouped under `history/single-flow-manuscript/`. It shares the `IEEEtran.cls`, bilingual style and bibliography in `latex/`. From the archive directory, set `TEXINPUTS` and `BIBINPUTS` to the absolute path of `latex/` followed by a colon, then build `main.tex` with XeLaTeX. [Research direction transition](../../docs/summaries/history/2026-11-30-paper3-direction-transition-record.md)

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

Before submission, remove `\usepackage{bilingual-draft}` from the manuscript entry point, remove the Chinese blocks and their `@zh-*` markers, remove the bilingual box wrappers, and retain the English manuscript with the normal IEEE layout. The original template in Downloads is unchanged.
