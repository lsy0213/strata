# Strata

矿井地质资料提取、人工复核和知识库问答平台。目前处于 S4，提供本地复核、证据回查和批处理入库。

## 启动

在当前电脑直接双击 start.bat，保留命令行窗口，再打开 http://127.0.0.1:8771/。首次在新环境安装时，在项目根目录的 PowerShell 执行：

```powershell
python -m pip install -r requirements.txt
Push-Location web
npm ci
npm run build
Pop-Location
.\start.bat
```

在浏览器打开 http://127.0.0.1:8771/ 。选择样本、记录，回查原图、CAD 局部或表格单元格；确认依据后采纳或退回。工作台仅显示开发组。

原件、冻结清单和历史数据库默认读取与本项目同级的 agent-lab-local，可用环境变量 STRATA_DATA_DIR 指定资料目录。STRATA_OUTPUT_DIR 可指定独立输出目录，避免覆盖首次结果。两者均为绝对路径，真实数据不随代码发布。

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
python -B -X utf8 -m strata.extract dev val --samples IMG01 IMG02 IMG04 IMG05 B1 H1
```

运行自动识图时只允许开发和验证样本。无法识别表头的样本产生失败记录，不自动猜测列位置。自动结果需人工复核。想浏览实验库时保持这个环境变量再启动工作台。恢复历史库只需在新 PowerShell 中启动，或先执行 Remove-Item Env:STRATA_OUTPUT_DIR。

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
