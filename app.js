(() => {
  const D = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) k === "text" ? (n.textContent = v) : n.setAttribute(k, v);
    n.append(...kids);
    return n;
  };
  const svg = (tag, attrs = {}, text) => {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };

  // One tooltip, for pointer and keyboard.
  const tip = $("tip");
  const place = (x, y) => {
    tip.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8))}px`;
    tip.style.top = `${y - tip.offsetHeight - 12 < 8 ? y + 18 : y - tip.offsetHeight - 12}px`;
  };
  const hint = (node, text) => {
    const show = (x, y) => { tip.textContent = typeof text === "function" ? text() : text; tip.hidden = false; place(x, y); };
    const hide = () => { tip.hidden = true; };
    node.addEventListener("pointermove", (e) => show(e.clientX, e.clientY));
    node.addEventListener("pointerleave", hide);
    node.addEventListener("focus", () => { const b = node.getBoundingClientRect(); show(b.left + b.width / 2, b.top); });
    node.addEventListener("blur", hide);
  };
  // Terms that open a short definition: hover, tap or keyboard.
  for (const b of document.querySelectorAll(".term")) {
    hint(b, b.dataset.tip);
    b.setAttribute("aria-describedby", "tip");
    b.addEventListener("click", () => { const r = b.getBoundingClientRect(); tip.textContent = b.dataset.tip; tip.hidden = false; place(r.left, r.top); });
  }
  addEventListener("keydown", (e) => { if (e.key === "Escape") tip.hidden = true; });
  addEventListener("pointerdown", (e) => { if (!e.target.closest(".term")) tip.hidden = true; });
  addEventListener("scroll", () => { // a term reached with the keyboard keeps its definition as the page moves to it
    const b = document.activeElement;
    if (!tip.hidden && b.matches(".term:focus-visible")) { const r = b.getBoundingClientRect(); place(r.left, r.top); } else tip.hidden = true;
  }, { passive: true });
  const ended = ([m, f, t]) => `${m} money back\n${f} another fix\n${t} explanation only`;

  // The calls.
  // The game asks for a guess before showing the answer, because a number that surprises you is easier
  // to remember. The quotes are written for the page; the outcomes are real.
  const LINES = {
    fees: "I paid on time and you still charged me a late fee. I've called about it already.",
    opened_without_consent: "There's a card in my name that I never opened. I want it gone.",
    purchase_dispute: "I canceled that subscription months ago and it still charges my card. You sided with the company.",
    application_denied: "You turned me down for a card and I don't understand why.",
    rewards: "I met the spending target and the bonus points never showed up.",
  };
  const game = $("game"), gaps = [];
  // The reveal: money-back dots land one by one, slowly enough to race the guess; the rest sweep in.
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const PER_MONEY = 17, PER_REST = 5, POP = 260;
  const landsAt = (i, money) => Math.min(i, money) * PER_MONEY + Math.max(0, i - money) * PER_REST;
  const dots = (of100, guess) => {
    const g = el("div", { class: "grid", role: "img", "aria-label": of100 ? `Of 100: ${ended(of100).replace(/\n/g, ", ")}` : "100 complaints, outcome hidden" });
    for (let i = 0; i < 100; i++) {
      const dot = el("i", of100 ? { class: i < of100[0] ? "m" : i < of100[0] + of100[1] ? "f" : "t", style: `animation-delay:${landsAt(i, of100[0])}ms` } : {});
      if (of100 && i === guess - 1) dot.classList.add("guessed");
      g.append(dot);
    }
    if (of100) g.classList.add("reveal");
    return g;
  };
  // One call: guess, reveal, score. The answer's space is reserved from the start so the page doesn't
  // jump.
  const round = (i, focus) => {
    const c = D.calls[i];
    const out = el("output", { text: "50 of 100", for: "g" });
    const slider = el("input", { id: "g", type: "range", min: 0, max: 100, value: 50, "aria-label": "Your guess, out of 100" });
    const blank = dots();
    const aim = () => { out.textContent = `${slider.value} of 100`; [...blank.children].forEach((d, k) => d.classList.toggle("aim", k < slider.value)); };
    slider.addEventListener("input", aim);
    aim();
    const go = el("button", { type: "button", text: "Show how they ended" });
    const left = el("div", {}, el("p", { class: "step", text: `Call ${i + 1} of ${D.calls.length}: ${c.name.toLowerCase()}` }),
      el("p", { class: "quote", text: `"${LINES[c.id]}"` }), el("label", { class: "guess" }, out, slider), go);
    const right = el("div", {}, blank, el("p", { class: "verdict" }), el("p", { class: "small ring", text: "\u00a0" })); // holds the answer's space
    game.replaceChildren(el("div", { class: "call" }, left, right));
    if (focus) slider.focus({ preventScroll: true });
    go.addEventListener("click", () => {
      const gap = Math.abs(slider.value - c.of100[0]);
      gaps.push(gap);
      slider.disabled = true;
      const money = c.of100[0], guess = +slider.value;
      const score = el(gap <= 5 ? "mark" : "span", { class: "score", text: gap === 0 ? "Exactly right." : gap <= 5 ? "You were close." : `You were off by ${gap}.` });
      const v = el("p", { class: "verdict" }, el("b", { text: `${money} got money back. ` }),
        el("span", { class: "rest" }, `${c.of100[1]} got another fix and ${c.of100[2]} got an explanation only. `, score));
      const ring = [el("p", { class: "small ring", text: guess ? "The ringed dot is your guess." : "\u00a0" })];
      const grid = dots(c.of100, guess);
      if (still.matches) right.replaceChildren(grid, v, ...ring);
      else {
        const n = el("b", { text: "0" }), count = el("p", { class: "verdict", "aria-hidden": "true" }, n, el("b", { text: " got money back." }));
        const t0 = performance.now(), end = money * PER_MONEY;
        const tick = (t) => {
          if (!count.isConnected) return;
          n.textContent = Math.min(money, Math.max(0, Math.ceil((t - t0) / PER_MONEY)));
          if (t - t0 < end) requestAnimationFrame(tick);
        };
        right.replaceChildren(grid, count, ...ring);
        requestAnimationFrame(tick);
        setTimeout(() => { if (count.isConnected) count.replaceWith(v); }, landsAt(99, money) + POP / 2);
      }
      const last = i === D.calls.length - 1;
      const next = el("button", { type: "button", text: last ? "See how you did" : "Next call" });
      go.replaceWith(next);
      next.focus({ preventScroll: true });
      next.addEventListener("click", () => (last ? finish() : round(i + 1, true)));
    });
  };
  const finish = () => {
    const avg = Math.round(gaps.reduce((a, b) => a + b, 0) / gaps.length);
    const again = el("button", { type: "button", text: "Play again" });
    again.addEventListener("click", () => { gaps.length = 0; round(0, true); });
    const list = el("div", { class: "rows" }, ...D.calls.map((c) => problem(c.name, c.of100, null)));
    game.replaceChildren(el("div", { class: "call" },
      el("div", {}, el("p", { class: "quote", text: `On average you were off by ${avg}.` }),
        el("p", { text: "The problem a customer names says a lot about how the complaint will end. These are averages, though: the same problem can end very differently from one card company to the next." }), again), list));
    again.focus({ preventScroll: true });
  };

  // How 100 complaints ended, as one bar.
  // One bar per problem with all three endings, so a low refund rate can't hide that people got another
  // kind of fix.
  const problem = (name, of100, n) => {
    const bar = el("div", { class: "stack", tabindex: 0, role: "img", "aria-label": `${name}: ${ended(of100).replace(/\n/g, ", ")}` });
    ["money", "fix", "told"].forEach((k, j) => { if (of100[j]) bar.append(el("i", { class: k, style: `flex:${of100[j]} 0 0` })); });
    hint(bar, `Of 100 complaints\n${ended(of100)}${n ? `\n${n.toLocaleString("en-US")} complaints in all` : ""}`);
    const [m, f] = of100;
    return el("div", { class: "prob" }, el("div", { class: "n" }, el("span", { text: name }), el("em", { text: f > m ? `${f}% another fix` : `${m}% money back` })), bar);
  };
  const SHOWN = 4;
  for (const lane of document.querySelectorAll(".lane")) {
    const rows = D.lanes[lane.dataset.lane].problems.map((p) => problem(p.name, p.of100, p.n));
    const box = lane.querySelector(".rows"), extra = rows.slice(SHOWN);
    box.append(...rows);
    if (extra.length < 2) continue;
    // The next row fades out under the button, so the chart visibly carries on.
    const open = el("button", { type: "button", class: "unfold" });
    const fold = (shut) => {
      box.classList.toggle("folded", shut);
      extra.forEach((r, i) => { r.inert = shut; r.hidden = shut && i > 0; r.classList.toggle("peek", shut && i === 0); });
      open.setAttribute("aria-expanded", !shut);
      open.textContent = shut ? `+ Show ${extra.length} more problems` : "\u2212 Show fewer";
    };
    open.addEventListener("click", () => fold(!box.classList.contains("folded")));
    addEventListener("beforeprint", () => fold(false));
    box.append(open);
    fold(true);
  }

  const run = (ms, step, then) => {
    const t0 = performance.now();
    const tick = (now) => { const t = Math.min(1, Math.max(0, (now - t0) / ms)); step(t); if (t < 1) requestAnimationFrame(tick); else if (then) then(); };
    requestAnimationFrame(tick);
  };

  // One dispute complaint among the credits banks gave: 3,000 dots, one of them marked.
  const field = (node, W) => {
    const COUNT = 3000, cols = W < 560 ? 60 : 100, step = W / cols, r = step * 0.33, top = 30, H = top + (COUNT / cols) * step;
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "About 3,000 green dots for dispute credits given by banks, and one black dot for one complaint to the government" });
    let d = "";
    const at = cols - 4, row = 3;
    for (let i = 0; i < COUNT; i++) {
      const c = i % cols, k = Math.floor(i / cols);
      if (Math.hypot(c - at, k - row) < 2.3) continue; // clear space around the marked dot
      d += `M${(c * step + step / 2 - r).toFixed(1)} ${(top + k * step + step / 2).toFixed(1)}a${r.toFixed(2)} ${r.toFixed(2)} 0 1 0 ${(2 * r).toFixed(2)} 0a${r.toFixed(2)} ${r.toFixed(2)} 0 1 0 ${(-2 * r).toFixed(2)} 0`;
    }
    const x = at * step + step / 2, y = top + row * step + step / 2;
    const clip = svg("clipPath", { id: "field-clip" }), full = Math.hypot(W, H), hole = svg("circle", { cx: x, cy: y, r: full });
    clip.append(hole);
    s.append(clip, svg("path", { d, fill: "#0b7a5c", "clip-path": "url(#field-clip)" }), svg("line", { x1: x, x2: x, y1: 20, y2: y, stroke: "#141414", "stroke-width": 1.5 }),
      svg("circle", { cx: x, cy: y, r: step * 0.95, fill: "#141414" }),
      svg("text", { x: 0, y: 14, class: "lab many" }, W < 560 ? "3,000 credits" : "About 3,000 credits given by banks"),
      svg("text", { x: W, y: 14, "text-anchor": "end", class: "lab" }, W < 560 ? "1 complaint" : "1 complaint to the government"));
    node.replaceChildren(s);
    // The one complaint alone, then the credits spread out from it.
    const many = s.querySelector(".many");
    return {
      wait: () => { hole.setAttribute("r", 0); many.style.opacity = 0; },
      play: () => run(650, (t) => { hole.setAttribute("r", full * t * t); many.style.opacity = Math.max(0, t * 3 - 2); }),
      show: () => { hole.setAttribute("r", full); many.style.opacity = 1; },
    };
  };

  // Share of complaints against share of refunds.
  const top = Math.max(...D.five.map((r) => r.refunds));
  $("five").append(...D.five.map((r) => {
    const bar = (cls, v, what) => el("div", {}, el("i", { class: cls, style: `width:${(v / top) * 62}%` }), `${v}% of ${what}`);
    return el("div", { class: "bar-row" }, el("span", { text: r.name }), el("div", { class: "track" }, bar("told", r.volume, "complaints"), bar("money", r.refunds, "refunds")));
  }));

  // Dollars on one side, complaints on the other. Two units, so two columns, each with its own scale.
  const most = (k) => Math.max(...D.stakes.map((r) => r[k]));
  $("stakes").append(...D.stakes.map((r) => {
    const bar = (cls, k, text) => el("div", {}, el("i", { class: cls, style: `width:${(r[k] / most(k)) * 58}%` }), el("b", { text }));
    return el("div", { class: "stake" }, el("span", { text: r.name }), bar("ink", "billions", `$${r.billions < 10 ? r.billions : Math.round(r.billions)} billion`), bar("told", "complaints", `${r.complaints.toLocaleString("en-US")} complaints`));
  }));

  // Complaints for each company's size. The small label is the change over two years.
  const wide = Math.max(...D.size.map((r) => r.rate));
  $("size").append(...D.size.map((r, i) => el("div", { class: i === 0 || i === D.size.length - 1 ? "co hi" : "co" }, el("span", { text: r.name }),
    el("div", {}, el("i", { class: "ink", style: `--w:${(r.rate / wide) * 62}` }), el("b", { text: r.rate }), el("span", { class: "was", text: `${r.change > 0 ? "↑ +" : r.change < 0 ? "↓ −" : ""}${Math.abs(r.change)}${i ? "" : " in two years"}` })))));

  // Themes in the text: green goes with money back more often, gray less often.
  $("themes").append(...D.themes.map((r) => el("div", { class: "co" }, el("span", { text: r.name }),
    el("div", {}, el("i", { class: r.points > 0 ? "money" : "told", style: `--w:${(Math.abs(r.points) / D.themes[0].points) * 55}` }),
      el("b", { text: `${r.points > 0 ? "+" : "\u2212"}${Math.abs(r.points)}` }), el("span", { class: "was", text: `n = ${r.n.toLocaleString("en-US")}` })))));
  $("methods").append(...D.methods.map((r) => el("div", { class: "co" }, el("span", { text: r.name }),
    el("div", {}, el("i", { class: "ink", style: `--w:${(r.right - 50) * 2.1}` }), el("b", { text: `${r.right}%` })))));

  // What grew.
  $("grew").append(...D.grew.map((r) => el("div", { class: r.focus ? "co hi" : "co" }, el("span", { text: r.name }),
    el("div", {}, el("i", { class: "ink", style: `--w:${(r.rise / D.grew[0].rise) * 62}` }), el("b", { text: `+${r.rise}%` }), el("span", { class: "was", text: `n = ${r.n.toLocaleString("en-US")}` })))));

  // Quarterly charts.
  const label = (q) => { const m = 8 + (q - 1) * 3; return new Date(2023, m, 1).toLocaleDateString("en-US", { month: "short", year: "numeric" }); };
  // Shared drawing for the two quarterly charts. Hand-written SVG and no chart library: the page stays
  // small, and labels can sit on the lines where a legend would make readers look back and forth. Arrow
  // keys and touch work as well as a mouse.
  const lines = (node, series, max, step, fmt, W, about, years) => {
    const H = 260, L = 44, R = series.length > 1 ? 122 : 14, T = 12, B = 30, Q = D.quarters;
    const x = (i) => L + (i * (W - L - R)) / (Q.length - 1), y = (v) => H - B - (v * (H - T - B)) / max;
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": about, tabindex: 0 });
    for (let v = 0; v <= max; v += step) {
      s.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "#e4e4e4" }), svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, fmt(v)));
    }
    (W - L - R > 340 ? [0, 4, 8, 11] : W - L - R > 230 ? [0, 6, 11] : [0, 11]).forEach((i) => s.append(svg("text", { x: x(i), y: H - 8, "text-anchor": i === 11 ? "end" : i ? "middle" : "start" }, label(Q[i].q))));
    const hair = svg("line", { y1: T, y2: H - B, stroke: "#767676", visibility: "hidden" });
    s.append(hair);
    for (const r of series) {
      const g = svg("g", { class: `series s-${r.key}` });
      s.append(g);
      g.append(svg("polyline", { points: Q.map((q, i) => `${x(i)},${y(q[r.key])}`).join(" "), fill: "none", stroke: r.color, "stroke-width": 2.5, "stroke-linejoin": "round", "stroke-linecap": "round" }),
        svg("circle", { cx: x(11), cy: y(Q[11][r.key]), r: 5, fill: r.color, stroke: "#fff", "stroke-width": 2 }));
      if (series.length > 1) g.append(svg("text", { x: x(11) + 12, y: y(Q[11][r.key]) + 4, class: "lab" }, `${fmt(Q[11][r.key])} ${r.name.toLowerCase()}`));
    }
    if (years) {
      const g = svg("g", { class: "s-note" }), room = W > 560;
      [[0, 3, years[0], "first year"], [8, 11, years[1], "latest year"]].forEach(([i, k, v, when]) => {
        const peak = Math.max(v, ...Q.slice(i, k + 1).map((q) => q[series[0].key]));
        g.append(svg("rect", { x: x(i), y: y(peak) - 5, width: x(k) - x(i), height: y(0) - y(peak) + 5, fill: "#0b7a5c", opacity: 0.09 }),
          svg("text", { x: (x(i) + x(k)) / 2, y: y(peak) - 12, "text-anchor": "middle", class: "lab" }, room ? `${v}%, ${when}` : `${v}%`));
      });
      s.append(g);
    }
    let at = 11;
    const text = () => `Three months from ${label(Q[at].q)}\n${series.map((r) => `${fmt(Q[at][r.key])} ${r.name.toLowerCase()}`).join("\n")}`;
    const mark = () => { hair.setAttribute("x1", x(at)); hair.setAttribute("x2", x(at)); hair.setAttribute("visibility", "visible"); };
    s.addEventListener("pointermove", (e) => {
      const b = s.getBoundingClientRect();
      at = Math.max(0, Math.min(11, Math.round((((e.clientX - b.left) / b.width) * W - L) / ((W - L - R) / 11))));
      mark();
    });
    hint(s, text);
    s.addEventListener("focus", mark);
    s.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!d) return;
      e.preventDefault(); at = Math.max(0, Math.min(11, at + d)); mark(); tip.textContent = text();
    });
    for (const ev of ["pointerleave", "blur"]) s.addEventListener(ev, () => hair.setAttribute("visibility", "hidden"));
    node.replaceChildren(s);
  };

  // Purchase disputes by company, one plain bar each.
  $("peers").append(...D.peers.map((p, i) => {
    const row = el("div", { class: i === 0 || i === D.peers.length - 1 ? "co hi" : "co" }, el("span", { text: p.name }), el("div", {}, el("i", { class: "money", style: `--w:${(p.rate / D.peers[0].rate) * 62}` }), el("b", { text: `${p.rate}%` }), el("span", { class: "was", text: `n = ${p.n.toLocaleString("en-US")}` })));
    hint(row, `${p.name}\n${p.rate}% of ${p.n.toLocaleString("en-US")} dispute complaints ended in money back`);
    return row;
  }));

  // Monthly counts against limits set from the first year.
  // Intent: show how a monitor thinks. The usual range is drawn first, then the flag, then the jump, so
  // the reader sees that the warning came before the event.
  const monitor = (node, W) => {
    const { counts, lo, hi, flag } = D.monitor, H = 280, L = 46, R = 14, T = 14, B = 30, max = 2000;
    const x = (i) => L + (i * (W - L - R)) / (counts.length - 1), y = (v) => H - B - (v * (H - T - B)) / max;
    const name = (i, month) => new Date(2023, 8 + i, 1).toLocaleDateString("en-US", { month, year: "numeric" });
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", tabindex: 0, "aria-label": `Dispute complaints a month went from ${counts[0]} to ${counts[35].toLocaleString("en-US")}. The upper limit is ${hi}. The flag comes in ${name(flag - 1, "long")}.` });
    s.append(svg("rect", { x: L, width: W - L - R, y: y(hi), height: y(lo) - y(hi), fill: "#efefef" }));
    for (let v = 0; v <= max; v += 500) s.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: "#e4e4e4" }), svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, v.toLocaleString("en-US")));
    (W < 480 ? [0, 12, 35] : [0, 12, 24, 35]).forEach((i) => s.append(svg("text", { x: x(i), y: H - 8, "text-anchor": i === 35 ? "end" : i ? "middle" : "start" }, name(i, "short"))));
    const run36 = svg("g"), flagged = svg("g", { class: "callout" }), leap = svg("g", { class: "callout" });
    s.append(svg("text", { x: L + 8, y: y(lo) + 17 }, "Shaded: the usual range"), run36, flagged, leap);
    run36.append(svg("polyline", { points: counts.map((v, i) => `${x(i)},${y(v)}`).join(" "), fill: "none", stroke: "#141414", "stroke-width": 2, "stroke-linejoin": "round" }));
    counts.forEach((v, i) => { if (i >= 12 && (v > hi || v < lo)) run36.append(svg("circle", { cx: x(i), cy: y(v), r: 4, fill: "#141414", stroke: "#fff", "stroke-width": 1.5 })); });
    const fx = x(flag - 1), fy = y(counts[flag - 1]);
    flagged.append(svg("line", { x1: fx, x2: fx, y1: fy - 8, y2: y(1330), stroke: "#141414" }), svg("text", { x: fx - 6, y: y(1330) + 4, "text-anchor": "end", class: "lab" }, `Flag: ${name(flag - 1, "short")}`));
    const jx = x(D.monitor.jump - 1), jy = y(counts[D.monitor.jump - 1]);
    leap.append(svg("circle", { cx: jx, cy: jy, r: 8, fill: "none", stroke: "#141414", "stroke-width": 1.5 }), svg("text", { x: jx - 14, y: jy - 2, "text-anchor": "end", class: "lab" }, `Biggest jump: ${name(D.monitor.jump - 1, "short")}`));
    let at = 35;
    const hair = svg("line", { y1: T, y2: H - B, stroke: "#767676", visibility: "hidden" });
    s.append(hair);
    const mark = () => { hair.setAttribute("x1", x(at)); hair.setAttribute("x2", x(at)); hair.setAttribute("visibility", "visible"); };
    const text = () => `${name(at, "long")}\n${counts[at].toLocaleString("en-US")} dispute complaints\nUsual range ${lo} to ${hi}`;
    s.addEventListener("pointermove", (e) => { const b = s.getBoundingClientRect(); at = Math.max(0, Math.min(35, Math.round((((e.clientX - b.left) / b.width) * W - L) / ((W - L - R) / 35)))); mark(); });
    hint(s, text);
    s.addEventListener("focus", mark);
    s.addEventListener("keydown", (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!d) return; e.preventDefault(); at = Math.max(0, Math.min(35, at + d)); mark(); tip.textContent = text(); });
    for (const ev of ["pointerleave", "blur"]) s.addEventListener(ev, () => hair.setAttribute("visibility", "hidden"));
    node.replaceChildren(s);
    return {
      wait: () => { flagged.classList.add("off"); leap.classList.add("off"); },
      play: () => { flagged.classList.remove("off"); setTimeout(() => leap.classList.remove("off"), 450); },
      show: () => { flagged.classList.remove("off"); leap.classList.remove("off"); },
    };
  };

  // Reveals: a chart waits, plays once when a quarter of it has been in view for a moment, and then stays put.
  const moves = {}, seen = new Set();
  const bars = $("stakes");
  moves.stakes = { wait: () => bars.classList.add("wait"), play: () => { bars.classList.add("go"); bars.classList.remove("wait"); }, show: () => bars.classList.remove("wait") };
  // The ranked bars: everything is there from the start, then all but the rows the text is about step back.
  for (const id of ["peers", "size", "grew"]) moves[id] = { wait: () => {}, play: () => $(id).classList.add("lit"), show: () => $(id).classList.add("lit") };
  const settle = () => { for (const id of Object.keys(moves)) if (!seen.has(id)) { seen.add(id); moves[id].show(); } };
  const watch = () => {
    if (still.matches || !("IntersectionObserver" in window)) { settle(); return; }
    const timers = {};
    const io = new IntersectionObserver((hits) => hits.forEach((h) => {
      const id = h.target.id;
      clearTimeout(timers[id]);
      if (h.isIntersecting && !seen.has(id)) timers[id] = setTimeout(() => { if (seen.has(id)) return; seen.add(id); io.unobserve(h.target); moves[id].play(); }, 100);
    }), { threshold: 0.25 });
    for (const id of Object.keys(moves)) {
      if ($(id).getBoundingClientRect().bottom < 0) { seen.add(id); moves[id].show(); continue; } // already scrolled past
      moves[id].wait();
      io.observe($(id));
    }
  };
  still.addEventListener("change", () => { if (still.matches) settle(); });

  // The pinned chart: at set points the text swaps and the chart points to what it says. It works the same in both directions.
  const story = $("story"), pin = story.querySelector(".pin"), steps = [...story.querySelector(".steps").children];
  // Steps, not scrubbing: tying the chart to every pixel of scroll makes the reader do the animating.
  // Short screens and reduced motion get the plain version.
  const pace = () => {
    const on = !still.matches && innerHeight >= 620;
    story.classList.toggle("pinned", on);
    if (!on) return;
    story.style.setProperty("--pin", `${pin.offsetHeight}px`);
    const box = story.getBoundingClientRect(), room = box.height - pin.offsetHeight, gone = parseFloat(getComputedStyle(pin).top) - box.top;
    const now = box.top > innerHeight * 0.6 ? 0 : 1 + Math.max(0, Math.min(2, Math.floor((gone / room) * 3)));
    story.dataset.now = Math.max(1, now);
    steps.forEach((p, i) => p.classList.toggle("on", i === Math.max(1, now) - 1));
  };
  let queued = false;
  addEventListener("scroll", () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; pace(); }); } }, { passive: true });
  still.addEventListener("change", pace);
  addEventListener("resize", pace);
  addEventListener("beforeprint", () => { settle(); story.classList.remove("pinned"); document.querySelectorAll("details").forEach((d) => { d.open = true; }); });
  addEventListener("afterprint", pace);

  const draw = () => {
    const w = (id) => Math.max(300, $(id).clientWidth), Q = D.quarters;
    lines($("trend"), [{ key: "dispute", name: "Disputes", color: "#0b7a5c" }, { key: "all", name: "Overall", color: "#767676" }], 40, 10, (v) => `${Math.round(v)}%`, w("trend"),
      `Money back on disputes went from ${Math.round(Q[0].dispute)}% to ${Math.round(Q[11].dispute)}%. All complaints went from ${Math.round(Q[0].all)}% to ${Math.round(Q[11].all)}%.`, D.trend_years);
    lines($("words"), [{ key: "stock", name: "Disputes", color: "#141414" }, { key: "stock_other", name: "Other", color: "#767676" }], 60, 20, (v) => `${Math.round(v)}%`, w("words"),
      `Stock phrases went from ${Math.round(Q[0].stock)}% to ${Math.round(Q[11].stock)}% of dispute complaints, and from ${Math.round(Q[0].stock_other)}% to ${Math.round(Q[11].stock_other)}% of other card complaints.`);
    moves.field = field($("field"), w("field"));
    moves.monitor = monitor($("monitor"), w("monitor"));
  };
  let last = innerWidth;
  addEventListener("resize", () => { if (innerWidth !== last) { last = innerWidth; draw(); if (!still.matches) for (const id of ["field", "monitor"]) if (!seen.has(id)) moves[id].wait(); } });

  // Test size: two proportions, inflated because calls in one team resemble each other.
  const ICC = 0.01;
  // Intent: show why a test on call teams needs more calls than people expect. Method: the standard
  // two-rate sample size, times an allowance for calls in the same team resembling each other (a
  // typical assumed value, not measured here).
  const size = () => {
    const p = $("base").value / 100, d = $("drop").value / 100, m = +$("team").value, q = p - d;
    $("o-base").textContent = `${$("base").value}%`;
    $("o-drop").textContent = `${$("drop").value} ${+$("drop").value === 1 ? "point" : "points"}`;
    $("o-team").textContent = m.toLocaleString("en-US");
    if (q <= 0) { $("calc-out").textContent = "The drop can't be as large as the rate itself. Pick a smaller one."; return; }
    const alone = ((1.96 + 0.8416) ** 2 * (p * (1 - p) + q * (1 - q))) / d ** 2;
    const teams = Math.ceil((alone * (1 + (m - 1) * ICC)) / m);
    $("calc-out").replaceChildren("About ", el("b", { text: `${teams} teams in each group` }), `, or ${(teams * m).toLocaleString("en-US")} calls each. Without allowing for teams it would look like ${Math.ceil(alone).toLocaleString("en-US")}, and the test would be too small to trust.`);
  };
  for (const id of ["base", "drop", "team"]) $(id).addEventListener("input", size);
  $("calc").addEventListener("submit", (e) => e.preventDefault());

  round(0); draw(); size(); watch(); pace();
})();
