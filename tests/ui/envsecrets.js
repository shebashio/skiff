// Secrets in a container's environment are not written into the page: the
// window is shared on calls. A value whose name (or shape) reads as a secret
// shows dots and an eye; the eye shows it and hides it again. In the editor a
// secret's field is dots until it is the one being edited.
skiff.on({ type: "status", version: "0.1.4", dev: true, app: "Skiff Dev", ours: "skiff-dev", context: "skiff-dev" });
const R = [];
const t = (name, fn) => { try { fn(); R.push("PASS " + name); } catch (e) { R.push("FAIL " + name + ": " + e.message); } };
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(m + ": got " + JSON.stringify(a) + " want " + JSON.stringify(b)); };
const KEY = "sk-test-0123456789abcdef", URL_ = "postgres://app:hunter2@db:5432/app";
show("containers"); openDetail("a1");
ui.detail.info = { Id: "a1aaaaaaaaaaaa", Name: "/web", Created: new Date().toISOString(), State: { Running: true, StartedAt: new Date().toISOString() },
  Config: { Image: "web:latest", Env: ["PORT=4567", `OPENAI_API_KEY=${KEY}`, "DB_PASSWORD=", `DATABASE_URL=${URL_}`, "KEYBOARD=us", "SITE_URL=https://example.test/a@b", "db_password=lower-case-secret", "github_token=ghx"], Labels: {} },
  HostConfig: {}, NetworkSettings: { Networks: {} }, Mounts: [] };
render();
const lines = () => [...document.querySelectorAll(".envs > .mono")];
const line = (k) => lines().find((l) => l.textContent.startsWith(k + "="));
const page = () => document.getElementById("content").innerHTML;
t("every variable is listed", () => eq(lines().length, 8, "lines"));
t("a secret's value is not in the page", () => eq([page().includes(KEY), page().includes("hunter2")], [false, false], "page"));
t("it shows its name, dots and an eye", () => eq([line("OPENAI_API_KEY").querySelector(".envval").textContent, line("OPENAI_API_KEY").querySelector("[data-enveye]").getAttribute("aria-label")], ["••••••••", "Show"], "secret"));
t("a URL with a password in it is one too", () => eq(!!line("DATABASE_URL").querySelector("[data-enveye]"), true, "url"));
t("ordinary values, an empty secret and a plain URL read as before", () => eq(["PORT", "DB_PASSWORD", "KEYBOARD", "SITE_URL"].map((k) => [line(k).textContent, !!line(k).querySelector("[data-enveye]")]),
  [["PORT=4567", false], ["DB_PASSWORD=", false], ["KEYBOARD=us", false], ["SITE_URL=https://example.test/a@b", false]], "plain"));
t("a lower-case name is a secret as its upper-case one is", () => eq([!!line("db_password").querySelector("[data-enveye]"), !!line("github_token").querySelector("[data-enveye]"), page().includes("lower-case-secret")], [true, true, false], "lower"));
t("the eye shows the value", () => {
  line("OPENAI_API_KEY").querySelector("[data-enveye]").click();
  const l = line("OPENAI_API_KEY");
  eq([l.querySelector(".envval").textContent, l.querySelector("[data-enveye]").getAttribute("aria-label"), l.querySelector("[data-enveye]").getAttribute("aria-pressed"), page().includes("hunter2")], [KEY, "Hide", "true", false], "shown");
});
t("it stays shown when the page is drawn again", () => { render(); eq(line("OPENAI_API_KEY").querySelector(".envval").textContent, KEY, "redrawn"); });
t("and hides it again", () => {
  line("OPENAI_API_KEY").querySelector("[data-enveye]").click();
  eq([line("OPENAI_API_KEY").querySelector(".envval").textContent, page().includes(KEY)], ["••••••••", false], "hidden");
});
t("leaving the page hides what was shown: opening it again starts from dots", () => {
  const info = ui.detail.info;
  line("OPENAI_API_KEY").querySelector("[data-enveye]").click();
  eq(page().includes(KEY), true, "shown");
  show("containers"); openDetail("a1"); ui.detail.info = info; render();
  eq([line("OPENAI_API_KEY").querySelector(".envval").textContent, page().includes(KEY)], ["••••••••", false], "reopened");
});
t("in the editor a secret's field is dots, an ordinary one is text", () => {
  document.querySelector("[data-envedit]").click();
  const v = (i) => document.querySelector(`[data-envi="${i}"] .v`);
  eq([v(0).type, v(1).type, v(1).value, v(3).type], ["text", "password", KEY, "password"], "editor");
});
t("the field being edited shows its value, and hides it after", () => {
  const v = () => document.querySelector('[data-envi="1"] .v');
  v().focus();
  eq(v().type, "text", "focused");
  render();
  eq([v().type, document.activeElement === v()], ["text", true], "redrawn while editing");
  v().blur();
  eq(v().type, "password", "left");
});
report(R);
