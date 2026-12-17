# Battle capture envelope v1 — initial contract (#5)

This additive boundary sits before BattleState and the replay engine. It represents observations, not a simulated board or inferred opponent set. DEFINITIONS remains authoritative for WP/WPA. Sources: Showdown protocol, Switch capture, iPhone recording and manual entry.

## Envelope

- version: integer 1; reject unknown versions.
- game_id: stable nonempty capture identifier.
- format: explicit regulation ID, never inferred silently.
- source: showdown, switch, iphone or manual.
- events: chronological array; list order breaks ties within a turn. Turn 0 is preview/start, not an action turn.
- Optional future set context: set ID, game index and score entering game. Do not infer these from the result of later games.

Each event has a unique id, turn, kind, actor (stable team member ID p1:1 through p2:6, or null), targets (array of member IDs, empty for none, null for unknown), data object and evidence object. Actor IDs identify members rather than active slots; a switch or Mega Evolution must not change identity. Adapters must supply the roster mapping before analysis.

Evidence: method (protocol, ocr, vision, manual), confidence in [0,1], ref (line/frame identifier or manual source). Confidence is recognition confidence, not a probability of a battle outcome. Inference belongs in the analysis layer. Raw video should remain local or private; do not commit it.

Initial kinds: preview, turn, switch, move, hp, faint, status, boost, field, item, ability, forme, effect, result, unknown. For move, data.move is a nonempty move identifier. For hp, data.lower and data.upper are inclusive normalized bounds; exact HP can have equal bounds. Percentage and bar estimates remain intervals. A missed event must remain unknown. Do not replace an unknown target with an arbitrary active slot.

A manual correction may cite an earlier event ID using supersedes; preserve both original and correction. In this initial envelope the event turn is chronological recording order; resolving corrections back to the original effective turn is an adapter responsibility, not yet implemented.

## Status and remaining acceptance work

The initial validator checks envelope shape, event identity/order, actor/target representation, confidence, HP bounds and required move identifiers. It is NOT a complete semantic rules validator. Full typed payloads for every kind, set context, roster validation, correction projection, real Showdown/video adapters, golden cross-source fixtures and no-hindsight tests remain open in #5. Do not pass incomplete captures to the engine as authoritative logs. The first isolated tests exercise JSON round-trip and malformed inputs; full repository CI remains required.
