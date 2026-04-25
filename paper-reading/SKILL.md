---
name: paper-reading
description: Create detailed Chinese paper-reading reports from AI research paper PDFs using only the self-contained files bundled in this skill. Use when the user gives Codex a paper PDF path or URL and wants `paper_readable.md` and `paper_readable.pdf`; local PDF/layout/cropping/export work is done by bundled code, while API/LLM reasoning is handled by Codex itself rather than by user-provided API keys or repository API calls.
---

# Paper Reading

## Purpose

Turn an AI paper PDF into a detailed Chinese reading report:

- `paper_readable.md`
- `paper_readable.pdf`
- an `artifacts/` directory with parsed text, candidate figures/tables, cropped images, and the content JSON used for rendering

This skill is self-contained. Do not depend on the current working directory or an external checkout of `AI-paper-reading`. Use the vendored code under `vendor/AI-paper-reading/src/paper_reading` through `scripts/paper_reading_agentic.py`.

The original project was designed as an API-based pipeline. This skill must not ask the user to add an API key and must not use repository code to call an LLM API. Run local PDF/layout/cropping/export code only; use Codex's own reasoning to choose figures, explain them, and write the final content.

## Report Standard

The report is not a brief recap. It should help the user understand the paper's core content without having to read the full paper first. Write explanatory synthesis: identify the problem, reconstruct the method, explain why design choices matter, interpret experiments, and connect figures/tables back to the paper's claims.

For default `long` output:

- target 6-8 substantive sections and about 9,000 Chinese characters when the paper has enough material;
- minimum acceptable body depth is about 6,500 Chinese characters, excluding file paths and metadata;
- every major section should have multiple paragraphs, not one compressed sentence;
- cover motivation, task definition, assumptions, method pipeline, key mechanisms, training/data/evaluation setup when present, main results, limitations, and practical implications;
- explain each selected figure/table in enough detail that a reader can understand what to look at, how to read it, what claim it supports, and what conclusion should be drawn;
- do not simply translate the abstract, dump captions, or list isolated bullet points.

The render command performs a depth check for `long`; if `content.json` is obviously too short, revise the content before rendering instead of bypassing the check.

## Detail Level

The output detail level is independent of DocLayout-YOLO. YOLO only improves figure/table detection; `output_length` controls figure count, prose depth, renderer behavior, and depth checks.

Infer the detail level from the user's natural language:

- `short`: "简略", "简单", "快速", "概览", "短一点", "brief", "concise"
- `medium`: "一般", "适中", "中等", "默认长度", "normal", "medium"
- `long`: "详细", "深入", "完整", "展开", "多讲一些", "detail", "comprehensive"

If the user does not specify detail, default to `long`.

Use the same value in analysis and content:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py analyze /path/to/paper.pdf --length long
```

```json
"output_length": "long"
```

`short` usually selects 1 figure, `medium` selects up to 3, and `long` selects up to 5. If fewer useful candidates exist, select fewer rather than padding with weak figures. Even without YOLO weights, the detail option still applies to writing depth and report structure.

## Environment Check

Before running analysis, check whether a usable environment exists:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py doctor
```

If dependencies are missing, tell the user the environment is not ready and propose:

```bash
conda create -y -n paper-reading-skill python=3.11 pip
conda run -n paper-reading-skill python -m pip install "pydantic>=2,<3" "typer>=0.19,<1" "httpx[socks]>=0.27,<1" "huggingface-hub>=0.25,<1" "PyYAML>=6,<7" "Pillow>=10,<12" "PyMuPDF>=1.24,<2" "doclayout-yolo>=0.0.4,<1" "reportlab>=4,<5"
```

Only create or modify a conda environment after the user agrees. If an existing environment works, use it; `ai-paper-reading` is acceptable if it has the required dependencies.

## Layout Model

For best figure/table detection, use DocLayout-YOLO weights. If `doctor` reports no bundled layout model and `LAYOUT_MODEL_PATH` is not set, tell the user that the skill can still run with fallback crops, but quality is better with the layout model. Offer this command and run it only after the user agrees:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py download-layout-model
```

This downloads the recommended weight file to:

```text
~/.codex/skills/paper-reading/models/doclayout_yolo_docstructbench_imgsz1024.pt
```

After it exists, `analyze` automatically uses it. The user can also pass a custom model path:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py analyze /path/to/paper.pdf --layout-model /path/to/doclayout_yolo_docstructbench_imgsz1024.pt
```

If network access or writing outside the workspace is required, request approval using normal tool rules.

## Workflow

