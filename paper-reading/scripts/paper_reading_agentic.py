#!/usr/bin/env python3
"""Self-contained agentic wrapper for the paper-reading skill.

This script intentionally avoids any LLM/API client. It only performs local PDF
parsing, layout/candidate extraction, and Markdown/PDF rendering. Codex should
provide figure selection and prose in content.json.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[1]
VENDORED_REPO = SKILL_ROOT / "vendor" / "AI-paper-reading"
VENDORED_SRC = VENDORED_REPO / "src"
DEFAULT_LAYOUT_MODEL_URL = (
    "https://huggingface.co/juliozhao/DocLayout-YOLO-DocStructBench/resolve/main/"
    "doclayout_yolo_docstructbench_imgsz1024.pt"
)
DEFAULT_LAYOUT_MODEL_PATH = SKILL_ROOT / "models" / "doclayout_yolo_docstructbench_imgsz1024.pt"
OUTPUT_LENGTHS = ("short", "medium", "long")
REQUIRED_IMPORTS = [
    ("pydantic", "pydantic"),
    ("typer", "typer"),
    ("httpx", "httpx"),
    ("huggingface_hub", "huggingface-hub"),
    ("yaml", "PyYAML"),
    ("PIL", "Pillow"),
    ("fitz", "PyMuPDF"),
    ("reportlab", "reportlab"),
]
OPTIONAL_IMPORTS = [
    ("doclayout_yolo", "doclayout-yolo"),
    ("socksio", "socksio/httpx[socks]"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the self-contained paper-reading skill without LLM/API calls.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="Check whether the current Python environment can run the skill.")
    doctor.set_defaults(func=run_doctor)

    analyze = subparsers.add_parser("analyze", help="Parse PDF and build local candidate/context bundle.")
    analyze.add_argument("pdf", type=Path, help="Local PDF path.")
    analyze.add_argument("--output-dir", type=Path, default=None, help="Output directory. Defaults beside the PDF.")
    analyze.add_argument("--layout-model", default=None, help="Local DocLayout-YOLO .pt path or HF repo id.")
    analyze.add_argument("--layout-device", default=os.getenv("LAYOUT_DEVICE", "cpu"))
    analyze.add_argument("--layout-confidence", type=float, default=float(os.getenv("LAYOUT_CONFIDENCE", "0.1")))
    analyze.add_argument("--layout-imgsz", type=int, default=int(os.getenv("LAYOUT_PREDICT_IMGSZ", "1024")))
    analyze.add_argument("--render-dpi", type=int, default=150)
    analyze.add_argument("--crop-dpi", type=int, default=220)
    analyze.add_argument("--length", choices=OUTPUT_LENGTHS, default="long", help="Suggested output detail: short, medium, or long.")
    analyze.add_argument("--skip-layout", action="store_true", help="Use rule-only matching; no DocLayout-YOLO.")
    analyze.set_defaults(func=run_analyze)

    render = subparsers.add_parser("render", help="Render content.json into paper_readable.md/pdf.")
    render.add_argument("content_json", type=Path, help="Content JSON prepared by Codex.")
    render.add_argument("--length", choices=OUTPUT_LENGTHS, default=None, help="Override content_json output_length.")
    render.add_argument("--no-depth-check", action="store_true", help="Render even if content is shorter than the requested detail level.")
    render.set_defaults(func=run_render)

    download = subparsers.add_parser("download", help="Download a PDF URL to a local file.")
    download.add_argument("url")
    download.add_argument("--output", type=Path, required=True)
    download.set_defaults(func=run_download)

    download_layout = subparsers.add_parser("download-layout-model", help="Download the recommended DocLayout-YOLO weights.")
    download_layout.add_argument("--output", type=Path, default=DEFAULT_LAYOUT_MODEL_PATH)
    download_layout.add_argument("--url", default=DEFAULT_LAYOUT_MODEL_URL)
    download_layout.set_defaults(func=run_download_layout_model)

    args = parser.parse_args()
    args.func(args)


def run_doctor(args: argparse.Namespace) -> None:
    del args
    add_vendored_src_to_path()
    missing_required = [package for module, package in REQUIRED_IMPORTS if importlib.util.find_spec(module) is None]
    missing_optional = [package for module, package in OPTIONAL_IMPORTS if importlib.util.find_spec(module) is None]
    vendored_ok = (VENDORED_SRC / "paper_reading").is_dir()
    try:
        import paper_reading  # noqa: F401

        paper_reading_ok = True
    except Exception:
        paper_reading_ok = False

    result = {
        "python": sys.executable,
        "skill_root": str(SKILL_ROOT),
        "vendored_source": str(VENDORED_SRC),
        "vendored_source_ok": vendored_ok,
        "paper_reading_import_ok": paper_reading_ok,
        "missing_required": missing_required,
        "missing_optional": missing_optional,
        "ready": vendored_ok and paper_reading_ok and not missing_required,
        "suggested_conda_create": "conda create -y -n paper-reading-skill python=3.11 pip",
        "suggested_pip_install": (
            'conda run -n paper-reading-skill python -m pip install "pydantic>=2,<3" '
            '"typer>=0.19,<1" "httpx[socks]>=0.27,<1" "huggingface-hub>=0.25,<1" '
            '"PyYAML>=6,<7" "Pillow>=10,<12" "PyMuPDF>=1.24,<2" '
            '"doclayout-yolo>=0.0.4,<1" "reportlab>=4,<5"'
        ),
        "layout_model_path": str(DEFAULT_LAYOUT_MODEL_PATH),
        "layout_model_exists": DEFAULT_LAYOUT_MODEL_PATH.exists(),
        "suggested_layout_model_download": (
            f"python {SKILL_ROOT / 'scripts' / 'paper_reading_agentic.py'} "
            f"download-layout-model --output {DEFAULT_LAYOUT_MODEL_PATH}"
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ready"]:
        raise SystemExit(1)


def run_download(args: argparse.Namespace) -> None:
    args.output = args.output.expanduser().resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(args.url, headers={"User-Agent": "paper-reading-skill/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        args.output.write_bytes(response.read())
    print(args.output)


def run_download_layout_model(args: argparse.Namespace) -> None:
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(args.url, headers={"User-Agent": "paper-reading-skill/1.0"})
    with urllib.request.urlopen(request, timeout=600) as response:
        with output.open("wb") as handle:
            shutil.copyfileobj(response, handle)
    print(output)


def run_analyze(args: argparse.Namespace) -> None:
    add_vendored_src_to_path()

    from paper_reading.models import BoundingBox, FigureCandidate, FigureMatchOption, LayoutRegion
    from paper_reading.pipeline.layout import LayoutDetector
    from paper_reading.pipeline.matcher import FigureMatcher, normalize_figure_id
    from paper_reading.pipeline.parser import PDFParser
    from paper_reading.utils import dump_json, dump_model_json, dump_models_json, ensure_dir, truncate_text

    pdf_path = args.pdf.expanduser().resolve()
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")

    output_dir = args.output_dir.expanduser().resolve() if args.output_dir else default_output_dir(pdf_path)
    output_dir = ensure_dir(output_dir)
    artifacts_dir = ensure_dir(output_dir / "artifacts")
    figures_dir = ensure_dir(artifacts_dir / "figures")
    layout_dir = ensure_dir(artifacts_dir / "layout")

    parser = PDFParser(render_dpi=args.render_dpi)
    parsed_paper = parser.parse(pdf_path, artifacts_dir)
    dump_model_json(artifacts_dir / "metadata.json", parsed_paper.metadata)
    dump_model_json(artifacts_dir / "parsed_paper.json", parsed_paper)
    dump_models_json(artifacts_dir / "paper_blocks.json", [block for page in parsed_paper.pages for block in page.text_blocks])

    warnings: list[str] = []
    layout_by_page: dict[int, list[LayoutRegion]] = {}
    layout_model = args.layout_model or os.getenv("LAYOUT_MODEL_PATH", "")
    if not layout_model and DEFAULT_LAYOUT_MODEL_PATH.exists():
        layout_model = str(DEFAULT_LAYOUT_MODEL_PATH)
    detector = None
    if not args.skip_layout and layout_model:
        try:
            detector = LayoutDetector(
                model_path=layout_model,
                confidence=args.layout_confidence,
                device=args.layout_device,
                predict_imgsz=args.layout_imgsz,
            )
        except Exception as exc:
            warnings.append(f"Layout detector unavailable; using rule-only matching: {exc}")
    elif not args.skip_layout:
        warnings.append("LAYOUT_MODEL_PATH is not set; using rule-only matching.")

    if detector is not None:
        for page in parsed_paper.pages:
            try:
                regions = detector.detect(
                    Path(page.rendered_image_path),
                    page.page,
                    page_width=page.width,
                    page_height=page.height,
                )
            except Exception as exc:
                warnings.append(f"Page {page.page} layout failed; using no layout regions: {exc}")
                regions = []
            layout_by_page[page.page] = regions
            dump_models_json(layout_dir / f"page_{page.page:03d}.json", regions)
    else:
        for page in parsed_paper.pages:
            layout_by_page[page.page] = []
            dump_models_json(layout_dir / f"page_{page.page:03d}.json", [])

    matcher = FigureMatcher(crop_dpi=args.crop_dpi)
    candidates = matcher.build_candidates(parsed_paper, layout_by_page, figures_dir)
    candidates = _filter_candidates_to_body(candidates, _build_body_page_limits(parsed_paper))
    if not candidates:
        fallback_candidates = build_caption_page_fallback_candidates(
            parsed_paper=parsed_paper,
            figures_dir=figures_dir,
            bounding_box_cls=BoundingBox,
            candidate_cls=FigureCandidate,
            option_cls=FigureMatchOption,
            normalize_figure_id=normalize_figure_id,
        )
        if fallback_candidates:
            candidates = _filter_candidates_to_body(fallback_candidates, _build_body_page_limits(parsed_paper))
            warnings.append(
                "No candidates from layout/rule matcher; built fallback candidates by cropping rendered pages around figure/table captions."
            )
        else:
            warnings.append(
                "No figure/table candidates found. Inspect artifacts/page_images manually and create candidates from important pages if needed."
            )
    dump_models_json(artifacts_dir / "figure_candidates.json", candidates)

    body_text = _build_body_text(parsed_paper)
    paper_context = _build_paper_context(parsed_paper, body_text)
    analysis = {
        "skill_root": str(SKILL_ROOT),
        "pdf_path": str(pdf_path),
        "output_dir": str(output_dir),
        "artifact_dir": str(artifacts_dir),
        "title": parsed_paper.metadata.title,
        "abstract": parsed_paper.metadata.abstract,
        "page_count": len(parsed_paper.pages),
        "candidate_count": len(candidates),
        "suggested_output_length": args.length,
        "suggested_max_figures": max_figures_for_length(args.length),
        "detail_profile": detail_profile(args.length),
        "warnings": warnings,
    }
    dump_json(artifacts_dir / "agentic_analysis.json", analysis)
    (artifacts_dir / "paper_context.txt").write_text(paper_context, encoding="utf-8")
    (artifacts_dir / "body_text.txt").write_text(body_text, encoding="utf-8")
    (artifacts_dir / "full_text.txt").write_text(parsed_paper.full_text, encoding="utf-8")
    (output_dir / "paper_reading_context.md").write_text(
        build_context_markdown(analysis, parsed_paper, body_text, paper_context, candidates, truncate_text),
        encoding="utf-8",
    )

    print(json.dumps(analysis, ensure_ascii=False, indent=2))
    print(f"Context: {output_dir / 'paper_reading_context.md'}")
    print(f"Candidates: {artifacts_dir / 'figure_candidates.json'}")


def run_render(args: argparse.Namespace) -> None:
    add_vendored_src_to_path()

    from paper_reading.models import FigureCandidate
    from paper_reading.pipeline.pdf_exporter import MarkdownPdfExporter

    content_path = args.content_json.expanduser().resolve()
    content = json.loads(content_path.read_text(encoding="utf-8"))
    output_length = args.length or content.get("output_length", "long")
    if output_length not in OUTPUT_LENGTHS:
        raise SystemExit(f"Invalid output_length: {output_length}. Expected one of: {', '.join(OUTPUT_LENGTHS)}")
    output_dir = Path(content["output_dir"]).expanduser().resolve()
    artifacts_dir = output_dir / "artifacts"
    candidates_path = artifacts_dir / "figure_candidates.json"
    if not candidates_path.exists():
        raise SystemExit(f"Missing candidates file: {candidates_path}")

    candidates = [FigureCandidate.model_validate(item) for item in json.loads(candidates_path.read_text(encoding="utf-8"))]
    candidate_map = {item.normalized_id: item for item in candidates}
    selected_specs = content["selected_figures"]
    ordered_candidates: list[FigureCandidate] = []

    for spec in selected_specs:
        figure_id = spec["normalized_id"]
        if figure_id not in candidate_map:
            raise SystemExit(f"Selected figure not found in candidates: {figure_id}")
        ordered_candidates.append(candidate_map[figure_id])

    metadata = json.loads((artifacts_dir / "metadata.json").read_text(encoding="utf-8"))
    if not args.no_depth_check:
        validate_content_depth(content, output_length, selected_specs)

    output_dir.mkdir(parents=True, exist_ok=True)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(content_path, artifacts_dir / "agentic_content.json")
    markdown = build_agentic_markdown(
        content=content,
        metadata=metadata,
        selected_specs=selected_specs,
        ordered_candidates=ordered_candidates,
        candidate_map=candidate_map,
        output_dir=output_dir,
    )
    markdown_path = output_dir / "paper_readable.md"
    pdf_path = output_dir / "paper_readable.pdf"
    markdown_path.write_text(markdown, encoding="utf-8")
    MarkdownPdfExporter().export(markdown_path, pdf_path)

    print(json.dumps({"markdown_path": str(markdown_path), "pdf_path": str(pdf_path)}, ensure_ascii=False, indent=2))


def add_vendored_src_to_path() -> None:
    if not (VENDORED_SRC / "paper_reading").is_dir():
        raise SystemExit(f"Bundled source missing: {VENDORED_SRC / 'paper_reading'}")
    src = str(VENDORED_SRC)
    if src not in sys.path:
        sys.path.insert(0, src)


BACK_MATTER_HEADING_PATTERN = re.compile(
    r"(?im)^\s*(?:\d+\.?\s*)?(references?|bibliography|appendix|appendices|supplementary(?: material)?|acknowledg(?:e)?ments?)\s*$"
)
SECTION_HEADING_PATTERN = re.compile(
    r"(?im)^\s*(?:\d+(?:\.\d+)*)?\.?\s*(introduction|related work|background|preliminaries|method(?:ology)?|approach|framework|model|architecture|data engine|dataset|experiments?|evaluation|results?|ablation|analysis|discussion|conclusion[s]?)\s*$"
)


def _build_body_text(parsed_paper: Any) -> str:
    parts: list[str] = []
    for page in parsed_paper.pages:
        page_text = _strip_back_matter_from_page(page.text)
        if page_text:
            parts.append(f"[第{page.page}页]\n{page_text}")
        if _page_starts_back_matter(page.text):
            break
    return "\n\n".join(part for part in parts if part.strip())


def _build_paper_context(parsed_paper: Any, body_text: str) -> str:
    section_context = _build_section_context(body_text)
    heading_parts = _collect_heading_snippets(parsed_paper)
    parts: list[str] = []
    if body_text.strip():
        parts.append("[全文正文（已去除参考文献和附录）]\n" + truncate_text_local(body_text, 32000))
    if section_context.strip():
        parts.append("[重点章节摘录]\n" + section_context)
    if heading_parts:
        parts.append("[章节标题]\n" + "\n".join(heading_parts))
    return "\n\n".join(part for part in parts if part.strip())


def _collect_heading_snippets(parsed_paper: Any) -> list[str]:
    headings: list[str] = []
    for page in parsed_paper.pages:
        for block in page.text_blocks:
            text = block.text.replace("\n", " ").strip()
            if not text or len(text) > 80:
                continue
            if block.font_size is not None and block.font_size >= 11.0:
                headings.append(f"第{page.page}页 {text}")
            elif text[:2].isdigit() and "." in text[:5]:
                headings.append(f"第{page.page}页 {text}")
        if len(headings) >= 20:
            break
    return headings[:20]


def _page_starts_back_matter(page_text: str) -> bool:
    return BACK_MATTER_HEADING_PATTERN.search(page_text) is not None


def _strip_back_matter_from_page(page_text: str) -> str:
    match = BACK_MATTER_HEADING_PATTERN.search(page_text)
    if match is None:
        return page_text.strip()
    return page_text[: match.start()].strip()


def _build_section_context(body_text: str) -> str:
    sections = _extract_section_snippets(body_text)
    parts: list[str] = []
    for label, content in sections:
        if content:
            parts.append(f"[{label}]\n{content}")
    return "\n\n".join(parts)


def _build_body_page_limits(parsed_paper: Any) -> dict[int, float]:
    limits: dict[int, float] = {}
    for page in parsed_paper.pages:
        cutoff_y = page.height
        for block in page.text_blocks:
            if BACK_MATTER_HEADING_PATTERN.search(block.text.strip()):
                cutoff_y = min(cutoff_y, block.bbox.y0)
        limits[page.page] = cutoff_y
        if _page_starts_back_matter(page.text):
            break
    return limits


def _filter_candidates_to_body(candidates: list[Any], body_page_limits: dict[int, float]) -> list[Any]:
    filtered: list[Any] = []
    for candidate in candidates:
        cutoff_y = body_page_limits.get(candidate.page)
        if cutoff_y is None:
            continue
        if candidate.caption_bbox.y0 >= cutoff_y or candidate.figure_bbox.y0 >= cutoff_y:
            continue
        filtered.append(candidate)
    return filtered


def _extract_section_snippets(body_text: str) -> list[tuple[str, str]]:
    normalized = body_text.strip()
    if not normalized:
        return []

    heading_matches = list(SECTION_HEADING_PATTERN.finditer(normalized))
    sections: list[tuple[str, str]] = []
    section_specs = [
        ("Introduction", ("introduction", "background", "preliminaries")),
        ("Method", ("method", "methodology", "approach", "framework", "model", "architecture", "data engine", "dataset")),
        ("Experiment", ("experiment", "evaluation", "result", "ablation", "analysis")),
    ]

    for label, keywords in section_specs:
        snippet = _extract_section_by_keywords(normalized, heading_matches, keywords)
        if snippet:
            sections.append((label, truncate_text_local(snippet, 9000)))
    return sections


def _extract_section_by_keywords(
    text: str,
    heading_matches: list[re.Match[str]],
    keywords: tuple[str, ...],
) -> str:
    lowered_keywords = tuple(keyword.lower() for keyword in keywords)
    for index, match in enumerate(heading_matches):
        heading = match.group(1).lower()
        if not any(keyword in heading for keyword in lowered_keywords):
            continue
        start = match.start()
        end = heading_matches[index + 1].start() if index + 1 < len(heading_matches) else len(text)
        return text[start:end].strip()

    lower_text = text.lower()
    for keyword in lowered_keywords:
        position = lower_text.find(keyword)
        if position != -1:
            return text[position : position + 9000].strip()
    return ""


def truncate_text_local(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n...[truncated]"


def default_output_dir(pdf_path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d%H%M")
    base = pdf_path.stem.strip() or "paper"
    candidate = pdf_path.parent / f"{base}-{stamp}"
    if not candidate.exists():
        return candidate
    for index in range(2, 1000):
        next_candidate = candidate.with_name(f"{candidate.name}-{index}")
        if not next_candidate.exists():
            return next_candidate
    raise SystemExit(f"Too many output directory collisions under {pdf_path.parent}")


def max_figures_for_length(output_length: str) -> int:
    if output_length == "short":
        return 1
    if output_length == "medium":
        return 3
    return 5


def detail_profile(output_length: str) -> dict[str, int | str]:
    if output_length == "short":
        return {
            "target_sections": "3-4",
            "target_body_chars": 2500,
            "minimum_body_chars": 1400,
            "target_figure_analysis_chars": 220,
            "max_figures": 1,
        }
    if output_length == "medium":
        return {
            "target_sections": "4-6",
            "target_body_chars": 5000,
            "minimum_body_chars": 3000,
            "target_figure_analysis_chars": 380,
            "max_figures": 3,
        }
    return {
        "target_sections": "6-8",
        "target_body_chars": 9000,
        "minimum_body_chars": 6500,
        "target_figure_analysis_chars": 650,
        "max_figures": 5,
    }


def validate_content_depth(content: dict[str, Any], output_length: str, selected_specs: list[dict[str, Any]]) -> None:
    profile = detail_profile(output_length)
    sections = content.get("sections")
    section_count = len(sections) if isinstance(sections, list) else 0
    content_chars = count_content_chars(content)
    min_chars = int(profile["minimum_body_chars"])
    issues: list[str] = []

    if output_length == "long":
        if section_count < 5:
            issues.append("long output requires at least 5 explicit `sections` entries in content.json.")
        if content_chars < min_chars:
            issues.append(f"long output content is too short: {content_chars} chars; expected at least {min_chars}.")
    elif output_length == "medium" and content_chars < min_chars:
        issues.append(f"medium output content is too short: {content_chars} chars; expected at least {min_chars}.")

    min_figure_chars = int(profile["target_figure_analysis_chars"]) // 2
    for spec in selected_specs:
        figure_id = str(spec.get("normalized_id", "<unknown>"))
        figure_chars = count_content_chars(spec)
        if output_length == "long" and figure_chars < min_figure_chars:
            issues.append(f"{figure_id} analysis is too short: {figure_chars} chars; expected at least {min_figure_chars}.")

    if issues:
        formatted = "\n- ".join(issues)
        raise SystemExit(
            "Content is too brief for the requested detail level. Revise content.json before rendering, "
            "or pass --no-depth-check for an intentional brief output.\n"
            f"- {formatted}"
        )


def count_content_chars(value: Any) -> int:
    if isinstance(value, str):
        return len(value.strip())
    if isinstance(value, dict):
        ignored = {"output_dir", "image_path", "normalized_id", "role", "content_focus", "output_length"}
        return sum(count_content_chars(item) for key, item in value.items() if key not in ignored)
    if isinstance(value, list):
        return sum(count_content_chars(item) for item in value)
    return 0


def build_agentic_markdown(
    *,
    content: dict[str, Any],
    metadata: dict[str, Any],
    selected_specs: list[dict[str, Any]],
    ordered_candidates: list[Any],
    candidate_map: dict[str, Any],
    output_dir: Path,
) -> str:
    title = metadata.get("title") or content.get("title") or "Untitled Paper"
    title_translation = str(content.get("title_translation", "")).strip()
    summary = str(content.get("one_sentence_summary", "")).strip()
    spec_by_id = {str(spec["normalized_id"]): spec for spec in selected_specs}
    rendered_figures: set[str] = set()
    lines = [f"# {title}", ""]
    if title_translation:
        lines.extend([title_translation, ""])
    if summary:
        lines.extend([f"> 导读摘要：{summary}", ""])

    sections = content.get("sections")
    if isinstance(sections, list) and sections:
        for index, section in enumerate(sections, start=1):
            if not isinstance(section, dict):
                continue
            heading = str(section.get("title") or f"第 {index} 部分").strip()
            lines.extend([f"## {heading}", ""])
            append_paragraphs(lines, section_paragraphs(section))
            for figure_item in section_figure_items(section):
                figure_id = figure_item["normalized_id"] if isinstance(figure_item, dict) else str(figure_item)
                if not figure_id:
                    continue
                render_figure_block(
                    lines=lines,
                    figure_id=figure_id,
                    spec={**spec_by_id.get(figure_id, {}), **figure_item} if isinstance(figure_item, dict) else spec_by_id.get(figure_id, {}),
                    candidate_map=candidate_map,
                    output_dir=output_dir,
                    rendered_figures=rendered_figures,
                )
    else:
        fallback_sections = [
            ("研究背景与问题定义", content.get("motivation", "")),
            ("核心方法与技术路线", content.get("method_core", "")),
            ("实验设计、结果与证据", content.get("result_summary", "")),
        ]
        for heading, body in fallback_sections:
            paragraphs = normalize_paragraphs(body)
            if not paragraphs:
                continue
            lines.extend([f"## {heading}", ""])
            append_paragraphs(lines, paragraphs)

    remaining_figures = [candidate.normalized_id for candidate in ordered_candidates if candidate.normalized_id not in rendered_figures]
    if remaining_figures:
        lines.extend(["## 关键图表精读", ""])
        for figure_id in remaining_figures:
            render_figure_block(
                lines=lines,
                figure_id=figure_id,
                spec=spec_by_id.get(figure_id, {}),
                candidate_map=candidate_map,
                output_dir=output_dir,
                rendered_figures=rendered_figures,
            )

    takeaways = content.get("takeaways", [])
    if isinstance(takeaways, list) and takeaways:
        lines.extend(["## 读者应记住的结论", ""])
        for item in takeaways:
            text = str(item).strip()
            if text:
                lines.append(f"- {text}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def section_paragraphs(section: dict[str, Any]) -> list[str]:
    for key in ("paragraphs", "body", "analysis", "content"):
        if key in section:
            return normalize_paragraphs(section[key])
    return []


def section_figure_items(section: dict[str, Any]) -> list[Any]:
    items: list[Any] = []
    figures = section.get("figures", [])
    if isinstance(figures, list):
        items.extend(figures)
    figure_ids = section.get("figure_ids", [])
    if isinstance(figure_ids, list):
        items.extend(figure_ids)
    return items


def normalize_paragraphs(value: Any) -> list[str]:
    if isinstance(value, str):
        return [part.strip() for part in value.split("\n\n") if part.strip()]
    if isinstance(value, list):
        paragraphs: list[str] = []
        for item in value:
            paragraphs.extend(normalize_paragraphs(item))
        return paragraphs
    if isinstance(value, dict):
        return normalize_paragraphs(value.get("paragraphs") or value.get("body") or value.get("analysis") or "")
    return []


def append_paragraphs(lines: list[str], paragraphs: list[str]) -> None:
    for paragraph in paragraphs:
        text = paragraph.strip()
        if text:
            lines.extend([text, ""])


def render_figure_block(
    *,
    lines: list[str],
    figure_id: str,
    spec: dict[str, Any],
    candidate_map: dict[str, Any],
    output_dir: Path,
    rendered_figures: set[str],
) -> None:
    if figure_id in rendered_figures:
        return
    if figure_id not in candidate_map:
        raise SystemExit(f"Figure referenced in content sections is not in figure_candidates.json: {figure_id}")

    candidate = candidate_map[figure_id]
    image_path = relative_markdown_path(Path(candidate.image_path), output_dir)
    title = str(spec.get("title") or figure_id).strip()
    lines.extend([f"![{figure_id}]({image_path})", ""])
    if title and title != figure_id:
        lines.extend([f"**{figure_id}：{title}**", ""])

    explicit_paragraphs = normalize_paragraphs(spec.get("paragraphs") or spec.get("analysis") or "")
    if explicit_paragraphs:
        append_paragraphs(lines, explicit_paragraphs)
    else:
        labeled_fields = [
            ("图中展示了什么", spec.get("what_it_shows", "")),
            ("应该怎样读这张图", spec.get("how_to_read", "")),
            ("它为什么重要", spec.get("why_it_matters", "")),
            ("读者应带走什么", spec.get("reader_takeaway", "")),
        ]
        for label, value in labeled_fields:
            paragraphs = normalize_paragraphs(value)
            for paragraph in paragraphs:
                lines.extend([f"**{label}：**{paragraph}", ""])
    rendered_figures.add(figure_id)


def relative_markdown_path(path: Path, output_dir: Path) -> str:
    resolved = path.expanduser().resolve()
    try:
        return resolved.relative_to(output_dir).as_posix()
    except ValueError:
        return os.path.relpath(resolved, output_dir).replace(os.sep, "/")


def build_caption_page_fallback_candidates(
    *,
    parsed_paper: Any,
    figures_dir: Path,
    bounding_box_cls: Any,
    candidate_cls: Any,
    option_cls: Any,
    normalize_figure_id: Any,
) -> list[Any]:
    """Build coarse figure candidates by cropping rendered pages around captions.

    This is a rescue path for PDFs where PyMuPDF image blocks and layout regions
    do not expose useful figure boxes. It is intentionally conservative: crops
    include the visible figure/table and its caption, and Codex can later inspect
    the images before selecting final figures.
    """
    try:
        from PIL import Image
    except ImportError:
        return []

    figures_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[Any] = []
    seen: set[str] = set()
    for page in parsed_paper.pages:
        page_image_path = Path(page.rendered_image_path)
        if not page_image_path.exists():
            continue
        with Image.open(page_image_path) as image:
            image_width, image_height = image.size
            for block in page.text_blocks:
                raw_text = block.text.replace("\n", " ").strip()
                if not looks_like_caption(raw_text):
                    continue
                normalized_id = normalize_figure_id(raw_text)
                if normalized_id is None or normalized_id in seen:
                    continue
                crop_pdf_bbox = estimate_caption_crop_bbox(block.bbox, page.width, page.height)
                crop_px_bbox = pdf_bbox_to_pixel_bbox(crop_pdf_bbox, page.width, page.height, image_width, image_height)
                if crop_px_bbox[2] - crop_px_bbox[0] < 80 or crop_px_bbox[3] - crop_px_bbox[1] < 80:
                    continue
                target = figures_dir / f"{normalized_id}.png"
                image.crop(crop_px_bbox).save(target)
                option = option_cls(
                    normalized_id=normalized_id,
                    page=page.page,
                    caption_text=raw_text,
                    caption_bbox=block.bbox,
                    candidate_bbox=crop_pdf_bbox,
                    score=0.55,
                    source="rule_only",
                )
                candidates.append(
                    candidate_cls(
                        normalized_id=normalized_id,
                        page=page.page,
                        caption_text=raw_text,
                        caption_bbox=block.bbox,
                        figure_bbox=crop_pdf_bbox,
                        image_path=str(target),
                        match_score=0.55,
                        source="rule_only",
                        match_options=[option],
                    )
                )
                seen.add(normalized_id)
    candidates.sort(key=lambda item: (item.page, item.normalized_id))
    return candidates


def looks_like_caption(text: str) -> bool:
    lowered = text.lower().lstrip()
    return lowered.startswith(("fig.", "fig ", "figure ", "table ")) or lowered.startswith("table.")


def estimate_caption_crop_bbox(caption_bbox: Any, page_width: float, page_height: float) -> Any:
    margin_x = max(28.0, page_width * 0.045)
    top_margin = max(34.0, page_height * 0.045)
    bottom_margin = max(34.0, page_height * 0.045)
    caption_y0 = float(caption_bbox.y0)
    caption_y1 = float(caption_bbox.y1)

    if caption_y0 > page_height * 0.22:
        crop_height_above_caption = min(page_height * 0.55, max(180.0, caption_y0 - top_margin))
        y0 = max(top_margin, caption_y0 - crop_height_above_caption)
        y1 = min(page_height - bottom_margin, caption_y1 + max(24.0, page_height * 0.03))
    else:
        y0 = max(top_margin, caption_y0 - max(18.0, page_height * 0.02))
        y1 = min(page_height - bottom_margin, caption_y1 + page_height * 0.35)

    return type(caption_bbox)(
        x0=margin_x,
        y0=y0,
        x1=page_width - margin_x,
        y1=max(y1, y0 + 90.0),
    )


def pdf_bbox_to_pixel_bbox(pdf_bbox: Any, page_width: float, page_height: float, image_width: int, image_height: int) -> tuple[int, int, int, int]:
    scale_x = image_width / float(page_width or 1)
    scale_y = image_height / float(page_height or 1)
    x0 = max(0, int(pdf_bbox.x0 * scale_x))
    y0 = max(0, int(pdf_bbox.y0 * scale_y))
    x1 = min(image_width, int(pdf_bbox.x1 * scale_x))
    y1 = min(image_height, int(pdf_bbox.y1 * scale_y))
    return (x0, y0, x1, y1)


def build_context_markdown(
    analysis: dict[str, Any],
    parsed_paper: Any,
    body_text: str,
    paper_context: str,
    candidates: list[Any],
    truncate_text: Any,
) -> str:
    lines = [
        f"# {analysis['title'] or 'Untitled Paper'}",
        "",
        f"- PDF: `{analysis['pdf_path']}`",
        f"- Output dir: `{analysis['output_dir']}`",
        f"- Artifacts: `{analysis['artifact_dir']}`",
        f"- Body text: `{Path(analysis['artifact_dir']) / 'body_text.txt'}`",
        f"- Full text: `{Path(analysis['artifact_dir']) / 'full_text.txt'}`",
        f"- Pages: {analysis['page_count']}",
        f"- Candidates: {analysis['candidate_count']}",
        f"- Suggested output length: {analysis.get('suggested_output_length', 'long')}",
        f"- Suggested max figures: {analysis.get('suggested_max_figures', 5)}",
        "",
    ]
    profile = analysis.get("detail_profile")
    if profile:
        lines.extend(
            [
                "## Detail Profile",
                "",
                f"- Target sections: {profile.get('target_sections')}",
                f"- Target body characters: {profile.get('target_body_chars')}",
                f"- Minimum body characters: {profile.get('minimum_body_chars')}",
                f"- Target figure analysis characters: {profile.get('target_figure_analysis_chars')}",
                f"- Max figures: {profile.get('max_figures')}",
                "",
            ]
        )
    if analysis["abstract"]:
        lines.extend(["## Abstract", "", truncate_text(analysis["abstract"], 2500), ""])
    if analysis["warnings"]:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {warning}" for warning in analysis["warnings"])
        lines.append("")
    lines.extend(["## Candidate Figures And Tables", ""])
    for item in candidates:
        lines.extend(
            [
                f"### {item.normalized_id} (page {item.page}, score {item.match_score}, {item.source})",
                "",
                f"Image: `{item.image_path}`",
                "",
                truncate_text(item.caption_text.replace("\n", " "), 1200),
                "",
            ]
        )
    output_length = analysis.get("suggested_output_length", "long")
    context_limit = {"short": 16000, "medium": 30000, "long": 52000}.get(output_length, 52000)
    lines.extend(["## Paper Context", "", truncate_text(paper_context or body_text or parsed_paper.full_text, context_limit), ""])
    return "\n".join(lines)


if __name__ == "__main__":
    main()
