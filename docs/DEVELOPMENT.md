# CONTAB DEVELOPMENT HANDOFF

## Purpose

This is the technical handoff for resuming Contab development in a new conversation.

It is written primarily for the development assistant. It should contain enough current context to avoid reconstructing previous design decisions from commit history.

Before proposing changes or code:


Before proposing changes or code:

1. Inspect the latest `develop` branch.
2. Read `docs/PROJECT.md`, `docs/DEVELOPMENT.md`,
   and the functional documentation relevant to the task.
3. Inspect the code and tests affected by the proposed change.
4. Identify the existing behavior, relevant design decisions,
   and the smallest safe modification.
5. Agree on the intended behavior before implementing it.

Repository:

```text
cecilios/contab
branch: develop
```

The user's local tree may be ahead of GitHub between commits. Once the user says changes have been committed and pushed, `develop` can again be treated as current.

## Development workflow

The user is an experienced C++ developer but knows little Python/Flask.

Instructions should therefore be precise and concrete. Identify exact files, functions and changes instead of asking the user to search the repository.

Preferred workflow:

```text
agree on behavior
    ↓
write or adjust focused tests
    ↓
make the smallest production change
    ↓
run focused tests
    ↓
run full pytest suite
    ↓
perform a manual/visual test only when useful
    ↓
update docs after a meaningful block
    ↓
commit
```

TDD-style development is preferred when practical, but strict test-first work is not required.

Group related changes into meaningful functional blocks.

For each block, prepare all focused tests together, verify
the expected failures, implement the production changes,
and run the focused tests again.

Run the full pytest suite once at the end of each functional
block rather than after every small intermediate change.

Long integration tests should contain short comments explaining the user actions being simulated.

Automated pytest/integration tests are preferred over time-consuming artificial browser setup.

Manual end-to-end tests are most valuable with real client data or when a UI interaction is being finalized.

When providing a complete replacement for a function or file, provide genuinely complete code. Never use placeholders such as:

```text
# ...
```

inside code the user is expected to paste.

Before relying on a function signature, inspect the current implementation.

When a test receives a pytest fixture as a parameter, its dependencies should also be expressed as fixture parameters rather than referring directly to decorated fixture functions.

Shared fixtures should remain minimal. Prefer local setup in focused tests when enriching a shared fixture could alter assumptions elsewhere.

At commit time:

* do not explain Git commands;
* propose only one or more commit messages;
* use Spanish infinitive phrases.


### Documentation principles

Each type of documentation has a distinct purpose:

- `PROJECT.md`: project objectives, scope and guiding principles.
- Functional documentation: application concepts, available
  functionality, where to access it and relevant user-facing
  particularities.
- `DEVELOPMENT.md`: technical handoff intended primarily
  for the development assistant.

Functional documentation must be brief, clear and easy to read.
Its purpose is to allow the user to quickly understand what
the application does and what functionality is available.

It is not an exhaustive user manual. Avoid technical details,
step-by-step instructions and detailed descriptions of individual
screens or workflows.

Document only the concepts and particularities that are relevant
to understanding and using the functionality.

Technical documentation must preserve relevant design decisions,
code locations, constraints and pitfalls needed to resume
development.

Do not duplicate functional documentation or describe details
that can easily be recovered from the code and tests.

Documentation is not a changelog. Update it after meaningful
functional blocks.

Do not maintain a roadmap or a list of potential future features.
The project owner decides what to develop based on actual user needs.
Document existing functionality, established decisions and relevant
constraints, not speculative future developments.

## Product context

Contab is a small personal application for managing the economic activity of fewer than ten rented properties.

Its two primary goals are:

1. **Bank reconciliation**: reduce the work required to identify and reconcile real bank movements with expected income and expenses.
2. **Flexible accounting/reporting**: record economic facts once and retain enough stable detail to regroup them later for changing fiscal and reporting requirements.

Billing, contracts and other modules are auxiliary to these goals.

The application entered real parallel use with the existing manual accounting process in October 2026.

The purpose of the parallel period is to discover operational problems from real data before adding further complexity.

Prefer real client value over feature count.

## Permanent design principles

### Keep the application small

Prefer direct code, explicit services, simple Flask routes, understandable models and deterministic rules.

Avoid abstractions, screens and workflows for hypothetical cases.

A forward-looking database field is acceptable when the future need is stable, obvious and cheap to prepare.

Operational functionality should wait for a real requirement.

### User control

Automation assists the user but does not make doubtful decisions on their behalf.

In reconciliation:

```text
Contab proposes
User reviews
User confirms
```

The same principle applies to billing, reimbursement and corrections.

Contab may determine whether an operation is valid, but the user decides whether to perform it.

Exceptional cases must remain manually resolvable.

### Enter data once

A real economic fact should be entered once and then reused for:

```text
accounting
reconciliation
reporting
billing
reimbursement
```

where appropriate.

Do not require re-entering an expense merely because it later participates in another process.

### Preserve source evidence

Do not destroy information needed for later verification.

Examples:

* bank movements retain original bank text;
* accounting entries retain document references;
* emitted invoices preserve historical invoice data;
* distributions preserve the property shares used at the time;
* contract imputations preserve the accounting components attributed at the time;
* physical invoices and supporting documents remain in the filesystem.

### Preserve historical decisions

Once a derived accounting decision has been persisted, future configuration changes must not silently recalculate history.

Important examples:

```text
DistribucionApunte
    → preserves spatial allocation

ImputacionContrato
    → preserves temporal/contract allocation

Factura
    → preserves emitted invoice data
```

Reports must use those persisted decisions instead of reconstructing them from current property shares or current contracts.

### Atomic operations

Operations that create or remove several related records must succeed or fail together.

Current important examples:

```text
manual accounting entry
    → ApunteContable
    + optional MovimientoPrevisto

invoice emission
    → Factura
    + FacturaLinea(s)
    + FacturaDestinatario(s)
    + optional FACTURAR ImputacionContrato(s)
    + ApunteContable
    + MovimientoPrevisto

invoice deletion
    → delete MovimientoPrevisto
    + FACTURAR ImputacionContrato(s)
    + FacturaLinea(s)
    + FacturaDestinatario(s)
    + Factura
    + ApunteContable

non-invoice monthly rent
    → ApunteContable
    + MovimientoPrevisto

rent-revision reopening
    → RevisionRenta back to PENDIENTE
    + delete generated RentaContrato
    + delete automatically generated next RevisionRenta

expense reimbursement request
    → ImputacionContrato(s)
    + SolicitudReembolso
    + SolicitudReembolsoLinea(s)
    + optional MovimientoPrevisto INGRESO/GASTO

expense reimbursement undo
    → delete MovimientoPrevisto
    + SolicitudReembolsoLinea(s)
    + ImputacionContrato(s)
    + SolicitudReembolso
```

Routes own database transactions.

Services implement business rules, calculate values, validate state and prepare or mutate domain objects, but do not commit.

Explicit `session.delete()` operations are normally owned by routes together with the transaction.

### Reversibility before rectification

Contab distinguishes between errors whose effects are still fully reversible and operations that have already produced historical/accounting effects that must be preserved.

When all subsequent effects can be safely removed, prefer:

```text
undo
→ return to prior coherent state
→ perform operation correctly again
```

Examples:

```text
Eliminar factura
Corregir revisión
Deshacer solicitud de reembolso
```

When effects can no longer be safely removed, do not weaken validation rules.

A future explicit compensating or rectifying workflow must handle the case.

### Tests are intentional complexity

Protect:

* domain rules;
* complete form flows;
* error handling;
* multi-record operations;
* migrations;
* historical persistence rules;
* important module boundaries.

Do not reduce test coverage merely to keep production code small.

When a service already exhaustively tests a validation matrix, higher-level route/UI tests should verify delegation and visible behavior rather than duplicate every lower-level case.

### Reuse common presentation styles

When creating or modifying HTML forms, lists, reports or other screens, review the existing styles in `src/contab/static/css/contab.css` before introducing new CSS rules.

* Prefer existing shared components and CSS classes.
* Use the common `formulario-compacto` class for data entry and editing forms whenever appropriate.
* Reuse existing field widths, form layouts, action groups, table styles, warnings and status indicators.
* Introduce new CSS classes only when strictly necessary to meet a presentation requirement that cannot reasonably be satisfied by existing styles.
* Avoid duplicating CSS declarations and introducing inline styles.
* Place new rules in the appropriate section of the common stylesheet.
* Use existing semantic CSS color variables instead of hardcoded colors, ensuring compatibility with both light and dark themes.
* Preserve the specific layouts of reports, billing, reimbursements and reconciliation screens whenever their functional requirements justify them.
* Printed output must remain in light mode, regardless of the selected screen theme. Use the existing `no-imprimir` class for elements that must be excluded from printing.

Specific presentation rules should complement common styles, not duplicate them.

Consistency, simplicity and maintainability take precedence over minor cosmetic differences between screens.

## Technical architecture

Current stack:

```text
Python 3.13
Flask
SQLAlchemy
Alembic
SQLite
Jinja2
pytest
Waitress
LMDE 7
```

Architecture:

```text
Flask modular monolith

routes
  ↓ HTTP / forms / sessions / transactions
services
  ↓ business rules / domain preparation
SQLAlchemy models
  ↓
SQLite
```

Use SQLAlchemy:

```python
select()
```

not legacy:

```python
Session.query()
```

Money is stored as integer cents.

Nature determines direction:

```text
INGRESO
GASTO
```

Percentage values requiring two decimal places use hundredths of a percentage point.

For SQLite constraint changes, Alembic `batch_alter_table` is normally required.

Back up real databases before schema migrations.

`tests/test_migraciones.py` verifies upgrades and downgrades
on a populated database created from the previous Alembic
revision, including preservation of records and relationships.

Use `scripts/comprobar-esquema.py` to compare migrated databases
with the ORM metadata.


## Multiple databases and banks

Each logical database represents one accounting context and corresponds to one bank account for reconciliation.

Currently supported bank importers:

```text
IBERCAJA
CAIXABANK
```

`config.py` validates that every logical database has one supported bank.

Application-context helpers resolve the selected database and bank.

## Implemented property and contract scope

Implemented:

* properties and rentable units;
* subdivided type-`T` parent properties;
* tenants;
* contracts with multiple ordered holders;
* rents;
* rent revisions;
* contract annexes;
* extensions;
* rent changes;
* contractual grace periods.


### Property ownership and annual fiscal data

Ownership data is maintained in the shared property creation/editing
form.

Rules:
- Independent properties and type-T parents require ownership data.
- Child properties must have all ownership fields NULL.
- Ownership percentage is independent from the participation used
  to distribute common expenses.

`DatosFiscalesInmueble` stores one record per property and fiscal year.

Annual fiscal data is available only for properties without a parent,
including type-T properties. Enforce this in the routes, not only in
the interface.

The fiscal data screen uses a single table with inline row editing,
implemented with Flask/Jinja and no JavaScript. Only one row is edited
at a time.

New years initially copy cadastral values and the cadastral
revision year from the most recent registered year; applied
depreciation starts at zero. The fiscal year is editable on
creation but not during editing.

`DatosFiscalesInmueble.anio_revision_catastral` is now supported
by the annual fiscal data maintenance screen.

The revision year is optional and stored as NULL when unknown.
When provided, it must be a valid year no later than the
corresponding fiscal year.

Validation, form preparation and persistence are implemented in
`src/contab/inmuebles/routes.py`, reusing the existing annual
fiscal data workflow.

The template is
`src/contab/inmuebles/templates/inmuebles/datos_fiscales.html`.

Tests in `tests/test_inmuebles_routes.py` cover creation,
editing, clearing, copying to a new fiscal year, validation,
and integration with the annual IRPF report.

No additional database migration is required.

Validation requires:

    valor_suelo + valor_construccion == valor_catastral

All amounts are non-negative and stored in integer cents.

### Property editing integrity

Property integrity validation is implemented in:

`src/contab/inmuebles/routes.py`

Relevant helpers:

- `_inmueble_tiene_historico()`
- `_inmueble_tiene_facturas()`
- `_inmueble_tiene_repartos()`
- `_participacion_inmueble_protegida()`
- `_tipos_inmueble_permitidos()`
- `_validar_integridad_edicion_inmueble()`
- `_validar_inmueble_padre()`

Structural rules:

- Parent membership cannot change after property creation.
- Conversion between type T and ordinary property types is prohibited when contractual or economic history exists.
- Type-T properties with children cannot change their type.
- Corrections between P, L and G remain allowed.
- Once a parent has persisted distributions, all its children's participation percentages are protected and new children cannot be added.

