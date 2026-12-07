//! Updates: the newest release, downloaded, checked and installed.
//!
//! The release feed is one small JSON file, `{"version", "url", "sha256"}`
//! (and optionally `notes`, Markdown for the window's What's new, and
//! `notes_url`, a github.com/shebashio/skiff page on it). Where it is read
//! from (`Feed`): `SKIFF_UPDATE_URL` when set, for a release channel of your
//! own or a test feed; else, in a signed release for the Mac, the repository
//! the release was built with (`SKIFF_UPDATE_REPO`, which the release
//! workflow sets on version tags). A release reads that repository's latest
//! release; a pre-release reads its newest published release, pre-releases
//! included. A build from source has neither, and never asks anyone. The
//! download is checked against the SHA-256, the installed app's own signing
//! identity, notarization and the version the feed promised before it is
//! staged beside the app in `.skiff-update/`. Installing swaps the staged app
//! in (checking it again first) and keeps the old one until the new one is
//! in place.
//!
//! The window (ui) downloads in the background, then installs on Restart
//! now, or when it quits after Later (or at its next launch, if that quit
//! never happened). `skiff update` does it all at once; `--check` only
//! reports.

use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};

use sha2::{Digest, Sha256};

/// Each Mac reads its own feed, so a release for one never reaches the other
/// (and check() refuses an app without code for this CPU anyway).
/// Intel Macs get the Intel app (`cargo xtask release --arch x86_64`).
/// Linux reads only the version: its skiff is a .deb or .rpm installed from
/// github.com/shebashio/skiff, so nothing is downloaded from the feed.
/// The biggest download accepted (the app is about 60 MB packed).
const MAX_DOWNLOAD: u64 = 2 << 30;

#[derive(serde::Deserialize, serde::Serialize, Clone, Debug)]
pub struct Release {
    pub version: String,
    pub url: String,
    pub sha256: String,
    #[serde(default)]
    pub notes: String,
    #[serde(default)]
    pub notes_url: String,
}

/// `1.2.10` > `1.2.9`; a missing part counts as 0. A pre-release comes
/// before its release, as semver orders them: `0.1.0` > `0.1.0-rc.2` >
/// `0.1.0-rc.1`, so a release candidate is offered its release.
pub fn newer(candidate: &str, current: &str) -> bool {
    use std::cmp::Ordering::{Equal, Greater, Less};
    // The numbers, and what follows the first `-` (build metadata after `+` says nothing about order).
    fn split(v: &str) -> (Vec<u64>, Option<&str>) {
        let v = v.trim().trim_start_matches('v');
        let v = v.split('+').next().unwrap_or(v);
        let (core, pre) = match v.split_once('-') {
            Some((core, pre)) => (core, Some(pre)),
            None => (v, None),
        };
        (core.split('.').map(|p| p.parse().unwrap_or(0)).collect(), pre)
    }
    // Pre-release names part by part: numbers by value and before words, words as text, fewer parts first.
    fn pre_order(a: &str, b: &str) -> std::cmp::Ordering {
        let (mut x, mut y) = (a.split('.'), b.split('.'));
        loop {
            let order = match (x.next(), y.next()) {
                (None, None) => return Equal,
                (None, Some(_)) => return Less,
                (Some(_), None) => return Greater,
                (Some(p), Some(q)) => match (p.parse::<u64>(), q.parse::<u64>()) {
                    (Ok(m), Ok(n)) => m.cmp(&n),
                    (Ok(_), Err(_)) => Less,
                    (Err(_), Ok(_)) => Greater,
                    (Err(_), Err(_)) => p.cmp(q),
                },
            };
            if order != Equal {
                return order;
            }
        }
    }
    let ((a, pa), (b, pb)) = (split(candidate), split(current));
    for i in 0..a.len().max(b.len()) {
        let (x, y) = (a.get(i).copied().unwrap_or(0), b.get(i).copied().unwrap_or(0));
        if x != y {
            return x > y;
        }
    }
    match (pa, pb) {
        (None, Some(_)) => true,
        (Some(p), Some(q)) => pre_order(p, q) == Greater,
        _ => false,
    }
}

/// The repository a release was built to update from, as `owner/name` on
/// github.com. Only the release workflow sets it, and only on version tags,
/// so a build from source (and CI's unsigned test builds) has none.
const BUILT_REPO: Option<&str> = option_env!("SKIFF_UPDATE_REPO");

/// Each Mac's own feed file, named as the release names its downloads.
const FEED_ARCH: &str = if cfg!(target_arch = "aarch64") { "arm64" } else { "x86_64" };

