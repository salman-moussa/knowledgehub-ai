# Seed data (synthetic, test values only)

| File | Loads |
|---|---|
| `inventory.sql` | Schema `inventory`: 60 products, 3 warehouses, 180 stock rows, 500 orders (ids 10001 to 10500). Drops and recreates the schema. |
| `users.sql` | The 5 test accounts (needs the `users` table from the migrations). |
| `kbs.sql` | The 4 knowledge bases with their access lists (needs the `knowledge_bases` table). |
| `shipments.json` | Shipment records for the mock Meridian Shipping API (`mock-services/shipping-api/`), one per shipped or delivered order. |

Load order: run the Alembic migrations, then `users.sql`, `kbs.sql`, `inventory.sql`.

```bash
docker compose exec -T db psql -U kh -d knowledgehub -f /seed/users.sql
```

## Test accounts

These passwords are **test values for local development only**. Everyone who reads the course repository knows them,
so Session 11 replaces every one of them before the app goes on the internet. Keep them in the `KH_PW_*` terminal
variables, never in `.env` or in a file inside your repository.

| Email | Role | Department | Test password | Variable |
|---|---|---|---|---|
| `admin@meridian.example` | admin | Administration | `Kh-Admin-Test-2026` | `KH_PW_ADMIN` |
| `editor@meridian.example` | editor | Operations | `Kh-Editor-Test-2026` | `KH_PW_EDITOR` |
| `employee@meridian.example` | employee | Sales | `Kh-Employee-Test-2026` | `KH_PW_EMPLOYEE` |
| `employee2@meridian.example` | employee | HR | `Kh-Employee2-Test-2026` | `KH_PW_EMPLOYEE2` |
| `it.employee@meridian.example` | employee | IT | `Kh-IT-Test-2026` | `KH_PW_IT` |

Access rule for knowledge bases: a user may use a KB when their role is in `allowed_roles` or their department is in
`allowed_departments`. `IT-Restricted` allows role `admin` and department `IT`; the other three KBs allow every role.

## Values the labs quote

- HX-200 in Rotterdam: 140 on hand, 12 reserved (128 available).
- Order 10452: 40 x HX-200, status `shipped`; shipment `MSH-7Q2K9` with Meridian Freight, `in_transit`, ETA 2026-10-22.
- TL-55: Lisbon has the most available after reservations (30).
