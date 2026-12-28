---
title: Low-level / machine-coding design round: parking lot, Splitwise, snake-and-ladders in 90 minutes
group: 1 · Interview method & communication
order: 481
---
# Low-level / machine-coding design round: parking lot, Splitwise, snake-and-ladders in 90 minutes

> 1.4 Low-level design (new) · Priority medium

## Definition

The low-level design round, also called machine coding, is an interview format distinct from high-level system design. Instead of distributed architecture, the candidate designs classes and interfaces for a bounded domain — a parking lot, an expense-sharing application such as Splitwise, a snake-and-ladders game, a library, an elevator — and implements working, runnable code, usually in 60 to 90 minutes. Persistence is typically in memory, scale is deliberately small, and the evaluation centres on object modelling, separation of concerns, extensibility, handling of edge cases and clean, readable code produced under a timebox.

Knowing whether this round exists in a target company's loop matters. Some loops are purely high-level; others, particularly at product companies with strong engineering-craft bars, weight machine coding heavily. Preparation should match the loop rather than treating every design interview as the same exercise.

## Intuition

High-level design asks, "How would this survive a hundred million users?" Machine coding asks, "Can you model this domain so that tomorrow's requirement does not require rewriting today's code?" The parking lot that only handles cars becomes the parking lot that must handle motorcycles, electric-vehicle charging spots and hourly versus flat pricing. The expense splitter that only divides equally must later support exact amounts and percentages. Interviewers introduce such extensions mid-round precisely to see whether the design bends or breaks.

The mental shift is from boxes and arrows to responsibilities and invariants. Which object owns the rule that a spot cannot hold two vehicles? Which object knows how a fare is calculated, and how would a new fare rule be added without editing five places? Good answers sound like small, well-named classes with narrow jobs, connected through interfaces at the points where variation is expected.

## How it works / Formal theory

A reliable 90-minute structure exists. Spend the first 10 minutes clarifying requirements and explicitly scoping: which vehicle types, which payment modes, single floor or many, concurrency expectations, whether persistence or a user interface is required (usually neither beyond a driver or tests). Write down assumptions and the core operations as method signatures. Spend the next 10 minutes sketching entities and relationships, identifying the nouns that become classes and the variation points that become interfaces or strategy objects. Then implement in vertical slices: core model first, then the main operations end to end, running the code early and often, and only then extensions and polish. Reserve the final 10 minutes for testing edge cases and explaining trade-offs; an unfinished extension with a working core beats a beautiful design that never ran.

Design principles do concrete work here. Single responsibility keeps pricing out of the ticket class. Open-closed design means a new vehicle type or split type is a new class, not a new branch in a growing conditional. Dependency inversion lets the parking lot depend on a spot-allocation strategy interface, so nearest-spot and cheapest-spot policies swap freely. Encapsulation protects invariants: balances change only through methods that preserve the rule that all shares sum to the expense total. For Splitwise, money should be integer minor units — pence or cents — never floating point, and rounding remainders must be assigned deterministically so shares sum exactly. For snake-and-ladders, the board is data, dice are an injectable dependency so tests can force rolls, and turn order, win condition and the exact-landing rule are explicit decisions to clarify.

## Diagram

```text
Parking lot sketch
  ParkingLot --owns--> Floor --owns--> ParkingSpot (type, occupiedBy)
  Vehicle (abstract) <- Car, Motorcycle, Truck
  Ticket (spot, vehicle, entryTime)
  PricingStrategy (interface) <- HourlyPricing, FlatPricing
  AllocationStrategy (interface) <- NearestSpot, CheapestSpot
  park(vehicle) -> find spot via strategy -> issue Ticket
  exit(ticket)  -> price via strategy -> free spot -> receipt

Splitwise sketch
  User, Expense (payer, amountMinor, splits[])
  Split (abstract) <- EqualSplit, ExactSplit, PercentSplit
  BalanceSheet: map (userA,userB) -> net minor units
  addExpense validates sum(splits) == amount, updates balances
```

## Worked example

