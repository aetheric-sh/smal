# State hierarchy and concurrency

[Specification index](README.md) · Phase 1 draft

Model nested states, concurrent regions, routing and synchronization.

## State declarations and nesting

The top-level `states` sequence declares the root states. Exactly one root state must have `type: initial`. Each state MUST be a mapping with a `name`. Optional fields include `id` ([Numeric identifiers](format.md#numeric-identifiers)), `type`, `description` and `metadata`. Nesting determines parentage at every depth. A separate `parent` field is invalid.

A composite state MUST declare exactly one child collection, either `substates` for sequential behavior or `regions` for concurrent behavior. Only composite states may contain these fields. The loader MUST infer an omitted `type` from the fields present.

| Child collections present | Omitted type | Explicit type |
|---|---|---|
| Neither | `simple` | A non-composite state type |
| Only `substates` or only `regions` | `composite` | Only `composite` |
| Both | Invalid | Invalid |

Every sequential composite MUST have exactly one direct child with `type: initial` in its `substates` sequence. Reject missing or multiple initial children even if all incoming transitions target descendants. An initial pseudostate inside a nested composite counts only for its immediate parent.

Targeting the composite follows its [initial transition](states.md#pseudostates). Targeting a descendant directly bypasses that default path while still entering the enclosing states.

The same rules apply recursively. In this fragment, `Operating` is composite, `Running` and `Paused` are simple, and `BeginOperation` is the initial pseudostate within `Operating`.

```yaml
states:
  - name: Start
    type: initial
  - name: Idle
  - name: Operating
    substates:
      - name: BeginOperation
        type: initial
      - name: Running
      - name: Paused
```

## State names and references

State names MUST be unique among siblings. Region names MUST be unique among regions of the same composite. States and regions MAY reuse names from other branches or ancestors. For example, `Operating.Network.Network` identifies the state `Network` inside the region `Network` of `Operating`. Numeric state IDs remain unique across the entire machine ([Numeric identifiers](format.md#numeric-identifiers)).

Every state reference MUST use the complete path from the root, with identifiers separated by dots. A root state’s name is its entire path. Validation MUST reject abbreviated or relative paths even when the leaf name is unique. State declarations use only the local name.

For the hierarchy in [State declarations and nesting](states.md#state-declarations-and-nesting), the following transition fragment uses complete paths.

```yaml
transitions:
  - src: Start
    tgt: Idle
  - src: Operating.BeginOperation
    tgt: Operating.Running
```

The target `Running` alone is invalid. In expressions, the explicit namespace form is `states.Operating.Running`. Diagnostics and execution traces MUST identify states by their full paths.

## Entry and exit actions

Simple and composite states MAY declare `entry` and `exit` as ordered sequences of action identifiers. Omission is equivalent to an empty sequence. Each identifier MUST resolve to an action in the top-level `actions` sequence. Validation MUST reject inline action definitions, unknown references and either field on a pseudostate.

```yaml
outputs:
  - name: motor_enabled
    type: bool
    default_value: false

actions:
  - name: EnableMotor
    sets: {motor_enabled: true}
  - name: DisableMotor
    sets: {motor_enabled: false}

states:
  - name: Running
    entry: [EnableMotor]
    exit: [DisableMotor]
```

In this fragment, a self-transition on `Running` executes `DisableMotor`, then the transition’s actions, then `EnableMotor`. An internal transition executes only its own actions.

## Concurrent regions

A concurrent composite MUST declare at least two entries in its ordered `regions` sequence. Each region requires a `name` unique within the composite and a `states` sequence containing exactly one direct initial state. Regions MAY include a `description` and `metadata`. Their states may themselves be composites.

Regions are structural containers. A transition MUST name a state as its source or target. Include each enclosing region name in the complete state path ([State names and references](states.md#state-names-and-references)). Sibling state names need only be unique within their own region.

```yaml
states:
  - name: Operating
    regions:
      - name: Network
        states:
          - name: Start
            type: initial
          - name: Connecting
      - name: Monitoring
        states:
          - name: Start
            type: initial
          - name: Sampling

transitions:
  - src: Operating.Network.Start
    tgt: Operating.Network.Connecting
  - src: Operating.Monitoring.Start
    tgt: Operating.Monitoring.Sampling
```

In this fragment, entering `Operating` activates both regions. Network executes before Monitoring because it appears first in `regions`. Reordering regions can change effect order. Reordering transitions cannot break a selection tie.

## Pseudostates

Declare pseudostates alongside behavioral states in the applicable `states` or `substates` sequence. Each pseudostate requires a `name` and an explicit `type`. It MAY include `id`, `description` and `metadata`. It MUST NOT declare `entry` or `exit` actions, `substates` or `regions`. The ordinary state identifier and path rules apply.

Validation MUST enforce the following restrictions on declared transitions. Implicit activation of an initial pseudostate does not count as an incoming transition.

| Type | Incoming transitions | Outgoing transitions |
|---|---|---|
| `initial` | None | Exactly one unconditional completion transition |
| `final`, `terminal` | At least one | None |
| `decision` | At least one | At least two completion branches |
| `junction` | At least one | At least one completion branch |
| `entry` | From outside the enclosing composite | Into the composite |
| `exit` | From inside the enclosing composite | Outside the composite |
| `fork` | Exactly one | At least two unconditional branches, one per region |
| `join` | At least two distinct participating regions | Exactly one unconditional completion transition with a target |

The `entry` and `exit` pseudostates require an enclosing composite. The type name `error` is reserved for future use. See [pseudostate execution semantics](states.md#routing-behavior).

## Fork and join region participation

The validator MUST infer participants from fully qualified state paths. Fork and join declarations MUST NOT include a `participants` field. For each fork or join, the participating regions MUST belong to the same concurrent composite.

- **Fork.** Resolve each outgoing `tgt` to its region within the composite. Every region MUST have exactly one branch. Missing or duplicate region targets are errors.
- **Join.** Resolve each incoming `src` to its region within the composite. At least two distinct regions MUST participate. A join MAY synchronize a subset of the composite’s regions. It waits for one arrival from each participating region.

For example, a fork targeting `Operating.Network.Connecting` and `Operating.Monitoring.Sampling` covers both regions in [Concurrent regions](states.md#concurrent-regions). Adding a third region to `Operating` requires a third fork branch. An existing join with incoming transitions from only Network and Monitoring continues to wait for those two regions.

## Fork execution

Apply [ordinary selection](transitions.md#transition-selection) to the incoming transition. Once it reaches the fork, execute every outgoing branch in the same macrostep. These branches bypass single-winner selection. Each branch MAY specify ordered `actions`. Reject `evt`, `guards`, `priority` and `fallback` on outgoing branches, even when explicitly set to empty or default values.

```yaml
transitions:
  - src: Idle
    evt: Start
    tgt: Launch
  - src: Launch
    actions: [InitializeMonitoring]
    tgt: Operating.Monitoring.Sampling
  - src: Launch
    actions: [InitializeNetwork]
    tgt: Operating.Network.Connecting
```

Here `Launch` is a fork. With Network declared first in [Operating](#concurrent-regions), `InitializeNetwork` runs before `InitializeMonitoring` despite the order of the transitions. Each branch follows the [regional execution rules](#regional-execution), including write conflicts for context, outputs and explicit timer operations. A conflict or branch failure [rolls back the entire macrostep](execution.md#commit-and-failure), including the incoming transition.

## Join execution

Incoming transitions follow [ordinary selection](transitions.md#transition-selection), including event and completion triggers, guards, priorities and fallbacks. Run each incoming transition’s actions when it fires. Record one arrival per [participating region](#fork-and-join-region-participation) in the enclosing configuration. Arrivals can occur in the same microstep or across macrosteps.

When all participants have arrived, take the single outgoing transition exactly once in the macrostep that records the last arrival. It MUST specify a target and MAY declare ordered actions. Reject `evt`, `guards`, `priority` and `fallback` on this transition. Simultaneous arrivals complete their regional work before the outgoing actions run.

```yaml
transitions:
  - src: Operating.Network.Connected
    evt: NetworkReady
    guards: IsAuthenticated
    actions: [RecordConnection]
    tgt: Synchronize
  - src: Operating.Monitoring.Sampling
    evt: MonitoringReady
    actions: [RecordSample]
    tgt: Synchronize
  - src: Synchronize
    actions: [FinalizeStartup]
    tgt: Ready
```

If Network arrives first, `RecordConnection` runs immediately. When Monitoring arrives, `RecordSample` runs before `FinalizeStartup`. Exiting `Operating` clears pending arrivals. A [failed macrostep](execution.md#commit-and-failure) restores the join progress from before that macrostep, including any arrivals committed earlier.

### Waiting regions

On arrival, exit the region’s active states in normal order. Run their exit actions and [cancel their scoped timers](timers.md#scoped-timer-lifecycle-ordering). Record the arrival in the enclosing configuration. Suspension preserves context and outputs, including changes committed by the arrival macrostep.

Until the join releases or the enclosing composite exits, the waiting region has no active behavioral state. It handles no events, takes no local transitions and cannot arrive again. Other regions continue processing events. Transitions on the enclosing composite and its ancestors remain eligible.

In the example above, after Network arrives, `is_active(states.Operating.Network.Connected)` returns false and `is_active(states.Operating)` returns true. A pending arrival does not count as reaching a final state. If the arrival macrostep fails, restore the previous regional state, timers and join progress.

## Routing behavior

Routing MUST resolve within the macrostep. If a required successor is missing, report an execution error identifying the pseudostate and incoming transition when present. A pseudostate MUST NOT wait for external input. At decisions and junctions apply [transition selection](transitions.md#transition-selection), including fallback and ambiguity rules. The enclosing configuration records partial join progress.

| Kind | Required semantics |
|---|---|
| `initial` | Exactly one unconditional outgoing completion transition. |
| `decision` | Evaluate branches after incoming assignments take effect. |
| `junction` | Select the entire consecutive junction path using the context before incoming actions. Then execute actions in path order. |
| `entry`, `exit` | Route through a named composite boundary. |
| `fork`, `join` | Activate or synchronize regions under [Regional execution](states.md#regional-execution). |
| `final`, `terminal` | Apply [Completion and shutdown](execution.md#completion-and-shutdown). |
| `error` | Reserved for future recovery behavior. Execution errors follow [Commit and failure](execution.md#commit-and-failure). |

## Regional execution

Concurrency is logical. Broadcast each event to all active regions. An event is unhandled only if no region or enclosing state handles it. Resolve [ancestor and regional conflicts](transitions.md#ancestor-and-regional-conflicts) across the entire active configuration before executing any selected transition.

Entering a concurrent composite activates all its regions. Regions share the machine’s inputs and context. Execute independent selections sequentially in the declaration order of the enclosing composite’s `regions` sequence. Apply this rule recursively within nested composites. Each region reads the shared starting values and its own staged writes. Writing the same context variable or output in multiple regions is an error, even for identical values. Identify the regions and destination in the diagnostic. The same conflict rule applies to [explicit timer operations](timers.md#concurrent-timer-operations).

Commit all regions together to the working configuration before checking completion. Preserve effect order within and across regions.

A fork activates all regions of one concurrent composite in one macrostep, using one outgoing target per region. A join records arrivals in the enclosing configuration and proceeds when every region identified by its incoming sources has arrived. A join may synchronize a subset of regions. A composite completes when all required regions reach final states. A [completed composite](execution.md#completed-composites) stays active if no completion transition is enabled. Exiting it deactivates all regions. Communication between independent machine instances is outside this contract.
