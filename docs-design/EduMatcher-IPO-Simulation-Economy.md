# EduMatcher - IPO Allocation and Capital-Constrained Simulation Economy

Version: 1.0.0-design

Date: 2026-11-28

Status: **Design proposal; not implemented.** The configuration keys, commands,
accounting records and events described below are proposed contracts, not
features accepted by the current engine. Existing code takes precedence over
older design claims.

This document follows the purpose, current-state, contracts, release-boundary
and acceptance structure of the [Audit GUI design](./EduMatcher-Audit-GUI.md).
It records the discussion of finite trader capital, heterogeneous wealth,
initial IPO allocation, company floats and owner lock-ups, including the
mathematical and operational details needed before implementation.

## 1. Purpose and recommended decisions

A fresh simulated exchange should optionally start with an economically
coherent population: traders have finite capital, owners hold issued stock,
and a primary-market allocation transfers shares and cash before ordinary
exchange trading begins.

The intended sequence is:

> Generate and review the economy -> reserve IPO pledges -> allocate shares
> -> initialise durable accounts -> open secondary trading -> release owner
> lock-ups on the simulation calendar.

An IPO is not merely a convenient way to seed positive positions. It must
explain who owned the shares, who paid for them, where the money went, and
what funds and inventory remain available for the first trading session.

### 1.1 Decisions recommended by this proposal

| Question | Recommendation | Reason |
|---|---|---|
| Replace the current mode? | No. Add an explicit opt-in economy mode. | Matching/load exercises and existing strategies must retain their intended behaviour when it is disabled. |
| Initial wealth distribution? | Log-normal, initially `sigma = 0.9`, normalised to a specified total capital pool. | Continuous moderate inequality without an artificial rich/poor split. |
| Random draws or stable population? | Midpoint quantiles, shuffled across stable trader IDs using a recorded seed. | Small populations should not depend on accidentally drawing an extreme account. |
| Bound wealth? | Explicit minimum account size and maximum account share; report the resulting distribution. | Traders must be able to trade meaningful lots, without a single account dominating unintentionally. |
| Universal 49% float? | No. Retain it as a founder-majority preset; permit company overrides. | Tradable supply and ownership concentration are experimental variables. |
| First allocation mechanism? | Fixed offer price, binding funded quantity pledges, transparent pro-rata allocation. | Simple enough to explain, settle and reproduce. Price discovery is a later mechanism. |
| Issuance type? | First delivery sells existing owner shares. | This is the accounting interpretation closest to the discussion. It is not a primary capital raise. |
| Owner release? | Expiry permits selling; it does not force liquidation. | Eligibility and selling behaviour are different controls. |
| Time basis? | Durable simulation trading-day ordinal. | A 60-day lock-up must survive restarts and accelerated schedules. |
| Where are controls authored? | New top-level `simulation_economy:` in the engine YAML, optionally supplied by an existing `include:` file. | One validated and compiled source of economic truth. |
| Configuration helper? | Yes: a small planning CLI, not a second configuration system or a live balance editor. | Cross-field calibration and preview are more useful than dozens of independent flags. |
| Where are funds enforced? | Engine-authoritative account admission and settlement; AI-local sizing is advisory. | A funded economy must constrain every order path, not only cooperative AI clients. |

These are design recommendations. Values below are educational starting
points, not empirical claims about real wealth or IPO distributions.

### 1.2 Goals and non-goals

Goals:

- Explain the initial distribution of cash and shares.
- Make opportunity cost, portfolio sizing and funding constraints observable.
- Support heterogeneous traders without unintentionally removing liquidity.
- Reproduce allocations, rounding and restarts exactly.
- Study free-float scarcity, oversubscription, owner concentration and unlocks.
- Integrate with account snapshots, clearing, EOD reporting and audit evidence.
- Preserve the existing unfunded mode when the new feature is disabled.

Not in the first delivery:

- A legally realistic underwriting process, investor suitability or taxation.
- Dual-class votes, beneficial ownership or corporate governance simulation.
- IPO price discovery, discretionary institutional allocations or greenshoes.
- Interest, multi-currency FX, external financing or real brokerage integration.
- Fully realistic securities lending, recalls and settlement failures.
- A new GUI, an unrestricted runtime capital editor, or an entire economy model.

## 2. Audited current state and integration constraints

The preceding investigation ran 95 existing position-snapshot, AI-agent and
AI-order tests successfully. A focused runtime check of `noise-retail`
confirmed zero initial local holdings and allowances of 500 shares for both
BUY and SELL from flat. This verifies the existing symmetric share limit,
not a cash-funded account.

| Existing component | Observed behaviour | Design consequence |
|---|---|---|
| [AI risk](../src/edumatcher/ai_trader/risk.py) | `allowed_qty` limits absolute per-symbol positions and same-side outstanding quantity; `RiskSpec` has no capital field. | Retain share limits as additional controls; add portfolio buying power rather than pretending they already represent it. |
| [AI startup](../src/edumatcher/ai_trader/worker.py) and [order accounting](../src/edumatcher/ai_trader/orders.py) | Fresh local positions are empty; the worker requests engine position snapshots. Negative positions are supported. | IPO allocations must arrive through authoritative snapshots, not a private bot-side initial-position patch. |
| [Single-trader CLI](../src/edumatcher/ai_trader/main.py) | Selects ID, preset, symbols and seed, but not initial capital. | Do not introduce competing `--initial-capital` truth at every bot launch. |
| [Swarm configuration](../src/edumatcher/ai_trader/swarm_config.py) | Separately specifies population, strategy composition, symbol coverage and action-rate budget. | Economic account membership must reconcile with the actual launched population. Its rate budget is not a cash budget. |
| [Engine](../src/edumatcher/engine/main.py) | Allows opening shorts; new-order validation does not check cash funding. Optional symbol limits cap individual orders. | A long-only or margined regime is an explicit behavioural choice. All admission paths require integration. |
| [Engine configuration](../src/edumatcher/engine/config_loader.py) | Contains participants, symbols, optional outstanding shares, schedules, locale and MM policies. | Reuse identifiers and outstanding-share metadata rather than creating divergent registries. |
| [Configuration deployment](../src/edumatcher/config_deploy.py) and [artifact codec](../src/edumatcher/config_artifact.py) | Authored YAML is validated and compiled; runtime consumers use the deployed artifact. | Compile the economic section and refuse incompatible readers. Bots must not independently reread authoring YAML. |
| [Config includes](../src/edumatcher/config_include.py) | Existing authoring mechanism supports split engine configuration. | A large economy block can live in an included file without a new loader convention. |
| [Config generator](../src/edumatcher/config_gen/cli.py) | `pm-config-gen` already generates engine configurations. | Reuse it for initial engine scaffolding; the specialised tool plans economic relationships. |
| [Scheduler](../src/edumatcher/scheduler/main.py) | Has a local compressed-time clock for accelerated schedules. | Do not assume its clock is already a durable exchange-wide simulation date. |
| [Order persistence](../src/edumatcher/engine/persistence.py) | Persists resting orders and book state across process restarts. | A funded economy needs coordinated account/reservation recovery, not just saved orders. |
| [EOD settlement](../src/edumatcher/eod/settle.py) | Settles changes in mark-to-market P&L; roster opening balances affect reporting. | EOD balances are not existing real-time buying power. Do not double-book P&L into funded cash. |

Restoring an AI process against a running engine can adopt that engine's
positions. This does **not** establish that existing engine position state is
a durable, complete funded portfolio across every exchange restart. The new
account subsystem must specify and test that separately.

Related designs: [EOD settlement](./EduMatcher-EOD-Settlement.md),
[Clearing](./EduMatcher-Clearing.md),
[configuration generator](./EduMatcher-config-generator.md),
[configuration includes](./EduMatcher-Config-Include-Workplan.md), and
[valuation](./EduMatcher-valuation.md). The separate
[AI-company IPO valuation example](./ai-ipo.md) concerns valuation assumptions;
it is not an implemented exchange-allocation mechanism.

## 3. Economic model, identities and units

### 3.1 Accounts, owners and companies

The economic account is distinct from a transport connection. Initially use
one account per funded trader gateway, with an explicit mapping that can later
support multiple gateways sharing one account. Reconnecting or launching two
workers with the same gateway does not create more capital.

