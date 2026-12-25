import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time

from remote.name import NAME

FOLDER = "certs"
KEY = f"{FOLDER}/key.pem"
CERT = f"{FOLDER}/cert.pem"
# the file that the phone installs
CA = f"{FOLDER}/ca.cer"
# iPhones refuse certificates longer than 825 days
DAYS = 800
DAY = 86400

CONFIG = f"""
[req]
distinguished_name = who
prompt = no
[who]
CN = RemoteControl
[ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign
subjectKeyIdentifier = hash
[site]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
subjectAltName = DNS:{NAME}
"""

context = None


def openssl(*args):
    subprocess.run(["openssl", *args], check=True, capture_output=True)


def make_files(folder):
    def at(name):
        return os.path.join(folder, name)

    with open(at("config"), "w") as f:
        f.write(CONFIG)
    curve = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-sha256", "-config", at("config")]
    # 1. our own authority, the one the phone trusts
    openssl("req", "-x509", *curve, "-extensions", "ca", "-days", str(DAYS), "-keyout", at("ca.key"), "-out", at("ca.pem"))
    # 2. a key and a request for this server
    openssl("req", "-new", *curve, "-subj", f"/CN={NAME}", "-keyout", at("key.pem"), "-out", at("request"))
    # 3. the authority signs it, only for our name
    openssl("x509", "-req", "-sha256", "-in", at("request"), "-CA", at("ca.pem"), "-CAkey", at("ca.key"), "-CAcreateserial",
            "-days", str(DAYS), "-extfile", at("config"), "-extensions", "site", "-out", at("cert.pem"))
    openssl("x509", "-in", at("ca.pem"), "-outform", "der", "-out", at("ca.cer"))


def create():
    if not shutil.which("openssl"):
        sys.exit("openssl is not installed")
    if os.path.exists(FOLDER):
        sys.exit(f"The folder {FOLDER} already exists. Delete it first to make a new certificate.")
    # the authority's key stays in the temporary folder and is deleted with it,
    # so nobody can sign another site with it
    with tempfile.TemporaryDirectory() as temp:
        try:
            make_files(temp)
        except subprocess.CalledProcessError as e:
            sys.exit(f"openssl failed: {e.stderr.decode()}")
        os.mkdir(FOLDER, 0o700)
        for path in (KEY, CERT, CA):
            shutil.copyfile(os.path.join(temp, os.path.basename(path)), path)
            os.chmod(path, 0o600)
    print("The certificate is ready. Start the server and follow the steps on the phone.")


def start():
    # without a certificate the server keeps using http
    global context
    if not os.path.exists(CERT):
        return False
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(CERT, KEY)
    if time.time() - os.path.getmtime(CERT) > (DAYS - 30) * DAY:
        print(f"warning: the certificate expires soon, delete {FOLDER} and run: python3 server.py https")
    return True


def is_secure(c):
    return isinstance(c, ssl.SSLSocket)
