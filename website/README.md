# runskiff.com

Skiff’s product site, deployed as Cloudflare Workers Static Assets in SHE BASH LLC’s account. The source lives alongside the runtime so claims, docs, and downloads can evolve together.

## Development

```sh
cd website
npm ci
npm run check
npm run dev
```

Open http://127.0.0.1:8788. There is no frontend build step or framework runtime: HTML, CSS, and two small JavaScript modules are served directly. Fonts and artwork are local. The product window and domain form are labeled illustrations, not connections to a running engine or Cloudflare account.

`npm run check` verifies local assets, anchors and ARIA references, social image dimensions, domain validation, and trusted release artifact selection. It does not replace browser testing. Check the product tabs, domain validation, command copy, platform selectors, mobile menu, FAQ, and privacy dialog when making changes. Test widths of 320, 390, 600, 768, and 1280 pixels and keyboard-only navigation.

## Deployment

Merging to `main` deploys the site. When a merge touches `website/**`, the `Website` workflow validates the site and then its `deploy` job publishes the current tip of `main`. Deploys run one at a time and each checks out the latest `main`, so an older or re-run workflow run cannot put an older site back. Pull requests and other branches are validated only; they never deploy and never receive the Cloudflare token. To redeploy without a change, run the `Website` workflow manually on `main`.

The deploy job uses the `website` GitHub environment, which holds one secret, `CLOUDFLARE_API_TOKEN`. Keep the environment restricted to the `main` branch. Create the token from Cloudflare’s “Edit Cloudflare Workers” template, limited to the SHE BASH LLC account and the `runskiff.com` zone, and rotate it there. `wrangler.jsonc` pins the account, Worker name, and custom domain, so the token is the only credential the job needs. Cloudflare manages DNS and TLS for the Worker custom domain. No Cloudflare credentials are stored in this repository or passed to browser code.

Each deployment’s message is the commit it was built from. Use Cloudflare’s deployment history to roll back to a known version if needed, then revert the change on `main` so the next merge does not redeploy it.

Do not deploy feature branches to production by hand. For a local check before opening a pull request:

```sh
npm run check
npm run deploy:check
```

## Downloads and privacy

The download section checks the public GitHub releases API when the section approaches the viewport: one request for the latest final release and, only while none exists, a second for the most recent releases. It offers the newest published `vX.Y.Z` release; until one exists, it offers the newest published `vX.Y.Z-rc.N` prerelease, labeled as a release candidate. Drafts are never offered. In either case it only accepts an uploaded asset with an exact filename and GitHub URL in `shebashio/skiff`. It never constructs a download link for an asset that does not exist. Expected names follow `scripts/release/artifacts.py` in the release pipeline: DMG for macOS, MSI for Windows, and DEB for Linux (RPM remains available through release notes).

When the API is unavailable or a matching installer is absent, the page links to the checked-in `native-builds.yml` workflow, filtered to pushes on `main`, plus source instructions and all releases. The filter keeps pull-request and feature-branch artifacts out of the download path. The native workflow publishes Linux and Windows previews; macOS can be built from source until its release is available. GitHub Actions artifacts require login. Validation checks that the static and dynamic preview links agree, retain the trusted-run filter, and reference an existing workflow. Keep release status and signing claims consistent with the release workflow.

There are no analytics scripts, cookies, forms that send user input, or remote fonts. Only the optional public GitHub release lookup makes a third-party request. The privacy dialog explains normal host and GitHub connection metadata. `_headers` restricts scripts, styles, fonts, images, and connections with a Content Security Policy.

## Copy and attribution

Keep product claims grounded in the code and documentation. Do not publish unmeasured performance comparisons or infer private monetization plans. The “Why we forked Kiri” section compares documented sharing behavior: accounts, domains, plan limits, and relay dependencies. Recheck its dated claims and source links when updating it. The fork history links to both the initial rejection and the maintainer’s later reconsideration; do not present the rejection as their only response. `UPSTREAM.md` keeps the full context and code provenance. Retain the repository’s Apache-2.0 attribution.

Skiff artwork comes from `brand/`. Manrope and IBM Plex Mono font licenses are included under `public/assets/`. The 1200 × 630 social image source is `scripts/social.svg`; regenerate it with `rsvg-convert scripts/social.svg -o public/assets/social.png`.