/// Where a build looks for the newest release.
#[derive(Debug, PartialEq, Eq)]
enum Feed {
    /// `SKIFF_UPDATE_URL`: the feed file's whole address.
    Url(String),
    /// A release: the feed file of the repository's latest release, which
    /// GitHub keeps at one address and which never names a pre-release.
    Latest(String),
    /// A pre-release (0.1.0-rc.2): the repository's published releases,
    /// pre-releases included, so a release candidate is offered the next
    /// candidate as well as the release. The newest one's feed file is read.
    Published { list: String, downloads: String },
}

/// `SKIFF_UPDATE_URL` when set, else the feed for the repository this build
/// was made with: by `version`, a release's or a pre-release's.
fn pick_feed(env: Option<&str>, repo: Option<&str>, version: &str, arch: &str) -> Option<Feed> {
    let set = |v: Option<&str>| v.map(str::trim).filter(|v| !v.is_empty()).map(str::to_owned);
    if let Some(url) = set(env) {
        return Some(Feed::Url(url));
    }
    // owner/name, and nothing that could make another address of it.
    let repo = set(repo).filter(|r| {
        let ok = |p: &str| !p.is_empty() && !p.starts_with('.') && p.bytes().all(|b| b.is_ascii_alphanumeric() || b"-._".contains(&b));
        matches!(r.split('/').collect::<Vec<_>>().as_slice(), [owner, name] if ok(owner) && ok(name))
    })?;
    let releases = format!("https://github.com/{repo}/releases");
    Some(if version.contains('-') {
        Feed::Published { list: format!("https://api.github.com/repos/{repo}/releases?per_page=8"), downloads: format!("{releases}/download") }
    } else {
        Feed::Latest(format!("{releases}/latest/download/latest-mac-{arch}.json"))
    })
}

fn feed() -> Option<Feed> {
    // The built-in feed is for the Mac's signed app: check() pins the download
    // to the installed app's signing identity. Nothing else reads it.
    let repo = if cfg!(target_os = "macos") { BUILT_REPO } else { None };
    pick_feed(std::env::var("SKIFF_UPDATE_URL").ok().as_deref(), repo, env!("CARGO_PKG_VERSION"), FEED_ARCH)
}

/// The address this build asks for the newest release, if it has one.
pub fn feed_url() -> Option<String> {
    feed().map(|f| match f {
        Feed::Url(url) | Feed::Latest(url) => url,
        Feed::Published { list, .. } => list,
    })
}

/// A release's tag as the release workflow accepts them (scripts/release/
/// artifacts.py, `version_of`): `v0.1.0`, `v0.1.0-rc.3`, `v0.2.0-beta.1`.
/// The tag becomes part of an address, so nothing else passes.
fn release_tag(tag: &str) -> bool {
    let Some(v) = tag.strip_prefix('v') else { return false };
    let (core, pre) = v.split_once('-').map_or((v, None), |(c, p)| (c, Some(p)));
    let number = |p: &str| !p.is_empty() && p.len() <= 9 && p.bytes().all(|b| b.is_ascii_digit());
    let word = |p: &str| !p.is_empty() && p.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-');
    core.split('.').count() == 3 && core.split('.').all(number) && pre.is_none_or(|p| p.len() <= 64 && p.split('.').all(word))
}

/// Of GitHub's list of releases, the tag of the newest published one that is
/// newer than `current`: drafts and tags the workflow didn't make don't count.
fn newest_tag(releases: &serde_json::Value, current: &str) -> Option<String> {
    let mut best: Option<&str> = None;
    for r in releases.as_array()? {
        let Some(tag) = r["tag_name"].as_str().filter(|t| release_tag(t)) else { continue };
        if r["draft"] != false || !newer(tag, best.unwrap_or(current)) {
            continue;
        }
        best = Some(tag);
    }
    best.map(str::to_owned)
}

fn agent() -> ureq::Agent {
    ureq::Agent::config_builder()
        .timeout_connect(Some(std::time::Duration::from_secs(10)))
        .user_agent(concat!("skiff/", env!("CARGO_PKG_VERSION")))
        .build()
        .into()
}

/// "Nothing newer": the release this build already is.
fn this_release() -> Release {
    Release { version: env!("CARGO_PKG_VERSION").to_owned(), url: String::new(), sha256: String::new(), notes: String::new(), notes_url: String::new() }
}

/// A feed file is a few hundred bytes. GitHub's list of releases is about
/// 55 KB a release (it names every download), and eight are asked for.
fn get(url: &str) -> Result<Vec<u8>, ureq::Error> {
    agent().get(url).header("Accept", "application/json").call()?.body_mut().with_config().limit(4 << 20).read_to_vec()
}

fn read_feed(url: &str, body: &[u8]) -> io::Result<Release> {
    serde_json::from_slice(body).map_err(|e| io::Error::new(io::ErrorKind::InvalidData, format!("{url}: {e}")))
}

