"""Export Windows trusted roots for an explicit disposable Linux build mount.

This only copies public CA certificates; it never changes host trust or disables TLS.
"""
import argparse
from pathlib import Path
import ssl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not hasattr(ssl, "enum_certificates"):
        parser.error("Use a system-managed PEM CA bundle on non-Windows hosts")
    certificates = []
    for der, encoding, trust in ssl.enum_certificates("ROOT"):
        if encoding == "x509_asn" and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust):
            certificates.append(ssl.DER_cert_to_PEM_cert(der))
    with args.output.open("x", encoding="ascii") as output:
        output.write("".join(certificates))
    print(f"Exported {len(certificates)} public trusted roots; host trust unchanged")


if __name__ == "__main__":
    main()
