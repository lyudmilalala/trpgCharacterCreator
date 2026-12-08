"""Generate local examples through the Agent store and real export gate."""

import argparse
import base64
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("COZE_WORKSPACE_PATH", str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tools.draft_tool import get_draft, update_draft
import tools.export_sheet_tool as export_module
from tools.validate_sheet_tool import validate_sheet


def generate_examples(output_dir: Path, avatar_file: Path | None = None, avatar_dir: Path | None = None) -> None:
    """Export four stored example states locally. Updated 2026-12-02.

    Inputs: output_dir (Path), optional CoC avatar_file and avatar_dir (Path); output: None.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    for ruleset in ("coc7", "delta-green", "mothership", "dnd5e"):
        target = output_dir / f"{ruleset}.xlsx"
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite {target}")
        draft = json.loads((ROOT / "test" / "fixtures" / f"{ruleset}.json").read_text(encoding="utf-8"))
        candidate = avatar_file if ruleset == "coc7" and avatar_file else (avatar_dir / f"{ruleset}-avatar.png" if avatar_dir else None)
        if ruleset == "coc7" and not avatar_file and avatar_dir:
            candidate = avatar_dir / "chelsea-avatar.png"
        if candidate and candidate.is_file() and not (draft.get("identity") or {}).get("avatar"):
            # An input image is part of the initial Agent state, not a later generated tool call.
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(candidate.suffix.lower())
            if not mime:
                raise ValueError("Avatar must be a PNG or JPEG file")
            draft.setdefault("identity", {})["avatar"] = f"data:{mime};base64," + base64.b64encode(candidate.read_bytes()).decode("ascii")
        elif candidate and not candidate.is_file() and not (draft.get("identity") or {}).get("avatar"):
            raise FileNotFoundError(f"Avatar not found: {candidate}")
        config = {"configurable": {"thread_id": f"example-{ruleset}-{uuid.uuid4()}"}}
        update_draft.invoke({"patch_json": json.dumps({"set": draft}, ensure_ascii=False)}, config=config)
        stored = json.loads(get_draft.invoke({}, config=config))
        if stored != draft:
            raise ValueError(f"{ruleset}: stored state differs from fixture")
        validation = json.loads(validate_sheet.invoke({}, config=config))
        if not validation.get("can_export"):
            raise ValueError(f"{ruleset}: {json.dumps(validation, ensure_ascii=False)}")

        # Capture only the external upload; retain the actual validation and filler.
        def write_local(content, name, display_name):
            """Save uploaded bytes locally. Updated 2026-12-02. Inputs: bytes and names; output: JSON string."""
            target.write_bytes(content)
            return json.dumps({"ok": True, "filename": display_name}, ensure_ascii=False)

        original = export_module._upload_xlsx
        try:
            export_module._upload_xlsx = write_local
            result = json.loads(export_module.export_sheet.invoke({}, config=config))
        finally:
            export_module._upload_xlsx = original
        if not result.get("ok") or result.get("fallback"):
            raise RuntimeError(f"{ruleset}: {result}")
        print(f"{ruleset}: {target}")


def main() -> None:
    """Parse the output directory and generate examples. Updated 2026-12-02. Input: CLI arguments; output: None."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--avatar-file", type=Path, help="Confirmed CoC input avatar (PNG or JPEG)")
    parser.add_argument("--avatar-dir", type=Path, help="Directory with the four named example portraits")
    args = parser.parse_args()
    generate_examples(args.output_dir, args.avatar_file, args.avatar_dir)


if __name__ == "__main__":
    main()