pub fn latest() -> io::Result<Release> {
    let feed = feed().ok_or_else(|| io::Error::new(io::ErrorKind::Unsupported, "This Skiff build has no update feed. Build from source or configure SKIFF_UPDATE_URL for your own release channel."))?;
    let release = (|| -> io::Result<Release> {
        match feed {
            Feed::Url(url) => read_feed(&url, &get(&url).map_err(io::Error::other)?),
            Feed::Latest(url) => match get(&url) {
                // Pre-releases don't count as latest: until a release is
                // published there is no such file, which means nothing
                // newer, not that the check failed.
                Err(ureq::Error::StatusCode(404)) => Ok(this_release()),
                r => read_feed(&url, &r.map_err(io::Error::other)?),
            },
            Feed::Published { list, downloads } => {
                let body = get(&list).map_err(io::Error::other)?;
                let releases: serde_json::Value = serde_json::from_slice(&body).map_err(|e| io::Error::new(io::ErrorKind::InvalidData, format!("{list}: {e}")))?;
                let Some(tag) = newest_tag(&releases, env!("CARGO_PKG_VERSION")) else { return Ok(this_release()) };
                let url = format!("{downloads}/{tag}/latest-mac-{FEED_ARCH}.json");
                let release = read_feed(&url, &get(&url).map_err(io::Error::other)?)?;
                // The feed file is that release's own, or it is not believed.
                if release.version != tag.trim_start_matches('v') {
                    return Err(io::Error::new(io::ErrorKind::InvalidData, format!("{url} is for Skiff {}, not {tag}", release.version)));
                }
                Ok(release)
            }
        }
    })();
    match &release {
        Ok(r) => crate::diag::info!("update check", latest = r.version, current = env!("CARGO_PKG_VERSION")),
        Err(e) => crate::diag::warn!("update check failed", error = e),
    }
    release
}

/// The running Skiff.app.
pub fn app() -> io::Result<PathBuf> {
    let exe = std::env::current_exe()?.canonicalize()?;
    let app = exe.ancestors().find(|p| p.extension().is_some_and(|e| e == "app")).map(Path::to_path_buf);
    app.ok_or_else(|| io::Error::other("Skiff updates replace Skiff.app; this binary is not running from one"))
}

/// `.skiff-update/` beside the app: on the same volume, so installing is a
/// rename.
fn stage_dir(app: &Path) -> io::Result<PathBuf> {
    Ok(app.parent().ok_or_else(|| io::Error::other("Skiff.app has no parent directory"))?.join(".skiff-update"))
}

/// Downloads `release`, checks it and stages it for `install_staged`.
/// `progress` gets the bytes so far and the total when the server says;
/// setting `cancel` stops the download.
pub fn download(release: &Release, progress: &mut dyn FnMut(u64, Option<u64>), cancel: &AtomicBool) -> io::Result<()> {
    let app = app()?;
    if !newer(&release.version, env!("CARGO_PKG_VERSION")) {
        return Err(io::Error::other(format!("Skiff {} is not newer than this {}", release.version, env!("CARGO_PKG_VERSION"))));
    }
    let dir = stage_dir(&app)?;
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir)?;
    crate::diag::info!("update download started", version = release.version);
    let result = fetch_and_check(release, &app, &dir, progress, cancel);
    match &result {
        Ok(()) => crate::diag::info!("update downloaded and checked", version = release.version),
        Err(e) if e.kind() == io::ErrorKind::Interrupted => crate::diag::info!("update download cancelled", version = release.version),
        Err(e) => crate::diag::warn!("update download failed", version = release.version, error = e),
    }
    if result.is_err() {
        let _ = std::fs::remove_dir_all(&dir);
    }
    result
}

fn fetch_and_check(release: &Release, app: &Path, dir: &Path, progress: &mut dyn FnMut(u64, Option<u64>), cancel: &AtomicBool) -> io::Result<()> {
    // Download, hashing as it streams to disk.
    let tgz = dir.join("Skiff.tar.gz");
    let mut resp = agent().get(&release.url).call().map_err(io::Error::other)?;
    let total = resp.headers().get("content-length").and_then(|v| v.to_str().ok()?.parse::<u64>().ok());
    let mut body = resp.body_mut().with_config().limit(MAX_DOWNLOAD).reader();
    let mut out = std::fs::File::create(&tgz)?;
    let mut hash = Sha256::new();
    let mut buf = vec![0u8; 256 * 1024];
    let mut got = 0u64;
    loop {
        if cancel.load(Ordering::Relaxed) {
            return Err(io::Error::new(io::ErrorKind::Interrupted, "cancelled"));
        }
        let n = body.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
        out.write_all(&buf[..n])?;
        got += n as u64;
        progress(got, total);
    }
    out.sync_all()?;
    let sum: String = hash.finalize().iter().map(|b| format!("{b:02x}")).collect();
    if !sum.eq_ignore_ascii_case(release.sha256.trim()) {
        return Err(io::Error::new(io::ErrorKind::InvalidData, format!("download does not match its SHA-256 (got {sum})")));
    }
    let unpacked = dir.join("unpacked");
    std::fs::create_dir_all(&unpacked)?;
    // A sparse-aware tar: the VM's disk template inside is mostly holes.
    if !Command::new("/usr/bin/tar").args(["-xzf"]).arg(&tgz).arg("-C").arg(&unpacked).status()?.success() {
        return Err(io::Error::other("could not unpack the update"));
    }
    let _ = std::fs::remove_file(&tgz);
    let new_app = unpacked.join("Skiff.app");
    check(&new_app, app, &release.version)?;
    std::fs::rename(&new_app, dir.join("Skiff.app"))?;
    let _ = std::fs::remove_dir_all(&unpacked);
    std::fs::write(dir.join("version"), &release.version)?;
    Ok(())
}

