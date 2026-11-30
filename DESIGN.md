---
name: Harga Pangan
description: Indonesian food prices, producer to shop shelf, set like a newspaper data desk.
colors:
  ink: "#14211b"
  paper: "#e9f1ec"
  sheet: "#f7fbf8"
  graphite: "#47564d"
  rule: "#b4c7bb"
  selection: "#d9e7de"
  retail-rust: "#b93a14"
  producer-teal: "#0b6b5d"
  modern-violet: "#6b3fa0"
  wholesale-ochre: "#8a5a00"
  focus-blue: "#1b4fd8"
  caution-wash: "#fff1b8"
  caution-ink: "#5a3a00"
  caution-rule: "#a06800"
  widening: "#a8320f"
  narrowing: "#0b6b5d"
  night-paper: "#0f1713"
  night-sheet: "#17211b"
  night-ink: "#e6efe9"
  night-graphite: "#a5b5ab"
  night-rule: "#3a4a40"
  night-selection: "#22312a"
  night-retail: "#ff8a5b"
  night-producer: "#4fd1b8"
  night-modern: "#b79cf0"
  night-wholesale: "#e8b84a"
  night-focus: "#8fb0ff"
  night-caution-wash: "#3a2c10"
  night-caution-ink: "#f2c46b"
  night-caution-rule: "#a47a2c"
  night-widening: "#ff9a72"
typography:
  display:
    fontFamily: "Iowan Old Style, Palatino Linotype, Palatino, Book Antiqua, Georgia, serif"
    fontSize: "clamp(2rem, 6.5vw, 3.4rem)"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.01em"
  headline:
    fontFamily: "Iowan Old Style, Palatino Linotype, Palatino, Book Antiqua, Georgia, serif"
    fontSize: "clamp(1.15rem, 3.2vw, 1.6rem)"
    fontWeight: 400
    lineHeight: 1.35
  title:
    fontFamily: "Iowan Old Style, Palatino Linotype, Palatino, Book Antiqua, Georgia, serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.2
  body:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  label:
    fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    letterSpacing: "0.12em"
rounded:
  none: "0px"
spacing:
  gutter-phone: "16px"
  gutter-wide: "28px"
  block: "40px"
  stack: "20px"
components:
  button:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "8px 14px"
    height: "40px"
  button-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
  select-commodity:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "8px 12px"
    height: "46px"
  download-link:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "9px 12px"
    height: "44px"
  badge-unrepresentative:
    backgroundColor: "{colors.caution-wash}"
    textColor: "{colors.caution-ink}"
    rounded: "{rounded.none}"
    padding: "0 6px"
  card-hero:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.none}"
    padding: "24px 28px 28px"
---

# Design System: Harga Pangan

## Overview

**Creative North Star: "The Data Desk"**

A newspaper's data desk at the moment a story is filed. The page opens with a double-ruled masthead and a serif headline. Before any chart, it says the number in a full sentence: "Pembeli membayar 14,8% lebih mahal daripada harga yang diterima produsen." The evidence comes after the claim, as it would in a print lede. A journalist on deadline should be able to lift a figure and its source line without reading anything else.

The density is that of a well-set data page, not an app. Corners are square, borders are drawn in ink, and figures sit in tabular columns. The interface reads as print: controls look like parts of a ruled page, not floating widgets. The two themes are one cool green family, inverted. By day it is pale green-grey paper with near-black green ink; by night, deep green-black with pale green-white ink. The reader's system preference decides which, and a masthead toggle overrides it. Warm cream and beige are rejected (2026-12-01): they read as a reflexive "tasteful" default rather than a choice.

Honesty is a visual property here. A day with no survey is drawn as a gap, not bridged. A region whose producer price is not representative is hatched and labelled, never removed. The system's look is built to show what the data does and does not say.

**Key Characteristics:**
- Sentence first, chart second: every view leads with the figure stated in words.
- Square everything (0px radius) with ink borders, like a ruled print page.
- Two accents carry all the meaning: rust for retail, teal for producer.
- Tabular figures everywhere, so columns of rupiah align.
- One cool green family across both themes, inverted for night.
- System fonts only: nothing is fetched from a third party.

## Colors

One cool green neutral family carries the page; two saturated accents carry the data and nothing else.

