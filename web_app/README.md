# 跨境电商财务系统 - Web应用

基于Flask的跨境电商财务管理Web应用，支持多平台收入核算、仓库成本管理和智能分析。

## 功能特性

### ✅ 已实现功能
- **多平台收入核算**：支持Amazon、Temu、SHEIN、速卖通等平台
- **仓库成本管理**：支持多个海外仓库成本汇总
- **利润计算**：收入-成本=利润，按币种自动计算
- **Web界面**：现代化的响应式Web界面
- **智能分析**：集成智谱AI，提供趋势分析、异常检测、智能问答
- **权限管理**：用户认证和权限控制

### 🚧 待完善功能
- 更多平台的文件解析器
- 高级报表功能
- 数据导出优化
- 性能优化

## 技术栈

- **后端**: Flask 3.0
- **数据库**: SQLite + SQLAlchemy
- **前端**: Bootstrap 5 + Chart.js
- **LLM**: 智谱AI GLM-4
- **认证**: Flask-Login

## 快速开始

### 1. 安装依赖

```bash
cd web_app
pip install -r requirements_web.txt
```

### 2. 配置环境变量

复制`.env.example`为`.env`并填写配置：

```bash
cp .env.example .env
```

编辑`.env`文件：
```env
FLASK_ENV=development
SECRET_KEY=your-secret-key-here
ZHIPU_API_KEY=your-zhipu-api-key-here
```

### 3. 启动应用

**Windows:**
```bash
start.bat
```

**Linux/Mac:**
```bash
python app.py
```

### 4. 访问应用

打开浏览器访问：http://localhost:5000

**默认账号:**
- 用户名: `admin`
- 密码: `admin123`

## 项目结构

```
web_app/
├── app.py                    # Flask主应用
├── config.py                 # 配置文件
├── extensions.py             # Flask扩展
├── requirements_web.txt      # 依赖列表
├── .env.example              # 环境变量示例
├── start.bat                 # Windows启动脚本
│
├── models/                   # 数据模型
│   ├── user.py              # 用户模型
│   ├── platform_revenue.py  # 平台收入模型
│   ├── warehouse_cost.py    # 仓库成本模型
│   └── profit_summary.py    # 利润汇总模型
│
├── routes/                   # 路由蓝图
│   ├── main.py              # 主路由
│   ├── upload.py            # 文件上传API
│   ├── report.py            # 报表API
│   ├── analysis.py          # 分析API
│   └── auth.py              # 认证路由
│
├── services/                 # 服务层
│   ├── file_service.py      # 文件处理服务
│   ├── profit_service.py    # 利润计算服务
│   └── llm_service.py       # LLM分析服务
│
├── templates/                # 模板文件
│   ├── base.html            # 基础模板
│   ├── index.html           # 首页
│   ├── upload.html          # 上传页
│   ├── report.html          # 报表页
│   └── analysis.html        # 分析页
│
└── static/                   # 静态文件
    ├── css/                 # 样式文件
    ├── js/                  # JavaScript文件
    └── img/                 # 图片文件
```

## API文档

### 认证API

- `POST /auth/login` - 登录
- `GET /auth/logout` - 登出
- `POST /auth/register` - 注册（管理员）

### 上传API

- `POST /api/upload/platform` - 上传平台账单
- `POST /api/upload/warehouse` - 上传仓库账单
- `POST /api/upload/batch` - 批量上传

### 报表API

- `GET /api/report/monthly` - 获取月度报表
- `GET /api/report/revenue` - 获取收入报表
- `GET /api/report/cost` - 获取成本报表
- `POST /api/report/export/excel` - 导出Excel
- `GET /api/report/statistics` - 获取统计数据

### 分析API

- `POST /api/analysis/trend` - 趋势分析
- `POST /api/analysis/anomaly` - 异常检测
- `POST /api/analysis/report` - 生成报告
- `POST /api/analysis/qa` - 智能问答

## 使用指南

### 1. 上传平台账单

1. 点击"文件上传"菜单
2. 选择平台类型（Amazon/Temu/SHEIN/速卖通）
3. 选择文件并上传
4. 系统自动解析并保存数据

### 2. 上传仓库账单

1. 点击"文件上传"菜单
2. 选择仓库类型
3. 上传仓库账单文件
4. 系统自动解析成本数据

### 3. 查看报表

1. 点击"报表查看"菜单
2. 选择月份筛选
3. 查看收入、成本、利润数据
4. 可导出Excel报表

### 4. 智能分析

1. 点击"智能分析"菜单
2. 选择分析类型：
   - **趋势分析**：分析利润趋势和变化
   - **异常检测**：检测异常交易
   - **生成报告**：自动生成月度报告
   - **智能问答**：自然语言提问

## 配置说明

### 数据库配置

默认使用SQLite，数据存储在`finance.db`文件中。

### LLM配置

需要申请智谱AI的API密钥：
1. 访问 https://open.bigmodel.cn/
2. 注册账号并申请API密钥
3. 将密钥填入`.env`文件

### 文件上传配置

- 最大文件大小：16MB
- 支持格式：.csv, .xlsx, .xls
- 上传目录：`uploads/`

## 开发指南

### 添加新平台解析器

1. 在`services/file_service.py`中添加解析方法
2. 在`parsers`字典中注册
3. 测试解析逻辑

### 添加新的分析功能

1. 在`services/llm_service.py`中添加分析方法
2. 在`routes/analysis.py`中添加API端点
3. 在前端添加对应界面

## 故障排查

### 常见问题

**Q: 启动时报错"找不到模块"**
A: 确保已安装所有依赖：`pip install -r requirements_web.txt`

**Q: 登录失败**
A: 检查数据库是否正确初始化，默认账号：admin/admin123

**Q: LLM分析失败**
A: 检查`.env`文件中的`ZHIPU_API_KEY`是否正确

**Q: 文件上传失败**
A: 检查文件格式是否支持，文件大小是否超过16MB

## 安全建议

1. **修改默认密码**：首次登录后立即修改admin密码
2. **设置强密钥**：在`.env`中设置复杂的`SECRET_KEY`
3. **限制访问**：生产环境中设置防火墙规则
4. **定期备份**：定期备份`finance.db`数据库文件

## 更新日志

### v1.0.0 (2026-03-03)
- ✅ 初始版本发布
- ✅ 实现核心功能：收入核算、成本管理、利润计算
- ✅ Web界面和API接口
- ✅ LLM智能分析集成
- ✅ 用户认证和权限管理

## 许可证

本项目仅供内部使用。

## 联系方式

如有问题，请联系开发团队。
