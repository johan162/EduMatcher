# The IPO process

With the finance in place, here is how a valuation becomes an offer price.
`pm-valuation` follows the Swedish process by default: a prospectus approved
by Finansinspektionen, and a listing on Nasdaq Stockholm. With `--market us`
it follows the American one: a Form S-1 filed with the SEC, and a listing on
Nasdaq or NYSE. The two differ in names, legal detail and a few conventions,
not in substance:

| | Sweden (`--market se`, the default) | United States (`--market us`) |
|---|---|---|
| Company form | Public limited company, **AB (publ)** | Corporation, **Inc.**, usually incorporated in Delaware |
| Offering document | **Prospectus**, under the EU Prospectus Regulation | Registration statement, **Form S-1**, which contains the prospectus |
| Who checks it | **Finansinspektionen** (FI) approves it | The **SEC** reviews it and declares it effective |
| Exchange | Nasdaq Stockholm, Main Market | Nasdaq or NYSE |
| Price range | Stated in the prospectus; its top is the **maximum price** | Filed in an amended S-1; the final price may be up to about 20% outside it |
| Bank fees (model default) | 3% of the money raised | 7% of the money raised |
| Buyers | Institutions, often **cornerstone investors**, and an offer to the public | Mainly institutions |
| Currency | SEK | USD |

## Preparing: the banks and the prospectus

The company chooses its **underwriters**, one or more investment banks led by
a *bookrunner*, in Swedish deals often called the *global coordinator*. Months
of **due diligence** follow: bankers, lawyers and auditors check everything the
company will say about itself, because everyone responsible for the offering
document is liable if it is misleading. Only a public company may offer its
shares to the public, so a Swedish private company (AB) first becomes a public
one, **AB (publ)**. A few weeks before the offer, it usually announces its
**intention to float**, which starts the public conversation about the IPO.

The result is the **prospectus**, the document investors read. In Sweden,
Finansinspektionen must approve it before the offer opens. In the United
States it is the main part of the **registration statement, Form S-1**, filed
with the SEC. The headings differ; the content is much the same:

| Part of the prospectus | What it tells an investor |
|---|---|
| Summary | The business and the offering in a few pages; the S-1 also has a cover page with the price, the shares and the banks' fee |
| **Risk factors** | Everything that could go wrong, from competition to key people leaving |
| Reasons for the offer and use of proceeds | Why the company lists, and what it will do with the money |
| Capitalisation and **dilution** | How the share count changes, and how much new investors pay over the book value per share |
| Operating and financial review (MD&A in an S-1) | Management's explanation of the numbers |
| Business and market | The company, its market and its strategy |
| Financial statements | Audited accounts |
| Terms of the offer, or Underwriting | The price range, how shares are allocated, the banks, their fees and the lock-up agreements |

Smaller companies may publish lighter documents. In the EU, small and
medium-sized companies, and companies listing on a growth market such as
Nasdaq First North, may use the shorter **EU Growth prospectus**. In the
United States, an **emerging growth company** (EGC, annual revenue below about
1.235 billion dollars) may, for example, present fewer years of audited
accounts, and a **smaller reporting company** (SRC) qualifies by its public
float or revenue. The report's first section is the document's cover in
brief: the **Prospectus cover** with the issuer, its ICB industry code,
Finansinspektionen and the listing venue, or, with `--market us`, the **S-1
cover** with the SIC code and the EGC and SRC status, which `pm-valuation`
works out from your answers.

## The price range and the IPO discount

When the offer opens, the prospectus is published with a **price range**, for
example 94.50–105.00 SEK per share. In the United States, the company files an
amended S-1 with the range and prints the **preliminary prospectus**,
nicknamed the *red herring* for the red warning on its cover that the
registration is not yet effective.

The range is deliberately set **below** fair value. The gap is the **IPO
discount**, typically 10–15%, and there are good reasons for it:

- New investors take a risk on a company with no trading history; the
  discount pays them for it.
- A stock that rises on its first day creates goodwill and attention, and
  makes the next offering easier.
- Bankers want a book of orders several times larger than the offering, so
  that the price holds when trading starts (see below).