Participation percentages must total 100% when preparing an accounting distribution, not after every individual property creation or edit.

Historical distributions are never recalculated.

Property references, descriptive fields, ownership data and billing codes remain editable.

Changing the billing code affects future invoice numbers but preserves existing invoice numbers. The sequence remains associated with the property and year, independently of its billing code.

The form displays a warning when invoices already exist.

### Property activation and deactivation

`_validar_cambio_estado_inmueble(inmueble, fecha)` provides shared validation for GET confirmation and POST execution.

Rules:

- An ordinary property cannot be deactivated if any contract has `fecha_fin=None` or `fecha_fin >= fecha`.
- Contract expiration alone does not imply termination.
- Future contracts also prevent deactivation.
- A type-T property can only be deactivated when all its children are inactive.
- A child cannot be activated or created while its parent is inactive.

Activation and deactivation never cascade automatically.

The confirmation screen displays the reason when an operation is prohibited and omits the confirmation button. The backend independently rejects invalid POST requests.

### Property form restrictions

Templates:

- `inmuebles/nuevo.html`
- `inmuebles/estado.html`

`_render_formulario_inmueble()` derives restrictions from the persisted property, including after rejected submissions.

The form filters permitted property types and available parents. Protected participation inputs use `readonly`. Parent membership controls are disabled during editing, with hidden values where required for submission.

The existing JavaScript respects disabled parent membership controls.

Relevant tests:

`tests/test_inmuebles_routes.py`

Integrity tests use the `test_integridad_inmueble_` prefix.

No additional restrictions have been introduced for annual fiscal data or ownership fields. There is no fiscal-year closing mechanism.

No schema changes or migrations are required.

### Contract annexes

`AnexoContrato` represents a formal contractual modification.

Current types:

```text
PRORROGA
CAMBIO_RENTA
CARENCIA
```

A `CARENCIA` stores:

```text
fecha_desde
fecha_hasta
```

Database and domain validation ensure:

```text
CARENCIA
    → fecha_desde and fecha_hasta required

other annex types
    → fecha_desde and fecha_hasta absent

fecha_hasta >= fecha_desde

CARENCIA dates use whole months

CARENCIA periods for the same contract do not overlap
```

Multiple separated grace periods are allowed.

The helper:

```text
carencia_vigente(contrato, periodo)
```

returns the applicable annex or `None`.

A contractual grace period is deliberately not represented as:

```text
RentaContrato = 0
```

or as an `AjusteRenta`.

Its meaning is that no ordinary invoice should be prepared during the covered period.

## Contract editing integrity

Contract creation and editing share domain validation in:

`src/contab/contratos/services.py`

Main validation functions:

- `validar_datos_contrato()`
- `validar_datos_primera_revision()`
- `validar_identidad_contrato()`
- `validar_coherencia_historica_edicion()`
- `validar_fecha_fin_contrato()`
- `validar_condiciones_economicas_edicion()`
- `validar_solapamiento_contratos()`

Routes own transactions, form parsing and error presentation.

### Historical protection

Protection predicates are shared by backend validation and form rendering:

- `identidad_contrato_protegida()`: invoices, expected movements, imputations, reimbursement requests or annexes.
- `fecha_inicio_contrato_protegida()`: identity protection, subsequent rents or revisions, resolved revisions or rent adjustments.
- `contrato_tiene_alquileres_registrados()`: persisted invoices or expected movements linked to accounting entries classified as `INGRESO / ING_ALQUILERES`.
- `renta_inicial_protegida()`: registered rents, subsequent rent records, resolved revisions or `CAMBIO_RENTA` annexes.
- `primera_revision_protegida()`: subsequent or resolved revisions.

Protected tenant identities are compared as sets of tenant IDs. Reordering remains allowed.

Billing start date and `genera_factura` are protected once rental income has been registered.

Deposits remain editable because there is no dedicated deposit accounting workflow.

Tax percentages and billing details remain editable. Existing invoice snapshots are never modified.

### Optional first revision

For non-invoiced contracts, both initial revision fields may be empty.

For invoiced contracts, both fields are mandatory.

Partial revision data is invalid in either case.

Absence of a revision is represented by the absence of a `RevisionRenta` record. `primera_revision()` returns `None`.

Editing may create the first revision when none exists, but must not delete an existing revision.

### Contract termination

Editing and termination share `validar_fecha_fin_contrato()`.

Contract creation, editing and termination share
`validar_solapamiento_contratos()`. Contract intervals include
both start and termination dates; a null termination date
represents an open interval. Expiration dates are not used
to determine overlaps.

Termination must respect subsequent rents, resolved revisions, adjustments, annexes and registered rental periods.

Pending revisions do not prevent termination.

Monthly rental periods are checked using their first day, not the accounting date or expected collection date.

Changing the termination date is exceptional. Expense allocation consistency is deliberately handled through a user warning when persisted imputations or reimbursement requests exist.

Do not simulate or recalculate persisted expense allocations
when correcting termination dates.


### Form implementation

Routes:

`src/contab/contratos/routes.py`

Templates:

- `contratos/formulario.html`
- `contratos/finalizar.html`

`_render_formulario_contrato()` derives restrictions from the persisted contract, including after rejected submissions.

Protected text inputs use `readonly`. Protected selectors and checkboxes use `disabled` with hidden values where required for submission.

Tenant fields remain editable to allow reordering; backend validation protects their identities.

The current property remains selectable when inactive, but switching to another inactive property is rejected.

Conditional mandatory-field indicators are updated by JavaScript in the contract form.

Presentation uses the shared `formulario-compacto` styles and existing common field and action classes, complemented by `formulario-contrato__*` and `finalizar-contrato__*` classes only where specific presentation requirements justify them. Inline styles are avoided.

### Tests and schema

Relevant tests:

- `tests/test_contrato_services.py`
- `tests/test_contratos_routes.py`

Tests cover domain restrictions, persisted historical records, rejected modifications, transaction rollback, permitted corrections and form rendering.

No database schema changes are required for the implemented contract integrity protections.


## Accounting scope

Implemented:

* accounting categories/subcategories from `contab.ini`;
* accounting-entry CRUD and validation;
* accounting periods;
* accounting treatments;
* document metadata;
* optional expected movements for manual entries;
* type-`T` spatial distribution;
* contract temporal attribution;
* reimbursement workflow for `REPERCUTIR`;
* annual income/expense report (HTML, printing and XLSX);
* annual VAT summary (HTML, printing and XLSX);
* report integration of persistent distributions and imputations.

Important treatments:

```text
CONTABILIZAR
REPERCUTIR
FACTURAR
```

Their accounting meaning is:

```text
CONTABILIZAR
    → full income/expense belongs to the owner

REPERCUTIR
    → part attributed to a tenant is excluded from owner's expense
    → tenant reimbursement is not fiscal income
    → any residual not attributed to contracts remains owner's expense

FACTURAR
    → original expense remains fully owner's expense
    → later invoice creates ordinary accounting income separately
```

Do not confuse:

```text
distribuir
```

with:

```text
repercutir
```

Terminology:

```text
distribuir
    = spatial allocation of a type-T expense among child properties

imputar
    = temporal attribution of an expense/distribution to contracts

repercutir
    = request reimbursement from the tenant

facturar
    = later include an expense in an invoice while preserving the original expense
```

### Consistent accounting concepts

The accounting entry (`ApunteContable.concepto`) is the source of the descriptive concept of an accounting event.

Accounting reports and contract obligations must reuse the stored concept rather than reconstruct it from current contract data, invoice numbers or reporting dates.

Expected movements inherit the concept of their associated accounting entry and remain synchronized with it.

Monthly rental accounting, with or without an invoice, uses the contract concept followed by the rental period:

`Alquiler del local 2B. Octubre de 2026`

Reuse the same concept-generation logic for ordinary invoice preparation and rental accounting. The rental period, not the invoice or payment date, determines the month and year.

Invoice references and individual invoice line descriptions retain their own purpose.

Actual bank movements retain their original bank descriptions.


### Accounting plan dependencies

Generic accounting operations and economic reports should be independent of the category and subcategory identifiers defined by the user.

Some operations, however, need to identify specific economic concepts. These operations currently rely on hardcoded accounting classifications.

#### Current dependencies

| Module | Functional dependency |
|---|---|
| `contabilidad/services.py` | Identification, protection and reclassification of rental income. |
| `contabilidad/routes.py` | Restrictions on rental classification in editing forms and billing period continuity checks for specific utility classifications. |
| `conciliacion/services.py` | Automatic identification of rental contracts and lookup of rental transactions by period. |
| `facturacion/services.py` | Automatic classification of rental income and validation of rental revision reopening. |
| `contratos/services.py` | Identification of recorded rental income to protect contractual data. |
| `contabilidad/situacion_contrato.py` | Identification of rental income and related refunds when calculating contract balances. |
| `informes/irnr.py` | Selection of rental income and other property income for tax reporting. |

Some tests also depend on these identifiers because they exercise the corresponding application functionality.

#### Future improvements

- Define functional accounting classifications through configuration rather than hardcoded identifiers.
- Allow functional classifications to refer to either a category or a category/subcategory combination.
- Validate functional classifications against the configured accounting plan.
- Adapt the affected operations and their tests to use these definitions.
- Keep tax reporting classification rules independent of the structure of the general accounting plan.
- Review reports and templates for any remaining assumptions about specific accounting categories.
- Verify that the same functionality works with different accounting plans.

Generic accounting tests should continue to use independent, ad hoc accounting plans. Changes to a user's accounting plan should not require modifications to application code or generic tests.

Functional accounting classifications, classification-dependent behaviours and tax reporting rules should be treated as separate concerns. In particular, tax reporting rules should not constrain the structure of the user's accounting plan.

The solution should allow users to reorganise their accounting plans, including category and subcategory identifiers, without requiring changes to application code or tests. Functional tests should provide their own configuration for these dependencies, while generic tests should remain independent of any specific accounting plan.

## Accounting form validation

The accounting form follows:

```text
Validar
   ↓
Guardar
```

Validation computes automatic fields and a signature representing the validated state.

If protected form data changes afterward, saving fails and the user must validate again.

Blocking business validation should happen during `Validar`, not only during `Guardar`.

If validation is blocking:

```text
no firma_validacion
no Guardar button
```

The save path still rechecks domain rules defensively.

## Centralized creation of accounting records

Creating an accounting entry is a domain operation, not simply inserting an `ApunteContable`.

**All ordinary entry-creation workflows must use `preparar_registro_contable()`**, defined in `contabilidad/services.py`.

This common service coordinates, as applicable:

- Creation of `ApunteContable`.
- Persistent `DistribucionApunte` records for type-T properties.
- Creation of the associated `MovimientoPrevisto`, when requested.
- Identification and validation of the contract for rental income.
- Optional calculation of contract imputations, without persisting them prematurely.

Do not bypass this service by calling `crear_apunte_contable()` and `crear_movimiento_desde_apunte()` separately from routes, billing workflows or new import processes. These lower-level functions implement individual responsibilities; using them independently can omit required relationships or validations.

A `MovimientoPrevisto` persisted in the database must have exactly one economic origin:

```text
ApunteContable
    → MovimientoPrevisto

SolicitudReembolso
    → MovimientoPrevisto
```

Reimbursement movements must be created through `crear_movimiento_desde_solicitud()`, not through the accounting-entry creation workflow.

Contract imputations are persisted only when consumed by an invoice or reimbursement request, or when explicitly assumed by the owner. Calculating them does not constitute a historical allocation decision.

Services prepare and validate domain objects; routes or calling workflows own the transaction and commit.

**When adding a new way to create accounting records, extend or reuse these shared services instead of duplicating their logic.** Tests must verify the resulting relationships, not merely that the accounting entry was saved.

## Accounting entry and expected movement

Manual accounting-entry creation offers:

```text
☑ Generar movimiento previsto para conciliación
```

Default: checked.

When enabled, the expected movement is created in the same transaction.

Derived movement fields come from the accounting entry:

```text
inmueble
naturaleza
concepto
importe_esperado = apunte.total
contraparte = apunte.tercero_nombre
```

Expected dates are independent reconciliation data.

Rules:

```text
both empty       → valid
desde only       → valid
hasta only       → invalid
hasta < desde    → invalid
```

Never invent the expected bank date from `ApunteContable.fecha`.

`MovimientoPrevisto.apunte_id` remains nullable because reimbursement
movements originate from SolicitudReembolso. Every persisted expected movement
must reference exactly one of these two origins. This is enforced by a database
CHECK constraint.

## Accounting entry editing integrity

