# Review one local edit to a numbered reading

Use `edit_roles` when you have numbered units and a complete draft graph. A critic can suggest one change. Two readers independently reconstruct the disputed part from the text. **Only agreement among all three changes the selected graph.** This optional step checks the author's reasoning. It makes no judgment about the truth of the premises.

## Try an offline review

Save this as `edit.json`.

```json
{
  "units": {
    "1": "Extend library hours.",
    "2": "Extra staff cost money.",
    "3": "A donor covers those wages.",
    "4": "Students need evening study space."
  },
  "draft": "1 2!1 3>1 4>1"
}
```

The draft treats the donation as a direct reason for longer hours (`3>1`). A reader might instead see it as answering the cost objection (`3~2`). The donation leaves the cost claim intact while weakening the argument against longer hours. A statement that extra staff cost nothing would dispute the claim itself (`3!2`). The need for study space offers an independent reason (`4>1`).

1. Run `holdsup edit-roles edit.json --prompts`. Give the `propose` prompt to the critic.
2. Put the critic's answer under `responses.propose` in the original file. Run the command again. A legal, distinct proposal produces two prompts, `first` and `second`.
3. Give each reviewer **only their own prompt** in a fresh context. Both see the units and the source IDs to examine. Neither sees the draft, proposed moves or other answers. Save each reply under the corresponding key in `responses`.
4. Run `holdsup edit-roles edit.json` to inspect the decision, individual calls and any errors. Use `--argument` for the selected graph, including a fallback draft. Use `--panel` to compare the two intact readings whenever a distinct legal proposal exists, even before confirmation.

For a simulated replay, add this `responses` object to the example. The selected result is `1 2!1 3~2 4>1`.

```json
{
  "responses": {
    "propose": {"moves": ["3~2"], "cue": "those wages"},
    "first": {"moves": ["3~2"], "cue": "A donor"},
    "second": {"moves": ["3~2"], "cue": "covers those wages"}
  }
}
```

```sh
holdsup edit-roles edit.json --panel > panel.json
holdsup contrast panel.json
```

## What a reader can return

Each response contains only `moves` and `cue`. Copy a short exact phrase from one unit or use `"implicit"`. An empty list means keep for the critic and unclear for a reviewer. Otherwise return just the replacement moves. Each focus unit belongs on the left exactly once.

- Change one whole group's relation, destination or both. Use `>` for support, `!` for opposition to a statement, and `~` to challenge a move.
- Split one linked pair of supports into two independent supports, such as `["2>1", "3>1"]`, or merge two singleton supports into one pair, such as `["2+3>1"]`. Destinations may change.
- Preserve the thesis and every other move. For example, splitting `2+3>1` in `1 2+3>1 4~2` would silently narrow the target of `4~2` to unit 2. HoldsUp rejects that split.

Agreement compares complete parsed graphs. Order, wording of valid cues, and which member identifies a linked undercut target can differ. Even if both reviewers agree on a third reading, it never replaces the draft.

| Status | Meaning |
|---|---|
| `pending` | One or more answers are missing. See `pending` for the prompts. |
| `invalid` | A call failed or an answer failed validation. Inspect `calls[].error`. |
| `unchanged` | The critic kept the draft. Review stops after one call. |
| `unconfirmed` | A reviewer abstained or returned a different legal reading. |
| `revised` | Both reviewers independently reproduced the proposed graph. |

Every status except `revised` preserves the original draft in `selected`. A malformed starting graph or unused response key raises an input error.

## Python and replay checks

```python
from hashlib import sha256
from pathlib import Path
from holdsup import RoleEditInput, edit_roles

request = RoleEditInput.from_json(Path("edit.json").read_bytes())
result = edit_roles(request)
print(result.status, result.selected)
argument = result.argument()
if result.proposed is not None:
    panel = result.panel()


# Bind a saved reply to the prompt that the reader actually received.
def bind_reply(prompt, reply):
    return {"prompt_sha256": sha256(prompt.encode()).hexdigest(), "response": reply}
```

Store the object returned by `bind_reply` in place of a plain answer under any response key. It detects changes to the prompt, including the source, focus or reviewer instructions. Plain answers check the moves and cue but cannot detect every stale response. The checksum does not verify a reader's identity.

For live review, use `edit_roles(request, critic, first=reader_one, second=reader_two)`. Each callback takes one prompt and returns JSON text or a `Completion`. Omitted reviewer callbacks default to the critic callable. Ensure every call starts a new context. Saved answers take precedence over callbacks. Keep the full result private because the call log includes completions.

See [the contrast solver](contrast-solver.md) to examine the consequences of a proposed edit and [blind contrast review](contrast-review.md) to ask about specific premise changes.
