# Going Public and the Pricing Dilemma

## Going public: what an IPO is

A young company is usually owned by a small group: its founders, its
employees (through shares and options) and venture capital funds that
invested in return for part of the company. These **private** owners cannot
easily sell their shares, and the company can raise new money only by
negotiating with a few investors at a time.

An **initial public offering** (IPO) changes that. The company sells shares
to the public for the first time, and the shares are then **listed** on a
stock exchange, where anyone can buy and sell them. Companies go public to:

- **raise capital** for growth: new shares are sold and the money goes to the
  company (the *primary* offering);
- **give existing owners a way out**: some existing shares may be sold in the
  same offering (the *secondary* offering), and all shares become tradable
  after a waiting period;
- **gain a currency**: listed shares can pay for acquisitions and reward
  employees;
- **gain visibility and credibility** with customers, suppliers and lenders.

The price of this is permanent public scrutiny, heavy reporting duties, the
cost of the offering itself, and the loss of some control.

### Who takes part

| Party | Role in the IPO |
|---|---|
| **Issuer** | The company selling shares. Its management and board decide to go public and must agree the price. |
| **Existing shareholders** | Founders, employees and venture investors. Every new share sold dilutes them; a secondary offering lets some of them sell. |
| **Underwriters** | Investment banks that organise the offering, write the prospectus with the lawyers, market the shares and, in a *firm commitment* underwriting, buy the shares from the company and resell them. They are paid a fee, the **gross spread** or commission: typically around 7% of the money raised in a mid-sized US IPO, and roughly half that in Europe. |
| **Institutional investors** | Pension funds, mutual funds, hedge funds and insurers. They buy most of an IPO and their orders decide the price. |
| **Retail investors** | Private individuals, usually offered a smaller tranche. In Sweden they apply through their bank or an online broker. |
| **Cornerstone investors** | Large investors who commit to buy a fixed amount before the offer opens. Common in Swedish IPOs, rare in US ones. |
| **The regulator** | In Sweden **Finansinspektionen** (FI), which must approve the prospectus; in the United States the Securities and Exchange Commission (SEC), which must declare the registration statement effective. No shares can be offered before that. |
| **The exchange** | Lists the shares and runs the first trading. On EduMatcher the opening auction finds the first price. |

### Primary and secondary markets

The IPO itself happens in the **primary market**: the company sells shares
to investors at the **offer price**, and the money flows to the company. From
the first trade onwards, investors trade with each other in the
**secondary market**, the exchange, and the company receives nothing more.
The difference between the offer price and the price at which trading ends on
the first day is the **first-day return**, or **pop**.

```mermaid
flowchart LR
    A[Decide to go public\npick the banks] --> B[Due diligence and\nthe prospectus]
    B --> C[Price range\nred herring]
    C --> D[Roadshow and\nbook-building]
    D --> E[Pricing and\nallocation]
    E --> F[First trade:\nthe opening auction]
    F --> G[Lock-up expiry\nindex inclusion]
```

Each step is explained in [The IPO process](050-the-ipo-process.md#the-ipo-process) below, after the
finance that the price is built on.

## The pricing dilemma: science and black magic

Everything in this page leads to one number: the **offer price**. It is the
hardest number in the whole process, because both ways of getting it wrong
are expensive.

| | Price too high | Price too low |
|---|---|---|
| **In the book** | Investors refuse to order: the book is thin or undersubscribed | The book is many times oversubscribed |
| **On the first day** | The stock falls below the offer price ("breaks issue"); buyers lose money at once | The stock jumps: a large pop |
| **Who pays** | The investors who bought, and the bankers' reputation with them | The company and the selling shareholders: they sold for less than the market would pay |
| **Worst case** | The IPO is pulled or postponed; the company may not get another chance for months | *Money left on the table*: the pop times the shares sold, a real loss to the company |
| **Longer term** | A "broken" IPO is remembered; later fund-raising is harder | A modest pop is good marketing; a huge one looks like a mistake |

Too high, and nobody buys. Too low, and you give money away. The right price
is somewhere between, and it is found by two very different kinds of work:

- **Hard finance.** A valuation built from the company's expected cash
  flows, a discount rate and the prices of comparable companies. It is
  arithmetic: given the assumptions, anyone gets the same answer. It gives a
  **range** of defensible values.
- **Judgement, negotiation and market mood** — the "black magic". What
  investors will actually pay on the day depends on sentiment, on which
  stocks are in fashion, on the story management tells, on how badly the
  founders want a higher number than their last private round, and on what
  the bankers think their investor clients will accept. None of this is in a
  spreadsheet, and all of it moves the price.

`pm-valuation` makes both halves visible. The valuation chapters of its report
are the hard finance. The pricing chapter simulates the black magic with
labelled heuristics (interest levels, a hype factor, a coverage target), so
you can see *which way* each force pushes the price. The final judge is the
opening auction on EduMatcher, where your fellow students' orders decide
whether the price was right.
