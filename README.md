# Strata

矿井地质资料提取、人工复核和知识库问答平台。目前处于 S4，提供本地复核、证据回查和批处理入库。

## 启动

在当前电脑直接双击 start-s4.bat，保留命令行窗口，再打开 http://127.0.0.1:8771/。这是已经处理好的 S4 综合开发库；start.bat 用于历史库或自定义配置。首次在新环境安装时，在项目根目录的 PowerShell 执行：

```powershell
python -m pip install -r requirements.txt
Push-Location web
npm ci
npm run build
Pop-Location
.\start.bat
```

在浏览器打开 http://127.0.0.1:8771/ 。选择样本、记录，回查原图、CAD 局部或表格单元格；确认依据后采纳或退回。工作台仅显示开发组。

原件、冻结清单和历史库默认读取同级 agent-lab-local。STRATA_DATA_DIR 指定资料目录，STRATA_OUTPUT_DIR 指定独立识图输出，STRATA_DB_PATH 指定共享 SQLite 路径，STRATA_EXTRA_MANIFEST 指定扩展资料清单。工作台可切换同一原件算法版本，旧候选及复核决定保留。

## 命令

```powershell
python -B -X utf8 -m tools.poc.verify_s1
python -B -X utf8 -m strata.extract dev
python -B -X utf8 -m tools.verify_s4
```

OCR 使用独立输出，不覆盖原来的 s4。当前电脑现成的 engnest 环境含 RapidOCR：

```powershell
$env:STRATA_OUTPUT_DIR = 'E:\aaaaaaaa\work\ai\agent-lab-local\s4-experiment'
conda run -n engnest python -B -X utf8 -m tools.s4_ocr IMG01 IMG02 IMG03 IMG04 IMG05 B1 H1
python -B -X utf8 -m tools.compare_ocr B1 H1
python -B -X utf8 -m strata.extract dev val --samples IMG01 IMG02 IMG03 IMG04 IMG05 B1 H1
```

运行自动识图时默认只允许开发和验证样本。浅色表头可由开发模板配准，未可靠定位的图仍记录失败。疑似漏层和无法确定的候选保留待复核。实验输出目录可独立于数据库，避免覆盖首轮预测。

可选的本地视觉补救使用 requirements-vision.txt 和本地缓存模型。本机已将 CPU Torchvision 安装在项目的 .cache/vision-packages，可在设置实验输出目录后执行：

```powershell
$env:PYTHONPATH = (Join-Path $PWD '.cache/vision-packages')
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
python -B -X utf8 -m strata.parse.vision B1 --provider local
```

DeepSeek 方案需用户明确授权切片外发；不影响本地流程。

S1 和 S4 历史评测仅用于复核既有结果，不代表新算法的正式验收。

## 模块

- strata/ingest 原件登记、哈希与转档定位。
- strata/parse 文档、CAD、柱状图解析。
- strata/extract 入库编排。
- strata/validate 数据校验。
- strata/store SQLite 存储。
- strata/review 复核 API。
- strata/eval 工程评测。
- web 独立复核页面。

详见 [开发计划](docs/plan.md) 和 [验收口径](docs/s1-acceptance.md)。

## 当前 S4 验收准备

- 综合开发库为 agent-lab-local/s4-process-dev-v2/mine.sqlite，扩展清单为同目录 intake.json。
- 七图最终输出在 agent-lab-local/s4-auto-header-v9-final；五张开发图参考 F1 98.99%，两张验证图参考 F1 97.72%。开发图尚有两处漏层，保留待核证据。
- 当前整图签认包为 [s1-blind-v5/annotation/index.html](../agent-lab-local/s1-blind-v5/annotation/index.html)。打开后逐层核对原图和框选数字，倒置原图可在页面旋转。每张图完成后点击“整图签认”，最后导出 JSON。
- v5 五张图均已完成首次本地识别，输出位于 agent-lab-local/s4-blind-v5-first。签认完成后，在 Strata 根目录用 PowerShell 评分，将命令中的签认文件路径替换为实际位置。
- v2、v3 和 v4 首次预测保留在 agent-lab-local 下各自的 s4-blind-版本-first 目录。原验收目录中的 CAD 36 项、独立图框及 PDF 15 点签认表仍用于各自验收。
- 现阶段扫描柱状图主要抽取累深和层厚；CAD 素描已提取岩性、描述、厚度和产状等候选，实际单位、坐标系及几何关联仍须核查。

```powershell
$env:STRATA_OUTPUT_DIR = (Resolve-Path '../agent-lab-local/s4-blind-v5-first').Path
python -B -X utf8 -m tools.score_blind '签认文件目录\blind-v5-review.json' --cohort v5
```
