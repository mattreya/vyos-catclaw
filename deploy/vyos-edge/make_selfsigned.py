"""Self-signed TLS certificate generator for CatClaw-VyOS Edge Border."""
import datetime
import ipaddress
import sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

out = sys.argv[1]
host = sys.argv[2] if len(sys.argv) > 2 else "catclaw-vyos"
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([
    x509.NameAttribute(NameOID.COMMON_NAME, host),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CatClaw-VyOS Edge Border"),
])
now = datetime.datetime.now(datetime.timezone.utc)
sans = [
    x509.DNSName(host),
    x509.DNSName("localhost"),
    x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
]
cert = (
    x509.CertificateBuilder()
    .subject_name(name)
    .issuer_name(name)
    .public_key(key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now - datetime.timedelta(minutes=5))
    .not_valid_after(now + datetime.timedelta(days=365))
    .add_extension(x509.SubjectAlternativeName(sans), critical=False)
    .sign(key, hashes.SHA256())
)
open(f"{out}/privkey.pem", "wb").write(
    key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
)
open(f"{out}/fullchain.pem", "wb").write(cert.public_bytes(serialization.Encoding.PEM))
print("self-signed certificate created; SHA-256 fingerprint:", cert.fingerprint(hashes.SHA256()).hex(":"))
