# How to Use This Book

The Participant Guide is about **taking part in the market**: understanding
the order book and the trading day, placing and managing every kind of order,
quoting as a market maker, running trading bots, reading your positions and
profit, and using the trading screens. It is written from the trader's seat.

| | |
|---|---|
| **Who it is for** | Students and traders, and instructors playing a participant in a class |
| **What it assumes** | You have finished the [Quick Start Guide](../../quick-start/00-front/010-how-to-use-this-book.md): you can start the exchange and connect a trader console |
| **What it leaves to other books** | Configuring symbols, risk limits and schedules ([Operator's Guide, Volume 2](../../operator-market/00-front/010-how-to-use-this-book.md)); wire formats ([Protocols and Clients](../../protocols-and-clients/00-front/010-how-to-use-this-book.md)); every command-line option ([Reference Manual](../../reference-manual/00-front/010-how-to-use-this-book.md)) |

## How the book is organized

| Part | What you learn |
|---|---|
| **I. Trading basics** | How an order book works, what each phase of the trading day does to your orders, and how you connect |
| **II. Orders** | The trader console, every order type and time in force, the risk controls that can refuse or halt your orders, combo orders, and the idea of implied orders |
| **III. Market making** | What a market maker does, quote obligations and lifecycle, and the market-maker bot |
| **IV. Automated trading** | The AI trader bots, and how they decide what to trade |
| **V. Positions and results** | Position tracking, average cost, realized and unrealized P&L, and your end-of-day statement |
| **VI. Front-ends** | TapeDeck, the Trading GUI, the Order Book Viewer and the Clearing GUI |
| **Appendix** | An FAQ on order types, saved orders, average cost and self-match prevention |

## Where to start

- **New to trading:** read Part I in order — especially
  [The Order Book](../part-1-trading-basics/020-the-order-book.md). Everything
  else builds on it.
- **Comfortable with markets:** start at
  [The Trader Console](../part-2-orders/010-the-trader-console.md) and
  [Order Types](../part-2-orders/020-order-types.md), and dip into the rest as
  questions come up.
- **Prefer exercises:** the [Training Guide](../../training-guide/index.md)
  covers the same ground as hands-on lessons and links back here for the
  explanations.

!!! tip "Who configures what"
    Many rules you meet as a trader — price collars, order-size limits,
    circuit breakers, the trading timetable, market-maker obligations — are
    set by the operator in the exchange's configuration. This book explains
    how they affect you; the Operator's Guide explains how they are set.
