#!/usr/bin/env python3
"""Build-time patch that turns upstream NuvioMobile into "Nuvio Ev" for the phone.

Kept as a script (instead of committed edits to upstream files) so the nightly rebase onto
upstream never conflicts. Usage: prepare.py <owner/repo> <path to a checkout of the TV repo>
"""
import glob
import os
import re
import shutil
import subprocess
import sys

repo, tv_checkout = sys.argv[1], sys.argv[2]
owner, name = repo.split("/", 1)


def edit(path, fn):
    with open(path, encoding="utf-8", newline="") as f:
        old = f.read()
    new = fn(old)
    if new != old:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    return new != old


def must(pattern, repl, text, count=0):
    new, n = re.subn(pattern, repl, text, count=count)
    if n == 0:
        sys.exit(f"prepare: pattern not found: {pattern}")
    return new


# 1) Live TV code: single source of truth is the TV repo.
src = os.path.join(tv_checkout, "app/src/main/java/com/nuvio/tv/ev")
dst = "androidApp/src/main/kotlin/com/nuvio/tv/ev"
shutil.rmtree(dst, ignore_errors=True)
os.makedirs(os.path.join(dst, "live"))
shutil.copy(os.path.join(src, "EvUi.kt"), dst)
for f in glob.glob(os.path.join(src, "live", "*.kt")):
    shutil.copy(f, os.path.join(dst, "live"))

# 2) Dependencies the Live TV screens need.
edit("androidApp/build.gradle.kts", lambda t: must(
    r'(\n\s*implementation\(project\(":composeApp"\)\)\n)',
    # NuvioMobile ships its own media3 build as AARs; use exactly those (maven media3 would clash).
    r'\1    implementation(files("../composeApp/libs/lib-common-release.aar", "../composeApp/libs/lib-exoplayer-release.aar",'
    r' "../composeApp/libs/lib-exoplayer-hls-release.aar", "../composeApp/libs/lib-ui-release.aar",'
    r' "../composeApp/libs/lib-datasource-release.aar", "../composeApp/libs/lib-extractor-release.aar"))\n'
    r'    implementation(libs.androidx.media3.decoder)\n'
    r'    implementation(libs.androidx.media3.container)\n'
    r'    implementation(libs.androidx.activity.compose)\n'
    r'    implementation(libs.compose.foundation)\n'
    r'    implementation("com.squareup.okhttp3:okhttp:4.12.0")\n',
    t, count=1))

# The custom AARs replace these maven modules everywhere (same as composeApp does).
edit("androidApp/build.gradle.kts", lambda t: t + """

configurations.configureEach {
    listOf(
        "media3-exoplayer", "media3-exoplayer-hls", "media3-ui", "media3-common",
        "media3-datasource", "media3-datasource-okhttp", "media3-extractor"
    ).forEach { exclude(group = "androidx.media3", module = it) }
}
""")

# 3) Identity: own package (installs next to the official app), name, updater, version.
count = int(subprocess.check_output(["git", "rev-list", "--count", "HEAD"]).decode().strip())
# The shared Live TV code lives in the TV repo; its changes must also raise the version.
count += int(subprocess.check_output(["git", "-C", sys.argv[2], "rev-list", "--count", "HEAD"]).decode().strip())


def gradle(t):
    t = must(r'applicationId\s*=\s*"com\.nuvio\.app"', 'applicationId = "com.nuvio.app.ev"', t)
    # Phones are arm64; one small APK.
    t = must(r'include\("armeabi-v7a", "arm64-v8a", "x86", "x86_64"\)', 'include("arm64-v8a")', t)
    t = re.sub(r'isUniversalApk\s*=\s*true', 'isUniversalApk = false', t)
    return t


edit("androidApp/build.gradle.kts", gradle)

xc = "iosApp/Configuration/Version.xcconfig"
version = None


def xcconfig(t):
    global version
    m = re.search(r"MARKETING_VERSION=(\d+)\.(\d+)", t)
    major, minor = (m.group(1), m.group(2)) if m else ("1", "0")
    version = f"{major}.{minor}.{count}"
    t = must(r"MARKETING_VERSION=.*", f"MARKETING_VERSION={version}", t)
    t = must(r"CURRENT_PROJECT_VERSION=.*", f"CURRENT_PROJECT_VERSION={2_000_000 + count}", t)
    return t


edit(xc, xcconfig)

for path in glob.glob("composeApp/src/androidMain/res/values*/strings.xml"):
    edit(path, lambda t: re.sub(r'(<string name="app_name"[^>]*>)[^<]*(</string>)', r"\1Nuvio Ev\2", t))

for path in glob.glob("composeApp/src/commonMain/kotlin/**/updater/AppUpdaterRepository.kt", recursive=True):
    edit(path, lambda t: must(r"repos/NuvioMedia/NuvioMobile/", f"repos/{owner}/{name}/", t))

out = os.environ.get("GITHUB_OUTPUT")
if out:
    with open(out, "a") as f:
        f.write(f"version={version}\n")
print(f"Nuvio Ev (phone) {version} -> {repo}")
