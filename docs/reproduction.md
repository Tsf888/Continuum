# 复现与安全边界

[首页](../README.md) · [方法](method.md) · [数据字段](../data/README.md)

## 一　标准库离线重放

在仓库根目录执行。Python 3.9+ 即可。Windows 可以使用 `py -3.11`。下列命令不会运行任何模型生成的 Python。

```bash
python3 lab.py verify
python3 -m unittest discover -v
python3 lab.py demo
python3 lab.py demo --task reports-identity --arm C --branch shift
python3 lab.py replay --out runs/tables
python3 lab.py viewer --out runs/Continuum.html
```

重放器逐步重建输入、工具与文件状态，检查已储存的反馈、起始与最终源文件指纹，重建四张 CSV 表。`replay` 和 `viewer` 要求新的输出位置。用 `python3 plot.py` 可从表格重绘首页图。

## 二　可选 Docker 复判

只在授权的、与个人资料隔离的实验主机运行。不要直接执行记录里的模型代码。下方 regrade 只复判每个分支的最终代码。diagnose 在两份隔离副本中对库存排序案例进行试验，第二份仅将 id(row) 次级键改成常量。对应镜像 ID 见 [manifest.json](../data/manifest.json)。本机镜像指纹与历史镜像不符时会中止，保留版本差异并使用独立工作目录研究。

```bash
docker image inspect python:3.11-slim --format '{{.Id}}'
python3 lab.py diagnose
python3 lab.py regrade --suite ct04 --out runs/docker-ct04.jsonl
python3 lab.py regrade --suite all --out runs/docker-all.jsonl
```

Docker 必须预先具备同一镜像。容器禁网，使用非特权用户、只读根目录和仅含合成任务的临时只读目录。固定 CPU、内存、进程数和超时。隐藏期望值留在控制器。该方案仅适用于此处的受控评测。程序包含无序集合、对象标识等可能受执行环境影响的代码。保留所有复判结果，出现偏差请检查具体失败原因。

## 三　核对 Token 与可选新推理

使用 Python 3.11 和 [固定依赖](../requirements.txt)。分词器核对只需模型目录中的 config.json、tokenizer.json、tokenizer_config.json。用 [模型清单](../engine/models_locked.json) 中的 Qwen/Qwen3-14B 精确修订，推理时需要完整的同版本权重以及支持 BF16 的 CUDA GPU。程序只读取本地模型文件。

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python lab.py tokens --tokenizer "$MODEL_DIR"
python inference.py --model "$MODEL_DIR" --out runs/replication --batch 8
```

`tokens` 对每一步按相同历史渲染两种格式，并核对实际使用的输入哈希。`inference.py` 采用本地 14B 模型和 Docker，复刻 CT04 的输入设计、贪心解码与工具约束。重启时复用同一配置和目录，已完成的分支会跳过。原始运行在一台 A100 上推理，另一主机进行容器验收。本地入口将两部分放到同一授权实验环境。设备、数值库和生成条件不同可能改变输出，不能把新运行与已存档执行混合。
