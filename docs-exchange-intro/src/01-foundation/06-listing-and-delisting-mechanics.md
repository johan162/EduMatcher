# Listing and Delisting Mechanics

The *Before the Exchange* chapter described the IPO from the company's side: underwriters, roadshows, pricing. This chapter looks more closely at how an IPO gets its price, then follows the shares from admission to delisting. An **offering** sells shares to investors; **admission to trading** lets those shares trade on a particular market. A conventional IPO does both, but the two decisions are separate. Shares can be admitted without an offering, and a prospectus approved for a public offer does not by itself open an order book.

## Why Exchanges Compete for Listings

A listing is valuable to an exchange for reasons beyond the one-off listing fee. A listed company generates ongoing order flow (every share ever traded on that exchange contributes to trading revenue), market data revenue (see *Market Data Economics* in Part IV), and prestige that attracts further listings. This is why exchanges actively court companies before an IPO, and why the choice between, say, NYSE and NASDAQ for a marquee technology company is itself a competitive sales process, not a formality.

## How an IPO Gets Its Price

Every IPO has to answer one question before a single share can trade: *what is this company worth, and therefore what should one share cost?* Ask five people how that number is found and you will get five answers. An investment banker will describe a disciplined process of financial models, peer comparisons and investor meetings. A venture capitalist will talk about the "story" and the size of the opportunity. A finance professor will talk about discounted cash flows. A cynical trader will say the price is whatever the banks think they can sell the shares for on the day. All of them are partly right. IPO pricing is a structured process wrapped around an irreducible core of judgement, market mood and, at times, something close to black magic.

