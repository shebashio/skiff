// Diagnostics: a report can only be sent where there is a relay to take it.
// Without one the window offers the file and nothing to send; with one (or on
// Windows, whose app does not say) everything is there.
const R = [];
const t = (name, fn) => { try { fn(); R.push("PASS " + name); } catch (e) { R.push("FAIL " + name + ": " + e.message); } };
const has = (sel) => !!document.querySelector(`#content ${sel}`);
const crash = { name: "ui-1.txt", part: "ui", time: "2026-12-01T00:00:00Z", message: "boom", sent: false };
show("settings");
const tab = [...document.querySelectorAll("[data-stab]")].map((b) => b.dataset.stab).find((id) => /diag/.test(id));
document.querySelector(`[data-stab="${tab}"]`).click();
const offers = () => [has('[data-dgreport="save"]'), has('[data-dgreport="send"]'), has("[data-dgauto]"), has("[data-crashsend]")];
t("with a relay: the file, sending, automatic crash reports and each crash's Send", () => {
  skiff.on({ type: "diagcrashes", crashes: [crash], relay: true });
  if (offers().join() !== "true,true,true,true") throw new Error(offers().join());
});
t("an app that does not say keeps them all", () => {
  dg.noRelay = undefined;
  skiff.on({ type: "diagcrashes", crashes: [crash] });
  if (offers().join() !== "true,true,true,true") throw new Error(offers().join());
});
t("without a relay: the file only, and the crash still listed", () => {
  skiff.on({ type: "diagcrashes", crashes: [crash], relay: false });
  if (offers().join() !== "true,false,false,false") throw new Error(offers().join());
  if (!has('[data-crashrow="ui-1.txt"]')) throw new Error("the crash is gone");
});
t("an error's Details offers Send report only where there is a relay", () => {
  detailsDialog("Start failed: no such image", "op1");
  const sendBtn = () => !!document.querySelector('#dt [data-dt="send"]');
  skiff.on({ type: "diaglogs", part: "", op: "op1", lines: [], relay: false });
  if (sendBtn()) throw new Error("Send report without a relay");
  if (!document.querySelector('#dt [data-dt="copy"]')) throw new Error("Copy is gone");
  skiff.on({ type: "diaglogs", part: "", op: "op1", lines: [], relay: true });
  if (!sendBtn()) throw new Error("no Send report with a relay");
  document.querySelector('#dt [data-dt="close"]').click();
});
report(R);
