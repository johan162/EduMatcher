# How to Use This Book

!!! note "Learning objectives"
    After reading this book you will understand:

    - What an initial public offering (IPO) is, who takes part, and the steps from the decision to go public to the first trade
    - Why a sum of money today is worth more than the same sum later, and how interest rates, risk and discounting express that
    - How a company is valued from its future cash flows (a DCF) and from what investors pay for similar companies (comparables)
    - How a young company's forecast is built from its market (TAM, SAM), its customers and its costs
    - How scenarios and a Monte Carlo simulation show what the company might be worth, not just one number
    - What the offering document is (a prospectus in Sweden, an S-1 in the US), and how book-building turns a valuation into an offer price
    - How a Swedish IPO and a US IPO differ, and how to switch `pm-valuation` between them
    - Why the final price is part calculation and part judgement, and what goes wrong when it is too high or too low
    - How to use `pm-valuation`: the interview, the report, the PDF, scenario files and the hand-off to `pm-new-symbol`

This book is about **pricing a company before it is listed**. It teaches the
finance behind an IPO and the tool, `pm-valuation`, that turns a company
description into a valuation, an offer price and a report.

| | |
|---|---|
| **Who it is for** | Instructors and students who want to list a new, realistic company on an EduMatcher exchange, and anyone curious how an IPO price is reached |
| **What it assumes** | No background in investment banking or accounting. You should be able to start `pm-valuation`, which the [Quick Start Guide](../../quick-start/00-front/010-how-to-use-this-book.md) shows for the rest of EduMatcher |
| **What it leaves to other books** | Adding the priced company to the market ([Operator's Guide, Volume 2: Running a Market](../../operator-market/part-1-open-the-market/010-new-symbols.md)); the classroom exercise ([Training Guide](../../training-guide/280-ipo-valuation.md)) |

## How the book is organized

| Part | What you learn |
|---|---|
| **I. The finance of an IPO** | What an IPO is, the time value of money, what a company is worth, forecasting, the DCF, comparables, uncertainty, the IPO process and the limits of the formulas. Every idea is introduced with a small worked example you can check with a calculator |
| **II. Using `pm-valuation`** | Getting started, the interview, the live preview, the report, scenario files and listing the result, the options, and a field-by-field reference |

If you already know what a DCF and a book-build are, skip to
[Part II](../part-2-the-tool/070-getting-started.md).

The numbers in the worked examples are chosen to be easy to follow. Where a
section says *"in the Tornfalk case"*, the numbers come from the classroom
case `pm-valuation --case tornfalk`, so you can find them in the tool's own
report.

`pm-valuation` works in two **frameworks**: a Swedish IPO (the default:
amounts in SEK, a prospectus approved by Finansinspektionen, a listing on
Nasdaq Stockholm) and a US IPO (`--market us`: USD, an S-1 filed with the
SEC). Part I explains both; its examples are Swedish. A *billion* is 1,000
million, a Swedish *miljard* (not a *biljon*), written "bn".

## Where this book fits

This book is one of the four books of the Operator's Guide family. The
others are [Volume 1: Platform Setup](../../operator-setup/00-front/010-how-to-use-this-book.md),
[Volume 2: Running a Market](../../operator-market/00-front/010-how-to-use-this-book.md)
and [Volume 3: Gateways, Audit and Recovery](../../operator-gateways-and-recovery/00-front/010-how-to-use-this-book.md).
