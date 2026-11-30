#!/usr/bin/env python3
"""Small Google Play Developer API helper (no app details in this file).

Reads the service-account JSON from $PLAY_SERVICE_ACCOUNT_JSON and the
package name from $ANDROID_PACKAGE.

  play.py check          -> prints each track's releases; writes max versionCode to $GITHUB_OUTPUT
  play.py upload-test F  -> uploads bundle F into a throw-away edit (checks the signing key),
                            then deletes the edit, so nothing is released
"""
import json
import os
import sys

import requests
from google.oauth2 import service_account
from google.auth.transport.requests import Request

API = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
UPLOAD = "https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications"


def session():
    info = json.loads(os.environ["PLAY_SERVICE_ACCOUNT_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/androidpublisher"])
    creds.refresh(Request())
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {creds.token}"
    print(f"Signed in to Google as the service account of project {info.get('project_id')}")
    return s


def fail(r, what):
    try:
        msg = r.json().get("error", {}).get("message", r.text)
    except ValueError:
        msg = r.text
    print(f"::error::{what} failed (HTTP {r.status_code}): {msg}")
    sys.exit(1)


def new_edit(s, pkg):
    r = s.post(f"{API}/{pkg}/edits", json={})
    if r.status_code != 200:
        fail(r, "Opening the app in Play Console")
    return r.json()["id"]


def drop_edit(s, pkg, edit):
    s.delete(f"{API}/{pkg}/edits/{edit}")


def check():
    pkg = os.environ["ANDROID_PACKAGE"]
    s = session()
    edit = new_edit(s, pkg)
    try:
        print("Play Console access: OK")
        r = s.get(f"{API}/{pkg}/edits/{edit}/tracks")
        if r.status_code != 200:
            fail(r, "Reading release tracks")
        codes = []
        for t in r.json().get("tracks", []):
            for rel in t.get("releases", []):
                vc = [int(c) for c in rel.get("versionCodes", [])]
                codes += vc
                frac = f" {rel['userFraction']:.0%}" if "userFraction" in rel else ""
                print(f"- track {t['track']}: {rel.get('name', '')} codes {vc} {rel.get('status')}{frac}")
        r = s.get(f"{API}/{pkg}/edits/{edit}/bundles")
        if r.status_code == 200:
            codes += [b["versionCode"] for b in r.json().get("bundles", [])]
        top = max(codes) if codes else 0
        print(f"Highest versionCode used so far: {top}")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a") as f:
                f.write(f"max_code={top}\n")
    finally:
        drop_edit(s, pkg, edit)


def upload_test(path):
    pkg = os.environ["ANDROID_PACKAGE"]
    s = session()
    edit = new_edit(s, pkg)
    try:
        with open(path, "rb") as f:
            r = s.post(f"{UPLOAD}/{pkg}/edits/{edit}/bundles",
                       params={"uploadType": "media"},
                       headers={"Content-Type": "application/octet-stream"},
                       data=f, timeout=900)
        if r.status_code != 200:
            fail(r, "Test upload of the signed bundle")
        print(f"Test upload accepted by Google Play: versionCode {r.json().get('versionCode')} "
              "(signing key matches the app's upload key)")
    finally:
        drop_edit(s, pkg, edit)
        print("Draft discarded - nothing was released or saved in Play Console")


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:
        check()
    elif sys.argv[1:2] == ["upload-test"] and len(sys.argv) == 3:
        upload_test(sys.argv[2])
    else:
        sys.exit(__doc__)