Each company has:

- An existing engine symbol.
- Total issued shares `N_s`, using `symbols.<symbol>.outstanding_shares`.
- One initial owner account in the first implementation.
- Offer price `P_s`, exactly convertible to that symbol's price ticks.
- Offered share quantity `S_s`, derived from the requested float.
- A lot size and an owner lock-up/release policy.

The owner initially holds all `N_s` shares. No matching order is required to
create this opening endowment. Genesis records establish the ownership.
Allocations subsequently transfer shares to funded traders.

An owner is an economic identity, not a new gateway role enum. If it later
trades, it must map to a configured, authenticated trading gateway. Ordinary
participant permissions still apply. ADMIN and monitoring gateways do not
receive wealth merely because they appear in the engine participant list.

### 3.2 Money and prices

Use a single settlement currency in the first delivery. Record its label and
the monetary scale. Do not imply that an existing engine locale automatically
defines a multi-currency accounting system.

- Cash ledger entries are exact integers at a declared accounting scale.
- Share and lot quantities are integers.
- Offer prices are authored as decimal strings and compiled to exact ticks.
- Distribution weights may use floating-point mathematics; final cash
  assignments are rounded and reconciled in integer accounting units.

The accounting scale must represent every supported price-tick notional
exactly. A two-decimal cash ledger cannot exactly debit a one-share trade at
a four-decimal price. First delivery chooses a common scale at least as fine
as all funded symbols' tick scales, and refuses unsupported or overflowing
notionals. Presentation may round to ordinary currency minor units; settlement
must not round each fill in a way that leaks money.

### 3.3 Conservation and wealth

For a secondary sale, ignoring explicitly modelled fees:

```text
buyer cash change + seller cash change = 0
buyer share change + seller share change = 0
sum of signed account positions in symbol s = N_s
```

Genesis introduces the specified initial cash endowment and issued shares.
Thereafter, no ordinary trade creates either.

With shorts, total positive positions can exceed `N_s`; negative positions
offset them. Signed-position conservation is not a claim that synthetic short
claims are newly issued corporate shares.

For mark prices `M_s`:

```text
equity_i = cash_i + sum_s(position_i,s * M_s)
gross_exposure_i = sum_s(abs(position_i,s) * M_s)
```

Total cash is conserved in a closed system, but total marked wealth can change
when market prices change. Keep the distinction visible in reports.

## 4. Heterogeneous trader capital

### 4.1 Alternatives and why log-normal is preferred

| Distribution | Appropriate use | Limitation |
|---|---|---|
| Equal | Strategy comparisons with identical endowments | Deliberately removes wealth heterogeneity |
| Uniform between bounds | Simple bounded test fixtures | Arbitrary shape; rich accounts are as common as modest ones within the range |
| Two-class 10%/90% | Explicit institutional/retail teaching experiment | Abrupt classes; results depend heavily on the chosen class gap |
| Log-normal | Baseline continuous wealth hierarchy | Tail needs calibration and finite-population inspection |
| Pareto | Heavy-tail/concentration stress scenario | A few accounts can dominate; theoretical moments may not exist for some parameters |
| Beta mapped to a cash interval | Bounded specialised experiments | Requires arbitrary cash bounds; more natural for fractions than wealth |

A 10% wealthy minority is an outcome to measure, not necessarily a separate
class to hard-code. Trader type and capital can be correlated in an explicit
institutional scenario later; they should be independent by default.

### 4.2 Definition and parameters

Let `Z` be standard normal, with CDF `Phi` and density `phi`.

```text
X = exp(mu + sigma * Z)
ln(X) ~ Normal(mu, sigma^2)
E[X] = exp(mu + sigma^2 / 2)
median(X) = exp(mu)
CV(X) = sqrt(exp(sigma^2) - 1)
```

`sigma` controls inequality, not total capital. `mu` controls the overall
unscaled level. If capital weights are normalised to a fixed total `T`, the
common factor `exp(mu)` cancels:

```text
w_i = exp(sigma * z_i)
C_i = T * w_i / sum_j(w_j)
```

Therefore expose `total_cash` and `sigma`, **not a redundant configurable
`mu`** in this mode. Setting `mu = 0` is a weight convention, not an assertion
that the typical trader owns one currency unit.

### 4.3 Deriving the richest-10% capital share

For the richest fraction `p`, the normal threshold is:

```text
z_p = Phi^-1(1 - p)
x_p = exp(mu + sigma * z_p)
```

Their fraction of expected total wealth is:

```text
S_top(p) = E[X * 1{Z > z_p}] / E[X]
```

The numerator is an integral:

```text
integral from z_p to infinity of exp(mu + sigma*z) * phi(z) dz
```

Complete the square in the exponent:

```text
sigma*z - z^2/2 = -(z - sigma)^2/2 + sigma^2/2
```

Consequently:

```text
E[X * 1{Z > z_p}]
  = exp(mu + sigma^2/2) * [1 - Phi(z_p - sigma)]

S_top(p)
  = 1 - Phi(z_p - sigma)
  = Phi(sigma - Phi^-1(1 - p))
```

For `p = 0.10`, `Phi^-1(0.90) = 1.2815515655`. At `sigma = 0.9`:

```text
S_top(0.10) = Phi(0.9 - 1.2815515655)
           = Phi(-0.3815515655)
           ~= 0.351 = 35.1%
```

The corresponding Lorenz curve, the wealth held by the bottom fraction `u`,
is:

```text
L(u) = Phi(Phi^-1(u) - sigma)
S_top(p) = 1 - L(1 - p)
```

This is a **population expectation**, not the exact share held by the ten
richest traders in one random sample of 100. Floors, caps, fixed overrides and
integer rounding also change it.

### 4.4 Numerical calibration

| `sigma` | Theoretical richest 10% share | 90th/10th percentile capital ratio |
|---|---:|---:|
| 0.7 | 28.0% | 6.0 |
| 0.8 | 31.5% | 7.8 |
| **0.9** | **35.1%** | **10.0** |
| 1.0 | 38.9% | 13.0 |
| 1.2 | 46.8% | 21.7 |

The percentile ratio is:

```text
Q(0.9) / Q(0.1)
  = exp(sigma * [Phi^-1(0.9) - Phi^-1(0.1)])
  = exp(2 * 1.2815515655 * sigma)
```

To target theoretical top-10% share `s`, solve:

```text
sigma = Phi^-1(s) + Phi^-1(0.9)
```

For `s = 0.35`, `sigma = 0.8962310991`, supporting the rounded starting
recommendation `0.9`. Do not expose both `sigma` and a top-share target as
independent authoritative fields. A CLI may translate one into the other and
show the calculation.

Other useful theoretical diagnostics:

```text
Gini = 2 * Phi(sigma / sqrt(2)) - 1
```

At `sigma = 0.9`, Gini is approximately `0.4755` and CV approximately `1.1171`.
They describe the uncapped distribution. Report measured finite-population
values separately.

The recommendation is moderate heterogeneity, not a claim that these values
are optimal or measured from real traders.

### 4.5 Sampling and reproducibility

Two supported population-generation modes:

1. **Midpoint quantiles, recommended baseline**

   ```text
   u_i = (i + 0.5) / n,  i = 0,...,n-1
   z_i = Phi^-1(u_i)
   w_i = exp(sigma * z_i)
   ```

   Sort eligible account IDs canonically, generate the weights, then shuffle
   their assignment with the recorded seed. Every population spans the curve;
   the seed determines who receives which wealth level.

2. **Independent random draws, sensitivity experiments**

   Draw `z_i` from standard normal using a versioned seeded generator.
   Inspect and bound the resulting population; do not assume it matches the
   population table.

For `sigma = 0`, weights are equal without evaluating extreme quantiles.
For a single eligible trader, that trader receives the pool subject to
feasible bounds; a 5% per-account cap is impossible.

Use separate deterministic random streams for wealth assignment, IPO
preferences, tie-breaking and owner schedules. Derive them from the scenario
seed and stable domain/identity labels using a specified digest, not Python's
process-randomised `hash()`. Adding a symbol should not reshuffle existing
wealth. Adding a trader intentionally changes the quantile population.

