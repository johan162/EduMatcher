# Getting Started with `pm-valuation`

## Using pm-valuation

[Listing a New Symbol](../../operator-market/part-1-open-the-market/010-new-symbols.md) starts from an agreed offer price.
`pm-valuation` is where that price comes from. It interviews you about a
fictive company, values it with the methods of Part I, and simulates the IPO
that sells its shares:

```mermaid
flowchart LR
    A[Interview\n12 pages] --> B[Forecast\ncustomers, costs, cash]
    B --> C[Two-stage DCF\n+ comparables]
    C --> D[Fair value\nper share]
    D --> E[Price range\nand book-building]
    E --> F{Verdict}
    F -- PROCEED --> G[pm-new-symbol\ncommand]
    F -- POSTPONE --> H[Why not]
    G --> I[Opening auction\non EduMatcher]
```

The tool is a teaching model, not a pricing engine. Every rate, multiple and
sector preset is an assumption, and the demand and first-day-pop formulas are
calibrated heuristics that show direction and causes. The real first-day price
is found by the opening auction once the symbol is listed, which is the point
of the exercise: the students' own orders decide whether their price was
right. The formulas, presets and worked example are in the design document,
`docs-design/EduMatcher-valuation.md`.

## Quick start

Start from a classroom case, change what you like, and press F5:

```bash
pm-valuation --case tornfalk
```

Or print the report without the interview:

```bash
pm-valuation --case tornfalk --no-tui --mode deterministic
```

```text
Tornfalk Security AB (TORN) — IPO valuation  PROCEED

1. Verdict
  PROCEED

   Fair value per share           117.45
   Price range              94.50–105.00
   Offer price                    105.00
   Market capitalisation      16,600.0 m
   Primary raise               4,000.0 m
   Coverage                       11.92×
   Expected first-day pop          29.8%
...
17. Next step
  pm-new-symbol --symbol TORN --ipo-price 105.00 --outstanding-shares 158095238 --tick-decimals 2
```

Without `--load` or `--case`, the interview starts empty: every answer has an
automatic value, so pressing F5 straight away values an average Swedish B2B
software company, in SEK.

## Sweden or the United States

The market, page 1's last question, decides the IPO framework and every
country-specific default. Sweden (`se`) is the default; `--market us` on the
command line selects the United States and overrides the scenario file.

| | `se` | `us` |
|---|---|---|
| Currency | SEK | USD |
| Offering document and report section 2 | Prospectus, approved by Finansinspektionen; **Prospectus cover** with the ICB industry code | Form S-1, filed with the SEC; **S-1 cover** with SIC code, EGC and SRC status |
| Default company name, incorporation, lead bank | Newco AB, Sweden, Fiktiva Banken AB | Newco Inc., Delaware, Fictive & Co. |
| Risk-free rate, equity risk premium | 3.0%, 5.6% | 4.25%, 5% |
| Tax rate, inflation, long-run growth | 20.6%, 2%, 2% | 25%, 2.5%, 2.5% |
| Bank fee (gross spread) | 3% | 7% |
| Maximum price above the range | 0%: the top of the range is the maximum price | 20% |
| Typical share price at the IPO | About 100 SEK | About 20 dollars |

Money defaults, such as a sector's cost per employee or the index rulebook's
minimum size, are converted into the market's currency at a fixed 10 SEK per
dollar. Swedish salaries are set lower than American ones, and revenue per
employee is scaled with them, so staff costs keep the same share of revenue in
both markets.

The market is saved in the scenario file, and **the file's amounts are in
that market's currency**. `--market us` on a Swedish case therefore reads
1.4bn of revenue as 1.4 billion dollars, not kronor, and values a company ten
times larger. To compare the frameworks fairly, convert the amounts too.

