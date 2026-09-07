# Target roles — the 29 we source for

Loaded 2026-08-12 from the "Roles & Synonyms" tab of **PM TAM — Contactable Base
Model**. L0 "Classify only" rows are **excluded** (Luka, 2026-08-12): we classify
them if they arrive, we never go looking for them.

39 roles in the sheet · **10 L0 dropped** · **29 targets below**.

| Dept | Role | Lvl | Synonyms to search on | Gate |
|---|---|---|---|---|
| Leasing | **Leasing Agent** | L1 | Leasing Consultant · Specialist · Professional · Associate | Multifamily canonical = Leasing Consultant |
| Leasing | **Leasing Manager** | L2 | Leasing Supervisor · Senior Leasing Manager | |
| Leasing | **Director of Leasing** | L3 | Head of Leasing · VP of Leasing | Rare below ~1,000 doors |
| PM | **Property Manager** | L1 | Community Manager · Community Association Manager · Association Manager · Residential PM · Senior PM · LCAM · Portfolio CAM · Business Manager | Community Manager only at MF/HOA PM co; never trust vendor dept fields |
| PM | **Assistant Property Manager** | L1 | Assistant Community Manager · PM Assistant · APM · Property Administrator | Property Administrator = commercial dialect |
| PM | **Office Manager** | L1 | Business Office Manager | **≤20-emp firms: treat as L2–L3 ops lead** |
| PM | **Portfolio Manager** | L1 | Portfolio Property Manager · Senior Portfolio Manager | Reject CFA/AUM/fund profiles |
| PM | **Customer Service Manager** | L2 | Call Center · Contact Center · Customer Care · Customer Experience · Tenant Relations Manager | Mainly 50+ employees |
| PM | **HR Manager** | L2 | People Ops Manager · Director of HR · HR Generalist | 50+ employees |
| PM | **IT / Systems Manager** | L2 | Systems Administrator · Systems & AI Admin · Technology Manager · Business Systems Analyst | First tech hire at 2,000+ units |
| PM | **Operations Manager** | L3 | General Manager · Branch Manager | GM only at PM/HOA co (hotel noise) |
| PM | **Regional Manager** | L2 | Regional PM · Area Manager · District Manager · Regional Director · Portfolio Supervisor | Area/District only at PM co. **Re-leveled L3→L2 by Luka 2026-09-03** — middle operators, not leaders; the PM TAM sheet's Roles tab still says L3 and needs the same edit |
| PM | **Director of Property Management** | L3 | Head of PM · Director of Community Management | |
| PM | **Director of Operations** | L3 | Ops Director · Director of Ops · Exec Director of Operations | **OPS CLUSTER** |
| PM | **VP of Property Management** | L3 | VP of Operations · Regional Vice President · VP Real Estate | OPS CLUSTER; VP Real Estate = bank noise |
| Maint | **Maintenance Coordinator** | L1 | Maintenance Dispatcher · Work Order Coordinator · Service Coordinator | SFR office role; not on-site MF |
| Maint | **Maintenance Supervisor** | L2 | Maintenance Manager · Service Manager · Facilities Manager · Chief Engineer | Bare "Service Manager" = IT noise; reject Facilities Mgr at JLL/CBRE |
| Maint | **Director of Maintenance** | L3 | Head of Maintenance · Director of Facilities · Regional Maintenance Manager | **"Verified findable even at 1-10 emp firms"** |
| Fin | **Property Accountant** | L1 | Staff Accountant · Trust Accountant · Portfolio Accountant | Trust accounting = SFR flavour |
| Fin | **Accounting Manager** | L2 | Accounting Supervisor · Senior Accounting Manager | |
| Fin | **Controller** | L3 | Financial Controller · Director of Accounting · Director of Finance | |
| BD | **Owner Relations Manager** | L2 | Client Success · Client Relations Manager · VP of Client Relations | Skews vacation-rental/STR |
| BD | **Business Development Manager** | L3 | Director of BD · Growth Manager · Sales Manager | THE growth seat at SFR firms of all sizes |
| BD | **Director of Marketing** | L3 | Marketing Director · Head of Marketing · VP Marketing | |
| C-Suite | **Owner** | L4 | Principal · Founder · Co-Founder · Broker/Owner · Owner/Broker · Managing Member · Managing Partner | Compound titles resolve to highest band |
| C-Suite | **Designated Broker** | L4 | Broker of Record · Broker-in-Charge · Principal Broker · Qualifying Broker · Managing Broker · Employing Broker · **Property Manager-in-Charge** | Managing Broker at sales brokerage = drop |
| C-Suite | **CEO / President** | L4 | Chief Executive Officer · President | "Managing Director" CUT — finance noise |
| C-Suite | **COO** | L4 | Chief Operating Officer · Head of Operations | OPS CLUSTER |
| C-Suite | **CFO** | L4 | Chief Financial Officer · VP Finance · Head of Finance | |

## Excluded — L0, classify only, never source

Leasing Coordinator · Showing Coordinator · Administrative Assistant · Resident
Services Coordinator · Inspector · **Maintenance Technician** · Porter /
Groundskeeper · **Bookkeeper** · **AP/AR Specialist** · Marketing Coordinator

## In-ICP target population (10–249 employees, L1–L4 only)

```
Property Management   79,245
Leasing               19,754
Maintenance           18,617
C-Suite               12,430
Business Development   8,545
Finance & Accounting   7,384
                    ─────────
              TOTAL  145,975
```

## The three search clusters used in testing

29 roles is too many to query per company. They collapse to three queries built
from the synonym vocabulary above:

**Q1 · Ops & Leadership** — property manager, community manager, regional
manager, district manager, director of operations, VP of property management,
COO, president, owner, principal broker

**Q2 · Leasing & Growth** — leasing consultant, leasing agent, leasing manager,
business development manager, owner relations, client success

**Q3 · Maintenance & Finance** — maintenance coordinator, maintenance
supervisor, maintenance manager, director of maintenance, property accountant,
controller, accounting manager
