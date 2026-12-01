# How to Use This Book

This is **Volume 3** of the Operator's Guide, which is about **running an
exchange**. This volume covers what happens at the edges of the exchange and
after the fact: operating the external gateways that participants connect
through, and finding out afterwards what happened, including recovering from
a crash.

| | |
|---|---|
| **Who it is for** | Operators who connect participants to an EduMatcher exchange, supervise it, and answer for what it did |
| **What it assumes** | A running exchange, as set up in [Volume 1: Platform Setup](../../operator-setup/00-front/010-how-to-use-this-book.md) |
| **What it leaves to other books** | Installing, configuring and starting the exchange ([Volume 1](../../operator-setup/00-front/010-how-to-use-this-book.md)); the trading day itself ([Volume 2: Running a Market](../../operator-market/00-front/010-how-to-use-this-book.md)); the wire formats a client programs against ([Protocols and Clients](../../protocols-and-clients/00-front/010-how-to-use-this-book.md)); every command option and configuration field ([Reference Manual](../../reference-manual/00-front/010-how-to-use-this-book.md)) |

## How the book is organized

| Part | What you learn |
|---|---|
| **I. Gateways** | Starting, configuring and troubleshooting each external gateway: ALF, BALF, CALF, RALF, the REST and WebSocket API gateway, and drop copy |
| **II. Observe and recover** | Persistence, the audit trail and replay, answering a dispute, the central log server and its console, the health monitor, the operator dashboard, and the Clearing and Audit GUIs |

## Where this volume fits

| Book | What you do with it |
|---|---|
| [Volume 1: Platform Setup](../../operator-setup/00-front/010-how-to-use-this-book.md) | Install, configure and start the exchange |
| [Volume 2: Running a Market](../../operator-market/00-front/010-how-to-use-this-book.md) | The trading day, from the first listing to the close |
| **Volume 3: Gateways, Audit and Recovery** (this book) | Gateways, the audit record, monitoring and recovery |
| [IPO Valuation Guide](../../valuation-guide/00-front/010-how-to-use-this-book.md) | Value a company and set an offer price before listing it |

## Reading routes

- **Connecting a participant.** The chapter for the gateway they use in
  Part I, and the matching specification in
  [Protocols and Clients](../../protocols-and-clients/00-front/010-how-to-use-this-book.md).
- **Something broke.** [Health Monitoring](../part-2-observe-and-recover/060-health-monitor.md),
  the [Log Operator Console](../part-2-observe-and-recover/050-log-console.md),
  then [Persistence](../part-2-observe-and-recover/010-persistence.md) for what
  survives a restart.
- **Someone disputes a trade.** [Answering a Dispute](../part-2-observe-and-recover/035-answering-a-dispute.md),
  then the [Audit Trail](../part-2-observe-and-recover/020-audit-trail.md) and
  [Audit Replay](../part-2-observe-and-recover/030-audit-replay.md).
