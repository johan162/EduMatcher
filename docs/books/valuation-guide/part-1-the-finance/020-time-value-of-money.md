# Money has a time value

The whole of valuation rests on one idea: **a sum of money today is worth
more than the same sum in the future.** There are three reasons.

1. **Opportunity.** Money you have today can be invested and grow. If you wait
   a year for it, you lose a year of growth.
2. **Inflation.** Prices rise, so the same amount buys less later.
3. **Risk.** A promise of future money may not be kept. The further away and
   the less certain the payment, the less it is worth today.

The rest of this section turns these three reasons into arithmetic.

## Interest and compounding

If you deposit 1,000 at an interest rate of 5% a year, after one year you have
$1{,}000 \times 1.05 = 1{,}050$. In the second year you earn interest on the
interest as well, $1{,}050 \times 1.05 = 1{,}102.50$, and after three years
$1{,}157.63$. This is **compounding**. In general, an amount $PV$ invested at a
rate $r$ for $n$ years grows to a **future value**

$$
FV = PV \times (1 + r)^n
$$

Compounding is slow at first and powerful later. A handy approximation, the
*rule of 72*: money doubles in about $72 / (\text{rate in \%})$ years. At 8% it
doubles in about 9 years.

## Present value and discounting

Turn the question around: **what is a payment in the future worth today?** If
1,000 arrives in three years and you could earn 5% a year meanwhile, it is
worth the amount that would grow to 1,000 in three years:

$$
PV = \frac{FV}{(1 + r)^n} = \frac{1{,}000}{1.05^3} = 863.84
$$

This is **discounting**, and $r$ is the **discount rate**. The factor
$1/(1+r)^n$ is the **discount factor**: the value today of 1 received in year
$n$. Two things make a future payment worth less today: a higher rate, and a
longer wait.

| Discount factor | Year 1 | Year 5 | Year 10 | Year 20 | Year 30 |
|---|---:|---:|---:|---:|---:|
| at 4% | 0.962 | 0.822 | 0.676 | 0.456 | 0.308 |
| at 10% | 0.909 | 0.621 | 0.386 | 0.149 | 0.057 |
| at 20% | 0.833 | 0.402 | 0.162 | 0.026 | 0.004 |

Read the table as prices: at a 10% discount rate, 1 promised in ten years is
worth 0.386 today; at 20% it is worth 0.162. The same promise of 1,000 in
three years is worth 863.84 at 5% but only 657.52 at 15%. **The discount rate
is the single most powerful number in a valuation**, because it acts on every
future cash flow at once, and hardest on the distant ones.

## The risk-free rate

Which rate should you discount at? Start with the return you can get with
**no risk** at all: lending to a government that can always repay in its own
currency. The yield on a long-dated government bond (for a Swedish company the
10-year Swedish government bond, for a US company the 10-year US Treasury) is
used as the **risk-free rate**, $r_f$. It pays for time and expected
inflation, but not for risk. `pm-valuation` defaults to 3.0% in the Swedish
framework (about the Swedish 10-year yield in August 2026) and 4.25% in the
US one. Check today's value before you rely on it.

## Risk and the required return

Nobody buys shares in a loss-making technology company to earn the risk-free
rate. Investors demand a **risk premium** on top: the riskier the investment,
the higher the return they require, and so the higher the rate at which they
discount its future cash flows. The **required return** is the discount rate.

The standard way to set it for shares is the **capital asset pricing model**
(CAPM):

$$
r_e = r_f + \beta \times ERP
$$

- The **equity risk premium** (ERP) is the extra return investors expect from
  the stock market as a whole over the risk-free rate, usually estimated at
  4–6% a year. `pm-valuation` defaults to 5.6% in the Swedish framework (the
  median in PwC's 2026 survey of Swedish practitioners) and 5% in the US one.
- **Beta** ($\beta$) measures how strongly a stock moves with the market. A
  beta of 1 moves with the market; 1.5 moves 50% more, up and down. Young
  technology companies have high betas.

For a Swedish company with a beta of 1.5:
$r_e = 3.0\% + 1.5 \times 5.6\% = 11.4\%$. Practitioners add further premia
that CAPM leaves out, for small size and for the risk that a young company
fails to deliver its plan. In the Tornfalk case the first five years are
discounted at 15.9%: 11.4% plus a 1.5% size premium plus a 3% execution
premium. From year 6, when the company is expected to be established, the rate
falls to 9.66% ($3.0\% + 1.1 \times 5.6\% + 0.5\%$).

When a company also borrows, the lenders require a return too (the interest
rate, reduced by the tax it saves). The average of the two required returns,
weighted by how much of the company is financed each way, is the **weighted
average cost of capital** (WACC). Most young companies have little debt, so
their WACC is close to the cost of equity.

!!! tip "Risk lowers value"
    Higher risk means a higher discount rate, and a higher discount rate means
    a lower value today for the same expected cash flows. This is why the
    market pays less for a promise from a start-up than for the same promise
    from a government.

## Streams of cash: NPV, perpetuities and growth

A company does not pay one amount once; it produces a **stream** of cash
flows. Its value today is the sum of the present values of every flow. For
an investment, subtracting what it costs today gives the **net present
value** (NPV).

**Example.** A machine costs 1,000 today and earns 400 a year for three years.
At a 10% discount rate:

| Year | Cash flow | Discount factor | Present value |
|---:|---:|---:|---:|
| 1 | 400 | 0.9091 | 363.64 |
| 2 | 400 | 0.8264 | 330.58 |
| 3 | 400 | 0.7513 | 300.53 |
| | | **Total** | **994.74** |

The machine earns 1,200 in total but is worth only 994.74 today, so its NPV is
$994.74 - 1{,}000 = -5.26$: at a 10% required return it is not quite worth
buying.

Companies are expected to last indefinitely. A cash flow $C$ that continues
for ever (a **perpetuity**) is worth $C / r$; one that starts at $C$ next year
and then grows at a constant rate $g$ for ever (a **growing perpetuity**) is
worth

$$
PV = \frac{C}{r - g}
$$

At $r = 10\%$, a perpetual 100 a year is worth 1,000. If it grows at 2.5% a
year it is worth $100 / (0.10 - 0.025) = 1{,}333$; at 5% growth, 2,000; at 8%,
5,000. Two lessons follow. First, value is extremely sensitive to long-run
growth when $g$ is close to $r$. Second, $g$ must stay below $r$, and in
practice at or below the long-run growth of the economy (2–3%), or the formula
claims the company will one day be larger than the world.
