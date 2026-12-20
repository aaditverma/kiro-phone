#!/usr/bin/env python3
"""The alert certificates (18 Dec 2026, from the 11 Dec review): on a network that inspects web traffic, alerts
use a file of the Mac's own certificates. Certificates the Mac is set never to trust (Never Trust in Keychain
Access, or a deny an admin or Apple set) are left out, both when the file is made and when an older file is
read. Imports server.py with every file it writes in a temp folder; macOS's own certificate list is only read.
Needs macOS (the security tool)."""
import importlib.util
import os
import plistlib
import re
import ssl
import subprocess
import sys
import tempfile
APP = os.environ.get("KP_APP") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp(prefix="kp-certs-")
for k, v in (("PERM", "perm"), ("TOKEN_FILE", "token"), ("LOCAL", "local.json"), ("SEEN", "seen.json"),
             ("NTFY_CAFILE", "company-ca.pem")):
    os.environ["KIRO_PHONE_" + k] = os.path.join(tmp, v)
spec = importlib.util.spec_from_file_location("kp_server_certs", os.path.join(APP, "server.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)
fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)

# two real certificates to work with: Apple's own roots
out = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p",
                      "/System/Library/Keychains/SystemRootCertificates.keychain"], capture_output=True, text=True).stdout
roots = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", out, re.S)
if len(roots) < 2:
    print("SKIP: no system roots to test with (not macOS?)")
    sys.exit(0)
A, B = roots[0], roots[1]
import hashlib
sha = lambda p: hashlib.sha1(ssl.PEM_cert_to_DER_cert(p)).hexdigest().upper()

# 1. reading the Mac's trust settings: only a Deny (3) counts
def fake_export(flag):
    if flag == []:   # the user's: A is Never Trust
        return plistlib.dumps({"trustList": {sha(A).lower(): {"trustSettings": [{"kSecTrustSettingsResult": 3}]}}})
    if flag == ["-d"]:   # the admin's: B trusted, one broken entry
        return plistlib.dumps({"trustList": {sha(B): {"trustSettings": [{"kSecTrustSettingsResult": 1}]}, "X": "junk"}})
    return b"not a plist"
check("reads Never Trust from the trust settings", getattr(srv, "distrusted_certs", None) is not None
      and srv.distrusted_certs(fake_export) == {sha(A)}, getattr(srv, "distrusted_certs", lambda e: "missing")(fake_export))
if not hasattr(srv, "distrusted_certs"):
    print("\n" + str(len(fails)) + " FAILED")
    sys.exit(1)
check("...a domain that can't be read is skipped", srv.distrusted_certs(lambda f: None) == set())
check("the real Mac's trust settings can be read", isinstance(srv.distrusted_certs(), set))

# 2. making the file: the Mac's certificates, less the distrusted
srv.distrusted_certs = lambda export=None: {sha(A)}
made = srv._mac_certs()
check("making the file leaves out a Never Trust certificate", len(made) > 10 and A not in made and B in made, len(made))

# 3. an older file that still has it: it's left out when the file is read
open(srv.NTFY_CAFILE, "w").write(A + "\n" + B + "\n")
ctx = srv._ntfy_context()
loaded = ctx.get_ca_certs(binary_form=True)
check("an older file's Never Trust certificate isn't trusted for alerts",
      ssl.PEM_cert_to_DER_cert(B) in loaded and ssl.PEM_cert_to_DER_cert(A) not in loaded, len(loaded))
srv.distrusted_certs = lambda export=None: set()
os.utime(srv.NTFY_CAFILE, (1, 1))   # the file changes: read again
check("...nothing distrusted: both trusted", len(srv._ntfy_context().get_ca_certs()) >= 2)

print("\n" + (str(len(fails)) + " FAILED" if fails else "ALL PASSED"))
sys.exit(1 if fails else 0)
