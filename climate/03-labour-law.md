# 03 · labour law

This is the file that decides what sayhitobai is allowed to be. Get it wrong and
the product is a compliance incident with a nice interface.

## The core question: employee or marketplace

Three postures, and we must pick one per market:

1. **Marketplace.** We introduce households to independent workers. The worker
   invoices the household. We take a fee. Risk: misclassification, and in the UK
   the right-to-work duty now reaches platforms and supply chains (from 1 October
   2026 the checks extend beyond direct employees).
2. **Agency.** We employ or engage the worker and supply them to the household.
   We carry payroll, insurance, sickness, replacement. Margin is thinner and the
   obligations are real.
3. **Software.** We sell scheduling and coordination to households who employ
   directly. Lowest liability, lowest revenue per household, and the household
   becomes the employer with the paperwork that implies.

The engine is the same in all three. The difference is what we collect, what we
keep, and what we refuse to do.

## United States

* A household worker paid above a threshold in cash wages in a year is a
  **household employee**: the family owes Social Security and Medicare, files
  Schedule H with the 1040, and issues a W-2. The 2026 threshold is $3,000; it
  changes most years, so never hardcode it.
* Control is what decides employee vs contractor: who sets hours, who supplies
  equipment, who can fire. A platform that sets the schedule and the price is
  arguing for employment.
* **Workers' compensation** is state law and often required for domestic
  employees; injury cover is not optional in practice.
* **Background checks** are governed by the FCRA: written consent, a pre-adverse
  action notice, a dispute window. A "we checked them" claim without that paper
  trail is a lawsuit.
* Home care for elders is state-licensed, and "companion" vs "personal care" is a
  legal line, not a marketing one.

## United Kingdom

* **PAYE** once earnings pass the Lower Earnings Limit; pension auto-enrolment
  applies to eligible workers.
* **Right to work checks** for every worker, with a statutory excuse only if the
  check was done properly and before the first day. From 1 October 2026 the duty
  expands toward contractors, platforms and supply chains, which lands directly on
  a marketplace model.
* **DBS** checks: basic for most cleaning, enhanced with barred-list for care
  roles. A DBS certificate belongs to the worker, not to us; we must not claim to
  "hold" a check we have not seen and recorded.
* **CQC registration** is required to provide personal care. A "companion who
  helps with a bath" is regulated activity.
* **Agency Workers Regulations** and working-time rules apply if we supply labour.
* **GDPR**: lawful basis for ID documents, criminal record data (special
  category), retention limits, and the right to erasure against a compliance
  obligation to keep some of it.

## Germany and France, briefly

* Germany: **Minijob** (geringfügige Beschäftigung) with the Minijob-Zentrale, and
  a household tax deduction that makes declared work attractive. The state has
  already solved the "why declare it" problem.
* France: **CESU** plus a tax credit for household employment. Declared domestic
  work is subsidised, which changes the sales pitch entirely: we are not selling
  convenience, we are selling the paperwork.

## What we must never become by accident

* an employer of record because we set the price, the schedule and the tools;
* a facilitator of undeclared cash work;
* a holder of criminal-record data without a lawful basis and a retention clock;
* the party who told a care worker to give a medicine;
* the party who promised a DBS check, insurance cover or a right to work that was
  never actually verified.

## What the system must do about it

A **compliance gate** that runs before a worker is ever offered to a household:
identity, right to work (with expiry), background check (with consent record and
date), insurance evidence, and market-specific extras. A worker whose document
expires drops out of the bench automatically, with a warning to the operator, not
a silent failure on the morning.
