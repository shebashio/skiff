// Volumes: who uses each volume, and its size once the app has measured it
// (asked for when the view opens and when the volumes change). Images: a
// badge on an image for another CPU than this computer's.
const R = [];
const t = (name, fn) => { try { fn(); R.push("PASS " + name); } catch (e) { R.push("FAIL " + name + ": " + e.message); } };
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(m + ": got " + JSON.stringify(a) + " want " + JSON.stringify(b)); };
const V = (name, users) => ({ Name: name, Driver: "local", CreatedAt: "2026-12-01T00:00:00Z", UsedBy: users });
const IMG = (id, tag, arch, emulated) => ({ Id: id, RepoTags: [tag], Size: 5e7, Created: 1, Architecture: arch, Emulated: emulated });
const lists = (volumes) => skiff.on({ type: "lists", containers: [], networks: [], volumes,
  images: [IMG("sha256:a", "skiff-test/native:1", "arm64", false), IMG("sha256:b", "skiff-test/intel:1", "amd64", true), { Id: "sha256:c", RepoTags: ["skiff-test/old:1"], Size: 1, Created: 1 }] });
lists([V("pgdata", ["db"]), V("cache", ["web", "api", "worker"]), V("spare", [])]);
const asked = () => sent.filter((m) => m.cmd === "volsizes").length;
const head = () => [...document.querySelectorAll("#content thead th:not(.ck)")].map((th) => th.textContent.trim());
const cells = (k) => [...document.querySelector(`#content tr[data-key="${k}"]`).querySelectorAll("td:not(.ck)")].map((td) => td.textContent.trim());
show("volumes");
t("opening Volumes asks for the sizes once", () => {
  eq(asked(), 1, "asked");
  lists([V("pgdata", ["db"]), V("cache", ["web", "api", "worker"]), V("spare", [])]);
  eq(asked(), 1, "the same volumes are not measured again");
});
t("there is no Size column before the sizes arrive", () => eq(head(), ["Name", "Used by", "Driver", "Created", "Actions"], "head"));
t("Used by names the containers, and says when there are none", () => {
  eq(cells("pgdata")[1], "db", "one");
  eq(cells("cache")[1], "web, api +1 more", "the first two and how many more");
  eq(document.querySelector('#content tr[data-key="cache"] td.clip').title, "web, api, worker", "all of them in the tooltip");
  eq(cells("spare")[1], "not in use", "none");
});
t("an engine that does not say who uses a volume leaves the cell blank", () => {
  lists([V("pgdata", ["db"]), V("cache", ["web", "api", "worker"]), V("spare", []), { Name: "older", Driver: "local" }]);
  eq(cells("older")[1], "", "blank");
  lists([V("pgdata", ["db"]), V("cache", ["web", "api", "worker"]), V("spare", [])]);
});
t("an answer with nothing measured adds no column", () => {
  skiff.on({ type: "volsizes", sizes: {} });
  eq(head(), ["Name", "Used by", "Driver", "Created", "Actions"], "head");
});
skiff.on({ type: "volsizes", sizes: { pgdata: 52428800, cache: 0 } });
t("sizes fill a Size column; a volume not measured stays blank", () => {
  eq(head(), ["Name", "Used by", "Size", "Driver", "Created", "Actions"], "head");
  eq(cells("pgdata")[2], size(52428800), "measured");
  eq(cells("cache")[2], size(0), "empty volume");
  eq(cells("spare")[2], "", "not in the answer");
});
t("a new volume is measured; coming back to the view measures again", () => {
  const before = asked();
  lists([V("pgdata", ["db"]), V("fresh", [])]);
  eq(asked(), before + 1, "the volumes changed");
  show("images"); show("volumes");
  eq(asked(), before + 2, "the view opened again");
});
show("images");
const arch = (k) => document.querySelector(`#content tr[data-key="${k}"] .tag.arch`);
t("an image for another CPU says which; a native one, or one the engine said nothing about, does not", () => {
  eq(arch("skiff-test/intel:1")?.textContent, "amd64", "badge");
  eq(arch("skiff-test/intel:1").title, "linux/amd64", "tooltip");
  eq(arch("skiff-test/native:1"), null, "native");
  eq(arch("skiff-test/old:1"), null, "no field");
});
t("an image's page shows its platform", () => {
  openImage("skiff-test/intel:1");
  eq(document.querySelector("#content .dhead .who").textContent.includes("linux/amd64"), true, "platform");
});
report(R);