Seed alone is not sufficient archival reproducibility. Record generator and
algorithm versions, canonical inputs and the exact resolved assignments in
the immutable plan. Runtime uses the recorded integer values, not a new draw.

### 4.6 Floors, caps, overrides and exact totals

Let the funded trader pool be `T`. Each account has lower bound `l_i` and
upper bound `h_i`; a fractional cap `h_i = max_account_share * T` is measured
against this pool, excluding separate MM capital and owner sale proceeds.

Validate feasibility before generating:

```text
sum_i(l_i) <= T <= sum_i(h_i)
0 <= l_i <= h_i
```

A 5% cap requires at least 20 accounts unless some accounts have explicitly
different bounds. A floor must also leave enough capital for everyone.
Reject infeasible settings; do not silently loosen the cap.

For positive weights, find a common scale `lambda` such that:

```text
C_i* = min(h_i, max(l_i, lambda * w_i))
sum_i(C_i*) = T
```

The sum is monotonic in `lambda`, allowing a bounded numerical solve.
This bounded rescaling is not the same as clipping once and renormalising:
ordinary renormalisation can violate the cap again.

Explicit fixed account overrides:

1. Validate their amounts against bounds.
2. Deduct them from `T`.
3. Apply the weighted solve to the remaining accounts using the residual pool
   and their original absolute bounds.
4. Refuse an infeasible residual.

After solving, floor to integer accounting units and distribute remaining
units by largest fractional remainder, skipping accounts already at their
upper bound. Lower/upper bounds themselves must be exact accounting units.
Use a stable recorded tie-break. The final assignments must sum **exactly**
to `T`; overflow, non-finite weights and convergence failure are errors.

### 4.7 Worked finite-population example

Parameters:

```text
n = 100 traders
T = 100,000,000 currency units
sigma = 0.9
sampling = midpoint_quantiles
minimum_cash = 25,000
maximum_account_share = 0.05
maximum_cash = 5,000,000
no fixed overrides
```

Calculated before integer cash rounding:

| Diagnostic | Normalised midpoint weights | After bounded rescaling |
|---|---:|---:|
| Richest ten accounts' share | 34.4977% | 33.2024% |
| Smallest account | 66,311.61 | 67,622.89 |
| Largest account | 6,842,153.34 | 5,000,000.00 |
| Total cash | 100,000,000 | 100,000,000 |

The floor is inactive here. The cap removes part of the extreme tail and
redistributes it; it changes the top-decile share from the theoretical 35.1%.
Shuffling changes account identities, not these population totals.

For populations where `0.1*n` is not integral, preview reports the richest
`ceil(0.1*n)` accounts and labels the actual population fraction. Do not
mislabel the richest one of eight accounts as exactly 10%.

## 5. Capital, supply and participation must be calibrated together

### 5.1 IPO coverage

For symbol `s`:

```text
offer_value_s = S_s * P_s
pledged_value_s = sum_i(q_i,s * P_s)
subscription_ratio_s = sum_i(q_i,s) / S_s
```

For simultaneous offers, aggregate value coverage is:

```text
aggregate_coverage = total_pledged_value / total_offer_value
```

It is not the arithmetic mean of per-symbol subscription ratios. Aggregate
oversubscription can conceal an undersubscribed company.

If expected pledged capital is fraction `f` of the trader pool, a useful
planning estimate for target aggregate coverage `R` is:

```text
T ~= R * total_offer_value / f
```

Example: offered value 30 million, pledge fraction 0.60, target coverage 2:
`T = 100 million`. Actual coverage still depends on lot rounding, eligibility,
preferences and manual bids. The CLI reports the realised result; it does not
force every company's demand to hit a target after seeing the pledges.

### 5.2 Cash left after allocation

If all offered stock sells:

```text
remaining_trader_cash = T - total_offer_value
remaining_cash_fraction ~= 1 - f/R
```

For the example:

| Stage | Trader cash | IPO reservations | Available cash |
|---|---:|---:|---:|
| Genesis | 100 million | 0 | 100 million |
| Pledges accepted | 100 million | 60 million | 40 million |
| Allocation settled | 70 million | 0 | 70 million |

The seller-owner accounts receive 30 million. Cash has moved, not vanished.
The cash table excludes their balances. Cash retained by each individual
trader depends on its actual allocations.

The 1.5-2x coverage range and a 60% pledge fraction are initial experiment
settings. They are not mandatory market conditions or a promise of liquidity.

### 5.3 Market activity is not a wealth distribution

Control and measure separately:

- Number of participating accounts per symbol and their activity.
- Strategy composition and symbol coverage.
- Quote arrival rates, order sizes, spread and depth.
- Inventory available to sell and cash available to buy.
- MM funding, obligations and quoting participation.
- Capital concentration and concentration of allocated holdings.

A wealthy trader need not send more messages than a small trader. Scale
economic order sizes with capital and available liquidity, while keeping
activity governed by existing tempo and swarm action budgets.

Warn when the smallest account cannot afford several lots of any eligible
symbol, or when normal preset order sizes consume nearly its entire account.
Do not automatically replace strategy risk settings: expose the mismatch.

Also compare initial allocations with existing per-symbol share limits.
A large IPO position can exceed a bot's configured `max_position`, leaving
it unable to increase that position until it sells down. This is not solved
by allocating more cash. The operator must choose consistent share counts,
allocations and strategy limits, or deliberately run a liquidation-only
initial regime. Report such accounts before launch; never silently rewrite
their presets.

Measure spread, both-sided depth, time without a bid/ask, trades per simulated
minute, order rejection causes, capital utilisation and ownership
concentration. Thin books are a measurable outcome, not something inferred
from the top-decile wealth percentage.

## 6. Float, ownership and valuation

### 6.1 Requested float versus actual distributed stock

For requested float fraction `f_s` and lot size `L_s`:

```text
offered_lots_s = floor(N_s * f_s / L_s)
S_s = offered_lots_s * L_s
planned_float_s = S_s / N_s
allocated_float_s = allocated_shares_s / N_s
```

Require `0 < f_s <= 1` and at least one offered lot. Display any rounding
difference. Unsold shares remain with the owner; allocated float can be lower
than planned float.

In this model, "float" initially means shares allocated outside the initial
owner account, not a comprehensive regulatory definition of free float.
Later report owner holdings, unlocked owner inventory and other restricted
holdings separately. Unlocking shares does not itself transfer ownership.

### 6.2 Suggested company scenarios

| Scenario | Requested initial float | Experimental purpose |
|---|---:|---|
| Closely controlled | 20-30% | Scarcity and concentrated supply |
| Founder-majority | 40-49% | The original 51%-retention concept |
| Widely held | 60-80% | Broader initial distribution |

Use explicit company values first. Random company floats are optional later;
if added, record their resolved values rather than redrawing on startup.

With equal votes, retaining more than 50% of issued shares gives majority
voting control. Exactly 50% is not a majority. Dual-class shares and voting
agreements are outside this model.

An owner starting at 51% can sell only 1 percentage point before reaching
50%, and less than that if it must retain a strict majority. A separate
`minimum_retained_fraction` can constrain selling; setting it to zero permits
eventual sale of the entire holding. No hidden rule should preserve 51%.

### 6.3 Keep valuation coherent

Initial company market capitalisation is `N_s * P_s`; initial offered value
is `S_s * P_s`. Changing the float while holding `N_s` and `P_s` fixed changes
tradable supply and cash transferred, not initial total company valuation.

Existing configurations can contain very large outstanding-share counts.
Offering 49% of billions of shares to a few hundred modest accounts will
not yield the intended coverage. The planner must show this mismatch.

If an educational scenario uses scaled share counts, change the authoritative
symbol metadata coherently and report the resulting valuation. Do not keep a
realistic index share count while privately allocating a different total in
the economic ledger. Index weighting and corporate-action assumptions must
be reviewed when metadata changes.

### 6.4 Secondary sale versus primary issuance

First-delivery interpretation:

```text
before: owner holds N_s shares
sale:   owner transfers allocated shares, receives offer proceeds
after:  issued shares remain N_s; company receives no new cash
```

