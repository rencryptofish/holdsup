const fs = require("node:fs");
const assert = require("node:assert/strict");
const decide = require("./live.js");
const data = JSON.parse(fs.readFileSync(0, "utf8"));
for (const example of data.trials) {
  const observed = JSON.parse(
    JSON.stringify(decide(data.graph, example.grants)),
  );
  assert.deepStrictEqual(observed, example.actual);
}
console.log("Verified", data.trials.length, "scenarios on", data.graph.thesis);
