"""Var uppladdade filer (CV, personligt brev) sparas.

Lokalt:  på disk i UPLOAD_DIR (en Docker-volym).
I Azure: i Blob Storage. Appen loggar in med sin Managed Identity,
         så det finns ingen lagringsnyckel någonstans i koden eller i miljön.
"""
import os
import uuid
from pathlib import Path

ALLOWED = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".txt": "text/plain",
}
MAX_BYTES = 5 * 1024 * 1024
# Första bytes i filen, så att en .exe inte kan döpas om till .pdf.
MAGIC = {
    ".pdf": [b"%PDF"],
    ".docx": [b"PK\x03\x04"],
    ".odt": [b"PK\x03\x04"],
    ".doc": [b"\xd0\xcf\x11\xe0"],
}


class UploadError(Exception):
    """Fel som visas för användaren."""


def check(filename, data):
    """Returnerar (filändelse, content-type) eller kastar UploadError."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise UploadError("Bara PDF, Word (.docx/.doc), .odt och .txt går att ladda upp.")
    if not data:
        raise UploadError("Filen är tom.")
    if len(data) > MAX_BYTES:
        raise UploadError("Filen är för stor. Max 5 MB.")
    if ext in MAGIC and not any(data.startswith(m) for m in MAGIC[ext]):
        raise UploadError("Filen ser inte ut att vara en riktig " + ext + "-fil.")
    return ext, ALLOWED[ext]


def new_blob_name(ext):
    # Slumpat namn: användarens filnamn hamnar aldrig i en sökväg.
    return f"{uuid.uuid4().hex}{ext}"


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, name):
        path = (self.root / name).resolve()
        if path.parent != self.root.resolve():
            raise ValueError("Ogiltigt filnamn")
        return path

    def save(self, name, data, content_type):
        self._path(name).write_bytes(data)

    def load(self, name):
        return self._path(name).read_bytes()

    def delete(self, name):
        self._path(name).unlink(missing_ok=True)

    def healthy(self):
        return self.root.is_dir()


class BlobStorage:
    def __init__(self, account_url, container):
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        # AZURE_CLIENT_ID talar om vilken Managed Identity som ska användas.
        credential = DefaultAzureCredential()
        self.container = BlobServiceClient(account_url, credential=credential).get_container_client(container)

    def save(self, name, data, content_type):
        from azure.storage.blob import ContentSettings

        self.container.upload_blob(
            name, data, overwrite=False, content_settings=ContentSettings(content_type=content_type)
        )

    def load(self, name):
        return self.container.download_blob(name).readall()

    def delete(self, name):
        self.container.delete_blob(name, delete_snapshots="include")

    def healthy(self):
        return self.container.exists()


def from_env():
    account_url = os.environ.get("BLOB_ACCOUNT_URL")
    if account_url:
        return BlobStorage(account_url, os.environ.get("BLOB_CONTAINER", "documents"))
    return LocalStorage(os.environ.get("UPLOAD_DIR", "/data/uploads"))
