# 项目 AI 上下文说明（CB-Settlement / 跨境电商财务系统）

## 1. 项目在做什么

这是一个跨境电商财务核算项目，目标是把分散的多平台收入账单和多仓库成本账单统一解析后入库，形成可查询、可导出的利润数据。

核心业务公式是：

`利润 = 收入 - 支出（仓库/履约成本）`

其中按月份 `year_month` 和币种 `currency` 维度分别计算，避免多币种直接混算。

## 2. 当前已实现什么

- 已实现多平台收入解析并入库（Amazon / Temu / SHEIN / AliExpress）。
- 已实现多仓库成本解析并入库（含上海货盘专用解析 + 通用仓库解析器体系）。
- 已实现上传后自动触发利润重算（受影响月份自动更新 `profit_summary`）。
- 已实现 Web 端上传、报表查看、统计、Excel 导出、AI 分析入口。
- 已实现登录鉴权（默认管理员自动创建：`admin / admin123`）。
- 已实现批量上传“保存 + 解析 + 入库”（不是只保存文件）。
- 已实现仓库自动识别解析（用户不选仓库时尝试自动识别）。
- 已实现上传大小限制与 413 友好提示（后端和前端双重校验）。
- 已新增 Phase2 标准化汇总导入入口（从 `月度核算报表_Phase2.xlsx` 导入“综合损益概览”到 `profit_summary`）。

## 3. 项目结构（你最需要知道的部分）

- `web_app/`
- `web_app/app.py`：Flask 应用工厂、蓝图注册、默认管理员初始化、413 错误处理。
- `web_app/config.py`：数据库与上传限制配置（`UPLOAD_MAX_CONTENT_MB` 等）。
- `web_app/routes/`：页面路由和 API。
- `web_app/routes/upload.py`：单文件上传、仓库上传、批量上传、自动解析策略。
- `web_app/routes/report.py`：利润/收入/成本查询、统计、Excel 导出。
- `web_app/routes/analysis.py`：趋势分析、异常检测、报告生成、问答（LLM 可选，失败有降级）。
- `web_app/services/file_service.py`：平台/仓库解析与落库核心服务。
- `web_app/services/profit_service.py`：利润汇总计算服务。
- `web_app/models/`：数据库模型（收入、成本、利润、用户）。
- `web_app/templates/`：Web 页面模板（上传、报表、分析、登录等）。

- `src/`：原有解析与核算核心库（CLI 与 Web 共用的 parser/calculator）。
- `run_phase1_multiplatform.py`：Phase1 多平台收入核算脚本。
- `run_phase2.py`：Phase2 收入+仓库成本整合核算脚本。
- `data/`：账单原始数据目录。
- `output/`：离线报表输出目录。

## 4. 数据模型与业务口径

### 4.1 收入表 `platform_revenue`

- 维度：`platform`, `store_id`, `store_name`, `year_month`, `currency`
- 指标：`gross_sales`, `platform_fees`, `other_fees`, `net_settlement`, `transaction_count`
- 含 `source_file` 字段，用于文件级幂等覆盖。

### 4.2 成本表 `warehouse_cost`

- 维度：`warehouse_name`, `warehouse_region`, `year_month`, `currency`
- 指标：`shipping_cost`, `storage_cost`, `handling_cost`, `other_cost`, `total_cost`
- 含 `source_file` 字段，用于文件级幂等覆盖。

### 4.3 利润汇总表 `profit_summary`

- 维度：`year_month`, `currency`（唯一约束）
- 指标：`total_revenue`, `total_cost`, `profit`, `profit_margin`, `store_count`, `platform_count`
- 计算规则：按月按币种聚合，`profit = total_revenue - total_cost`。

## 5. 关键处理链路（Web）

1. 用户上传账单（单文件或批量）。
2. `upload.py` 做格式、大小、数量校验后保存文件。
3. `file_service.py` 调用对应解析器解析并写入 `platform_revenue` / `warehouse_cost`。
4. 写入前按 `(业务维度 + source_file)` 删除旧数据，实现同源文件重传覆盖。
5. 自动调用 `ProfitService.calculate_monthly_profit(...)` 重算受影响月份。
6. 前端报表页/统计 API 读取 `profit_summary` + 明细表展示。

## 6. 仓库自动识别说明

- 用户在仓库上传/批量上传里不指定仓库时，走自动识别。
- 自动识别先根据扩展名和文件名关键词排序候选解析器，再逐个尝试解析。
- 命中后自动落库并返回 `detected=true` + 识别到的 `warehouse_name`。
- 仓库候选列表来自解析器动态发现，不再写死。

## 7. 上传能力与限制（当前默认）

- 总请求大小上限：`UPLOAD_MAX_CONTENT_MB=128`
- 单文件上限：`UPLOAD_SINGLE_FILE_MB=32`
- 单次批量文件数：`UPLOAD_BATCH_MAX_FILES=50`
- 支持扩展名：`.csv`, `.xlsx`, `.xls`, `.pdf`（仓库）
- 超限时后端返回 413 JSON，前端也会提前校验并提示。

## 8. 主要 API（给 AI 调用/联调时用）

- 认证：
- `POST /auth/login`
- `GET /auth/logout`

- 上传：
- `POST /api/upload/platform`
- `POST /api/upload/warehouse`
- `POST /api/upload/batch`（支持 `batch_type=auto|platform|warehouse`）
- `POST /api/upload/phase2-summary`（上传 Phase2 汇总表并导入利润汇总）

- 报表：
- `GET /api/report/monthly`
- `GET /api/report/revenue`
- `GET /api/report/cost`
- `GET /api/report/statistics`
- `POST /api/report/export/excel`

- 分析：
- `POST /api/analysis/trend`
- `POST /api/analysis/anomaly`
- `POST /api/analysis/report`
- `POST /api/analysis/qa`

## 9. 如何运行（Web）

1. 进入目录：`cd web_app`
2. 安装依赖：`pip install -r requirements_web.txt`
3. 配置环境：复制 `.env.example` 为 `.env`
4. 启动：`python app.py`（或 Windows 使用 `start.bat`）
5. 访问：`http://localhost:5000`
6. 登录：`admin / admin123`

## 10. 如何理解项目阶段（CLI 与 Web 关系）

- Phase1 脚本：聚焦多平台收入核算。
- Phase2 脚本：聚焦“平台收入 × 仓库履约成本”整合。
- Web 端：把 Phase1/Phase2 的核心解析和核算能力产品化，支持在线上传、入库、报表和分析。

## 11. 当前边界与注意事项

- 利润按币种分别统计，不做自动汇率统一换算后的总利润（避免混币误差）。
- LLM 分析能力是可选增强，密钥不可用时会降级为基础响应。
- 仓库解析依赖账单格式，异常格式可能需要补充 parser 规则。
- 数据库默认 SQLite（`finance.db`），单机可用，生产建议迁移到更稳健数据库。

## 12. 对 AI 协作者的工作建议

- 优先从 `web_app/services/file_service.py` 和 `web_app/services/profit_service.py` 理解核心业务链路。
- 改动上传或解析逻辑时，必须验证“是否落库 + 是否触发利润重算”。
- 改动仓库识别逻辑时，保持自动识别优先级可解释，不要写死单一仓库。
- 涉及财务口径改动时，先确认是否按“月+币种”维度计算，避免跨币种直接相加。