Accounting entry modification rules are centralized in
`contabilidad/services.py`.

`preparar_modificacion_apunte_contable()` validates proposed changes
without modifying persisted objects. Both form validation and
`modificar_apunte_contable()` use this function.

Restrictions are cumulative and depend on persisted relationships:

- Linked invoices protect the accounting data originating from billing.
- Linked rents protect their contractual identity and period.
- Partial or complete reconciliation protects property, nature, total
  and sign.
- Persisted imputations protect the data used to calculate allocation.

Reclassification as rent requires contract resolution and duplicate
checking when an expected movement already exists. Reconciled ordinary
income cannot be reclassified as rent.

`restricciones_edicion_apunte()` exposes protected attributes and
restriction messages using the same conditions and field definitions
as the validators.

The accounting form disables protected controls and filters available
classifications and treatments. Server-side validation remains mandatory.

Inactive properties and classifications may only be retained when they
match the original entry. New assignments to inactive elements are
rejected.

Form presentation is controlled through `contab.css`, using the
`formulario-apunte` class and its related selectors.

## Editing entries linked to expected movements

The accounting entry remains the source for derived economic/descriptive fields.

After an allowed edit, synchronize:

```text
inmueble
naturaleza
concepto
importe_esperado
contraparte
```

Do not overwrite:

```text
fecha_prevista_desde
fecha_prevista_hasta
estado
metodo_conciliacion
notas
```

For linked movements in:

```text
PENDIENTE
CANCELADO
```

the movement itself imposes no additional edit restriction.

For linked movements in:

```text
CONCILIADO
PARCIAL
```

protect changes to:

```text
inmueble
naturaleza
total
```

The amount protection compares accounting total, not only its internal composition.

Deleting an accounting entry is likewise forbidden if any linked expected movement is:

```text
CONCILIADO
PARCIAL
```

## Type-T expense distribution

An `Inmueble` of type `T` represents a common property container whose expenses belong analytically to its child properties.

A common expense is entered once on the `T`.

Creation generates persistent:

```text
DistribucionApunte
```

records for the child properties.

Each distribution stores:

```text
participacion
base
iva_importe
retencion_importe
total
```

The components are distributed independently and the final total is:

```text
total = base + iva_importe - retencion_importe
```

The persisted values are historical.

If property participation percentages change later, previous accounting reports must continue using the stored distribution.

A type-`T` container is not accounting output by itself.

Reports show its expenses through the corresponding child properties.

## Contract imputations

`ImputacionContrato` represents the portion of an expense attributed to one contract.

It may originate from exactly one of:

```text
ApunteContable
```

or:

```text
DistribucionApunte
```

For normal properties:

```text
ApunteContable
    ↓
ImputacionContrato
```

For type-`T` properties:

```text
ApunteContable
    ↓
DistribucionApunte
    ↓
ImputacionContrato
```

The model persists:

```text
base
iva_importe
retencion_importe
importe
```

with:

```text
importe = base + iva_importe - retencion_importe
```

Do not reconstruct those components later from only the total.

Accounting components are allocated independently to contracts so rounding remains coherent.

Temporal attribution uses:

```text
fecha
periodo_desde
periodo_hasta
dia_hasta_incluido
contract dates
```

The start date is always included.

The nullable boolean dia_hasta_incluido determines whether
the end date is included:
- True: include the end date.
- False: exclude the end date.
- None: the entry has no period.
When a period is present, both dates and
dia_hasta_incluido must be provided.

Annual and monthly periods can be entered using `aaaa`
and `mm/aaaa`, respectively.

Both formats automatically include the last day of the
period and select the corresponding criterion in the form.

The allocation rejects periods with no effective days.

Days not covered by any applicable contract remain attributable to the owner.

Historical report calculations use persisted imputations.

## Protecting persisted imputations

A persisted `ImputacionContrato` represents a historical allocation decision and must not silently become inconsistent with its source entry.

If an entry has persisted contract imputations, directly or through one of its distributions, modifications are rejected when they change:

```text
inmueble
fecha
naturaleza
base
iva_importe
retencion_importe
periodo_desde
periodo_hasta
dia_hasta_incluido
tratamiento
```

This protection applies both to:

```text
ApunteContable.imputaciones_contrato
```

and:

```text
DistribucionApunte.imputaciones_contrato
```

Descriptive changes that do not alter the historical allocation remain allowed.

Changing the reimbursement allocation criterion is also
allowed if all persisted imputations remain compatible
with the new allocation.

For example:

```text
notas
```

may still be corrected.

An accounting entry with persisted imputations cannot be deleted.

The downstream operation that created those imputations must first be undone when still reversible.

This follows the general rule:

```text
historical derived effect exists
    → protect source fields

fully reversible downstream operation
    → undo downstream operation first
    → correct source
    → perform operation again
```

## Negative accounting entries

`ApunteContable.importe_negativo` is a boolean indicating the sign
of an accounting entry.

Monetary values (`base`, `iva_importe`, `retencion_importe`, `total`)
are stored as non-negative magnitudes.

The sign belongs to the accounting entry as a whole.

Manual forms accept a negative base and normalize the stored magnitude
while setting `importe_negativo=True`.

Displayed amounts recover the sign, including the accounting list,
editing form and applicable reports.

A negative entry retains its accounting `naturaleza` and category.
Reports subtract its amounts from the original income or expense
category rather than moving them to the opposite category.

The expected bank movement uses the opposite nature when the entry
is negative:

```text
GASTO positive    → MovimientoPrevisto GASTO
GASTO negative    → MovimientoPrevisto INGRESO
INGRESO positive  → MovimientoPrevisto INGRESO
INGRESO negative  → MovimientoPrevisto GASTO
```

The expected bank amount remains positive.

The shared helper naturaleza_prevista_apunte() centralizes this rule.

Changes to the sign of an accounting entry must respect the same
historical protections as changes to its amount.

Income entries only support CONTABILIZAR.

Expense entries support CONTABILIZAR, REPERCUTIR and FACTURAR,
regardless of their sign.

Negative FACTURAR expenses are supported throughout the
ordinary invoice workflow.


## Expense reimbursement workflow

`REPERCUTIR` is implemented as a reimbursement workflow independent from ordinary invoice emission.

Pending expenses are calculated for a contract from accounting data and current unprocessed allocation candidates.

The user flow is:

```text
pending repercutible expenses
    ↓
select expenses
    ↓
review temporary calculation
    ↓
communicate externally
    ↓
Marcar como enviado
```

Confirmation persists atomically:

```text
ImputacionContrato(s)
SolicitudReembolso
SolicitudReembolsoLinea(s)
optional MovimientoPrevisto
```

Positive and negative REPERCUTIR entries may be included in the
same reimbursement request.

The prepared request calculates a signed balance:
- Positive balance: the tenant owes money. Create a
  MovimientoPrevisto INGRESO.
- Negative balance: the tenant has a credit. Create a
  MovimientoPrevisto GASTO for the absolute balance.
- Zero balance: no expected bank movement is created.
The request and its imputations are persisted even when the balance
is zero. This records that the selected entries have been compensated
and prevents them from reappearing as pending.

`SolicitudReembolsoLinea.importe` and `ImputacionContrato.importe`
retain positive magnitudes. Their accounting sign comes from the
original ApunteContable.

The request total uses the signed amounts of its lines.
`SolicitudReembolsoLinea` preserves which accounting origin was included in the request.

That origin is either:

```text
ApunteContable
```

or:

```text
DistribucionApunte
```

The expected movement represents the resulting payment or collection
between the tenant and the owner. No movement exists for a zero balance.

The original supplier payment remains a separate accounting/banking fact.

### Owner-assumed expenses

Pending reimbursable expenses may be assumed by the owner instead of being charged to the tenant.

This operation persists only the corresponding `ImputacionContrato` records with `asumido_por_propietario=True`. It does not create reimbursement requests or expected movements, modify the original accounting entry, or change the allocation criteria.

Both reimbursed and owner-assumed allocations prevent expenses from reappearing as pending and preserve the existing accounting-entry protection rules.

Economic reports exclude both pending and confirmed tenant reimbursements. Owner-assumed allocations remain part of the owner's expenses. Confirming a reimbursement request does not change the owner's economic results.

Owner-assumed allocations may be restored to pending status by deleting the corresponding allocation record. Other allocations and reimbursement requests remain unaffected.

The reimbursement listing displays owner-assumed expenses by accounting year, defaulting to the current year. Historical allocations remain persisted and accessible.

### Reimbursement request states

The request normally derives its operational state from its associated
expected movement.

A zero-balance request has no expected movement and is displayed as
`Sin movimiento`, with a total of `0,00`.

Such requests may be deleted while no other historical constraints
prevent the operation. Deletion also removes their imputations,
making the original entries pending for reimbursement again.

Current relevant states:

```text
PENDIENTE
PARCIAL
CONCILIADO
CANCELADO
```

The reimbursement listing shows active requests.

Deletion/undo rules:

```text
PENDIENTE
    → may be undone

CANCELADO
    → may be undone

PARCIAL
    → cannot be undone

CONCILIADO
    → cannot be undone
```

Undo removes atomically:

```text
MovimientoPrevisto
SolicitudReembolsoLinea(s)
ImputacionContrato(s)
SolicitudReembolso
```

Afterward, the original expense becomes pending for reimbursement again.

Do not add a generic independent editor for reimbursement lines or imputations.

The current lifecycle deliberately keeps those records tied to the reimbursement operation that created them.


### Reimbursement allocation integrity and traceability

`contabilidad/services.py` centralizes reimbursement allocation
analysis in `consultar_repartos_repercutibles()`.

`ApunteContable.criterio_reparto` is mandatory for REPERCUTIR
entries and NULL for other treatments.

- PERIODO: allocate by contract days within the expense period.
- FECHA: allocate to the contract applicable on the entry date,
  independently of the expense period.

The migration preserves the former implicit allocation rule.

`preparar_imputaciones_contrato()` centralizes criterion-based
allocation for individual and subdivided properties, supporting
an alternative criterion without modifying the entry.

Creation and editing validate the criterion in
`_datos_apunte_contable()`. Legacy service callers may omit
it; editing preserves the existing criterion.

The accounting form requires explicit selection for REPERCUTIR
and includes it in the validation signature.

`_validar_cambio_criterio_reparto()` permits changes only when
all persisted imputations match the new allocation by origin,
contract and accounting components.

Existing imputations, requests and reconciliations remain
unchanged.

Relations and reimbursement history display the current
criterion of each accounting source, not a historical snapshot.

The calculation compares current allocation candidates with
persisted imputations independently for each accounting entry
or child distribution.

All persisted imputations count towards the allocated amount,
including owner-assumed expenses and cancelled reimbursements.

New allocations are blocked when they would exceed the original
amount. Existing historical allocations are never automatically
modified.

`consultar_gastos_repercutibles()` and the accounting entry
relations screen reuse this analysis.

The relations screen supports `reembolso` as an origin and
allows navigation between requests, accounting sources,
expected movements and bank reconciliations.

Reimbursement deletion reuses the existing reversible operation.

`GET /reembolsos/historico` lists persisted requests by sending
year, with optional property and contract filters, regardless
of contract validity or expected movement state.

Zero-balance requests are included. The history is not an
audit log of deleted requests.

`MovimientoEconomico.solicitud_reembolso_id` provides navigation
from contract obligations to reimbursement relations.

Relevant regression tests:

- `tests/test_contabilidad_services.py`
- `tests/test_reembolsos_routes.py`
- `tests/test_relaciones_routes.py`
- `tests/test_situacion_contrato_routes.py`


## Accounting reports

Implemented reports:

- `Ingresos y gastos del año`: annual income and expense
  details for a selected property, with quarterly totals.
- `Detalle de ingresos y gastos`: annual economic detail
  grouped by accounting categories and subcategories,
  with optional EUR/CHF conversion.
- `IVA. Resumen anual`: quarterly and annual VAT-oriented
  summary across applicable properties.
- `IRNR. Modelo 210`: annual rental income and imputed
  property income declarations, with additional rental
  income shown separately.

All support HTML display and browser printing.
XLSX export is available for the first three reports.

Both income/expense reports support exporting all properties
to one workbook, with one independent worksheet per property.

Report preparation is separate from presentation. HTML and XLSX
reuse the same prepared accounting data; business calculations
must not be duplicated in templates or Excel generators.

Monetary values remain integer cents until presentation.
XLSX detail amounts are numeric euro values. Excel formulas
may sum cells but must not reproduce accounting allocation
or attribution logic.

Do not introduce a generic reporting framework.

### Accounting treatments

The common accounting semantics are:

