"""Chứng chỉ TLS tự ký cho cầu nối điện thoại (mobile_bridge).

Điện thoại không dựa vào CA mà so SHA-256 của chứng chỉ với "fp" trong mã QR, nên chứng chỉ được tạo
một lần rồi giữ nguyên: đổi chứng chỉ là mọi máy phải quét lại mã QR.
"""
from __future__ import annotations

import base64
import contextlib
import datetime
import hashlib
import os
import ssl
from pathlib import Path
from typing import NamedTuple


class TlsIdentity(NamedTuple):
    cert_file: str
    key_file: str
    fingerprint: str


def fingerprint(der: bytes) -> str:
    """base64url không dấu "=" của SHA-256."""
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode("ascii")


def _load(cert: Path, key: Path) -> TlsIdentity:
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)  # báo lỗi nếu hỏng hoặc không khớp nhau
    der = ssl.PEM_cert_to_DER_cert(cert.read_text(encoding="ascii"))
    return TlsIdentity(str(cert), str(key), fingerprint(der))


def _create(cert: Path, key: Path) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "GlassAgent PC")])
    now = datetime.datetime.now(datetime.timezone.utc)
    built = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=2))
        .not_valid_after(now + datetime.timedelta(days=365 * 20))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private, hashes.SHA256())
    )
    key_pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    key.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileNotFoundError):
        key.unlink()
    with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(key_pem)
    cert.write_bytes(built.public_bytes(serialization.Encoding.PEM))


def ensure_identity(data_dir: Path) -> TlsIdentity:
    """Đọc chứng chỉ đã có; chưa có hoặc hỏng thì tạo mới."""
    cert, key = Path(data_dir) / "mobile_tls_cert.pem", Path(data_dir) / "mobile_tls_key.pem"
    try:
        return _load(cert, key)
    except (OSError, ValueError):  # ssl.SSLError là OSError
        _create(cert, key)
        return _load(cert, key)
