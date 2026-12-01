# How to Use This Book

This is **Volume 1** of the Operator's Guide, which is about **running an
exchange**. The guide is split into three volumes that follow the life of an
installation; this volume gets the exchange installed, configured and
running.

| | |
|---|---|
| **Who it is for** | Instructors running EduMatcher for a class or a demonstration, and anyone operating an EduMatcher exchange |
| **What it assumes** | You have finished the [Quick Start Guide](../../quick-start/00-front/010-how-to-use-this-book.md): you have run the exchange, made a trade and deployed a configuration |
| **What it leaves to other books** | Running the trading day ([Volume 2: Running a Market](../../operator-market/00-front/010-how-to-use-this-book.md)); gateways, audit and recovery ([Volume 3](../../operator-gateways-and-recovery/00-front/010-how-to-use-this-book.md)); pricing an IPO ([IPO Valuation Guide](../../valuation-guide/00-front/010-how-to-use-this-book.md)); trading as a participant ([Participant Guide](../../participant-guide/00-front/010-how-to-use-this-book.md)); every configuration field and command option ([Reference Manual](../../reference-manual/00-front/010-how-to-use-this-book.md)); protocol formats ([Protocols and Clients](../../protocols-and-clients/00-front/010-how-to-use-this-book.md)) |

## The Operator's Guide at a glance

| Book | What you do with it |
|---|---|
| **Volume 1: Platform Setup** (this book) | Install, configure and start the exchange |
| [Volume 2: Running a Market](../../operator-market/00-front/010-how-to-use-this-book.md) | List symbols, schedule sessions, set risk controls, report, run the index and close the day |
| [Volume 3: Gateways, Audit and Recovery](../../operator-gateways-and-recovery/00-front/010-how-to-use-this-book.md) | Run the external gateways, keep the audit trail, watch the system and recover from a failure |
| [IPO Valuation Guide](../../valuation-guide/00-front/010-how-to-use-this-book.md) | Value a company and set an offer price before listing it |

## How the book is organized

| Part | What you learn |
|---|---|
| **I. Install and deploy** | Every installation mode, the container networking, every directory the system uses, the VM runtime image, and deploying TapeDeck, the Trading GUI and the Order Book Viewer |
| **II. Configure** | Writing, verifying, deploying and inspecting a configuration, the form-based Configuration GUI, and ready-made examples |
| **III. Run** | Starting, monitoring, restarting and shutting down the process set, and the operator console |
| **Appendix** | An FAQ on seed quotes, the scheduler, the participant allowlist, and where the configuration and data files live |

## A first class session, chapter by chapter

If you are preparing to run EduMatcher for a class, this route covers what
you need. Steps 1–3 and 5 are in this volume; steps 4 and 6 are in
[Volume 2](../../operator-market/00-front/010-how-to-use-this-book.md).

1. [Installation](../part-1-install-and-deploy/010-installation.md) — pick the
   mode that suits your room; the container mode is the usual choice.
2. [The Configuration Workflow](../part-2-configure/010-the-configuration-workflow.md)
   and [Example Engine Configs](../part-2-configure/040-example-configs.md) —
   choose or build the market your students will trade.
3. [Running the Exchange](../part-3-run/010-running-the-exchange.md) — start
   it, check it, and know what to do when a process fails.
4. [Session Scheduling and Auctions](../../operator-market/part-1-open-the-market/030-sessions-and-scheduling.md)
   and [Risk Controls](../../operator-market/part-1-open-the-market/040-risk-controls.md) — run the
   trading day and keep it orderly.
5. [The Admin Console and Exchange Commands](../part-3-run/020-admin-console-and-commands.md)
   — halt a symbol, cancel orders, disconnect a participant.
6. [Statistics and Reporting](../../operator-market/part-2-measure-and-close/060-statistics-and-reporting.md)
   and the [Log Operator Console](../../operator-gateways-and-recovery/part-2-observe-and-recover/050-log-console.md)
   — show the class what happened.

The [Training Guide](../../training-guide/index.md), chapters 00–19, is the
companion set of exercises for the same material.