- `CONTABILIZAR`: full recorded owner amount.
- `FACTURAR`: full original expense remains an owner expense. The later invoice generates a separate income entry.
- `REPERCUTIR`: only the residual owner expense belongs to the owner's economic results.

For `REPERCUTIR`, the owner base excludes both confirmed and pending tenant allocations. Owner-assumed allocations and amounts not attributable to any contract remain owner expenses.

Persisted allocations take precedence over calculated allocations for the same accounting origin and contract. Pending allocations reuse the existing contract allocation service.

For a distributed entry, the source base is the persisted `DistribucionApunte.base`, not the parent's full base.

Both income/expense reports omit entries whose residual owner base is zero.

Negative accounting entries retain their nature and category, and their signed amounts reduce the corresponding totals.

Historical distributions and persisted allocations are preserved.

Fiscal eligibility and deductibility are determined by the specific rules of each fiscal report.


### Annual income and expense report

The preparation function is
`preparar_ingresos_gastos_anuales()`.

It returns four quarterly groups, their detail entries and totals,
annual totals, and expense categories obtained dynamically
from `contab.ini`, preserving category order and names.

Expense subcategories contribute to their parent category.
Inactive categories remain available for historical entries.

The detailed columns are:

```text
Date | Concept | Income | Expense categories... | IVA | Retention
```

Amounts are accounting bases. IVA and retention refer to income
entries and are shown separately. Expense IVA is not shown.

The total expense amount is retained in the prepared data but
appears only in the quarterly and annual summary rows,
not as a detail column.

For a selected property:

- its own entries are shown;
- a type-T property's own entries use their complete amounts;
- a child property also includes the persisted parts distributed
  from its type-T parent, for both income and expense entries.

### Property selection

The income/expense report accepts any selected property,
including inactive properties and type-T parents.

Selecting `todos` does not render a consolidated HTML report.
It exports an XLSX workbook containing an independent worksheet
for every property, including type-T parents and their children.

Worksheets are not added together: a parent's full entry and
the corresponding child distributions represent different views
of the same accounting event.

The `IVA. Resumen anual` report retains its own selection rules,
implemented in `seleccionar_inmuebles_exportacion_iva()`:

- active non-T properties are included;
- inactive non-T properties are included when they have
  applicable entries during the selected year;
- type-T properties are excluded as independent summary rows;
- child properties can be included through persisted distributions.

This selection function remains in use despite its historical name.
It must not be removed with the obsolete CSV/ZIP export code.


### Detailed income and expense report

The report `Detalle de ingresos y gastos` provides an annual
economic view of a property based on the accounting plan,
rather than a specific fiscal classification.

Implementation:

- Accounting preparation:
  `src/contab/informes/detalle_ingresos_gastos.py`.
- Web route:
  `detalle_ingresos_gastos()` in `informes/routes.py`.
- HTML template:
  `informes/templates/informes/detalle_ingresos_gastos.html`.
- XLSX generation:
  `generar_xlsx_detalle_ingresos_gastos()` in
  `informes/xlsx.py`.
- Presentation styles:
  the dedicated report section in `static/css/contab.css`.

#### Report preparation

The preparation is divided into two functions:

- `preparar_apuntes_detalle_ingresos_gastos()` selects the
  applicable accounting entries and determines their signed
  owner amounts.
- `preparar_detalle_ingresos_gastos()` organizes those entries
  into the report hierarchy and calculates the totals.

The prepared structure consists of:

    DetalleIngresosGastos
        BloqueDetalle
            GrupoDetalle
                LineaDetalle
                SubgrupoDetalle
                    LineaDetalle

Each group, subgroup and block retains its corresponding
total. The report also contains the final economic result.

The report uses accounting bases, excluding VAT and withholding.

It preserves persisted distributions and contract imputations.
Negative entries retain their original accounting nature.

The economic result is total income minus total expenses.
It must not be interpreted as a fiscal taxable base.

The annual income/expense report and the detailed income/expense
report currently use equivalent owner-amount criteria, but
retain independent report preparation functions.

Small accounting operations may be shared when their semantics
are genuinely identical.

Do not force different reports to share selection,
classification or amount-calculation policies.

Future fiscal reports may require different classifications,
eligibility criteria, depreciation calculations or entries
from previous accounting years.

Introduce shared abstractions only when concrete implemented
reports demonstrate the need.

#### Accounting hierarchy

Groups correspond to accounting categories and subgroups
correspond to their subcategories.

Numeric accounting codes determine the presentation order.

Subgroup codes are composed from the category code and its
relative subcategory code.

Accounting entries continue to store the stable mnemonic
category and subcategory identifiers, not their presentation
codes.

Direct group entries appear before the subgroups.

Within each group or subgroup, entries are ordered by date
and accounting-entry identifier.

Inactive categories and subcategories remain valid for
historical entries.

Empty groups and subgroups are omitted. Groups containing
entries with a zero net amount are retained.

Undefined categories, undefined subcategories and
inconsistencies between entry nature and category nature
are reported as errors rather than silently ignored.

#### Monetary conversion

EUR remains the accounting currency.

All prepared accounting amounts are expressed as integer cents.

Optional conversion to CHF is a presentation operation and
does not modify or persist accounting data.

Reusable monetary functions:

- `texto_a_tipo_cambio()` in `contab/formato.py` parses a
  strictly positive decimal exchange rate using a comma
  as the decimal separator.
- `convertir_importe()` in `contab/calculos.py` converts
  integer-cent amounts using `Decimal` and `ROUND_HALF_UP`.
- `tipo_cambio_inverso()` in `contab/calculos.py` calculates
  the reciprocal exchange rate rounded to four decimals.

The exchange rate represents CHF per EUR.

Each displayed CHF amount is converted independently from
its corresponding EUR amount.

Subtotals, group totals, block totals and the economic
result are calculated in EUR before conversion.

Do not calculate CHF totals by adding previously rounded
CHF detail amounts.

Small differences between the sum of displayed CHF amounts
and their corresponding total are therefore intentional.

Exchange rates are entered manually for each consultation.
They are not persisted or obtained from external services.

#### Property selection and consultation

The report uses a single GET route for HTML and XLSX:

    /informes/detalle-ingresos-gastos

Supported query parameters:

- `anio`
- `inmueble_id`
- `mostrar_chf`
- `tipo_cambio`
- `exportar`

XLSX export is requested through `exportar=xlsx`.

The special property selection `todos` produces an
informational message when consulted in HTML.

Actual report preparation for all properties is deferred
until XLSX export is requested.

All properties are eligible, including inactive properties,
type-T parents, their children and properties without
accounting activity during the selected year.

Printing and export actions are offered after consultation.

The export URL retains the parameters of the completed
consultation, rather than the current editable form values.

Client-side JavaScript temporarily disables printing and
export when the effective form parameters differ from
the consulted parameters.

Restoring the original parameters enables the actions again.

No consultation state is stored in the database or Flask session.
The export route remains independently callable and validates
its own parameters.

An export reproduces the selected report parameters using
current accounting data. It is not a persisted report snapshot.

#### XLSX generation

The XLSX generator consumes the same prepared report
structure as the HTML template.

It does not repeat accounting selection, distribution
or contract-attribution calculations.

Each property has an independent worksheet.

Reuse `_nombre_hoja_inmueble()` for valid and unique worksheet
names and `_texto_excel()` for accounting text that could
otherwise be interpreted as an Excel formula.

The detail columns are:

    Date | Concept | EUR

or:

    Date | Concept | EUR | CHF

Dates and EUR amounts are written as native spreadsheet
values, not formatted text.

EUR subtotal and total formulas reference only their
immediate components:

- subgroup totals reference their detail rows;
- group totals reference direct detail rows and subgroup totals;
- block totals reference group totals;
- the economic result subtracts the expense block total
  from the income block total.

This avoids double-counting intermediate totals.

Monetary total formulas are rounded to two decimal places.

When CHF conversion is enabled, each worksheet contains:

- `C3`: editable direct exchange rate;
- `C4`: reciprocal exchange rate formula.

CHF formulas reference the corresponding EUR cell and
the absolute exchange-rate reference `$C$3`.

Every CHF total is converted directly from its EUR total.

Exchange-rate changes in one worksheet do not affect
the other worksheets.

Spreadsheet numeric precision and regional number formatting
depend on the spreadsheet application. Do not convert numeric
amounts into text merely to enforce decimal separators.

The workbook is generated in memory and requires no
temporary server files.

#### Presentation and printing

The HTML and XLSX representations preserve the same
economic hierarchy and totals.

Both support A4 portrait printing.

XLSX printing fits the report to one page horizontally
without restricting the number of vertical pages.

Column headings are repeated on printed pages.

Visual spacing distinguishes consecutive subgroups,
groups and the main report blocks.

The XLSX report uses Liberation Sans, numeric amount
formatting, indentation and emphasized subtotal and total rows.

Presentation adjustments must not change the accounting
values or formula dependencies.

#### Tests

The implementation is covered by:

- `tests/test_detalle_ingresos_gastos.py`:
  economic selection, grouping, ordering and totals.
- `tests/test_formato.py`:
  exchange-rate parsing and validation.
- `tests/test_calculos.py`:
  monetary conversion and rounding.
- `tests/test_informes_routes.py`:
  HTML consultation, validation, property selection
  and XLSX download integration.
- `tests/test_informes_xlsx.py`:
  workbook structure, native cell types, formula dependencies,
  exchange-rate references and presentation settings.

`openpyxl` reads and writes spreadsheet formulas but does
not evaluate them.

Automated tests verify formula construction and references.
Actual recalculation and print layout must also be checked
in a spreadsheet application.

Browser interaction and responsive layout are checked
manually without introducing additional browser automation
dependencies.



### Annual IRNR report

Calculation services: `src/contab/informes/irnr.py`.
Tests: `tests/test_irnr.py` and `tests/test_informes_routes.py`.

The report is read-only and requires no additional persistence.

Relevant design decisions:

- Annual rental income grouping from 2024 onwards.
- Ordinary rental income includes independent P/G properties.
  Commercial rents are excluded under the assumption that
  withholding fully covers their tax liability.
- Imputed income considers vacant days in all property types,
  including inactive properties within their ownership period.
- Accounting amounts represent the full property. Apply
  `porcentaje_titular` once, never `porcentaje_derecho`.
- Occupancy uses actual contract start and end dates, not
  contractual expiration or billing dates. Acquisition day
  is included and transmission day excluded.
- Current-year calculations stop at today's date.
- Type-T properties use participation-weighted vacant days
  for their children, without premature rounding. The fiscal
  treatment of fractional equivalent days requires review.
- Missing cadastral values and invalid participation totals
  must produce warnings rather than misleading calculations.
- No expense deductions are currently implemented.
- `ING_OTRAS_RENTAS` is shown separately for information.
  Community certificates and payments on account require
  review before determining filing obligations.

The HTML report uses compact read-only fields to facilitate
copying data into the tax return. Reuse shared form styles.
Keep each declaration together when printing.

### Annual IRPF report

The annual IRPF report and its XLSX export are complete
within the agreed functional scope.

The HTML presentation has been validated by the user
against Renta WEB.

Both formats use real accounting, contractual and fiscal data
and share the same report preparation services.

Property and lifetime usufruct depreciation, ordinary rental
income reductions, fiscal expense classification, expense
deduction limits and Annex D supplier breakdown are implemented.

Special fiscal regimes and the limitations documented below
remain outside the current implementation scope.

The user retains responsibility for validating the fiscal
results against Renta WEB before submitting the tax return.

Route:

- `GET /informes/irpf`
- `POST /informes/irpf`

Implementation:

- `src/contab/informes/routes.py`
- `src/contab/informes/irpf.py`
- `src/contab/informes/gastos_irpf.py`
- `src/contab/informes/amortizacion_irpf.py`
- `src/contab/informes/services.py`
- `src/contab/informes/templates/informes/irpf.html`
- `src/contab/periodos.py`
- `src/contab/fiscalidad.py`
- `src/contab/calculos.py`
- `src/contab/informes/xlsx.py`

Tests:

- `tests/test_informes_irpf.py`
- `tests/test_informes_routes.py`

`preparar_informe_irpf()` coordinates the following stages:

- `_determinar_periodos()`
- `_preparar_ingresos()`
- `preparar_gastos_irpf()`
- `_preparar_detalle()`
- `preparar_amortizacion_irpf()`
- `_preparar_resumen()`
- `_preparar_desglose_proveedores()`

The report uses structured data rather than generated HTML
inside calculation services.

HTML presentation and XLSX export share the same prepared
report data and fiscal calculation logic.