The valuation scholar Aswath Damodaran draws a distinction that helps make sense of this. **Valuing** a company means estimating what its business is worth from its fundamentals, because in the end "it's cash in, cash out. You can't get away from that." **Pricing** a company means looking at "what other people are paying" for similar assets and "trusting the crowd on average to get it right" [Damodaran, interviewed by The Acquirer's Multiple, 2024]. An IPO is fundamentally a *pricing* exercise dressed in the language of *valuation*: the models set a plausible range, but the final number is the price at which enough real investors, on a particular week, are willing to buy.

### Why getting the number "right" matters so much

The price has to thread a needle:

- **Too high, and the deal fails.** Investors refuse to buy, the offering has to be cut or pulled, or the shares sink below the offer price soon after trading starts (Wall Street calls this "breaking issue"). The damage is lasting: early buyers lose money, the company's reputation suffers, and raising more capital later becomes harder. Facebook raised its price range from $28–$35 to $34–$38, priced at the top, $38, raised $16.08 billion at a valuation of $104.2 billion in May 2012 [Forbes, 17 May 2012], and then fell below $38 on its second trading day. It spent more than a year below its offer price.
- **Too low, and the company "leaves money on the table".** If the shares are priced at $20 and trade at $40 on day one, the first buyers have a $20 paper gain per share. That does not mean the banks could have sold the *whole* offering at $40: the first day's price reflects demand for the shares actually available to trade that day. Snowflake raised its range from $75–$85 to $100–$110, then priced its September 2020 IPO at $120, above even the raised range, and sold 28 million shares for $3.36 billion [CNBC, 15 September 2020]. The stock then more than doubled on its first day, closing at about $254. On those 28 million shares, the conventional "money left on the table" measure was roughly 28 million × $134 ≈ **$3.75 billion**. That is a measure of the price gap, not a bill for proceeds the company could certainly have collected.

Underwriters often aim for a modest first-day gain to reward investors who committed before trading began. Across the US IPOs in Jay Ritter's sample from 1980 to 2025 the average first-day return was about **19%**, and at the height of the dot-com bubble in 1999–2000 it averaged about **65%**; in total, some $250 billion was "left on the table" on that measure [Ritter, *IPO Statistics*]. A positive average does not tell us how many deals were deliberately discounted, or how much of any individual jump was predictable.

### The paperwork: US registration, EU and UK prospectuses

**The S-1.** A conventional US IPO is registered with the SEC under the Securities Act of 1933. A US company typically uses **Form S-1**; a foreign private issuer typically uses **Form F-1**. The registration statement contains the **prospectus** for investors, plus additional information filed with the SEC. It describes the business, its risks, audited financial statements, management and pay, who owns what before and after the offering, and the terms of the deal.

The company can first submit a draft **confidentially** for SEC staff review, then respond to comments and amend the filing. The public registration statement contains a *preliminary* prospectus, which may be updated to add a price range before marketing. It is nicknamed the **red herring** after the warning on its cover that the document is not yet final. Once the SEC declares the registration statement **effective**, the shares can be sold, and the final price appears in the final prospectus. Effectiveness is not an endorsement of the investment or a decision to admit the shares to an exchange.

Two parts of the S-1 deserve special attention, because they shape how the market will see the company:

- **Classification.** The cover of Form S-1 asks for the company's **Primary Standard Industrial Classification (SIC) code**. The SEC uses SIC codes to help route filings for review. SpaceX's 2026 filing used SIC code 7370, computer programming and data processing, rather than an aerospace code. That does not oblige analysts to value it as a software company or index providers to put it in a technology sector: providers can use their own classification systems.
- **Use of proceeds.** SEC rules (Item 504 of Regulation S-K) require the prospectus to state what the company intends to do with the money it raises. The answer matters to investors in two ways. First, an IPO can sell **primary** shares, newly issued by the company, whose proceeds go to the company, and **secondary** shares, sold by existing shareholders such as founders and venture capital funds, whose proceeds go to *them*. A deal that is mostly secondary is an exit for insiders, not fresh capital for the business, and investors read it accordingly. Second, a specific plan ("build three factories", "repay this loan") is easier to judge than the vague and very common "general corporate purposes".

**The EU prospectus.** Under the Prospectus Regulation (Regulation (EU) 2017/1129, amended by the EU Listing Act), a public offer or admission to an EU **regulated market** can each trigger a prospectus requirement, subject to exemptions. The prospectus describes the issuer, its risks and financials, and, for an offering, the purpose and expected use of proceeds. It is approved by the competent authority in the issuer's *home member state* under the regulation (BaFin in Germany, the AFM in the Netherlands, Finansinspektionen in Sweden, and so on). Approval can be **passported**: the home authority notifies the authorities in the other member states where the issuer wants to offer the shares or seek admission. Those authorities do not approve the prospectus again, although local language requirements can apply. The passport covers the **document**, not admission to a second exchange [EU Prospectus Regulation and Listing Act].

**The UK prospectus.** The UK is a separate jurisdiction: an EU prospectus passport does not extend to London. Since 19 January 2026 the UK has operated under the Public Offers and Admissions to Trading Regulations and the FCA's implementing rules. For a typical Main Market IPO, the FCA handles prospectus approval and admission to the Official List, while the London Stock Exchange handles admission to trading. AIM is a separate route with its own admission rules [FCA PS25/9; London Stock Exchange, *Compare markets for listing equity*].

### The valuation toolbox

Bankers and investors use two families of tools, and every serious IPO uses both.

**Comparable companies ("comps").** Find listed companies that look similar, see what the market pays for them relative to some measure of their business, and apply the same multiple. Common multiples are **price-to-earnings (P/E)** (share price divided by profit per share), **EV/EBITDA** (enterprise value, meaning the value of the whole business including its debt, divided by earnings before interest, tax, depreciation and amortisation) and, for companies without profits, **EV/Sales**. If similar companies trade at 20 times earnings and our company earns $100 million, a comps-based value is about $2 billion. This is *pricing* in Damodaran's sense: it inherits whatever optimism or pessimism is already in the comparable stocks.

**Discounted cash flow (DCF).** This is *valuing* in the intrinsic sense. A company is worth the cash it will generate for its owners in the future, adjusted for the fact that money later is worth less than money now. Two ideas carry the whole method:

- **Discounting.** $100 received a year from now is worth less than $100 today, because today's $100 could be invested in the meantime and because the future is uncertain. With a **discount rate** of 9%, $100 in one year is worth 100 / 1.09 ≈ $91.74 today, and $100 in five years is worth 100 / 1.09⁵ ≈ $64.99. The discount rate reflects the return investors demand for the risk they take; riskier businesses get higher rates.
- **Terminal value.** Nobody can forecast cash flows forever, so analysts forecast a few years in detail and then assume steady growth from then on. If the first cash flow after the forecast period is *C* and grows at rate *g* thereafter, it is worth *C* / (*r* − *g*) at the end of the forecast period, provided the discount rate *r* is greater than *g* (the "Gordon growth" formula).

A worked example. A company's free cash flow (the cash left after running and investing in the business) is $100 million this year. Analysts expect it to grow 10% a year for five years, then 3% a year forever, and they use a 9% discount rate:

| Year | Free cash flow ($m) | Discount factor 1 / 1.09^t | Present value ($m) |
|---|---|---|---|
| 1 | 110.0 | 0.917 | 100.9 |
| 2 | 121.0 | 0.842 | 101.8 |
| 3 | 133.1 | 0.772 | 102.8 |
| 4 | 146.4 | 0.708 | 103.7 |
| 5 | 161.1 | 0.650 | 104.7 |
| | | **Sum of years 1–5** | **513.9** |

The terminal value at the end of year 5 is 161.1 × 1.03 / (0.09 − 0.03) ≈ $2,765 million, worth 2,765 / 1.09⁵ ≈ $1,797 million today. The business is therefore worth about 513.9 + 1,797 ≈ **$2.31 billion**.

![The worked example as a picture. Each of the first five years contributes about $100 million of present value; the terminal value, everything after year five, contributes almost $1.8 billion, about 78% of the total.](assets/listing-dcf-value-small.png)

Two lessons hide in that arithmetic, and both matter enormously for IPOs:

1. **Most of the value is in the distant future.** About 78% of the $2.31 billion comes from the terminal value, from cash flows *after* year five, which nobody can forecast with any confidence.
2. **Small changes in assumptions cause big changes in value.** Use an 8% discount rate instead of 9% and the value rises to about $2.79 billion (+21%); use 10% and it falls to about $1.97 billion (−15%). A one-point disagreement about risk moves the answer by hundreds of millions of dollars.

**From company value to share price.** Suppose the valuation work puts the business at about $2.3 billion. With no debt or excess cash, that is also the equity value. Divide it by 100 million shares outstanding before the IPO and you get about $23 per share. If the company instead prices the offer at $20 and sells 20 million *new* shares, it raises $400 million before fees. At the offer price the equity is now valued at $20 × 120 million shares = $2.4 billion **after** the offering. This is not a contradiction: the $23 was a model estimate on the old share count, while the $20 is the negotiated price that applies to the new share count.

### When the toolbox breaks: valuing hype

The DCF method works best for businesses with positive, reasonably predictable cash flows. It struggles badly with the companies that attract the most excitement: young businesses that burn cash today and promise enormous cash flows later. For them, the near-term cash flows are *negative*, so essentially all of the value sits in a terminal value many years out, built on assumptions about growth, margins and competition that are close to guesses. Change the guesses slightly and the value can move by a factor of two or three.

Analysts therefore often run the method backwards. A **reverse DCF** asks: *what would have to be true for today's price to make sense?* Take SpaceX, which priced its June 2026 IPO at $135 per share, a valuation of about $1.77 trillion, against 2025 revenue of $18.7 billion and an operating loss of $2.6 billion [Fortune, 20 May 2026]. That is roughly 95 times last year's revenue. A deliberately simple reverse DCF: an investor who wants a 10% annual return needs the company to be worth about $1.77 trillion × 1.1¹⁰ ≈ $4.6 trillion in ten years. At a mature price-to-earnings ratio of 25, that requires annual profits of about $184 billion; at a healthy 20% profit margin, that requires annual revenue of about $920 billion. Growing from $18.7 billion to $920 billion in ten years means growing about **48% a year, every year, for a decade**. Perhaps that will happen; the point is that the price is a statement of belief about the far future, not a conclusion derived from present-day numbers. Independent valuations of the same company at the time ranged from well under a trillion dollars to around $1.3 trillion, which shows how much room the method leaves.

**The TAM argument.** When the cash flows cannot carry the valuation, the story often shifts to the size of the opportunity. The **total addressable market (TAM)** is the total revenue available if a company captured *all* of the demand for what it sells. (Analysts often narrow it further to the *serviceable* market the company can realistically reach, and to the share it can realistically obtain.) A huge TAM makes a high valuation look modest: capture "just" a few percent of a multi-trillion-dollar market and today's price seems cheap. Recent prospectuses have made remarkable TAM claims:

- **Uber (2019)** described a total addressable market of about **$12 trillion** across personal mobility, food delivery and freight [Forbes, 22 April 2019].
- **WeWork (2019)** claimed a **$3.0 trillion** market opportunity in 280 target cities, noting that it had realised "approximately 0.2%" of it [WeWork S-1, August 2019], while its 2018 revenue was about $1.8 billion against a net loss of about $1.9 billion.
- **SpaceX (2026)** claimed a TAM of **$28.5 trillion**, of which $26.5 trillion, about 93%, was attributed to artificial intelligence rather than to rockets or satellite internet [Fortune, 20 May 2026].

TAM is a useful sanity check on whether a business *could* become large. It is a poor guide to whether it *will*, because it says nothing about competitors, pricing power, costs or execution. Several spectacular failures had impressive TAMs. WeWork was valued at **$47 billion** in a private funding round in January 2019; it filed its S-1 on 14 August 2019; within weeks the valuation being discussed fell to about $10 billion; the IPO was withdrawn on 30 September 2019; the company later listed through a SPAC merger in October 2021 at about $9 billion and filed for bankruptcy on 6 November 2023 [Forbes, 7 November 2023].

History offers plenty of company for WeWork. **Pets.com** went public in February 2000 at $11 per share, raising $82.5 million, and announced its liquidation on 7 November 2000 with its shares at $0.19, having become famous mainly for its sock-puppet mascot. **Rivian** raised its range from $57–$62 to $72–$74 and then priced its November 2021 IPO at $78, valuing the electric-truck maker at about $66.5 billion, although its prospectus showed that it expected quarterly revenue of between zero and $1 million and it had not yet delivered vehicles to customers [CNBC, 9 November 2021]. On its first trading day its market value passed Ford's; a few years later its shares traded at a small fraction of the IPO price. The pattern is the same each time: the valuation rested on a story about the future, and the future turned out different.

None of this means hyped valuations are always wrong. Amazon went public in May 1997 at $18 per share as an unprofitable online bookseller, and Google's 2004 IPO valued it at about $23 billion; both look like bargains in hindsight. The honest conclusion is that for high-growth companies, the IPO price is a bet, and the process described next is how the market places it.

### Book-building: discovering the price

A conventional underwritten IPO in the US or Europe commonly establishes its price through **book-building**, a process run by the lead underwriters (the "bookrunners"). Here is the sequence for a US deal; in Europe the documents, approvals and launch timetable depend on the market:

1. **Setting a range.** Using the valuation work above and early informal conversations with investors ("testing the waters"), the company and its underwriters publish a **price range** in the preliminary prospectus, for example $19–$21 per share.
2. **The roadshow.** Management and bankers spend one to two weeks presenting to institutional investors (mutual funds, pension funds, hedge funds), historically in person across several cities, today largely by video.
3. **Building the book.** Investors submit **indications of interest**: how many shares they would buy, and often at what maximum price. These are not binding orders. The bookrunners record them in "the book" and watch how much demand there is at each price and from which kinds of investors. A book "covered ten times" has indications for ten times the shares on offer.
4. **Revising the terms.** The issuer can change the price range, the number of shares, or both. CoreWeave, an AI cloud company, marketed its shares at **$47–$55** in March 2025 but priced at **$40**, below the range, and cut the deal to 37.5 million shares, raising $1.5 billion [CoreWeave press release, 27 March 2025; Reuters]. Within days of its debut the stock had risen well above the offer price, a reminder that demand in the book is not the same as demand once the shares trade.
5. **Pricing.** The final price is set on the evening before trading begins, after the SEC declares the registration effective. The underwriters then **allocate** shares. Allocation is discretionary, not pro-rata: underwriters favour investors they expect to hold for the long term over those they expect to "flip" the shares on day one.
6. **The first trade.** The stock typically opens on the exchange the next trading day through a special opening auction (on Nasdaq, the **IPO Cross**). The auction finds a price by matching orders, as in the *Opening and Closing Auction* chapter of Part II, but the first session has its own timing and controls. The offer price is what IPO investors paid; the opening price is what buyers and sellers agreed to in the first exchange trade.
7. **The greenshoe.** Suppose the underwriters sell 115 shares against a base deal of 100. They can borrow the extra 15 shares for delivery, leaving a short position. If the stock weakens, they can buy shares back in the market to cover that position; those purchases help support the price, subject to stabilisation rules. If the stock rises, they can instead exercise an **over-allotment option**, or **greenshoe**, to buy the extra shares from the issuer or selling shareholders at the agreed terms. The option, often for up to 15% of the base deal, is not the same thing as the buyback. Only shares actually bought under the option add to the offering proceeds.

For this work the underwriters earn a fee, the **gross spread**, deducted from the proceeds. On moderate-sized US IPOs it has remained at about **7%** for decades [Ritter, *IPO Statistics*]; mega-deals negotiate far less (SpaceX's banks reportedly took under 1%).

### Anthropic: how to measure a record IPO

Anthropic, the company behind Claude, went public on the **Nasdaq Global Select Market** as **ANT** on 19 November 2026. It published its registration statement in October and initially marketed 825 million shares at **$70–$78**. On 18 November, after the registration statement became effective, it priced **980 million Class A shares at $83**, raising both the price and the size of the deal. Goldman Sachs and Morgan Stanley led the underwriting group [Anthropic, *IPO pricing and closing announcements*; CNBC, 18 November 2026].

- **What buyers paid.** 980 million × $83 = **$81.34 billion** in base-offering gross proceeds. That is about 3.6 times the combined headline proceeds of the Google, Facebook, Snowflake and CoreWeave IPOs described in this chapter.
- **Who received it.** Anthropic sold about 956.35 million new shares for **$79.38 billion** gross. Existing shareholders sold about 23.65 million shares for **$1.96 billion** gross. Anthropic received none of the latter amount. These totals are before underwriting discounts and other expenses.
- **What the company was valued at.** The $83 offer price implied a reported **fully diluted equity valuation** of about **$1.5 trillion**, counting more than just the shares sold in the deal. That is a valuation of the equity, not cash raised. The first trade was at **$111.50** and the first close was **$97.17**, about **17%** above the offer. Neither price changed what the original buyers paid or what the issuer received [CNBC, 19 November 2026].

Was it the biggest ever? **Yes, on both like-for-like measures.** The $81.34 billion base deal surpassed SpaceX's $75 billion base deal in June 2026. Anthropic's underwriters then exercised their option in full, buying another **147 million shares** from Anthropic at $83. This brought the public offering to **$93.54 billion** gross, of which **$91.58 billion** went to Anthropic before fees and expenses. SpaceX raised **$85.7 billion** after its own greenshoe [Anthropic, *IPO closing announcement*; BBC, 15 June 2026].

There was a third headline number, **$119.5 billion**. That includes a separate **$26 billion private placement** of Class N shares to seven technology companies at the same $83 price, as well as the public offering. It is a measure of both transactions together, not the size of the IPO alone.

### Book-building is a custom, not a law

Neither the US nor the EU generally requires book-building. Disclosure, allocation and market-conduct rules still apply to the chosen method. Book-building lets the banks gauge demand at several prices before committing to the terms of a deal. The alternatives are real:

- **Auctions.** Google's August 2004 IPO used a modified **Dutch auction**, open to large and small investors alike, in which bidders named a price and quantity and a single clearing price was set from the bids. It did not go smoothly: the range was cut from $108–$135 to $85–$95 and the shares were priced at $85, raising $1.67 billion [The Register, 19 August 2004]. Few large companies have copied the approach since.
- **Direct listings and SPAC mergers**, described in *Alternatives to the Traditional IPO* below, reach the market with no book-building at all.

### Who gets the shares: institutions and retail

In a typical US IPO, most shares go to **institutional investors**. There is no legal minimum for retail investors; retail access usually comes through brokers that receive a small allocation from the underwriters, and IPO shares have traditionally been "reserved for wealthier brokerage clients and institutional investors" [CNBC, 2 July 2021]. That has been changing. Robinhood reserved **20% to 35%** of the shares in its own 2021 IPO for its customers [CNBC, 2 July 2021], and SpaceX's 2026 offering was reported to have used an institutional-to-retail ratio of 70:30.

In Europe, a deal can combine an institutional book with a separate retail subscription through participating banks or brokers, or it can be structured without a retail tranche. The prospectus or offer documents tell readers which countries and investors the deal covers and how retail orders are handled if demand exceeds supply. The presence of a retail tranche is a feature of the *offer*, not a consequence of being admitted to a European exchange. Hong Kong, by contrast, prescribes how much of a typical IPO must be available through the public subscription tranche and when shares can move to it from the institutional tranche [Bird & Bird, 2025].

### The lock-up

To limit the supply of shares hitting the market after the IPO, underwriters often ask founders, employees and other existing shareholders to sign a **lock-up agreement**. A term of **180 days** is common in US deals [Investor.gov, *Lockup Agreements*], but the agreement can release different blocks at different times or allow the underwriters to waive restrictions early. Separate securities-law restrictions and dealing rules can still limit sales after a contractual lock-up expires.

A lock-up expiry can make a large block of shares eligible for sale. Traders watch it for that reason, but eligibility is not an order to sell. Anthropic's public filing illustrated how far a deal can depart from a single 180-day deadline: it allowed certain employees and other holders to sell a portion on day one, then set out staggered releases for different groups, with some founder holdings locked up for a full year [*Business Insider*, 27 October 2026].

### Joining the index

A newly listed stock is not automatically part of the market indexes. As the *Indexes* chapter of Part II explains, a fund that fully replicates a benchmark will generally trade to reflect its new weights, while other trackers can use sampling or other methods. Inclusion can generate substantial demand around the effective date, but the size and price effect are not guaranteed.

Index providers set their own eligibility rules. The S&P 500 normally requires an IPO to have traded for at least **12 months** and to have positive earnings in its most recent quarter and over its most recent four quarters combined. In June 2026, S&P Dow Jones Indices decided against shortening the wait or making an exception based solely on market capitalisation [S&P Dow Jones Indices, *U.S. Indices Methodology* and 4 June 2026 announcement]. Nasdaq went the other way: its 2026 **fast entry** rule allowed qualifying large new listings to join the Nasdaq-100 after as few as **15 trading days**. SpaceX joined through that route; Nasdaq announced that Anthropic's fast entry would take effect on 21 December 2026, alongside the annual reconstitution [CNBC, 3 December 2026]. The same listing can therefore generate ETF rebalancing in one benchmark while remaining ineligible for another.

### A gallery of outcomes

| Company | IPO | Price and valuation | What happened |
|---|---|---|---|
| Amazon | May 1997 | $18 per share | An unprofitable online bookseller at IPO; became one of the most valuable companies in the world |
| Pets.com | Feb 2000 | $11 per share, raised $82.5m | Liquidated nine months later, shares at $0.19 |
| Google | Aug 2004 | $85 (Dutch auction, range cut from $108–$135), about $23bn | Priced below its hoped-for range; a long-term success |
| Facebook | May 2012 | $38 (range raised), $104.2bn | Broke issue within days; later far exceeded its IPO price |
| WeWork | 2019 (withdrawn) | $47bn private valuation, then talk of about $10bn | IPO pulled; SPAC listing 2021; bankrupt 2023 |
| Snowflake | Sep 2020 | $120 (above its raised range), $33.3bn | Doubled on day one, leaving roughly $3.75bn "on the table" |
| Rivian | Nov 2021 | $78 (range raised), $66.5bn, with almost no revenue | Worth more than Ford on day one; later fell far below its IPO price |
| CoreWeave | Mar 2025 | $40, below its $47–$55 range, deal cut | Weak book, then a strong rally within days |
| SpaceX | Jun 2026 | $135, about $1.77tn; $75bn base offering | Rose about 19% on day one; gross proceeds reached $85.7bn after the greenshoe |
| Anthropic | Nov 2026 | $83, about $1.5tn fully diluted; $81.34bn base offering | Record $93.54bn after the greenshoe; closed at $97.17 on its first day |

### What this means for exchange developers

On IPO day, a new instrument must already be in the reference data (see *Reference Data* in Part IV). It normally has no previous close. The venue's rules determine whether the offer price or another reference anchors the opening **price collars**, and what reference applies once trading begins. On some venues the first auction can be extended while the **indicative price** and imbalance are monitored and the underwriter signals readiness. The trading system must distinguish *admitted*, *accepting orders*, and *open for continuous trading*; they need not begin together. Market-data volumes on a hot IPO's first morning can be extreme.

> **Key idea:** Valuation models suggest a range; book-building tests what investors will pay for the offering; the exchange auction then finds the first trading price. Keep those numbers separate. A high opening price does not increase the proceeds, and a company valued at a trillion dollars has not raised a trillion dollars.

## Initial Listing Standards

Exchanges publish **initial listing standards**, the conditions a security and its issuer must meet before the exchange admits it. US exchanges offer different routes and standards. Nasdaq, for example, has Global Select, Global Market and Capital Market tiers. Typical US criteria include:

- **Minimum share price:** $4.00 is a common initial threshold, but not the only one.
- **Market value of publicly held shares:** a minimum aggregate dollar value for qualifying public holdings. Large or affiliated holdings and restricted shares may be excluded under the applicable definition.
- **Minimum number of round-lot shareholders** (holders of at least one standard trading unit, usually 100 shares): a floor on how widely the shares are already held, intended to ensure a genuine public market exists from day one rather than a handful of large holders.
- **Corporate governance requirements:** an independent board majority, an independent audit committee, and public financial disclosure obligations under the exchange's rules and the applicable securities laws.

(Exact numeric thresholds are revised periodically by each exchange and its regulator; treat the figures above as illustrative of the *kind* of requirement, not as current values to hardcode into any reference-data system.)

Meeting an applicable set of numerical criteria does not itself confer admission. The exchange also reviews the application against its governance and other qualitative criteria. That review is separate from any decision by an index provider to include the stock.

### Choosing a market in Europe

In EU law a **regulated market** is a specific type of trading venue, not a synonym for any venue subject to regulation. Euronext Paris's regulated market and **Euronext Growth Paris** are both operated by Euronext, but Growth is a **multilateral trading facility (MTF)** registered as an SME Growth Market. It has its own admission rules and typically uses a *listing sponsor*. Admission to an MTF does not by itself trigger the EU regulated-market prospectus requirement. An accompanying public offer may still require a prospectus; where it does not, the venue can require an admission or information document of its own [Euronext, *Choosing a Market*; EU Prospectus Regulation].

Take a French company planning its first public offer and admission to Euronext Paris's regulated market. It prepares a prospectus for the **AMF** and files a separate admission application with **Euronext**. The exchange checks matters such as the distribution of shares to the public, financial statements and whether the shares can be settled. The banks market the offer and build the book; the exchange publishes the admission and first-trading arrangements. If the company also wants admission to a German regulated market, the AMF can passport the prospectus, but the company still needs to apply to the German venue. One prospectus does not mean one admission, one ticker, or one order book [Euronext, *The IPO Journey* and *Harmonised Rulebook I*, Chapter 6].

The venue need not be in the issuer's own jurisdiction. In April 2024, Jersey-incorporated **CVC Capital Partners** chose Euronext Amsterdam. At the **€14** offer price Euronext reported a **€14 billion** market capitalisation and an offer size of about **€2 billion**, of which only **€250 million** was new capital for CVC. The distinction between company value, total offer size and cash going to the issuer matters just as much in Amsterdam as it does on Nasdaq [Euronext, 26 April 2024].

London has a similar choice of markets under separate UK rules. On the **Main Market**, a commercial-company applicant normally works with an FCA-approved *sponsor*. On **AIM**, the issuer works with a *nominated adviser* (Nomad), who assesses whether it is suitable for AIM and must be retained after admission. Documentation, public-float requirements and continuing obligations differ between the two routes. The market an issuer chooses determines far more than where its ticker appears [London Stock Exchange, *Compare markets for listing equity*].

## Continued Listing: An Ongoing Obligation

Initial listing standards get most of the public attention, but **continued listing standards** matter more to exchange system developers, because they generate ongoing, automated compliance monitoring rather than a one-time gate. A company that met every threshold at its IPO can fall out of compliance years later if its stock price declines, its market cap shrinks, or its public float narrows.

**US example: Nasdaq's minimum bid.** A closing bid below $1.00 for 30 consecutive business days normally triggers a deficiency notice. The issuer generally has 180 calendar days to regain compliance, typically by maintaining a closing bid of at least $1.00 for at least ten consecutive business days. Some issuers may qualify for an additional period; very low bids and certain prior reverse splits can lead to accelerated action. A **reverse stock split** (see *Corporate Actions* in Part IV) can help: consolidating ten old shares into one divides the share count by ten and multiplies the theoretical price per share by ten without adding value to the business. It does not guarantee the market will sustain that price. If the deficiency is not cured, Nasdaq can issue a delisting determination, which the issuer may ask a hearings panel to review [Nasdaq Listing Rules 5810 and 5815].

**European example: keeping the market orderly.** The Nasdaq dollar-price rule is not a model for European venues. On an EU regulated market, continuing obligations include periodic financial reporting and, under the Market Abuse Regulation, disclosure of inside information subject to the rules on delayed disclosure. Euronext can remove a security for grounds including serious non-compliance, insolvency, inability to maintain an orderly market, or the loss of adequate clearing or settlement arrangements. When Euronext acts on its own initiative under its harmonised rule, it gives the issuer an opportunity to respond and publishes the effective date and conditions, subject to national rules [Euronext, *Harmonised Rulebook I*, Rules 6103B and 6905].

**Suspension is not delisting.** A suspension interrupts trading without itself removing the admission. A delisting ends the admission on that venue; it does not by itself cancel the shares, close an investor's position, or end the company's reporting obligations. After a US delisting the shares may become eligible for OTC quotation, but that is not automatic. In either region, check what happens to the underlying security: it may still trade elsewhere, become hard to sell, or be exchanged or cancelled as part of a separate corporate action.

## Voluntary Delisting

Not all delistings are compliance failures. An issuer may seek removal after a **takeover**, to leave one venue while retaining admission elsewhere, or because it no longer wants the costs and obligations of a listing. The rules are not the same everywhere. Euronext normally requires a written request stating the grounds, then sets and publishes the effective date if the applicable conditions are met. On AIM a voluntary cancellation normally requires approval by at least 75% of the votes cast; exceptions apply. A shareholder vote, an offer to buy out minority holders, and an exchange's removal decision are different steps. Which ones are needed depends on the venue, jurisdiction and transaction [Euronext, *Harmonised Rulebook I*, Rule 6905; London Stock Exchange, *AIM Rules for Companies*, Rule 41].

For the exchange, the operational questions are: *When is the last trading session? What happens to unexecuted orders? How are trades already executed settled?* If the delisting accompanies a takeover, the corporate action determines whether holdings are converted to cash or acquirer shares. If the issuer simply leaves that venue, the exchange takes the instrument off its own market; it does not liquidate positions on behalf of investors.

## Alternatives to the Traditional IPO

The underwritten IPO described in *Before the Exchange*, where banks buy the offering and guarantee the company its proceeds, is not the only path onto an exchange.

**Direct listings.** In the classic **direct listing**, existing shares are admitted without new shares being issued, an underwriting commitment, or a fixed offer price. The venue may publish a reference price, but the first trade is set by its opening auction under the applicable first-day rules (see *Opening and Closing Auction* in Part II). Spotify's April 2018 and Slack's June 2019 NYSE listings are well-known examples. NYSE and Nasdaq also have rules for *primary* direct listings, in which the company sells new shares in the opening auction. In Europe, an issuer can likewise seek admission without an accompanying offer; on an EU regulated market, that still normally requires a prospectus unless an exemption applies.

**SPAC mergers.** A **Special Purpose Acquisition Company (SPAC)** is a shell company with no operating business that itself completes a conventional IPO, raising cash that is held in trust, with the explicit purpose of later merging with a private operating company to take it public. When the merger (a "**de-SPAC**" transaction) completes, the private company's shareholders receive shares in the (now renamed) public shell, and the target company is effectively listed without ever running its own IPO process. SPACs existed for decades as a niche structure but became a major share of total US listing activity in 2020–2021, before a wave of poor post-merger performance and increased SEC disclosure requirements sharply reduced the volume of new SPAC formations from 2022 onward. For exchange and reference-data systems, a de-SPAC transaction looks much like the symbol changes and delistings described in *Corporate Actions*, the shell's ticker and name are typically replaced by the operating company's (the surviving legal entity, and with it the company's **CIK**, the Central Index Key that identifies it in the SEC's filing system, is often the shell itself), but compressed into a single scheduled event that must be coordinated precisely across trading, clearing, and market data simultaneously.

> **Key idea:** Selling shares, admitting them to trading and keeping them on a market are different things. Follow the applicable law and venue rules at each step. When a listing ends, check separately what happens to the order book, to trades still awaiting settlement, and to the shares investors already hold.
