# paper-reading Codex Skill

`paper-reading` 是一个用于阅读 AI 研究论文的 Codex skill。给出本地 PDF 路径或 PDF URL 后，它会调用 skill 内置的本地脚本完成 PDF 解析、页面渲染、图表候选裁剪和 Markdown/PDF 导出，并由 Codex 当前会话完成论文理解、图表选择和中文报告写作。

默认输出包括：

- `paper_readable.md`：中文图文阅读报告；
- `paper_readable.pdf`：由 Markdown 导出的 PDF；
- `artifacts/`：解析文本、图表候选、裁剪图、上下文文件和渲染用内容 JSON。

这个 skill 的目标不是简单复述摘要，而是帮助读者理解论文的核心内容：研究问题、动机、方法机制、实验设置、关键结果、图表含义、局限和启发。

## 当前仓库状态

仓库保留的是运行 skill 所需的最小文件集合：

```text
paper-reading/
  SKILL.md
  agents/openai.yaml
  references/package-info.md
  scripts/paper_reading_agentic.py
  vendor/AI-paper-reading/src/paper_reading/
```

其中 `vendor/AI-paper-reading` 只保留当前 wrapper 需要的本地 PDF 解析、版面识别、图表匹配、模型定义、工具函数和 PDF 导出代码；原项目中的 API 调用、自动规划、自动撰写等 LLM 管线代码没有保留。仓库不包含模型权重、运行缓存、论文 PDF、生成报告或 API key。

## 适合什么时候使用

适合：

- 阅读 AI、机器学习、深度学习、自然语言处理、计算机视觉等方向论文；
- 希望获得中文长报告，而不是几句话摘要；
- 希望报告中包含关键图表及其解释；
- 希望默认输出 Markdown 和 PDF 文件，方便保存或继续编辑。

不太适合：

- 扫描版、图片版、文字不可复制的 PDF；
- 图表严重依赖彩色细节但裁剪质量很差的 PDF；
- 非论文类文档，例如书籍、PPT、产品手册；
- 需要逐字翻译全文的任务。

## 安装

把 `paper-reading` 目录复制到 Codex skills 目录：

```bash
cp -a paper-reading ~/.codex/skills/
```

复制后检查当前 Python 环境：

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py doctor
```

如果缺少依赖，可以创建独立 conda 环境：

```bash
conda create -y -n paper-reading-skill python=3.11 pip
conda run -n paper-reading-skill python -m pip install "pydantic>=2,<3" "typer>=0.19,<1" "httpx[socks]>=0.27,<1" "huggingface-hub>=0.25,<1" "PyYAML>=6,<7" "Pillow>=10,<12" "PyMuPDF>=1.24,<2" "doclayout-yolo>=0.0.4,<1" "reportlab>=4,<5"
```

已有可用环境也可以直接使用，例如包含上述依赖的 `ai-paper-reading` 环境。

## 使用方式

在 Codex 中直接说：

```text
使用 paper-reading 阅读 /path/to/paper.pdf
```

或：

```text
用 paper-reading 详细阅读这篇论文：https://example.com/paper.pdf
```

如果不说明详细程度，默认生成 `long`，也就是详细报告。

## 详细程度

skill 会根据自然语言判断输出详细程度：

- `short`：简略、简单、快速、概览、短一点、brief、concise；
- `medium`：一般、适中、中等、normal、medium；
- `long`：详细、深入、完整、展开、多讲一些、detail、comprehensive。

没有明确说明时默认 `long`。

`long` 模式的目标是生成较完整的论文阅读报告，通常包含 6-8 个实质章节，正文尽量覆盖论文主要内容。渲染阶段会检查内容是否明显过短；如果内容太短，skill 会要求先补写 `content.json`，而不是直接输出一份很薄的报告。

## 输出位置

默认输出目录会放在 PDF 同一路径下，目录名带时间戳：

```text
/path/to/paper-YYYYMMDDHHMM/
  paper_reading_context.md
  paper_readable.md
  paper_readable.pdf
  content.json
  artifacts/
```

如果输入是 URL，Codex 会先下载 PDF，再在本地 PDF 旁边生成输出目录。

## DocLayout-YOLO 权重

DocLayout-YOLO 权重用于更准确地识别和裁剪论文中的图表。没有权重时，skill 仍然可以工作，会使用基于 caption 的 fallback 裁剪；只是图表边界可能不够准，某些图表可能漏掉。

下载推荐权重：

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py download-layout-model
```

下载后默认保存到：

```text
~/.codex/skills/paper-reading/models/doclayout_yolo_docstructbench_imgsz1024.pt
```

也可以手动指定权重：

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py analyze /path/to/paper.pdf --layout-model /path/to/model.pt
```

注意：详细程度选项和 YOLO 权重无关。没有 YOLO 权重时，`long` 仍然会生成详细报告；YOLO 只影响图表候选检测和裁剪质量。

## 手动命令

一般使用者不需要手动执行这些命令，直接让 Codex 调用 skill 即可。需要排查问题时可以使用：

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py analyze /path/to/paper.pdf --length long
```

这会生成 `paper_reading_context.md`、`artifacts/body_text.txt`、`artifacts/full_text.txt`、`artifacts/figure_candidates.json` 等中间文件。

渲染最终 Markdown/PDF：

```bash
python ~/.codex/skills/paper-reading/scripts/paper_reading_agentic.py render /path/to/content.json --length long
```

`content.json` 通常由 Codex 根据论文上下文和图表候选生成，不建议使用者手工从零编写。

## API key 说明

不需要在仓库或 skill 中配置 OpenAI API key。

这个 skill 的设计是：

- 本地脚本只做 PDF 解析、图表裁剪和文件导出；
- 论文理解、内容组织和中文写作由 Codex 当前会话完成；
- 不调用仓库中的 LLM API 客户端；
- 不要求使用者把 API key 写入当前仓库或 skill 文件夹。

## 致谢

本项目基于 [orzorz1/AI-paper-reading](https://github.com/orzorz1/AI-paper-reading.git) 改造而来。感谢原项目提供的论文解析、版面处理、图表匹配和报告导出等基础实现。本仓库将其中适合 Codex skill 运行方式的本地处理代码 vendored 进来，并调整为不依赖仓库内 API key、不在脚本中调用 LLM API 的工作流。

## 常见注意点

- 下载 PDF 或 YOLO 权重需要网络；如果当前环境需要代理，先确认代理可用。
- 输出目录默认在 PDF 旁边；如果该目录不可写，需要指定其他输出位置或调整权限。
- fallback 图表裁剪可能包含多余文字或漏掉图表边界，最终报告会优先选择可用候选。
- 如果 `long` 渲染时报“内容太短”，这是正常保护机制，表示需要让 Codex 补充更完整的章节和图表解析。
- 如果 PDF 文本解析质量很差，报告质量也会下降；可以换用可复制文字的论文 PDF。
- 生成的 `paper_readable.md` 是最终可编辑版本；如果需要调整措辞或补充内容，优先改 Markdown。
