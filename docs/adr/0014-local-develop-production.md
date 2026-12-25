# 0014. Three environments: Local, Develop and Production

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
An import cannot be undone in the application, so trying it on data that is kept is risky. The owner has a
server that can host long-lived environments.

## Options considered
| Option | For | Against |
|---|---|---|
| Local, Develop and Production | Experiments never touch real data; releases are tried before Production | Two environments to run and keep apart |
| Local, plus a small production on the development machine until F2 | Real use starts earlier | A temporary setup to build, back up and migrate |
| Local and Production only | Less to operate | Releases are first tried on real data |

## Decision
| Environment | Data | If it breaks | Where |
|---|---|---|---|
| Local | Not kept: empty or made-up | Start it again | The development machine; the database alone or with the application |
| Develop | Kept | Acceptable | The owner's server |
| Production | Kept, backed up and monitored | Must not happen | The owner's server |

- The database of the automated tests stays separate, as part of Local.
- Develop and Production arrive in F2, with their own containers, database, volume and resource limits. Backups
  are also kept outside the server, and neither is exposed to the internet.
- The real collection is imported in F2. Before that, a real export may be tried in Local and discarded.

How to deploy (within ADR 0007), log in, monitor and back up is decided in F2.

## Consequences
- Positive: no temporary production to migrate; a mistake in Local costs nothing.
- Negative: the application is not used for real until F2. Develop and Production share one machine, so one can
  affect the other.

## What we learn
Environment separation and parity, and restoring backups.

## Review signal
F2 is delayed and the collection is needed before it, or Develop disturbs Production.
