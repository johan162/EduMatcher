# References

The following sources were drawn upon in writing this document. 


**[1]** Harris, Larry. *Trading and Exchanges: Market Microstructure for Practitioners*. Oxford University Press, 2003. ISBN 978-0-19-514470-3.

The standard academic and practitioner reference for exchange mechanics and market microstructure. Covers order types, price-time priority, the order book, spreads, market makers, adverse selection, and much of the vocabulary in this document. Recommended as the primary companion text for anyone building exchange software.



**[2]** Hasbrouck, Joel. *Empirical Market Microstructure: The Institutions, Economics, and Econometrics of Securities Trading*. Oxford University Press, 2007. ISBN 978-0-19-530164-3.

A rigorous academic treatment of the order book and matching process. Covers the econometrics of market data, information in order flow, and the theory underlying price-time priority. More mathematical than [1] but an authoritative source on how order books actually behave in practice.



**[3]** Brealey, Richard A., Stewart C. Myers, and Franklin Allen. *Principles of Corporate Finance*. 13th edition. McGraw-Hill Education, 2020. ISBN 978-1-260-01390-0.

The leading corporate finance textbook, used in business schools worldwide. Covers equity, bonds, dividends, IPOs, cost of capital, and the relationship between primary and secondary markets. The source for concepts in Part I of this document (equity, bonds, how companies raise capital).



**[4]** De la Vega, Joseph. *Confusión de Confusiones* (written 1688). Translated by Hermann Kellenbenz. Harvard University Graduate School of Business Administration, Kress Library of Business and Economics, 1957.

The oldest known book about stock market trading, written in Amsterdam in 1688 by Joseph de la Vega, a Spanish-born Sephardic Jewish merchant. Describes, in dialogues, the practices of the Amsterdam VOC share market, including resting orders, market making, and speculative trading. A remarkable primary source demonstrating that many modern concepts are centuries old. The Kellenbenz edition includes a scholarly introduction providing historical context.



**[5]** Petram, Lodewijk. *The World's First Stock Exchange*. Translated by Lynne Richards. Columbia Business School Publishing, 2014. ISBN 978-0-231-16378-1. (Originally published in Dutch as *De bakermat van de beurs*. Uitgeverij Atlas Contact, 2011.)

The definitive modern history of the Amsterdam Exchange and the VOC share market. Covers the founding of the VOC (1602), the development of the first secondary market in shares, Isaac Le Maire's 1609 short selling campaign against VOC stock, the 1610 Amsterdam edict attempting to ban short selling, and the broader financial innovations that originated in 17th-century Amsterdam. Directly cited for the Le Maire material in this document.



**[6]** Lewis, Michael. *Flash Boys: A Wall Street Revolt*. W.W. Norton & Company, 2014. ISBN 978-0-393-24466-3.

A narrative account of the founding of IEX by Brad Katsuyama and colleagues, describing the practice of high-frequency trading, its effects on institutional investors, and the design of the speed bump as a countermeasure. The primary source for the IEX material in the *Speed Bumps* chapter of Part IV. Accessible to non-specialist readers; recommended as background reading for anyone working on exchange latency and fairness.



**[7]** U.S. Securities and Exchange Commission and Commodity Futures Trading Commission. *Findings Regarding the Market Events of May 6, 2010*. Joint Report. 30 September 2010.

The official regulatory investigation into the 2010 Flash Crash, which saw the Dow Jones Industrial Average fall approximately 1,000 points in minutes on May 6, 2010. Analyses the sequence of events, the role of automated trading, and the breakdown of circuit breakers. 

- **Available at:** https://www.sec.gov/news/studies/2010/marketevents-report.pdf



**[8]** U.S. Securities and Exchange Commission. *SEC Adopts T+2 Settlement Cycle for Securities Transactions*. Press Release No. 2017-68. 22 March 2017; and *SEC Finalizes Rules to Reduce Risks in Clearance and Settlement*. Press Release No. 2023-29. 15 February 2023.

The formal SEC announcements of the two most recent shortenings of the US settlement cycle: from T+3 to T+2, effective 5 September 2017, and from T+2 to T+1, effective 28 May 2024. Each release contains the rationale for the change and links to the amended rules.

- **Available at:** https://www.sec.gov/news/press-release/2017-68
- **Available at:** https://www.sec.gov/news/press-release/2023-29



**[9]** CME Group. *CME Group to Close Open Outcry Trading in Most Futures Pits*. Press Release. 4 February 2015. Available at: https://www.cmegroup.com

The formal announcement that CME Group would cease open outcry operations in most of its Chicago futures pits, transitioning those products to fully electronic trading. Marks the practical end of an era of physical floor trading that had defined futures markets for over a century.



**[10]** Michie, Ranald C. *The Global Securities Market: A History*. Oxford University Press, 2006. ISBN 978-0-19-928061-2.