/// The staged update's version, when there is one newer than this build.
pub fn staged() -> Option<String> {
    let dir = stage_dir(&app().ok()?).ok()?;
    let version = std::fs::read_to_string(dir.join("version")).ok()?.trim().to_owned();
    (dir.join("Skiff.app").is_dir() && newer(&version, env!("CARGO_PKG_VERSION"))).then_some(version)
}

/// Swaps the staged app in for the running one, checking it again first:
/// the folder sat on disk since the download. Returns its version.
pub fn install_staged() -> io::Result<String> {
    let app = app()?;
    let dir = stage_dir(&app)?;
    let Some(version) = staged() else {
        return Err(io::Error::other("no update is staged"));
    };
    let new_app = dir.join("Skiff.app");
    check(&new_app, &app, &version).inspect_err(|e| crate::diag::error!("staged update failed its checks", version = version, error = e))?;
    // The old app moves aside, the new one takes its place, and the old one
    // is only deleted once the new one is there.
    let old = dir.join("Skiff.old.app");
    let _ = std::fs::remove_dir_all(&old);
    std::fs::rename(&app, &old)?;
    if let Err(e) = std::fs::rename(&new_app, &app) {
        let _ = std::fs::rename(&old, &app);
        crate::diag::error!("update install failed; the old app is back", version = version, error = e);
        return Err(e);
    }
    let _ = std::fs::remove_dir_all(&dir);
    crate::diag::info!("update installed", version = version, from = env!("CARGO_PKG_VERSION"));
    Ok(version)
}

/// Restarts the engine on the app's current binary and waits until it
/// answers as `expect` (the version now installed), which it returns.
/// Running containers stop; those with a restart policy start again.
///
/// The running engine is stopped whoever started it: the LaunchAgent, the
/// window (ensure_daemon, when it got there first) or a terminal. Asking
/// launchd alone (`kickstart -k`) missed the last two: the job it restarted
/// found the old engine still on the socket and exited, and the old one kept
/// running while the window said it had restarted.
pub fn restart_engine(expect: &str) -> io::Result<String> {
    crate::diag::info!("restarting the engine", version = expect);
    stop_engine()?;
    start_engine()?;
    let found = wait_for_version(expect, std::time::Duration::from_secs(60));
    match found {
        Some(v) if v == expect => {
            crate::diag::info!("engine restarted", version = v);
            Ok(v)
        }
        Some(v) => Err(io::Error::other(format!("the engine came back on {v}, not {expect}"))),
        None => Err(io::Error::other(format!("the engine did not come back; see {}", log_path().display()))),
    }
}

/// Starts the engine if it is not running: through the LaunchAgent when it
/// starts this copy of Skiff, so launchd owns the one engine there is, else
/// as a child of its own session. Returns once it answers.
#[allow(unreachable_code)]
pub fn start_engine() -> io::Result<()> {
    #[cfg(feature = "app-store")]
    {
        crate::app_store::start_engine()?;
        for _ in 0..400 {
            if crate::client::alive() { return Ok(()); }
            std::thread::sleep(std::time::Duration::from_millis(50));
        }
        return Err(io::Error::other("Skiff engine did not start; check Diagnostics"));
    }
    if crate::client::alive() {
        return Ok(());
    }
    crate::diag::info!("starting the engine");
    if !crate::setup::start_agent().unwrap_or(false) {
        spawn_daemon()?;
    }
    for _ in 0..200 {
        if crate::client::alive() {
            return Ok(());
        }
        std::thread::sleep(std::time::Duration::from_millis(50));
    }
    Err(io::Error::other(format!("skiff daemon did not start; see {}", log_path().display())))
}

fn log_path() -> PathBuf {
    crate::client::socket().ok().and_then(|s| Some(s.parent()?.parent()?.join("daemon.log"))).unwrap_or_else(|| PathBuf::from("daemon.log"))
}