Swedish and English count large numbers differently. A Swedish *miljard* is
a thousand million, the English **billion**; a Swedish *biljon* is a million
million. `pm-valuation` accepts both spellings for amounts (see
[Typing values](080-the-interview.md#typing-values)). Field values are shown in the market's
words: `400mdr` and `900mkr` in Sweden, `40bn` and `90m` in the United States,
in the interview, in scenario files and in the report's list of
assumptions. The report's own tables are in millions, `m`, which read the same
in both languages.

## Sector presets

The sector preset on page 1 is the most important single choice in the
interview: it fills in most of the other answers with values that fit
together for one kind of business. There are 18, grouped by industry the way
Nasdaq Stockholm classifies listed companies. Nasdaq's Nordic exchanges have
used FTSE Russell's **Industry Classification Benchmark** (ICB) since 2011:
11 industries, divided into about 170 subsectors, each with an eight-digit
code. The US SEC files companies under four-digit **SIC codes** (Standard
Industrial Classification). A preset carries both, and the cover of the
report shows the one its market uses: *ICB 10101015 Software* on a Swedish
prospectus, *SIC 7372* on an S-1.

| Preset | ICB subsector | A customer is | Comparables multiple | Year-10 margin | What sets it apart |
|---|---|---|---:|---:|---|
| **Technology** | | | | | |
| `b2b_saas` | 10101015 Software | business account | 10× | 20%–35% | Fast growth, few customers leave, high gross margin; losses now, wide margins later |
| `consumer_subscription` | 10101020 Consumer Digital Services | paying subscriber | 5× | 15%–30% | Millions of small customers, a third of them leave each year |
| `online_marketplace` | 10101020 Consumer Digital Services | active buyer | 6× | 15%–30% | Keeps a fee on each sale; heavy marketing to win buyers |
| `deep_tech_hardware` | 10102010 Semiconductors | enterprise account | 3× | 12%–25% | Hardware plus service; high capex, cash tied up in stock |
| `consulting` | 10101010 Computer Services | client account | 1.6× | 8%–16% | Staff are nearly all the cost, so margins barely widen with size; little capex |
| **Telecommunications** | | | | | |
| `telecom_operator` | 15102015 Telecommunications Services | subscriber | 2.6× | 15%–28% | Heavy network capex and fixed costs; stable subscribers; low beta |
| **Health Care** | | | | | |
| `medtech` | 20102010 Medical Equipment | hospital or clinic account | 3.9× | 18%–30% | High gross margin and heavy R&D; approval risk raises the execution premium |
| `healthcare_services` | 20101010 Health Care Facilities | care contract or clinic | 1.2× | 6%–12% | Staff-heavy and stable; paid by regions, insurers or patients; low beta |
| **Consumer Discretionary** | | | | | |
| `retail_stores` | 40401030 Specialty Retailers | store | 0.6× | 4%–10% | Growth by opening stores; goods bought in and rent eat most of revenue; stock ties up cash |
| `ecommerce_retail` | 40401010 Diversified Retailers | active buyer | 0.4× | 3%–8% | Thin margins on goods bought in; 40% of buyers stop each year |
| `video_games` | 40203040 Electronic Entertainment | paying player | 4× | 15%–30% | Hit-driven: more than half of paying players leave each year; high execution premium |
| `media_publishing` | 40301030 Publishing | subscriber or reader | 1.4× | 8%–15% | A slowly shrinking market; print, distribution and royalty costs |
| **Consumer Staples** | | | | | |
| `consumer_brands` | 45102020 Food Products | retail or distribution account | 1.6× | 8%–15% | Ingredients and production are half of revenue; brand marketing; low beta |
| **Industrials** | | | | | |
| `fintech_payments` | 50205015 Transaction Processing Services | merchant | 7× | 15%–30% | Grows with merchants' sales; card-network fees; cash tied up in settlement |
| `industrial_machinery` | 50204000 Machinery: Industrial | industrial customer | 1.2× | 8%–16% | Materials are the largest cost; factories need capex; stock and invoices tie up cash |
| `construction_services` | 50101015 Engineering and Contracting Services | project client | 0.8× | 4%–9% | Low margins on large projects; subcontractors and materials |
| `logistics_transport` | 50206060 Transportation Services | shipper account | 0.8× | 5%–12% | Vehicles and warehouses need capex; fuel and hired haulage; low margins |
| **Utilities** | | | | | |
| `renewable_energy` | 65101010 Alternative Electricity | power-purchase contract | 6× | 30%–50% | Capital-heavy: parks are built up front (capex 35% of revenue) and depreciated over 25 years |

The comparables multiple is the enterprise value investors pay per unit of
next year's revenue, and the year-10 margin is the range of EBIT margins the
model considers plausible for the sector (warning V008 outside it). Software
is valued at many times its revenue because most of each extra sale is profit;
a construction company earns a few percent on each sale and is valued at less
than its revenue. Every preset's default company is tuned to be coherent in
both markets, but the values are illustrative, not researched benchmarks.

**Choosing a preset.** Pick the business model that is closest, not the
product: a company selling software to hospitals is `b2b_saas`, not `medtech`.
Then change the answers that do not fit; the preset only supplies starting
values. Look at what "a customer is" for the preset: for `retail_stores` the
model counts stores, so "customers" grow as the chain opens shops and "churn"
means closing them.

**Companies without a preset.** Some businesses are valued in other ways, and
the model would teach them wrongly:

- **Banks and insurers** borrow and lend as their business, so the cash flow
  to the whole firm means little. They are valued on their equity and its
  return, for example price to book value.
- **Property companies** are valued on the market value of their buildings
  less their debt, the *net asset value*.
- **Pre-revenue biotech** has no customers yet. Its drugs in development are
  valued one by one, weighted by the chance each passes its trials
  (*risk-adjusted NPV*).
- **Mining and oil exploration** companies are valued on the resources in the
  ground and the cost of extracting them.
