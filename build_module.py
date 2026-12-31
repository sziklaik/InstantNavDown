#!/usr/bin/env python3
"""Build a tiny LSPosed module with Java, Android SDK tools and the public AOSP test key."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
import zipfile

ROOT = Path(__file__).resolve().parent
SDK = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT", ""))
TOOLS = SDK / "build-tools" / "35.0.0"
ANDROID = SDK / "platforms" / "android-35" / "android.jar"
OUT = ROOT / "out"
MANIFEST = ROOT / "AndroidManifest.xml"
APP = ElementTree.parse(MANIFEST).getroot()
NS = "{http://schemas.android.com/apk/res/android}"
VERSION = APP.attrib[NS + "versionName"]
CODE = APP.attrib[NS + "versionCode"]
APK = OUT / f"InstantNavDown-{VERSION}.apk"
XPOSED = ("https://raw.githubusercontent.com/rovo89/XposedBridge/"
          "79f70cf567fdb42f83313f6cad97a6ffc878f3ac/de/robv/android/xposed/api/82/api-82.jar")
AOSP = ("https://raw.githubusercontent.com/aosp-mirror/platform_build/"
        "045a3d6a3e359633a14853a5a5e1e4f2a11cbdae/target/product/security/testkey")
TESTKEY = "a40da80a59d170caa950cf15c18c454d47a39b26989d8b640ecd745ba71bf5dc"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def fetch(url, path, digest):
    subprocess.run(["curl", "-fsSL", "--retry", "3", "--max-time", "60",
                    url, "-o", str(path)], check=True)
    data = path.read_bytes()
    if len(digest) == 40:
        # Match the exact public test fixture in the pinned AOSP Git tree.
        actual = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    else:
        actual = hashlib.sha256(data).hexdigest()
    require(actual == digest, f"Unexpected download for {path.name}")
    return path


def verify(apk):
    report = subprocess.check_output(
        [TOOLS / "apksigner", "verify", "--verbose", "--print-certs", apk], text=True)
    print(report)
    for scheme in ("v1", "v2", "v3"):
        require(re.search(rf"(?m)^Verified using {scheme} scheme .*: true$", report),
                f"Missing or invalid {scheme} signature")
    certs = re.findall(r"(?m)^Signer #\d+ certificate SHA-256 digest: ([0-9a-fA-F]+)$", report)
    require([item.lower() for item in certs] == [TESTKEY], "Expected the AOSP testkey")
    analyzer = SDK / "cmdline-tools/latest/bin/apkanalyzer"
    compiled = ElementTree.fromstring(subprocess.check_output(
        [analyzer, "manifest", "print", apk]))
    require(compiled.get("package") == "dev.instantnav.redmagic"
            and compiled.get(NS + "versionCode") == CODE
            and compiled.get(NS + "versionName") == VERSION, "Incorrect package/version")
    sdk = compiled.find("uses-sdk")
    require(sdk is not None and sdk.get(NS + "minSdkVersion") == "23"
            and sdk.get(NS + "targetSdkVersion") == "28", "Incorrect SDK levels")
    metadata = {m.get(NS + "name"): m.get(NS + "value")
                for m in compiled.findall("application/meta-data")}
    require(metadata.get("xposedmodule") == "true" and metadata.get("xposedminversion") == "82"
            and metadata.get("xposedscope") == "com.android.systemui", "Wrong Xposed metadata")
    print("Verified package, version, Xposed scope and SDK levels:", compiled.attrib, sdk.attrib)
    with zipfile.ZipFile(apk) as z:
        payload = sorted(n for n in z.namelist() if not n.startswith("META-INF/"))
        require(payload == ["AndroidManifest.xml", "assets/xposed_init", "classes.dex"],
                f"Unexpected APK contents: {payload}")
        require(z.read("assets/xposed_init") == b"dev.nav.Hook\n", "Wrong Xposed entry point")
        dex = z.read("classes.dex")
        require(b"Ldev/nav/Hook;" in dex and b"getResourceEntryName" in dex,
                "Unexpected DEX")
    dump = subprocess.check_output([TOOLS / "dexdump", apk], text=True)
    classes = re.findall(r"Class descriptor\s*:\s*'([^']+)'", dump)
    require("Ldev/nav/Hook;" in classes and all(c.startswith("Ldev/nav/Hook") for c in classes),
            f"Unexpected packaged classes: {classes}")
    print("Module classes:", len(classes))
    print(hashlib.sha256(apk.read_bytes()).hexdigest(), apk.name, apk.stat().st_size, "bytes")


def build(tmp):
    api = fetch(XPOSED, tmp / "api-82.jar",
                "f48c635f1c7469fdec0e00ad2ea0b7a6b2f5b55065784a35b7ca3a84615e8e25")
    classes = tmp / "classes"
    classes.mkdir()
    subprocess.run(["javac", "-g:none", "-source", "8", "-target", "8", "-Xlint:-options",
                    "-bootclasspath", ANDROID, "-classpath", api, "-d", classes,
                    ROOT / "src/Hook.java"], check=True)
    subprocess.run([TOOLS / "d8", "--release", "--min-api", "23", "--lib", ANDROID,
                    "--classpath", api, "--output", tmp, *sorted(classes.rglob("*.class"))],
                   check=True)
    subprocess.run([TOOLS / "aapt2", "link", "-I", ANDROID, "--manifest", MANIFEST,
                    "-o", tmp / "resources.apk"], check=True)
    # No resource table is required. Store only the binary manifest, code and entry point.
    with zipfile.ZipFile(tmp / "resources.apk") as resources, zipfile.ZipFile(tmp / "raw.apk", "w") as z:
        entries = {"AndroidManifest.xml": resources.read("AndroidManifest.xml"),
                   "classes.dex": (tmp / "classes.dex").read_bytes(),
                   "assets/xposed_init": (ROOT / "src/xposed_init").read_bytes()}
        for name, content in entries.items():
            z.writestr(zipfile.ZipInfo(name), content, zipfile.ZIP_DEFLATED, 9)
    subprocess.run([TOOLS / "zipalign", "-f", "4", tmp / "raw.apk", tmp / "aligned.apk"], check=True)
    key = fetch(AOSP + ".pk8", tmp / "testkey.pk8", "586c1bd5cf96f9358f36b37ea98fef93f4d0a8e3")
    cert = fetch(AOSP + ".x509.pem", tmp / "testkey.x509.pem", "e242d83e2bf72169ab0abd5280d4d455caef71eb")
    signed = tmp / "signed.apk"
    subprocess.run([TOOLS / "apksigner", "sign", "--key", key, "--cert", cert,
                    "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
                    "--v3-signing-enabled", "true", "--v4-signing-enabled", "false",
                    "--out", signed, tmp / "aligned.apk"], check=True)
    verify(signed)
    OUT.mkdir(exist_ok=True)
    shutil.copyfile(signed, APK)
    print(APK)


if __name__ == "__main__":
    require(ANDROID.is_file() and (TOOLS / "apksigner").is_file(),
            "Set ANDROID_HOME to an SDK with android-35 and build-tools 35.0.0")
    if len(sys.argv) == 3 and sys.argv[1] == "--verify":
        verify(Path(sys.argv[2]))
    else:
        require(len(sys.argv) == 1, "Usage: build_module.py [--verify APK]")
        with tempfile.TemporaryDirectory() as directory:
            build(Path(directory))
