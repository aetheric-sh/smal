# SMAL device capture v1

Frames are concatenated without padding. Every word is an unsigned 64-bit little-endian integer. Signed values use two's complement sign extension to 64 bits. Booleans are 0 or 1. Enums use the zero-based position in the domain's member list. The [format module](format.py) supplies the encoder layout, decoder constants and fingerprint algorithm.

Each frame starts with three words giving total length in bytes including the envelope, kind and sequence number. Sequence starts at zero and increments by one per frame. Start a new capture before overflow. Gaps indicate loss. Repeated or decreasing sequence numbers are invalid.

| Kind | Payload in wire order |
| --- | --- |
| 1 Start | ASCII `SMALDBG` followed by NUL (eight bytes total), version 1, level, 32 raw fingerprint bytes, ticks per second (0 if unknown), snapshot |
| 2 Dispatch | Event ID, source state ID, resulting state ID, result, selected transition ID plus one (0 for none), level-specific fields below |
| 3 Checkpoint | Snapshot |
| 4 End | Empty |

A snapshot is a state ID followed by one value per context binding in IR order. State, event and action IDs index lexicographically sorted names. Context and transition IDs index the canonical IR tuples. Each of these tables must contain fewer than 2³² entries. Results 0, 1 and 2 mean accepted, refused and error.

1. Transitions has no additional fields.
2. Context adds a change count and that many (context ID, new value) pairs.
3. Full adds the context fields followed by error code, failing expression number, guard count, guard words, effect count and effects. Error codes 0 through 4 mean none, null machine, invalid configuration, unknown event and range. Expression numbers start at one in update order followed by flattened action arguments, with zero for no failure. Each guard word is twice the transition ID plus the Boolean outcome. Each effect is an action ID followed by its declared positional argument values.

The SHA-256 fingerprint covers the canonical semantic IR and ordered name tables. Expression nodes use bottom-up digests to bound work on shared guards. Source spans, warnings, C prefixes and dispatch strategy are excluded. The fingerprint checks machine compatibility. Applications that need transport integrity or authentication must provide it separately.