Spreadsheet formulas implement simple calculations without
duplicating accounting allocation or complex fiscal rules.


#### Report structure

The report contains:

- Property identification, ownership and annual fiscal data.
- Depreciation calculation and supporting data.
- Fiscal summary by contract.
- Annual repair and maintenance expense deduction limit.
- Annex D supplier breakdown.
- Expense allocations in a single compact table.
- Chronological detail by contract and vacant period.
- Rental income pending contract assignment, when applicable.
- Income attributed by owners' associations, when applicable.
- Final fiscal control totals.

The final control totals are:

- Imputed real-estate income.
- Reduced net rental income.
- Withholdings.

Output VAT is complementary accounting information and is
shown separately from rental income, as are withholdings.

VAT and withholding columns are omitted when there is no
corresponding information in the report.

#### Established design decisions

- One report per independent property or type-T parent.
- Type-T reports include all their child units.
- Child units cannot be selected as independent fiscal reports.
- Include inactive properties for historical consultation.
- Use actual calendar dates and contract periods.
- Use simultaneous property uses in Renta WEB for subdivided
  properties, rather than fictitious equivalent contract dates.
- Preserve the precision of participation-weighted days.
- Aggregate vacant periods into a single fiscal summary block.
- Chronological vacant-period details contain only dates and
  number of days, without economic entries.
- Preserve persisted spatial and temporal accounting allocations.
  Do not repeat allocations already made by accounting services.
- Allocate annual expenses between the applicable periods.
- Show allocations to vacant periods in the allocation section,
  excluding their amounts from deductible rental expenses.
- Accounting classification remains independent from the
  fiscal classification used in the report.
- Accounting amounts and cadastral values represent 100 %
  of the property, regardless of the user's ownership share.
- Acquisition amounts represent the full acquired property
  or the full usufruct right.
- `porcentaje_titular` represents the user's share in the
  property or usufruct right.
- `porcentaje_derecho` represents the valuation of the right
  relative to full ownership, not an additional ownership share.
- Apply the ownership share only once when calculating
  the amounts attributable to the taxpayer.
- Historical depreciation is not necessarily complete.
  Only amounts actually registered in Contab may be accumulated.
- Do not persist calculated depreciation automatically.
- Do not include documentary references in the report.

The user controls the final fiscal adjustments and the
registration of actually applied depreciation.

No additional database migrations are required by the
completed report and XLSX export.


#### Rental and vacant periods

Rental periods are obtained from actual contracts.

- Contract start and termination dates are inclusive.
- Contract expiry and billing start dates do not limit
  the rental period.
- Original contract dates and tenant tax identifiers
  are preserved.
- Periods are limited to the selected fiscal year and
  the property's ownership period.
- The acquisition date is inclusive and the transfer
  date is exclusive.
- The entire selected fiscal year is considered, even
  when the year has not yet ended.
- Current-year reports are provisional because accounting
  entries and contract information may still change.
- Fiscal years that have not yet started contain no periods.
- `_titularidad_ejercicio()` applies these rules consistently
  to occupancy periods and imputed income calculations.
- Child units inherit the ownership period of their parent.
- Overlapping contracts within the same unit are rejected.
- Simultaneous contracts in different child units are supported.

The common module `periodos.py` provides
`periodo_titularidad()` and `intervalos_contratos()`,
shared by the IRPF and IRNR reports.

#### Imputed real-estate income

The calculation is implemented for fiscal years 2015–2026.

- For 2015–2022, the reduced rate applies when the general
  cadastral revision became effective during the fiscal
  year or the preceding ten fiscal years.
- For 2023–2026, the reduced rate applies to qualifying
  revisions effective from 2012 onwards.
- The regime applicable from 2027 requires a separate
  implementation.

The calculation uses the full cadastral value, the applicable
imputation rate, participation-weighted vacant days, the
number of days in the fiscal year and the taxpayer's ownership
share.

The valuation percentage of a usufruct right does not reduce
imputed real-estate income.

Amounts are rounded only at the end of the calculation.

Missing cadastral data, unknown revision years, inconsistent
child-unit participations and unsupported fiscal regimes
produce an incomplete calculation rather than a zero amount.

The reason is displayed in the fiscal summary. The final
control totals reuse the same calculated amount.

The common module `fiscalidad.py` provides:

- `porcentaje_imputacion_irpf()`: year-specific IRPF rules.
- `calcular_renta_imputada()`: monetary calculation shared
  by IRPF and IRNR.

#### Accounting entries and income

Accounting entries are selected according to their accounting
date and the requested fiscal year.

All accounting entries belonging to the selected year are
considered, even when their date is later than the date
of consultation.

Future fiscal years are excluded.

Rental income is assigned to contracts using existing invoice
and expected-movement links, accounting periods or applicable
contract dates.

Income that cannot be assigned reliably is presented separately
rather than silently excluded or attributed to another contract.

Income attributed by owners' associations is shown in a separate
section and is not included in rental income totals.

The common function `destinos_apunte()` in
`informes/services.py` preserves and validates existing spatial
accounting distributions.

The detailed report preserves full accounting amounts.
The fiscal summary applies the taxpayer's ownership share
after grouping the corresponding amounts.

#### Expenses and allocations

Expense preparation is implemented in
`informes/gastos_irpf.py`.

The same preparation process handles ordinary expenses,
annual expenses and spatial or temporal allocations.

Current functional criteria:

- Include expenses with treatment `CONTABILIZAR` or `FACTURAR`.
- Exclude all expenses with treatment `REPERCUTIR` from
  this report, including portions borne by the owner.
- Preserve the original expense when it is subsequently
  invoiced to a tenant.
- Preserve the sign of negative accounting entries.
- Use accounting bases; supported VAT treatment is not yet
  implemented as part of fiscal classification.
- Use the accounting entry date to select the fiscal year.
- Use the expense period to determine its allocation.
- Expenses without a period are treated as punctual expenses.
- Annual expenses must explicitly cover the entire calendar year.
- Preserve historical spatial distributions and percentages.
- Preserve existing contract allocations and calculate
  only the portions that still require allocation.
- Exclude expenses attributed to vacant periods from the
  rental expense totals.

The exclusion of repercuted expenses is specific to the current
IRPF report design. It does not modify the treatment of those
expenses in the other accounting reports and requires review
before final fiscal validation.

Ordinary expenses spanning two fiscal years are selected
according to their accounting date.

A portion corresponding to the preceding year may be assigned
to a contract that continues in the selected year.

Amounts that cannot be assigned to periods included in the
report are preserved separately in `importe_fuera_periodos`.
They are not included in the fiscal summary.

No expense is automatically transferred to another fiscal year.

#### Fiscal expense classification

Fiscal classification is independent of the accounting plan.

The `[clasificacion_fiscal_irpf]` section of `contab.ini`
defines fiscal categories using the following structure:

    CODE = Name | Treatment | Accounting classifications

Supported treatments:

- `DEDUCIR`: deductible expenses, subject to fiscal rules.
- `AMORTIZAR`: expenses subject to depreciation.
- `IGNORAR`: expenses explicitly excluded from fiscal calculations.
- `REVISAR`: expenses requiring a fiscal classification decision.

Multiple accounting categories and subcategories may map
to the same fiscal category.

An explicit subcategory mapping takes precedence over
its parent category mapping, regardless of declaration order.

Fiscal categories without default accounting mappings are
allowed for future individual assignment.

All accounting expense classifications must have a default
fiscal mapping, including inactive historical classifications.

The configuration loader rejects invalid treatments,
unknown accounting references, income references,
duplicate mappings and missing expense mappings.

Fiscal categories preserve their declaration order for
subsequent report presentation.

The configuration functionality is implemented in
`config.py`:

- `CategoriaFiscalIRPF`
- `cargar_clasificacion_fiscal_irpf()`
- `resolver_clasificacion_fiscal_irpf()`

The accounting configuration loader remains independent
of fiscal configuration.

`ApunteContable.clasificacion_fiscal_irpf` is a nullable field
reserved for individual fiscal classification overrides.
NULL will retain the configured default classification.
The IRPF report and editing forms do not use this field yet.

Fiscal classification must not affect other accounting
reports at this stage.

Expenses with accounting treatment `REPERCUTIR` remain
excluded before fiscal classification.

Fiscal configuration is loaded and validated when the
user requests an annual IRPF report.

Configuration errors prevent report generation but do
not affect application startup or other accounting reports.

Fiscal classification is resolved in `preparar_gastos_irpf()`
before calculating expense allocations.

Only expenses classified as `DEDUCIR` are passed to
the existing expense allocation functionality.

Fiscal category identifiers are used for aggregation,
while fiscal category names are used for report presentation.

The fiscal summary preserves the declaration order of
the configured fiscal categories.

Expenses classified as `IGNORAR` are excluded from
the report.

Expenses classified as `AMORTIZAR` or `REVISAR` are
preserved as `GastoComplementarioIRPF` elements,
defined in `informes/gastos_irpf.py`.

Each element preserves the original accounting entry
identifier, property or unit, date, concept, fiscal
category name and signed accounting base.

These expenses are not allocated to contracts and do
not contribute to deductible rental expenses.

`InformeIRPF` exposes two separate collections:

- `gastos_amortizables`
- `gastos_pendientes_revision`

Both collections are presented using the same Jinja macro,
`tabla_gastos_complementarios`, in `informes/irpf.html`.

The corresponding sections are hidden when empty.

Expenses requiring fiscal review include an edit link
to the existing accounting entry editing route.

The edit form opens in a new browser tab, preserving
the report in the original tab.

Edit links are excluded from the printed report.

Individual fiscal assignment remains pending.

#### Expense allocation data

`gastos_irpf.py` defines:

- `ImputacionIRPF`: amount, destination period, effective
  allocation dates, days and historical participation.
- `RepartoIRPF`: original accounting entry information,
  allocations and amounts outside the report periods.

Both ordinary and allocated expenses use the same structure.

The `mostrar` attribute determines whether an expense must
also appear in the visible allocation section.

The chronological detail and fiscal summary reuse the
prepared allocations without recalculating them.

The sum of allocated amounts and amounts outside the report
periods must equal the original accounting amount.

`repartir_importe_por_pesos()` in `calculos.py` provides
proportional monetary allocation, shared with accounting services.

It preserves the original total in cents and prevents rounding
from producing allocations with the opposite sign.

#### Allocation presentation

All allocations are presented in a single table with one
shared header.

Each accounting entry uses a separate HTML table body.
Common cells span the corresponding allocation rows.

The background colour alternates by accounting entry rather
than by individual allocation.

Allocation dates are shown only when they differ from the
original expense period.

The table preserves original amounts, destinations, allocation
days, applicable historical participation percentages and
allocated amounts.

Individual allocation totals are not repeated when the
original amount already provides the necessary control figure.

Amounts outside the report periods are identified explicitly.

Ordinary expenses that do not require visible allocations
appear directly in the contract detail.

An internal link at the end of the report allows the user
to return to its beginning without repeating the consultation.

Annual expenses do not require allocation presentation
merely because they cover the entire fiscal year.

Expenses assigned entirely to a single contract appear
directly in its accounting detail and fiscal summary.

Expenses assigned entirely to a vacant property are omitted
when no actual allocation is required.

The allocation section retains spatial distributions,
actual temporal allocations and amounts outside the
reporting periods.

This criterion applies equally to HTML and XLSX.


#### Depreciation

Depreciation is implemented in
`informes/amortizacion_irpf.py`.

The public function `preparar_amortizacion_irpf()` returns
an `AmortizacionIRPF` object containing the calculation data
and the amounts allocated to each rental period.

The calculation is performed for the full property or
usufruct right before applying the taxpayer's ownership share.

Current implementation:

- Full ownership uses the greater of the acquisition cost
  attributable to the building and its cadastral building value.
- The building acquisition cost also determines the accumulated
  depreciation limit.
- Lifetime usufruct uses the acquisition cost of the right,
  including acquisition expenses, without excluding land value.
- Usufruct depreciation is additionally limited by gross
  rental income.
- The valuation percentage of the usufruct right is not
  applied to the acquisition cost or rental income.
- The depreciation rate is currently 3 %, encapsulated in
  `_porcentaje_amortizacion()`.
- Rental periods are weighted by their actual days and,
  for subdivided properties, by each unit's participation.
- Calendar-year calculations include leap years.
- Vacant periods generate no depreciation.
- Monetary allocations preserve the calculated total in cents.
- Ownership-adjusted allocations preserve the ownership-adjusted
  total through cumulative rounding.

The `amortizacion_aplicada` field stores the depreciation
of the full property or usufruct right, not the amount
corresponding to a particular taxpayer.

