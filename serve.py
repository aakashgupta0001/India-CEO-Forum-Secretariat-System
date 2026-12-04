"""HTTPS server with a certificate made on this computer.

    python serve.py [--lan] [--port 8443] [--new-certificate]

data/tls/forum-ca.crt is the public file each user's device must trust. The key that signed it is deleted
at once, so nobody can use it later to issue certificates for other sites.

Certificates are made with OpenSSL (installed with Git for Windows). To use a certificate from CII IT
instead, put server.crt (full chain) and server.key (PEM, no passphrase) in data/tls.
"""
import argparse
import os
import re
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

VALID_DAYS = 825


def find_openssl():
    candidates = [shutil.which("openssl")]
    for root in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
        candidates += [Path(root, "Git", "mingw64", "bin", "openssl.exe"),
                       Path(root, "Programs", "Git", "mingw64", "bin", "openssl.exe")]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise SystemExit("OpenSSL was not found. Install Git for Windows, or supply data/tls/server.crt and server.key.")


def openssl(*args, check=True):
    # An empty config stops a machine-wide OpenSSL setting from adding anything to the certificates.
    env = {**os.environ, "OPENSSL_CONF": os.devnull}
    result = subprocess.run([find_openssl(), *map(str, args)], capture_output=True, text=True, env=env)
    if check and result.returncode:
        raise RuntimeError(f"openssl {args[0]} failed: {result.stderr.strip()}")
    return result


def lan_addresses():
    found = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    return sorted(a for a in found if not a.startswith(("127.", "169.254.")))


def wanted_names():
    host = socket.gethostname().lower()
    return ["localhost", host], ["127.0.0.1", *lan_addresses()]


def make_certificate(folder, names, addresses):
    folder.mkdir(parents=True, exist_ok=True)
    host = re.sub(r"[^A-Za-z0-9.-]", "-", socket.gethostname())[:40]
    alternatives = ",".join([f"DNS:{n}" for n in names] + [f"IP:{a}" for a in addresses])
    new_key = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes"]
    with tempfile.TemporaryDirectory() as temp:  # the CA key only ever exists here
        temp = Path(temp)
        config = temp / "ca.cnf"
        config.write_text("[req]\ndistinguished_name=dn\nprompt=yes\n[dn]\n"
                          "[ca]\nbasicConstraints=critical,CA:TRUE,pathlen:0\n"
                          "keyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n")
        extensions = temp / "leaf.cnf"
        extensions.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                              "extendedKeyUsage=serverAuth\nauthorityKeyIdentifier=keyid\n"
                              f"subjectAltName={alternatives}\n")
        openssl("req", "-x509", *new_key, "-config", config, "-extensions", "ca", "-days", VALID_DAYS,
                "-subj", f"/CN=Forum Secretariat local CA {host}", "-keyout", temp / "ca.key",
                "-out", temp / "ca.crt")
        openssl("req", "-new", *new_key, "-config", config, "-subj", f"/CN={host}",
                "-keyout", temp / "server.key", "-out", temp / "server.csr")
        openssl("x509", "-req", "-in", temp / "server.csr", "-CA", temp / "ca.crt", "-CAkey", temp / "ca.key",
                "-set_serial", int.from_bytes(os.urandom(12), "big"), "-days", VALID_DAYS,
                "-extfile", extensions, "-out", temp / "server.crt")
        shutil.copyfile(temp / "ca.crt", folder / "forum-ca.crt")
        shutil.copyfile(temp / "server.crt", folder / "server.crt")
        shutil.copyfile(temp / "server.key", folder / "server.key")


def certificate_problems(folder, names, addresses):
    cert = folder / "server.crt"

    def matches(flag, value):
        return "does match" in openssl("x509", "-in", cert, "-noout", flag, value, check=False).stdout

    missing = [n for n in names if not matches("-checkhost", n)]
    missing += [a for a in addresses if not matches("-checkip", a)]
    problems = [f"The certificate does not cover: {', '.join(missing)}"] if missing else []
    if openssl("x509", "-in", cert, "-noout", "-checkend", 30 * 86400, check=False).returncode:
        problems.append("The certificate expires within 30 days")
    return problems


def thumbprint(path):
    output = openssl("x509", "-in", path, "-noout", "-fingerprint", "-sha1").stdout
    return output.strip().split("=", 1)[-1].replace(":", " ")


def build_server(host, port, folder):
    """Django must be configured through the environment before this is called."""
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    from cheroot.wsgi import Server

    from config.wsgi import application

    server = Server((host, port), application, numthreads=10)
    server.max_request_body_size = 4 * 1024 ** 3
    server.ssl_adapter = BuiltinSSLAdapter(str(folder / "server.crt"), str(folder / "server.key"))
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lan", action="store_true", help="accept connections from the office network")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--new-certificate", action="store_true")
    options = parser.parse_args()

    base = Path(__file__).resolve().parent
    folder = Path(os.environ.get("FORUM_DATA_DIR", base / "data")) / "tls"
    names, addresses = wanted_names()
    if options.new_certificate or not (folder / "server.key").exists():
        make_certificate(folder, names, addresses)
        print("New certificate created. Every device must trust the new forum-ca.crt.")
    ours = folder / "forum-ca.crt"
    if ours.exists():
        for problem in certificate_problems(folder, names, addresses):
            print(f"WARNING: {problem}. Run with -NewCertificate to replace it.")
        print(f"Certificate for users: {ours}\nThumbprint: {thumbprint(ours)}")

    os.environ["FORUM_HTTPS"] = "1"
    os.environ["FORUM_REQUIRE_LOGIN"] = "1"
    os.environ["FORUM_HOSTS"] = ",".join(filter(None, [os.environ.get("FORUM_HOSTS", ""), *addresses]))
    server = build_server("0.0.0.0" if options.lan else "127.0.0.1", options.port, folder)
    shown = names[-1] if options.lan else "localhost"
    print(f"Open https://{shown}:{options.port}  (Ctrl+C to stop)")
    try:
        server.start()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


if __name__ == "__main__":
    main()
