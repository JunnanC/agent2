"""Inject deployment SMTP credentials without putting their values in source or logs."""

import argparse
import json
import os
from pathlib import Path


def mail_environment(source):
    password = source.get("EMAIL_HOST_PASSWORD")
    if not password:
        return {}
    required = ("EMAIL_HOST", "EMAIL_HOST_USER", "DEFAULT_FROM_EMAIL")
    if any(not source.get(name) for name in required):
        raise ValueError("SMTP deployment requires host, username and sender variables")
    ssl = source.get("EMAIL_USE_SSL", "").lower() == "true"
    tls = source.get("EMAIL_USE_TLS", "").lower() == "true"
    if ssl == tls:
        raise ValueError("SMTP deployment requires exactly one of SSL or STARTTLS")
    port = source.get("EMAIL_PORT") or ("465" if ssl else "587")
    if not port.isascii() or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError("SMTP deployment port is invalid")
    return {
        "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "EMAIL_HOST": source["EMAIL_HOST"],
        "EMAIL_PORT": port,
        "EMAIL_HOST_USER": source["EMAIL_HOST_USER"],
        "EMAIL_HOST_PASSWORD": password,
        "EMAIL_USE_SSL": str(ssl).lower(),
        "EMAIL_USE_TLS": str(tls).lower(),
        "DEFAULT_FROM_EMAIL": source["DEFAULT_FROM_EMAIL"],
    }


def apply_mail_environment(manifest, mail):
    """The API sends registration mail; avoid distributing its credential to data/runtime services."""
    if not mail or "django" not in manifest.get("services", {}):
        return
    env = manifest["services"]["django"].setdefault("environment", {})
    for name in mail:
        env.pop(name + "_FILE", None)
    env.update({name: value.replace("$", "$$") for name, value in mail.items()})


def write_overlay(path, mail):
    manifest = {"services": {}}
    if mail:
        manifest["services"]["django"] = {"environment": {
            **{name: value.replace("$", "$$") for name, value in mail.items()},
            **{name + "_FILE": "" for name in mail}
        }}
    # Create the file privately before writing any credential; JSON escaping preserves literal values.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        os.chmod(path, 0o600)
        json.dump(manifest, handle)
        handle.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a private deployment-only SMTP overlay")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_overlay(args.output, mail_environment(os.environ))