Previous years' registered amounts are used to calculate
remaining depreciation limits. Missing historical records
are not reconstructed.

Calculated depreciation is never persisted automatically.

`AmortizacionIRPF.total` and `total_titular` provide the full
and ownership-adjusted amounts respectively.

The fiscal summary reuses `importes_titular` rather than
recalculating depreciation or applying the ownership share again.

The HTML depreciation section precedes the fiscal summary
and displays both depreciation totals.

Missing calculation data is represented by `None`, distinct
from a calculated zero amount.

`FilaResumenIRPF.total` returns `None` when any of its
component amounts is unknown. This uncertainty propagates
to dependent net income amounts and final control totals.

The depreciation service and presentation are covered by
tests in `test_informes_irpf.py` and `test_informes_routes.py`.

The schema already includes `ElementoAmortizable`,
`ElementoAmortizableApunte` and `AmortizacionElemento`
for future depreciation of improvements and movable assets.

Improvements will contribute to property depreciation, retaining
the annual history in `DatosFiscalesInmueble`. Movable assets
will have their own annual depreciation records.

Accounting entry links are optional and many-to-many.
Historical accumulated depreciation may be entered with its
cutoff year without reconstructing the original accounting entries.
No special historical import workflow is planned.

Calculation, registration and UI functionality remain pending.


#### Registering applied depreciation

The annual IRPF report allows the user to register
calculated depreciation explicitly.

The Register action is displayed next to the full depreciation
amount when the fiscal record exists, the calculation is
available and the registered amount differs from the result.

The action submits a POST request to the existing IRPF route.

The report is recalculated on the server and the submitted
expected amount is checked against the calculated amount
before updating the fiscal record.

Only `DatosFiscalesInmueble.amortizacion_aplicada` for the
selected property and fiscal year is modified.

The stored amount is `AmortizacionIRPF.total`, without
applying the ownership percentage.

A calculated zero is a valid amount.

After registration, the user is redirected to the depreciation
section of the same report.

GET requests never modify fiscal data.

The registration action is excluded from printing.

Tests in `test_informes_routes.py` cover registration,
replacement, unchanged amounts, zero depreciation,
invalid requests and preservation of other fiscal data.

No database changes or migrations are required.

#### Rental income reductions

Rental income reduction functions are implemented directly
in `informes/irpf.py`.

- `porcentaje_reduccion_arrendamiento_irpf()` determines
  the proposed ordinary reduction percentage.
- `calcular_reduccion_arrendamiento_irpf()` calculates
  the monetary reduction.

The current implementation assumes that type-P properties
are rented as the tenant's permanent residence.

The contract start date is used as the contract
celebration date.

The proposed percentages are:

- 60 % for fiscal years up to 2023.
- 60 % from 2024 for contracts signed before May 26, 2023.
- 50 % from 2024 for contracts signed on or after May 26, 2023.
- 0 % for non-residential properties.

For contracts subject to the regime introduced in
December 2026, 50 % remains a proposal requiring user review.

Special reduction percentages and specific extension regimes
are deliberately not determined automatically.

The reduction is calculated separately for each contract
and applied only to positive net rental income.

The calculation uses amounts already adjusted to the
taxpayer's ownership share.

Unknown net income produces an unknown reduction when
a reduction percentage applies.

`ResumenIRPF.porcentajes_reduccion` stores the effective
percentage for each contract, separately from monetary rows.

The percentages are not added together.

The HTML summary displays both the effective percentage
and the monetary reduction. Residential contracts retain
these rows even when the effective percentage is zero.

The percentage label explicitly indicates that user
review is required.

Non-residential property reports omit both reduction rows.

Users may override the proposed percentages independently
for each residential rental contract.

`preparar_informe_irpf()` accepts an optional
`porcentajes_reduccion` dictionary indexed by contract ID.
Percentages are expressed in hundredths of a percentage point.

`_preparar_porcentajes_reduccion()` validates the overrides
and determines the effective percentages.

The web route accepts `reduccion_<contract_id>` query
parameters, parsed by `_leer_porcentajes_reduccion_irpf()`.

The compact, non-printable form accepts percentages
between 0 and 100 with up to two decimal places.

Recalculating the report preserves the selected percentages.
A new ordinary consultation restores the default percentages.

The depreciation registration action preserves the
customized report parameters through submission and redirect.

Percentage overrides are not persisted.

Tests are located in `test_informes_irpf.py` and
`test_informes_routes.py`.

No additional modules, configuration fields, database
changes or migrations are required.

#### Repair and maintenance expense deduction limit

The annual expense deduction limit is calculated in
`informes/irpf.py`.

`LimiteGastosIRPF` contains:

- `ingresos`: original signed annual rental income.
- `limite`: maximum deductible amount.
- `gastos`: expenses subject to the limit.
- `deducibles`: deductible expenses for the fiscal year.
- `pendientes`: expenses exceeding the limit.

`ResumenIRPF.limite_gastos` exposes this information,
or `None` when no relevant expenses exist.

The limit currently applies to the fiscal category
identified by the stable code `REPARACIONES`.

`_calcular_limite_gastos()` receives annual amounts
already adjusted to the taxpayer's ownership share.

The calculation is performed for the entire property,
including all child units of subdivided properties.

The limit is not applied independently to each contract.

The original signed income is preserved independently
of the deduction limit, which cannot be negative.

Both HTML and XLSX display the actual income rather than
substituting the deduction limit for negative income.

Accounting expenses, allocation results and Annex D
supplier amounts remain unchanged.

When the deduction limit is exceeded:

- For a single contract, the deductible expense amount
  is used to calculate net rental income.
- For multiple contracts, the global deductible amount
  and outstanding expenses are calculated, but individual
  net rental income amounts remain undetermined.

The uncertainty propagates to rental income reductions
and the final reduced net income control total.

The allocation method used by Renta WEB when the global
limit is exceeded by multiple contracts remains to be
verified.

The HTML report displays the limit information in the
`limite-gastos-irpf` section.

The generic `fila_importe` template macro is shared
by the depreciation and expense deduction limit sections.

Tests cover the annual limit, ownership adjustments,
multiple contracts, preservation of accounting amounts
and conditional HTML presentation.

No database changes are required.

Future extensions:

- Include financing expenses in the combined deduction limit.
- Register outstanding expenses by fiscal year of origin.
- Apply outstanding expenses from previous fiscal years
  according to their deduction priority and expiration.
- Determine the allocation of deductible expenses between
  contracts when the annual property limit is exceeded.

#### Annex D supplier breakdown

The annual IRPF report includes a supplier breakdown
for the relevant fiscal expense categories.

Supplier identification and accounting entry identifiers
are preserved in `RepartoIRPF` and `LineaIRPF`.

The breakdown is prepared from the existing contract
expense detail, without recalculating accounting allocations.

The supported fiscal category identifiers and individual
supplier limits are:

- `REPARACIONES`: five suppliers.
- `FORMALIZACION`: two suppliers.
- `DEFENSA_JURIDICA`: two suppliers.
- `SERVICIOS_PERSONALES`: two suppliers.

These limits correspond to the 2025 official Annex D model.

Expenses are grouped independently for each contract and
fiscal category, using normalized supplier tax identifiers.

Suppliers are ordered by accumulated expense amount,
with their tax identifier as a deterministic secondary key.

Expenses exceeding the individual supplier limit and expenses
without a supplier tax identifier remain individually available.

Ownership adjustments use cumulative monetary rounding
to preserve consistency with the fiscal summary.

The data structures are:

- `ProveedorIRPF`
- `GastoProveedorIRPF`
- `DesgloseProveedoresIRPF`

`InformeIRPF.desglose_proveedores` exposes the prepared data.

The HTML report presents individual supplier totals and,
where applicable, the detail and subtotals of remaining
expenses.

Individual expense rows include edit links opening the
existing accounting entry form in a new browser tab.

The edit link macro is shared with the expenses requiring
fiscal review section.

The supplier breakdown does not modify accounting entries
or require database schema changes.


#### XLSX export design

The IRPF report is exported as a single worksheet per
independent or subdivided property, following the same
section order as the HTML report.

The existing IRPF route accepts the `exportar=xlsx`
query parameter, preserving the selected property,
fiscal year and customized reduction percentages.

`generar_xlsx_irpf()` in `informes/xlsx.py` coordinates
the export using the prepared `InformeIRPF` object.

Each section is written by a dedicated function that
returns the next available worksheet row.

The initial implementation includes property identification,
ownership data, annual fiscal data and child units.

Dates, amounts and percentages are exported as native
Excel values. Unknown values are represented by empty cells.

The worksheet is editable and configured for printing
on A4 paper, one page wide, with unlimited vertical pages.
The HTML report and XLSX export must share the same
prepared report data.

Complex fiscal calculations and accounting allocations
are performed by Contab.

Export their results as numeric values rather than
reimplementing those calculations in Excel.

Preserve simple calculations as spreadsheet formulas
where practical, including:

- Subtotals and totals.
- Percentage applications.
- Basic arithmetic.
- Net and reduced net income.
- Fiscal control totals.

Percentage inputs must be exported as editable numeric
cells with percentage formatting.

Rental income reduction formulas use the editable
percentage and positive net rental income.

Reduction percentages must be numeric and within the
range from 0 % to 100 %.

Missing or invalid percentages leave the reduction and
reduced net income undetermined.

An explicitly entered zero percentage remains valid.

Monetary formulas must preserve cent-level rounding.

Control totals must reference the corresponding calculated
summary cells instead of duplicating fixed amounts.

Changes to editable cells must propagate automatically
to dependent formulas.

Preserve the distinction between zero amounts and amounts
that could not be calculated.

Exporting or editing a spreadsheet must not modify
persistent accounting or fiscal data.

The XLSX export includes depreciation, the fiscal summary
by contract and the annual repair expense deduction limit.

`FilaResumenIRPF.codigo_fiscal` preserves the stable fiscal
category identifier independently of its configured name.

Depreciation amounts calculated by Contab are exported as
editable full-property amounts for each contract.

Spreadsheet formulas apply the ownership percentage using
cumulative rounding and link the resulting amounts to
the fiscal summary.

The summary uses formulas for expense totals, net income,
rental income reductions and reduced net income.

The annual repair expense deduction limit is calculated
from the corresponding summary cells.

When the annual limit is exceeded and multiple contracts
exist, formulas leave individual net income amounts
undetermined.

Cell references are obtained during worksheet generation,
avoiding dependencies on fixed row numbers.

Formulas preserve the distinction between unknown amounts
and calculated zeros.

The workbook is configured for automatic recalculation.

The XLSX export also includes vacant periods and
imputed real-estate income.

Vacant days are calculated from editable date cells.
For subdivided properties, equivalent vacant days
are weighted using the participation percentages
referenced from the property header.

Imputed income is calculated using the cadastral value,
equivalent vacant days, ownership percentage and
editable fiscal imputation percentage.

Contab determines the initial fiscal imputation
percentage. Excel does not reproduce the fiscal rules
for determining that percentage.

Missing fiscal data must not be interpreted as zero.

Cell alignment follows the visual structure of each
section rather than the cell data type:

- Property identification and fiscal data: left-aligned values.
- Fiscal summaries and contract columns: right-aligned values
  and corresponding column headings.
- Descriptive labels and texts: left-aligned.

The shared cell-writing helpers support explicit alignment.

The XLSX export includes the supplier breakdown (Annex D),
grouped by contract and fiscal category.

It reuses the supplier selection and ownership-adjusted
amounts prepared by the IRPF service.

Remaining suppliers and expenses without tax identification
are itemized separately.

Subtotals and totals are calculated using spreadsheet formulas.
The corresponding fiscal summary cells reference the Annex D totals.

Changes to supplier amounts propagate to expense totals,
the deduction limit, net income and rental income reductions.

Supplier selection and grouping are not recalculated in Excel.

The XLSX export includes a compact expense allocation table.

It reuses the allocations prepared by the IRPF service,
preserving historical participation percentages, accounting
amounts, allocated days and amounts outside the reporting periods.

Amounts represent the full property, before applying ownership.

Allocations are not recalculated in Excel.

Common accounting entry cells are merged vertically.
Row heights are adjusted to accommodate wrapped text
without changing the common worksheet column widths.

The XLSX export includes accounting details for each rental
contract, preserving the original full-property amounts.

Vacant periods display only their dates and duration.

Detail totals are calculated using spreadsheet formulas.
The fiscal summary references income, VAT, withholding
and expense amounts from the corresponding contract details.

Ownership is applied after aggregating each fiscal category,
with monetary rounding to two decimal places.

