# Edge types

The graph uses eight relation types plus one fallback. Types stay coarse; the
node types at both ends and a few required properties carry the detail. The
merger checks every edge against the table in `src/codekg/models/schema.py`
(`EDGE_RULES`) and drops edges that break it, recording each one under
`run_metrics.rejected_edges`.

How the set was chosen:

- Mainstream catalogs stop at a handful of relations: Backstage uses ownership,
  part-of, provides/consumes API and depends-on; code graphs for agents
  (CodexGraph, LocAgent) use four or five.
- Completeness comes from a fallback relation, as in ArchiMate's
  "association": anything real that no other type fits goes into
  `RELATES_TO` with a reason, instead of being forced into a wrong type or
  dropped. A recurring pattern inside `RELATES_TO` is the signal to add a type.
- A type is split only when mixing two meanings would make answers wrong.

## CONTAINS

A is made of B; B has no life outside A in this graph.

| Source | Target | Required properties |
|---|---|---|
| Repository | CodeModule, BuildPipeline, RuntimeService, InfraDependency, DataStore | |
| Subsystem | CodeModule | |
| CodeModule | DataStore | |
| Artifact | Artifact | `installed_at`: `build` or `startup` |

- Yes: `killbill-entitlement` CONTAINS `blocking_states` (its DDL defines the table).
- Yes: image `killbill/killbill` CONTAINS `killbill-profiles-killbill.war`, `installed_at: startup` for the `latest` image.
- No: a module that only queries a table. That is ACCESSES.

## DEPENDS_ON

A cannot work as intended without B.

| Source | Target | Required properties |
|---|---|---|
| CodeModule | CodeModule, InfraDependency | |
| RuntimeService | RuntimeService, InfraDependency | |
| Artifact | Artifact, InfraDependency | |
| InfraDependency | InfraDependency | |

Optional properties: `scope` (Maven scope), `optional` and
`enabled_by_default` for dependencies that are switched off unless configured.

- Yes: `killbill-invoice` DEPENDS_ON `killbill-util` (compile scope).
- Yes: compose service `killbill` DEPENDS_ON `db`.
- No: a service that only receives a value from an environment variable. That is CONFIGURES.

## PROVIDES

A offers B to others. With an Interface target this means "exposes"; with an
Event target it means "publishes".

| Source | Target | Required properties |
|---|---|---|
| CodeModule | Interface, Event | |

Optional properties on event edges: `bus` (`internal` or `external`) and
`resolved: false` when the code posts a variable whose concrete type the rule
could not pin down (the target is then the declared base type).

- Yes: `killbill-jaxrs` PROVIDES `AccountResource` (path `/1.0/kb/accounts`).
- Yes: `killbill-tenant` PROVIDES `DefaultTenantConfigChangeInternalEvent`, `bus: internal`.
- No: a module that handles an event. That is USES.

## USES

A calls or receives B. With an Interface target this means "calls"; with an
Event target it means "subscribes".

| Source | Target | Required properties |
|---|---|---|
| CodeModule, RuntimeService | Interface, Event | |

A subscription to a supertype receives every subtype, so the rule adds one
edge per subtype with `via_supertype` naming the type in the handler
signature.

- Yes: `killbill-overdue` USES `InvoiceCreationInternalEvent`.
- Yes: `killbill-beatrix` USES `InvoiceCreationInternalEvent`, `via_supertype: BusInternalEvent`.
- No: Maven dependency between modules. That is DEPENDS_ON.

## ACCESSES

A reads or writes data or configuration held in B.

| Source | Target | Required properties |
|---|---|---|
| CodeModule | DataStore, ConfigItem | `mode`: `read`, `write` or `read_write` |

- Yes: `killbill-util` ACCESSES `blocking_states`, `mode: write` (its `trimAccount.sql` deletes rows).
- Yes: `killbill-util` ACCESSES `org.killbill.invoice.maxNumberOfMonthsInFuture`, `mode: read` (`@Config` getter).
- No: the module whose DDL creates the table. That is CONTAINS (and usually ACCESSES as well).

## CONFIGURES

A sets a value that B uses at build, deploy or start time.

| Source | Target | Required properties |
|---|---|---|
| ConfigItem | RuntimeService, InfraDependency, Artifact, ConfigItem | |
| CodeModule | ConfigItem | `value` |

Optional properties: `when_unset` lists variables that take precedence over
this one; `via` names the mechanism (a JVM system property or a project env mapping convention).

- Yes: env var `KILLBILL_DAO_URL` CONFIGURES property `org.killbill.dao.url`.
- Yes: env var `KILLBILL_DAO_URL` CONFIGURES `org.killbill.billing.osgi.dao.url`, `when_unset: [KILLBILL_OSGI_DAO_URL]`.
- Yes: `killbill-profiles-killbill` CONFIGURES `org.killbill.server.test.mode`, `value: true` (bundled `killbill-server.properties`).
- No: the Java interface that declares and reads the property. That is ACCESSES.

## BUILDS

A produces artifact B.

| Source | Target | Required properties |
|---|---|---|
| Repository, CodeModule, BuildPipeline | Artifact | |

- Yes: `killbill-profiles-killbill` BUILDS `killbill-profiles-killbill.war`.
- No: an image that merely has a WAR installed into it. That is Artifact CONTAINS Artifact.

## RUNS

Runtime service A executes artifact B.

| Source | Target | Required properties |
|---|---|---|
| RuntimeService | Artifact | |

- Yes: compose service `killbill` RUNS image `killbill/killbill`.

## RELATES_TO (fallback)

A real relation between A and B that none of the types above expresses.

| Source | Target | Required properties |
|---|---|---|
| any | any | non-empty edge `description` saying what the relation is and why no other type fits |

Review `RELATES_TO` edges after each run. A pattern that keeps appearing and
answers real questions earns its own type.
