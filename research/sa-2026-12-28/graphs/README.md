# Situational Awareness argument maps

[Open all three maps as a PDF](../../../output/pdf/situational-awareness-argument-maps.pdf) · [Read the analysis](../README.md)

The two routes can each make full automation plausible in time for 2028–29. Both then require millions of productive AI researchers, a tenfold increase in the pace of research and a further leap to broad superhuman performance. The reviewed evidence leaves those steps unresolved.

[![Two routes to superintelligence by 2030, including objections and shared requirements](timeline.png)](../../../output/pdf/situational-awareness-argument-maps.pdf)

## How to read the maps

- A rectangle is a claim. Green means supported under this review, including stipulated inputs to a calculation. An unsupported forecast remains unsettled.
- A rounded capsule is an inference. It needs **all** incoming premises. When several inferences lead to a claim, **any one** may suffice.
- A red line with a bar challenges the inference it touches. A dashed red line marks a hypothetical objection. The evidence about weak judgment and human oversight challenges the shortcut from coding performance to autonomy. The separate argument from scaling remains open.
- A blocked inference can have sound arithmetic. On page two, the cited Oregon figure fails review. The Washington comparison independently supports the conclusion at the reviewer's 90% threshold.

## Full text and Graphviz sources

The wide SVGs keep HoldsUp's original claim text, identifiers and inference types. Follow the arrows from left to right. The poster above uses abbreviated labels and reads top to bottom.

| Page | Full graph | Source | Claims | Inferences | Connections | Conclusion under review |
| --- | --- | --- | ---: | ---: | ---: | --- |
| 1 | [Technical timeline](timeline.svg) | [DOT](timeline.dot) | 30 | 16 | 49 | Superintelligence by 2030 remains unsupported. |
| 2 | [Electricity use](power.svg) | [DOT](power.dot) | 6 | 3 | 9 | The cluster reaches the scale of a state's electricity use. |
| 3 | [Federal involvement](institutions.svg) | [DOT](institutions.dot) | 9 | 6 | 15 | A dedicated US AGI project by 2027–28 remains unsupported. |

The four objections on page one are included in its 49 connections. Each originates at an existing claim. All three graphs use the review as of 28 December 2026 with no extra assumptions. The timeline uses the [expanded review](../review.binding.json). Pages two and three use the [original case](../../../examples/situational-awareness/README.md).

## Rebuild from the repository root

```sh
d=research/sa-2026-12-28/graphs
uv run --frozen --with reportlab python "$d/build.py"
pdftoppm -png -singlefile -scale-to 2400 output/pdf/situational-awareness-argument-maps.pdf "$d/timeline"
```

The [builder](build.py) runs HoldsUp offline, writes its three Graphviz files and lays out the PDF with shorter labels. It verifies the timeline revision, compares every connection with `holdsup.render_dot`, and checks for overlapping nodes and connectors crossing unrelated nodes. ReportLab is only needed for the PDF. Poppler's `pdftoppm` makes the optional preview above.

To rebuild the wide views with Graphviz, run the following after defining `d` above. Layout may vary by font and Graphviz version.

```sh
for name in timeline power institutions; do
  dot -Tsvg -Gpad=0.2 -Granksep=0.65 -Gnodesep=0.32 -Gfontname=Helvetica \
    -Nfontname=Helvetica -Nfontsize=12 -Nmargin=0.22,0.13 \
    -Efontname=Helvetica -Efontsize=10 "$d/$name.dot" -o "$d/$name.svg"
done
```
