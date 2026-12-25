"""One-shot container for the disposable local Compose environment only."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

import certifi
import psycopg
from psycopg import sql
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from platform_database import migrate


def main():
    with psycopg.connect(host="db", dbname="local", user="postgres", password=os.environ["CG_DEV_ADMIN"]) as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='cg_local'").fetchone():
            db.execute(sql.SQL("CREATE ROLE cg_local LOGIN PASSWORD {}").format(sql.Literal(os.environ["CG_DEV_RUNTIME"])))
        migrate(db, "cg_local")
    folder = Path("/mail-tls")
    cert = folder / "mail.crt"
    private = folder / "mail.key"
    now = datetime.now(timezone.utc)
    if not (cert.exists() and private.exists() and x509.load_pem_x509_certificate(
            cert.read_bytes()).not_valid_after_utc > now + timedelta(days=7)):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "inbox")])
        certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                       .public_key(key.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
                       .add_extension(x509.SubjectAlternativeName([x509.DNSName("inbox")]), critical=False)
                       .sign(key, hashes.SHA256()))
        private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))
        cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    bundle = folder / "ca-bundle.crt"
    bundle.write_bytes(Path(certifi.where()).read_bytes() + b"\n" + cert.read_bytes())


if __name__ == "__main__":
    main()
