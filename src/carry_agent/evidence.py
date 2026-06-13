from pathlib import Path

from pydantic import BaseModel


def append_jsonl(path: Path, records: list[BaseModel]) -> None:
    if not records:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(record.model_dump_json())
            handle.write("\n")

