# Transitions and selection

[Specification index](README.md) · Phase 1 draft

Choose a trigger, condition and destination, then resolve competing transitions.

## Declaration syntax

`transitions` MUST be a sequence of mappings. Authors MAY mix YAML block and flow (inline) mappings within the same sequence. Both styles use the same Pydantic transition model and validation rules.

This fragment is equivalent to the transition sequence in [Turnstile example](format.md#turnstile-example).

```yaml
transitions:
  - {src: Start, tgt: Locked}
  - {src: Locked, evt: CoinInserted, tgt: Unlocked}
  - src: Unlocked
    evt: PersonPassed
    tgt: Locked
```

Normal loading MUST reject the legacy mapping keyed by source state and event. An explicit migration MAY convert that form to a sequence under the [assisted migration rules](versions.md#assisted-migration).

## Transition fields

| Field | Meaning |
|---|---|
| `src` | Source [state path](states.md#state-names-and-references). |
| `evt` | Declared event. Omit it for completion. |
| `tgt` | Target state path. Omit it for an internal transition. |
| `tgt_entry_evt` | Internal event queued on target entry. Requires a target. |
| `actions` | Ordered [action names](actions.md#named-actions-and-composition). |
| `guards` | One guard reference or a list combined with logical AND. |
| `priority` | Signed integer. The default is zero. |
| `fallback` | Select only when no ordinary candidate is enabled. |

At least one of `evt` and `tgt` is required. See [dispatch](execution.md#run-to-completion-dispatch) for entry event ordering.

## Transition priorities

An ordinary transition MAY specify `priority` as a signed integer. Omission is equivalent to `0`. The language imposes no minimum or maximum. Validation MUST reject strings, floats and Booleans without coercion.

```yaml
transitions:
  - {src: Running, evt: Fault, priority: 10, tgt: Error}
  - {src: Running, evt: Stop, priority: -10, tgt: Idle}
```

Among competing enabled ordinary transitions, higher values win. At equal priority, the deepest source wins. A remaining tie is an ambiguity error. Priority never changes event order or promotes a fallback over an enabled ordinary transition. See [transition selection](transitions.md#transition-selection).

## Named guard declarations

The optional top-level `guards` sequence declares reusable conditions. Each entry MUST be a mapping with a unique `name` and an `expr` string. It MAY include a [numeric ID](format.md#numeric-identifiers) in `id`, a `description` and declarative `metadata`.

```yaml
inputs:
  - {name: enabled, type: bool}
  - {name: connected, type: bool}

guards:
  - name: IsEnabled
    description: The host has enabled operation.
    expr: inputs.enabled
  - {name: IsConnected, expr: inputs.connected}
```

Each expression MUST be side-effect-free and have type `bool`. The usual [expression rules](expressions.md#language-and-evaluation) apply, including calls to declared pure functions. Supply external observations through declared inputs. Reject bare names, shorthand mappings such as `{IsEnabled: inputs.enabled}` and declarations without an expression.

## Guard access

Guards may read inputs, context, outputs, constants and enum members. Use [`now()`](clock.md#reading-logical-time) for logical time, as in `now() >= context.deadline`. Use `is_active(states.<path>)` to query a simple or composite state, including one in another region. Supply the complete [state path](states.md#state-names-and-references). Reject unknown paths, region containers, pseudostates and timer queries.

```yaml
guards:
  - name: CanStart
    expr: inputs.power_available and not outputs.motor_enabled
  - name: IsNetworkAvailable
    expr: is_active(states.Operating.Network.Connected)
```

When `Connected` is active, both the second guard and `is_active(states.Operating)` return true. `Operating.Network` names a region, so it is invalid as a query target.

## Transition guards

An ordinary transition MAY specify `guards` as a single named guard reference or an ordered sequence of references. The Pydantic model MUST normalize a single reference to a one-element list and an omitted field to an empty list. Each reference MUST resolve to a declared guard. Validation MUST reject inline expressions. Define compound Boolean expressions in named guards.

```yaml
transitions:
  - src: Idle
    evt: Start
    guards: IsEnabled
    tgt: Running
  - src: Paused
    evt: Resume
    guards: [IsEnabled, IsConnected]
    tgt: Running
```

An empty list evaluates to true. Combine references using logical AND in list order, stopping at the first false result after any individual negation. In the second transition, `IsConnected` runs only if `IsEnabled` returns true. See [evaluation order and short-circuiting](expressions.md#evaluation-order-and-short-circuiting).

## Guard negation

A guard reference MAY be a mapping with exactly one key, `not`. Its value MUST be the name of a declared guard. This form is valid as the sole reference or as an item in a sequence. Validation MUST reject nested negation, sequences under `not` and additional keys.

```yaml
transitions:
  - src: Idle
    evt: Start
    guards: {not: IsFaulted}
    tgt: Running
  - src: Paused
    evt: Resume
    guards:
      - IsEnabled
      - not: IsFaulted
    tgt: Running
```

The second guard list can also be written as `guards: [IsEnabled, {not: IsFaulted}]`. Resume requires `IsEnabled` to return true and `IsFaulted` to return false. Negation inverts only the referenced guard’s Boolean result. Evaluation errors still fail the macrostep.

## Fallback transitions

The optional Boolean field `fallback` defaults to `false`. A transition with `fallback: true` MUST omit both `guards` and `priority`, even an empty list or an explicit zero. Validation MUST reject multiple fallbacks for the same source and trigger. These rules apply to both event and completion transitions.

```yaml
transitions:
  - src: CheckStatus
    guards: IsHealthy
    tgt: Running
  - src: CheckStatus
    fallback: true
    tgt: Faulted
```

If `IsHealthy` returns false and no competing ordinary transition is enabled, the fallback selects `Faulted`. A guard evaluation error fails the macrostep. A fallback cannot resolve a tie between enabled ordinary transitions. See [transition selection](transitions.md#transition-selection).

## Transition selection

[Outgoing fork branches](states.md#fork-execution) execute together and bypass the selection procedure below. Incoming transitions to forks and joins compete normally. A [join’s outgoing transition](states.md#join-execution) fires automatically once all participants arrive.

An omitted event denotes completion and requires a target. An omitted target denotes an internal transition and requires an event. An internal transition MUST NOT declare a target entry event.

For an event, collect matching transitions along every active path, from leaf to root. Include each shared ancestor transition once. Preserve the declared composite source. Completion is a separate trigger with the same selection rules.

Resolve the entire selection before executing any action. Apply the same procedure to event and completion triggers.

1. Evaluate all ordinary guards against the same [pre-selection snapshot](execution.md#guards-actions-and-state-hierarchy) across all regions. Collect enabled ordinary transitions.
2. Find the highest remaining rank by numeric `priority` (default `0`), then by deepest source. If any transitions at that rank conflict with one another, report an ambiguity identifying the tied transitions and priority. Run no actions, including those of previously selected transitions.
3. Select all independent transitions at that rank. Remove them and every candidate that conflicts with them. Repeat from step 2 while ordinary candidates remain. A removed candidate cannot eliminate another transition.
4. Where no competing ordinary transition is enabled, use the deepest applicable fallback along the active path. Skip fallbacks that conflict with the selection. If no candidate applies, no transition fires on that path.
5. Execute the complete selection in [region declaration order](states.md#regional-execution), regardless of priority.

### Ancestor and regional conflicts

A transition exiting a concurrent composite conflicts with every transition inside that composite. It must outrank every conflicting regional candidate to win. A higher-ranked regional winner eliminates the exit and leaves other independent regions eligible.

For example, suppose a single `Fault` event enables the following ordinary candidates. Network is declared before Monitoring.

| Source | Priority | Target |
|---|---:|---|
| `Operating` | 10 | `Shutdown` |
| `Operating.Network.Connected` | 20 | `Operating.Network.Reconnecting` |
| `Operating.Monitoring.Sampling` | 5 | `Operating.Monitoring.Paused` |

Network wins first and eliminates the exit to Shutdown. Monitoring remains eligible despite its lower priority. Both regional transitions execute in one microstep. Raising the exit priority to 21 selects only Shutdown.

### Inherited fallbacks

For both event and completion triggers, a child fallback takes precedence over an inherited fallback only after all competing ordinary candidates have been ruled out. For example, if both `Operating` and `Operating.Running` have a fallback for `Fault`, the latter wins while `Running` is active. An enabled ordinary transition on `Operating` wins over both fallbacks, even with a negative priority.

Declaration order MUST NOT break ties. Fallbacks cannot resolve ambiguity or override enabled ordinary ancestors. Reject explicit `guards` or `priority` on a fallback. Reject multiple fallbacks for the same source and trigger before execution. Independent regions may select transitions together under [Regional execution](states.md#regional-execution).