This is a fixed-price IPO-style **secondary offering**. It does not fund the
company's operations. The naming and reports must state that.

A later primary-issuance mode would instead create new shares, transfer
proceeds to a company treasury and dilute existing owners. It requires
pre/post-issue share counts and updated valuation/index metadata. A mixed
offer needs separate primary and secondary quantities. Do not implement
these implicitly behind the same `float_fraction` field.

## 7. IPO pledges and allocation contracts

### 7.1 Fixed-price book, not the opening auction

Offer prices are fixed and known before pledges. Bidders specify quantities,
not price limits; price discovery is deferred.

IPO allocation settles before the first ordinary `PRE_OPEN`. The existing
opening auction then handles secondary orders using funded accounts. IPO
allocations must not be injected as fake secondary trades merely to populate
position stores or set an auction price.

A synthetic first-run exercise may generate all pledges offline. An
interactive classroom book needs an authenticated pledge command and book
deadline; that is a later delivery, not an assumed existing gateway feature.

### 7.2 Automatic pledge generation

For account `i`, select pledge budget fraction `b_i`:

```text
B_i = b_i * C_i
0 <= b_i <= 1
```

Initially use a fixed default fraction with explicit per-account overrides.
A bounded Beta distribution is a reasonable later option for heterogeneous
fractions, but adds two shape parameters and is not required for R0.

Among the account's eligible companies, normalise non-negative preference
weights `v_i,s`:

```text
budget_i,s = B_i * v_i,s / sum_s(v_i,s)
pledged_lots_i,s = floor(budget_i,s / (P_s * L_s))
q_i,s = pledged_lots_i,s * L_s
```

Leave unused rounding cash available; do not exceed `B_i` to force one lot
in every company. Uniform eligible weights are a transparent baseline;
recorded per-account weights or seeded preferences support later experiments.

Uniform weights plus a common pledge fraction tend to give traders very
similar portfolio proportions, scaled by wealth. That is a controlled
baseline, not heterogeneous investment conviction. For more realistic demand,
author different eligible sets, weights and pledge fractions explicitly,
then inspect symbol coverage. Do not increase wealth inequality to compensate
for identical preferences.

Eligibility must align with the trader's intended symbols. Do not allocate
stock to a bot that can never manage or sell it without an explicit scenario
decision. Zero eligible companies means no automatic pledges and a visible
warning, not random fallback to all symbols.

Preferences use declared public scenario inputs, not future news or hidden
simulator true value. An informed-investor exercise must label that information
advantage explicitly.

### 7.3 Reservations and binding commitments

Every accepted pledge reserves `q_i,s * P_s`. Across concurrent IPOs:

```text
sum_s(IPO_reservation_i,s) <= available_cash_before_IPO_i
```

A pledge amendment reserves the additional funds atomically or leaves the
old pledge unchanged with an explicit rejection. Cancellation before the
deadline releases its reservation. After the book is frozen, pledges are
binding; settlement cannot fail merely because the bidder spent its cash
elsewhere.

First delivery uses offline plan rows as binding funded pledges. Future live
submission requires authenticated ownership, idempotent pledge IDs, revision
numbers, deadline ordering and recorded rejection reasons.

### 7.4 Pro-rata in whole lots

For company `s`, let accepted pledged lots be `b_i` and offered lots be `K`.
Let `D = sum_i(b_i)`.

- `D = 0`: allocate nothing; retain all offered shares with the owner.
- `D <= K`: allocate each pledge in full; retain `K-D` unsold lots.
- `D > K`: allocate proportionally.

For oversubscription, use exact integer arithmetic:

```text
base_i = (K * b_i) // D
remainder_i = (K * b_i) % D
remaining = K - sum_i(base_i)
```

Give one extra lot to the `remaining` largest remainders. Break equal
remainders by a versioned seeded ordering of stable account IDs, saved in
the plan. No allocation exceeds its pledge.

Example: ten lots offered, pledges of seven, five and four lots:

| Bidder | Pledge | Exact entitlement | Base | Remainder numerator | Final |
|---|---:|---:|---:|---:|---:|
| A | 7 | 4.375 | 4 | 6 | 4 |
| B | 5 | 3.125 | 3 | 2 | 3 |
| C | 4 | 2.500 | 2 | 8 | 3 |
| Total | 16 | 10 | 9 | | 10 |

The remaining lot goes to C. Small pledges may receive zero lots. Minimum
guaranteed allocations or retail priority pools are different allocation
rules and must not be silently added to pro-rata.

### 7.5 Undersubscription policy

First delivery's default is `allocate_subscribed`: settle valid pledges and
retain unsold owner inventory. An optional `require_full_subscription`
policy aborts the entire planned genesis settlement if any required company
fails coverage, preserving the all-company atomicity boundary.

Do not invent an underwriter that buys the shortfall without a funded account.
Reports identify unsold shares, actual float and failed coverage targets.
Whether unsold offered stock can later be sold follows the same owner lock-up
policy as retained stock in the first implementation.

### 7.6 Allocation settlement and opening cost basis

For each allocation:

- Debit buyer cash by exact allocated notional.
- Credit the owner by the same amount.
- Transfer the shares.
- Set the buyer's initial average acquisition cost to the offer price.
- Release the entire pledge reservation after applying the allocation.
- Record pledge, entitlement, rounding decision, allocation and cash legs.

For initial owners, record genesis cost basis at the offer price as an
explicit simulation convention. It is not their historical acquisition cost.
This makes subsequent owner P&L interpretable from the initial scenario mark.

IPO acquisition does not produce a trading gain. At the offer-price mark,
the buyer exchanges cash for equally valued stock.

## 8. Owner lock-ups and selling

### 8.1 Durable trading-day semantics

Genesis uses simulation trading-day ordinal zero. The first secondary trading
session is day one. With `freeze_trading_days = 60`, owner inventory is locked
through days 1-60 and becomes eligible before day 61 opens.

An ordinal advances once for a completed exchange trading day, not once per
process start or wall-clock date. Non-trading weekends/holidays do not count;
configured weekend trading sessions do count. A partially completed day that
resumes after a restart remains the same day.

The engine must persist and expose the ordinal, with an idempotent day-close
identity coordinated with the scheduler. The scheduler's accelerated local
clock is not sufficient on its own. Refuse missing or contradictory calendar
state; do not expire lock-ups based on elapsed process uptime.

Calendar-day expiry may be a later explicit alternative. It is not an alias
for trading days.

### 8.2 Eligibility versus policy

Unlocking changes restricted inventory to sale-eligible inventory. It does
not submit an order, release cash, transfer shares, or guarantee liquidity.

Proposed selling modes:

- `manual`: an authenticated owner gateway chooses orders.
- `scheduled`: a deterministic owner controller releases a bounded amount
  per day.
- `none`: the owner remains passive even after eligibility.

Scheduled mode specifies:

- Fraction of post-IPO owner inventory targeted for eventual sale.
- Minimum retained fraction of total issued shares.
- Maximum quantity made available to the controller per trading day.
- Execution urgency/style, including limits on aggressiveness.
- Whether unfilled daily quantity expires or carries into the remaining target.

First scheduled implementation uses a daily release fraction of the fixed
post-IPO owner inventory, rounded down to lots; unfilled quantities carry as
part of the remaining target, but cannot bypass the next day's outstanding
order cap. A final residual lot is released when the target is reached.

Release and order budgets must account for outstanding owner SELL orders,
otherwise repeated scheduling can oversell. Reduce the remaining target on
fills, not order submission.

The controller must respect funding, lock-up and retained-ownership limits
even if several gateways share the owner account.

### 8.3 Staggering and ownership outcomes

Company-specific 30/60/90-day lock-ups are useful starting scenarios.
Synchronised release is an explicit market-wide supply-shock experiment.
Staggered release is the baseline for isolating company effects.

Owner proceeds remain in the owner account. First delivery does not
automatically reinvest them into other IPOs or stocks. Owner purchases are
allowed only through funded ordinary orders where permissions permit.

Reports show owner share fraction before and after sales, unlocked inventory,
remaining sale target and whether equal-vote majority was lost.

## 9. Secondary-market capital enforcement

### 9.1 Optional modes and delivery gate

The destination supports:

