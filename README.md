# 集采框架协议兼职法审助手

面向集中采购业务人员（兼职法审员）的 Windows 桌面辅助审合同工具，围绕**买方/甲方视角的集采框架协议**构建，支持本地离线规则扫描、模板红线比对、兼职法审自检清单、合规意见导出与可选大模型深度复核，可打包为单文件免安装 Windows 可执行程序（`.exe`）。

## 核心功能

1. **合同智能审查**
   - 支持 `.docx`（含 Word 表格）、`.pdf`（带扫描件识别提示）、`.txt` / `.md` 合同导入。
   - 内置 **56 条集采框架协议买方专用规则**（覆盖主体与适用范围、框架性质与采购量、价格与税费机制、订单与交付验收、结算与付款风险、质量保证与售后、违约与责任限制、期限续签与退出、知产保密与合规、不可抗力与争议解决、形式与文本完整性 11 大类）。
   - 自动识别红线风险并判定是否需要**转专职法务复核**，支持点击风险项联动定位原文、查看实务/法理依据与一键复制替代参考条款。
   - 内置「载入示例风险合同」按钮，可一键体验完整审阅流程。
2. **模板比对审查**
   - 将「我方标准框架模板」与「供应商回传修改稿」进行逐段对齐与行内高亮比对（红删绿增），自动为供应商危险改动标注高/中风险，并支持将高风险差异一键导入当前审查报告。
3. **兼职法审自检清单**
   - 内置 20 项集采框架协议核查要点（含 13 项红线必查项），支持根据扫描结果自动预填状态与备注，兼职法审人可逐项确认。
4. **多格式成果导出**
   - **批注版合同（`.docx`）**：保留原合同排版，对风险条款着色并在段下插入兼容 Word / WPS 的法审意见框及文末摘要表。
   - **正式法审意见书（`.docx`）**：生成可直接作为 OA 附件的《集采框架协议兼职法审意见书》。
   - **审查底稿（`.xlsx`）**：多工作表结构化清单（法审汇总、风险问题清单、自检清单、模板比对差异）。
5. **规则库管理、历史记录与可选 AI 复核**
   - 支持启停内置规则、增删改公司自定义红线规则（持久化保存在本地用户数据目录）。
   - 本地 SQLite 保存历史审查记录，随时回看与重新导出。
   - 可选配置 OpenAI 兼容接口（Base URL / API Key / Model）进行条款级 AI 深度复核，默认完全离线运行。

## 目录结构

```text
framework-contract-reviewer/
├── src/
│   ├── main.py                  # 桌面端入口（支持源码运行与 PyInstaller 冻结运行）
│   ├── models.py                # 核心数据模型与资源/用户数据路径解析
│   ├── storage.py               # SQLite 历史记录 + JSON 设置与自定义规则持久化
│   ├── rules/                   # 条款切分、56条默认规则库、规则引擎、自检清单
│   ├── io_handlers/             # 文档解析、模板比对、Word/Excel 导出、可选 LLM 客户端
│   └── ui/                      # PySide6 主题、主窗口与各业务视图
├── sample_contracts/            # 示例标准模板与含典型风险供应商修改版生成脚本及样本文档
├── tests/                       # 单元测试与端到端测试
├── ContractReviewer.spec        # PyInstaller 打包配置
├── build_exe.py                 # 一键打包脚本
└── requirements.txt
```

## 快速开始（开发环境）

> 环境要求：Windows 10/11，Python 3.11+。

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. （可选）重新生成示例合同
.\.venv\Scripts\python.exe sample_contracts\generate_samples.py

# 3. 启动桌面应用
.\.venv\Scripts\python.exe -m src.main

# 4. 运行自动化测试
.\.venv\Scripts\python.exe -m pytest -v
```

## 打包为独立 Windows `.exe`

执行一键打包脚本，将在 `dist\` 目录生成单文件免安装可执行程序 `dist\集采兼职法审助手.exe`（已内置默认规则库与示例合同）：

```powershell
.\.venv\Scripts\python.exe build_exe.py
```

### 运行与数据存储说明

- 直接双击 `dist\集采兼职法审助手.exe` 即可运行，无需在目标电脑安装 Python。
- 默认用户数据（历史记录数据库、设置、自定义规则）保存在 `%LOCALAPPDATA%\FrameworkContractReviewer`。
- **便携模式**：若在 `.exe` 同级目录放置空文件 `portable.flag` 或创建 `user_data` 文件夹，所有用户数据将保存在 `.exe` 同级的 `user_data\` 目录下，方便 U 盘随身携带。
- 也可通过环境变量 `FCR_DATA_DIR` 指定自定义数据目录。
