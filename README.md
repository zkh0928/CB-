# CB 财务核算项目

这个仓库当前分为两条主线：

- `web_app/`：Flask Web 财务系统（当前主用）
- `src/` + `run_phase*.py`：离线核算脚本链路（Phase1/Phase2）

## 目录说明

- `web_app/`：Web 页面、API、服务层、模型
- `src/`：解析器、聚合器、报表导出等离线逻辑
- `scripts/`：批处理入口脚本
- `docs/`：需求、设计、核算说明
- `tools/debug/`：历史调试脚本（不参与主流程）
- `data/`：本地原始账单（已忽略，不上传）
- `output/`：本地导出报表（已忽略，不上传）

## 启动方式

### Web 系统

```bash
cd web_app
pip install -r requirements_web.txt
python app.py
```

### 离线核算

```bash
python run_phase1.py
python run_phase1_multiplatform.py
python run_phase2.py
```

## 上传 GitHub 前建议

- 确保 `.env`、数据库文件、`data/`、`output/` 不在暂存区
- 仅提交代码、文档、必要脚本
- 调试脚本统一放在 `tools/debug/`