Categories included in Annex D retain their existing formula
dependencies on the supplier breakdown.

Accounting allocations and fiscal classifications are not
recalculated in Excel.

Row-height estimation is shared between the allocation
and accounting detail sections.

The XLSX export includes all complementary sections:

- Unassigned rental income.
- Income attributed by owners' associations.
- Depreciable expenses.
- Expenses pending fiscal review.

Empty sections are omitted.

Complementary amounts are exported before applying ownership.
Totals are calculated using spreadsheet formulas.

Attributed income and withholding are additionally calculated
according to the ownership percentage.

Complementary amounts remain excluded from the rental income
summary and do not affect its calculation.

Income and expense tables reuse shared writing functions.

The XLSX export includes the three final IRPF control totals.

These reference the imputed income, reduced net rental income
and withholding amounts already calculated in the worksheet.

Unknown results remain blank. The absence of rental contracts
or withholding is represented by a known zero.

Withholding attributed by owners' associations is excluded
from the rental income control totals.

#### Spreadsheet editing boundaries

The XLSX export is intended for exceptional fiscal adjustments,
not as an alternative accounting application.

Ordinary income and expense amounts can be adjusted in the
corresponding contract details.

For fiscal categories included in Annex D, the fiscal summary
depends on supplier breakdown amounts, not on the original
accounting detail.

Supplier amounts are already adjusted to ownership.
Changes to ownership, property participation, contracts,
accounting allocations and fiscal calculation inputs must
therefore be made in Contab before exporting a new workbook.

Spreadsheet adjustments do not modify persistent data.

#### Final verification

The complete pytest suite and the functional and visual
checks of both report formats have passed.

Additional independent spreadsheet recalculation checks
using LibreOffice Calc confirmed agreement with Contab
for six synthetic scenarios:

- Rental property with partial ownership.
- Missing fiscal depreciation data.
- Expenses exceeding the annual deduction limit.
- Negative rental income.
- Subdivided property with simultaneous uses and vacancy.
- Property vacant throughout the fiscal year.

Regression tests also cover the preservation of signed
income in the expense deduction limit section and validation
of editable rental income reduction percentages.

#### Deferred extensions and fiscal verification

The annual IRPF report and its XLSX export are complete
within the current functional scope.

Deferred functional extensions:

- Individual fiscal classification overrides on accounting entries.
- Depreciation of investments, improvements and movable assets.
- Financing expenses and outstanding expense deductions
  carried forward between fiscal years.

Fiscal verification still required for exceptional cases:

- Expense treatment, including reimbursed expenses.
- Depreciation data entry in Renta WEB for simultaneous
  property uses.
- Allocation of deductible expenses between contracts
  when the annual property limit is exceeded.

These limitations do not require changes to the current
report architecture.


## Bank import and reconciliation

See `docs/Conciliacion.md` for the end-user behavior.

### Import and state model

Bank import is implemented in
`src/contab/conciliacion/importacion.py`.

Original bank dates, descriptions, amounts in cents, nature,
and import fingerprints are preserved. Supported banks:
IBERCAJA and CAIXABANK.

Bank movement states:

- `PENDIENTE`
- `PARCIAL`
- `CONCILIADO`
- `DESCARTADO`

Expected movement states:

- `PENDIENTE`
- `PARCIAL`
- `CONCILIADO`
- `CANCELADO`

`Conciliacion` associates one bank movement with one expected
movement through a positive `importe_asociado`.

Associations are unique by bank/expected pair. There is no
independent reconciliation-group entity.

`saldo_movimiento_bancario()` and `saldo_movimiento_previsto()`
return `(associated, pending)` calculated from recorded amounts.

`PARCIAL` is an implemented and supported state.

### Movement and reconciliation integrity

Bank and expected movements have no general-purpose editing forms.

`descartar_movimiento_bancario()` only accepts movements in
`PENDIENTE` state. Existing associations must be undone before
discarding a partially or fully reconciled bank movement.

The reconciliation review template (`revisar.html`) only renders
discard buttons and forms for pending bank movements.

`confirmar_grupo_conciliacion()` rejects m:n operations before
creating associations or modifying movement states, regardless
of whether a difference is accepted.

These validations are enforced in `conciliacion/services.py`,
independently of interface restrictions.

Regression tests are located in:

- `tests/test_conciliacion_services.py`
- `tests/test_conciliacion_routes.py`

### Exact, progressive, and accepted-difference reconciliation

Supported cardinalities:

- 1:1
- 1:n
- m:1

An independent m:n operation is not supported.

**Exact reconciliation** exhausts the available balances on both
sides.

**Progressive reconciliation** associates only the amount that
can actually be applied. Any residual balance remains available
for later associations, and the movement state reflects that.

**Accepted differences** explicitly close review even when
the original amount has not been fully associated.

`Conciliacion.cierra_bancario` and
`Conciliacion.cierra_previsto` record the side whose review
was closed despite a remaining arithmetic balance.

The state-update services derive `CONCILIADO` from either a fully
applied balance or the corresponding explicit closure flag.

These flags do not alter the original amount, create a fictional
payment, or waive the economic difference.

Removing an association removes its closure flags and recalculates
the affected movement states. Other associations remain intact.

Services do not commit transactions; routes own transaction
boundaries.

### Chronological allocation and grouped differences

`preparar_asociaciones_cronologicas()` computes associations
without persisting or changing movements.

It uses available balances, including balances of movements
already partially reconciled.

Expected movements are processed by `fecha_prevista_desde`,
oldest first, with ID as a stable tie-breaker.
Movements without a planned date sort last.

Bank movements are processed by date, oldest first, with ID
as a stable tie-breaker.

The function rejects:

- Empty selections.
- m:n selections.
- Repeated movements.
- Unavailable or fully exhausted movements.
- Mixed bank/expected natures.
- Selections that leave any selected movement without an association.

`confirmar_grupo_conciliacion(..., cerrar_diferencia=True)`
confirms associations and marks the movement retaining the
arithmetic difference.

It rejects a closure unless exactly one movement retains an
unassociated balance after the proposed associations.

For grouped m:1 accepted differences, all selected expected
movements must have the same non-null `contrato_id`.

Different contracts, mixed known/unknown contracts, and all-unknown
contracts are rejected.

This contract restriction applies specifically to accepted
differences involving multiple expected movements. Progressive
reconciliation without accepted closure remains possible between
different contracts.

Existing associations and balances must never be overwritten
to make totals match.

### Automatic proposals

`buscar_propuestas_conciliacion()` prioritizes exact matches
before considering discrepancies.

Implemented automatic proposals:

- Exact 1:1.
- Exact grouped 1:2 and 2:1.
- Unequal 1:1 with a clearly identified counterpart.

Automatic 1:1 discrepancies are considered only when:

- The difference does not exceed 5% of the expected remaining balance.
- Bank and expected movements have the same nature.
- Their dates are compatible.
- The bank movement identifies the expected counterpart
  through the available matching rules or configured aliases.
- The match is unambiguous on both sides.

The 5% threshold applies only to automatic suggestions.
It does not restrict user-confirmed progressive associations
or manual acceptance of differences.

Automatic discovery of 1:3 and 3:1 remains postponed.

### Review screen and routes

`GET /conciliacion/revisar` shows automatic proposals and
manual reconciliation forms.

`_obtener_revision_conciliacion(db_session)` is shared by
GET and POST handlers and recomputes current proposals.

Manual reconciliation is divided into independent **Ingresos**
and **Gastos** forms. Each has its own expected/bank selection,
totals, difference, and action buttons.

`revision_conciliacion.js` initializes each form independently
and enables the appropriate action for the selected cardinality
and balances.

For equal amounts, the exact-confirmation button is available.

For different amounts, the user can choose:

- `parcial`: associate available amounts and preserve residuals.
- `aceptar_diferencia`: associate available amounts and
  explicitly close the remaining difference.

`exacta` remains the action for exact reconciliation.

The backend validates movement nature and supported cardinality
independently of the browser.

Relevant POST endpoints:

- `/conciliacion/revisar/propuestas/aceptar`
- `/conciliacion/revisar/propuestas/rechazar`
- `/conciliacion/revisar/manual/confirmar`

Automatic proposals are recomputed before acceptance.
Rejecting a proposal releases its movements for manual selection
within the current session without changing the database.

The review screen also retains bank discard actions
and access to manual reconciliation without a bank movement.


### Reconciliation history

Route: `GET /conciliacion/historico`.

Implementation:
- `conciliacion/routes.py`: `historico_conciliaciones()`.
- `conciliacion/templates/conciliacion/historico.html`.

This read-only screen displays bank movements with at least
one persisted Conciliacion, including partial reconciliations.

Pagination operates on bank movements, not associations.
Successive progressive reconciliations may produce m:n
relationships, which require no special grouping.

Accepted differences use the persisted closure flags and
the existing balance helpers.

The history reflects current associations, not an audit
log of reconciliation operations.

Tests: `tests/test_conciliacion_routes.py`.


### Manual reconciliation without bank

`conciliar_movimiento_previsto_manualmente(movimiento, notas)`
marks an expected movement `CONCILIADO` with
`metodo_conciliacion="MANUAL"`.

It requires a nonblank explanation and creates no
`MovimientoBancario` or `Conciliacion` record.

The action is accessible through **Conciliar sin banco**
in the review screen.

`deshacer_conciliacion_manual()` reverses the operation.

Cash payments, settlements through another account, and
other verified resolutions are possible use cases.

Contract reporting must handle these operations explicitly,
without treating their absence of a bank association as proof
that no payment occurred.


### Contract economic statement

The contract economic statement is implemented and tested.

Service:

`src/contab/contabilidad/situacion_contrato.py`

Public function:

`calcular_situacion_contrato(
    session, contrato_id, fecha_desde, fecha_hasta
)`

The result is a `SituacionContrato` containing:

- `exigibles`: dated tenant obligations;
- `cobros`: receipts and refunds attributable to the contract;
- `saldo_anterior`;
- `total_exigible`;
- `total_cobrado`;
- `saldo`.

Amounts are integer cents, with negative values representing
corrections or refunds.

The service includes:

- emitted invoices, without double-counting their accounting entries;
- non-invoiced rent accounting entries;
- sent reimbursement requests;
- negative rent corrections and negative reimbursements;
- bank receipts and eligible refunds through persisted
  `Conciliacion.importe_asociado`;
- partial reconciliations and accepted differences;
- manually reconciled expected movements;
- historical opening balances within the same contract.

Bank receipts use the bank movement date.

Manual reconciliations use, in order:

1. The associated accounting entry date.
2. The expected movement's `fecha_prevista_desde`.
3. An unknown date (`None`) if neither exists.

Confirmed manual movements with unknown dates are included
in the current period, not in the opening balance.

Expected movement dates are never overwritten by reconciliation.

Bank movements without explicit contract attribution are
not included. Contracts for the same property remain separate.

The service accepts a date range selected by the user.

Tests:

`tests/test_situacion_contrato.py`

The original implementation was protected by 17 focused
service tests, covering obligations, partial and manual
receipts, refunds, accepted differences, opening balances,
successive contracts and unknown dates.

### Contract economic statement screen

Route:

`GET /contratos/situacion`

Implementation:

`src/contab/contratos/routes.py`

Template:

`src/contab/contratos/templates/contratos/situacion.html`

Styles:

`src/contab/static/css/contab.css`

The screen is accessible from the contracts listing.

The user selects a start date, an end date, a property
and a contract.

The end date defaults to today and the start date to January 1
of the selected end date's year.

The contract selector includes contracts whose validity overlaps
the selected period.

The page displays:

- identification of the selected property and contract;
- opening balance before the selected date;
- separate tables of obligations and receipts/refunds;
- "Fecha desconocida" for undated manual receipts;
- "Total a ingresar", "Total ingresado" and "Saldo pendiente".

Totals appear below the movement tables.

The print link uses the browser print function.
The form, page title, main navigation and footer navigation
are hidden when printing. The printed report begins with
the contract identification heading.

The print CSS uses the existing `no-imprimir` class and
an overriding rule for the flex form.

The screen reuses the existing service and does not
modify persistent data.

Route tests:

`tests/test_situacion_contrato_routes.py`

They cover initial access, empty statements, contract selection,
period-based filtering and the report structure.



### Contract economic summary screen

The contract economic summary is the landing page after
selecting the working database.

Route:

`GET /contratos/resumen`

Implementation:

`src/contab/contratos/routes.py`

Template:

`src/contab/contratos/templates/contratos/resumen.html`

Tests:

`tests/test_resumen_contratos_routes.py`

The screen is also accessible from the Reports index.