1. If the user gives a URL, download the PDF to a local file. Prefer a path beside the eventual PDF/output location when the user indicates one; otherwise use a temporary working path. Request network approval when required.
2. Run local analysis. The default output directory is beside the PDF:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py analyze /path/to/paper.pdf --length long
```

3. Read the generated `paper_reading_context.md` first. For `long`, also read or search `artifacts/body_text.txt`, `artifacts/full_text.txt`, and `artifacts/paper_blocks.json` as needed so the report covers the actual paper rather than only the abstract.
4. Inspect `artifacts/figure_candidates.json` and cropped images under `artifacts/figures/`. Select figures according to the inferred detail level. Prefer method/problem figures for `--focus method`; prefer result/evaluation figures for `--focus experiment`, while still explaining the method before results.
5. Use Codex's own reasoning and visual understanding to create `content.json` in the output directory. Do not invoke repository LLM clients. For `long`, write full `sections` with multi-paragraph explanations; terse top-level field values are not enough.
6. Render Markdown and PDF:

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py render /path/to/content.json --length long
```

7. Return the output directory and the two final paths. Mention missing DocLayout-YOLO weights or rule-only matching warnings only if they affect quality.

## Candidate Recovery

If `LAYOUT_MODEL_PATH` and the bundled model are both missing, or the layout/rule matcher returns no candidates, the `analyze` command automatically tries a fallback:

- scan parsed text blocks for caption headers such as `Fig. 1`, `Figure 2`, and `Table 1`;
- crop the rendered page around each caption from `artifacts/page_images/`;
- write coarse candidates to `artifacts/figure_candidates.json` and images to `artifacts/figures/`.

Fallback crops may include extra surrounding text or miss a complex figure boundary. Always inspect the cropped images before selecting figures. Prefer useful crops over perfect crops; the final reader mainly needs the figure to be visible enough to support the explanation.

If fallback crops are poor, first suggest downloading/configuring the layout model. If the user agrees, download it with `download-layout-model` and rerun `analyze`. If `candidate_count` is still `0`, do not stop. Inspect `artifacts/page_images/page_*.png`, identify pages containing important figures/tables, and create coarse candidates manually by cropping page images into `artifacts/figures/` and adding matching entries to `artifacts/figure_candidates.json`. Use this only as a rescue path, and mention in the final response that the output used manual candidate recovery.

## Output Location

By default, outputs must be placed next to the PDF in a timestamped directory:

```text
/path/to/paper-YYYYMMDDHHMM/
  paper_reading_context.md
  paper_readable.md
  paper_readable.pdf
  artifacts/
```

Use `--output-dir` only when the user asks for a specific destination.

## Content JSON

Write this schema after analysis. `sections` is the primary report body; top-level fields are still required for compatibility and overview metadata.

```json
{
  "output_dir": "/absolute/output/dir",
  "content_focus": "method",
  "output_length": "long",
  "title_translation": "中文题目",
  "one_sentence_summary": "一句话导读摘要",
  "motivation": "这篇论文要解决的问题和为什么重要",
  "method_core": "方法主线，面向非领域读者",
  "result_summary": "实验或结果含义，可为空",
  "sections": [
    {
      "title": "研究背景与问题定义",
      "paragraphs": [
        "多段中文正文。不要一句话带过，要解释论文为什么提出这个问题、旧方法哪里不足、这个问题和读者有什么关系。",
        "继续展开任务设定、关键概念、论文要证明的主张。"
      ],
      "figure_ids": ["Fig1"]
    }
  ],
  "takeaways": ["读者应记住的点"],
  "selected_figures": [
    {
      "normalized_id": "Fig1",
      "role": "problem|method|result|support",
      "reason": "选择这张图的原因",
      "title": "这张图的小标题",
      "what_it_shows": "这张图展示什么。long 输出中这里应是完整段落，而不是短语。",
      "how_to_read": "读图顺序、坐标/模块/颜色/箭头等视觉元素怎样对应论文概念。",
      "why_it_matters": "它支撑了论文的哪条论证，为什么帮助理解方法或实验。",
      "reader_takeaway": "只看这张图应带走什么结论。"
    }
  ]
}
```

Use only `normalized_id` values present in `figure_candidates.json`. Keep prose readable in Chinese, avoid raw caption dumps, and make the final Markdown self-contained.

For `long`, each selected figure's combined explanation should usually be at least 500-700 Chinese characters when the figure is substantive. The final report should read like a guided technical article: paragraphs should explain mechanisms and implications, not merely name components.

## Bundled Files

- `scripts/paper_reading_agentic.py`: self-contained wrapper with `doctor`, `download`, `analyze`, and `render`.
- `vendor/AI-paper-reading/src/paper_reading`: vendored source snapshot used by the wrapper.
- `references/package-info.md`: source `PKG-INFO` content that defines the original project intent and dependencies.
