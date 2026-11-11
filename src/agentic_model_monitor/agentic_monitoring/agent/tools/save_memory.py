from pathlib import Path
from ..schemas.memory_spec import IncidentMemory


def save_memory(memory: IncidentMemory):
    ROOT = Path(__file__).parent.parent.parent.parent
    path = ROOT / "artifacts" / memory.incident_id / "memory.json"
    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(
        memory.model_dump_json(indent=2),
        encoding="utf-8",
    )
    temp_path.replace(path)


def load_memory(incident_id: str) -> IncidentMemory:
    ROOT = Path(__file__).parent.parent.parent.parent
    path = ROOT / "artifacts" / incident_id / "memory.json"
    return IncidentMemory.model_validate_json(
        path.read_text(encoding="utf-8")
    )