### Primary
- **Retail Rust** (`retail-rust`): what the shopper pays. The retail series line, the retail end of the price-ladder bar, and the emphasised figure in the headline sentence. In charts, the band between retail and producer is filled with this colour at 13% opacity, so the gap is visible as an area.
- **Producer Teal** (`producer-teal`): what the producer receives. The producer series line and the producer bar. It doubles as **Narrowing** (`narrowing`) on the four-week change: a gap closing toward the producer.

### Secondary
- **Modern Violet** (`modern-violet`): the modern-market tier. Always a dashed line (6px dash, 4px gap) at 1.5px, off by default.
- **Wholesale Ochre** (`wholesale-ochre`): the wholesaler tier. Always a dotted line (2px dash, 3px gap) at 1.5px, off by default.

### Tertiary
- **Caution Wash / Caution Ink / Caution Rule** (`caution-wash`, `caution-ink`, `caution-rule`): the only warm colours on the page, reserved for things a reader must not misread. They appear on the sample-mode banner, the stale-data stamp, the load-failure alert, the "TIDAK REPRESENTATIF" badge, the explanatory note above the province table, and the hatching on inverted rows.
- **Widening** (`widening`): a four-week change where the retail-to-producer gap grew. Shown bold, with ▲.
- **Focus Blue** (`focus-blue`): keyboard focus rings only, 3px solid with 2px offset.

### Neutral
- **Ink** (`ink`): text, borders, the masthead rules and the pressed fill of controls.
- **Paper** (`paper`): the page ground.
- **Sheet** (`sheet`): raised surfaces (hero card, charts, tables, province panel), one step lighter than paper.
- **Graphite** (`graphite`): secondary text, labels, kickers, axis-adjacent notes.
- **Rule** (`rule`): hairline borders and chart gridlines.
- **Selection** (`selection`): hover rows, the sorted column header, the selected province row.

The `night-*` tokens are the same roles for the dark theme. Each `night-*` token replaces its day counterpart one for one. Neither theme is forced: the page takes the reader's stored choice, else `prefers-color-scheme`, set before first paint, with a toggle in the masthead.

### Named Rules
**The Two Voices Rule.** Rust and teal are the only colours that mean anything about prices. Never introduce a third accent for emphasis; if something needs weight, use type weight or the ink.

**The Caution Is Reserved Rule.** The warm caution family appears only on things a reader could misread: sample data, stale data, failed loads, unrepresentative rows. Never use it for decoration or general highlighting.

**The No Cream Rule.** Neither theme uses a warm cream, beige or parchment ground. Both stay in the cool green family.

## Typography

**Display Font:** a system book serif, `Iowan Old Style`, with `Palatino Linotype`, `Palatino`, `Book Antiqua`, `Georgia` as fallbacks.
**Body Font:** the system sans, `system-ui`, with `-apple-system`, `Segoe UI`, `Roboto`, `Noto Sans` as fallbacks.

**Character:** a newspaper pairing: an old-style serif with a reporter's voice for anything said in words, and a plain sans for everything read as data. Neither is downloaded.

### Hierarchy
- **Display** (700, `clamp(2rem, 6.5vw, 3.4rem)`, 1.05): the masthead title only, "Dari produsen ke pembeli".
- **Headline** (400, `clamp(1.15rem, 3.2vw, 1.6rem)`, 1.35): the lede sentence that states the figure, capped at 46rem. The figure inside it is bold and set in retail rust.
- **Title** (700, 1.5rem, 1.2): section heads in the serif. The hero commodity name scales to `clamp(1.4rem, 4vw, 2rem)`.
- **Body** (400, 16px, 1.5): everything read as data, with tabular figures (`tnum`) applied globally.
- **Label** (600, 0.75rem, 0.12em, uppercase): kickers, the "KOMODITAS" picker label and the "DATA PER" stamp label.

### Named Rules
**The Tabular Figures Rule.** All numerals use tabular figures. A column of rupiah must align digit for digit; never turn `tnum` off for a figure that sits in a column.

**The Serif Speaks, The Sans Measures Rule.** Serif is for sentences a reader reads: masthead, headline, section titles. Sans is for figures, labels and controls. A number never takes the serif, except inside the lede sentence where it is part of the sentence.

