"""Cifratura dei file del personale sul disco (Fernet: AES + HMAC).

La chiave si ricava, come per i parametri segreti, da ``METODO_CHIAVE_SEGRETI`` del file .env (o dalla
``DJANGO_SECRET_KEY``) ma con un prefisso diverso: chi copia la cartella dei file, o un backup, senza il .env
non legge cedolini e documenti. Se la chiave cambia, i documenti già caricati non si leggono più.
"""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.fernet import Fernet
from django.conf import settings


def _fernet() -> Fernet:
    base = os.environ.get("METODO_CHIAVE_SEGRETI") or os.environ.get("DUMETODO_CHIAVE_SEGRETI") or settings.SECRET_KEY
    chiave = hashlib.sha256(f"metodo-personale-documenti:{base}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(chiave))


def cifra(dati: bytes) -> bytes:
    return _fernet().encrypt(dati)


def decifra(dati: bytes) -> bytes:
    return _fernet().decrypt(dati)


def impronta(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()
