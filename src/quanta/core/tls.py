"""A certificate for this server's own HTTPS address on the local network.

Browsers only give microphone, camera and the full detail of a pen to secure addresses. The certificate is made here, so
the browser warns once ("not private") and the person accepts; the connection is encrypted all the same."""

import ipaddress
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def lan_ip() -> str:
    """This machine's address on the local network (no packet is actually sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def own_certificate(folder: Path, ip: str | None = None) -> tuple[Path, Path]:
    """(certificate, key) in `folder`; made again when the address changed or it is about to expire."""
    cert_file, key_file = folder / "https-cert.pem", folder / "https-key.pem"
    addresses = {ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address(ip or lan_ip())}
    now = datetime.now(UTC)
    if cert_file.exists() and key_file.exists():
        old = x509.load_pem_x509_certificate(cert_file.read_bytes())
        known = old.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)
        if addresses <= set(known) and old.not_valid_after_utc > now + timedelta(days=15):
            return cert_file, key_file
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Quanta")])
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=800))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), *(x509.IPAddress(a) for a in addresses)]), False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(key, hashes.SHA256())
    )
    folder.mkdir(parents=True, exist_ok=True)
    key_file.touch(mode=0o600)
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file
