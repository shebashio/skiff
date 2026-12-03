// lang: ar
// Images in a right-to-left window: a repository is still read left to
// right, registry and path before the image's own name, and sits at the
// start of its cell (the right).
const R = [];
const t = (name, fn) => { try { fn(); R.push("PASS " + name); } catch (e) { R.push("FAIL " + name + ": " + e.message); } };
skiff.on({ type: "lists", containers: [], images: [{ Id: "sha256:a", RepoTags: ["harbor.example.com/team/rustfs:1"], Size: 1, Created: 1 }], volumes: [], networks: [] });
document.body.style.width = "1100px";
show("images");
const repo = document.querySelector("#content .repo");
const box = (e) => e.getBoundingClientRect();
t("the path comes before the name", () => {
  if (box(repo.querySelector(".pre")).right > box(repo.querySelector(".last")).left + 0.5) throw new Error("the name is before its path");
});
t("the repository starts at the right of its cell", () => {
  const gap = box(repo).right - box(repo.querySelector(".last")).right;
  if (gap > 1) throw new Error(`${gap}px from the cell's start`);
});
report(R);