/// `skiff daemon` in its own session, so quitting the window does not take
/// it down; its output goes to daemon.log.
fn spawn_daemon() -> io::Result<()> {
    let log_file = log_path();
    if let Some(dir) = log_file.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let log = std::fs::OpenOptions::new().create(true).append(true).open(&log_file)?;
    let mut cmd = Command::new(std::env::current_exe()?);
    cmd.arg("daemon").stdin(std::process::Stdio::null()).stdout(log.try_clone()?).stderr(log);
    // SAFETY: setsid is async-signal-safe and runs in the child before exec.
    unsafe {
        std::os::unix::process::CommandExt::pre_exec(&mut cmd, || {
            libc::setsid();
            Ok(())
        });
    }
    cmd.spawn()?;
    Ok(())
}

/// Stops the engine on the socket, if one answers: SIGTERM (it powers the
/// VM off and removes the socket), then SIGKILL if it is still there after
/// 30 seconds.
#[allow(unreachable_code)]
fn stop_engine() -> io::Result<()> {
    #[cfg(feature = "app-store")]
    return crate::app_store::stop_engine();
    let Some(pid) = engine_pid() else { return Ok(()) };
    crate::diag::info!("stopping the engine", pid = pid);
    for (sig, wait) in [(libc::SIGTERM, 30_000u64), (libc::SIGKILL, 5_000)] {
        // SAFETY: kill on a pid we just read from the socket's peer.
        unsafe { libc::kill(pid, sig) };
        let began = std::time::Instant::now();
        while began.elapsed() < std::time::Duration::from_millis(wait) {
            // SAFETY: signal 0 only asks whether the process is there.
            if unsafe { libc::kill(pid, 0) } != 0 {
                return Ok(());
            }
            std::thread::sleep(std::time::Duration::from_millis(100));
        }
    }
    Err(io::Error::other(format!("the engine (process {pid}) did not stop")))
}

/// The process answering on the engine's socket (macOS's LOCAL_PEERPID):
/// the engine itself, however it was started.
fn engine_pid() -> Option<libc::pid_t> {
    use std::os::fd::AsRawFd;
    let conn = std::os::unix::net::UnixStream::connect(crate::client::socket().ok()?).ok()?;
    let mut pid: libc::pid_t = 0;
    let mut len = std::mem::size_of::<libc::pid_t>() as libc::socklen_t;
    // SAFETY: a valid socket, and a pid_t-sized buffer with its length.
    let r = unsafe { libc::getsockopt(conn.as_raw_fd(), libc::SOL_LOCAL, libc::LOCAL_PEERPID, (&mut pid as *mut libc::pid_t).cast(), &mut len) };
    (r == 0 && pid > 0).then_some(pid)
}

/// The engine's version once it answers as `expect`, or the last other
/// version it gave when `limit` runs out (None if it never answered).
pub fn wait_for_version(expect: &str, limit: std::time::Duration) -> Option<String> {
    let began = std::time::Instant::now();
    let mut last = None;
    while began.elapsed() < limit {
        if let Some(v) = crate::client::request("GET", "/version", None).ok().filter(|r| r.ok()).and_then(|r| crate::client::skiff_version(&r.json()).map(str::to_owned)) {
            if v == expect {
                return Some(v);
            }
            last = Some(v);
        }
        std::thread::sleep(std::time::Duration::from_millis(250));
    }
    last
}

/// Whether `new_app` is a genuine Skiff `promised`, newer than this build.
fn check(new_app: &Path, app: &Path, promised: &str) -> io::Result<()> {
    // A valid signature is not enough: `--verify` alone passes for any
    // self-consistent signature, including an attacker's own Developer ID or
    // an ad-hoc one. Pin the update to the SAME signing identity as the app
    // already installed (its designated requirement), so only a genuine Skiff
    // release is accepted, and require Gatekeeper/notarization acceptance.
    let dr = Command::new("/usr/bin/codesign").args(["-d", "-r", "-"]).arg(app).output()?;
    let requirement = String::from_utf8_lossy(&dr.stdout)
        .lines()
        .find_map(|l| l.strip_prefix("designated => ").map(str::to_owned))
        .filter(|r| !r.trim().is_empty());
    let Some(requirement) = requirement else {
        return Err(io::Error::other("cannot read the installed app's signing identity to check the update against"));
    };
    let mut verify = Command::new("/usr/bin/codesign");
    verify.args(["--verify", "--deep", "--strict"]).arg(format!("-R={requirement}"));
    if !verify.arg(new_app).status()?.success() {
        return Err(io::Error::other("the update is not signed by Skiff's own signing identity"));
    }
    if !Command::new("/usr/sbin/spctl").args(["-a", "-t", "exec"]).arg(new_app).status()?.success() {
        return Err(io::Error::other("the update is not notarized"));
    }
    // A replaced feed could point at an older, genuinely signed release and
    // its known bugs: the bundle must be the version the feed promised, and
    // that must be newer than this one. Read after the signature checks, so
    // only a verified file is parsed.
    // A feed for the other kind of Mac would install an app that does not
    // open here.
    let mut head = vec![0u8; 4096];
    let n = std::fs::File::open(new_app.join("Contents/MacOS/skiff"))?.read(&mut head)?;
    if !runs_here(&head[..n]) {
        return Err(io::Error::new(io::ErrorKind::InvalidData, format!("the update is not built for this Mac ({})", std::env::consts::ARCH)));
    }
    let plist = std::fs::read_to_string(new_app.join("Contents/Info.plist"))?;
    let Some(version) = bundle_version(&plist) else {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "the update's Info.plist has no CFBundleShortVersionString"));
    };
    let promised = promised.trim_start_matches('v');
    if version != promised {
        return Err(io::Error::new(io::ErrorKind::InvalidData, format!("the update is Skiff {version}, but the feed promised {promised}")));
    }
    if !newer(&version, env!("CARGO_PKG_VERSION")) {
        return Err(io::Error::new(io::ErrorKind::InvalidData, format!("the update is Skiff {version}, which is not newer than this {}", env!("CARGO_PKG_VERSION"))));
    }
    Ok(())
}

