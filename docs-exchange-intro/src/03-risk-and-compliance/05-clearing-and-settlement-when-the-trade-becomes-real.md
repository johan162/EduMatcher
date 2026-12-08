# Clearing and Settlement, When the Trade Becomes Real


Matching an order creates a **trade agreement**, two parties have committed to exchange shares and money. But the matching is just the beginning. Before ownership actually changes hands, the trade must be **cleared** and **settled**. Many engineers initially believe that matching equals completion. In reality, matching, clearing, and settlement are three distinct processes with different institutions, different timelines, and different risks.

> **Key idea:** Matching creates an agreement. Clearing determines and guarantees obligations. Settlement transfers assets. All three must succeed before the trade is legally complete. Each involves separate systems and separate institutions.

```mermaid
sequenceDiagram
    participant ME as Matching Engine
    participant CCP as Clearing House (CCP)
    participant BCM as Buyer's Clearing Member
    participant SCM as Seller's Clearing Member
    participant CSD as Depository (CSD, e.g. DTC)

    ME->>CCP: Locked-in trade report (symbol, price, qty, both clearing members)
    Note over CCP: Novation: CCP becomes buyer to the seller and seller to the buyer
    CCP->>CCP: Net each member's trades per security
    CCP->>BCM: Margin requirement on net unsettled position
    CCP->>SCM: Margin requirement on net unsettled position
    Note over CCP,CSD: Settlement date: T+1 in the US
    SCM->>CSD: Deliver net shares owed
    BCM->>CSD: Pay net cash owed
    Note over CSD: DvP: shares and cash move together or not at all
    CSD->>BCM: Credit shares
    CSD->>SCM: Credit cash
    Note over BCM,SCM: Brokers then update their own customers' accounts
```

The diagram shows the CCP dealing only with **clearing members**. The end investor on each side appears only in its broker's books. Those books record what the broker owes each customer, while the CCP and the depository see only the broker's net totals.

## What Matching Creates

When the matching engine fills two orders, it creates a **trade record**, an agreement that Participant A will sell X shares to Participant B at price P. At this point:
- The shares have not moved.
- The money has not moved.
- The trade is an obligation, not a completed transfer.

Both parties are now **counterparties** to each other. If either defaults, fails to deliver the shares or fails to pay, the other party suffers.

## Clearing: Guaranteeing the Trade

**Clearing** is the process by which a third party, the **Central Counterparty Clearing House (CCP)**, steps between the buyer and seller and guarantees the trade will settle, even if one party defaults.

Through a legal process called **novation**, the CCP becomes:
- The seller to every buyer.
- The buyer to every seller.

After novation, Participant A no longer has a counterparty exposure to Participant B. They have a counterparty exposure only to the CCP. And Participant B has a counterparty exposure only to the CCP. Neither party needs to worry about the other's creditworthiness.

