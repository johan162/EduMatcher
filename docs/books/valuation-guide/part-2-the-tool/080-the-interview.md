# The interview

The interview is a full-screen terminal form with twelve pages, laid out like
the other EduMatcher terminal programs (`pm-viewer`, `pm-board`): the
EduMatcher badge, program and version in the top bar, and a rounded box
around each area.

![The Tornfalk interview at Intermediate level, with annual churn selected.](../../../assets/valuation-guide/interview.png)

- **Top bar:** the company, the page and the [level](#levels-how-much-the-interview-asks).
- **Pages:** the pages at the current level; ✎ counts your answers on each.
- **The form**, titled with the page: one field per row, your answer or the
  automatic value beside it. Its bottom border says what F3 adds on this page.
- **Live preview:** fair value, the price range and the verdict, recalculated
  as you type. F4 explains each number with its current value: for example
  that fair value is 70% of the DCF value plus 30% of the comparables value,
  and why the offer price stopped where it did. See
  [The live preview](090-the-live-preview.md#the-live-preview) for every line in full.
- **Field description:** what the field in focus means, or what is wrong with
  its value.

| Page | What it asks |
|---|---|
| 1 Company | Name, ticker, **sector preset**, cover details, **market** (`se` or `us`) |
| 2 Market | Addressable market, its growth, your reachable share |
| 3 Customers & pricing | Last year's revenue, customers, price per customer, churn, growth |
| 4 People | Headcount, cost per employee, how hiring follows revenue |
| 5 Costs | Infrastructure, acquisition cost, R&D, G&A, stock-based pay |
| 6 Capital & tax | Capex, working capital, tax, loss carry-forwards, cash and debt |
| 7 Discount rates | Risk-free rate, equity risk premium, betas and premia per stage |
| 8 Offering | Shares before the IPO, raise, fees, IPO discount, lock-ups |
| 9 Investors & sentiment | Institutional and retail interest, hype, comparable multiple |
| 10 Index | The fictive index rulebook, and what the exchange may relax |
| 11 Management | Last private round, minimum market cap, maximum dilution |
| 12 Simulation | Scenarios, Monte Carlo draws, seed, correlation |

## Levels: how much the interview asks

Not every question matters equally, and a beginner should not face 129 of
them. The interview has four **levels**. Each shows the fields of the levels
before it and adds more; every field it does not show keeps its automatic
value, so the valuation is always complete.

| Level | Fields | What it adds |
|---|---:|---|
| **Beginner** (the default) | 16 | The essentials: name, sector, market, market size, revenue and growth, cash and debt, the risk-free rate, the raise and IPO discount, investor interest and hype, the last private round |
| **Intermediate** | 43 | Customers, price and churn; headcount; tax; the equity risk premium, betas and terminal growth; share count and fees; the comparable multiple and DCF weight; management's limits |
| **Advanced** | 88 | Costs in detail, capital and working capital, the size and execution premia, lock-ups and cornerstones, the size of the book, the index rulebook, the Monte Carlo settings |
| **Expert** | 129 | Everything: staff splits, WACC and horizon settings, rate overrides, the bear and bull value of every scenario driver |

Start at a level with `--level`, and change it at any time with F3, which
steps Beginner → Intermediate → Advanced → Expert and back. The title bar
shows the level. The bottom border of the form says how many fields the next
level adds on this page, and warns when answers you typed or loaded sit in
fields the current level hides: they are still used. Pages with no fields at
the current level are left out of the page list; at Beginner, pages 4, 5, 10
and 12 are. The [Field reference](120-field-reference.md#field-reference) below explains every
field and gives its level.

## Automatic values and their source

Every question can be skipped. The hint beside a field shows what the model
will use instead, and where it comes from:

| Source | Meaning |
|---|---|
| **you** | Your answer. It always wins |
| **preset** | The sector preset chosen on page 1 |
| **derived** | Computed from other answers, e.g. customers from revenue ÷ price |
| **default** | A fixed default, or the market's, e.g. the Swedish 20.6% tax rate |

F2 opens the review page: every value in one table with its source, which is
also section 3 of the report.

## Typing values

| Field | Accepts | Notes |
|---|---|---|
| Money and counts | `90m`, `1.4bn`, `2.5k`, `1_000`, `60,000` | Swedish suffixes too: `90mkr` (miljoner kronor), `1.4md` or `1.4mdr` (miljarder). In the Swedish market, amounts are shown with `mkr` and `mdr` |
| Percentages | `12`, `12%`, `0.5` | A plain number is **percentage points**: `0.5` is 0.5%, never 50% |
| Ratios | `10`, `10x` | |
| Yes / no | `yes`, `no` | |
| Choices | Enter opens a pick-list | Sector, market structure, interest levels, … |
| Optional fields | `none` | "Not given", e.g. no last private round |

An empty field goes back to its automatic value (Ctrl-D does the same). A
value that cannot be parsed or is out of range turns the field red and the
error replaces the field description. The preview shows the number of
problems instead of a valuation; F5 refuses to calculate and reports the first
problem. Correct the answer or use Ctrl-D to clear it.

![An invalid churn answer prevents the preview and calculation.](../../../assets/valuation-guide/invalid-answer.png)

## Keys

| Key | Action |
|---|---|
| Tab / Shift-Tab, ↓ / ↑ | Next / previous field |
| PgDn / PgUp | Next / previous page |
| Enter | Open a pick-list |
| Ctrl-D | Clear the field back to its automatic value |
| F1 | Glossary: type to filter it, ↑ / ↓ and PgUp / PgDn to scroll |
| F2 | Review every value and its source |
| F3 | Next level: Beginner → Intermediate → Advanced → Expert → Beginner. The form's bottom border says what it adds on this page |
| F4 | Explain the live preview: what each number means and how it was reached, with today's values (↑ / ↓ scroll, Esc closes) |
| F5 | Calculate and open the report |
| F9 | Save the scenario |
| Esc / Ctrl-Q | Quit; asks first if there are unsaved changes |
