# The DCF, Comparables and Uncertainty

## The discounted cash flow, step by step

A DCF applies the time value of money to the forecast. Here it is on a small
company, with round numbers, before looking at what `pm-valuation` adds.

**Step 1 — Forecast the free cash flows.** Five years: −20, −5, 10, 25, 35
(millions). The early losses are typical of a growing company.

**Step 2 — Choose the discount rate.** 12%.

**Step 3 — Discount each year.**

| Year | FCFF | Discount factor at 12% | Present value |
|---:|---:|---:|---:|
| 1 | −20 | 0.8929 | −17.86 |
| 2 | −5 | 0.7972 | −3.99 |
| 3 | 10 | 0.7118 | 7.12 |
| 4 | 25 | 0.6355 | 15.89 |
| 5 | 35 | 0.5674 | 19.86 |
| | | **Sum, years 1–5** | **21.02** |

**Step 4 — Add a terminal value.** The company does not stop after year 5.
Assume its cash flow grows at 3% a year for ever from then on. With the growing
perpetuity formula, the value at the end of year 5 of all later years is the
**terminal value**:

$$
TV_5 = \frac{FCFF_6}{r - g} = \frac{35 \times 1.03}{0.12 - 0.03} = 400.56
$$

It is worth $400.56 \times 0.5674 = 227.29$ today.

**Step 5 — Enterprise value.** $21.02 + 227.29 = 248.31$ million.

**Step 6 — Bridge to value per share.** With 50 m cash, 20 m debt and 10 m
shares: $(248.31 + 50 - 20) / 10 = 27.83$ per share.

!!! warning "Most of the value is in the far future"
    In this example **91.5%** of the enterprise value is the terminal value:
    the years after the forecast ends. That is normal for a growth company, and
    it is the DCF's great weakness. Change the discount rate by one point and
    the value per share moves from 27.83 to 31.99 (at 11%) or 24.53 (at 13%).
    Change long-run growth by one point and it moves to 25.36 (2%) or 30.92
    (4%). A DCF is only as good as its assumptions, which is why the report
    shows sensitivity grids and why the offer price is not simply the DCF
    value.

### What `pm-valuation` does differently

The model follows the same steps with more care in three places:

- **Two stages.** Years 1–5 are discounted at a higher rate (risky growth)
  than years 6–10 (established business). Each year's discount factor is the
  product of every earlier year's rate, so later years carry the high early
  rate too.
- **Ten years, not five,** so that growth can slow before the terminal value
  takes over.
- **Growth must be paid for.** The simple formula above lets the company grow
  for ever for free. The model's terminal value instead asks how much the
  company must reinvest to grow at $g$, given the return it earns on new
  investment (RONIC).

$$
TV_N = \frac{NOPAT_{N+1} \times \left(1 - \dfrac{g}{RONIC}\right)}{r_2 - g}
$$

NOPAT is operating profit after tax. If new investment earns only the cost of
capital, growth adds no value at all. In the Tornfalk case, the terminal value
is 66.6% of an enterprise value of 10,330.4 m SEK.

## Comparables: what the market pays

The second method asks what investors currently pay for similar listed
companies, expressed as a **multiple**: enterprise value divided by revenue,
by EBITDA, or by profit. Young companies without profits are compared on
**EV / revenue**, usually next year's revenue.

In the Tornfalk case, listed business-software companies trade at 10 times
next year's revenue. Tornfalk's next-year revenue of 2,047.5 m SEK therefore
implies an enterprise value of 20,475 m SEK, and 176.62 SEK per share: almost
double the DCF's 92.09. The blend, 70% DCF and 30% comparables, is the
**fair value** of 117.45 SEK per share.

Multiples are quick and they are what investors in the book will look at. But
they import the market's mood wholesale: when a sector is in fashion, every
company in it looks cheap next to its peers.

## Uncertainty: scenarios, sensitivity and Monte Carlo

Every input to the forecast is a guess. A single fair value hides how good or
bad the guess might be. Three tools show the range.

**Scenarios.** Set every driver to a pessimistic value at once (the *bear*
case) and then to an optimistic value (the *bull* case). In the Tornfalk case
fair value ranges from 16.94 (bear) through 117.45 (base) to 307.41 SEK
(bull): a reminder of how much is unknown.

**Sensitivity and the tornado.** Move one driver at a time to its bear and bull
values, keeping everything else at base, and rank the drivers by how far they
move fair value. The ranked bars look like a tornado. The drivers at the top
are the ones worth arguing about; for Tornfalk it is how fast headcount grows
with revenue, then how much of its market it can reach.

**Monte Carlo simulation.** Scenarios move all drivers together to their
extremes, which is unlikely; the tornado moves one at a time, which ignores
combinations. A **Monte Carlo** simulation does neither. It builds thousands of
possible companies, each with every driver drawn at random from its range, and
values each one exactly as the base case. The result is a **distribution** of
fair values:

- The **median** (P50) is the middle company; P5 and P95 bound the central 90%.
- Drivers are **correlated**: in reality good news tends to arrive together
  (strong growth, low churn, a strong market). The model links the draws
  through a common factor with correlation $\rho$ (0.5 by default).
- The most useful single number is the share of simulated companies worth
  **less than the offer price**: the probability that IPO buyers overpay.

In the Tornfalk case (10,000 companies): P5 58.53, median 110.48, P95 174.18
SEK; and in 43.8% of them fair value is below the 105.00 SEK offer price. The
book was twelve times covered, yet for the fundamentals the price is close to
a coin flip.