![Novation. Before: every pair of traders is exposed to each other, so six traders form fifteen bilateral exposures. After: each trader faces only the CCP, six exposures in total, and the CCP's net position is always zero because it is buyer and seller in equal amounts.](assets/clearing-novation-small.png)

This is transformative for market structure: it means participants can trade with strangers, people they have never met and know nothing about, with confidence that the trade will settle, because the CCP's creditworthiness is the only thing that matters.

**Major CCPs:**
- **OCC (Options Clearing Corporation):** Clears US listed equity options.
- **NSCC (National Securities Clearing Corporation):** The DTCC subsidiary that clears almost all US cash-equity trades. Its sister company DTC is the depository where they settle.
- **CME Clearing:** Clears futures and options on CME Group exchanges.
- **LCH:** LCH Ltd in London and LCH SA in Paris, both owned by LSEG. They clear interest-rate swaps (SwapClear), repo, cash equities and other products.
- **Eurex Clearing (Frankfurt):** Clears Eurex derivatives, Xetra and Frankfurt cash equities, repo and OTC interest-rate swaps.
- **Euronext Clearing (Rome, formerly CC&G):** Clears Euronext's cash equities and derivatives.
- **Cboe Clear Europe and SIX x-clear:** Pan-European equity CCPs.

Europe has one feature the US lacks. Several of its equity CCPs are **interoperable**. Two firms that trade on the same venue may each clear through a different CCP, and the CCPs then hold a link with each other and margin each other. In the EU, CCPs are authorised and supervised under **EMIR** (the European Market Infrastructure Regulation). UK CCPs that serve EU members must be recognised by ESMA, the EU's securities regulator.

## Netting: Why Clearing Shrinks Settlement

Novation also lets the CCP **net** obligations. A firm that bought 10,000 shares of a stock and sold 9,500 across hundreds of trades during the day does not settle hundreds of trades. It owes the CCP the cash for its net purchase of 500 shares, and nothing else. Because every trade now has the CCP on the other side, all of a member's trades in a security can be netted together, whoever the original counterparties were. This is **multilateral netting**.

A small example shows how much it removes. Three firms trade the same stock during the day:

| Trade | Buyer | Seller | Quantity |
|---|---|---|---|
| 1 | A | B | 1,000 |
| 2 | B | C | 1,000 |
| 3 | C | A | 800 |

Settled trade by trade, 2,800 shares would move in three deliveries. After netting, A has bought 1,000 and sold 800, so it receives 200. B is flat, and C has bought 800 and sold 1,000, so it delivers 200. One delivery of 200 shares replaces the three, and B, which was involved in two trades, has nothing to settle at all.

At scale, the effect is dramatic. DTCC reports that the NSCC's **Continuous Net Settlement (CNS)** system nets away about 98% of the value of the trades it clears each day. This is one of the main costs of moving to settlement on the trade date (T+0) or in real time: once trades must settle individually and immediately, there is no longer a day's worth of offsetting trades to net.

## Margin: The Clearing House's Protection

If the CCP guarantees every trade, how does it protect itself from losses if a participant defaults? The answer is **margin**, collateral that participants must post to cover their potential losses.

Margin is collected at two levels, and it is easy to confuse them. The **CCP margins its clearing members**, using its own risk model. A **broker or clearing member margins its own clients** under separate rules, such as US Regulation T for stock bought on credit or the exchange's rules for futures customers. The two amounts are generally different. A broker can never ask its clients for less than the law or the exchange requires, but it can ask for more, and it usually does.

**Initial margin** is collateral sized to cover the loss the CCP could suffer while closing out a defaulter's portfolio. The CCP typically estimates the worst likely move over the time needed to close out, often one to two days for exchange-traded futures and at least five days for OTC swaps, at a high confidence level of 99% or more. It is recalculated at least daily and, in volatile markets, intraday. For cash equities the CCP's exposure lasts only until settlement, so the NSCC charges its members margin on their *net unsettled* positions. This deposit, which the NSCC calls the member's required **clearing fund** deposit, is dominated by a value-at-risk charge. A stock that has already settled and been paid for carries no CCP margin at all.

**Variation margin** (also called **mark-to-market**) is the daily cash settlement of gains and losses on open derivatives positions. At the end of each trading day, and intraday if prices move sharply, positions are revalued at the current settlement price. If the price moved against you, cash equal to the loss is paid out of your account to the CCP. If it moved in your favour, you receive cash. The key point is that losses are realised in cash *each day* rather than accumulating silently. Worked example: you are long futures with a contract value equivalent to 10,000 shares, bought at $150. At the end of the day the settlement price is $145. Your variation margin debit is $5 × 10,000 = **$50,000**, transferred from your account to the CCP. The following day you start with a position valued at $145, not $150. Your total loss can of course keep growing day after day. Because every previous day's loss has already been paid in cash, what the CCP is owed but has not yet collected is limited to the move since the last mark. Initial margin exists to cover exactly that gap, plus the move during the close-out.

**Maintenance margin** is a concept from the broker–client and futures-customer relationship rather than from the CCP's dealings with its members. It is the minimum balance that a client's account must keep. If losses take the account below this level, the client receives a **margin call**: a demand to restore it, usually to the full initial level. A CCP does not use such a buffer with its own members. It simply demands each day, or intraday, whatever the current requirement is. In both cases, failure to meet the call results in the position being closed out (liquidated) by the broker or the CCP to recover the deficit.

Margin is especially important for derivatives (futures, options) where positions are leveraged and losses can exceed the initial investment. The most consequential demonstration of what happens when margin requirements are inadequate is the **2008 financial crisis**, and specifically the collapse of **Lehman Brothers** on 15 September 2008.

Lehman filed for bankruptcy with over $600 billion in liabilities [Federal Reserve Bank of New York, 2010]. A large portion of Lehman's derivatives exposure was in **OTC (over-the-counter) derivatives**, bilateral contracts negotiated directly between Lehman and individual counterparties, not cleared through a CCP. Many of these contracts did have collateral agreements. But the collateral was negotiated firm by firm, often posted with thresholds or delays, frequently included no initial margin at all, and was calculated by the two parties themselves, who often disagreed about the valuation. Nothing was novated, so there was no central counterparty with a complete view of who owed what. When Lehman defaulted, its counterparties discovered that the bilateral collateral was insufficient to cover their exposures. The resulting losses, uncertainty about who held what exposure, and the consequent freeze in credit markets contributed directly to the worst financial crisis since the Great Depression.

The contrast with exchange-traded and CCP-cleared derivatives is direct: CME Clearing required daily mark-to-market variation margin on all futures positions. Because Lehman had paid variation margin every day throughout the life of each position, and had also posted initial margin, CME was able to transfer and auction off Lehman's own positions within days. Lehman's posted collateral covered the cost, and other clearing members suffered no losses. The same story played out at a far larger scale in London: LCH's SwapClear service had to close out Lehman's interest-rate swap portfolio, some $9 trillion of notional exposure, and did so using only about 35% of the $2 billion of initial margin Lehman had posted [CCP Global, *The Lehman Case*]. The crisis is the strongest argument ever made in favour of mandatory central clearing for derivatives, a principle subsequently enshrined in the Dodd-Frank Act in the US (2010) and the European Market Infrastructure Regulation (EMIR, 2012), both of which require most standardised OTC derivatives to be cleared through authorised CCPs [BIS, 2019].

!!! note "**Historic Note: GameStop and the Margin Call Heard by Everyone, January 2021**"

    The clearest recent illustration that CCP margin is not a paperwork formality, but a real, immediate cash demand, came from an unlikely source: a heavily shorted video-game retailer. In the last week of January 2021, coordinated retail buying (organised substantially through the Reddit community r/WallStreetBets) drove GameStop's share price from under $20 at the start of January to an intraday peak above $480 on 28 January (before the 2022 four-for-one stock split), forcing hedge funds with large short positions to buy back shares at rapidly rising prices to limit their losses (a **short squeeze**), which pushed the price up further still.
    
    The part of the episode most relevant to this chapter happened not on any exchange's matching engine but at the clearing house. As retail brokerages' customer buy orders in GameStop and related stocks surged, the **National Securities Clearing Corporation (NSCC)**, the DTCC subsidiary described earlier as the CCP for US equities, recalculated the collateral each broker had to post against its net *unsettled* trades. This is the NSCC's required clearing-fund deposit, its form of initial margin. The requirement scales with position size and volatility, and both had exploded. At 5:11 a.m. Eastern on 28 January, Robinhood's clearing firm received its automated daily notice. It required a total deposit of about **$3.7 billion**, about $3 billion more than the roughly $700 million already on deposit, and the money was due by 10 a.m. The requirement had several components. The two largest were a **value-at-risk charge** of about $1.3 billion and an **Excess Capital Premium** of about $2.2 billion. The VaR charge and the smaller "core" charges added up to about $1.4 billion, which Robinhood had planned for. It had not modelled the premium, which the NSCC levies when a member's margin requirement is large relative to its own capital. At 9:11 a.m. the NSCC sent an updated notice that waived the premium entirely. This cut the requirement to about $1.4 billion and left a shortfall of about $734 million to cover by 10 a.m. Before the waiver came through, Robinhood had already decided to **restrict customers to closing positions only**, as several other brokers also did: customers could sell or close out existing holdings of GameStop and a handful of other names but could not open new ones, a restriction that lasted for several trading days. The decision provoked a US congressional hearing and lasting controversy about both retail brokers' risk management and the NSCC's discretion in setting and waiving margin charges.
    
    For exchange and clearing system developers, the episode shows sharply that the margin mechanics described above are not abstract. Margin is recalculated against real-time volatility and position size, at least daily and intraday when markets move. The resulting demand is due in cash within hours, not days. A broker unable to meet it has essentially no options that do not involve restricting its own customers' access to the market. The episode also connects directly to two other threads in this book. The first is the economics of payment for order flow (PFOF) and retail order flow, described in the *Smart Order Routing* chapter of Part IV: payment for order flow is precisely why brokers like Robinhood could offer commission-free trading to the retail participants at the centre of this event. The second is the borrow-and-locate mechanics of short selling described in Part I, since the underlying trigger was a short squeeze against exactly the kind of hard-to-borrow, heavily shorted positions described there. [US House Committee on Financial Services, *Game Stopped: Who Wins and Loses When Short Sellers, Social Media, and Retail Investors Collide*, staff report, June 2022 [20], Finding 1.]


## Clearing Members and the Clearing Hierarchy

Not all market participants have direct relationships with the CCP. The clearing infrastructure is organised in layers:

**Clearing members** are firms, typically large banks and broker-dealers, that have a direct legal relationship with the CCP. They post margin directly to the CCP and are responsible for every trade cleared in their name. European CCPs such as Eurex Clearing distinguish two kinds. A **general clearing member** (GCM) may clear for itself and for other firms. A **direct** (or individual) clearing member (DCM) clears only its own trades and those of its affiliates.

**Non-clearing members** and other clients are firms whose trades must be guaranteed by a clearing member. A hedge fund, for example, typically cannot be a clearing member of a CCP. Instead, it routes its trades through a **clearing broker** (usually a prime broker or futures commission merchant who is also a clearing member), who guarantees settlement to the CCP. The hedge fund posts margin to the clearing broker, and the clearing broker posts to the CCP. Regulators require clients' collateral to be kept **segregated** from the clearing member's own. Under EMIR, clients can choose an omnibus account shared with other clients or an individually segregated account. If the clearing member fails, the CCP tries to **port**, that is transfer, the clients' positions and collateral to another clearing member.

This hierarchy matters for exchange developers because the clearing system must track not just which firm traded, but which clearing member guarantees each trade. The risk layering determines who bears the loss if a participant defaults. If a client defaults, its own posted margin is used first, and its clearing broker must cover the rest. Only if the clearing member itself defaults does the CCP's **default waterfall** come into play, a fixed order in which resources are used up: first the defaulting member's own margin, then its contribution to the CCP's **default fund** (a pool every clearing member pays into), then a slice of the CCP's own capital (its "skin in the game"), and then the default-fund contributions of the surviving clearing members. Under EMIR, the skin in the game must be at least 25% of the CCP's minimum regulatory capital and must be used *before* the surviving members' contributions. If even these are exhausted, most CCPs can make **assessments**: capped cash calls on the surviving members. Beyond that come **recovery tools**, such as reducing the variation margin paid to members whose positions have gained, so that the CCP survives rather than fails. Understanding this chain explains why clearing brokers care so intensely about the credit quality and position size of their clients, and why clearing members watch each other so closely.

![The CCP default waterfall. Losses from a defaulting clearing member are absorbed from the top down; each layer is used only when the ones above it are exhausted. The surviving members' contributions are deliberately last among the prefunded resources, so that the defaulter and the CCP pay first.](assets/clearing-default-waterfall-small.png)

!!! note "When the Waterfall Is Used: Einar Aas and Nasdaq Clearing, September 2018"

    Default waterfalls are usually discussed in the abstract. In September 2018 one was used for real, in Stockholm. Einar Aas, an experienced Norwegian power trader who cleared his own trades as a direct member of Nasdaq Clearing, held a large spread position between Nordic and German electricity futures. When the two prices moved sharply apart, he could not meet a margin call on 10 September and was declared in default the next morning. Nasdaq auctioned his portfolio to a handful of other members; the close-out cost €114 million more than all the collateral Aas had posted. The waterfall then ran exactly as drawn above: Nasdaq's own €7 million slice of capital went first, and the remaining €107 million came out of the commodities default fund paid in by the *other* members, roughly two-thirds of the €166 million fund, which those members then had to top up within days. "My position was too big in relation to the market's liquidity," Aas said in a statement. Two lessons stand out. A CCP's margin model must charge extra for *concentration*, because a position that is easy to price can still be impossible to sell quickly. And mutualisation is real: firms that had never traded with Aas, and had no say in his position, paid for most of his loss. <br>&nbsp;<br>

    **References:** Bank for International Settlements, "Two defaults at CCPs, 10 years apart," *BIS Quarterly Review*, December 2018, https://www.bis.org/publ/qtrpdf/r_qt1812x.htm; FIA, "Deconstructing a Default," 27 November 2018.

!!! note "The Panic of 1907 and the Birth of the Lender of Last Resort"

    On 22 October 1907, depositors ran on the Knickerbocker Trust Company in New York after its president was linked to a failed attempt to corner the copper market. The run spread across the trust companies, call-money rates on the NYSE spiked above 100% annualised, and the exchange's president later recounted that the market came within hours of closing outright. There was no central bank. The crisis was contained largely because J. Pierpont Morgan organised the city's bankers to direct pooled liquidity to solvent-but-illiquid institutions, while the US Treasury deposited federal funds with the banks. Morgan arranged a money pool to keep the Stock Exchange open. On the night of 2–3 November he famously locked the presidents of the trust companies in his library until they agreed to fund a rescue of the weakest of them. The near-miss made the structural point unarguable: a financial system without an institutional liquidity backstop depends on the judgement, balance sheet, and mortality of individuals. Congress responded with the Aldrich–Vreeland Act (1908) and the National Monetary Commission, whose work led directly to the Federal Reserve Act of 1913. The margin spirals, circuit breakers, and CCP default waterfalls described in this Part are all, in a sense, institutionalised replacements for Morgan's library.<br>&nbsp;<br>

    **References:** Robert F. Bruner and Sean D. Carr, *The Panic of 1907: Lessons Learned from the Market's Perfect Storm* (Wiley, 2007) ISBN: 978-0470152638



## Delivery versus Payment (DvP)

**Delivery versus payment (DvP)** is the settlement principle that the transfer of securities and the transfer of cash happen simultaneously and conditionally: neither the securities nor the cash are released until both are available. This eliminates the risk of one party delivering while the other fails to pay.

The risk DvP is designed to eliminate has a name in financial history: **Herstatt risk**, after the 1974 failure of Bankhaus Herstatt, a small German bank. On 26 June 1974, German banking regulators withdrew Herstatt's banking licence at 3:30pm local time, after the close of interbank settlement in Germany but while the New York foreign exchange settlement was still open. Herstatt had already received Deutsche Mark payments from its counterparties in Germany but had not yet made the corresponding US dollar payments to banks in New York. Those New York banks had delivered value but received nothing, and the abrupt closure meant they never would. The losses and resulting settlement uncertainty froze parts of the interbank market for days [BIS Committee on Payment and Settlement Systems, 2003]. Herstatt risk, the risk that one leg of a settlement transfers while the other fails, is the foundational motivation for conditional settlement. Strictly, Herstatt was a foreign-exchange failure. Its direct cure is **payment versus payment (PvP)**: both currencies are exchanged simultaneously, which since 2002 has been done mainly through CLS Bank. DvP applies the same principle to securities settled against cash.

Without DvP, a seller might deliver shares and then find the buyer has defaulted before paying. DvP ensures atomicity: either both transfers happen or neither does.

## Settlement: The Actual Transfer

**Settlement** is the final exchange, shares move from the seller's custody account to the buyer's, and cash moves from the buyer's account to the seller's. After settlement, ownership has legally changed.

US equities currently settle on **T+1**, one business day after the trade date. The market previously operated on T+5 (paper certificates and bicycle messengers), moved to T+3 in 1995 and to T+2 in 2017 as settlement infrastructure was digitised, and moved to T+1 on 28 May 2024 [8]. Canada and Mexico moved at the same time. The EU harmonised on T+2 in 2014 under the Central Securities Depositories Regulation (**CSDR**). The EU, the UK and Switzerland plan to move to T+1 together on **11 October 2027** [ESMA, *Shortening the settlement cycle to T+1 in the EU*]. Europe's move is harder than America's. A US trade settles in a single depository (DTC) in a single currency. A European trade may settle through any of dozens of CSDs, in several currencies, often with cross-border custody chains.

Some instruments, including many money-market instruments and some US Treasury trades, already settle on the trade date (T+0). Same-day settlement shrinks the window in which a counterparty can fail almost to nothing. However, it requires that cash and securities be available at the moment of trading, and it gives up most of the netting described above.

## Failed Settlement

Not all trades settle on time. A **failed settlement** occurs when one party cannot deliver, the seller lacks the shares (perhaps their own purchase has not yet settled), or the buyer lacks the cash. Failed settlements create a cascading chain of problems, since other participants may be counting on receiving those shares to fulfil their own obligations.

**Buy-ins** are a remedy: if a seller fails to deliver shares, the shares are bought in the open market and the failing seller pays any extra cost. In the US, SEC Regulation SHO Rule 204 requires a clearing firm with a fail to close it out promptly, for short sales by the start of trading on the day after the settlement date, and the NSCC's CNS system has its own buy-in procedure. In the EU, CSDR has imposed daily **cash penalties** on failing participants since February 2022, collected by the CSD and passed to the party that was not delivered to. CSDR also provided for mandatory buy-ins, but these were never applied. The 2024 revision of CSDR turned them into a last-resort tool that the European Commission may switch on only if penalties fail to improve settlement efficiency. Buy-ins are relatively rare in liquid markets but are a meaningful operational risk in illiquid or small-cap stocks.

Where a CCP is involved, a fail is between a clearing member and the CCP, not between the original buyer and seller. In CNS, a short position that fails to deliver is simply carried forward to the next day's settlement, and the CCP's guarantee continues to protect the receiving member.

## Custody and Depositories

**Custody** refers to the safekeeping of securities on behalf of investors. Most investors do not directly hold share certificates, their broker holds shares in a nominee account at a **depository**. The depository maintains the master record of who owns what.

In the US, the **DTCC's Depository Trust Company (DTC)** is the central securities depository, it holds the vast majority of US equity shares. Most of them are registered in the name of DTC's nominee, Cede & Co. Electronic book-entry transfers between DTC accounts enable settlement without physical movement of certificates.

Europe has many CSDs rather than one. Euroclear runs the national CSDs of Belgium, France, the Netherlands, Sweden, Finland, and the UK and Ireland (CREST). Clearstream runs Germany's CSD, and Euronext Securities runs the CSDs in Oslo, Copenhagen, Milan and Porto. Euroclear Bank and Clearstream Banking in Luxembourg are the two *international* CSDs for Eurobonds and cross-border holdings. Most euro-area CSDs settle on **TARGET2-Securities (T2S)**, the Eurosystem's shared platform, which settles securities against central-bank money with DvP across borders.

Two routes led away from paper. In **immobilisation**, the certificates still exist but sit permanently in the depository's vault, and only the depository's records change. This was the main US route, and DTC still holds some certificates. In **dematerialisation**, there are no certificates at all, only electronic records. This is the European norm: CSDR requires securities traded on EU trading venues to be in book-entry form, for new issues from 2023 and for all of them from 2025. Either route is what made T+5→T+3→T+2→T+1 settlement possible. When settlement meant physically moving certificates, five days was genuinely necessary. With electronic records, same-day settlement is technically feasible.

## Average Price and P&L

Clearing and settlement determine what each participant owns. Brokers' and participants' own position-keeping and risk systems turn that into a **position** (how many units they hold, positive for long, negative for short) and its **Profit and Loss (P&L)**. A CCP itself calculates positions and margin, but it does not calculate a client's profit or loss.

The entry price of a position is its **volume-weighted average price**, the average price of your own fills weighted by quantity. Many systems, EduMatcher included, call it the position's **VWAP**, and accountants call it the **average cost**. If you buy 100 shares at $150 and then 50 more at $160, it is (100×$150 + 50×$160) / 150 = **$153.33**. Your break-even price is $153.33; selling above this generates profit, selling below generates a loss. Do not confuse this with the *market* VWAP: the average price of *all* trades in the instrument over a period, such as the trading day. That is the benchmark against which execution quality is judged: did you buy below the day's VWAP?

**Unrealised P&L** (also called **open P&L** or **mark-to-market P&L**) is the gain or loss on positions that have not yet been closed. If you hold 150 shares with a VWAP of $153.33 and the current market price is $160, your unrealised P&L is 150 × $160 − $23,000 (what the shares cost you) = $24,000 − $23,000 = **$1,000.00**. (Note that using the *rounded* VWAP, (160 − 153.33) × 150, gives $1,000.50: fifty cents of error created purely by rounding an intermediate value. Real P&L systems keep the exact total cost, or the VWAP at much higher precision, for exactly this reason.) It is "unrealised" because you have not yet sold and may not receive that price. Unrealised P&L is updated continuously as the market price moves.

**Realised P&L** is the gain or loss locked in by completed trades. If you sell all 150 shares at $160, your realised P&L becomes $1,000.00 and the position is closed to zero. Realised P&L does not change after the trade is done; it is a permanent record of what was earned or lost.

For exchange developers, the distinction matters because position monitoring systems must track both: unrealised P&L is what triggers margin calls and risk alerts in real time, while realised P&L is what flows into the official accounting records at end of day.

