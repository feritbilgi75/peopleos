# Charts

Small hand-drawn SVG charts. No chart library. They draw only the data a page passes in; there is no sample data here.

```tsx
import { BarChart, ChartFigure, LineChart, Sparkline, StackedBar } from "@/components/charts";
```

## What each one is for

| Component | Use it for | Main props |
|---|---|---|
| `LineChart` | One or more series over time, an optional range band, an optional forecast | `title`, `summary`, `categories`, `series[{id,label,values,low?,high?,tone?}]`, `forecastFrom?`, `format?` |
| `BarChart` | Compare groups from a zero line. Horizontal by default, `orientation="vertical"` for a few short labels. Signed values and a per-bar `target` tick (skill gaps) | `title`, `summary`, `data[{id,label,value,target?,tone?}]`, `orientation?`, `targetLabel?`, `format?` |
| `StackedBar` | Parts of a whole per row (role coverage). Each segment has its own fill pattern | `title`, `summary`, `segments[{id,label}]`, `rows[{id,label,values}]`, `normalize?` |
| `Sparkline` | A tiny trend inside a list row. Hidden from assistive technology | `values`, `width?`, `height?`, `tone?` |
| `ChartFigure` | Wraps a chart: caption, one-sentence summary, a note (the formula), "Show as table", and the loading and error states | `caption`, `summary`, `note?`, `loading?`, `error?`, `onRetry?` |

A `null` value is a hidden value (for example fewer than 5 people). The line has a gap, the bar is replaced by text, the table says "Hidden", and a note under the chart explains it. Change the words with `hiddenText` and `hiddenNote`.

## Typical page use

```tsx
<ChartFigure
  caption="Headcount, last 24 months"
  summary="Headcount rose from 232 to 250; the forecast adds 6 more by December."
  note="Headcount counts people employed on the last day of each month."
  loading={q.isPending}
  error={q.error}
  onRetry={() => q.refetch()}
>
  <LineChart
    title="Headcount"
    summary="Headcount rose from 232 to 250; the forecast adds 6 more by December."
    categories={months}
    series={[{ id: "hc", label: "Headcount", values, low, high }]}
    forecastFrom={24}
    bandLabel="Approximate 95% range"
  />
</ChartFigure>
```

Pass the same summary to both. Inside a `ChartFigure` the picture drops its own `<desc>` so a screen reader hears the sentence once.

## Rules every chart follows

- Colours come from tokens (`stroke-ink`, `fill-success` and so on). The blue accent is never a data colour; it is only the keyboard focus ring. Every tone is at least 5.3:1 on white.
- Colour never carries meaning alone. Each series has a marker shape, a direct label (at the line end on wide boxes, in the legend always) and a table row. Stacked segments use solid, hatched, light and dotted fills. Forecast is dashed, shaded and labelled in words.
- Every chart is one `role="img"` with a name and a description, and has a table with the same numbers. The table is `sr-only` by default and visible when "Show as table" is on.
- Data points are real focusable elements laid over the picture: one tab stop, then arrow keys, Home and End. Hover, tap or focus writes the value in words under the chart instead of a tooltip.
- Layout is computed in pixels at the measured width of the box (`ResizeObserver`), so text stays 12 px on a 390 px phone and nothing overflows. Boxes under 480 px drop end labels and rely on the legend. Where `ResizeObserver` does not exist (jsdom) the width is 640.
- No data gives the shared `EmptyState`. Loading and error are the figure's job.

## Motion

Lines draw once, bars grow once, a ring and a cursor glide between points. All of it reuses the "soft, quick" spring behind `.enter` in `styles/motion.css` (`--enter-time`, `--enter-ease`). The line draw is that spring's step response applied to `stroke-dashoffset` (`pathLength="1"`); bars scale from their zero edge; stagger is a fraction of the settle time. See `charts.css`. `prefers-reduced-motion` turns it all off and leaves the final picture. Do not add a duration or a cubic-bezier here: run `node ~/.claude/skills/feel/scripts/audit.mjs <files> --feel "soft, quick"` after any change.

## Tests

`*.test.tsx` next to each component. `motion.test.ts` reads the sources and the stylesheet to check reduced motion, no hand-written time or colour, and that the accent is not used as a data colour. jsdom cannot lay out a page, so the 390 px check stubs the measured width (`@/test/chartWidth`) and asserts that every coordinate stays inside it.
