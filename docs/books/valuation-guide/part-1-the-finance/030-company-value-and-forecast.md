# Company Value and the Forecast

## What a company is worth

A share is a claim on part of a company's future. So the value of a company
is, in principle, the present value of all the cash it will ever be able to
pay its owners. That principle is simple; applying it to a company that has
never made a profit is where the work lies.

### Three ways to value a company

| Approach | Question it asks | Used for |
|---|---|---|
| **Intrinsic value** (discounted cash flow, DCF) | What are the company's expected future cash flows worth today? | The core of the valuation; forces every assumption into the open |
| **Relative value** (comparables, multiples) | What do investors pay for similar listed companies, per unit of revenue or profit? | A check on the DCF, and what investors in the book will actually compare |
| **Asset value** | What would the company's assets fetch if sold? | Banks, property and failing companies; rarely useful for a software company whose value is its customers and people |

The DCF and the comparables rarely agree. The DCF reflects *your* forecast;
comparables reflect the *market's* current mood about the sector. When the two
differ widely, one of them is telling you something: either your forecast is
too cautious, or the sector is priced for perfection. `pm-valuation` blends
them (70% DCF, 30% comparables by default) and warns when they differ by more
than 50%.

### From profit to cash

An income statement starts with **revenue** and subtracts costs to reach
profit. A simplified one, in the order `pm-valuation` reports it:

| Line | Meaning |
|---|---|
| Revenue | What customers pay |
| − Cost of revenue | Running the service: infrastructure, support, operations staff |
| = **Gross profit** | What is left to pay for everything else; as a share of revenue, the *gross margin* |
| − Research and development (R&D) | Building the product |
| − Sales and marketing (S&M) | Winning customers |
| − General and administrative (G&A) | Finance, legal, management, the cost of being listed |
| − Stock-based compensation | Pay in shares; a real cost, because it dilutes every other owner |
| = **EBITDA** | Earnings before interest, taxes, depreciation and amortisation |
| − Depreciation and amortisation (D&A) | The cost of equipment spread over its useful life |
| = **EBIT** | Earnings before interest and taxes: the operating profit |

**Profit is not cash.** Three adjustments turn operating profit into the cash
the business actually generates:

- **Taxes** are paid on profit. Losses in early years are carried forward
  (a *net operating loss*, NOL) and reduce the tax on later profits.
- **Capital expenditure** (capex) is cash spent on equipment now; the income
  statement only shows it slowly, as depreciation. So add back D&A and
  subtract capex.
- **Working capital** is cash tied up in running the business: customers who
  have not yet paid, minus suppliers not yet paid and customers who paid in
  advance. Growth usually ties up more of it. Subscription companies that bill
  a year in advance are the happy exception: their growth *releases* cash.

The result is the **free cash flow to the firm** (FCFF): the cash available to
everyone who financed the company, before any of it is paid to lenders or
owners.

$$
FCFF = EBIT - \text{taxes} + D\&A - \text{capex} - \Delta\text{working capital}
$$

**Example — Tornfalk, year 5 (SEK m):**
EBIT 1,101.9 − taxes 122.7 + D&A 100.2 − capex 248.1 − change in working
capital (−94.4) = **925.7**. The change in working capital is negative because
Tornfalk's customers pay in advance, so growth adds cash rather than using it.

### Enterprise value and equity value

Think of buying a house with a mortgage. The house is worth 500,000; the
mortgage is 300,000; the owner's share (the equity) is worth 200,000. If the
house also contains a safe with 20,000 in it, the owner's equity is worth
220,000.

A company works the same way. Discounting FCFF gives the value of the
business as a whole, the **enterprise value** (EV), which belongs to lenders
and owners together. To reach the value of the shares, the **equity value**:

$$
\text{Equity value} = EV + \text{cash} - \text{debt}
$$

Dividing by the number of shares gives the **value per share**, the number the
offer price is compared with. In the Tornfalk case: EV 10,330.4 m SEK, plus
900.0 m net cash, minus 180.0 m in offering fees, divided by 120 million
pre-IPO shares, is a DCF value of 92.09 SEK per share.

!!! note "Why the money raised does not change the value per share"
    Selling new shares at a *fair* price brings in exactly as much cash as the
    new shares are worth, so existing owners neither gain nor lose, except for
    the fees. The model therefore values the company before the IPO and
    deducts only the costs of raising the money.

## Forecasting a young company

A DCF needs cash flows for years to come. For a mature company, next year
looks like last year plus a little. For a young company growing 50% a year,
you have to build the forecast from its drivers. `pm-valuation` does this from
the bottom up, and so should you when you answer its questions.

### How big can it get? TAM, SAM and the reachable share

```mermaid
flowchart TB
    TAM["TAM — total addressable market\nall spending on this kind of product"]
    SAM["SAM — serviceable addressable market\nthe part this company's product can serve"]
    MAX["Reachable share of SAM\nthe most customers it can realistically win"]
    TAM --> SAM --> MAX
```

- The **total addressable market** (TAM) is everything customers spend on this
  kind of product worldwide: the whole pond.
- The **serviceable addressable market** (SAM) is the part the company's
  product, geography and price can actually serve.
- The **reachable share** (sometimes called the *serviceable obtainable
  market*, SOM) is the part of SAM the company can realistically win against
  competitors. It depends on the market structure: a fragmented, competitive
  market allows a smaller share than one where a few firms dominate.

In the Tornfalk case in year 1: a TAM of 448 mdr (miljarder kronor), of which 25% is serviceable
(112 mdr), of which Tornfalk can reach at most 8%, about 9 mdr of revenue, or
14,222 customers at 630,000 SEK a year each. It has 2,600 today: plenty of
room to grow, but not unlimited room.

### Customers, churn and price

Revenue is built from customers:

- Each year the company **wins** new customers (*gross adds*), faster while it
  is small relative to its reachable market and slower as it approaches that
  ceiling. This S-shaped path is called **logistic** growth.
- It **loses** a share of its customers every year: the **churn** rate.
- Each customer pays the **average revenue per user** (ARPU), which grows with
  price rises and upselling.

Tornfalk, year 1: 2,600 customers at the start, 1,508 won, 208 lost (8%
churn), 3,900 at the end. Revenue is ARPU times the average number of customers
during the year: 2,047.5 m SEK.

**Unit economics** ask whether a customer is worth what it costs to win. The
*lifetime value* (LTV) is the gross profit a customer brings before leaving:
with an ARPU of 60,000, a 75% gross margin and 8% churn, a customer stays on
average $1 / 0.08 = 12.5$ years and is worth $60{,}000 \times 0.75 / 0.08 =
562{,}500$. Compare it with the *customer acquisition cost* (CAC), all sales
and marketing spend divided by customers won. An LTV at least three times the
CAC is a common mark of a healthy subscription business.

### People and costs

Staff are the largest cost of a young technology company. Headcount grows with
revenue, but less than proportionally (the model's *elasticity*, 0.6 by
default: 10% more revenue needs about 6% more people). Revenue per employee
therefore rises as the company grows, and the operating margin with it. This
**operating leverage** is why investors accept years of losses: they are
paying for the margin the company will have once it is large.