The user selects an end date, defaulting to today.
The reporting period starts on January 1 of that date's year.

Both contract economic reports share `_fecha_hasta_consulta()`
in `contratos/routes.py` to parse and validate the end date.
Future end dates and reversed date ranges are rejected.

Detail links preserve both dates of the selected period.
Reports use currently recorded data up to the selected date;
they do not reconstruct historical database states.

The report includes:

- Contracts active on the report reference date,
  regardless of their economic balance.
- Contracts terminated during the selected year,
  only when their accumulated balance is nonzero.

Contracts terminated before the selected year and contracts
starting after the reference date are excluded.

The summary reuses `calcular_situacion_contrato()`
for each included contract.

It displays:

- Total a ingresar: obligations in the selected year.
- Total ingresado: net receipts in the selected year.
- Saldo pendiente: accumulated economic balance,
  including previous years.

Positive balances indicate debt owed by the tenant.
Negative balances indicate credit in the tenant's favour.

Reconciliation status is not displayed in this report.
It remains available in the reconciliation module.

The screen includes general totals, links to the individual
contract statements and browser printing.

No database changes or migrations are required.


### Remaining work

- Optionally extend automatic grouped-proposal detection
  to 1:3 and 3:1.

Do not replace `PARCIAL`, introduce reconciliation groups,
or implement an independent m:n reconciliation operation.

## Billing: current operational scope

Billing contains the ordinary workflow required for current real use together with the reversible correction workflows already needed operationally.

The monthly screen is:

```text
/facturacion/
```

It receives:

```text
periodo
fecha_emision
```

The screen has:

```text
Locales
Otros
```

Preparation is transient.

Do not create `Factura` objects merely to display monthly preparation.

A `Factura` is persisted only when the user confirms final accounting.

A separate revision overview exists at:

```text
/facturacion/revisiones
```

## Billing: automatic monthly accounting entries

The monthly billing screen also supports creating recurring
expense entries and their expected movements.

Configuration files are located alongside `contab.ini`:

    apuntes-automaticos-<database>.txt

Format:

    Inmueble | CATEGORIA.SUBCATEGORIA | Concepto | Importe

Both category and subcategory are mandatory.

Implementation:

- `config.py`: `ApunteAutomatico`, `cargar_apuntes_automaticos()`.
- `contabilidad/services.py`: `preparar_apuntes_automaticos()`.
- `facturacion/routes.py`: `crear_apuntes_automaticos()`.

Reuse `preparar_registro_contable()` and the common accounting
classification validator.

Duplicate detection uses property, category, subcategory,
concept and period, independently of the amount.

Matching historical entries without a subcategory also
prevent duplicate generation.

Preparation is transient and confirmation is atomic.

Tests: `test_config.py`, `test_contabilidad_services.py`
and `test_facturacion_routes.py`.


## Billing: contract selection and grace periods

A contract is included when active at any point in the month:

```text
fecha_inicio <= last day of month
and
fecha_fin is None or fecha_fin >= first day of month
```

For rent lookup:

```python
fecha_renta = max(periodo, contrato.fecha_inicio)
```

For `genera_factura=True`, ordinary invoice preparation is skipped before:

```text
fecha_inicio_facturacion
```

The contract remains visible as being in grace period.

After that check, invoice preparation evaluates:

```text
carencia_vigente(contrato, periodo)
```

If a contractual `CARENCIA` applies, the contract also remains visible but no invoice is prepared.

The order is:

```text
contract active in month?
    ↓
initial billing grace?
    ↓
contractual CARENCIA?
    ↓
rent revision
    ↓
rent
    ↓
ordinary invoice preparation
```

Do not move rent calculation before grace-period checks.

The non-invoice `Otros` path deliberately has not generalized contractual grace-period handling.

Only extend it if a real non-invoice contract requires it.

## Billing: grace-period presentation

Initial billing grace and `CARENCIA` annexes use:

```text
LocalEnCarenciaPreparado
```

The monthly Locales table keeps the contract visible and shows:

```text
En carencia. Próximo mes a facturar mm/aaaa
```

No Preview, Modify or accounting action is offered.

For initial grace:

```text
proximo_periodo_facturacion
    = contrato.fecha_inicio_facturacion
```

For contractual `CARENCIA`:

```text
proximo_periodo_facturacion
    = first day of month after anexo.fecha_hasta
```

## Billing: rent revisions

Current revision workflow covers:

```text
AVISO
ESPERANDO_INDICE
PENDIENTE
APLICADA
NO_APLICADA
```

Typical sequence:

```text
month before revision
    → AVISO

scheduled month while index unavailable
    → ESPERANDO_INDICE
    → old rent

following month with unresolved revision
    → PENDIENTE
    → Resolver revisión
```

Applying a revision creates:

```text
new RentaContrato
RevisionRenta = APLICADA
next annual RevisionRenta = PENDIENTE
```

The first applicable later invoice may contain:

```text
revised rent
+ arrears for scheduled revision month
```

Choosing:

```text
No aplicar este año
```

sets:

```text
current revision = NO_APLICADA
next annual revision = PENDIENTE
```

No new rent is created.

The dedicated revisions dashboard shows:

```text
Locales / Otros
last resolved revision
next pending revision
display situation
actions
```

Available actions include:

```text
No aplicar este año
Corregir revisión
```

## Billing: correcting an applied rent revision

User-facing action:

```text
Corregir revisión
```

Internal concept:

```text
reabrir revisión
```

This is not an in-place edit of the applied percentage.

The purpose is to undo a mistaken revision while all downstream effects remain reversible and then reuse the normal resolution workflow.

Typical sequence:

```text
wrong applied percentage
    ↓
delete affected invoice/accounting first
    ↓
Corregir revisión
    ↓
RevisionRenta → PENDIENTE
delete generated RentaContrato
delete automatically generated next RevisionRenta
    ↓
prepare affected month again
    ↓
resolve with correct value
    ↓
emit again
```

`preparar_reapertura_revision()` is the central validator.

A revision is reopenable only when:

```text
estado == APLICADA
generated RentaContrato exists
next annual RevisionRenta exists
next annual revision is still PENDIENTE
no affected/later invoice exists
no affected/later rental accounting entry exists
```

The route owns the transaction and performs the deletion of generated objects.

Do not create a special edit-percentage path.

## Billing: final accounting

The definitive action from Preview is:

```text
Contabilizar
```

The POST parses the exact transient edited invoice represented by Preview and verifies the recalculated values.

`emitir_factura()` prepares:

```text
Factura
FacturaLinea(s)
FacturaDestinatario(s)
ApunteContable
MovimientoPrevisto
```

The route persists all records atomically.

Generated accounting data uses:

```text
naturaleza = INGRESO
categoria = ING_ALQUILERES
period = invoice month
base / IVA / retención / total = invoice values
referencia_documento = numero_factura
```

The expected collection interval covers the invoice month deliberately.

After persistence, the monthly row becomes:

```text
Emitida
```

## Billing: deleting an emitted invoice

`Eliminar` is intended for genuinely reversible invoice mistakes.

Semantics:

```text
Eliminar
    → invoice disappears completely
    → invoice number becomes reusable
```

This differs deliberately from future:

```text
Anular
Rectificar
```

An invoice may be deleted only when domain validation confirms that downstream effects remain reversible.

The route removes atomically, as applicable:

```text
MovimientoPrevisto
FacturaLinea(s)
FacturaDestinatario(s)
Factura
ApunteContable
```

Expected movements in:

```text
PARCIAL
CONCILIADO
```

block deletion.

Do not weaken this operation to solve historical rectification.

## Billing: non-invoice rents

Contracts with:

```text
genera_factura=False
```

appear under:

```text
Otros
```

The user confirms each row individually with:

```text
Contabilizar
```

The result is:

```text
ApunteContable
MovimientoPrevisto
```

with no emitted invoice.

Already-accounted monthly rents are recognized through the contract's expected movements and linked accounting entries.

Do not use amount or reconciliation state as period identity.

## Billing: FacturaLinea.tipo technical debt

`FacturaLinea.tipo` currently supports:

```text
RENTA
DIFERENCIA_REVISION
REPERCUSION_GASTO
OTRO
```

Its practical value is limited.

Do not refactor it merely for cleanliness.

Removing it would require a migration and should wait for a real operational reason.

## Billing: expense billing

`REPERCUTIR` and `FACTURAR` are implemented as distinct workflows.

```text
REPERCUTIR
    → independent reimbursement request
    → attributed amount is not ordinary fiscal income

FACTURAR
    → original expense remains fully owner's expense
    → attributed amount is included in an ordinary invoice
    → invoice produces separate accounting income
```

Do not route `REPERCUTIR` through ordinary invoice emission.

### FACTURAR preparation

`buscar_gastos_facturables_pendientes(session, contrato=...)` obtains eligible expenses not yet invoiced for the contract.

Reuse the existing spatial and temporal attribution logic:

```text
ordinary property
    ApunteContable
        → ImputacionContrato

type-T property
    ApunteContable
        → DistribucionApunte
        → ImputacionContrato
```

Invoice preparation adds pending expenses to `FacturaPreparada.lineas`.

Automatic expense lines carry:

```text
referencia_facturable = "apunte:<id>"
```

or:

```text
referencia_facturable = "distribucion:<id>"
```

This reference identifies the source allocation across preparation, editing, preview and final accounting.

Automatic expense lines use the sign of the original
ApunteContable. ImputacionContrato retains positive magnitudes.

All pending expenses are included in the initial proposal,
even when the resulting invoice base or total is negative.

calcular_importes_factura() accepts permitir_negativos=True
for provisional preparation and preview only.

Final accounting still rejects negative bases and totals.
The invoice schema now supports signed monetary amounts,
but the service validation remains unchanged until negative
invoice accounting is implemented.

The user may remove expense lines to obtain a valid invoice.
Removed expenses remain pending.

### Editing and validation

The user may:

- change the expense line concept;
- remove the expense line before emission.

The user may not:

- change its automatically calculated amount;
- duplicate an expense reference;
- introduce an invalid expense reference.

An omitted expense creates no persisted `ImputacionContrato` and remains pending.

`preparar_datos_documento_factura()` must copy `referencia_facturable` from `LineaFacturaEditada` into the document lines.

The external HTML invoice template must submit one hidden `linea_referencia_facturable` field per line, including an empty value for ordinary lines. Otherwise the final accounting form cannot reconstruct the invoice correctly.

### Persistence

`emitir_factura()` accepts the prepared lines and associates every retained FACTURAR expense with the corresponding `FacturaLinea`.

Persist:

```text
ImputacionContrato.factura_linea_id
```

The field is nullable and unique, with a foreign key to `FacturaLinea`.

The imputations preserve their accounting components and reference exactly one source:

```text
ApunteContable
```

or:

```text
DistribucionApunte
```

The route persists the entire invoice operation atomically.

After emission, the invoiced allocation is no longer pending for its contract. For type-T expenses, invoicing one child's allocation must not consume another child's allocation.

### Reversible deletion

When an emitted invoice can be deleted, its FACTURAR imputations must be explicitly deleted before the invoice lines.

Keep the deletion in the route's existing transaction.

The original source expense, its spatial distributions and the supplier's expected payment must not be deleted.

Afterward, those allocations become pending for invoicing again.

An invoice with a `PARCIAL` or `CONCILIADO` expected collection cannot be deleted, and its imputations must remain untouched.

### Migration and verification

The schema includes the nullable unique foreign key:

```text
ImputacionContrato.factura_linea_id
    → FacturaLinea.id
    → ON DELETE RESTRICT
```

The incremental Alembic migration uses `batch_alter_table` for SQLite and explicitly named foreign-key and unique constraints.

The migration has been applied and verified on the demo database and the production databases.

Automated tests cover direct expenses, type-T distributions, pending-expense selection, preview reference preservation, changed concepts, immutable amounts, omitted expenses, duplicate references, persistence, reversible deletion and rejection of deletion when collection is reconciled.

The complete pytest suite and the operational visual flow have passed.
## Billing: intentionally postponed scope

Do not implement merely because the model could support it:

* persistent editable draft invoices;
* separate ordinary single-invoice preparation subsystem;
* generalized extraordinary invoice workflow;
* invoice annulment workflow;
* replacement after annulment;
* rectifying invoices;
* generalized rent-revision behavior for hypothetical contracts;
* contractual grace periods for `Otros` before a real contract requires them.

Transient editing already handles simple exceptional invoice lines.

`Eliminar factura`, `Corregir revisión` and reimbursement undo solve cases that are still fully reversible.

Do not stretch them to cases requiring preserved historical effects.

