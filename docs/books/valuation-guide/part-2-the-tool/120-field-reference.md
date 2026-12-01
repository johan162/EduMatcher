# Field reference

This part explains every field in the interview, page by page, for readers
who are new to finance. Each page opens with what it is about and why it
matters to the valuation, followed by a table of all its fields.

- **Field** is the name shown in the interview.
- **Level** is the first level that shows the field (see
  [Levels](080-the-interview.md#levels-how-much-the-interview-asks)).
- **Default** is the automatic value used when you leave the field empty, and
  where it comes from (see [Automatic values and their source](080-the-interview.md#automatic-values-and-their-source)).
  Values follow the default Swedish market (`se`). Where the American market
  (`us`) differs, its value follows the slash. "Preset" values are shown for
  the default `b2b_saas` sector; the other sectors are in the design document.
- **Explanation** says what the field means, how the model uses it, and what
  happens when you change it.

Money amounts are in the market's currency: SEK for `se`, USD for `us`.
Swedish amounts are written as the interview shows them: `mkr` for millions
of kronor and `mdr` for *miljarder*, thousands of millions. The
sector presets are written in dollars and converted at 10 SEK per dollar;
salaries and revenue per employee are then set 30% lower for Sweden.

## Page 1 — Company

The first page is the **cover of the offering document**: who is going public,
where, and under what name. Almost everything here is for display, as it
would appear on the first page of a prospectus or an S-1. Three fields do
change the valuation: the **sector preset**, which supplies most of the other
defaults; the **market**, which supplies the country's rates, tax, fees and
currency; and **dual-class shares**, which lowers institutional demand. Choose
the market and the sector first, because the other pages fill in from them.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Company name | Beginner | Market: Newco AB / Newco Inc. | The legal name of the company going public, as it will stand on the cover of the prospectus (or the S-1). A Swedish limited company ends in **AB**, *aktiebolag* ("share company"), the counterpart of *Inc.*; a listed one is an **AB (publ)**, a public company that may offer shares to anyone. The name is used in the report's title and headers and in the proposed ticker. It does not affect the value. |
| Proposed ticker | Intermediate | Derived from the name: NEWC | The short symbol the stock will trade under on the exchange, and the name `pm-new-symbol` lists it with. It must be 1–8 characters of A–Z, 0–9, `.` or `_`. The default drops suffixes such as AB or Inc., then takes the first four letters of a one-word name, or three letters of the first word and one of the second. Traders see only this symbol all day, so real companies choose it with care. |
| Sector preset | Beginner | `b2b_saas` | The company's business model. A **preset** is a coherent set of starting values for one kind of business: market size, price per customer, how many customers leave each year, costs, capital needs, risk (beta and the execution premium) and how the stock market values similar companies. There are 18, from software and consulting to retail, heavy industry and power production; Enter opens the list, grouped by industry with a line on each. See [Sector presets](070-getting-started.md#sector-presets) for what each one is and which companies have none. Every value marked "preset" changes when you change the sector, unless you typed it yourself. |
| Industry code | Advanced | Derived from the sector and market: ICB 10101015 Software / SIC 7372 | The official industry classification on the cover of the offering document. In Sweden it is the **ICB** subsector (Industry Classification Benchmark), the classification Nasdaq Stockholm uses: an eight-digit code whose first two digits are the industry (10 is Technology). In the US it is the four-digit **SIC** code (Standard Industrial Classification) the SEC files companies under (7372 is prepackaged software). Display only. |
| Incorporated in | Advanced | Market: Sweden / Delaware | The country (or US state) where the company is registered as a legal person, and whose company law governs it. Swedish IPOs are usually of Swedish ABs; most US companies are incorporated in Delaware for its well-tested company law. Display only. |
| Currency | Advanced | Market: SEK / USD | The currency of every amount you type and every amount in the report. It follows the market. Large numbers can be typed with suffixes: `m` for million, `bn` for billion, and the Swedish `mkr` (miljoner kronor), `md` or `mdr` (miljarder). A billion is a thousand million: a Swedish *miljard*, not a *biljon*. The model's arithmetic does not depend on the currency. |
| Fiscal year end | Advanced | December 31 | The last day of the company's financial year, on which its annual accounts are closed. "Year 0" in the forecast is the last completed financial year; year 1 is the next. Most Swedish and US companies use the calendar year. Display only. |
| Dual-class shares | Intermediate | no | Whether the company has two classes of shares with different voting power, for example A shares with ten votes each and B shares with one, so that founders keep control while selling most of the capital. This is common in Sweden. Institutional investors (pension, insurance and investment funds) see a governance risk, because they cannot outvote the founders, so the model lowers their orders by 5%. Many stock-market indices also refuse such companies unless the exchange agrees (page 10). |
| Lead underwriter | Advanced | Market: Fiktiva Banken AB / Fictive & Co. | The investment bank that leads the IPO, the *bookrunner* or *global coordinator*. It advises on the price, writes the prospectus with the company's lawyers, markets the shares to investors, collects their orders and allocates the shares. Display only. |
| Use of proceeds | Advanced | "General corporate purposes, including working capital, R&D and sales expansion" | What the company will do with the money it raises, a section every prospectus must have. Investors read it to judge whether the money will create value (new products, expansion) or merely replace existing owners' money. Display only. |
| Market | Beginner | `se` | The IPO framework, Swedish (`se`) or American (`us`). It decides the offering document (prospectus approved by Finansinspektionen, or an S-1 filed with the SEC), the currency, the country defaults for interest rates, tax, inflation and bank fees, and whether the deal may be priced above its price range. See [Sweden or the United States](070-getting-started.md#sweden-or-the-united-states). `--market` on the command line overrides it. |

## Page 2 — Market

A company can only grow as large as its market allows. This page describes
that market in three steps, from the whole industry down to what this
company can realistically win. The **total addressable market** (TAM) is
all spending on this kind of product. The **serviceable addressable market**
(SAM) is the part this product can serve. The **maximum share** of the SAM is
the most the company can win against its rivals. Together they set the
ceiling that the company's customer growth slows toward, so they have a large
effect on the value: they decide how big the company can ever get.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Total addressable market | Beginner | Preset: 400 mdr / 40 bn USD | The total yearly spending on this kind of product by every possible customer, worldwide, today. It is the size of the whole industry, not the company's revenue. It can be estimated *top-down*, from industry reports, or *bottom-up*, as the number of possible customers × the yearly price. Start-ups are tempted to quote a huge TAM; it matters only through the SAM and the share below. |
| TAM growth, year 1 | Intermediate | Preset: 12% | How fast the whole market grows next year. The rate then falls in a straight line to the terminal growth rate (page 7, the growth assumed for ever after the forecast) by the last forecast year, because no market can outgrow the economy for ever. A fast-growing market lifts the ceiling on the company's size year by year. |
| SAM share of TAM | Intermediate | Preset: 25% | The share of the total market that this product can actually serve, given its countries, languages, customer segments and price. A product sold only in Europe to mid-sized companies might serve 20–30% of its TAM. With the defaults, the SAM is 25% of 400 mdr = 100 mdr. |
| Market structure | Beginner | competitive | How contested the market is, which sets the largest share of the SAM the company can realistically win: `fragmented` 5% (many small rivals), `competitive` 8%, `oligopoly` 15% (a few large players) or `dominant` 30% (close to a monopoly). With the defaults, the most revenue the company can reach today is 8% of 100 mdr = 8 mdr, against 900 mkr of revenue last year. |
| Maximum share of SAM | Expert | Derived from the market structure: 8% | The same ceiling, typed directly instead of through the market structure. Customer growth follows an **S-curve**: fast while the company is small compared with its ceiling, then slowing as it gets closer, like a new product spreading through a population. It is one of the ten scenario drivers (page 12), and usually one of the inputs with the largest effect on value. |

## Page 3 — Customers & pricing

Revenue is the number of customers × the average revenue per customer. This
page gives the starting point, last year's revenue and customers, and the
three forces that move them: how fast new customers are won, how many are
lost each year, and how the price per customer changes. These inputs drive
the whole operating forecast on the pages that follow. Revenue and customers
are linked: if you give only one of them, the model derives the other from
the price per customer.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Last FY revenue | Beginner | Preset: 900 mkr / 90 m USD | Revenue (sales) in the last completed financial year, *year 0*: the starting point of the forecast. It is the most important fact about a young company, and the one investors check first. If you give customers but not revenue, it is derived as 0.85 × customers × ARPU (see the next field for why 0.85). |
| Customers now | Intermediate | Derived: 1,765 | Paying customers at the end of year 0. What a "customer" is depends on the sector: a business account, a subscriber, a buyer, a shop. The default is revenue ÷ (0.85 × ARPU): 900 mkr ÷ (0.85 × 600,000) ≈ 1,765. The 0.85 allows for growth during the year: customers who joined during the year paid for only part of it, so the year earned less than the year-end customer count × a full year's price. Compared with the ceiling from page 2, the customer count shows how far along its S-curve the company already is. |
| ARPU per year | Intermediate | Preset: 600,000 SEK / 60,000 USD | **Average revenue per user**: what one customer pays per year on average. For business software it is the yearly contract value; for a marketplace it is only the fee the platform keeps (the *take rate*), not the value of what was bought. Revenue = customers × ARPU. A high ARPU with few customers (enterprise software) and a low ARPU with millions of customers (a consumer app) can give the same revenue with very different costs. |
| ARPU growth, year 1 | Advanced | 5% | How much the average customer pays more next year, from price increases and from selling more to existing customers (*upselling*). It fades to general inflation (page 5) by the end of the forecast. Because the market (page 2) is measured in money, a faster-rising price also means the market holds fewer customers. A scenario driver: bear 3%, bull 7%. |
| Annual churn | Intermediate | Preset: 8% | The share of customers lost each year. At 8% the average customer stays 1 ÷ 0.08 = 12.5 years; at 35%, typical for consumer apps, less than three. Churn decides a customer's **lifetime value**, the gross profit it brings before it leaves: ARPU × gross margin ÷ churn (the gross margin is the share of revenue left after the direct cost of serving customers). Halving churn roughly doubles what each customer is worth. Business software often loses 5–15% of customers a year. A scenario driver. |
| Customer growth, year 1 | Beginner | Preset: 50% | Net growth in the number of customers next year: customers won minus customers lost, as a share of today's customers. From year 2, growth slows by itself as the company approaches its ceiling (the S-curve). It is a **scenario driver**: one of the ten inputs the report varies between a pessimistic (*bear*) and an optimistic (*bull*) value, here 30% and 65%, to show how uncertain the valuation is. |

## Page 4 — People

For a young technology company, staff are the largest cost by far, so how
many people it needs as it grows decides most of its future profit. The key
idea is **operating leverage**: if revenue grows faster than the number of
employees, each employee brings in more revenue every year, and the profit
margin widens. This page sets today's headcount, what each employee costs,
and how hiring follows growth.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Headcount | Intermediate | Derived: 643 / 450 | The number of employees today. The default divides last year's revenue by the sector's typical revenue per employee: 900 mkr ÷ 1.4 mkr = 643. A company with many more staff than that for its revenue is investing heavily ahead of growth, or is inefficient. |
| Loaded cost per employee | Intermediate | Preset: 1.05 mkr / 150,000 USD | The full yearly cost of one employee: salary plus social charges and pension (in Sweden, employer contributions of about a third of the salary), benefits, office space and equipment. It is often 1.3–1.5 times the salary itself. Headcount × loaded cost is the staff cost, which the model splits into the four departments below. |
| Wage inflation | Advanced | 3.5% | How much the loaded cost per employee rises each year. It is usually a little above general inflation, because wages also rise with productivity and because technology staff are in demand. |
| Headcount growth | Advanced | `follow_revenue` | How the number of employees grows. `follow_revenue` ties hiring to revenue growth through the elasticity below, never slower than the floor: when revenue grows 50%, staff grow 30% at the default elasticity. `explicit` ignores revenue and moves in a straight line from the year-1 hiring rate to the floor in the last forecast year; use it when you have a hiring plan. |
| Headcount elasticity | Intermediate | 0.6 | In `follow_revenue` mode: the percentage growth in staff for each percentage of revenue growth. At 0.6, revenue up 50% needs 30% more staff. Below 1, revenue per employee rises as the company grows, which is operating leverage; at 1, margins stay where they are; above 1, the company gets less efficient as it grows. Because staff are most of the cost, this input often has the largest single effect on value in the report's **tornado** chart, which ranks inputs by how far changing each one alone moves the value. A scenario driver: bear 0.7, bull 0.5. |
| Headcount growth, year 1 | Advanced | 25% | In `explicit` mode only: the hiring rate next year, as a share of today's staff. |
| Headcount growth floor | Advanced | 4% | The slowest staff growth in any year in `follow_revenue` mode, and the rate reached in the last forecast year in `explicit` mode. Even a mature company keeps hiring a little, to replace leavers and support new products. |
| Staff share: R&D | Expert | Preset: 38% | The share of employees in **research and development**: engineers, designers and product managers who build the product. Their cost is an operating expense. The four shares must add up to 100%. |
| Staff share: sales & marketing | Expert | Preset: 30% | The share of employees who win customers: sales people, marketing, partnerships. Their cost is part of the total cost of acquiring customers, together with the paid acquisition cost on page 5. |
| Staff share: G&A | Expert | Preset: 14% | The share in **general and administrative** work: finance, legal, HR and management. G&A usually shrinks as a share of revenue as the company grows, one more source of operating leverage. |
| Staff share: operations | Expert | Preset: 18% | The share in support and service operations: customer support, onboarding, running the platform. Their cost is part of the **cost of revenue**, the direct cost of delivering the product, so it lowers the gross margin rather than the operating expenses. |

## Page 5 — Costs

Apart from staff, a company spends money on delivering its product, on
winning customers, on development tools and offices, and, once listed, on
being a public company. This page sets those costs. Some are fixed amounts
that rise with inflation, some grow with the number of customers, and some
are a share of revenue. Together with page 4 they turn the revenue forecast
into operating profit: **EBIT**, earnings before interest and taxes.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Infrastructure, fixed | Advanced | Preset: 60 mkr / 6 m USD | Yearly hosting and platform costs that do not depend on the number of customers: the base cost of running the service at all. It rises with inflation. It is part of the cost of revenue. Because it is fixed, it weighs heavily while the company is small and becomes a small share of revenue as it grows. |
| Infrastructure per customer | Advanced | Preset: 40,000 SEK / 4,000 USD | The yearly cost of serving one more customer: computing, storage, support tools, and for hardware the cost of the delivered equipment. It rises with inflation. Compared with the ARPU (600,000 SEK) it shows how much of each customer's payment is left as gross profit. |
| Other cost of revenue | Advanced | Preset: 6% | Other direct costs that grow with revenue, as a share of it: card and payment fees, licences for third-party software built into the product, app-store fees. Revenue minus all costs of revenue is the **gross profit**; as a share of revenue, the gross margin. Software companies often have gross margins of 70–80%. |
| Paid acquisition cost per customer | Intermediate | Derived from the preset: 300,000 SEK / 30,000 USD | The marketing money spent to win one new customer: advertising, campaigns, events, referral fees. Sales staff are counted in headcount, not here. The default is the sector's multiple of the ARPU (0.5 × 600,000 for `b2b_saas`). A customer is worth winning only if its lifetime value (page 3) is several times what it cost to win; a common rule of thumb is at least 3 times. A scenario driver: bear 390,000, bull 240,000. |
| Acquisition cost growth | Advanced | 3% | How fast the cost of winning a customer rises each year. The easiest customers are won first; later ones need more persuasion, and rivals bid up advertising prices. This is one reason growth becomes more expensive as a company matures. |
| R&D, non-staff | Advanced | 4% | Development spending other than salaries, as a share of revenue: developer tools, software licences, test equipment, cloud capacity for development. |
| G&A, non-staff | Advanced | 3% | Administrative spending other than salaries, as a share of revenue: rent, insurance, accountants and lawyers. |
| Public-company cost | Advanced | 30 mkr / 3 m USD | What it costs each year to be listed: the audit, insurance for directors, investor relations, exchange fees, quarterly reports and compliance with market rules. A private company does not pay these, so they are a real cost of going public. They grow with inflation and are part of G&A. |
| Stock-based compensation | Intermediate | 12% | Shares and share options given to employees as pay, as a share of staff cost. An **option** is the right to buy a share later at a fixed price, which is valuable if the share price rises. No cash is paid, but it is a real cost: new shares **dilute** the existing owners, who then own a smaller slice of the company. The model counts it as an expense, like salaries, and does not add it back. |
| General inflation | Advanced | Market: 2% / 2.5% | The general rise in prices each year. Fixed costs rise with it, and ARPU growth fades to it by the end of the forecast. The Riksbank (Sweden's central bank) and the US Federal Reserve both aim for inflation of about 2% a year. |

## Page 6 — Capital & tax

Profit is not the same as cash. A company must also buy equipment, fund the
money tied up in running its business, and pay tax, and the valuation is
built on the cash that is left, the **free cash flow**. This page sets those
items, and the cash and debt the company has today, which are added to or
subtracted from the value of the business to find the value of its shares.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Capex | Advanced | Preset: 3% | **Capital expenditure**: cash spent on long-lived equipment such as servers, hardware and office fit-outs, as a share of revenue. The income statement spreads this cost over the equipment's life as depreciation, but the cash leaves the company at once, so capex lowers free cash flow in the year it is spent. Hardware companies need much more capex than software companies. |
| Useful life | Advanced | Preset: 4 years | The number of years over which capex is depreciated, in equal amounts (*straight line*): equipment bought for 4 m with a four-year life costs 1 m a year in the income statement. The preset's life fits its assets: 4 years for servers and computers, 10 for factory machinery, 25 for wind turbines. Depreciation is not a payment; it spreads cash already spent. A longer life raises reported profit in the early years but does not change the cash, so it hardly changes the value. |
| Opening PP&E | Advanced | Derived: 54 mkr / 5.4 m USD | **Property, plant and equipment**: the book value of the company's equipment today, what it cost less the depreciation so far. Each year capex adds to it and depreciation (PP&E ÷ useful life) reduces it. The default is the level the equipment settles at: capex × useful life ÷ 2 = 3% × 900 mkr × 4 ÷ 2 = 54 mkr. |
| Net working capital | Advanced | Preset: −5% | The money tied up in day-to-day business, as a share of revenue: what customers owe plus inventory, minus what the company owes suppliers and what customers have paid in advance. When it is positive, as for a hardware maker with stock and slow-paying customers, growth absorbs cash. When it is negative, as for software paid a year in advance, growth releases cash, because customers pay before the company delivers. |
| Tax rate | Intermediate | Market: 20.6% / 25% | Corporate income tax on operating profit (EBIT). Sweden's rate is 20.6%; the US rate of about 25% combines federal and state taxes. A young company pays no tax while it makes losses, and its losses then shelter its first profits (next field). After the forecast the company pays the full rate, which matters most for the terminal value. |
| Tax losses carried forward | Intermediate | 0 | Losses from past years that can be set against future profits, so that no tax is paid until they are used up. Young companies often have large ones, and ignoring them undervalues the company. The forecast's own early losses are added to this amount automatically. |
| Cash | Beginner | 0 | Cash in the bank before the IPO. The discounted cash flow values the business itself, its **enterprise value**. Cash is not needed to run the business, so it is added on top to reach the value of the shares: equity value = enterprise value + cash − debt. The money raised in the IPO is handled separately (page 8). |
| Debt | Beginner | 0 | Loans and bonds before the IPO. Lenders are paid before shareholders, so debt is subtracted from the enterprise value to reach the value of the shares. Like a house bought with a mortgage: the house is the enterprise value, the owner's share of it is the equity value. |

## Page 7 — Discount rates

Money received in the future is worth less than money today, both because
today's money could earn interest and because the future is uncertain. The
**discount rate** is the yearly return investors require, and it turns each
future cash flow into today's money: a cash flow in year *t* is divided by
(1 + rate)^*t*. This page builds that rate from its parts. It starts from the
**risk-free rate**, what a government bond pays. It adds a premium for the risk
of shares, scaled by the company's **beta**, and premia for its small size and
for the risk that its plan fails. The model uses two rates: a higher one for
the risky first five years (stage 1) and a lower one once the company has
become established (stage 2). With the Swedish defaults, stage 1 is
3.0 + 1.5 × 5.6 + 1.5 + 3.0 = 15.9% and stage 2 is 3.0 + 1.1 × 5.6 + 0.5 =
9.66%. See [Risk and the required return](../part-1-the-finance/020-time-value-of-money.md#risk-and-the-required-return) for
the ideas behind them.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Risk-free rate | Beginner | Market: 3.0% / 4.25% | The return on an investment with no risk of loss, measured by the yield on a long-dated government bond: the Swedish or US 10-year bond. Every discount rate starts here, so a higher risk-free rate lowers every value. The default is a recent round figure, not a quote: check today's yield and type it in. |
| Equity risk premium | Intermediate | Market: 5.6% / 5.0% | The extra yearly return investors demand for owning shares in general rather than government bonds, because shares can fall and bonds (held to the end) cannot. It cannot be observed directly; surveys of professionals put it at about 5–6% (5.6% for Sweden in PwC's 2026 study). It is multiplied by the beta, so it matters most for high-beta companies. |
| Beta, years 1-5 | Intermediate | Preset: 1.5 | **Beta** measures how strongly a stock moves with the stock market as a whole: at 1 it moves with the market, at 1.5 it rises and falls 50% more. Investors cannot avoid this kind of risk by owning many shares, so they demand to be paid for it: cost of equity = risk-free rate + beta × equity risk premium, the **capital asset pricing model** (CAPM). Young growth companies have high betas. This is the beta for stage 1. |
| Beta, year 6 on | Intermediate | Preset: 1.1 | The beta once the company is established. Mature companies behave more like the market as a whole, so their beta drifts toward 1. It also applies to the terminal value, the value of every year after the forecast, so small changes here move the value a lot. A scenario driver: bear 1.4, bull 0.9. |
| Size premium, years 1-5 | Advanced | 1.5% | Extra yearly return investors demand from small companies, on top of the CAPM. Small companies fail more often, and their shares are harder to sell quickly without moving the price, so investors want to be paid more for holding them. 1–3% is a common range. Added to the stage-1 rate. |
| Size premium, year 6 on | Advanced | 0.5% | The size premium from year 6 onwards. By then the company is larger and its shares easier to trade, so the premium is smaller. It is part of the stage-2 rate, which also discounts the terminal value, so small changes here move value noticeably. |
| Execution premium | Advanced | Preset: 3.0% | Extra yearly return in stage 1 only, for the risk that the plan simply does not happen: products are late, customers do not come, key people leave. It is the main reason the first five years have their own, higher rate. Once the company is established, it falls away. The preset sets it: 2% for established businesses such as construction or retail, 5% for medical devices awaiting approval, 6% for a game studio living on hits. A scenario driver: bear + 3 points, bull − 2 points (6% and 1% at 3%). |
| Target debt ratio D/V | Expert | 0% | The share of the company's capital (debt plus equity, *D* + *E* = *V*) that it plans to finance with debt. With debt, the discount rate becomes a **weighted average cost of capital** (WACC): the cost of equity and the after-tax cost of debt, weighted by their shares. Debt is cheaper than equity, so some debt lowers the rate. Most growth companies have none. |
| Cost of debt | Expert | Derived: risk-free + 3% = 6.0% / 7.25% | The interest rate the company pays on its debt, before tax. Interest is deducted before tax is charged, so the model uses it after tax: cost × (1 − tax rate). Used only when the target debt ratio is above 0. |
| Stage-1 years | Expert | 5 | How many years are discounted at the higher stage-1 rate; the following years use the stage-2 rate. Each year's discount factor multiplies all the earlier years' rates together, so later years still carry the stage-1 discount of the early years. |
| Forecast horizon | Expert | 10 | How many years are forecast one by one before the terminal value takes over. It should be long enough for growth to settle close to the terminal growth rate; the model warns if revenue is still growing much faster than that in the last year. |
| Terminal growth | Intermediate | Market: 2% / 2.5% | The yearly growth of the cash flows for ever after the forecast. The **terminal value** is the value, at the end of the forecast, of all those later years, and for a young company it is often more than half of the total value. Terminal growth must stay well below the stage-2 rate, and at or below the growth of the whole economy: no company can outgrow the economy for ever. A scenario driver: bear 1.5%, bull 2.5% (2% / 3% for `us`). |
| RONIC spread | Expert | 2% | **RONIC** is the return on new invested capital: the yearly profit on money the company reinvests to keep growing after the forecast. The spread is how far it is above the stage-2 rate. Growth needs reinvestment; if new money earns only what investors require (a spread of 0), growth adds no value at all. A larger spread means growth needs less reinvestment, which raises the terminal value. |
| Override rate, years 1-5 | Expert | none (built up) | Type the stage-1 discount rate directly instead of building it up from the fields above. Useful to test a rate you have from elsewhere, for example from a bank's research report. The build-up is then shown as not used. |
| Override rate, year 6 on | Expert | none (built up) | Type the stage-2 discount rate directly. The terminal value is also discounted at this rate, so it must be well above the terminal growth rate; otherwise the terminal value explodes, and the model reports that it cannot value the company. |
| Mid-year convention | Expert | no | Discount each year's cash flow as if it arrived in the middle of the year rather than at its end, because cash comes in all year round. It raises the value by about half a year of discounting. Off by default, so that the report's tables can be checked by hand. |

## Page 8 — Offering

The offering is the sale itself: how many shares exist before the IPO, how
much new money the company raises, what the banks and advisers are paid, and
how far below fair value the shares are offered. It also sets the lock-ups
that keep existing owners from selling right after the listing. None of these
change what the business is worth, but they decide the price per share, how
much of the company the new investors get, and how much it costs to raise
the money.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Pre-IPO shares (fully diluted) | Intermediate | Derived: 139,000,000 / 69,000,000 | The number of shares before the IPO, **fully diluted**: employee options and convertible securities are counted as if they had already become shares, because they will. Before listing, companies *split* their shares (turn each one into several) so that the price per share lands at a usual level; the default does the same, aiming at about 100 SEK (20 USD) per share. The share count changes the price of each share, not the value of the company: a pizza cut into more slices is not a bigger pizza. |
| Primary raise (gross) | Beginner | Derived: 2.75 mdr / 275 m USD | The new money the company raises by issuing new shares, before fees. At a fair price, raising money neither creates nor destroys value for the existing owners: the company gets cash worth exactly what the new shares are worth. Only the fees cost them something. The default is 20% of the company's value at the comparables' multiple, rounded to 250 mkr (25 m USD). The money raised, divided by the price, gives the number of new shares, and so the dilution (page 11). |
| Secondary shares | Intermediate | 0 | Existing shares sold in the offering by current owners, such as founders or venture funds. The money goes to them, not to the company. They make the offering larger, so more demand is needed to cover it, and they add to the free float (the shares anyone can trade), but they change neither the company's value nor the number of shares. Investors watch them: owners selling heavily at the IPO can be a warning sign. |
| Gross spread | Intermediate | Market: 3% / 7% | The banks' fee, as a share of the money raised. The banks (**underwriters**) organise the offering, market it and guarantee that the shares are sold. About 7% is customary for mid-sized US IPOs; European IPOs, Swedish ones included, typically pay roughly half. It is a cost to the company and lowers the value per share. |
| Other offering expenses | Advanced | Derived: 47.5 mkr / 4.75 m USD | Lawyers, auditors, printing, the regulator's and the exchange's fees: paid whatever the price. The default is 20 mkr (2 m USD) plus 1% of the raise. Like the gross spread, they reduce the value per share. |
| IPO discount | Beginner | 15% | How far below fair value the **price range** is set, the range of prices published in the prospectus before investors place their orders. The discount rewards investors for buying a stock with no trading history, and leaves room for the price to rise on the first day. 10–15% is typical. The final **offer price** is then chosen from the orders (page 9). |
| Minimum IPO discount | Expert | 5% | The smallest discount to fair value at which the banks will still launch the offering. Below it, investors get no reward for the risk of an untested stock, and the book would not fill. If management's minimum valuation (page 11) pushes the price range that high, the IPO is **postponed**. |
| Maximum price above the range | Expert | Market: 0% / 20% | How far above the top of the price range the deal may be priced. In Sweden and the rest of the EU, the top of the range is the **maximum price** stated in the prospectus; pricing above it would need a supplement that lets investors withdraw, so the default is 0%. In the US a deal may be priced about 20% above the filed range without filing again (SEC Rule 430A). |
| Lock-up | Advanced | 180 days | The number of days after the IPO during which existing owners (founders, staff, venture investors) promise not to sell. It tells new investors that insiders are staying, which lifts their demand a little for longer lock-ups. When it ends, many shares may be offered at once, and the price often weakens in anticipation: the *lock-up overhang*. |
| Lock-up coverage | Advanced | 100% | The share of the pre-IPO shares that the lock-up covers. Locked shares cannot be sold, so they are not part of the free float until the lock-up ends. Shares that are not locked are tradable from the first day: they make the stock easier to trade and to include in an index, but can also be sold into the first day's market. |
| Cornerstone commitment | Advanced | 0 | Money that **cornerstone investors**, large investors such as pension funds, promise to invest before the offering opens, at whatever price is set. Their names in the prospectus give other investors confidence, and their orders make the book safer from the start. Common in Sweden and the rest of the Nordics, and in Hong Kong. Cornerstones receive their shares first. |
| Cornerstone lock-in | Expert | 180 days | How long the cornerstone investors promise to keep their shares. Until then those shares are not part of the free float. |
| Retail tranche | Advanced | 10% | The share (*tranche*, French for slice) of the offering reserved for private investors, **retail** investors; institutions receive the rest. If retail investors order less, institutions take the difference, and the other way round. A larger retail tranche spreads ownership widely; institutions are seen as more stable long-term owners. |

## Page 9 — Investors & sentiment

This is where valuation meets **demand**. During the book-building, the banks
collect orders from institutions and private investors, and learn how many
shares they would buy at each price. The fields on this page describe who
those investors are and how keen they are. They move the order book, and so
the offer price and the expected first-day rise, but not the fair value.
The exceptions are the comparable multiple and the DCF weight, which say how
fair value itself is calculated. With the defaults, 40 institutions each ordering 137.5 mkr
bring 5.5 mdr of orders at fair value, twice the 2.75 mdr on offer, before
interest, hype and index prospects are applied.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Institutional interest | Beginner | medium | How warm the professional investors are: pension, insurance and investment funds. Before launching, the banks sound them out in meetings (*testing the waters*). The five levels scale institutional demand: `very_low` 0.3×, `low` 0.6×, `medium` 1×, `high` 1.5×, `very_high` 2.2×. It is the biggest single lever on the book, and it is judgement, not calculation. |
| Institutions in the book | Advanced | 40 | How many institutions place orders. Together with the average order, it sets the size of the institutional book at fair value. |
| Average institutional order | Advanced | Derived: 5% of the raise = 137.5 mkr | The typical institutional order, in money, at a price equal to fair value. At higher prices institutions order less (see the elasticity below). |
| Retail interest | Beginner | medium | How keen private investors are, on the same five levels as institutional interest (0.3× to 2.2×). In Sweden, private investors apply for IPO shares through their bank or online broker. Retail money is a small part of most books, but it reacts strongly to hype. |
| Retail applicants | Advanced | 20,000 | How many private investors apply for shares. |
| Average retail application | Advanced | 25,000 SEK / 2,500 USD | The typical private investor's order. With the defaults, retail demand at fair value is 20,000 × 25,000 = 500 mkr before interest and hype. |
| Hype factor | Beginner | 3 | Press and social-media excitement around the listing, on a scale of 0 to 10. It swells retail demand (3.5 times at 10), nudges institutions a little, and makes private investors less sensitive to the price. It also adds to the expected **first-day pop**, the rise from the offer price during the first day of trading. Hype is not value: it moves the book, not the fair value. |
| Target coverage | Intermediate | 3× | How many times over the banks want the offering to be ordered: 3× means orders for three times the shares on offer. The deal is priced at the highest price that still meets this target. An oversubscribed book leaves investors with less than they asked for, and their buying on the first day supports the price. |
| Comparable EV / NTM revenue | Intermediate | Preset: 10× | How the stock market values similar listed companies: their **enterprise value** (the value of the whole business) divided by their revenue over the **next twelve months** (NTM). Companies without profits are usually valued on revenue. The model multiplies the company's own next-year revenue by this number to get the *comparables valuation*. It moves with market fashion: the same software company may be worth 10 times revenue one year and 5 times the next. A scenario driver: bear 7×, bull 13×. |
| DCF weight | Intermediate | 70% | How much the discounted cash flow valuation counts in fair value; the comparables valuation gets the rest. The DCF reflects your own forecast of the company's cash; comparables reflect what the market pays for similar companies today, mood included. Bankers look at both. Set 100% to see the pure value of the company's own cash flows, or 0% to price it like the market. |
| Institutional price elasticity | Expert | 3 | How sharply institutions cut their orders as the price rises above fair value: demand at price *P* is proportional to (fair value ÷ *P*) to the power of this number. At 3, a price 10% above fair value cuts orders by about a quarter. A higher number makes demand fall off faster, so the book supports a lower offer price. |

## Page 10 — Index

A **stock-market index**, such as the OMX Stockholm 30, is a list of shares
whose combined price is followed as a measure of the market. **Index funds**
simply buy every share in their index, so a company that joins one gets
forced buying from them, and investors in the IPO value that prospect. This
page is the rulebook of a fictive index: how large and how freely traded a
company must be, and how long it must have traded, before it can join. The
report checks the IPO against it at the offer price, and a likely inclusion
raises institutional demand in the book by up to 10%. See
[Market Index](../../operator-market/part-2-measure-and-close/070-market-index.md) for the index on EduMatcher.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Minimum market cap | Intermediate | 5 mdr / 500 m USD | Index rule: the company's **market capitalisation**, the price per share × all shares, must be at least this. Indices want companies large enough to matter to the funds that track them. Checked at the offer price; size rules are never relaxed. |
| Minimum free float | Advanced | 15% | Index rule: the share of all shares that is freely tradable, the **free float**. Shares that are locked up, or held by cornerstone investors, do not count. Index funds must be able to buy the stock without pushing its price up. The exchange may relax this rule to 10%. |
| Minimum free-float cap | Advanced | 1.5 mdr / 150 m USD | Index rule: the value of the freely tradable shares (free-float shares × price) must be at least this. Index funds weight each member by its free-float value, so a company with a small float would have too small a weight to matter. Never relaxed. |
| Seasoning | Advanced | 63 trading days | Index rule: how long a new stock must have traded before it can join, so that it has a price history and the swings of its first days have settled. 63 trading days is about three months. The exchange may waive most of it, bringing inclusion forward to day 10. |
| Fast-entry market cap | Expert | 50 mdr / 5 bn USD | Index rule: an IPO at least this large skips the seasoning period and joins after a short delay, because an index that left out such a large company would no longer represent the market. Fast entry gives the strongest boost to demand in the book. |
| Fast-entry delay | Expert | 5 trading days | How many trading days after listing a fast-entry company joins the index. |
| Multiple share classes allowed | Advanced | no | Index rule: whether companies with several share classes (dual-class shares, page 1) may join. Some indices exclude them because outside shareholders cannot outvote the founders. The exchange may agree to admit them. |
| Exchange may relax | Advanced | none | Which index rules the exchange is willing to loosen for this listing: `seasoning`, `float`, `multi_class`, `all`, or `none`. The report shows the index verdict both with and without the relaxation, so you can see what it is worth. |
| Passive assets tracking the index | Expert | none | Optional: the money in index funds that track this index. Together with the next field, it lets the report estimate how many shares the index funds must buy when the stock joins. |
| Index free-float market cap | Expert | none | Optional: the combined free-float value of all the index's current members. The new stock's **weight** in the index is its own free-float value ÷ (this total + its own). Index funds must then buy that weight × the passive assets above. |

## Page 11 — Management

The company's own leaders, the CEO, the CFO and the board, have limits of
their own. They may refuse to sell the company below the value it had in its
last funding round, give away more than a certain share of it, or raise less
than it needs. This page states those limits. The model does not change the
valuation to meet them; it checks them, moves the price range up when it
must, and postpones the IPO when no price can satisfy both management and
investors. The [Halvard case](../../training-guide/280-ipo-valuation.md) shows how.

| Field | Level | Default | Explanation |
|---|---|---|---|
| Last private round, post-money | Beginner | none | The value of the company at its last private (venture capital) funding round: the price paid per share then × all shares after the round, the **post-money valuation**. Founders and venture investors hate listing below it, a **down round**, because it shows that the company lost value and can trigger clauses that give some investors extra shares. |
| Minimum market cap | Intermediate | Derived: the last private round | The lowest market capitalisation after the IPO that management will accept. The price that meets it is the *management floor*: (minimum market cap − raise) ÷ pre-IPO shares. If the price range is below the floor, it is moved up to it. If that leaves the banks less than the minimum IPO discount to fair value (page 8), the IPO is postponed. |
| Maximum dilution | Intermediate | 25% | The largest share of the company, after the IPO, that management will give to new investors: new shares ÷ all shares after the IPO. **Dilution** is the price of new money: existing owners keep a smaller slice of a company with more cash. The report warns if the offering exceeds it. |
| Minimum net proceeds | Advanced | none | Optional: the least money the company must receive, after the banks' fee and other expenses, for the IPO to be worth doing, for example to fund the next years of the plan. The report warns if the offering falls short. |

## Page 12 — Simulation

A valuation is only as good as its assumptions, and every one of them is
uncertain. This page controls how the report shows that uncertainty. The
**deterministic** part computes fixed cases: a pessimistic (*bear*), a base
and an optimistic (*bull*) scenario, a **tornado** chart that moves one input at
a time to its bear and bull value and ranks them by their effect on value,
and sensitivity grids. The **Monte Carlo** part simulates thousands of
possible companies, each with its inputs drawn at random between their bear
and bull values, and shows the spread of fair values that results. The ten
inputs that are varied are the **scenario drivers**; their bear and bull values
are Expert fields. See
[Uncertainty: scenarios, sensitivity and Monte Carlo](../part-1-the-finance/040-dcf-comparables-uncertainty.md#uncertainty-scenarios-sensitivity-and-monte-carlo).

| Field | Level | Default | Explanation |
|---|---|---|---|
| Mode | Intermediate | both | Which analyses the report runs: `deterministic` (scenarios, tornado and sensitivity grids), `montecarlo` (the simulation) or `both`, which also compares the two. `--mode` on the command line overrides it. |
| Monte Carlo draws | Advanced | 10,000 | How many companies the simulation draws. More draws give smoother, steadier results but take longer; 10,000 takes a few seconds. |
| Random seed | Advanced | 42 | The starting point of the random number generator. The same seed gives exactly the same simulation, so a class can compare results. Change it to see how much the results move by chance alone. |
| Execution correlation ρ | Advanced | 0.5 | How strongly the six operating drivers (customer growth, churn, price growth, market share ceiling, acquisition cost, headcount elasticity) move together in the simulation, from 0 to 1. Good and bad news tend to come together: a company that grows fast usually also keeps its customers. At 0 each is drawn independently; at 1 they move in step, which widens the spread of values. The comparable multiple and the rate drivers are always drawn independently. |
| Customer growth, year 1: bear / bull | Expert | Derived: base × 0.6 / × 1.3 (30% / 65%) | The pessimistic and optimistic ends of the plausible range for next year's customer growth (page 3). The **bear scenario** sets every driver to its bear value at once, and the bull scenario to its bull value; the tornado moves this driver alone. The Monte Carlo draws it between the two, with your base value as the most likely. The same holds for every pair below. |
| Annual churn: bear / bull | Expert | Derived: base × 1.5 / × 0.7 (12% / 5.6%) | The range for customers lost each year. Bear is higher churn. |
| ARPU growth, year 1: bear / bull | Expert | Derived: base − 2 / + 2 points (3% / 7%) | The range for next year's rise in revenue per customer. |
| Maximum share of SAM: bear / bull | Expert | Derived: base × 0.7 / × 1.3 (5.6% / 10.4%) | The range for the ceiling on market share (page 2). |
| Paid acquisition cost per customer: bear / bull | Expert | Derived: base × 1.3 / × 0.8 (390,000 / 240,000 SEK) | The range for the marketing cost of winning a customer. Bear is more expensive. |
| Headcount elasticity: bear / bull | Expert | Derived: base + 0.1 / − 0.1 (0.7 / 0.5) | The range for how fast staff grow with revenue. Bear is more staff per unit of growth. |
| Comparable EV / NTM revenue: bear / bull | Expert | Derived: base × 0.7 / × 1.3 (7× / 13×) | The range for the multiple the market pays for similar companies (page 9). |
| Execution premium: bear / bull | Expert | Derived: base + 3 / − 2 points (6% / 1%) | The range for the stage-1 premium for the risk that the plan fails (page 7). Bear is a higher premium, so a lower value. |
| Beta, year 6 on: bear / bull | Expert | Derived: base + 0.3 / − 0.2 (1.4 / 0.9) | The range for the beta of the established company (page 7). |
| Terminal growth: bear / bull | Expert | Derived: base − 0.5 / + 0.5 points (1.5% / 2.5%) | The range for growth after the forecast (page 7). |

## Where to go next

- [Listing a New Symbol](../../operator-market/part-1-open-the-market/010-new-symbols.md) - what `--list` does to the configuration
- [Auctions & Scheduling](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md) - the opening auction that tests the price
- [Market Index](../../operator-market/part-2-measure-and-close/070-market-index.md) - the index the report's inclusion verdict refers to
- [Index Administration (`pm-index-admin-cli`)](../../operator-market/part-2-measure-and-close/080-index-administration.md) - adding the stock to an index after seasoning
- [IPO Valuation training chapter](../../training-guide/280-ipo-valuation.md) - the classroom exercise