/// Whether a Mach-O executable (its first bytes) has code for this CPU:
/// a thin binary of this architecture, or a universal one with a slice of it.
fn runs_here(head: &[u8]) -> bool {
    const ARM64: u32 = 0x0100_000c;
    const X86_64: u32 = 0x0100_0007;
    let want = if cfg!(target_arch = "x86_64") { X86_64 } else { ARM64 };
    has_cpu(head, want)
}

fn has_cpu(head: &[u8], want: u32) -> bool {
    let word = |at: usize, be: bool| -> Option<u32> {
        let b: [u8; 4] = head.get(at..at + 4)?.try_into().ok()?;
        Some(if be { u32::from_be_bytes(b) } else { u32::from_le_bytes(b) })
    };
    match word(0, true) {
        // MH_MAGIC_64, little-endian on disk: cputype follows.
        Some(0xcffa_edfe) => word(4, false) == Some(want),
        // FAT_MAGIC / FAT_MAGIC_64: big-endian, nfat_arch, then fat_arch
        // entries (20 or 32 bytes) that start with the cputype.
        Some(magic @ (0xcafe_babe | 0xcafe_babf)) => {
            let step = if magic == 0xcafe_babe { 20 } else { 32 };
            let count = word(4, true).unwrap_or(0).min(64) as usize;
            (0..count).any(|i| word(8 + i * step, true) == Some(want))
        }
        _ => false,
    }
}

/// A feed's notes for a terminal. They are the Markdown the window's What's
/// new shows ("## New", "- **Sizes**: a `Size` column"): here the headings
/// stand alone, the lines are indented under them, and the marks are gone.
fn terminal_notes(notes: &str) -> String {
    let mut out = String::new();
    for line in notes.lines().map(str::trim).filter(|l| !l.is_empty()) {
        let plain: String = line.replace("**", "").replace('`', "").chars().filter(|c| !c.is_control()).collect();
        match plain.trim_start_matches('#') {
            heading if heading.len() < plain.len() => out.push_str(&format!("\n{}:\n", heading.trim())),
            item => out.push_str(&format!("  {}\n", item.trim())),
        }
    }
    out
}

pub fn run(args: &[String]) -> io::Result<()> {
    // `skiff update --feed`: where this build looks, without asking it. The
    // release workflow reads it to be sure a release was built with its feed.
    if args.iter().any(|a| a == "--feed") {
        println!("{}", feed_url().unwrap_or_else(|| "none".to_owned()));
        return Ok(());
    }
    crate::distribution::require_desktop("Self-updates; use TestFlight for updates")?;
    if crate::flavor::dev() {
        return Err(io::Error::other(format!("{} doesn't update itself: rebuild it with `cargo xtask app-dev`", crate::flavor::APP)));
    }
    let current = env!("CARGO_PKG_VERSION");
    let release = latest()?;
    if !newer(&release.version, current) {
        println!("Skiff {current} is up to date");
        return Ok(());
    }
    println!("Skiff {} is available (this is {current})", release.version);
    print!("{}", terminal_notes(&release.notes));
    if args.iter().any(|a| a == "--check") {
        return Ok(());
    }
    if cfg!(target_os = "linux") {
        return Err(io::Error::other("download the new .deb or .rpm from https://github.com/shebashio/skiff/releases/ and install it as before"));
    }
    download(&release, &mut |_, _| {}, &AtomicBool::new(false))?;
    let version = install_staged()?;
    // The daemon runs from the app: restart it on the new binary.
    restart_engine(&version)?;
    println!("updated to Skiff {version}, and the engine runs it");
    Ok(())
}

