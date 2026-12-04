# Release notes

One file for each Skiff release, named for its version: `0.1.3.md`. It says
what the release brings, for the people who use Skiff. A person writes it and
it is reviewed in a pull request like any other change.

The same file is shown in two places:

- the **What's new** window the app opens before an update, and
- the top of the release's page on GitHub, above the list of every change,
  the downloads, and how to verify them (`scripts/release/notes.py` adds
  those).

A release cannot be tagged without its file: the release workflow stops at
its first job. A candidate (`0.2.0-rc.1`) uses `0.2.0.md` unless it has a
file of its own, so the notes for a release are written as its candidates go.

## Format

```markdown
## New
- **Volumes show their size**: a Size column, measured when the view opens.

## Better
- Long image names keep their last part when there isn't room.

## Fixed
- `skiff diff` on a container with no changes prints nothing and succeeds.
```

- The headings are `## New`, `## Better` and `## Fixed`, in that order; leave
  out the ones with nothing under them.
- Every other line starts with `- ` and is one change, in a sentence or two.
- `**bold**` and `` `code` `` are the only markup. No links, pictures, HTML
  or @mentions: the app shows none of them, and a mention on a release page
  notifies the person named.
- Say what changed for the person using Skiff, not how the code changed.
  Pull requests and commits are linked from the release page automatically.

`python3 scripts/release/notes.py check` validates every file here; it runs
on each pull request.

The notes under [`docs/releases`](../releases) are upstream Kiri's and
describe Kiri releases, not Skiff's.