A comprehensive scholarly history of securities markets worldwide from the 17th century to the present. Covers the origins of the NYSE and NASDAQ, the development of settlement practices, short selling regulation, and the transition from physical to electronic trading. Cited for historical facts about exchange foundations and the evolution of market structure.



**[11]** Goetzmann, William N., and K. Geert Rouwenhorst, eds. *The Origins of Value: The Financial Innovations that Created Modern Capital Markets*. Oxford University Press, 2005. ISBN 978-0-19-517571-4.

An edited volume of scholarly essays examining the historical development of financial instruments and markets. Includes detailed coverage of the Dutch East India Company, the Amsterdam Exchange, and the origin of tradeable shares, futures, and options. The chapter by Gelderblom and Jonker, "Amsterdam as the Cradle of Modern Futures Trading and Options Trading, 1550–1650," is particularly relevant to the Amsterdam material in the *Language of the Market* chapter of Part I.



**[12]** Natenberg, S. *Option Volatility and Pricing*. McGraw-Hill, 2nd edition, 1994. ISBN 978-1-55738-486-7.

The practitioner standard. Used as the internal training text at options market making firms for decades. Covers every significant multi-leg strategy, spreads, straddles, strangles, ratio spreads, butterflies, condors, with worked examples from first principles. It explains synthetic positions in depth: synthetic long stock (long call + short put at the same strike), synthetic short stock (short call + long put), synthetic calls and puts, and how put-call parity makes them equivalent. It explains why these constructions exist, delta hedging, volatility trading, arbitrage, not just what they are. The section on volatility spreads directly connects to why exchanges need to support combo orders natively.



**[13]** Hull, John C. *Options, Futures, and Other Derivatives*. 11th edition. Pearson, 2021. ISBN 978-0-13-693997-9.

The authoritative academic and practitioner reference for all derivatives. Chapter 12 covers trading strategies involving options in detail, spreads (bull, bear, box, butterfly), combinations (straddles, strangles, strips, straps), with numerical examples and payoff diagrams. The chapters on futures also cover calendar spreads and the basis. Hull grounds everything in put-call parity and arbitrage relationships, which is what makes synthetics work. More mathematical than Natenberg but more complete.



