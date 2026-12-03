// Stop on a row says Stopping… until the container is down, and a second
// press doesn't ask again: a stop can take its ten-second grace period, and
// repeats queued behind it used to fail one after another with empty errors.
// An error with no words still says something.
const R = [];
const t = (name, fn) => { try { fn(); R.push("PASS " + name); } catch (e) { R.push("FAIL " + name + ": " + e.message); } };
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(m + ": got " + JSON.stringify(a) + " want " + JSON.stringify(b)); };
const row = (id) => document.querySelector(`tr[data-key="${id}"]`);
const stopBtn = (id) => row(id).querySelector('[data-c="stop"]');
const rolling = (id) => row(id).querySelector(".btn.rolling");
const stops = (id) => sent.filter((m) => m.type === "container" && m.action === "stop" && m.id === id).length;
const lists = (state) => skiff.on({ type: "lists", containers: [
  { Id: "a1", Names: ["/web"], Image: "nginx:alpine", State: state, Status: state === "running" ? "Up 2 hours" : "Exited (0)", Created: Date.now() / 1000 - 7200, Ports: [], Labels: {} },
  { Id: "a2", Names: ["/api"], Image: "node:22", State: "running", Status: "Up 1 hour", Created: Date.now() / 1000 - 3600, Ports: [], Labels: {} }], images: [], volumes: [], networks: [] });

lists("running");
stopBtn("a1").click();
t("Stop sends one stop", () => eq(stops("a1"), 1, "stops"));
t("the row says Stopping… and has no Stop to press", () => eq([!!stopBtn("a1"), rolling("a1")?.title, rolling("a1")?.disabled], [false, "Stopping…", true], "row"));
t("another row keeps its Stop", () => eq(!!stopBtn("a2"), true, "api"));
containerAction("stop", "a1");
t("a second stop isn't sent", () => eq(stops("a1"), 1, "stops"));
lists("running");
t("a refresh while it stops keeps Stopping…", () => eq(rolling("a1")?.title, "Stopping…", "row"));
lists("exited");
t("once it's down the row offers Start", () => eq([!!rolling("a1"), !!row("a1").querySelector('[data-c="start"]'), ui.stopping.size], [false, true, 0], "row"));

// A failed stop is told by its container's ID (stopfailed), on every system:
// only that row gets Stop back, and an error toast alone changes nothing.
lists("running");
stopBtn("a1").click(); stopBtn("a2").click();
skiff.on({ type: "notice", kind: "error", text: "cannot stop web", op: "stop-1a2b" });
t("an error toast alone leaves both stopping", () => eq(ui.stopping.size, 2, "pending"));
skiff.on({ type: "stopfailed", id: "a1" });
t("a stop that failed gives that row Stop back, and the other waits on", () => eq([!!stopBtn("a1"), !!stopBtn("a2"), rolling("a2")?.title], [true, false, "Stopping…"], "rows"));

// Stops asked for together wait their turn: when one ends, the rest get their
// whole wait again, so a queued stop isn't given up on before it has begun.
{
  const real = [setTimeout, clearTimeout]; let n = 0; const armed = new Map();
  window.setTimeout = (f, ms) => { armed.set(++n, ms); return n; }; window.clearTimeout = (id) => armed.delete(id);
  skiff.on({ type: "stopfailed", id: "a2" }); stopBtn("a1").click(); stopBtn("a2").click();
  const first = ui.stopping.get("a2");
  skiff.on({ type: "lists", containers: [
    { Id: "a1", Names: ["/web"], Image: "nginx:alpine", State: "exited", Status: "Exited (0)", Created: 1, Ports: [], Labels: {} },
    { Id: "a2", Names: ["/api"], Image: "node:22", State: "running", Status: "Up 1 hour", Created: 1, Ports: [], Labels: {} }], images: [], volumes: [], networks: [] });
  t("when one stop ends, a queued one's wait starts over", () => eq([ui.stopping.has("a1"), ui.stopping.has("a2"), ui.stopping.get("a2") !== first, armed.get(ui.stopping.get("a2"))], [false, true, true, 30000], "wait"));
  [window.setTimeout, window.clearTimeout] = real;
  skiff.on({ type: "stopfailed", id: "a2" });
}

// Asked from another page (the container's own, Images): no row is drawn, and
// the stop is still over once the lists say so.
lists("running");
const before = stops("a1");
ui.view = "images";
containerAction("stop", "a1");
lists("exited");
lists("running");
containerAction("stop", "a1");
ui.view = "containers"; render();
t("stopped from another page, started and stopped again: both are sent", () => eq(stops("a1") - before, 2, "stops"));
lists("exited");

document.querySelectorAll(".toast").forEach((x) => x.remove());
skiff.on({ type: "notice", kind: "error", text: "" });
t("an error without words still says something", () => eq(document.querySelector(".toast.error .txt").textContent, "Something went wrong", "toast"));
report(R);