/// `CFBundleShortVersionString` from an Info.plist: the key, then the next
/// `<string>`. The file is our own (xtask writes it as XML), so a scan does.
fn bundle_version(plist: &str) -> Option<String> {
    const KEY: &str = "<key>CFBundleShortVersionString</key>";
    let after = &plist[plist.find(KEY)? + KEY.len()..];
    let start = after.find("<string>")? + "<string>".len();
    let end = start + after[start..].find("</string>")?;
    Some(after[start..end].trim().to_owned()).filter(|v| !v.is_empty())
}

#[cfg(test)]
mod tests {
    use super::{Feed, Release, bundle_version, has_cpu, newer, newest_tag, pick_feed, runs_here, terminal_notes};

    #[test]
    fn compares_versions() {
        assert!(newer("0.2.0", "0.1.9"));
        assert!(newer("1.2.10", "1.2.9"));
        assert!(newer("v1.0.1", "1.0"));
        assert!(!newer("0.1.0", "0.1.0"));
        assert!(!newer("0.1.0", "0.2.0"));
    }

    #[test]
    fn a_pre_release_comes_before_its_release() {
        assert!(newer("0.1.0", "0.1.0-rc.2"), "a release candidate is offered its release");
        assert!(!newer("0.1.0-rc.2", "0.1.0"));
        assert!(newer("0.1.0-rc.3", "0.1.0-rc.2"));
        assert!(newer("0.1.0-rc.10", "0.1.0-rc.9"), "numbers by value, not as text");
        assert!(!newer("0.1.0-rc.2", "0.1.0-rc.2"));
        assert!(newer("0.1.1", "0.1.0-rc.2"));
        assert!(newer("0.2.0-rc.1", "0.1.5"));
        assert!(!newer("0.1.5", "0.2.0-rc.1"));
        assert!(newer("0.1.0-rc.1", "0.1.0-beta.4"), "words as text");
        assert!(newer("0.1.0-rc.1.1", "0.1.0-rc.1"), "more parts come later");
        assert!(newer("0.1.8", "0.1.8-dev.42"));
        assert!(!newer("0.1.0+build.7", "0.1.0"), "build metadata is not order");
        assert!(newer("v0.1.0", "v0.1.0-rc.2"));
    }

    #[test]
    fn picks_the_feed() {
        const REPO: &str = "shebashio/skiff";
        const RELEASES: &str = "https://github.com/shebashio/skiff/releases";
        let latest = |arch: &str| Some(Feed::Latest(format!("{RELEASES}/latest/download/latest-mac-{arch}.json")));
        // A release follows the latest release, each Mac its own file.
        assert_eq!(pick_feed(None, Some(REPO), "0.1.0", "arm64"), latest("arm64"));
        assert_eq!(pick_feed(None, Some(REPO), "0.1.0", "x86_64"), latest("x86_64"));
        // A pre-release follows every published release, so it hears of the next candidate too.
        let published = Some(Feed::Published { list: "https://api.github.com/repos/shebashio/skiff/releases?per_page=8".to_owned(), downloads: format!("{RELEASES}/download") });
        assert_eq!(pick_feed(None, Some(REPO), "0.1.0-rc.3", "arm64"), published);
        // SKIFF_UPDATE_URL is the whole address, and comes first.
        assert_eq!(pick_feed(Some("https://example.test/feed.json"), Some(REPO), "0.1.0", "arm64"), Some(Feed::Url("https://example.test/feed.json".to_owned())));
        assert_eq!(pick_feed(Some("  "), Some(REPO), "0.1.0", "arm64"), latest("arm64"), "an empty variable is not a feed");
        // A build from source: nothing set, nothing built in.
        assert_eq!(pick_feed(None, None, "0.1.0", "arm64"), None);
        assert_eq!(pick_feed(None, Some(""), "0.1.0", "arm64"), None, "CI's test builds pass it empty");
        for bad in ["skiff", "a/b/c", "a/../b", "evil.test/x?y", "a/b#c", "/skiff", "a/"] {
            assert_eq!(pick_feed(None, Some(bad), "0.1.0", "arm64"), None, "{bad} is not owner/name");
        }
    }