Consider a hypothetical 90-minute parking-lot round. Minutes 0–10: clarify three vehicle types, two floors, hourly pricing, no reservations, single-threaded driver. Minutes 10–20: sketch classes as in the diagram and agree interfaces for pricing and allocation. Minutes 20–55: implement spots, floors, park and exit, with a free-spot index keyed by vehicle type so allocation avoids scanning, say, 2,000 spots per arrival; at a hypothetical 500 arrivals per hour that scan would be trivial anyway, but the index shows intent and costs little. Minutes 55–75: add a test driver covering full-lot rejection, wrong-type spot refusal, fare calculation across an hour boundary and double-exit of the same ticket. Minutes 75–90: handle the interviewer's extension — electric-vehicle spots with charging surcharge — by adding a spot type and a pricing decorator, demonstrating that existing classes needed no surgery.

Numbers keep the design honest. If fares are USD 4 per hour or part thereof, a 2-hour-10-minute stay costs USD 12, and the part-hour rule must be clarified rather than assumed. In Splitwise, an expense of USD 100.00 split equally among three people is 3,334, 3,333 and 3,333 cents; assigning the extra cent deterministically, for example to the payer's share or the first participant, preserves the invariant that shares sum to 10,000 cents. Candidates who use floating point and produce shares summing to USD 99.99 reveal exactly what the round is designed to catch.

## Comparisons & trade-offs

| Dimension | High-level design round | Machine-coding / low-level round |
|---|---|---|
| Output | Architecture, estimates, trade-offs | Working code plus class design |
| Scale focus | Millions of users, distributed failure | Single process, in-memory state |
| Key skills | Decomposition, capacity, consistency | Modelling, extensibility, clean code, testing |
| Typical prompts | Feed, chat, URL shortener at scale | Parking lot, Splitwise, snake-and-ladders |
| Failure signal | Hand-waving numbers, no trade-offs | God class, conditionals everywhere, code never runs |

## Failure modes & traps

The most common failure is coding immediately without clarifying, then discovering at minute 70 that the interviewer expected multiple floors or percentage splits. The second is the god class: one ParkingLot class holding spots, pricing, ticketing and reporting in 600 lines. The third is never running the code, so a trivial error surfaces in the final minutes. Over-engineering is the mirror trap: factories, builders and event buses for a board game consume the budget that core rules needed.

Domain traps are specific. Parking lots: vehicle-type compatibility, full-lot behaviour, ticket identity, fare boundaries. Splitwise: floating-point money, rounding remainders, who owes whom sign conventions, simplifying debts without changing net balances. Snake-and-ladders: exact roll to win versus overshoot rules, extra turn on rolling six, chained snakes and ladders, and deterministic dice for tests. Naming traps matter too: classes named Manager, Helper or Util usually signal responsibilities that were never separated.

## Interview follow-ups

**1. How would you add a new vehicle type or pricing rule?**
Add a vehicle subclass and spot compatibility entry, and a new pricing strategy implementation; existing allocation and ticketing code stays untouched because it depends on interfaces. That is the open-closed principle demonstrated, not recited.

**2. How do you keep Splitwise shares summing exactly?**
Use integer minor units, validate that splits sum to the expense amount, and assign rounding remainders deterministically. Maintain pairwise net balances so queries are cheap and sign conventions are consistent.

**3. Where would persistence and concurrency go?**
Repositories behind interfaces replace in-memory maps; synchronisation or atomic operations guard spot allocation and balance updates so two threads cannot take the same spot. State what changes and what does not.

**4. How do you test a game with dice?**
Inject the dice as a dependency; production uses randomness, tests use a scripted sequence to force snakes, ladders, exact wins and extra turns deterministically.

**5. What would you do with another hour?**
Name the highest-value extension: reservations, debt simplification, undo, or persistence, with the design change each requires. Prioritisation reasoning is part of the assessment.

## Mastery check

- Run a timed 90-minute practice on one canonical prompt, following clarify, sketch, implement, test, extend, and review where minutes went.
- Explain each interface in your design by the variation it absorbs; remove any interface you cannot justify.
- Handle money, rounding and invariant validation correctly without prompting.
- Demonstrate an extension added by new classes rather than edits scattered through existing code.

## Sources

- Anurag Rana, top-10 post including the machine-coding round — [source post](https://www.linkedin.com/posts/anuragrana3_systemdesign-interviewprep-softwareengineering-activity-7495026412551221249-UvWE)