## Layout

A single column with a 1120px maximum and side gutters of 16px on phones, widening to 28px from 720px. Sections are spaced 40px apart, and stacked elements inside them 20px apart.

The page reads top to bottom as a news item:
1. Masthead, with title, lede and the data date.
2. The commodity picker.
3. The hero card: the headline sentence above the price ladder, where producer and retail bars share one scale and the gap is drawn as its own segment.
4. The national chart.
5. The province comparison.
6. The footer, with attribution and downloads.

From 960px the province comparison splits into two columns: the table at `minmax(0, 1fr)` and a detail panel at `minmax(0, 1.05fr)`, with the panel sticky at 16px from the top. Below 960px it is one column, and selecting a province scrolls to its chart, which has a back control.

### Named Rules
**The Shrinkable Track Rule.** Every grid track that holds a table or chart is declared `minmax(0, …)`, never left to the implicit `auto` track. An `auto` track sizes to its content's minimum width. On 2026-12-01 it pushed a 390px phone out to a 480px layout. The test: at 390, 360 and 320px, `scrollWidth` must equal `clientWidth`.

**The Phone Is The Baseline Rule.** The primary reader is on a phone. Every view must work at 390px with no horizontal scrolling, and the province table must stay legible at 320px.

## Elevation & Depth

Flat. There are no shadows anywhere in the system. Depth is tonal: paper is the ground, and sheet is one step lighter for anything raised. Structure comes from rules, not lift:
- the masthead's double rule, a 1px line over a 3px line;
- the footer's 3px double rule;
- a 4px ink rule across the top of the hero card and the province panel, like a column head;
- hairline `rule` borders around tables and charts.

The single inset effect is a 4px ink bar on the left edge of the selected province row, drawn with an inset box-shadow so it occupies no layout space.

### Named Rules
**The Ruled Not Lifted Rule.** Separate things with a rule, never a shadow. If an element needs to stand apart, give it a sheet ground and an ink top rule.

## Shapes

Every corner is square (0px). Buttons, selects, cards, badges, download links and table cells all meet at right angles. The one exception is the focus ring, which takes a 2px radius so its 3px outline reads cleanly against square edges.

The recurring silhouette is the ruled line. Controls are rectangles outlined in ink at 1px, and the commodity select at 2px because it is the page's primary control. The inverted-row treatment is the system's one texture: a 135° repeating hatch, a 1px line every 8px in the caution rule at 22% opacity.

## Components

### Buttons
Square and ruled. They read as parts of a printed page.
- **Shape:** square corners (0px), 1px ink border.
- **Default:** sheet background, ink text, 0.875rem, `8px 14px` padding, at least 40px tall.
- **Hover:** background shifts to selection.
- **Pressed / toggled** (`aria-pressed="true"`): inverts to an ink fill with paper text. The theme switch and the time-range segmented control both use this.
- **Ghost:** the same button with a rule border instead of ink, for secondary actions.
- **Focus:** 3px focus-blue outline, 2px offset.

### Segmented control
- **Style:** a row of square buttons sharing one 1px ink border, divided by 1px ink rules. The pressed segment inverts to ink. It is used for the chart time range, and range options appear only when the data is long enough to need them.

### Commodity picker
- **Style:** a native `<select>`, square, 2px ink border, sheet background, 1.05rem text, at least 46px tall, up to 26rem wide. It goes full width on phones under 480px.
- **Label:** uppercase tracked label ("KOMODITAS") in graphite.

### Hero card
- **Style:** sheet ground, hairline rule border, 4px ink top rule. Padding is `18px 16px 20px` on phones and `24px 28px 28px` from 720px.
- **Content:** commodity name (Title), an "as of" line in graphite, the headline sentence, then the price ladder and a row of secondary facts separated by a hairline.

### Price ladder (signature)
The system's defining component: what a farmer gets and what a shopper pays, on one scale.
- **Producer bar:** a 28px teal bar.
- **Retail bar:** the same teal length as the producer bar, plus a rust segment for the difference. The gap is drawn as its own measured segment.
- **Inverted case:** when retail falls below producer, the difference segment is the caution-rule hatch instead of rust.
- **Labels:** tier name left, rupiah figure right, bold at 1.15rem.

