# The black magic: what the formulas cannot tell you

The valuation gives a defensible range. What decides where in that range, or
outside it, the price ends up is not arithmetic:

- **Market mood and the IPO window.** When stocks are rising and recent IPOs
  have done well, investors queue up; after a market fall, the same company
  cannot be sold at any sensible price. Companies time their IPOs for an open
  *window*.
- **Fashion.** Sectors go in and out of favour, and the comparables multiple
  moves with them. A company valued at 10 times revenue one year may be worth
  4 times the next with no change in its business.
- **The story.** Investors buy a narrative about the future: a new market, a
  platform, a famous founder. A convincing story shows up as demand in the
  book, not as a change in the discount rate.
- **Anchoring.** Founders and venture investors anchor on the valuation of the
  last private funding round. Pricing below it (a *down round*) is painful for
  them, so they may set a floor that the market will not meet.
- **Conflicting incentives.** The bankers' fee is a percentage of the money
  raised, which favours a higher price. But their long-term business is with
  the institutional investors who buy IPOs, which favours a lower price and a
  pop. The company wants the most money; it also wants a successful first day.
- **The self-fulfilling pop.** Oversubscription creates unfilled demand, which
  creates the pop, which is reported as success, which creates demand for the
  next IPO.

`pm-valuation` represents these forces with a few labelled **heuristics**,
not finance theory. Investor interest levels and a hype factor move demand,
a coverage target sets the pricing rule, and a formula links coverage to the
expected pop. They show which way each force pushes, and how strongly
compared with the others. They do not forecast the first day. On EduMatcher
the opening auction does that, with real orders from real people.

!!! tip "Try it"
    Run `pm-valuation --case tornfalk`, press F5, then `b` to go back.
    Change only the investor interest and hype on page 9, press F5 again and
    `c` to compare. The valuation does not move at all, and the offer price
    stays at the maximum price, 105.00 SEK. But coverage falls from 11.92 to
    5.01 times, and the expected pop from 29.8% to 16.9%. That is the black
    magic, isolated.