In the Tornfalk case, fair value is 117.45 SEK, a 15% discount gives a
midpoint of 99.83, and the range is rounded to 94.50–105.00 SEK. If management
insists on a minimum valuation, for example no lower than the last private
funding round, the range moves up to meet it, and the discount shrinks. When
it shrinks too far, the IPO cannot be sold (the Halvard case).

## The roadshow and book-building

Often before the offer is even launched, a few large investors commit to buy
a fixed amount of money's worth of shares at whatever price is set. These
**cornerstone investors** are common in Sweden. Their names in the prospectus
tell other investors that professionals have already checked the company.

Then, for one to two weeks, management and the bankers present the company to
institutional investors in meetings and presentations: the **roadshow**. The
investors respond with **indications of interest**: how many shares they
would buy, and at what maximum price. These orders are not binding, but
reputations depend on them. In Sweden the offer is usually also open to the
public: private investors apply for shares through their bank or online
broker during the same period.

The bookrunner collects all indications in **the book**, and so learns how
much demand there is at every price. The key number is **coverage**, or
oversubscription: demand divided by the value of the shares offered.

| Price (SEK) | Coverage (Tornfalk's book) |
|---:|---:|
| 75.50 (20% below the range) | 31.41× |
| 94.50 (bottom of the range) | 16.22× |
| 105.00 (top of the range, the maximum price) | 11.92× |

Demand falls as the price rises, as it should. A book covered 12 times means
investors asked for twelve times the shares on offer. Such a deal is called
**hot**.

## Pricing and allocation

When the book closes, the company and the bookrunner set the **offer price**.
The usual rule: the highest price at which the book is still comfortably
oversubscribed, typically at least three times.

How high that can go depends on the market. In Sweden, the prospectus states
the top of the range as the **maximum price**. Private investors applied on
that promise, so a higher price would need a supplement to the prospectus that
lets everyone withdraw, and in practice the maximum price is a hard limit.
`pm-valuation` uses it as one. In the United States a deal may price about 20%
outside the filed range without re-filing, and with `--market us` that is the
limit instead. Tornfalk prices at the maximum price, 105.00 SEK, and is still
11.92 times covered: an American deal would have raised the price above the
range.

At 12 times coverage most investors get only a fraction of what they asked
for. **Allocation** is at the bookrunner's discretion: cornerstones receive
their shares first, then long-term investors are favoured, and so, it is often
said, are the bank's best clients. Tornfalk's institutions receive about 8% of
their orders, its private investors about 22%. Unfilled investors who still
want the stock must buy it on the exchange on the first day. That unfilled
demand drives the first-day price up.

If the book is covered less than the target, the deal can still price at the
bottom of the range on a **thin book**, with a real risk of trading below the
offer price. If it is not covered even once, the IPO is **postponed**.

Real IPOs usually also include an **over-allotment option**, called the
**greenshoe** in the United States: the banks may sell up to 15% more shares
and buy them back in the market if the price falls, which supports the price.
`pm-valuation` leaves it out.

## The first day and after

Trading starts with an **opening auction**: buy and sell orders collected
before the open are matched at the single price that trades the most shares
(see [Auctions & Scheduling](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md)). That price, not the
offer price, is the market's first verdict.

The first-day return is the **pop**. IPOs in Sweden, the United States and
most other countries have on average closed their first day above the offer
price, in the United States somewhere in the high teens of percent over the
past four decades, with enormous variation: some double, some fall. The pop
is a gain for the investors who were allocated shares, and a cost to the
company:

$$
\text{Money left on the table} = \text{pop} \times \text{offer price} \times \text{shares sold}
$$

Tornfalk's expected pop is 29.8%. On 38.1 million shares sold at 105.00 SEK,
that is 1,193.1 million SEK, about 1.2 miljarder kronor, that the company
could have raised but did not.

Two dates matter after the IPO:

- **Lock-up expiry.** Existing owners usually agree not to sell for 180 days,
  sometimes longer. When the lock-up ends, many more shares can be sold, and
  the price often weakens in anticipation. For Tornfalk, 120 million pre-IPO
  shares, 3.2 times the free float, are released.
- **Index inclusion.** Stock-market indices require a minimum size, a minimum
  free float (shares available to trade) and usually a *seasoning* period of
  trading before a new stock can join. Inclusion brings buying from index
  funds, so investors in the book value the prospect of it. See
  [Market Index](../../operator-market/part-2-measure-and-close/070-market-index.md).