| Mode | Meaning |
|---|---|
| Economy disabled | Existing unfunded behaviour, including existing short capability |
| Economy enabled, `long_only` | Purchases require cash; sales require unlocked owned inventory |
| Economy enabled, `collateralised_short` | Shorts are allowed under explicit collateral and leverage policies |

Do not imply that assigning initial capital alone constrains existing orders.
The initial usable funded release can be explicitly long-only; controlled
shorting is a subsequent release gate with its own tests. Until that gate
ships, requesting `collateralised_short` must fail validation, not silently
run unrestricted shorts or substitute long-only behaviour.

Cash-only, long-only genesis would cause buy-first behaviour. IPO allocation
avoids that for allocated traders by providing stock and remaining cash.
Zero-allocation accounts are still cash-only; report their number.

### 9.2 Long-only admission and reservations

```text
available_cash = ledger_cash - IPO_reservations - order_cash_reservations
available_shares_s = owned_shares_s - locked_shares_s
                   - outstanding_sell_reservations_s
```

BUY limit orders reserve their worst-case limit notional plus any configured
fees. SELL orders reserve owned unlocked quantity. Partial fills consume the
filled part and leave reservations for remaining leaves quantity.

Amendments acquire additional reservations before becoming effective;
failed amendments leave the original order and reservation intact.
Cancel/fill races release only actual remaining leaves. Duplicate commands,
executions and recovery replay cannot double-debit or double-release.

Market and unbounded stop-market orders need an enforceable maximum execution
price/notional bound. They cannot reserve against an indicative mid and then
execute above available cash. First funded delivery must either enforce an
explicit execution bound for those orders or reject them with a specific,
documented reason. Unsupported order types are a delivery limitation.

Icebergs reserve total executable quantity, not only visible quantity.
Stops reserve exposure when accepted, not only when triggered. Independent
orders reserve independently. Sharing reservations across OCO/bracket
alternatives requires proven engine-atomic mutual exclusion; otherwise use
conservative full reservation. Multi-leg and combo admission must evaluate
every leg and settle atomically or be explicitly unavailable in funded mode.

Do not assume tightly related existing order paths already share one risk
admission helper. Trace each before implementation.

### 9.3 Collateralised shorting: additional requirements

Short-sale proceeds must not become unrestricted spending power.
Use distinct ledger cash, restricted short proceeds and margin reservations;
buying power is not simply the positive cash balance.

The later shorting policy must define:

- Initial and maintenance margin.
- Gross-exposure/leverage limits across all symbols.
- Treatment of unfilled orders, short proceeds and closing trades.
- Mark-price sources, staleness and missing-price behaviour.
- Margin breach notifications and cancellation/liquidation priority.
- Negative equity and deterministic default handling.
- Whether a locate/borrow supply is modelled or shorts are explicitly synthetic.

A simple risk screen is `gross_exposure <= leverage_limit * equity`, with
positive equity required for new risk. This alone is **not** a complete margin
algorithm. Worst-case outstanding-order combinations, price changes and
collateral must also be considered.

Missing or stale marks block new risk with a visible reason; they must not
be treated as zero-priced exposure. Risk-reducing orders need a defined
separate policy. Full shorting delivery requires a dedicated margin contract,
not a few extra fields attached to the IPO allocator.

### 9.4 Market makers

MMs need explicit accounts outside the ordinary trader wealth pool. Options:

1. Funded cash plus a declared opening stock endowment transferred from owner
   shares, which changes IPO-available supply and must reconcile.
2. Funded participation in the offer, with a clearly reported allocation rule.
3. Later collateralised-short policy permitting two-sided quotes from flat.

For the first long-only implementation, use a separately declared owner-to-MM
genesis inventory transfer. It reduces the quantity available for IPO; its
shares are not also offered to traders. Record its funding/cost-basis
convention and the resulting owner retention explicitly.

The main offer formulas assume no MM inventory transfer unless stated.
If MM stock is supplied, keep the requested IPO fraction measured against total
issued shares: `S_s = floor(N_s * f_s / L_s) * L_s` still applies, but require
`S_s <= N_s - MM_transfer_s`. Display IPO fraction, MM fraction and retained
owner fraction separately. A requested 49% IPO plus a 5% MM transfer does not
retain 51% for the owner. A planner must reject excess combined supply rather
than silently shrink the IPO.

MM quote seeds and subsequent quote updates must reserve funded exposure
before activation. Existing required MM seeds can conflict with an empty
or unfunded startup: resolve this during planning, not after the engine
publishes quotes. An explicit unlimited-MM exemption is a different,
labelled stress mode and not the default funded economy.

## 10. Genesis, persistence and recovery

### 10.1 State machine

| State | Allowed action | Opening gate |
|---|---|---|
| `UNINITIALISED` | Inspect deployment; build offline plan | Closed |
| `PLANNED` | Review immutable funded pledges and allocations | Closed |
| `COMMITTED` | Accounts and genesis allocations durably installed | Closed until recovery and projections reconcile |
| `READY` | Funded snapshots available; start normal pre-open | May open |
| `ACTIVE` | Ordinary funded trading and scheduled unlocks | Normal session rules |

Do not use "first time this process runs" as the trigger. Genesis is keyed by
a durable `scenario_id` and plan digest. Automatic application requires an
explicit configured `on_empty_state` policy and a genuinely empty economic
and relevant trading state. The recommended first delivery is explicit
offline installation while the engine is stopped.

### 10.2 Transaction boundary

First delivery commits the entire multi-company genesis in one authoritative
account-store transaction:

- Scenario identity and resolved plan digest.
- Trader cash endowments.
- Owner issued-share endowments.
- Explicit MM transfers, if any.
- Accepted funded pledges and pro-rata decisions.
- Cash/share allocation legs and released reservations.
- Opening positions/cost basis and day ordinal.
- Durable outbox records for downstream projections.

A failure before commit leaves no partly allocated economy. After commit,
recovery republishes unacknowledged outbox entries idempotently. Publication
to several buses/stores is not a single database transaction.

Engine position snapshots, clearing and reporting must adopt the committed
opening baseline and watermark before `READY`. IPO events are a separate
record type, not ordinary order executions. Downstream consumers cannot
infer missing opening balances from later fills.

### 10.3 Recovery rules

- Same scenario and same committed plan: load state; never mint capital again.
- Same scenario with different genesis parameters: refuse startup/application
  with a mismatch explanation.
- Missing genesis record with non-empty trading/account state: refuse; do not
  infer that a new IPO is safe.
- Corrupt/incomplete state: fail closed; restore a verified backup or use an
  explicit recovery procedure.
- A bot starting late reads current balances, reservations and positions,
  not the original plan's opening values.
- Account and resting-order recovery reconcile reservation IDs before order
  acceptance or MM-seed activation.

Live fills also need a durable atomic boundary across both trade legs,
account updates and recoverable execution publication. A separate allocator
SQLite transaction does not make the existing matching engine cash-safe.
Choose and test the engine's journal/checkpoint integration before enabling
funded continuous trading; no success-shaped account fallback is acceptable.

### 10.4 Configuration changes and resets

Genesis-affecting fields are immutable after commit. Changes to wealth,
membership, offer prices, issued shares or initial float require a new
scenario, not a redeploy that reinitialises existing accounts.

First delivery has no hot economic-policy reload. A policy change requires
an explicit stopped-engine migration that checks outstanding orders and
records its effective day/revision, or a new scenario.

Reset must be a separate operator action with explicit confirmation,
backup and coordinated clearing/audit/EOD handling. The planning CLI has
no `--force` switch that deletes economic state. Reusing today's wall-clock
date after reset must not merge a new scenario into old EOD baselines.

## 11. Configuration ownership and proposed schema

### 11.1 New top-level section: yes

Use `simulation_economy:` rather than a broad `simulation:` block that could
be confused with the independent news/value simulator.

The section owns the account population, genesis mechanism, capital
distribution, offering/owner policies and funded trading mode. Existing
sections remain authoritative for:

| Existing source | Continues to own |
|---|---|
| `symbols:` | Symbols, tick scales, outstanding shares, venue order controls |
| `participants:` | Gateway IDs, authentication/roles and permissions |
| Existing schedule/locale | Session timing and exchange calendar context |
| Swarm/preset files | Strategy, tempo, composition and intended symbol coverage |
| Market simulator config | News/value dynamics |

