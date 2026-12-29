"""Demo promotion. Only the demo ref and its own prerelease may change."""

import hashlib, json, os, subprocess, http.client
from pathlib import Path

repo = os.environ["GITHUB_REPOSITORY"]
sha = os.environ["GITHUB_SHA"]
assert repo == "amirhosseinkeshmiri/Mikrotik_controller_fastapi"
base = "repos/" + repo


def api(route="", method="GET", **data):
    args = ["gh", "api", base + route, "-X", method]
    if data:
        args += ["--input", "-"]
    raw = subprocess.check_output(
        args, input=json.dumps(data).encode() if data else None
    )
    return json.loads(raw) if raw else None


def releases():
    return json.loads(
        subprocess.check_output(
            ["gh", "api", "--paginate", "--slurp", base + "/releases?per_page=100"]
        )
    )


def tag():
    return next(
        (
            r["object"]
            for r in api("/git/matching-refs/tags/demo")
            if r["ref"] == "refs/tags/demo"
        ),
        None,
    )


def digest(file):
    with file.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def download(assets, folder):
    folder.mkdir(exist_ok=True)
    for a in assets:
        path = folder / a["name"]
        with path.open("xb") as f:
            subprocess.run(
                [
                    "gh",
                    "api",
                    base + "/releases/assets/" + str(a["id"]),
                    "-H",
                    "Accept: application/octet-stream",
                ],
                stdout=f,
                check=True,
            )
        assert path.stat().st_size == a["size"]


def verify(obj, folder):
    assets = obj["assets"]
    assert len(assets) == 4 and {a["name"] for a in assets} == names
    download(assets, folder)
    for a in assets:
        assert digest(folder / a["name"]) == digest(src / a["name"])


def upload(rid, folder):
    for name in sorted(names):
        file = folder / name
        client = http.client.HTTPSConnection("uploads.github.com", timeout=300)
        try:
            with file.open("rb") as payload:
                client.request(
                    "POST",
                    "/" + base + "/releases/" + str(rid) + "/assets?name=" + name,
                    body=payload,
                    headers={
                        "User-Agent": "Demo-Publisher",
                        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                        "Content-Type": "application/octet-stream",
                        "Content-Length": str(file.stat().st_size),
                    },
                )
                response = client.getresponse()
                if response.status != 201:
                    raise RuntimeError("Upload rejected: " + str(response.status))
                assert json.load(response)["size"] == file.stat().st_size
        finally:
            client.close()


src = Path("ready")
names = {
    "MikroTik-HotSpot-Manager-Demo-" + x
    for x in ("Windows-x64-Setup.exe", "Linux-x64.AppImage", "Linux-amd64.deb")
} | {"SHA256SUMS"}
assert {p.name for p in src.iterdir()} == names
assert (
    api("/git/ref/heads/v2/native-desktop")["object"]["sha"] == sha
)
oldtag = tag()
if not api()["private"]:
    # One approved public rc.2 update of the existing rc.1 prerelease.
    assert oldtag and oldtag["sha"] == "1aa41ea1b4d681c093bfac152752279d74754845"
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    assert event["before"] == "69abac3b4d11734785421d7bc711443bcc74ea66"
    assert "[public-rc2]" in event["head_commit"]["message"]
found = [
    r
    for page in releases()
    for r in page
    if r["tag_name"] == "demo" or r["name"] == "Demo"
]
print("Prior tag", oldtag, "Demo releases", len(found), flush=True)
assert len(found) <= 1
old = found[0] if found else None
# Fail closed on ambiguous ownership, a stable release, or an orphan tag.
assert bool(old) == bool(oldtag)
if old:
    assert (
        old["name"] == "Demo"
        and old["tag_name"] == "demo"
        and old["prerelease"]
        and not old["draft"]
        and not old.get("immutable")
    )
    assert oldtag["type"] == "commit" and {a["name"] for a in old["assets"]} == names
    download(old["assets"], Path("previous"))
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd="previous", check=True)
    assert tag() == oldtag
    rid = old["id"]
else:
    rid = api(
        "/releases",
        "POST",
        tag_name="demo",
        name="Demo",
        target_commitish=sha,
        draft=True,
        prerelease=True,
    )["id"]
route = "/releases/" + str(rid)


def clear():
    for a in api(route)["assets"]:
        assert a["name"] in names
        api("/releases/assets/" + str(a["id"]), "DELETE")


try:
    if old:
        assert api(route, "PATCH", draft=True)["draft"]
        clear()
    upload(rid, src)
    verify(api(route), Path("staged"))
    assert tag() == oldtag
    if old:
        api("/git/refs/tags/demo", "PATCH", sha=sha, force=True)
    else:
        api("/git/refs", "POST", ref="refs/tags/demo", sha=sha)
    body = Path("native/demo/release.md").read_text().replace("@SHA@", sha)
    api(
        route,
        "PATCH",
        tag_name="demo",
        target_commitish=sha,
        name="Demo",
        body=body,
        prerelease=True,
        draft=False,
        make_latest="false",
    )
    live = api("/releases/tags/demo")
    assert (
        live["id"] == rid
        and live["name"] == "Demo"
        and live["prerelease"]
        and not live["draft"]
        and tag()["sha"] == sha
    )
    verify(live, Path("downloaded"))
    Path("proof.txt").write_text(
        live["html_url"]
        + "\n"
        + sha
        + "\n"
        + "\n".join(a["browser_download_url"] for a in live["assets"])
        + "\n"
    )
except BaseException:
    if old:
        assert api(route, "PATCH", draft=True)["draft"]
        clear()
        upload(rid, Path("previous"))
        if tag()["sha"] == sha:
            api("/git/refs/tags/demo", "PATCH", sha=oldtag["sha"], force=True)
        api(
            route,
            "PATCH",
            name="Demo",
            body=old["body"] or "",
            target_commitish=oldtag["sha"],
            draft=False,
            prerelease=True,
            make_latest="false",
        )
    else:
        # Only clean up this run's own new draft/tag.
        api(route, "DELETE")
        if (tag() or {}).get("sha") == sha:
            api("/git/refs/tags/demo", "DELETE")
    raise
