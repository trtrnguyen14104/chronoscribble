"""Install the public multilingual E5 ONNX model into a local workspace."""

import argparse
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen


MODEL = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {
    "tokenizer.json": ("tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    "model.onnx": ("onnx/model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
}


def install(workspace):
    target = workspace / "models" / "multilingual-e5-small"
    target.mkdir(parents=True, exist_ok=True)
    for name, (path, digest) in FILES.items():
        destination = target / name
        if destination.is_file():
            with destination.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() == digest:
                    continue
        with NamedTemporaryFile(dir=target, delete=False) as pending:
            temporary = Path(pending.name)
        try:
            checksum = hashlib.sha256()
            with urlopen(f"{MODEL}/{path}", timeout=45) as response, temporary.open("wb") as file:
                while block := response.read(1024 * 1024):
                    checksum.update(block)
                    file.write(block)
            if checksum.hexdigest() != digest:
                raise ValueError(f"Checksum mismatch for {name}.")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(".chronoscribble-python"))
    print(install(parser.parse_args().workspace))