**[14]** *Oliver Gingold and "blue chip" (1923-1924):* The attribution of the first financial use of "blue chip stocks" to Dow Jones employee *Oliver Gingold* circa 1923-1924 is widely repeated in financial dictionaries (including Merriam-Webster). The reference used here comes from **Philadelphia University**, [Blue Chip term](https://www.philadelphia.edu.jo/academics/bnfarchive/uploads/bluechip.pdf). Note the $200/share figure attached to Gingold's original usage is a nominal 1923 dollar amount; it has no bearing on "blue chip" classification today and should not be read as a price threshold (see the discussion in *Before the Exchange*, Part I).



**[15]** *Edward Calahan and the stock ticker (1867):* Calahan, then working for the American Telegraph Company, demonstrated his stock ticker in New York in November 1867 and received U.S. Patent No. 76,157, "Improvement in Telegraphic Indicators", on 31 March 1868. See the patent itself, [US 76,157](https://patents.google.com/patent/US76157), the National Inventors Hall of Fame entry for [Edward A. Calahan](https://www.invent.org/inductees/edward-calahan), and [Edward A. Calahan](https://en.wikipedia.org/wiki/Edward_A._Calahan) on Wikipedia.



**[16]** *Mizuho Securities fat-finger incident (2005):* The December 2005 incident in which a Mizuho trader submitted an order to sell 610,000 shares at ¥1 rather than 1 share at ¥610,000 was extensively reported in media, e.g. [FinExtra - Mizuho sues TSE over 'fat finger' trade botch-up](https://www.finextra.com/newsarticle/16081/mizuho-sues-tse-over-fat-finger-trade-botch-up), [Guardian](https://www.theguardian.com/business/2005/dec/09/japan.internationalnews1). It has become a standard illustrative example in financial risk management literature. 

- Available at Guardian Newspaper: https://www.theguardian.com/business/2005/dec/09/japan.internationalnews1
- Available at FinExtra: https://www.finextra.com/newsarticle/16081/mizuho-sues-tse-over-fat-finger-trade-botch-up 


**[17]** Lovelock, Mendel, Wright. *An Introduction to the Mathematics of Money*. Springer Verlag, 2007. ISBN 978-0387-34432-4.

A personal favourite, because it quietly dismantles concepts you were certain you understood. Take interest: you think you know what it is? Probably not. At the very least you will come away knowing how the *effective interest rate* on a loan ought to be calculated, and why an effective rate of a few million percent is rather less alarming than it sounds. In the EU this figure must, by law, be quoted on every instalment-based payment, which has inspired businesses to develop a remarkable repertoire of entirely legal "tricks" for arriving at the lowest quotable number.



**[18]** U.S. Securities and Exchange Commission. *Decimalization of Equity Markets*. Phased implementation order, effective through April 2001. See also Bacidore, Battalio, and Jennings, "Order Submission Strategies, Liquidity Supply, and Trading in Pennies on the New York Stock Exchange," and related Rule 612 (sub-penny) rulemaking under Regulation NMS, 2005.

The formal record of the switch from fractional to decimal quoting in US equities. The source for the decimalization history and Rule 612 material in the *Tick Sizes and Fractional Ticks* chapter of Part II.



**[19]** U.S. Securities and Exchange Commission. *Tick Size Pilot Program*, approved as a national market system plan in 2015 and run from October 2016 to September 2018. Final assessment reports prepared for the SEC by academic and industry researchers.

The primary source for the Tick Size Pilot Program discussion in the *Tick Sizes and Fractional Ticks* chapter of Part II, including the pilot's design (control group plus three five-cent test groups across roughly 1,200 small-cap securities) and its mixed empirical findings.

- Available at: https://www.finra.org/rules-guidance/key-topics/tick-size-pilot-program
- Assessment report available at: https://www.sec.gov/files/TICK%20PILOT%20ASSESSMENT%20FINAL%20Aug%202.pdf
- Submission of Tick Size Pilot Plan: https://www.govinfo.gov/content/pkg/FR-2014-06-30/pdf/2014-15205.pdf 
- SEC Landing Page: https://www.sec.gov/data-research/tick-size-pilot-program/tick-size-pilot-data-resources 
- SEC Approval: https://www.sec.gov/files/rules/sro/nms/2015/34-74892-exa.pdf 



**[20]** U.S. House of Representatives, Committee on Financial Services. *Game Stopped: Who Wins and Loses When Short Sellers, Social Media, and Retail Investors Collide*. Majority Staff Report, June 2022.

The primary congressional record of the January 2021 GameStop episode, including the NSCC margin call to Robinhood and other brokers and the resulting trading restrictions. Cited in the *Clearing and Settlement* chapter of Part III.

- Available at: https://democrats-financialservices.house.gov/uploadedfiles/6.22_hfsc_gs.report_hmsmeetbp.irm.nlrf.pdf



**[21]** U.S. Securities and Exchange Commission and U.S. Commodity Futures Trading Commission, civil complaints against Samuel Bankman-Fried and FTX Trading Ltd., December 2022; U.S. Department of Justice, *United States v. Samuel Bankman-Fried*, S.D.N.Y., 2023 conviction.

The primary legal record of the FTX collapse, cited in the *Cryptocurrency and Digital Asset Venues* chapter of Part IV as an illustration of counterparty risk when matching, custody, and clearing are not institutionally separated.

- **Wikipedia:** https://en.wikipedia.org/wiki/Trial_of_Sam_Bankman-Fried
- **SEC:** https://www.sec.gov/news/press-release/2022-219 
- **CFTC:** https://www.cftc.gov/PressRoom/PressReleases/8638-22  
- **DOJ:** https://www.justice.gov/archives/opa/pr/samuel-bankman-fried-sentenced-25-years-his-orchestration-multiple-fraudulent-schemes



# Exchanges' Own Technical References

Publicly available technical specifications and documentation provide exact structural logic and algorithmic details for combo and implied/synthetic orders across major electronic matching engines.

## CME Globex Matching Engine & Implied Logic

CME Group provides open-access engineering wikis that map out their continuous multi-leg matching models.

* **Implied Orders Functionality:** To read the explicit state constraints, calculation boundaries, and engine generation rules for "Implied-In" and "Implied-Out" routing structures, visit the [CME Globex Implied Orders Documentation](https://cmegroupclientsite.atlassian.net/wiki/display/EPICSANDBOX/Implied+Orders).
* **Options-Specific Implied Generation:** For data regarding RFQ-triggered timers and second-generation restriction models, see the [CME Globex Implied Options Documentation](https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457327346/Implied+Options).
* **Algorithmic Match Priorities:** To inspect how implied quantities interact with Pro Rata or FIFO allocation passes when competing with outright resting orders, review the [CME Globex Matching Algorithms Reference](https://cmegroupclientsite.atlassian.net/wiki/display/EPICSANDBOX/CME+Globex+Matching+Algorithms).
* **Implied Orders:** CME Group, *Client Systems Wiki, Implied Orders* (overview of implied IN / implied OUT functionality, per-product enablement, and implied dissemination on MDP3): https://cmegroupclientsite.atlassian.net/wiki/ (search: "Implied Orders")


## Cboe US Options Complex Book Architecture

Cboe details its execution logic for multi-leg derivative allocations, net premium sorting, and atomicity verification.

* **Technical Specifications Library:** Access the complete engineering documentation library, covering binary order entry and auction layout parameters, via the [Cboe U.S. Options Technical Specifications](https://www.cboe.com/us/options/support/technical/).
* **Complex Book Fundamentals:** For a structural layout of multi-leg order handling constraints and leg ratio normalization, review the [Cboe Titanium Complex Order Basics](https://www.cboe.com/document/tech-spec/content/technical-specifications/cboe-titanium-u.s.-options-complex-book-process/complex-order-basics).
* **Complex Book Process Guide:** To dive into the complete structural manual—detailing Signed Values on the Complex Book (debit vs. credit), order sorting mechanisms, and Complex Order Auctions (COA)—view the comprehensive [Cboe Titanium Complex Book Process Document](https://www.cboe.com/document/tech-spec/document/technical-specifications/cboe-titanium-u.s.-options-complex-book-process).

## Intercontinental Exchange (ICE) Order Books

ICE manages highly nested energy and financial spreads that utilize synthetic order generation.

* **Implied Prices and Generations:** ICE's FAQ on implied prices, including the Sep/Oct/Nov multi-generation example used in Part II: [ICE Futures Implied Prices](https://www.ice.com/publicdocs/technology/Additional_Implieds_FAQ.pdf).
* **Market Data & Connectivity Controls:** For foundational parameters on data fields, systemic electronic metrics, and electronic volume calculations within the ICE infrastructure, refer to the [Intercontinental Exchange Connect User Guide](https://www.ice.com/publicdocs/Connect_Web_User_Guide_.pdf).

## NYSE Pillar (Equity Trading Platform)

The core documentation for understanding order behavior, priority categories, and amendment rules across the NYSE (New York Stock Exchange) platform

* Pillar is NYSE technology platform which enables members to access NYSE equities and options markets using standard protocols, [NYSE Pillar](https://www.nyse.com/trade/pillar)

* The structural and architectural details are broken down in the official NYSE [Pillar Functional Differences Guide](https://www.nyse.com/publicdocs/nyse/markets/nyse/Functional_Differences_NYSE_Pillar.pdf). This resource outlines how market collars, auction imbalances, and continuous trading interactions operate inside the core matching engine.

* [Order types Matrix (XLSX)](https://www.nyse.com/publicdocs/nyse/NYSE_Pillar_FIX_Gateway_Order_Type_Matrix.xlsx) supported by NYSE 



## Further Sources Cited in the Text

### Implied orders and spreads

* CME Group Client Systems Wiki, [Futures Implied Order Matching Priority](https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457096650/Futures+Implied+Order+Matching+Priority) (real orders before implied orders; tie-breaks between implied sources).
* CME Group Client Systems Wiki, [Side Effect Trading](https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457574695/Side+Effect+Trading) (implied matching triggered when the market enters a trading state).
* CME Group Client Systems Wiki, [MDP 3.0 – Implied Book](https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457422235/MDP+3.0+-+Implied+Book) (two-deep implied book dissemination).
* CME Group, [Treasury Futures Calendar Spreads](https://www.cmegroup.com/trading/interest-rates/files/treasury-futures-calendar-spreads.pdf), 2016 (spread buy/sell convention; leg-price assignment).
* Brendan Wilson, CME Group, [Liquidity in implied inter-commodity spread markets](https://www.cmegroup.com/articles/2023/liquidity-in-implied-inter-commodity-spread-markets.html), page dated 23 October 2024 (implied IN/OUT rules for ICS; undisseminated and locked/inverted implied quotes; outward rounding and who receives the rounding gain).
* Isaac Carruthers, [Inter-Commodity Spreads and Implied Pricing](https://texnology.com/quant.pdf), 2018 (outward rounding of implied prices; finer implied grids for ratio spreads).
* Eurex, [Matching principles](https://www.eurex.com/ex-en/trade/order-book-trading/matching-principles) (synthetic matching) and [Passive Liquidity Protection](https://www.eurex.com/ex-en/support/initiatives/archive/passive-liquidity-protection).
* CME press releases on implied functionality for Eurodollar calendar and butterfly spreads, [8 March 2004](https://mondovisione.com/media-and-resources/news/cme-to-add-new-eurodollars-on-globex-cme-to-add-new-eurodollars-on-globex-functi-2011124/) and [18 October 2004](https://mondovisione.com/media-and-resources/news/cme-launches-implied-butterfly-spread-functionality-for-electronic-trading-of-cm-2011124/).
* Chicago Mercantile Exchange Holdings Inc., [CME Acquires Liquidity Direct Technology, LLC](https://www.sec.gov/Archives/edgar/data/1156375/000119312504003298/dex991.htm), news release, 12 January 2004 (Eurodollar electronic share in 2003; January 2003 Globex spread-trading enhancement).
* M. N. Morano, I. West, K. Neumann (New York Mercantile Exchange), [US Patent 7,039,610: *Implied market trading system*](https://patents.google.com/patent/US7039610B2/en), filed 4 October 2001, granted 2 May 2006.

### Crude oil and negative prices

* CME Group, NYMEX Rulebook [Chapter 200: Light Sweet Crude Oil Futures](https://www.cmegroup.com/rulebook/NYMEX/2/200.pdf) (1,000 barrels; $0.01 tick).
* CME Clearing, [Advisory 20-152](https://www.cmegroup.com/notices/clearing/2020/04/Chadv20-152.html), 8 April 2020 (plan for a negative underlying in energy options), and [Advisory 20-160](https://www.cmegroup.com/notices/clearing/2020/04/Chadv20-160.html), 15 April 2020 (testing negative prices in the New Release environment).
* CFTC, [Interim Staff Report on NYMEX WTI Crude Oil Futures Trading around April 20, 2020](https://www.cftc.gov/PressRoom/PressReleases/8315-20), November 2020.
* Congressional Research Service, [Crude Oil Futures Prices Turn Negative (IN11354)](https://www.everycrsreport.com/reports/IN11354.html), 2020.
* CFTC press release [8432-21](https://www.cftc.gov/PressRoom/PressReleases/8432-21), 28 September 2021 (Interactive Brokers: negative-price handling failures).

### Market events, enforcement and statistics

* SEC and CFTC, [Findings Regarding the Market Events of May 6, 2010](https://www.sec.gov/news/studies/2010/marketevents-report.pdf), September 2010.
* SEC, [In the Matter of Knight Capital Americas LLC](https://www.sec.gov/litigation/admin/2013/34-70694.pdf), Release No. 34-70694, 16 October 2013.
* SEC Division of Economic and Risk Analysis, [Assessment of the Plan to Implement a Tick Size Pilot Program](https://www.sec.gov/files/TICK%20PILOT%20ASSESSMENT%20FINAL%20Aug%202.pdf), 2018.
* FINRA, [Rule 11892: Clearly Erroneous Transactions in Exchange-Listed Securities](https://www.finra.org/rules-guidance/rulebooks/finra-rules/11892).
* NYSE, [Opening and Closing Auctions fact sheet](https://www.nyse.com/publicdocs/nyse/markets/nyse/NYSE_Opening_and_Closing_Auctions_Fact_Sheet.pdf).
* Nasdaq, [Opening and Closing Crosses](https://www.nasdaqtrader.com/Trader.aspx?id=OpenClose) and [Closing Cross FAQ](https://www.nasdaqtrader.com/content/productsservices/Trading/ClosingCrossfaq.pdf).
* BMLL, [Into the Close: Unpacking U.S. Closing Auction Dynamics](https://www.bmlltech.com/news/market-insight/into-the-close-unpacking-u-s-closing-auction-dynamics-and-the-impact-of-the-russell-reconstitution), 24 June 2025 (2024 auction data).
* FINRA, [Rule 6121: Trading Halts Due to Extraordinary Market Volatility](https://www.finra.org/rules-guidance/rulebooks/finra-rules/6121).
* Federal Reserve Bank of St. Louis, [FRED series SP500](https://fred.stlouisfed.org/series/SP500) (S&P 500 closing levels, March 2020).
* S&P 500 intraday data for 16 March 2020, [StatMuse historical price query](https://www.statmuse.com/money/ask/what-was-the-lowest-price-of-the-sandp-500-on-march-16-2020) (low of 2,380.94).
* CME Group, [Record annual ADV of 28.1 million contracts in 2025](https://investor.cmegroup.com/news-releases/news-release-details/cme-group-reports-record-annual-adv-281-million-contracts-2025-6), 5 January 2026.
* Databento, [CME matching algorithms explained](https://databento.com/blog/cme-matching-algorithms-explained).
* Eurex, [T7 Functional and Interface Overview](https://www.eurex.com/resource/blob/304532/1fe112bacf6513a134ce9ce064d09cc5/data/T7-Functional-Interface-Overview.pdf) (Market Maker Protection limits).
* NYSE, [Enhancement to Reopening Process after LULD Trading Pauses](https://www.nyse.com/publicdocs/nyse/markets/nyse/NYSE_Group_LULD_12_testing.pdf), 2017 (auction collar widening in 5% steps).
* LULD Operating Committee, [Limit Up-Limit Down Plan](https://www.luldplan.com/) (price-band calculation, limit/straddle states and trading pauses).
* SEC, [Order approving Nasdaq Halt Cross price protections](https://www.federalregister.gov/documents/2025/02/10/2025-02386/self-regulatory-organizations-the-nasdaq-stock-market-llc-order-granting-approval-of-a-proposed-rule), Release No. 34-102336, 10 February 2025.

* Deutsche Börse, [Protective Mechanisms in Auctions](https://www.cashmarket.deutsche-boerse.com/cash-en/trading/Xetra/protective-mechanisms/protective-mechanisms-in-auctions) (Xetra volatility interruptions).

* CME Group, [Price Limits](https://www.cmegroup.com/trading/price-limits.html) (daily limits and limit expansion in agricultural futures).
* European Union, [MiFID II, Articles 17 and 48](https://eur-lex.europa.eu/eli/dir/2014/65/oj/eng); [Commission Delegated Regulation (EU) 2017/584](https://eur-lex.europa.eu/eli/reg_del/2017/584/oj/eng) (RTS 7, trading-venue systems and controls).
* U.S. Securities and Exchange Commission, [Exchange Act Rule 15c3-5](https://www.ecfr.gov/current/title-17/chapter-II/part-240/section-240.15c3-5) (risk management controls for brokers or dealers with market access).
* Cboe, [U.S. Equities FIX Specification](https://www.cboe.com/document/tech-spec/document/technical-specifications/cboe-titanium-u.s.-equities-fix-specification/) (FIX Drop port types and session recovery); Cboe Europe Equities, [ODROP Redundancy Guidance Note](https://cdn.cboe.com/resources/participant_resources/ODropRedundancyGuidanceNote.pdf) (independent sequencing and correlation across redundant feeds).
* Japan Exchange Group, [Daily Price Limits](https://www.jpx.co.jp/english/equities/trading/domestic/06.html), Tokyo Stock Exchange.
* China Securities Regulatory Commission, statements on the circuit-breaker mechanism, January 2016; Reuters reporting on its suspension, 7 January 2016.

* Deutsche Börse, [Market Model for the Trading Venue Deutsche Börse Xetra](https://www.cashmarket.deutsche-boerse.com/resource/blob/4942824/7f80f5406aab402eb2e5e2436ce0821a/data/T7_Release_14.1_-_Market_Model%20_Xetra.pdf) (section 9, the ACE volatility interruption model); Xetra Circular 080/21, *Amendments to the Rules and Regulations of the Frankfurter Wertpapierbörse* (introduction of ACE for ETFs and ETPs on 24 November 2021).

* LULD Plan Amendment 18, [Order approving the Eighteenth Amendment](https://www.federalregister.gov/documents/2019/04/17/2019-07637/joint-industry-plan-order-approving-the-eighteenth-amendment-to-the-national-market-system-plan-to), April 2019, in effect from 24 February 2020 (end of doubled price bands after the open, and for Tier 2 stocks above $3 before the close).

* SEC, [Order granting temporary exemptive relief from Rules 610(c) and 612](https://www.sec.gov/files/rules/exorders/2026/34-105656.pdf), Release No. 34-105656, 11 June 2026 (half-penny tick and 10-mil access fee cap postponed to November 2027); SEC, [Exemptive order of 31 October 2025](https://www.govinfo.gov/content/pkg/FR-2025-11-17/html/2025-19926.htm) (the first postponement).

* CTA/UTP SIP announcements on odd-lot quotes and the Best Odd Lot Order (activation 27 April 2026; odd-lot depth deferred to May 2028), e.g. [CTA Plan: Odd Lots](https://www.ctaplan.com/odd-lots).

* SEC, [Treasury Clearing Implementation](https://www.sec.gov/securities-topics/treasury-clearing-implementation) (compliance dates 31 December 2026 for cash and 30 June 2027 for repo).

* ESMA, [Consolidated Tape Providers](https://www.esma.europa.eu/esmas-activities/markets-and-infrastructure/consolidated-tape-providers) (selection of fairCT for bonds, EuroCTP for shares and ETFs, and Etrading Software for OTC derivatives).

* Euronext, [Euronext announces the success of the voluntary share exchange tender offer to acquire ATHEX Group](https://live.euronext.com/en/products/equities/company-news/2025-11-19-euronext-announces-success-voluntary-share-exchange), 19 November 2025.

* SEC, [SEC Charges New York-Based High Frequency Trading Firm With Fraudulent Trading to Manipulate Closing Prices](https://www.sec.gov/news/press-release/2014-229), press release 2014-229, 16 October 2014 (Athena Capital Research).

* Bank for International Settlements, ["Two defaults at CCPs, 10 years apart"](https://www.bis.org/publ/qtrpdf/r_qt1812x.htm), *BIS Quarterly Review*, December 2018 (Einar Aas and Nasdaq Clearing); FIA, ["Deconstructing a Default"](https://www.fia.org/marketvoice/articles/deconstructing-default), 27 November 2018.

* Wikipedia, [Initial public offering of SpaceX](https://en.wikipedia.org/wiki/Initial_public_offering_of_SpaceX); CoinDesk, [SpaceX prices shares at $135 in largest IPO ever](https://www.coindesk.com/markets/2026/06/11/spacex-prices-shares-at-usd135-in-largest-ipo-ever), 11 June 2026.
* CME Group, [CME Group to Permanently Close Most Open Outcry Trading Pits](https://www.cmegroup.com/media-room/press-releases/2021/5/04/cme_group_to_permanentlyclosemostopenoutcrytradingpitseurodollar.html), 4 May 2021.
* SEC, In the Matter of The NASDAQ Stock Market, LLC (Facebook IPO), Release No. 34-69655, 29 May 2013.
* CCP Global, [The Lehman Case](https://ccp-global.org/the-lehman-case) (LCH SwapClear close-out of Lehman's portfolio).
* ESMA, [Shortening the settlement cycle to T+1 in the EU](https://www.esma.europa.eu/esmas-activities/markets-and-infrastructure/shortening-settlement-cycle-t1-eu) (11 October 2027 transition date); Regulation (EU) No 909/2014 (CSDR) as amended by Regulation (EU) 2023/2845 (settlement discipline, cash penalties, buy-ins, book-entry form); Regulation (EU) No 648/2012 (EMIR) and Commission Delegated Regulation (EU) No 153/2013 (CCP margin periods, skin in the game).
* DTCC, [Continuous Net Settlement (CNS)](https://www.dtcc.com/clearing-services/equities-clearing-services/cns) (netting rate); SEC Regulation SHO, Rule 204 (close-out of fails to deliver).
* Bank for International Settlements, Committee on Payment and Settlement Systems, *Settlement Risk in Foreign Exchange Transactions* (the Allsopp report), March 1996 (Herstatt risk and payment versus payment).

### Persistence, replay and record keeping

* Martin Fowler, ["The LMAX Architecture"](https://martinfowler.com/articles/lmax.html), 12 July 2011 (input journalling and replication before processing; event sourcing; replay of inputs for diagnostics).
* European Union, Regulation (EU) No 600/2014 (MiFIR), Article 25(2) (trading venues keep order data for at least five years); [Commission Delegated Regulation (EU) 2017/580](https://eur-lex.europa.eu/eli/reg_del/2017/580/oj/eng) (RTS 24, maintenance of order data); [Commission Delegated Regulation (EU) 2017/574](https://eur-lex.europa.eu/eli/reg_del/2017/574/oj/eng) (RTS 25, accuracy of business clocks, Annex Table 1).
* U.S. Securities and Exchange Commission, [Rule 613 (Consolidated Audit Trail)](https://www.ecfr.gov/current/title-17/section-242.613).

### Option pricing and the growth of listed options

* Fischer Black and Myron Scholes, "The Pricing of Options and Corporate Liabilities", *Journal of Political Economy* 81(3), 1973, pp. 637–654; Robert C. Merton, "Theory of Rational Option Pricing", *Bell Journal of Economics and Management Science* 4(1), 1973, pp. 141–183.
* The Royal Swedish Academy of Sciences, [press release on the 1997 Prize in Economic Sciences](https://www.nobelprize.org/prizes/economic-sciences/1997/press-release/), 14 October 1997 (risk premia, Bachelier, and Fischer Black's part in the work).
* Howard Baker, [*50 Years of Exchange-Traded Options*](https://static.moaf.org/docs/Cboe%2050th%20Anniversary.pdf), Museum of American Finance, 2023 (Cboe's opening on 26 April 1973 with calls on 16 stocks, 911 contracts on the first day, puts from 1977, 13.6 million contracts a day in 2022).
* Donald MacKenzie, *An Engine, Not a Camera: How Financial Models Shape Markets*, MIT Press, 2006; Donald MacKenzie and Yuval Millo, "Constructing a Market, Performing Theory: The Historical Sociology of a Financial Derivatives Exchange", *American Journal of Sociology* 109(1), 2003 (calculators and Black's value sheets on the Cboe floor, convergence of prices to the model, the post-1987 skew).
* John C. Cox, Stephen A. Ross and Mark Rubinstein, "Option Pricing: A Simplified Approach", *Journal of Financial Economics* 7(3), 1979.
* Fischer Black, "How We Came Up with the Option Formula", *Journal of Portfolio Management* 15(2), 1989, pp. 4–8 (failing to solve the equation directly, and the route via Sprenkle's formula); David O. Forfar, [Fischer Sheffey Black, biography](https://mathshistory.st-andrews.ac.uk/Biographies/Black_Fischer/), MacTutor History of Mathematics, University of St Andrews, 2007 (Black's physics and applied mathematics degrees, the heat-equation link).

### IPO pricing and valuation

* Jay R. Ritter, [IPO Data](https://site.warrington.ufl.edu/ritter/ipo-data/), University of Florida (first-day returns, money left on the table, gross spreads).
* Aswath Damodaran, interview with The Acquirer's Multiple, 2024 (pricing versus valuing).
* Investor.gov (SEC), [Lockup Agreements](https://www.investor.gov/introduction-investing/investing-basics/glossary/lockup-agreements).
* SEC, [Regulation S-K Item 504: Use of Proceeds](https://www.ecfr.gov/current/title-17/chapter-II/part-229/subpart-229.500/section-229.504).
* European Union, [Prospectus Regulation (EU) 2017/1129](https://eur-lex.europa.eu/eli/reg/2017/1129/oj) and [Listing Act Regulation (EU) 2024/2809](https://eur-lex.europa.eu/eli/reg/2024/2809/oj); Bird & Bird, 2025 (Listing Act overview).
* Euronext, [Choosing a Market](https://www.euronext.com/en/listing/raise-capital/how-go-public/choosing-market), [The IPO Journey](https://www.euronext.com/en/listing/raise-capital/how-go-public/ipo-journey) and [Harmonised Rulebook I](https://www.euronext.com/en/regulation/euronext-regulated-markets), Chapter 6 (admission, continuing obligations and removal).
* Euronext, [CVC Capital Partners lists on Euronext Amsterdam](https://www.euronext.com/en/about/media/euronext-press-releases/cvc-capital-partners-lists-euronext-amsterdam), 26 April 2024.
* Financial Conduct Authority, [PS25/9: New rules for the public offers and admissions to trading regime](https://www.fca.org.uk/publications/policy-statements/ps25-9-new-rules-public-offers-admissions-trading-regime); London Stock Exchange, [Compare markets for listing equity](https://www.londonstockexchange.com/en/ipo-raise-capital/how-to-list-equity/compare-markets-listing-equity) and [AIM Rules for Companies](https://www.londonstockexchange.com/content/dam/lse/en_us/documents/rules-and-regulations/aim-rules-for-companies.pdf), Rule 41.
* Nasdaq, [Listing Rules 5810 and 5815](https://listingcenter.nasdaq.com/rulebook/nasdaq/rules/nasdaq-5800-series) (deficiency notices, compliance periods and hearings).
* Anthropic, [IPO pricing announcement](https://www.anthropic.com/news/anthropic-prices-initial-public-offering), 18 November 2026, and [IPO closing announcement](https://www.anthropic.com/news/ipo-close), 20 November 2026; CNBC, [pricing](https://www.cnbc.com/2026/11/18/anthropic-ipo-ai-offering-price.html), [Nasdaq debut](https://www.cnbc.com/2026/11/19/anthropic-ipo-ant-live-updates.html) and [Nasdaq-100 fast entry](https://www.cnbc.com/2026/12/03/anthropic-will-join-the-nasdaq-100-on-dec-21.html); *Business Insider*, [Anthropic's lock-up schedule](https://www.businessinsider.com/anthropics-stock-lockup-ipo-valuation-ant-dario-amodei-2026-10), 27 October 2026.
* BBC, [SpaceX IPO raised $10bn more than thought](https://www.bbc.com/news/articles/cgrk21wnvy9o), 15 June 2026 (over-allotment exercise).
* S&P Dow Jones Indices, [S&P U.S. Indices Methodology](https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-us-indices.pdf) (IPO seasoning, profitability rule); S&P DJI announcement, 4 June 2026.
* WeWork Companies Inc., Form S-1 registration statement, 14 August 2019.
* News coverage used for deal details: *Forbes* (Facebook, 17 May 2012; WeWork, 22 April 2019 and 7 November 2023), *The Register* (Google auction, 19 August 2004), CNBC (Snowflake, 15 September 2020; Robinhood, 2 July 2021; Rivian, 9 November 2021), CoreWeave press release and Reuters (27 March 2025), *Fortune* (SpaceX S-1, 20 May 2026).

### History and etymology

* Christopher Steiner, ["How the Nasdaq Got Hacked"](https://www.forbes.com/sites/christophersteiner/2012/08/30/how-the-nasdaq-got-hacked/), *Forbes*, 30 August 2012 (Thomas Peterffy's robot typist); see also his book *Automate This* (2012).
* Online Etymology Dictionary, [short](https://www.etymonline.com/word/short) ("sell short" attested by 1852) and [bear](https://www.etymonline.com/word/bear) (market sense from 1709, "bearskin jobber"; paired with "bull" from about 1720).
* Wyatt Wells, "Certificates and Computers: The Remaking of Wall Street, 1967 to 1971," *Business History Review* 74(2), 2000; Bank for International Settlements, ["The US paper crunch, 1967–1970"](https://www.bis.org/publ/qtrpdf/r_qt0712z.htm), *BIS Quarterly Review*, December 2007 (the paperwork crisis).
* Hendrik Bessembinder, "Trade Execution Costs and Market Quality after Decimalization", *Journal of Financial and Quantitative Analysis* 38(4), 2003.
* Richard Smitten, *Jesse Livermore: World's Greatest Stock Trader* (Wiley, 2001).

## Notes on Sources Not Cited Inline

Some facts in this book are well established in the financial literature but rest on secondary sources, such as an exchange's own publications, rather than on a single primary academic document. For example:

**Closing auction volume:** The share of daily volume executed in US closing auctions varies by year, instrument, and calendar (it spikes on index rebalancing days); the figures in the text are from BMLL's 2024 analysis cited above. See [The shifting dynamics of the NYSE Closing Auction](https://www.nyse.com/data-insights/nyse-closing-auction-dynamics-2023)