    #[test]
    fn finds_the_newest_published_release() {
        let list = |items: &[(&str, bool)]| serde_json::Value::Array(items.iter().map(|(tag, draft)| serde_json::json!({"tag_name": tag, "draft": draft, "prerelease": tag.contains('-')})).collect());
        // The next candidate, whatever order GitHub lists them in.
        assert_eq!(newest_tag(&list(&[("v0.1.0-rc.2", false), ("v0.1.0-rc.4", false), ("v0.1.0-rc.3", false)]), "0.1.0-rc.2").as_deref(), Some("v0.1.0-rc.4"));
        // The release beats every candidate for it.
        assert_eq!(newest_tag(&list(&[("v0.1.0-rc.4", false), ("v0.1.0", false)]), "0.1.0-rc.2").as_deref(), Some("v0.1.0"));
        // Nothing newer: only this one, an older one, a draft, or a tag the workflow doesn't make.
        assert_eq!(newest_tag(&list(&[("v0.1.0-rc.2", false), ("v0.1.0-rc.1", false)]), "0.1.0-rc.2"), None);
        assert_eq!(newest_tag(&list(&[("v0.1.0-rc.3", true)]), "0.1.0-rc.2"), None, "a draft is not published");
        assert_eq!(newest_tag(&list(&[("nightly", false), ("v9", false), ("0.2.0", false), ("v0.2.0/../x", false), ("v0.2.0-rc..1", false), ("v0.2.0-rc.1?x", false)]), "0.1.0-rc.2"), None);
        // Any pre-release name the workflow accepts.
        assert_eq!(newest_tag(&list(&[("v0.2.0-beta.1", false), ("v0.2.0-alpha.7", false)]), "0.1.0").as_deref(), Some("v0.2.0-beta.1"));
        assert_eq!(newest_tag(&serde_json::json!({"message": "API rate limit exceeded"}), "0.1.0-rc.2"), None, "not a list");
        assert_eq!(newest_tag(&serde_json::json!([]), "0.1.0-rc.2"), None);
    }

    #[test]
    fn reads_the_bundle_version() {
        let plist = "<plist><dict>\n  <key>CFBundleVersion</key><string>7</string>\n  <key>CFBundleShortVersionString</key>\n  <string> 0.3.1 </string>\n</dict></plist>";
        assert_eq!(bundle_version(plist).as_deref(), Some("0.3.1"));
        assert_eq!(bundle_version("<plist><dict><key>CFBundleVersion</key><string>7</string></dict></plist>"), None);
        assert_eq!(bundle_version("<key>CFBundleShortVersionString</key><string></string>"), None);
        // A pre-release says which one it is (xtask writes the whole version there).
        assert_eq!(bundle_version("<key>CFBundleShortVersionString</key><string>0.1.0-rc.3</string><key>CFBundleVersion</key><string>0.1.0</string>").as_deref(), Some("0.1.0-rc.3"));
    }

    #[test]
    fn checks_the_update_is_for_this_mac() {
        let thin = |cpu: u32| [0xcfu8, 0xfa, 0xed, 0xfe].into_iter().chain(cpu.to_le_bytes()).chain([0; 8]).collect::<Vec<u8>>();
        assert!(has_cpu(&thin(0x0100_000c), 0x0100_000c));
        assert!(!has_cpu(&thin(0x0100_0007), 0x0100_000c));
        // Universal: x86_64 then arm64.
        let mut fat = vec![0xca, 0xfe, 0xba, 0xbe, 0, 0, 0, 2];
        for cpu in [0x0100_0007u32, 0x0100_000c] {
            fat.extend(cpu.to_be_bytes());
            fat.extend([0; 16]);
        }
        assert!(has_cpu(&fat, 0x0100_000c) && has_cpu(&fat, 0x0100_0007));
        assert!(!has_cpu(&fat[..12], 0x0100_000c));
        assert!(!has_cpu(b"#!/bin/sh\n", 0x0100_000c));
        // This test binary itself.
        let me = std::fs::read(std::env::current_exe().unwrap()).unwrap();
        assert!(cfg!(not(target_os = "macos")) || runs_here(&me[..4096]));
    }

    #[test]
    fn notes_are_plain_in_a_terminal() {
        let notes = "## New\n- **Sizes**: a `Size` column.\n\n## Fixed\n- One thing.\n";
        assert_eq!(terminal_notes(notes), "\nNew:\n  - Sizes: a Size column.\n\nFixed:\n  - One thing.\n");
        assert_eq!(terminal_notes(""), "");
        // A feed's text is shown as text: no escape sequences reach the terminal.
        assert_eq!(terminal_notes("- a\x1b[31mred"), "  - a[31mred\n");
    }

    #[test]
    fn reads_feeds_with_and_without_notes_url() {
        let r: Release = serde_json::from_str(r#"{"version":"0.1.1","url":"https://x/K.tar.gz","sha256":"ab"}"#).unwrap();
        assert_eq!(r.notes_url, "");
        let r: Release = serde_json::from_str(r#"{"version":"0.1.1","url":"u","sha256":"ab","notes_url":"https://github.com/shebashio/skiff/"}"#).unwrap();
        assert_eq!(r.notes_url, "https://github.com/shebashio/skiff/");
        let r: Release = serde_json::from_str(r###"{"version":"0.1.5","url":"u","sha256":"ab","notes":"## New\n- a line"}"###).unwrap();
        assert_eq!(r.notes, "## New\n- a line");
    }
}
