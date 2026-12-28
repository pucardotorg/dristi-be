# Dashboards: goals and type (v1)

The [dashboards proposal](dashboards-proposal.md) sets out who the dashboards are for and why the work is spun off. This note sets the direction for v1: how ambitious to be, what it measures against, and what kind of dashboard it is.

## How ambitious to be

Build something we can actually ship in the first version.

Whoever works on this won't have a detailed picture of what data the system holds and what it doesn't. This section sets the right level of ambition so they can still make sensible calls.

- **Aim for simple queries over data the system records.** Counts, rates, durations and ageing are in scope. Machine learning, AI, prediction, or algorithms that take heavy effort to build are not.
- **Estimate what data is likely there.** DRISTI 1.0 already runs in Kollam, so what the system records there is a reasonable guide to what will be available.
- **When unsure, lean ambitious.** If a number would be useful and it seems likely the system records it, or could with a small change, include it. We're willing to push the system a little for this.

## What it measures against

Everything on the dashboard ties back to three goals, which are equally important.

The measures listed under each goal are examples to show what the goal means. They are not a complete list, and the dashboard isn't limited to them.

**Efficiency:** reduce the time it takes to move cases forward across the judicial process.

- Time between hearings
- Time to disposal
- Time to cognizance
- Time to appearance
- Number of hearings to disposal
- Use of judicial time, for example how it is divided between hearings and writing judgments

**Predictability:** ensure processes and outcomes are consistent, trustworthy and easy to anticipate for users.

- Percentage of substantial hearings
- Number of issues being raised with Rakhi

**Seamlessness:** enable smooth, low-friction, trustworthy and accessible workflows for everyone who interacts with the system.

- Number of physical court visits
- Number of litigants self-filing

For much of the monitoring, efficiency may matter slightly more, and time to disposal comes close to being a single headline measure. It isn't one exactly, though: predictability and seamlessness matter just as much.

In practice, efficiency is where the system has the clearest data, so v1 will likely be mostly an efficiency dashboard, with less on predictability and seamlessness. That's acceptable, and it reflects what data is available, not a change in priority.

We try to make these measures about outcomes, not about how our features perform. Sometimes a feature is how an outcome shows up, and that can't always be avoided. For example, a seamlessness measure could be the share of documents still completed offline and then uploaded, instead of being completed digitally. That depends on our features, but it measures the outcome through them; it doesn't evaluate the feature itself.

The dashboard's measures should come from these goals.

## Type of dashboard

v1 is a **strategic dashboard with drill-down**. It shows how courts are doing against the three goals above, using a fixed set of measures chosen in advance and shown against a target or an earlier period. From any number, a user can drill down into more detailed breakdowns of it, for example to see where and why cases get stuck.

**It should lead to action, at the level of patterns.** It shows patterns, not single cases: for example, gaps between hearings getting longer in a court, or summons taking longer to serve. The dashboard doesn't have to work out the answer or prescribe the action. It should:

- set direction
- show what's working and what isn't
- show where attention is needed
- start the conversation at the monthly review
- start the problem-solving
- show it in the numbers when the changes people make start to work

For example, in Kollam, tracking delay at the summons stage showed that about 30% of it came from process fees not being paid. Payment was moved upfront and made simple, which removed a large share of the delay. The data showed where the problem was, and the people working on it found the fix.

## What this dashboard is not

- **Single cases that need action.** These are handled in the product.
- **Fixed reports**, such as the monthly list of cases disposed. These are registers.
- **An operational dashboard**, such as one that tracks individual effort, like the hours each person works.
- **Free-form analysis** (open exploration): no open filters, ad-hoc comparisons or query builder.

## Who it's for

The dashboard is for the people who review a court's performance together each month: they look at how the court is doing, find problem areas and work out how to address them. It is one shared view for:

- **The High Court**
- **The magistrate**
- **PUCAR**, to start with

There will also be a public dashboard. It will likely be a subset of this one, with some overlap. Because this dashboard is internal, it can go into more depth and detail than a public one would allow.

## Open questions

- **How far the drill-down goes:** stop at court level, or go down to the list of cases behind a number?
- **Outside systems:** does data from eCourts, CIS or NJDG count as data we have?