Compile an explicit cross-reference between these sources during planning.
Do not let an account selector silently pick every `TRADER` gateway, because
that can fund owners or manual desks unexpectedly.

Large authoring files can use:

```yaml
include:
  - economy.yaml
```

The included file contains `simulation_economy:` as an ordinary top-level
mapping under existing include semantics. It is not loaded independently by
runtime AI clients.

### 11.2 Illustrative authored configuration

The following is a **proposed schema fragment**, not currently deployable.
The referenced symbols and gateways must exist in the surrounding config.
The eight-account example intentionally uses a 25% concentration cap; a
5% cap would be infeasible.

```yaml
simulation_economy:
  enabled: true
  schema_version: 1
  scenario_id: classroom-ipo-001
  seed: 844021561
  currency: USD
  accounting_decimals: 4
  genesis:
    application: explicit_offline
  calendar:
    lockup_basis: trading_day_ordinal
  population:
    trader_accounts: [AI001, AI002, AI003, AI004, AI005, AI006, AI007, AI008]
    capital:
      total_cash: "100000000.0000"
      distribution: lognormal
      sampling: midpoint_quantiles
      sigma: 0.9
      minimum_cash: "25000.0000"
      maximum_account_share: 0.25
      fixed_cash_overrides: {}
  ipo:
    mechanism: fixed_price_secondary
    allocation: pro_rata_largest_remainder
    undersubscription: allocate_subscribed
    pledges:
      source: generated
      default_budget_fraction: 0.60
      preference_mode: uniform_eligible
      account_overrides: {}
    companies:
      ALFA:
        owner_account: OWNER_ALFA
        owner_gateway: OWNER01
        offer_price: "10.00"
        float_fraction: 0.49
        lot_size: 1
        lockup:
          freeze_trading_days: 60
        selling:
          mode: manual
          target_fraction_of_post_ipo_holding: 1.0
          minimum_retained_fraction: 0.0
      BETA:
        owner_account: OWNER_BETA
        owner_gateway: OWNER02
        offer_price: "20.00"
        float_fraction: 0.26
        lot_size: 1
        lockup:
          freeze_trading_days: 90
        selling:
          mode: scheduled
          target_fraction_of_post_ipo_holding: 0.30
          minimum_retained_fraction: 0.51
          daily_release_fraction_of_post_ipo_holding: 0.01
          execution_style: passive_limit
    account_symbol_eligibility:
      AI001: [ALFA, BETA]
      AI002: [ALFA, BETA]
      AI003: [ALFA, BETA]
      AI004: [ALFA, BETA]
      AI005: [ALFA, BETA]
      AI006: [ALFA, BETA]
      AI007: [ALFA, BETA]
      AI008: [ALFA, BETA]
  trading:
    funding_mode: long_only
    fees: none
  market_makers:
    accounts: []
```

For this example, set surrounding authoritative metadata to
`ALFA.outstanding_shares = 4000000` and
`BETA.outstanding_shares = 2000000`. Offered values are 19.6 million and
10.4 million, totalling 30 million. Uniform equal-value preferences pledge
approximately 30 million to each company: coverage is approximately 1.53x
and 2.88x, not 2x per company. Lot rounding can reduce those pledges slightly.

BETA initially retains 74%. Selling 30% of that holding leaves 51.8% of all
issued shares, satisfying the 51% retention floor. The maximum sale fraction
is `23/74 ~= 0.31081`. Changing its target to 0.50 would leave 37% and must be
an **error**, not silently shrink the target. Section 14 tests that conflicting
variant. These proportions assume full IPO allocation and no additional owner
orders outside the declared target.

No MM accounts are funded in the fragment. A surrounding configuration with
MM gateways/seeds requires explicit funded MM entries and inventory sources,
or removal of the MM assumptions. The planner must not ignore them.

### 11.3 Control catalogue and mutability

| Control family | Fields / meaning | Validation or boundary |
|---|---|---|
| Mode/provenance | Enabled, schema version, scenario ID, seed | Explicit opt-in; immutable identity |
| Accounting | Currency, accounting decimals | Exactly represents all funded tick notionals |
| Genesis | Explicit offline or later on-empty-state application | Never inferred from a process restart |
| Population | Explicit account/gateway membership | No duplicate funding; all references resolve |
| Capital | Pool, distribution, sigma, quantile/random sampling, floor, cap, fixed overrides | Exact total and feasible bounds |
| Pledge budget | Default fraction, per-account fraction/quantity overrides | Joint affordability across offers |
| Preferences | Eligible symbols and recorded relative weights | No hidden future-information access |
| Company | Owner mapping, price, float, lot size | Share supply and price ticks reconcile |
| Allocation | Pro-rata rule, tie algorithm, undersubscription policy | Exact lots; never exceed pledges |
| Lock-up | Trading-day duration per company | Durable calendar; no automatic sale |
| Owner selling | Manual/none/scheduled, target, retention floor, daily budget, execution style | Target is feasible; outstanding sells counted |
| Funding mode | Long-only or later collateralised shorts | Unsupported modes rejected |
| MMs | Separate cash/inventory, supply source, policy | No silent unlimited liquidity provider |
| Behaviour inputs | Existing swarm/preset composition, tempo and coverage | Imported references reconcile; not duplicated economic truth |

Each configured key must be accepted by one typed loader and rejected when
unknown, wrongly typed, non-finite or out of range. Booleans are not numeric
cash/count values. Conditional keys such as daily release require the
appropriate mode; reject contradictory inactive settings rather than ignore
them.

Per-account pledge overrides have two mutually exclusive forms:

- Generated: `budget_fraction` and optionally `preference_weights`, keyed by
  eligible symbols. Weights must be finite/non-negative with a positive sum.
- Explicit: `quantities`, keyed by eligible symbols, with non-negative
  lot-multiple quantities. The planner checks their combined exact notional
  against the account's cash. These replace that account's generated pledges.

An explicit zero quantity means no bid, not "use the generated default".
Accounts without overrides inherit the generated policy. The first release
can represent human classroom pledges this way without a live IPO endpoint.
Later CSV import should translate to these same validated rows, not invent
different affordability rules.

For `selling.mode: none`, omit target/daily execution fields. Manual mode can
declare a total permitted sale target and retention floor but has no automated
daily release. Scheduled mode requires those fields and its daily
release/execution controls. `target_fraction_of_post_ipo_holding` is measured
against the fixed owner quantity after actual allocation, not the offered
quantity or later mark value. Compile and freeze the resulting target in lots.

Use named scenario presets in the authoring CLI, but expand them into ordinary
resolved configuration before deployment. Runtime must not depend on a preset
name whose meaning can drift.

### 11.4 Compilation and runtime snapshots

Extend the engine's typed configuration and compiled artifact shape, with
schema-version handling and deployment verification. No runtime consumer
independently derives capital from a seed.

Expose an account snapshot alongside the existing position request:

- Scenario/plan identity and account revision/watermark.
- Cash, cash reservations and available cash.
- Per-symbol position, cost basis, locked and sell-reserved quantity.
- Equity/exposure with mark timestamp and validity.
- Funding mode, permissions and applicable limits.
- Trading-day ordinal and next owner release.

Snapshot values are exact accounting units with scale metadata. AI decisions
can size orders from them, but engine admission remains authoritative.
Snapshot requests and reconnect reconciliation must not create accounts.

## 12. Configuration CLI: warranted, but keep it small

### 12.1 Recommendation

Propose `pm-economy` as a narrow authoring/planning command. This is a proposed
name, not an existing executable.

Do **not** build a second general engine generator. Reuse `pm-config-gen`
for symbols, participants and infrastructure. Reuse the existing verifier,
include loader and deployment pipeline. The new command adds economic
calibration, exact plan generation and explainable preview.

Its value is detecting relationships that hand-editing obscures:

- Is the capital pool enough for the offered notional?
- What does sigma imply, and what distribution remains after caps?
- Which accounts cannot afford a lot or receive no allocation?
- Are intended owners/MMs funded without double-counting stock?
- Does a planned owner sale violate its retention floor?
- Does the actual swarm match funded accounts and eligible symbols?