### Chart
- **Library:** uPlot (MIT), vendored locally.
- **Height:** 340px, or 250px when the chart is narrower than 520px.
- **Series:**
  - retail and producer at 2.5px stroke;
  - modern market dashed at 1.5px;
  - wholesale dotted at 1.5px.
- **Markers:** a point marks every market day that has data, 6px with a sheet fill. When a series has more than 120 points, markers shrink to 3px and are solid.
- **Gaps:** lines break across any calendar gap longer than 5 days (`GAP_DAYS`), and `spanGaps` is off.
- **Readout:** a legend above the plot shows the hovered date, every value and the retail-to-producer ratio. Across a gap it reads "Jeda data" and shows dashes.
- **Text alternative:** every chart has a "Tampilkan sebagai tabel" disclosure with the same data as a table.

### Province table
- **Style:** a full-width table on sheet with hairline row rules and a 2px ink rule under the header. Header cells are full-size sort buttons, at least 48px tall, exposing `aria-sort`, with ▲/▼ indicators.
- **Rows:**
  - hover takes the selection tint;
  - the selected row adds the 4px ink left bar and an underlined name;
  - the ratio shows bold, with the percentage premium in small graphite underneath.
- **Change column:** widening is bold with ▲, narrowing is bold with ▼, no history is a dash, and a change that rounds to zero is a neutral "0,00".
- **Narrow screens (≤480px):** cell padding tightens to 6px and the badge is allowed to wrap.

### Unrepresentative marker (signature)
- **Badge:** "TIDAK REPRESENTATIF", uppercase 0.75rem bold, caution ink on caution wash, with a 1px **dashed** caution-rule border. The dashed border is what marks it as a caveat rather than a highlight.
- **Row:** the 22% hatch across the row. The ratio turns italic and graphite, so it reads as reported rather than asserted.
- **Explanation:** a caution-wash note above the table says, in plain Indonesian, why such rows exist: producer prices are surveyed only where a commodity is produced.

### Status surfaces
- **Sample banner:** a full-bleed caution-wash strip, centred, shown only under `?data=sample`.
- **Stale stamp:** under the data date, a caution chip reading "Berumur N hari" when the data is more than 5 days old (`STALE_AFTER_DAYS`).
- **Load failure:** a caution alert with a 2px caution-rule border, a bold title ("Data tidak dapat dimuat."), the reason, and a "Coba lagi" button. The chart and table are withheld, never replaced with stale data.

### Download links
- **Style:** square ruled tiles, 1px ink border, sheet ground, at least 44px tall. On hover they invert to ink with paper text.

### Motion
One orchestrated entrance, then the page stays still. Sections rise 8px and fade in over 0.5s with a 70ms stagger, and the price-ladder bars grow from the left over 0.7s, both on `cubic-bezier(0.2, 0.7, 0.2, 1)`. Nothing else animates. Under `prefers-reduced-motion` there is no motion at all.

## Do's and Don'ts

### Do:
- **Do** state the figure in a sentence before showing the chart that proves it.
- **Do** keep every corner square (0px) and draw borders in ink.
- **Do** use retail rust and producer teal only for retail and producer data.
- **Do** use tabular figures for every number in a column.
- **Do** declare grid tracks holding tables or charts as `minmax(0, …)`, and check at 390, 360 and 320px that `scrollWidth` equals `clientWidth`.
- **Do** break chart lines across gaps longer than 5 days, and show a point for every day that has data.
- **Do** mark an unrepresentative row with the dashed-border badge and the hatch, and explain it in plain language.
- **Do** give every chart a table alternative.
- **Do** keep both themes in the one cool green family.

### Don't:
- **Don't** use a warm cream, beige or parchment background in either theme.
- **Don't** add shadows. Separate with rules and tonal sheets.
- **Don't** introduce a third accent colour for emphasis.
- **Don't** use the caution colours for decoration or general highlighting.
- **Don't** connect a chart line across a missing day, or draw a missing value as zero.
- **Don't** drop or hide an inverted row to make the view cleaner.
- **Don't** fall back to sample or cached data when live data fails to load.
- **Don't** load a web font, an analytics script, or any other third-party resource.
- **Don't** animate anything after the entrance.
