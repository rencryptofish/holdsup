/* Offline replica of Framework.grounded on the exact compiled HoldsUp graph.
   These are opinions about hypothetical support, with no attached evidence. */
function decide(graph, grants) {
  const accepted = new Set(grants);
  const edges = graph.attackers;
  const state = Object.create(null),
    counts = Object.create(null),
    targets = Object.create(null);
  const queue = [],
    keys = Object.keys(edges);
  for (const id of keys) {
    counts[id] = edges[id].length;
    targets[id] = [];
    state[id] = "undecided";
  }
  for (const [k, parents] of Object.entries(edges)) {
    for (const p of parents) targets[p].push(k);
  }
  const disabled = new Set(graph.disabled);
  for (const key of accepted) {
    if (!graph.eligible.includes(key)) throw Error("Ineligible input " + key);
    disabled.delete(graph.gates[key]);
  }
  for (const key of disabled) {
    state[key] = "out";
    queue.push(key);
  }
  for (const key of keys) {
    if (!counts[key] && state[key] === "undecided") {
      state[key] = "in";
      queue.push(key);
    }
  }
  for (let idx = 0; idx < queue.length; idx++) {
    const source = queue[idx];
    for (const target of targets[source]) {
      if (state[target] !== "undecided") continue;
      if (state[source] === "in") state[target] = "out";
      else if (--counts[target] === 0) state[target] = "in";
      else continue;
      queue.push(target);
    }
  }
  const objections = Object.create(null),
    claims = Object.create(null),
    steps = Object.create(null);
  const attacked = new Set();
  for (const [key, obj] of Object.entries(graph.objections)) {
    const label = graph.inactive.includes(key)
      ? "out"
      : state[obj.via ? "o:" + key : "c:" + obj.by];
    objections[key] = { in: "active", out: "inactive", undecided: "undecided" }[
      label
    ];
    if (label === "in") attacked.add(obj.target);
  }
  for (const key of Object.keys(graph.claims)) {
    const label = state["c:" + key];
    claims[key] =
      label === "in"
        ? "conditional"
        : label === "undecided"
          ? "undecided"
          : attacked.has(key)
            ? "defeated"
            : "unsupported";
  }
  for (const key of Object.keys(graph.steps)) steps[key] = state["s:" + key];
  return { claims, steps, objections };
}

if (typeof module !== "undefined" && module.exports) module.exports = decide;