A GUI or TUI is unnecessary initially. An optional short wizard can be added
only if manual authoring proves difficult; scriptable commands come first.

### 12.2 Proposed command surface

```text
pm-economy init     --engine SOURCE --output economy.yaml [--preset NAME]
pm-economy check    --engine SOURCE [--swarm SWARM]
pm-economy preview  --engine SOURCE [--swarm SWARM] [--format text|json]
pm-economy plan     --engine SOURCE --output PLAN.json [--swarm SWARM]
pm-economy explain  --engine SOURCE [--account ID | --symbol SYMBOL]
```

- `init` writes a new section file, never overwrites without an explicit
  authoring-file confirmation. It does not alter deployed state.
- `check` validates types, references, funding feasibility and cross-field
  contracts using shared domain code.
- `preview` computes a plan without committing accounts; text explains
  assumptions, JSON provides a versioned machine-readable report.
- `plan` saves the exact integer endowments, pledges, allocations and
  provenance for operator review and later installation.
- `explain` traces a capital assignment or allocation to inputs, equations,
  bounds and rounding decisions.

Do not add a generic `set dotted.path=value` editor in the first release.
Users edit readable YAML and review a diff. Avoid a flag for every field.
Convenience inputs such as `--target-top-decile-share` belong to `init` or a
later calibration subcommand; they translate to `sigma` and display caveats.

### 12.3 Installation is not configuration editing

The economic library should support a separate explicit admin operation,
provisionally `pm-economy install --plan PLAN.json`, only after the deployed
config is checked and the engine is stopped.

Installation must acquire exclusive economy-state access, verify deployment
and plan digests, refuse non-empty conflicting state, and commit the genesis
transaction. A PID-file check alone is not proof that no engine is running.
Opening gates remain closed until projections reconcile after startup.

This operation is deliberately distinct from `init` and `plan`; none of those
commands writes runtime balances. If installation belongs in an existing
admin command after implementation review, retain the same safety contract
instead of adding a competing path.

### 12.4 Preview output

Required summary:

1. Input files, source/artifact digests, schema/algorithm versions and seed.
2. Funded trader, owner and MM account counts.
3. Total cash by account class and exact conservation totals.
4. Theoretical log-normal diagnostics and measured bounded-population results.
5. Min/median/max, percentiles, richest-account shares and cap/floor counts.
6. Offered/allocated/unsold shares and coverage per company.
7. Cash pledged, spent and retained by account and in aggregate.
8. Accounts with zero allocations and smallest affordable lots.
9. Initial owner retention, MM transfers, future unlocks and feasible targets.
10. Funding-mode limitations, order-type restrictions and all warnings/errors.

Show before/after distribution curves or an ASCII histogram if useful, but
do not substitute a chart for exact tables. JSON contains units and explicit
denominators. Errors exit non-zero; warnings are visibly distinct and do not
masquerade as proof that liquidity will be adequate.

### 12.5 Example operator workflow

```text
1. Generate or copy an engine config using existing pm-config-gen.
2. Author simulation_economy, possibly with pm-economy init.
3. Link economy.yaml through the existing include mechanism.
4. Run pm-economy check and preview against the intended swarm.
5. Correct supply/capital, eligibility, MM and retention mismatches.
6. Run existing pm-config-deploy --check, then deploy the reviewed source.
7. Build and review an immutable plan matching that deployment.
8. Stop the engine and explicitly install genesis with exclusive state access.
9. Start the engine; wait for READY and matching account/projection watermarks.
10. Start traders, then allow the first ordinary pre-open.
```

Deployment does not itself allocate shares or reset accounts.

## 13. Architecture, records and observability

### 13.1 Suggested component boundaries

| Boundary | Responsibility |
|---|---|
| Shared economic domain library | Typed config, wealth generation, pledge planning, allocation, exact-money invariants |
| Authoring CLI | Scaffolding, validation, preview, plan and explanation |
| Engine account subsystem | Durable accounts, reservations, trade settlement and authoritative admission |
| Genesis installer | Stopped-engine atomic genesis application and durable outbox |
| Scheduler/engine calendar integration | Idempotent trading-day ordinal and release eligibility |
| AI integration | Account snapshot adoption and capital-aware sizing |
| Clearing/EOD adapters | Opening baseline, separate allocation records and non-duplicated reporting |
| Audit/reporting | Provenance, allocation explanations, economic event history and scenario metrics |

These are responsibility boundaries, not a requirement for separate services.
Do not create a remote capital microservice for this first implementation.
Reuse existing engine execution and publication facilities where they can
meet the atomicity contract.

### 13.2 Minimum durable records

Logical records, with final physical schema decided during implementation:

- Scenario: IDs, digests, versions, state and trading-day ordinal.
- Account: identity/mapping, class, exact cash and revision.
- Position: account/symbol, signed quantity, cost basis and restrictions.
- Reservation: command/order/pledge identity, cash/stock amount and state.
- Offering: price, supply, owner, lot size, deadline and policy.
- Pledge/allocation: accepted quantity, entitlement, rounding, final lots.
- Journal: paired cash/share legs, cause ID, effective ordinal and watermark.
- Owner release: eligible quantity, target and outstanding/fill progress.
- Outbox/projection acknowledgements.

Each event identifies scenario, cause, account revisions, money scale, symbol
price scale and effective simulation day. Wall-clock recording time is also
retained, but not substituted for the simulation ordinal.

Initial account snapshots and genesis journal exports are required audit
evidence. If published on a separate bus, explicitly attach that source to
audit collection; do not assume the engine audit recorder sees it.

### 13.3 Clearing and EOD treatment

Publish opening portfolio baselines before ordinary executions. Clearing
must distinguish opening stock, IPO cash transfers and secondary fills.

The funded cash ledger already records full purchase/sale notionals. Existing
EOD settlement computes P&L movements. Adding that P&L again to funded cash
would double-count wealth changes. EOD should report/reconcile funded cash
and marked equity, not act as an independent funding writer.

Define opening marks and scenario-aware settlement baselines. Unrealised
gains alter equity, not spendable cash in long-only mode. IPO price-to-first
auction changes are genuine mark changes, not allocation profits.

### 13.4 Teaching and audit opportunities

- Explain why equal pledges produce equal pro-rata allocations.
- Compare wealth concentration with stock-ownership concentration.
- Animate owner-to-trader allocation flows with exact cash/share legs.
- Show supply scarcity and first-auction price changes separately.
- Compare normal and synchronised lock-up release.
- Explain rejected orders through available cash/inventory and reservations.
- Compare returns on initial capital, absolute P&L and risk utilisation.

Initial capital is not the same as owner total initial wealth: owners begin
with stock. Compare traders within appropriate account classes and show
external flows if later introduced.

## 14. Validation, experiments and acceptance

### 14.1 Business-contract tests

Tests must derive expectations from the contracts above, not merely mirror
the allocator implementation.

| Case | Required durable/wire outcome |
|---|---|
| Sigma zero | Equal allocations except exact-unit residual distribution |
| Sigma 0.9 derivation | Independent CDF calculation reproduces the theoretical top-decile and percentile ratios |
| Quantile population | Stable distribution; seed shuffles identities; exact resolved plan survives reload |
| Feasible floor/cap | Every bound holds and cash sums exactly to the pool |
| Infeasible bounds/overrides | Explicit error; no plan or runtime account changes |
| Oversubscribed 7/5/4 example | Ten lots allocated as 4/3/3; exact matched cash legs |
| Zero/undersubscribed demand | No division by zero; unsold shares remain with the owner |
| Equal remainder ties | Recorded seeded result is replayable and not dependent on input order |
| Concurrent offers | One account cannot pledge the same cash twice |
| Amendment/cancel | Reservation changes atomically; rejected amendments retain old commitments |
| Settlement crash before commit | No partial multi-company genesis |
| Crash after commit before publication | Outbox recovery reproduces one opening baseline, not duplicate capital |
| Restart/mismatched plan | Same plan restores; conflicting genesis refuses |
| Late bot startup | Snapshot reflects current cash/holdings, not original endowment |
| Partial fills/cancel races | Correct remaining reservations; exact cash/share conservation |
| Unsupported order type | Specific funded-mode rejection; no unfunded bypass |
| Iceberg/stop/combo paths | Full executable exposure reserved, or explicit unsupported-mode error |
| Owner day boundary | Locked through day 60; eligible before day 61, including restart/acceleration |
| Owner target versus retention | Conflicting BETA example errors; no silent target shrink |
| Outstanding owner sells | Combined manual/scheduled gateways cannot oversell |
| MM seeds | Funded cash/inventory reserved before quotes become active |
| EOD reconciliation | No P&L double-credit; opening stock appears in marked equity |
| Economy disabled | Existing unfunded behaviour and matching semantics preserved |

