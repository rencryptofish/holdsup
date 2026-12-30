(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const data = JSON.parse($("model").textContent),
    graphs = data.graphs;
  const esc = (x) =>
    String(x ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const entries = Object.entries,
    keys = Object.keys;
  const option = (id, t) =>
    '<option value="' + esc(id) + '">' + esc(t) + "</option>";
  const button = (k, v, t, css = "") =>
    '<button type="button" class="' +
    css +
    '" data-' +
    k +
    '="' +
    esc(v) +
    '">' +
    t +
    "</button>";
  const names = {
    conditional: "Conditional",
    unsupported: "Unsupported",
    defeated: "Defeated",
    undecided: "Undecided",
    in: "Active",
    out: "Inactive",
    active: "Active",
    inactive: "Inactive",
  };
  function symbol(v) {
    let ok = ["conditional", "in", "active"].includes(v);
    let kind = ok
      ? "pass"
      : v === "undecided"
        ? "open"
        : v === "defeated"
          ? "block"
          : "off";
    return (
      '<span class="status ' +
      kind +
      '"><i class="sign" aria-hidden="true">' +
      (ok ? "✓" : v === "undecided" ? "?" : v === "defeated" ? "×" : "–") +
      "</i>"
    );
  }
  const status = (v) => symbol(v) + esc(names[v] || v) + "</span>";
  const mode = matchMedia("(prefers-color-scheme: dark)");
  let chosen;
  function theme() {
    const dark = chosen ?? mode.matches;
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    $("theme").textContent = dark ? "Light mode" : "Dark mode";
  }
  $("theme").onclick = () => {
    chosen = document.documentElement.dataset.theme !== "dark";
    theme();
  };
  mode.addEventListener("change", theme);
  theme();

  let page = "series",
    graph = graphs.series,
    grants = new Set(),
    current = "super",
    history = [],
    state,
    currentCase,
    lastScenario = "recover";
  const title = (id) => graph.notes.labels[id] || id;
  const focusText = (id) =>
    title(id) + (id === graph.thesis ? " · Thesis" : "");
  const available = () =>
    keys(graph.steps).filter((k) => graph.eligible.includes(k));
  const cases = Object.fromEntries(data.cases.map((s) => [s.key, s]));
  const choices = [
    [
      "base",
      "On time",
      "The model can perform the job by 2027 and the research feedback loop works. The forecast has conditional support through the direct route.",
    ],
    [
      "delay",
      "Automation slips",
      "If the final tasks take longer to automate, the 2027 route closes. Without a reason to expect a timely recovery, the decade-end forecast loses support too.",
    ],
    [
      "recover",
      "Later catch-up",
      "Suppose the final tasks prove difficult, but another generation of models handles them in time. The 2027 claim loses support while the later route still reaches the decade-end forecast.",
    ],
    [
      "no_upgrade",
      "Possibility only",
      "Keep the same catch-up scenario. Withhold just the inference from a possible late surge to a firm forecast. The later route remains possible and the forecast loses its support.",
    ],
    [
      "wait",
      "Compute delays",
      "The models can do research, but they wait for compute. Extra researchers alone cannot deliver the speedup needed by either timeline.",
    ],
    [
      "economize",
      "Cheaper experiments",
      "The queue remains. If researchers can choose informative, smaller experiments, this graph treats the bottleneck as answered. How much time that actually saves is open.",
    ],
    [
      "no_compression",
      "No speedup",
      "Withdraw the inference from many copies to rapid research progress. The 2027 milestone can still hold while both paths to the decade-end claim lose support.",
    ],
  ];
  const checkpoints = [
    ["agi", "01", "AI researcher by 2027"],
    ["decade", "02", "Ten years of progress in one"],
    ["gradual", "03", "Later catch-up route"],
    ["super", "04", "Superintelligence before 2030"],
  ];
  function scenario(key) {
    const s = cases[key];
    lastScenario = key;
    $("switches").innerHTML = choices
      .map(
        ([k, name]) =>
          '<button data-case="' +
          k +
          '" aria-pressed="' +
          (k === key) +
          '">' +
          esc(name) +
          "</button>",
      )
      .join("");
    $("runway").innerHTML = checkpoints
      .map(([id, n, text]) =>
        button(
          "inspect",
          id,
          '<span class="tag">Claim ' +
            n +
            " <span>↘</span></span><strong>" +
            text +
            "</strong>" +
            status(s.targets[id]),
          "milestone",
        ),
      )
      .join("");
    $("result").textContent = choices.find((c) => c[0] === key)[2];
    choose("series", key, "super");
    for (const [k, v] of entries(s.targets))
      if (state.claims[k] !== v)
        throw Error("Scenario differs from HoldsUp " + k);
  }

  function presets() {
    let selection =
      page === "series" ? data.cases.map((s) => [s.key, s.name]) : [];
    if (graph.minimum)
      selection.push(["minimum", "One shortest route to the thesis"]);
    selection.push(
      ["leaves", "All eligible starting premises"],
      ["empty", "No claims granted"],
      ["off", "No claims or inferences"],
    );
    graph.tests.forEach((test, i) =>
      selection.push([
        "test" + i,
        "Reader test " + (i + 1) + " · " + names[test.observed],
      ]),
    );
    if (page === "bridges")
      selection.unshift([
        "supplement",
        "Original route, new premises withheld",
      ]);
    return selection;
  }
  function apply(key) {
    let enabled = available(),
      added = [];
    if (page === "series" && cases[key]) {
      const s = cases[key];
      enabled = enabled.filter((k) => !s.withdrawn_steps.includes(k));
      added = s.grants;
    } else if (key === "minimum") added = graph.minimum;
    else if (key === "supplement") added = graphs.series.minimum;
    else if (key === "leaves") added = graph.roots;
    else if (key === "off") enabled = [];
    else if (key.startsWith("test"))
      added = graph.tests[Number(key.slice(4))].grants;
    currentCase = key;
    grants = new Set([...enabled, ...added]);
    $("preset").value = key;
  }
  function choose(key, preset, target) {
    page = key;
    graph = graphs[page];
    history = [];
    current = target ?? graph.thesis;
    $("reading").value = key;
    $("focus").innerHTML = [
      graph.thesis,
      ...keys(graph.claims)
        .filter((k) => k !== graph.thesis)
        .sort((a, b) => title(a).localeCompare(title(b))),
    ]
      .map((id) => option(id, focusText(id)))
      .join("");
    $("search").value = "";
    $("filter").value = "all";
    const list = presets();
    $("preset").innerHTML =
      list.map(([id, t]) => option(id, t)).join("") +
      '<option value="custom" disabled>Custom assumptions</option>';
    apply(preset ?? (graph.minimum ? "minimum" : "leaves"));
    render();
  }
  function jump(id, record = true) {
    if (!Object.hasOwn(graph.claims, id)) return;
    if (record && current !== id) history.push(current);
    current = id;
    render();
  }
  function locate(id) {
    if (Object.hasOwn(graph.claims, id)) return id;
    if (Object.hasOwn(graph.steps, id)) return graph.steps[id].conclusion;
    if (Object.hasOwn(graph.objections, id))
      return locate(graph.objections[id].target);
    return graph.thesis;
  }
  function switchBox(id, caption) {
    if (!graph.eligible.includes(id)) return "";
    return (
      '<label class="grant"><input type="checkbox" data-toggle="' +
      esc(id) +
      '" ' +
      (grants.has(id) ? "checked" : "") +
      ' aria-label="' +
      esc(caption + (graph.steps[id] ? "" : " · " + title(id))) +
      '">' +
      esc(caption) +
      "</label>"
    );
  }
  function linked(id, context = "") {
    const value = state.claims[id];
    return (
      '<div class="slot">' +
      button(
        "claim",
        id,
        symbol(value) +
          '<span class="sr">' +
          esc(names[value]) +
          "</span></span><span>" +
          esc(context + title(id)) +
          '</span><b aria-hidden="true">→</b>',
      ) +
      "</div>"
    );
  }
  function attacks(id) {
    return entries(graph.objections)
      .filter(([, o]) => o.target === id)
      .map(([oid, o]) => {
        const what = {
          undercut: "Challenges this inference",
          undermine: "Challenges the direct basis",
          rebut: "Challenges this claim",
        }[o.kind];
        return (
          '<div class="cut">' +
          what +
          " · " +
          esc(names[state.objections[oid]]) +
          linked(o.by) +
          (o.via ? "<small>Requires step " + esc(o.via) + "</small>" : "") +
          "</div>"
        );
      })
      .join("");
  }
  function stepsTo(id) {
    return entries(graph.steps).filter(([, s]) => s.conclusion === id);
  }
  function headNote(text) {
    return '<span class="tag">' + esc(text) + "</span>";
  }
  function reasoning() {
    const routes = stepsTo(current);
    if (!routes.length)
      return (
        '<article class="group"><div class="head">' +
        headNote("Starting premise") +
        "</div><h3>No earlier step</h3><p>This reading takes the claim as a starting point. Its wording alone supplies no evidence for it.</p>" +
        switchBox(current, "Grant this premise") +
        "</article>"
      );
    return routes
      .map(([sid, s], idx) => {
        const label = state.steps[sid];
        const extra = s.rule ? " · Stated rule" : "";
        return (
          '<article class="group ' +
          (label === "in" ? "reached" : "") +
          '" data-step="' +
          esc(sid) +
          '"><div class="flex head">' +
          headNote(
            (routes.length > 1 ? "Route " + (idx + 1) : "Inference") +
              (s.premises.length + s.backing.length > 1
                ? " · All required"
                : "") +
              extra,
          ) +
          status(label) +
          "</div>" +
          s.premises.map((k) => linked(k)).join("") +
          s.backing.map((k) => linked(k, "Assumption · ")).join("") +
          attacks(sid) +
          switchBox(sid, "Allow inference · " + sid) +
          "</article>"
        );
      })
      .join('<div class="or tiny">OR</div>');
  }
  function inspectClaim() {
    const c = graph.claims[current],
      routes = stepsTo(current),
      alive = routes.filter(([sid]) => state.steps[sid] === "in");
    const source = data.source[c.page],
      marked = graph.extra?.includes(current);
    const reason =
      c.location === "reconstructed"
        ? marked
          ? "Reviewer’s extra assumption"
          : "Reconstructed by the reader"
        : c.location === "ambiguous"
          ? "Repeated source wording"
          : '<a target="_blank" rel="noopener noreferrer" href="' +
            esc(source.url + (c.fragment ? "#" + c.fragment : "")) +
            '">' +
            esc(c.page) +
            " · Text block " +
            c.line +
            " ↗</a>";
    const direct = grants.has(current);
    const context = routes.length
      ? alive.length +
        " of " +
        routes.length +
        " incoming " +
        (routes.length === 1 ? "route" : "routes") +
        " active" +
        (direct ? " · Also granted directly" : "")
      : direct
        ? "Granted as a starting premise"
        : "No direct grant";
    const outgoing = [
      ...new Set(
        Object.values(graph.steps)
          .filter((s) => [...s.premises, ...s.backing].includes(current))
          .map((s) => s.conclusion),
      ),
    ];
    const challenges = Object.values(graph.objections).filter(
      (o) => o.by === current,
    );
    const forward = outgoing
      .map((k) => button("claim", k, "Supports → " + esc(title(k))))
      .concat(
        challenges.map((o) =>
          button(
            "claim",
            locate(o.target),
            "Challenges → " + esc(title(locate(o.target))),
          ),
        ),
      );
    const flags = c.issues.length
      ? "<details><summary>Review flags · " +
        c.issues.length +
        "</summary><p>" +
        esc(c.issues.map((i) => i.reason).join(" ")) +
        "</p></details>"
      : "";
    const blocked =
      !graph.eligible.includes(current) && current !== graph.thesis;
    return (
      '<article class="node"><div class="head flex">' +
      headNote(current === graph.thesis ? "Thesis" : "Selected claim") +
      status(state.claims[current]) +
      "</div><h3>" +
      esc(title(current)) +
      "</h3><p>" +
      esc(context) +
      "</p>" +
      "<p>" +
      reason +
      (c.degree ? " · " + esc(c.degree) : "") +
      "</p>" +
      (routes.length
        ? switchBox(current, "Grant directly, even without a derivation")
        : "") +
      attacks(current) +
      (blocked ? "<p>HoldsUp has withheld this claim.</p>" : "") +
      flags +
      (forward.length
        ? '<div class="linkinfo">' + forward.join("") + "</div>"
        : "") +
      "</article>"
    );
  }
  function draw() {
    const frame = $("joint").getBoundingClientRect();
    if (frame.width <= 1) return;
    const end = $("node").getBoundingClientRect();
    const y = end.top + end.height / 2 - frame.top,
      w = frame.width;
    let paths = "";
    for (const el of $("reasons").querySelectorAll(".group")) {
      const rect = el.getBoundingClientRect(),
        y1 = rect.top + rect.height / 2 - frame.top;
      const live =
        el.classList.contains("reached") ||
        (!el.dataset.step && grants.has(current));
      const stroke = live ? "var(--yes)" : "var(--muted)";
      paths +=
        '<path d="M0 ' +
        y1 +
        " C" +
        w * 0.48 +
        " " +
        y1 +
        " " +
        w * 0.48 +
        " " +
        y +
        " " +
        (w - 7) +
        " " +
        y +
        '" fill="none" stroke="' +
        stroke +
        '" stroke-width="2" ' +
        (live ? "" : 'stroke-dasharray="4 4"') +
        "/>";
    }
    $("threads").innerHTML =
      paths +
      '<path d="M' +
      (w - 9) +
      " " +
      (y - 5) +
      " L" +
      (w - 1) +
      " " +
      y +
      " L" +
      (w - 9) +
      " " +
      (y + 5) +
      'Z" fill="currentColor"/>';
  }
  function renderList() {
    if (!$("allclaims").open) return;
    const q = $("search").value.toLocaleLowerCase(),
      filter = $("filter").value;
    let str = "";
    for (const id of [...keys(graph.claims), ...keys(graph.steps)]) {
      const c = graph.claims[id],
        s = graph.steps[id];
      const text = c ? title(id) : id + " → " + title(s.conclusion);
      if (![text, id].join(" ").toLocaleLowerCase().includes(q)) continue;
      if (filter === "roots" && !graph.roots.includes(id)) continue;
      if (filter === "enabled" && !grants.has(id)) continue;
      if (filter === "extra" && !graph.extra?.includes(id)) continue;
      if (filter === "rules" && !s) continue;
      if (filter === "flagged" && !c?.issues.length) continue;
      str +=
        '<div class="entry">' +
        button("claim", locate(id), esc(text) + " <b>→</b>", "lookup") +
        status(c ? state.claims[id] : state.steps[id]) +
        (switchBox(id, c ? "Grant" : "Allow") ||
          "<em>" + (id === graph.thesis ? "Thesis" : "Withheld") + "</em>") +
        "</div>";
    }
    $("list").innerHTML =
      str || '<p class="small">No matching inputs in this graph.</p>';
  }
  function render() {
    state = decide(graph, grants);
    $("focus").value = current;
    $("back").disabled = !history.length;
    $("thesis").disabled = current === graph.thesis;
    const total = keys(graph.claims).length,
      steptotal = keys(graph.steps).length;
    const given = keys(graph.claims).filter((k) => grants.has(k)).length;
    const steps = keys(graph.steps).filter((k) => grants.has(k)).length;
    $("score").innerHTML =
      "<span>Thesis</span>" +
      status(state.claims[graph.thesis]) +
      "<span>· " +
      given +
      " claims granted · " +
      steps +
      " of " +
      steptotal +
      " inferences allowed</span>";
    $("node").innerHTML = inspectClaim();
    $("reasons").innerHTML = reasoning();
    const required = graph.required.includes(current);
    let info = required
      ? "This input is necessary across all thesis-supporting combinations of starting premises when all eligible inferences are allowed. "
      : "";
    if (graph.cuts?.some((id) => graph.steps[id].conclusion === current))
      info +=
        "At least one incoming inference here is indispensable to the thesis in that same setting. ";
    $("footnote").textContent =
      info +
      "Map of " +
      total +
      " claims, " +
      steptotal +
      " inferences and " +
      keys(graph.objections).length +
      " objections. A dashed link indicates missing support. A checkmark shows conditional support or an active inference.";
    $("claimshead").textContent =
      "Inspect all claims and inferences · " + (total + steptotal);
    const n = graph.notes;
    let diff = n.difference;
    $("caveat").innerHTML =
      "<p><strong>Reading A</strong> &nbsp;" +
      esc(n.takeaway) +
      "</p>" +
      "<p><strong>One modeling choice</strong> &nbsp;" +
      esc(n.caveat.text) +
      "</p>" +
      (diff
        ? "<p><strong>Reading " +
          esc(diff.other) +
          "</strong> &nbsp;" +
          esc(diff.text) +
          "</p>"
        : "") +
      (page === "bridges"
        ? "<p>This version adds 30 assumptions to reading A. The reviewer’s changes are hypothetical. Switch to the original series above to compare.</p>"
        : "") +
      '<div class="linkinfo">' +
      [...new Set([...n.caveat.ids, ...(diff?.a_ids ?? [])].map(locate))]
        .map((k) => button("claim", k, "Trace → " + esc(title(k))))
        .join("") +
      "</div>";
    renderList();
    requestAnimationFrame(draw);
  }
  const go = () => {
    $("map").scrollIntoView({ block: "start" });
  };
  $("reading").innerHTML = entries(graphs)
    .map(([k, g]) =>
      option(
        k,
        (["series", "bridges", "intro"].includes(k) ? "" : k + " · ") + g.title,
      ),
    )
    .join("");
  $("reading").onchange = () => choose($("reading").value);
  $("preset").onchange = () => {
    apply($("preset").value);
    render();
  };
  $("focus").onchange = () => jump($("focus").value);
  $("back").onclick = () => {
    if (history.length) jump(history.pop(), false);
  };
  $("thesis").onclick = () => jump(graph.thesis);
  $("reset").onclick = () => {
    if (page === "series") choose(page, "recover", "super");
    else choose(page);
  };
  $("trace").onclick = () => {
    choose("series", lastScenario, "super");
  };
  $("withhold").onclick = () => {
    choose("bridges", "supplement", "decade");
    go();
  };
  $("augmented").onclick = () => {
    choose("bridges", "minimum", "decade");
    go();
  };
  $("original").onclick = () => {
    choose("series", "base", "decade");
    go();
  };
  $("search").oninput = renderList;
  $("filter").onchange = renderList;
  $("allclaims").ontoggle = renderList;
  document.addEventListener("click", (e) => {
    const el = e.target.closest("button, a");
    if (!el) return;
    const d = el.dataset;
    if (d.case) {
      scenario(d.case);
      $("switches")
        .querySelector('[aria-pressed="true"]')
        .focus({ preventScroll: true });
    }
    if (d.inspect) {
      choose("series", lastScenario, d.inspect);
      go();
    }
    if (d.claim) {
      jump(d.claim);
      if (
        el.closest("#allclaims") ||
        el.closest("#context") ||
        $("diagram").getBoundingClientRect().top < 0 ||
        innerWidth <= 720
      )
        $("diagram").scrollIntoView({ block: "start" });
      $("focus").focus({ preventScroll: true });
    }
    if (d.page) {
      choose(d.page, undefined, d.target);
      go();
    }
  });
  document.addEventListener("change", (e) => {
    const key = e.target.dataset.toggle;
    if (!key) return;
    const parent = e.target.closest("#list") ? "list" : "diagram";
    if (e.target.checked) grants.add(key);
    else grants.delete(key);
    currentCase = "custom";
    $("preset").value = "custom";
    const y = $("list").scrollTop;
    render();
    $("list").scrollTop = y;
    $(parent)
      .querySelector('[data-toggle="' + CSS.escape(key) + '"]')
      ?.focus({ preventScroll: true });
  });
  new ResizeObserver(draw).observe($("diagram"));

  const pct = (x, n) => (n ? ((100 * x) / n).toFixed(1) + "%" : "—");
  function paired() {
    const keys = Object.keys(data.queries);
    if (!keys.length) {
      $("paired").hidden = true;
      return;
    }
    const chapter = $("qchapter"),
      pairs = $("qpairs");
    chapter.innerHTML = keys
      .map((k) =>
        option(
          k,
          (["series", "intro"].includes(k) ? "" : k + " · ") + graphs[k].title,
        ),
      )
      .join("");
    chapter.value = keys.includes("II") ? "II" : keys[0];
    const answers = {
      can_be_absent: "Yes",
      required: "No",
      unmatched: "Unmatched",
      same_node: "Same claim",
      unreachable: "First claim unreachable",
      no_inference: "No rule for first claim",
    };
    function result() {
      const ch = chapter.value;
      const x = data.queries[ch][Number(pairs.value)];
      $("qresult").innerHTML =
        "<p>Can the graph support <strong>“" +
        esc(x.goal) +
        "”</strong> without also supporting <strong>“" +
        esc(x.other) +
        '”</strong>?</p><div class="answers">' +
        entries(x.results)
          .map(
            ([arm, code]) =>
              "<span>Reading " +
              arm +
              " &nbsp; <strong>" +
              answers[code] +
              "</strong></span>",
          )
          .join("") +
        "</div>";
      const ex = x.example;
      $("qexample").replaceChildren();
      if (!ex) return;
      function openAt(claim) {
        choose(ch, "empty", claim);
        grants = new Set([...available(), ...ex.grants]);
        currentCase = "custom";
        $("preset").value = "custom";
        render();
        if (
          state.claims[ex.target] !== ex.targetStatus ||
          state.claims[ex.condition] !== ex.expected
        )
          throw Error("Probe mismatch " + ch);
        go();
      }
      for (const [id, t] of [
        [ex.target, "Inspect A’s first claim · " + names[ex.targetStatus]],
        [ex.condition, "Second claim in the same case · " + names[ex.expected]],
      ]) {
        const control = document.createElement("button");
        control.type = "button";
        control.onclick = () => openAt(id);
        control.textContent = t;
        $("qexample").append(control);
      }
    }
    function list() {
      pairs.innerHTML = data.queries[chapter.value]
        .map((row, i) => option(i, i + 1 + ". " + row.goal + " / " + row.other))
        .join("");
      result();
    }
    chapter.onchange = list;
    pairs.onchange = result;
    list();
  }
  function sums(row, set, measure) {
    let union = 0,
      common = 0;
    for (const [k, v] of entries(row.pairs)) {
      if (set === "pooled" || set === k) {
        union += v[measure].union;
        common += v[measure].common;
      }
    }
    return { common, union, label: pct(common, union) };
  }
  function compare() {
    const filter = $("pair").value;
    let output =
        '<div class="barline headrow"><span class="tiny">Text</span><div class="axis"><span>0%</span><span>50%</span><span>100%</span></div><span></span></div>',
      table =
        "<table><thead><tr><th>Text</th><th>Shared spans</th><th>Shared groups</th><th>A claims</th><th>B claims</th><th>C claims</th><th>Dependencies</th></tr></thead><tbody>";
    let total = [0, 0, 0, 0];
    for (const [k, row] of entries(data.rollup.pages)) {
      const a = sums(row, filter, "spans"),
        b = sums(row, filter, "groups");
      if (k !== "series") {
        total[0] += a.common;
        total[1] += a.union;
        total[2] += b.common;
        total[3] += b.union;
      }
      const label =
        (["series", "intro"].includes(k) ? "" : k + " · ") + row.title;
      const link =
        '<a href="#map" data-page="' + k + '">' + esc(label) + "</a>";
      const bar = (x, category, cl) => {
        const tip =
          label +
          " · " +
          category +
          " · " +
          x.common.toLocaleString() +
          " shared out of " +
          x.union.toLocaleString() +
          " in the union · " +
          x.label;
        return (
          '<div tabindex="0" class="bar" role="img" data-hint="' +
          esc(tip) +
          '" aria-label="' +
          esc(tip) +
          '"><i class="' +
          cl +
          '" style="width:' +
          (x.union ? (100 * x.common) / x.union : 0) +
          '%"></i></div>'
        );
      };
      output +=
        '<div class="barline">' +
        link +
        '<div class="tracks">' +
        bar(a, "Quoted spans", "blue") +
        bar(b, "Premise groups", "orange") +
        '</div><div class="val"><span>' +
        a.label +
        "</span><span>" +
        b.label +
        "</span></div></div>";
      const fraction = (x) => x.common + " / " + x.union;
      table +=
        "<tr><td>" +
        esc(label) +
        "</td><td>" +
        fraction(a) +
        "</td><td>" +
        fraction(b) +
        "</td>" +
        ["A", "B", "C", "dependencies"]
          .map((j) => "<td>" + (row.arms[j]?.counts.claims ?? "—") + "</td>")
          .join("") +
        "</tr>";
    }
    $("bars").innerHTML = output;
    const c = data.certainty;
    $("datatable").innerHTML =
      table +
      "</tbody></table><p>Claim counts include reconstructed claims. The dependencies method was run separately on each of the nine pages.</p>" +
      (c
        ? "<p>The optional certainty pass rejected all " +
          c.fallbacks +
          " batches and retained the draft graphs. When checked separately, " +
          c.passed +
          " of " +
          (c.passed + c.rejected) +
          " individual proposals passed validation. They remain outside these graphs. The checked readings A, B and C use a separate method.</p>"
        : "");
    $("overview").innerHTML =
      "Across nine pages, the readings overlap on <strong>" +
      pct(total[0], total[1]) +
      "</strong> of the quoted passages and <strong>" +
      pct(total[2], total[3]) +
      "</strong> of the groups of premises supporting a conclusion. The same model read each page three times with the same prompt. An exact match requires the same source boundaries.";
    $("metric").textContent =
      "The combined reading is shown separately. For each measure, the total is the sum of the pairwise intersections divided by the sum of the pairwise unions. Agreement measures repeatability. The essays have no human answer key.";
  }
  const tip = $("tip");
  function showHint(e) {
    const el = e.target.closest("[data-hint]");
    if (!el) return;
    const box = el.getBoundingClientRect();
    tip.textContent = el.dataset.hint;
    tip.hidden = false;
    tip.style.left =
      Math.max(8, Math.min(box.left, innerWidth - tip.offsetWidth - 10)) + "px";
    tip.style.top =
      (box.top > tip.offsetHeight + 14
        ? box.top - tip.offsetHeight - 8
        : box.bottom + 6) + "px";
  }
  for (const ev of ["mouseover", "focusin"])
    $("bars").addEventListener(ev, showHint);
  for (const ev of ["mouseout", "focusout", "click"])
    $("bars").addEventListener(ev, () => {
      tip.hidden = true;
    });
  window.addEventListener("scroll", () => {
    tip.hidden = true;
  });
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") tip.hidden = true;
  });
  $("pair").onchange = compare;
  function evidence() {
    let body =
      "<p>Two additional GPT-6.3 Astra readings independently assessed 17 selected claims using the same 14 reference notes. The evidence set is limited. An insufficient finding leaves a question open. These reviews never supply assumptions to the interactive scenarios.</p>";
    let reasoning =
      "<p>For these 13 inferences, reviewers assumed the immediate premises were true. They then asked whether those premises were relevant, whether they jointly sufficed, and whether the general rule was warranted. The reviews are independent readings by the same model. They share the same research notes.</p>";
    const jumpTo = (chapter, cid, txt) =>
      '<a href="#map" data-page="' +
      esc(chapter) +
      '" data-target="' +
      esc(cid) +
      '">' +
      esc(txt) +
      " ↑</a>";
    for (const [chapter, part] of entries(data.review.one ?? {})) {
      if (!graphs[chapter]) continue;
      for (const [cid, record] of entries(part.evidence)) {
        let label = graphs[chapter].notes.labels[cid];
        const alt = data.review.two?.[chapter]?.evidence[cid];
        const line = (v, n) =>
          "<p><strong>Reviewer " +
          n +
          " · " +
          esc(v.stance) +
          "</strong> &nbsp;" +
          esc(v.note) +
          "</p>";
        const links = [...new Set([...record.sources, ...(alt?.sources ?? [])])]
          .map((id) => data.sources[id])
          .map(
            (r) =>
              '<a href="' +
              esc(r.url) +
              '" rel="noopener noreferrer" target="_blank">' +
              esc(r.title) +
              " ↗</a>",
          );
        body +=
          '<div class="review-item"><h3>' +
          esc(chapter === "series" ? "Series" : chapter) +
          " · " +
          esc(label) +
          "</h3>" +
          line(record, 1) +
          (alt ? line(alt, 2) : "") +
          jumpTo(chapter, cid, "Trace claim") +
          " &nbsp; " +
          links.join(" &nbsp; ") +
          "</div>";
      }
      for (const [sid, v] of entries(part.assessments)) {
        const alt = data.review.two?.[chapter]?.assessments[sid];
        const graph = graphs[chapter],
          s = graph.steps[sid],
          to = s.conclusion;
        const inputs = [...s.premises, ...s.backing]
          .map((cid) => esc(graph.notes.labels[cid]))
          .join(" &nbsp;+&nbsp; ");
        const line = (row, n) =>
          "<p><strong>Reviewer " +
          n +
          "</strong> · Relevance " +
          esc(row.relevance) +
          " · Sufficiency " +
          esc(row.sufficiency) +
          " · Warrant " +
          esc(row.warrant) +
          "</p><p>" +
          esc(row.reason) +
          "</p>";
        reasoning +=
          '<div class="review-item"><h3>' +
          esc(chapter === "series" ? "Series" : chapter) +
          " · " +
          esc(graph.notes.labels[to]) +
          "</h3><p><strong>Premises</strong> &nbsp;" +
          inputs +
          "</p>" +
          line(v, 1) +
          (alt ? line(alt, 2) : "") +
          jumpTo(chapter, to, "Trace inference · " + sid) +
          "</div>";
      }
    }
    $("reviews").innerHTML = body;
    $("inferences").innerHTML = reasoning;
    const t = data.rollup.checked;
    const checked = Object.values(graphs).reduce((n, g) => n + g.checks, 0);
    $("method").innerHTML =
      "<p>The corpus includes the introduction and eight essays, including textual notes and captions. Figures were not read as images. Three separate GPT-6.3 Astra contexts at high reasoning effort read each page. A fourth used HoldsUp’s dependencies prompt and a separate certainty review. Three more contexts read the combined work. Reading A was the first, chosen without ranking the results.</p>" +
      "<p>The checked reader proposes a graph and predicts results under hypothetical grants. HoldsUp validates the structure, resolves quotations, runs the tests and can request one correction. Across the separate pages, " +
      (t.matches || 0) +
      " of " +
      (t.tests || 0) +
      " predictions matched. Removing directly granted intermediate claims changed " +
      (t.lost || 0) +
      " of " +
      (t.successful || 0) +
      " positive cases to a different result. This measures reliance on those grants.</p>" +
      "<p>The agreement comparison uses unique source spans. Complete premise groups require the same conclusion, direct premises and backing claims, all uniquely located. Reconstructed inputs and ambiguous matches are omitted. A lower overlap can reflect a different level of detail, a different reading, or a mistake. These measures do not establish accuracy. There is no human answer key for these essays.</p>" +
      "<p>The full-series comparison uses five identical source spans in all three graphs. Two original graphs let the forecast survive the loss of support for the 2027 milestone. Removing one disputed certainty annotation restored this alternative in the third graph. All three still required accelerated research. Two of the 21 original full-series tests tried to grant blocked claims. The readers changed those tests, leaving the graphs unchanged. All 21 revised tests ran and matched their predictions.</p>" +
      "<p>HoldsUp linked external reviews to five specific chapter graphs. It left Essay II and the combined work unbound because the graphs contain ambiguous or blocked statements. Their external assessments are provisional. The timeline and map use hypothetical grants only.</p>" +
      "<p>The map runs offline on the argument frameworks exported by HoldsUp. The browser’s solver was checked against the Python package in " +
      checked +
      " scenarios, including randomized grants. Added assumptions are an alternative model. A shortest route minimizes the number of granted starting premises with all eligible inferences allowed. Many routes can tie.</p>";
  }
  function budget() {
    const plan = data.schedule.find((x) =>
      ["window", "speed", "delay"].every((id) => x[id] === Number($(id).value)),
    );
    const limit = plan.limit;
    const claim = limit
      ? "<strong>" +
        limit.percentage.toFixed(2) +
        "%</strong> <span>Maximum share of the original schedule that can stay at its old speed.</span>"
      : "<strong>No fit</strong> <span>Even accelerating the entire research program would miss the target.</span>";
    $("threshold").innerHTML = claim;
  }
  for (const [id, initial] of Object.entries({
    window: 12,
    speed: 20,
    delay: 3,
  })) {
    $(id).innerHTML = [...new Set(data.schedule.map((x) => x[id]))]
      .map((n) =>
        option(n, n + (id === "speed" ? "×" : n === 1 ? " month" : " months")),
      )
      .join("");
    $(id).value = String(initial);
    $(id).onchange = budget;
  }
  scenario("recover");
  paired();
  compare();
  evidence();
  budget();
})();