Use multiple buyers/sellers where interactions matter. Assert both account
legs, outgoing snapshots/events and post-recovery state. Close database
connections explicitly, including on failed assertions and exceptions.

### 14.2 Scenario comparison matrix

Hold seeds, strategy mix, symbol coverage and action budget fixed where
possible, varying one economic control at a time:

1. Existing unfunded mode versus funded IPO genesis.
2. Equal capital versus sigma 0.7/0.9/1.2.
3. Quantile versus random-draw population across multiple seeds.
4. 25%/49%/70% company float at fixed issued shares and offer price.
5. Coverage around 1x/1.5x/2x/3x.
6. Low versus high retained trader cash.
7. Passive versus scheduled owner supply; staggered versus simultaneous unlock.
8. Explicit long-only versus later fully specified collateralised shorts.
9. Funded MM scenarios versus no-MM books.

For float experiments, changing float also changes offered notional. State
whether total capital stays fixed or is recalibrated; those are different
experiments. Likewise, keep absolute exposure limits versus capital-relative
limits distinguishable when changing wealth.

Report liquidity, price volatility/impact, ownership, capital utilisation,
funding rejects and strategy returns. Inspect sensitivity rather than
declaring one distribution universally optimal.

### 14.3 Performance and bounded work

Planning complexity should be approximately:

- Wealth generation and rounding: `O(n log n)`, plus bounded scale solving.
- Pledges: proportional to actual eligible account/company pairs.
- Allocation: `O(n_s log n_s)` per company for remainder ranking.

Never loop once per offered share: billions of shares should not require
billions of operations. Large quantities use integer division and bounded
ranking. Stream large report rows where appropriate and cap CLI display,
without silently dropping plan allocations.

Runtime funding admission should use indexed account/reservation state,
not scan the entire population. Measure matching-throughput impact and
durable-write latency against the same workload in disabled mode. The
proposal does not invent an unmeasured throughput guarantee.

### 14.4 Acceptance checklist

- [ ] Wealth equations and finite-population diagnostics are independently checked.
- [ ] Plans are exact, versioned, deterministic and affordable across all offers.
- [ ] Shares, cash, owners, MMs and outstanding-share metadata reconcile.
- [ ] Genesis is atomic and cannot repeat on restart.
- [ ] Funded orders are enforced in the engine, with no alternate-path bypass.
- [ ] Unsupported modes/order types fail explicitly before or at admission.
- [ ] Lock-up expiry is durable and only grants eligibility.
- [ ] Owner target/retention/outstanding-order constraints hold.
- [ ] Account snapshots, clearing baselines and EOD agree after recovery.
- [ ] CLI preview explains theoretical versus realised distribution.
- [ ] Existing disabled-mode behaviour remains unchanged.
- [ ] Experiments demonstrate useful two-sided activity for the chosen scenario.

## 15. Delivery sequence and decision gates

This is an ordered design delivery outline, not an implementation commitment
or a replacement for a later detailed workplan.

| Stage | Scope | Exit evidence |
|---|---|---|
| E0 - Contracts and offline planner | Finalise units/schema, log-normal generation, pledges, allocation and preview | Independent numerical fixtures; exact conservation; resolved plan format |
| E1 - Durable genesis and calendar | Authoritative store, stopped-engine installation, outbox, opening snapshots, day ordinal | Crash/restart and projection-baseline tests |
| E2 - Usable long-only economy | Cash/stock reservations, supported order paths, MM inventory, AI sizing, clearing/EOD integration | Multi-actor fills and recovery; explicit capability restrictions |
| E3 - Owner release scenarios | Durable expiry and scheduled/manual sale constraints | Accelerated calendar, outstanding-order and supply-shock experiments |
| E4 - Controlled shorts | Complete margin/default contract and all affected execution paths | Collateral, leverage, breach and recovery acceptance tests |
| Later | Live IPO book, price discovery, primary issuance, richer preferences | Separate contracts and justified scope |

Do not release E1 as a "capital-constrained market": opening allocations alone
do not enforce funds. E2 is the first usable funded market. E4 restores
controlled short capability in the funded mode; disabled mode retains its
existing behaviour throughout.

Decisions required before the relevant stage:

| Gate | Decision |
|---|---|
| D1 | Exact ledger scale and authoritative engine journal/checkpoint boundary |
| D2 | Economic-account mapping and ownership of the simulation-day ordinal |
| D3 | Initial supported order types; market/stop price-bound policy |
| D4 | MM endowment source and resulting owner/IPO supply split |
| D5 | Final CLI name and admin installation ownership |
| D6 | Long-only initial release approval and later margin/default policy |
| D7 | Clearing/EOD opening baseline and scenario-aware reset procedure |

**Overall recommendation:** proceed with an optional, funded IPO-style genesis,
using a moderately unequal log-normal capital pool and variable company
floats. Keep the first mechanism transparent and deterministic. The main
engineering work is durable account enforcement and recovery, not generating
a curve or assigning positive positions.

## 16. Reproducing the distribution calculations

This standard-library calculation reproduces sections 4.4 and 4.7. It is a
mathematical illustration, not production account-allocation code: the bounded
example intentionally reports floating-point values **before** the mandatory
integer cash reconciliation.

```python
from math import exp, sqrt
from statistics import NormalDist

normal = NormalDist()
z90 = normal.inv_cdf(0.9)
for sigma in (0.7, 0.8, 0.9, 1.0, 1.2):
    top_share = normal.cdf(sigma - z90)
    percentile_ratio = exp(2 * z90 * sigma)
    print(f"{sigma:.1f}: top10={100 * top_share:.1f}%, "
          f"P90/P10={percentile_ratio:.1f}")

sigma = 0.9
print("sigma for top10=35%:", normal.inv_cdf(0.35) + z90)
print("theoretical Gini:", 2 * normal.cdf(sigma / sqrt(2)) - 1)
print("theoretical CV:", sqrt(exp(sigma * sigma) - 1))

count = 100
pool = 100_000_000.0
floor = 25_000.0
cap = 0.05 * pool
weights = [
    exp(sigma * normal.inv_cdf((i + 0.5) / count))
    for i in range(count)
]
raw = [pool * weight / sum(weights) for weight in weights]

# This fixed example has feasible bounds and positive finite weights.
lo, hi = 0.0, pool / min(weights)
for _ in range(150):
    scale = (lo + hi) / 2
    assigned = sum(min(cap, max(floor, scale * w)) for w in weights)
    if assigned < pool:
        lo = scale
    else:
        hi = scale
bounded = [
    min(cap, max(floor, (lo + hi) / 2 * weight))
    for weight in weights
]
for label, values in (("midpoint", raw), ("bounded", bounded)):
    richest_ten = sum(sorted(values)[-10:]) / pool
    print(label, "top10%", 100 * richest_ten,
          "min", min(values), "max", max(values), "sum", sum(values))
```

The `150` iterations are a simple fixed-example convergence demonstration,
not the proposed runtime stopping criterion. Production code must validate
feasibility/non-finite values, use an explicit precision criterion, reconcile
integer units and fail explicitly if it cannot satisfy the invariants.

Reproducible expected headline output:

```text
sigma for top10=35%: 0.8962310991
theoretical Gini: 0.4754817198
theoretical CV: 1.1170980202
midpoint top10%: 34.49768338
bounded top10%: 33.20240536
```

The exact bounded floating-point sum may print just below 100 million.
That is numerical noise in this illustration, not permission for a funded
ledger to lose cash. The integer-unit allocation contract eliminates that
residual and checks the total exactly.
